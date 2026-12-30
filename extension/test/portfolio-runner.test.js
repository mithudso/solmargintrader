import test from 'node:test';
import assert from 'node:assert/strict';
import { MARKETS } from '../src/perps/model.js';
import { closedIndicators, SYMBOLS } from '../src/perps/portfolio-signals.js';
import { createPortfolioRunner } from '../src/perps/portfolio-runner.js';
import { portfolioStore, PORTFOLIO_DB } from '../src/perps/portfolio-store.js';

// Serialize transactions and expose writes only at commit, like native IDB.
// Real IDB is also exercised by the Chrome fixture.
function database() {
  let queue = Promise.resolve();
  const tables = new Map();
  const db = {
    createObjectStore: name => tables.set(name, new Map()),
    close() {},
    transaction(names, mode) {
      let aborted = false;
      const reads = [], writes = [];
      const request = read => {
        const req = {};
        reads.push(() => { req.result = structuredClone(read()); req.onsuccess(); });
        return req;
      };
      const tx = {
        abort() { aborted = true; },
        objectStore(name) {
          assert.ok(names.includes(name));
          const table = tables.get(name);
          return {
            get: key => request(() => table.get(key)),
            getAll: () => request(() => [...table.values()]),
            put(value, key) {
              assert.equal(mode, 'readwrite');
              writes.push(() => table.set(key, structuredClone(value)));
            },
          };
        },
      };
      queue = queue.then(() => {
        while (!aborted && reads.length) reads.shift()();
        if (factory.fail && mode === 'readwrite') { aborted = true; factory.fail = false; }
        if (aborted) { tx.onabort(); return; }
        for (const write of writes) write();
        tx.oncomplete();
      });
      return tx;
    },
  };
  const factory = {
    tables,
    async databases() { return tables.size ? [{ name: PORTFOLIO_DB }] : []; },
    open(name) {
      assert.equal(name, PORTFOLIO_DB);
      const req = { result: db };
      queueMicrotask(() => {
        if (!tables.size) req.onupgradeneeded();
        req.onsuccess();
      });
      return req;
    },
  };
  return factory;
}

const start = 1800000000;
const candles = (from, to) => Array.from({ length: (to - from) / 60 }, (_, i) => ({
  time: from + i * 60, open: 100, high: 101, low: 99, close: 100,
}));

function quote(symbol, time) {
  const terms = { ...MARKETS[symbol], baseBps: MARKETS[symbol].venue === 'GUM' ? 3.5 : 6,
    maxImpactBps: 94, maintenanceBps: 100, carryBps: 0.1, liquidationBps: 75, firstTierCap: 10000,
    maxOrder: 10000, minOrder: 1, maxQty: 25, stepSize: 0.001 };
  const mark = { time, price: 100 };
  return { mark, points: [mark], long: terms, short: terms };
}

function harness() {
  const db = database();
  const h = { db, now: start, reads: [], windows: [] };
  const clock = () => h.now;
  const store = () => portfolioStore(db, clock);
  h.ledger = store();
  h.worker = () => createPortfolioRunner({
    store, clock,
    async snapshot(symbol, signal) {
      h.reads.push({ symbol, signal });
      return quote(symbol, h.now);
    },
    async minutes(symbol, from, to, signal) {
      h.windows.push({ symbol, from, to, signal });
      return candles(from, to);
    },
  });
  return h;
}

test('cold activation and a paused flat book never start a trial or read the market', async () => {
  const { db, worker, reads, ledger } = harness();
  assert.equal(await worker()(), null);
  assert.equal(db.tables.size, 0);
  assert.equal(await ledger.read(), null);
  await assert.rejects(ledger.control(true, 0), /changed/);
  await assert.rejects(ledger.control(false, null), /changed/);
  await assert.rejects(ledger.control('yes', null), /changed/);
  const trial = await ledger.control(true, null);
  assert.ok(trial.running);
  await assert.rejects(ledger.control(true, null), /changed/);
  const paused = await ledger.control(false, trial.epoch);
  assert.equal(paused.running, false);
  assert.equal(await worker()(), null);
  assert.deepEqual(await ledger.read(), paused);
  assert.equal(reads.length, 0);
});

test('alarm and cold start coalesce, reload shares exact closed minutes until the next boundary', async () => {
  const h = harness();
  const tick = h.worker();
  await h.ledger.control(true, null);
  h.now += 30;
  await Promise.all([tick(), tick()]);
  assert.deepEqual(h.reads.map(r => r.symbol), SYMBOLS);
  assert.equal(h.windows.length, SYMBOLS.length);
  assert.equal(new Set([...h.reads, ...h.windows].map(r => r.signal)).size, 1);
  assert.ok(h.windows.every(r => r.from === start - 32 * 900 && r.to === start));
  assert.equal((await h.ledger.read()).lastTick, h.now);
  await h.worker()();
  assert.equal(h.reads.length, SYMBOLS.length, 'duplicate wake did not read quotes again');
  h.now += 30;
  await h.worker()();
  assert.equal(h.windows.length, SYMBOLS.length);
  assert.equal(h.reads.length, 2 * SYMBOLS.length);
  h.now = start + 602;
  await h.worker()();
  assert.equal(h.windows.length, 2 * SYMBOLS.length);
  assert.ok(h.windows.slice(-5).every(r => r.from === start - 32 * 900 && r.to === start + 600));
  h.now += 30;
  const { candles: cache } = await h.ledger.inputs();
  for (const symbol of SYMBOLS) {
    assert.equal(cache[symbol].length, 490);
    for (const step of [600, 900]) assert.ok(closedIndicators(cache[symbol], h.now, step));
  }
});

test('a late commit cannot overwrite another worker, pause or resumed epoch', async () => {
  const h = harness();
  const trial = await h.ledger.control(true, null);
  h.now += 30;
  const before = await h.ledger.inputs();
  await h.worker()();
  h.now += 30;
  const current = await h.ledger.read();
  assert.equal(await h.ledger.commit(before.state, {}, []), null);
  assert.deepEqual(await h.ledger.read(), current);
  const paused = await h.ledger.control(false, trial.epoch);
  await assert.rejects(h.ledger.control(true, trial.epoch), /changed/);
  assert.equal(await h.ledger.commit(current, {}, []), null);
  const resumed = await h.ledger.control(true, paused.epoch);
  assert.equal(await h.ledger.commit(current, {}, []), null);
  assert.equal(resumed.started, trial.started);
  assert.deepEqual(await h.ledger.read(), resumed);
});

test('aborted writes lose both candle cache and ledger changes, then retry the same boundary', async () => {
  const h = harness();
  const run = await h.ledger.control(true, null);
  h.now += 30;
  h.db.fail = true;
  const tick = h.worker();
  await assert.rejects(tick(), /transaction failed/);
  assert.deepEqual(await h.ledger.read(), run);
  assert.deepEqual((await h.ledger.inputs()).candles, {});
  await tick();
  assert.equal((await h.ledger.read()).lastTick, h.now);
  assert.equal(h.windows.length, 2 * SYMBOLS.length);
});

test('foreign strategy revisions cannot be overwritten or trigger market reads', async () => {
  const h = harness();
  const run = await h.ledger.control(true, null);
  const other = { ...run, id: 'a-different-trial' };
  h.db.tables.get('ledger').set('paper', other);
  await assert.rejects(h.worker()(), /Incompatible/);
  await assert.rejects(h.ledger.control(true, null), /Incompatible/);
  assert.equal(h.reads.length, 0);
  assert.deepEqual(h.db.tables.get('ledger').get('paper'), other);
});

test('one stale market and one outage cannot contaminate healthy marks or persist failed candle windows', async () => {
  const reads = [];
  let result;
  const run = createPortfolioRunner({
    store: () => ({
      inputs: async () => ({ state: {}, candles: {} }),
      commit: (_previous, feeds, refreshed) => { result = { feeds, refreshed }; },
    }),
    clock: () => start + 610,
    async snapshot(symbol) {
      if (symbol === 'ETH') throw new Error('private diagnostic');
      return quote(symbol, symbol === 'BTC' ? start : start + 610);
    },
    async minutes(symbol, from, to) {
      reads.push(symbol);
      if (symbol === 'ZEC') throw new Error('private diagnostic');
      const data = candles(from, to);
      if (symbol === 'HYPE') data[50].time += 60;
      return data;
    },
  });
  await run();
  const { feeds, refreshed } = result;
  assert.deepEqual(reads.sort(), ['HYPE', 'SOL', 'ZEC']);
  assert.match(feeds.BTC.issue, /stale/);
  assert.match(feeds.ETH.issue, /unavailable/);
  assert.ok(!JSON.stringify(result).includes('private diagnostic'));
  assert.deepEqual(refreshed.map(r => r.symbol), ['SOL']);
  for (const symbol of ['HYPE', 'ZEC']) {
    assert.ok(feeds[symbol].historyIssue);
    assert.equal(feeds[symbol].snapshot.mark.price, 100);
    assert.deepEqual(feeds[symbol].history, []);
  }
});

test('malformed or partial cached minutes trigger repair without waiting for the next boundary', async () => {
  const h = harness();
  await h.ledger.control(true, null);
  h.now += 30;
  await h.worker()();
  const cache = h.db.tables.get('candles');
  cache.get('ETH').history[4].partial = true;
  cache.get('SOL').history[3].high = NaN;
  cache.get('BTC').history[5].gapBefore = true;
  cache.get('HYPE').history.at(-1).closed = false;
  delete cache.get('ZEC').history[3];
  h.now += 30;
  await h.worker()();
  assert.deepEqual(h.windows.slice(5).map(w => w.symbol).sort(), [...SYMBOLS].sort());
});

const ema = 'pullback-900-guard';
const atr = 'volty-900-flip';
const trialFor = async (ledger, rule) => (await ledger.readHypeStatus()).trials.find(s => s.bots[0].rule === rule);

test('independent HYPE trials run without a main account, share one feed and keep their own epochs', async () => {
  const h = harness();
  const { ledger, reads, windows, worker } = h;
  assert.deepEqual(await ledger.readHypeStatus(), { trials: [], unavailable: [] });
  for (const bad of [null, undefined, 'paper', 'unranked', {}, 17]) {
    await assert.rejects(ledger.controlHypeTrial(bad,true,null), /Unknown HYPE/);
  }
  await assert.rejects(ledger.controlHypeTrial(ema,false,null), /changed/);
  const [one, two] = await Promise.all([
    ledger.controlHypeTrial(ema,true,null), ledger.controlHypeTrial(atr,true,null),
  ]);
  await assert.rejects(ledger.controlHypeTrial(ema,true,null), /changed/);
  assert.equal(await ledger.read(),null);
  h.now += 30;
  const run = worker();
  await Promise.all([run(), run()]);
  assert.deepEqual(reads.map(r => r.symbol), ['HYPE']);
  assert.deepEqual(windows.map(r => r.symbol), ['HYPE']);
  const saved = await trialFor(ledger,ema);
  assert.equal(saved.lastTick,h.now);
  assert.equal(saved.bots[0].mark,100);
  assert.equal((await trialFor(ledger,atr)).lastTick,h.now);
  const paused = await ledger.controlHypeTrial(ema,false,one.epoch);
  await assert.rejects(ledger.controlHypeTrial(ema,true,one.epoch), /changed/);
  h.now += 30;
  await worker()();
  assert.equal(windows.length,1, 'a restarted worker reused complete candles');
  assert.deepEqual(await trialFor(ledger,ema),paused);
  assert.equal((await trialFor(ledger,atr)).lastTick,h.now);
  await ledger.controlHypeTrial(atr,false,two.epoch);
  h.now += 30;
  assert.equal(await run(),null);
  assert.equal(reads.length,2);
  const resumed = await ledger.controlHypeTrial(ema,true,paused.epoch);
  assert.equal(resumed.started,one.started);
  assert.equal(resumed.bots[0].recover,true);
  assert.equal(await ledger.commit(saved,{},[],ema),null);
  assert.deepEqual(await trialFor(ledger,ema),resumed);
  assert.equal(await ledger.read(),null);
});

test('main controls and updates cannot implicitly start, stop, or duplicate HYPE trials', async () => {
  const h = harness();
  const main = await h.ledger.control(true,null);
  assert.equal((await h.ledger.readHypeStatus()).trials.length,0);
  const one = await h.ledger.controlHypeTrial(ema,true,null);
  assert.equal(await h.ledger.commit(one,{},[]),null, 'trial cannot write to primary with coincident start and epoch');
  assert.equal(await h.ledger.commit(main,{},[],ema),null);
  await h.worker()();
  assert.deepEqual(h.reads.map(r => r.symbol), SYMBOLS);
  const paused = await h.ledger.control(false,main.epoch);
  h.now += 30;
  await h.worker()();
  assert.deepEqual(h.reads.map(r => r.symbol), [...SYMBOLS,'HYPE']);
  assert.equal(h.windows.length,SYMBOLS.length);
  assert.deepEqual(await h.ledger.read(), paused);
  const active = await trialFor(h.ledger,ema);
  assert.equal(active.lastTick,h.now);
  const sleeping = await h.ledger.controlHypeTrial(ema,false,active.epoch);
  await h.ledger.control(true,paused.epoch);
  h.now += 30;
  await h.worker()();
  assert.deepEqual(await trialFor(h.ledger,ema),sleeping);
  assert.equal((await h.ledger.read()).lastTick,h.now);
});

test('a swapped or damaged HYPE checkpoint stays untouched while healthy ledgers advance', async () => {
  const h = harness();
  await h.ledger.control(true,null);
  const original = await h.ledger.controlHypeTrial(ema,true,null);
  const other = await h.ledger.controlHypeTrial(atr,true,null);
  const table = h.db.tables.get('ledger');
  for (const invalid of [
    other, null, { ...original, id: 'changed' }, { ...original, lastTick: Number.MAX_VALUE },
    { ...original, recent: [{ symbol: 'ZEC', rule: ema, auto: true }] },
  ]) {
    table.set('hype/' + ema, invalid);
    const { trials, unavailable } = await h.ledger.readHypeStatus();
    assert.deepEqual(unavailable,[ema]);
    assert.equal(trials.length,1);
    await assert.rejects(h.ledger.controlHypeTrial(ema,true,null), /Incompatible/);
    h.now += 30;
    await h.worker()();
    assert.deepEqual(table.get('hype/' + ema),invalid);
    assert.equal((await h.ledger.read()).lastTick,h.now);
    assert.equal((await trialFor(h.ledger,atr)).lastTick,h.now);
  }
});

test('a failure committing one HYPE book does not roll back another', async () => {
  const h = harness();
  await h.ledger.controlHypeTrial(ema,true,null);
  await h.ledger.controlHypeTrial(atr,true,null);
  h.now += 30;
  h.db.fail = true;
  await assert.rejects(h.worker()(), /transaction failed/);
  const ticks = (await h.ledger.readHypeStatus()).trials.map(s => s.lastTick);
  assert.deepEqual(ticks.sort((a,b) => a-b), [0,h.now]);
  await h.worker()();
  assert.ok((await h.ledger.readHypeStatus()).trials.every(s => s.lastTick === h.now));
});

test('news preferences persist only on the paper Auto book and invalidate concurrent ticks', async () => {
  const { ledger } = harness();
  const original = await ledger.control(true, null);
  const changed = await ledger.news(true, original.epoch);
  assert.equal(changed.newsExits, true);
  assert.equal((await ledger.read()).newsExits, true);
  await assert.rejects(ledger.news(false, original.epoch), /Refresh/);
  assert.equal(await ledger.commit(original, {}, []), null);
  assert.equal((await ledger.news(false, changed.epoch)).newsExits, false);
});
