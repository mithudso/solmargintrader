// Run the actual read-only scripts in an inert mongosh-shaped context.
// The small evaluator covers only the pipeline operators asserted below; it is
// not a MongoDB compatibility or integration test.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const calls = [];
const selected = {_id: 'run-a', manifest: {}, results: []};
function collection(name, run = selected, trades = []) {
  return {
    countDocuments() { return 0; }, getIndexes() { return []; },
    aggregate(pipeline) {
      calls.push({name, pipeline});
      return {toArray: () => name === 'trades' ? evaluate(pipeline, trades) : []};
    },
    find(filter, projection) {
      const call = {name, filter, projection};
      calls.push(call);
      return {
        sort(order) { call.order = order; return this; },
        limit(limit) { call.limit = limit; return this; },
        toArray() { return []; },
      };
    },
    findOne(filter = {}) { calls.push({name, filter}); return run; },
  };
}
function execute(file, run = selected, trades = []) {
  calls.length = 0;
  const db = new Proxy({}, {get: (_, name) => collection(name, run, trades)});
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../queries', file), 'utf8'),
    {db, print() {}, printjson() {}, Date, Infinity}, {filename: file, timeout: 1000});
  return JSON.parse(JSON.stringify(calls));
}
function field(row, name) {return name.split('.').reduce((value, key) => value == null ? undefined : value[key], row);}
function expr(value, row) {
  if (typeof value === 'string' && value.startsWith('$')) return field(row, value.slice(1));
  if (!value || typeof value !== 'object' || value instanceof Date) return value;
  if (Array.isArray(value)) return value.map(x => expr(x, row));
  for (const [op, args] of Object.entries(value)) {
    if (op === '$subtract') {const [a,b] = expr(args,row); return a-b;}
    if (op === '$cond') return expr(args[expr(args[0], row) ? 1 : 2], row);
    if (op === '$gt') {const [a,b] = expr(args,row); return a>b;}
    if (op === '$max') return Math.max(...expr(args,row));
    if (op === '$and') return expr(args,row).every(Boolean);
    if (op === '$divide') {const [a,b] = expr(args,row); assert.notEqual(b,0); return a/b;}
    if (op === '$multiply') return expr(args,row).reduce((a,b) => a == null || b == null ? null : a*b,1);
    if (op === '$eq') {const [a,b] = expr(args,row); return a===b;}
    if (op === '$substrCP') {const [text,start,length] = expr(args,row); return text.slice(start,start+length);}
  }
  return Object.fromEntries(Object.entries(value).map(([k,v]) => [k,expr(v,row)]));
}
function matches(row, query) {
  return Object.entries(query).every(([key, value]) => {
    if (key === '$expr') return expr(value,row);
    const actual = field(row,key);
    if (!value || typeof value !== 'object') return actual === value;
    return Object.entries(value).every(([op, expected]) => {
      if(op==='$gt') return actual > expected;
      if(op==='$lt') return actual < expected;
      if(op==='$gte') return actual >= new Date(expected).getTime();
      if(op==='$lte') return actual <= new Date(expected).getTime();
      if(op==='$in') return expected.includes(actual);
      if(op==='$ne') return actual !== expected;
      if(op==='$type' && expected==='number') return typeof actual === 'number';
      if(op==='$exists') return (actual !== undefined) === expected;
      throw Error('unsupported match '+op);
    });
  });
}
function evaluate(pipeline, input) {
  let rows = input.map(x => ({...x}));
  for (const stage of pipeline) {
    if(stage.$match) rows = rows.filter(row => matches(row,stage.$match));
    else if(stage.$setWindowFields) {
      const spec = stage.$setWindowFields, groups = new Map();
      for(const row of rows) {
        const key = JSON.stringify(expr(spec.partitionBy,row));
        if(!groups.has(key)) groups.set(key,[]); groups.get(key).push(row);
      }
      rows = [];
      for(const group of groups.values()) {
        group.sort((a,b) => a.ts-b.ts);
        group.forEach((row,index) => {
          const result = {...row};
          for(const [key, value] of Object.entries(spec.output)) {
            if(value.$shift) result[key] = index ? expr(value.$shift.output,group[index-1]) : value.$shift.default;
            else if(value.$max) result[key] = Math.max(...group.slice(0,index+1).map(r => expr(value.$max,r)));
            else throw Error('unsupported window');
          }
          rows.push(result);
        });
      }
    } else if(stage.$sort) {
      const sort = Object.entries(stage.$sort);
      rows.sort((a,b) => {for(const [key,direction] of sort) {const x=field(a,key),y=field(b,key); if(x!==y)return (x<y?-1:1)*direction;} return 0;});
    } else if(stage.$addFields) rows = rows.map(row => ({...row,...Object.fromEntries(Object.entries(stage.$addFields).map(([k,v])=>[k,expr(v,row)]))}));
    else if(stage.$group) {
      const grouped = new Map();
      for(const row of rows) {
        const key = JSON.stringify(expr(stage.$group._id,row));
        if(!grouped.has(key)) grouped.set(key,[]); grouped.get(key).push(row);
      }
      rows = [...grouped.values()].map(group => {
        const out = {_id:expr(stage.$group._id,group[0])};
        for(const [key, spec] of Object.entries(stage.$group)) {
          if(key==='_id')continue;
          const [op,value]=Object.entries(spec)[0], values=group.map(row=>expr(value,row));
          if(op==='$sum')out[key]=values.reduce((a,b)=>a+b,0);
          else if(op==='$max')out[key]=Math.max(...values);
          else if(op==='$min') {
            const known = values.filter(v => v != null);
            out[key] = known.length ? Math.min(...known) : null;
          }
          else if(op==='$first')out[key]=values[0];
          else if(op==='$last')out[key]=values.at(-1);
          else throw Error('unsupported group '+op);
        }
        return out;
      });
    } else if(stage.$limit) rows = rows.slice(0,stage.$limit);
    else if(stage.$project) rows = rows.map(row=>Object.fromEntries(Object.entries(stage.$project).filter(([,v])=>v!==0).map(([k,v])=>[k,v===1?row[k]:expr(v,row)])));
    else throw Error('unsupported stage');
  }
  return rows;
}
const barQueries = execute('01-coins-and-bars.js');
const daily = barQueries.find(call => call.pipeline?.some(s=>s.$setWindowFields));
const series = {asset:'SOL',interval:'1d',source:'fixture',pair:'SOLUSD',frame_checksum:'same'};
// The same asset can have overlapping USD and USDT quotes, and multiple
// snapshots of the same pair. Neither is a continuous price history.
const now = Date.now()-60000;
const sources = [
  {...series, source_path:'a', source_sha256:'file-a'},
  {...series, source_path:'b', source_sha256:'file-b', source:'other', pair:'SOLUSDT'},
  {...series, source_path:'c', source_sha256:'file-c', frame_checksum:'new'},
];
const prices = sources.flatMap((series, i) => [100, 110].map((price, j) => {
  const close = price * (i+1);
  return {series, ts:now-(1-j)*86400000, low:close, high:close, close};
}));
const summary = barQueries.find(q => q.pipeline?.some(s => s.$group?.bars && s.$group?.first));
const returns = barQueries.find(q => q.pipeline?.some(s => s.$addFields?.returnPct));
const provenance = execute('08-provenance-and-health.js').find(q => q.name==='bars' && q.pipeline);
for (const query of [summary, returns, provenance]) {
  const rows = evaluate(query.pipeline, prices);
  assert.equal(rows.length, 3, 'each bar source must retain its own row');
  assert.deepEqual(rows.map(r=>r._id.pair).sort(), ['SOLUSD','SOLUSD','SOLUSDT']);
}
for (const row of evaluate(returns.pipeline, prices)) {
  assert.equal(row.bars,2);
  assert.ok(Math.abs(row.returnPct-10)<1e-8 && Math.abs(row.rangePct-10)<1e-8);
}
assert.deepEqual(evaluate(provenance.pipeline, prices).map(r=>r.file).sort(), ['file-a','file-b','file-c']);
const tomorrow = {...prices[0],ts:now+86400000,close:50};
const partial = evaluate(returns.pipeline,[prices[1],tomorrow]);
assert.equal(partial.length,1);
assert.equal(partial[0].bars,1);
assert.equal(partial[0].firstTs,now);
assert.equal(partial[0].lastTs,now);
assert.equal(partial[0].returnPct,null);
assert.deepEqual(evaluate(daily.pipeline,[prices[1],tomorrow]),[]);
const invalid = evaluate(returns.pipeline,[{...prices[0],low:0,close:0},prices[1]])[0];
assert.equal(invalid.returnPct,null);
assert.equal(invalid.rangePct,null);
const drops = evaluate(daily.pipeline,[{series,ts:86400000,close:100},{series,ts:172800000,close:90},{series,ts:345600000,close:9}]);
assert.equal(drops.length,1); assert.equal(drops[0].changePct,-9.999999999999998); assert.equal(drops[0].ts,172800000);
assert.deepEqual(evaluate(daily.pipeline,prices),[], 'rising markets have no drops');
assert.deepEqual(evaluate(daily.pipeline,[{series,ts:0,close:10},{series,ts:86400000,close:10}]),[]);
const trades = [
  ...Array.from({length: 7}, (_, ts) => ({run_id:'run-a', strategy:'main', ts})),
  {run_id:'run-a', strategy:'other', ts:1},
  ...Array.from({length: 9}, (_, ts) => ({run_id:'run-b', strategy:'other', ts})),
];
const reports = execute('05-backtests.js', selected, trades);
for(const call of reports.filter(x=>['equity_points','trades'].includes(x.name))) {
  const match=call.filter || call.pipeline[0].$match;
  assert.equal(match[call.name==='equity_points'?'curve.run_id':'run_id'],'run-a');
}
const equity = reports.find(x=>x.name==='equity_points' && x.pipeline);
const curves=evaluate(equity.pipeline,[{ts:1,curve:{strategy:'same',run_id:'run-a'},equity:100},{ts:2,curve:{strategy:'same',run_id:'run-a'},equity:110},{ts:3,curve:{strategy:'same',run_id:'run-b'},equity:1}]);
assert.equal(curves.length,1); assert.equal(curves[0].points,2); assert.equal(curves[0].last,110);
function curveStats(values, manifest) {
  const query = manifest ? execute('05-backtests.js',{...selected,manifest})
    .find(x=>x.name==='equity_points' && x.pipeline) : equity;
  return evaluate(query.pipeline, values.map((equity,ts) => ({
    ts, equity, curve:{run_id:'run-a',strategy:'main'},
  })).reverse())[0];
}
const zero = curveStats([0,0]);
assert.equal(zero.totalReturnPct,null);
assert.equal(zero.maxDrawdownPct,null);
assert.equal(curveStats([0,10,7]).maxDrawdownPct,-30);
assert.equal(curveStats([100,0]).totalReturnPct,-100);
assert.equal(curveStats([100,0]).maxDrawdownPct,-100);
const fees = curveStats([99,98], {initial_capital:100});
assert.ok(Math.abs(fees.totalReturnPct+2)<1e-8);
assert.equal(fees.maxDrawdownPct,-2);
assert.equal(curveStats([99,120,90], {initial_capital:100}).maxDrawdownPct,-25);
assert.equal(curveStats([99,98], {initial_capital:0}).totalReturnPct,null);
const samples = calls => calls.filter(c => c.name === 'trades' && c.projection);
assert.deepEqual(samples(reports).map(c => [c.filter, c.order, c.limit]), [
  [{run_id:'run-a',strategy:'main'}, {ts:1,source_row:1}, 3],
  [{run_id:'run-a',strategy:'main'}, {ts:-1,source_row:-1}, 3],
]);
assert.deepEqual(samples(execute('05-backtests.js')), []);
assert.equal(execute('05-backtests.js',null).filter(c=>c.name==='trades'||c.name==='equity_points').length,0);
const sweep=execute('06-experiments-and-pbo.js').find(x=>x.pipeline?.[0]?.$match?.kind==='sweep');
const rankings=evaluate(sweep.pipeline,[{kind:'sweep',section:'result',rankable:'True',label:'maintained-label',oos_sharpe:2,oos_trades:40},{kind:'sweep',section:'result',rankable:'False',label:'not-rankable',oos_sharpe:99,oos_trades:1},{kind:'cpcv',section:'result',strategy:'other',median_sharpe:100,total_trades:2}]);
assert.deepEqual(rankings,[{_id:'maintained-label',bestSharpe:2,configs:1,maxTrades:40}]);
console.log('query regressions passed: series isolation, provenance, daily cadence, selected-run isolation, producer-shaped sweep, empty run');
