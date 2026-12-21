import test from 'node:test';
import assert from 'node:assert/strict';
import { importSource } from './helpers/import-source.js';
import { MemoryStore } from '../src/storage/memoryStore.js';
import { ConfigStore } from '../src/storage/store.js';
async function worker(extraRuntime = {}, zecTick) {
  const listeners={}, alarms=new Map(), data=new Map(), events=[], logs=[];
  const store = new MemoryStore();
  globalThis.chrome={runtime:{...extraRuntime,onInstalled:{addListener:fn=>listeners.installed=fn},onStartup:{addListener:fn=>listeners.startup=fn},onMessage:{addListener:fn=>listeners.message=fn}},
    storage:{local:{get:async key=>({[key]:data.get(key)}),set:async values=>{for(const [k,v] of Object.entries(values))data.set(k,v);}}},
    alarms:{get:async name=>alarms.get(name),create:async(name,options)=>alarms.set(name,options),clear:async name=>alarms.delete(name),onAlarm:{addListener:fn=>listeners.alarm=fn}},
    action:{setBadgeText:async()=>{},setBadgeBackgroundColor:async()=>{}}};
  globalThis.__workerFixture={store,zecTick};
  const replace=[["import { Store, ConfigStore } from '../storage/store.js';", "import { ConfigStore } from '../storage/store.js'; const Store={open:async()=>globalThis.__workerFixture.store};"]];
  if(zecTick) replace.push(["import { runZecAuto, ZEC_AUTO_ALARM } from '../perps/zec-runner.js';",
    "import { ZEC_AUTO_ALARM } from '../perps/zec-runner.js'; const runZecAuto=globalThis.__workerFixture.zecTick;"]);
  const module=await importSource('src/bg/service-worker.js',{replace,append:'// fixture '+crypto.randomUUID()});
  for(let i=0;i<40;i++) await Promise.resolve();
  return {module,listeners,alarms,data,store,events,logs};
}
test('CDO-536effe7ed worker activation restores all seven missing recurring alarms',async()=>{
  const f=await worker(); assert.deepEqual([...f.alarms.keys()].sort(),['solmargintrader-tick','solmargintrader-manager','solmargintrader-control-room','solmargintrader-soltui-build','solmargintrader-alerts','zec-paper-auto-10x','perps-portfolio-paper-10x'].sort());
  assert.equal(f.alarms.get('zec-paper-auto-10x').periodInMinutes,0.5);
  assert.equal(f.alarms.get('perps-portfolio-paper-10x').periodInMinutes,0.5);
  f.alarms.delete('perps-portfolio-paper-10x');
  f.alarms.delete('zec-paper-auto-10x');
  f.listeners.startup();
  for(let i=0;i<40;i++) await Promise.resolve();
  assert.equal(f.alarms.get('perps-portfolio-paper-10x').periodInMinutes,0.5);
  assert.equal(f.alarms.get('zec-paper-auto-10x').periodInMinutes,0.5);
});
test('paper alarms and cold activation check independent existing ledgers without creating one',async()=>{
  const previous=globalThis.indexedDB;
  let checks=0;
  globalThis.indexedDB={databases:async()=>{checks++;return [];}};
  try {
    const f=await worker();
    assert.equal(checks,2);
    await f.listeners.alarm({name:'zec-paper-auto-10x'});
    assert.equal(checks,3);
    await f.listeners.alarm({name:'perps-portfolio-paper-10x'});
    assert.equal(checks,4);
    await f.listeners.alarm({name:'other'});
    assert.equal(checks,4);
  } finally {
    if(previous===undefined) delete globalThis.indexedDB;
    else globalThis.indexedDB=previous;
  }
});
test('CDO-d17cfbe924 monitor commits one transition when two read passes overlap',async()=>{
  const {module}=await worker(); const configStore=new ConfigStore(null), store=new MemoryStore(); let state='up',release,entered;
  const barrier=new Promise(resolve=>entered=resolve), gate=new Promise(resolve=>release=resolve); let block=false;
  const deps={configStore,store,clock:()=>1000,soltui:{request:async()=>{
    if(block){entered();await gate;}
    return {ok:true,command:'suite',error:null,result:{schema_version:1,capability:'control-room-v1',status:{state:'running',ui_url:'http://127.0.0.1:57927'},health:{schema_version:1,overall:state,ready:state==='up',components:{manager:{state}}}}};
  }}};
  const notices=[]; await module.runControlRoomMonitor({deps,notify:async a=>notices.push(a)}); state='down'; block=true;
  const first=module.runControlRoomMonitor({deps,notify:async a=>notices.push(a)}); await barrier;
  const second=module.runControlRoomMonitor({deps,notify:async a=>notices.push(a)}); release(); await Promise.all([first,second]);
  assert.equal(notices.length,1,'overlap must not duplicate transition notifications');
});
test('CDO-9ca6f8975f alarm failures emit fixed safe diagnostics and a durable code',async()=>{
  const f=await worker(), errors=[], original=console.error;
  chrome.storage.local.get=async()=>{throw new Error('synthetic-secret-must-not-leak');}; console.error=(...args)=>errors.push(args);
  try{await f.listeners.alarm({name:'solmargintrader-manager'});for(let i=0;i<40;i++)await Promise.resolve();}
  finally{console.error=original;}
  assert.ok(errors.length);assert.ok(!JSON.stringify(errors).includes('synthetic-secret'));
  assert.ok((await f.store.recentEvents()).some(e=>e.type==='background-failure'&&e.operation==='manager-poll'));
});
test('simultaneous manager wakes make one native request and distinguish a lost host from a code failure', async () => {
  const saved = { fetch: globalThis.fetch, error: console.error, info: console.info };
  const errors = [], infos = [];
  let calls = 0;
  globalThis.fetch = async () => ({ ok: true, text: async () => 'fixture' });
  console.error = (...args) => errors.push(args);
  console.info = (...args) => infos.push(args);
  try {
    const f = await worker({
      getURL: path => 'chrome-extension://fixture/' + path,
      connectNative() { calls++; throw new Error('private transport detail'); },
    });
    const alarm = () => f.listeners.alarm({ name: 'solmargintrader-manager' });
    await Promise.all([alarm(), alarm()]);
    assert.equal(calls, 1);
    assert.deepEqual(errors, []);
    assert.equal(infos.length, 1);
    const [event] = await f.store.recentEvents();
    assert.equal(event.type, 'background-deferred');
    assert.equal(event.operation, 'manager-poll');
    assert.match(event.reason, /SolTUI native host/);
    assert.equal(f.data.get('browserManager').running, false);
    await alarm();
    assert.equal(calls, 2, 'only the next scheduled wake polls again');
    assert.equal(infos.length, 1);
    assert.doesNotMatch(JSON.stringify([infos, event]), /private transport/);
  } finally {
    globalThis.fetch = saved.fetch; console.error = saved.error; console.info = saved.info;
  }
});
test('ZEC paper defers unavailable public reads, records each change and still reports unexpected errors', async () => {
  const saved = { error: console.error, info: console.info }, errors = [], infos = [];
  let failure;
  const f = await worker({}, async () => { if (failure) throw failure; });
  console.error = (...args) => errors.push(args);
  console.info = (...args) => infos.push(args);
  try {
    const alarm = () => f.listeners.alarm({ name: 'zec-paper-auto-10x' });
    failure = Object.assign(new TypeError('private request detail'), { code: 'market_network_unavailable' });
    await alarm();
    await alarm();
    assert.equal(infos.length, 1);
    assert.deepEqual(errors, []);
    const [event] = await f.store.recentEvents();
    assert.equal(event.type, 'background-deferred');
    assert.equal(event.operation, 'zec-paper');
    assert.match(event.reason, /GUM/);
    failure = null;
    await alarm();
    failure = Object.assign(new Error('private network detail'), { code: 'market_network_unavailable' });
    await alarm();
    assert.equal(infos.length, 2, 'a new outage after success is reported');
    failure = Object.assign(new Error('private permission detail'), { code: 'market_permission_required' });
    await alarm();
    assert.match((await f.store.recentEvents())[0].reason, /site access/i);
    failure = new Error('GUM mark, funding or maintenance fields are unavailable.');
    await alarm();
    assert.match((await f.store.recentEvents())[0].reason, /missing or stale/);
    failure = new TypeError('private code detail');
    await alarm();
    assert.deepEqual(errors, [['[smt] background operation failed', 'zec-paper', 'TypeError']]);
    assert.doesNotMatch(JSON.stringify([errors, infos, await f.store.recentEvents()]), /private/);
  } finally { console.error = saved.error; console.info = saved.info; }
});
test('a retired worker cannot start another manager request or ZEC read', async () => {
  let reads = 0, gets = 0;
  const f = await worker({ id: 'live-fixture' }, async () => {
    if (++reads > 1) {
      delete chrome.runtime;
      throw new Error('Extension context invalidated.');
    }
  });
  await f.listeners.alarm({ name: 'zec-paper-auto-10x' });
  chrome.storage.local.get = async () => { gets++; throw new Error('Extension context invalidated.'); };
  await f.listeners.alarm({ name: 'solmargintrader-manager' });
  await f.listeners.alarm({ name: 'zec-paper-auto-10x' });
  assert.equal(reads, 2, 'only the cold wake and the in-flight read ran');
  assert.equal(gets, 0);
  assert.deepEqual(await f.store.recentEvents(), []);
  chrome.runtime = { id: 'live-fixture' };
  await assert.rejects(f.module.chromeDeps({ openStore: async () => {
    delete chrome.runtime;
    return f.store;
  } }), /Extension context invalidated/);
});
test('files changed under the loaded extension are a quiet notice with a reload request, never an error entry',async()=>{
  // The packaged files read one way when the worker starts and another way afterwards, as after an update on disk.
  let body='loaded'; const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>({ok:true,text:async()=>body});
  const errors=[], infos=[], originalError=console.error, originalInfo=console.info;
  try{
    // getURL exists when the worker takes its baseline, as it does in Chrome.
    const fresh=await worker({getURL:path=>`chrome-extension://fixture/${path}`,connectNative:()=>{throw new Error('no native host in this test');}});
    console.error=(...args)=>errors.push(args); console.info=(...args)=>infos.push(args);
    body='changed on disk';
    await fresh.listeners.alarm({name:'solmargintrader-manager'});
    for(let i=0;i<80;i++)await Promise.resolve();
    await new Promise(resolve=>setTimeout(resolve,20));
    assert.deepEqual(errors,[],'a changed source must not be logged as an error');
    assert.equal(infos.length,1);
    assert.match(String(infos[0][0]),/files on disk changed since it was loaded; it reloads itself when idle/);
    const events=await fresh.store.recentEvents();
    assert.ok(events.some(e=>e.type==='source-changed'&&e.operation==='manager-poll'));
    assert.ok(!events.some(e=>e.type==='background-failure'));
  } finally { console.error=originalError; console.info=originalInfo; globalThis.fetch=originalFetch; }
});
test('a packaged file that cannot be read mid-update is the same quiet notice as a changed one',async()=>{
  let fail=false; const originalFetch=globalThis.fetch;
  globalThis.fetch=async()=>{ if(fail) throw new TypeError('Failed to fetch'); return {ok:true,text:async()=>'loaded'}; };
  const errors=[], infos=[], originalError=console.error, originalInfo=console.info;
  try{
    const fresh=await worker({getURL:path=>`chrome-extension://fixture/${path}`,connectNative:()=>{throw new Error('no native host in this test');}});
    console.error=(...args)=>errors.push(args); console.info=(...args)=>infos.push(args);
    fail=true;
    await fresh.listeners.alarm({name:'solmargintrader-manager'});
    for(let i=0;i<80;i++)await Promise.resolve();
    await new Promise(resolve=>setTimeout(resolve,20));
    assert.deepEqual(errors,[]); assert.equal(infos.length,1);
    assert.ok(!(await fresh.store.recentEvents()).some(e=>e.type==='background-failure'));
  } finally { console.error=originalError; console.info=originalInfo; globalThis.fetch=originalFetch; }
});
test('a real failure names its class or a fixed sentence, never the message itself',async()=>{
  const originalError=console.error;
  for(const [thrown,expected] of [[new Error('synthetic-secret-must-not-leak'),'Error'],[new TypeError('synthetic-secret-must-not-leak'),'TypeError'],[new Error('browser identity integrity failed'),'browser identity integrity failed']]){
    const f=await worker(), errors=[]; console.error=(...args)=>errors.push(args);
    f.data.set('browserManager',{});
    chrome.storage.local.get=async()=>{throw thrown;};
    try{await f.listeners.alarm({name:'solmargintrader-manager'});for(let i=0;i<40;i++)await Promise.resolve();}
    finally{console.error=originalError;}
    assert.ok(!JSON.stringify(errors).includes('synthetic-secret'));
    assert.deepEqual(errors.at(-1),['[smt] background operation failed','manager-poll',expected]);
    assert.ok((await f.store.recentEvents()).some(e=>e.type==='background-failure'&&e.operation==='manager-poll'&&e.reason===expected));
  }
});
test('CDO-7947b7c6b5 actual installed listener forwards update details and preserves owner KILL',async()=>{
  const f=await worker(); f.data.set('runtime',{armed:true,killSwitch:true});f.data.set('config',{mode:'full-auto'});
  await f.listeners.installed({reason:'update',previousVersion:'fixture-old'}); for(let i=0;i<50;i++)await Promise.resolve();
  assert.equal(f.data.get('runtime').armed,false);assert.equal(f.data.get('runtime').killSwitch,true);assert.equal(f.data.get('config').mode,'full-auto');
  assert.ok((await f.store.recentEvents()).some(e=>e.type==='updated'&&e.previousVersion==='fixture-old'));
});
