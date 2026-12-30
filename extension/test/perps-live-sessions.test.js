import test from 'node:test';
import assert from 'node:assert/strict';
import { runCommand } from '../src/core/commands.js';
import { exclusiveSessions } from '../src/bg/monitor-sessions.js';
import { createPerpsSessions } from '../src/perps/live-sessions.js';
import { createOrderLog } from '../src/perps/order-log.js';
import { hints } from '../src/perps/live-auto.js';
import { gumTerms } from '../src/perps/market.js';

const t = 1800000000, HOUR = 3600;
const url = 'chrome-extension://example/src/ui/paper-monitor.html';
const monitor = { id: 'example', url, documentId: 'monitor', frameId: 0, tab: { id: 3, active: true } };
const dashboard = { ...monitor, url: 'chrome-extension://example/src/perps/portfolio.html', documentId: 'desk', tab: { id: 4, active: true } };
const viewer = { ...monitor, url: 'chrome-extension://example/src/perps/activity.html', documentId: 'viewer', tab: { id: 5 } };
const LEGACY = 'perpsLiveCheckpoint';
const address = 'a'.repeat(44);
const catalog = (symbol, timestamp) => [{ symbol, status: 'active', pubkey: address, timestamp, markPrice: 100, maxLeverage: 25,
  takerFeeBps: 4, liquidationFeeBps: 75, stepSize: 0.1, openInterest: 400, maxMarketOpenInterest: 5000, maxAccountPositionNotional: 5000,
  riskTiers: [{ maintenanceMarginRatioBps: 50, notionalCap: 5000, maxLeverage: 25 }],
  orderLimitConfig: { market: { minOrderQty: 0.1, maxOpenOrderQty: 50, maxCloseOrderQty: 50,
    minOrderNotional: 5, maxOpenOrderNotional: 5000, maxCloseOrderNotional: 5000 } } }];
const plan = symbol => ({ market: 'GUM:' + symbol, symbol, rule: 'tv.signal', planId: symbol.charCodeAt(0).toString(16).repeat(16) });
const row = (coin, patch) => ({ coin, side: 'long', entry: 100, entryText: '$100.00', mark: 100, bust: 90.5, leverage: 10,
  collateral: '$10.00', collateralUsd: 10, size: '$100.001 ' + coin, sizeBase: '1', sizeUsd: 100, ...patch });
// What release 0.70 left behind after an interrupted hold.
const interrupted = (coin, patch) => ({ ...plan(coin), id: 'old-session-' + coin, phase: 'holding', entries: 1, used: 1, confirmedEntries: 1,
  collateral: '10', entryDeadline: (t + 80000) * 1000, message: 'Watching long from $100.00.',
  holding: { side: 'long', entry: 100, opened: (t - 5000) * 1000, sizeBase: '1' }, ...patch });
const filled = (coin, at = (t - 5000) * 1000) => ({ at, action: 'open', side: 'long', symbol: coin, rule: 'tv.signal', result: 'opened',
  events: ['requested', 'submit', 'clicked', 'opened'].map(code => ({ at, code })) });

// The worker's own 12 s page deadline must not keep this process alive.
const wait = globalThis.setTimeout;
globalThis.setTimeout = (callback, ms) => {
  const timer = wait(callback, ms);
  return ms > 1000 ? timer.unref() : timer;
};

// One worker, one wallet and a separate Jupiter tab for each coin.
function desk(data = {}) {
  let ids = 0;
  // The fixture advances in whole seconds, as the monitor's own clock does.
  const f = { data, time: t * 1000, setBack: 0, price: {}, positions: {}, tabs: new Map(), presses: [], sent: [], frozen: new Set(), kept: new Map(), contexts: [monitor, dashboard] };
  const deps = {
    now: () => f.time, uptime: () => f.time + f.setBack, uuid: () => 'session-0000000000' + ++ids,
    runtime: { id: 'example', getURL: path => 'chrome-extension://example/' + path,
      getContexts: async ({ documentIds }) => f.contexts.filter(c => documentIds.includes(c.documentId))
        .map(c => ({ documentId: c.documentId, tabId: c.tab.id, frameId: 0 })) },
    configStore: { getRuntime: async () => ({ stopGeneration: 3, killSwitch: false }), get: async () => ({ killSwitch: false }) },
    storage: {
      async get(keys) {
        if (f.storageFailure) throw new Error('private-text');
        if (f.slow) await new Promise(done => f.slow.push(done));
        if (keys === null) f.listings = (f.listings ?? 0) + 1;
        const wanted = keys === null ? Object.keys(data) : [keys].flat();
        return structuredClone(Object.fromEntries(wanted.filter(k => Object.hasOwn(data, k)).map(k => [k, data[k]])));
      },
      async set(update) {
        if (f.writeFailure === true || Object.keys(update).some(key => key.endsWith(f.writeFailure))) throw new Error('private-text');
        Object.assign(data, structuredClone(update));
      },
      remove: async key => { delete data[key]; },
    },
    windows: { update: async () => {} },
    tabs: {
      onRemoved: { addListener(callback) { (f.removed ??= []).push(callback); } },
      get: async id => ({ id, active: true, windowId: 7, status: 'complete',
        url: f.tabs.has(id) ? f.tabs.get(id).url : id === 4 ? dashboard.url : url }),
      create: async ({ url }) => {
        if (f.opening) await f.opening;
        const id = 20 + f.tabs.size;
        f.tabs.set(id, { url, coin: url.split('-').at(-1) });
        return { id };
      },
      async update(id, { active, autoDiscardable }) {
        if (active) f.front = id;
        else f.kept.set(id, !autoDiscardable);
        return { id, windowId: 7 };
      },
      async sendMessage(id, msg) {
        const { coin } = f.tabs.get(id);
        f.sent.push([coin, msg.action]);
        assert.equal(msg.symbol, coin);
        if (f.frozen.has(coin)) return new Promise(() => {});
        if (msg.action === 'bind') return { ok: true, bound: true };
        if (msg.action === 'read') return { ok: true, wallet: '8HkS…4kPz', position: structuredClone(f.positions[coin] ?? null), balance: 100, side: 'long' };
        if (!['open', 'close'].includes(msg.action)) return { ok: true };
        if (f.stuck === coin) return new Promise(() => {});
        if (f.gone === coin) throw new Error('Could not establish connection. Receiving end does not exist.');
        const stages = msg.action === 'open' ? ['submit'] : ['quick', 'confirm'];
        for (const stage of stages) {
          const other = [...f.tabs].find(([, tab]) => tab.coin !== coin);
          if (other) assert.equal((await f.send({ action: 'permit', stage, id: msg.permit }, f.venue(other[1].coin))).permitted, false, 'another coin’s tab cannot use this permit');
          if (!(await f.send({ action: 'permit', stage, id: msg.permit }, f.venue(coin))).permitted) return { ok: false, reason: 'session_stopped' };
        }
        f.presses.push(coin + ' ' + msg.action + (f.front === id ? '' : ' behind another tab'));
        return { ok: true, clicked: true };
      },
    },
    monitorSignal: async ({ market, rule, planId }) => ({ market, id: rule, planId, at: f.time / 1000, address, eligible: true, tradable: true,
      interval: HOUR, bar: Math.floor(f.time / 1000 / HOUR) * HOUR - HOUR, side: 'long', stop: 0.03, target: 0.06, hold: 86400, on_flat: false }),
    exitPrices: async symbol => ({ mark: { time: f.time / 1000, price: f.price[symbol] ?? 100 } }),
    snapshot: async (symbol, abort, market) => {
      const at = f.time / 1000;
      const { terms } = gumTerms(symbol, catalog(symbol, at), { symbol, rateBps1h: 0, fundingUpdateTimestamp: at }, at, market);
      return { mark: { time: at, price: f.price[symbol] ?? 100 }, long: terms, short: terms };
    },
    grace: 20,
  };
  f.restart = () => { f.sessions = createPerpsSessions(deps); };
  f.restart();
  f.venue = (coin, side = 'long') => ({ id: 'example', url: 'https://jup.ag/perps/' + side + '/USDC-' + coin, documentId: 'jup-' + coin, frameId: 0,
    tab: { id: [...f.tabs].findLast(([, tab]) => tab.coin === coin)[0] } });
  f.send = (args, from = monitor) => runCommand({ name: 'perpsLiveAuto', args, deps: { store: {}, perpsLive: f.sessions, sender: from } });
  f.start = (coin, patch) => f.send({ ...plan(coin), action: 'start', route: 'page', collateral: '10', entries: 1, confirmed: true, ...patch });
  f.tick = (seconds = 5, from = monitor) => { f.time += seconds * 1000; return f.send({ action: 'tick' }, from); };
  // The owner reviews an interrupted holding and turns its exits on again.
  f.resume = async coin => {
    const { id, exitReview } = (await f.read())[coin];
    f.positions[coin] = row(coin);
    await f.send({ action: 'start', id, confirmed: true, exitOnly: exitReview });
    await f.tick();
    await f.tick();
    assert.equal((await f.read())[coin].phase, 'holding');
  };
  f.read = async (from = monitor) => Object.fromEntries((await f.send({ action: 'status' }, from)).sessions.map(s => [s.symbol, s]));
  // Fill the order the session just pressed and let it confirm the position.
  f.hold = async coin => {
    await f.start(coin);
    await f.tick();
    f.positions[coin] = row(coin);
    await f.tick();
    assert.equal((await f.read())[coin].phase, 'holding');
  };
  return f;
}

test('the backup timer only drives an overdue live session in the original worker', async t => {
  const timers = [];
  const schedule = globalThis.setTimeout;
  t.mock.method(globalThis, 'setTimeout', (callback, ms) => ms === 10000
    ? timers.push(callback) : schedule(callback, ms));
  const f = desk();
  const wake = async () => { timers.shift()(); await new Promise(resolve => setImmediate(resolve)); };
  await f.start('ZEC');
  assert.equal(timers.length, 1);
  await f.tick(5);
  const sent = f.sent.length;
  f.time += 5000;
  await wake();
  assert.equal(f.sent.length, sent, 'a recent page check wins');
  f.time += 10000;
  await wake();
  assert.ok(f.sent.length > sent);
  assert.equal(f.presses.length, 1);
  f.contexts = [];
  f.time += 10000;
  await wake();
  assert.equal((await f.read()).ZEC.phase, 'blocked');
  await wake();
  assert.equal(timers.length, 0);
  f.restart();
  await f.read();
  assert.equal(timers.length, 0);
  assert.equal(f.presses.length, 1);
});

test('an interrupted trade from an earlier release blocks only its own coin', async () => {
  const f = desk({ [LEGACY]: interrupted('ZEC'), perpsOrderLog: [filled('ZEC')] });
  const saved = structuredClone(f.data[LEGACY]);
  const before = await f.read();
  assert.equal(before.ZEC.phase, 'blocked');
  assert.equal(before.ZEC.exitReview.sizeBase, '1');
  // A new ZEC trade stays closed until the owner resolves the old one.
  assert.equal((await f.start('ZEC')).sessions.length, 1);
  assert.equal(f.tabs.size, 0);

  const started = await f.start('JUP');
  assert.deepEqual(started.sessions.map(s => [s.symbol, s.phase]), [['JUP', 'starting'], ['ZEC', 'blocked']]);
  assert.equal(started.symbol, 'JUP');
  await f.tick();
  f.positions.JUP = row('JUP');
  await f.tick();
  assert.deepEqual(f.presses, ['JUP open']);
  assert.equal(f.data[LEGACY + '.JUP'].phase, 'holding');
  assert.deepEqual(f.data[LEGACY], saved, 'the old record is not touched or moved');

  // The old holding can still be recovered while JUP is held.
  await f.resume('ZEC');
  const both = await f.read();
  assert.deepEqual([both.JUP.phase, both.ZEC.phase], ['holding', 'holding']);
  assert.equal(f.data[LEGACY].symbol, 'ZEC');
  f.price.ZEC = 96;
  await f.tick();
  assert.deepEqual(f.presses, ['JUP open', 'ZEC close']);
  f.positions.ZEC = null;
  await f.tick();
  await f.tick();
  assert.equal(f.data[LEGACY], undefined);
  assert.equal((await f.read()).JUP.phase, 'holding');
});

test('two coins trade side by side and each exit closes only its own position', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  assert.deepEqual(Object.keys(f.data).filter(k => k.startsWith(LEGACY)).sort(), [LEGACY + '.JUP', LEGACY + '.ZEC']);
  assert.equal((await f.start('JUP')).sessions.length, 2, 'one session per coin');
  assert.equal(f.tabs.size, 2);
  f.price.JUP = 107;
  await f.tick();
  assert.deepEqual(f.presses, ['ZEC open', 'JUP open', 'JUP close']);
  f.positions.JUP = null;
  await f.tick();
  await f.tick();
  const { JUP, ZEC } = await f.read();
  assert.deepEqual([JUP.phase, ZEC.phase], ['stopped', 'holding']);
  assert.equal(f.data[LEGACY + '.JUP'], undefined);
  // The same coin is free again.
  assert.equal((await f.start('JUP')).symbol, 'JUP');
  assert.equal(f.tabs.size, 3);
});

test('a dashboard profile and a monitor strategy share the one session of their coin', async () => {
  const f = desk();
  const profile = { action: 'start', route: 'page', symbol: 'ZEC', rule: 'channel-600-guard', collateral: '10', entries: 1, confirmed: true };
  assert.equal((await f.send(profile, dashboard)).phase, 'starting');
  const again = await f.start('ZEC');
  assert.deepEqual(again.sessions.map(s => [s.symbol, s.market, s.owner]), [['ZEC', undefined, false]]);
  assert.equal(f.tabs.size, 1);
  await f.start('JUP');
  assert.equal((await f.send(profile, dashboard)).sessions.length, 2);
  assert.equal(f.tabs.size, 2);
});

test('a Jupiter tab reaches only its own session and its heartbeat drives the others', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  const reply = await f.tick(5, f.venue('ZEC'));
  assert.equal(reply.symbol, 'ZEC');
  assert.equal(reply.sessions, undefined, 'the page never learns about another session');
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(f.sent.slice(-4).filter(([, action]) => action === 'read').map(([coin]) => coin).sort(), ['JUP', 'ZEC']);
  await f.send({ action: 'stop' }, f.venue('ZEC'));
  const after = await f.read();
  assert.deepEqual([after.ZEC.phase, after.JUP.phase], ['blocked', 'holding']);
  // The tab of an ended session has no session to reach.
  await assert.rejects(f.tick(5, f.venue('ZEC')), /own tab/);
  assert.equal((await f.send({ action: 'permit', stage: 'quick', id: 'x' }, f.venue('ZEC'))).permitted, false);
});

test('a frozen Jupiter tab does not slow the checks of another coin', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  f.frozen.add('ZEC');
  f.price.JUP = 96;
  const began = Date.now();
  const reply = await f.tick();
  assert.ok(Date.now() - began < 2000, 'the heartbeat must not wait for the frozen tab');
  assert.deepEqual(f.presses.slice(2), ['JUP close']);
  assert.equal(reply.sessions.length, 2);
  f.positions.JUP = null;
  await f.tick();
  await f.tick();
  assert.equal((await f.read()).JUP.phase, 'stopped');
});

test('an entry waits for another coin’s unconfirmed order, an exit never waits', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.start('JUP');
  await f.tick();
  assert.equal((await f.read()).JUP.phase, 'opening');
  await f.start('HYPE');
  f.price.ZEC = 96;
  await f.tick();
  assert.deepEqual(f.presses, ['ZEC open', 'JUP open', 'ZEC close']);
  const waiting = (await f.read()).HYPE;
  assert.equal(waiting.phase, 'waiting');
  assert.equal(waiting.used, 0);
  assert.match(waiting.message, /another coin/i);
  f.positions.JUP = row('JUP');
  f.positions.ZEC = null;
  await f.tick();
  await f.tick();
  await f.tick();
  assert.equal(f.presses.at(-1), 'HYPE open');
});

test('an entry waits for the unconfirmed order of a session that has ended', async () => {
  const f = desk();
  await f.start('ZEC');
  await f.start('HYPE');
  // The ZEC tab stops answering during its press. That order may have been sent.
  f.gone = 'ZEC';
  await f.tick();
  assert.equal((await f.read()).ZEC.phase, 'blocked');
  await f.tick();
  const { HYPE } = await f.read();
  assert.deepEqual([HYPE.phase, HYPE.used, f.presses], ['waiting', 0, []]);
  assert.match(HYPE.message, /another coin/);
  // An order gets 90 seconds to confirm. The wait ends with them.
  while (f.time < (t + 90) * 1000) await f.tick();
  assert.deepEqual(f.presses, []);
  await f.tick();
  assert.deepEqual(f.presses, ['HYPE open']);

  // The owner can end the wait by checking Jupiter and clearing the record.
  const g = desk();
  await g.start('ZEC');
  await g.start('HYPE');
  g.gone = 'ZEC';
  await g.tick();
  await g.send({ action: 'clear', confirmed: true, id: (await g.read()).ZEC.id });
  await g.tick();
  assert.deepEqual(g.presses, ['HYPE open']);

  // An earlier worker may have sent an order that this one did not see. A clock
  // that was set back since then cannot prolong the wait.
  for (const key of [LEGACY, LEGACY + '.ZEC']) for (const at of [t, t + HOUR]) {
    const intent = { action: 'open', side: 'long', price: 100, reason: 'Selected long signal', at: at * 1000, expires: at * 1000 + 12000 };
    const h = desk({ [key]: interrupted('ZEC', { phase: 'opening', confirmedEntries: 0, holding: undefined, intent }) });
    await h.start('HYPE');
    while (!h.presses.length && h.time < (t + 200) * 1000) await h.tick();
    const seconds = h.time / 1000 - t;
    assert.ok(seconds >= 90 && seconds <= 100, key + ' ' + seconds);
  }

  // An order that never went to Jupiter holds nothing back.
  const n = desk();
  await n.start('ZEC');
  await n.start('HYPE');
  n.writeFailure = 'ZEC';
  await n.tick();
  await n.tick();
  assert.deepEqual(n.presses, ['HYPE open']);

  // The 90 seconds run from the request, not from the end of its session.
  const e = desk();
  await e.start('ZEC');
  await e.tick();
  while (e.time < (t + 60) * 1000) await e.tick();
  await e.send({ action: 'stop' });
  await e.start('HYPE');
  while (e.presses.length < 2 && e.time < (t + 200) * 1000) await e.tick();
  assert.ok(e.time >= (t + 90) * 1000 && e.time <= (t + 105) * 1000, String(e.time / 1000 - t));

  // A clock that is set back cannot prolong the wait. One that is corrected
  // again cannot end it early.
  const b = desk();
  await b.start('ZEC');
  b.gone = 'ZEC';
  await b.tick();
  b.time -= HOUR * 1000;
  b.setBack = HOUR * 1000;
  await b.start('HYPE');
  while (!b.presses.length && b.time < (t - HOUR + 200) * 1000) await b.tick();
  assert.ok(b.time >= (t - HOUR + 90) * 1000 && b.time <= (t - HOUR + 105) * 1000, String(b.time / 1000 - t + HOUR));
  const c = desk();
  await c.start('ZEC');
  c.gone = 'ZEC';
  await c.tick();
  for (const change of [-HOUR, HOUR]) {
    c.time += change * 1000;
    c.setBack -= change * 1000;
    await c.start('HYPE');
    for (let i = 0; i < 3; i++) await c.tick();
    assert.match((await c.read()).HYPE.message, /another coin/);
    await c.send({ action: 'stop', symbol: 'HYPE' });
  }
  assert.deepEqual(c.presses, []);
});

test('exits due on two coins at once go out in turn, each with its own tab in front', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  f.price.ZEC = f.price.JUP = 96;
  await f.tick();
  assert.equal(f.presses.length, 3);
  const [first] = f.presses[2].split(' '), second = first === 'ZEC' ? 'JUP' : 'ZEC';
  const waiting = (await f.read())[second];
  assert.equal(waiting.phase, 'holding');
  assert.match(waiting.message, /Exit due: stop loss\. Another coin/);
  // The first order is still unconfirmed and the price came back. Neither holds the exit up.
  f.price.ZEC = f.price.JUP = 100;
  await f.tick();
  assert.deepEqual(f.presses.slice(2), [first + ' close', second + ' close']);
});

test('a press stuck in a frozen tab holds back an exit on another coin for five seconds at most', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  f.stuck = 'ZEC';
  f.price.ZEC = 96;
  void f.tick();
  await new Promise(resolve => setTimeout(resolve, 5));
  assert.equal((await f.read()).ZEC.phase, 'closing');
  f.price.JUP = 96;
  await f.tick(3);
  assert.equal((await f.read()).JUP.phase, 'holding');
  await f.tick(3);
  assert.deepEqual(f.presses.slice(2), ['JUP close']);
});

test('the monitor tab stays loaded until its last session ends', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  assert.deepEqual([...f.kept], [[20, true], [3, true], [21, true]]);
  await f.send({ action: 'stop', symbol: 'ZEC' });
  assert.deepEqual([...f.kept], [[20, false], [3, true], [21, true]]);
  await f.send({ action: 'stop' });
  assert.deepEqual([...f.kept], [[20, false], [3, false], [21, false]]);
  for (const end of [g => g.send({ action: 'stop' }), g => g.sessions.stop('Emergency stop, disarm or reset.')]) {
    const g = desk();
    await g.hold('ZEC');
    await g.hold('JUP');
    await end(g);
    assert.deepEqual([...g.kept], [[20, false], [3, false], [21, false]], 'sessions that end together');
  }
  // A session that ends before its Jupiter page answers lets go of it as well.
  const h = desk();
  await h.hold('ZEC');
  await h.start('JUP');
  await h.send({ action: 'stop', symbol: 'ZEC' });
  assert.equal(h.kept.get(3), true);
  await h.send({ action: 'stop', symbol: 'JUP' });
  assert.equal(h.kept.get(3), false);
});

test('Stop ends the named session, one coin or every session of its own page', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.start('JUP');
  await f.start('HYPE');
  const { JUP } = await f.read();
  await f.send({ action: 'stop', id: JUP.id });
  let now = await f.read();
  assert.deepEqual([now.JUP.phase, now.HYPE.phase, now.ZEC.phase], ['stopped', 'starting', 'holding']);
  await f.send({ action: 'stop', symbol: 'HYPE' });
  now = await f.read();
  assert.deepEqual([now.HYPE.phase, now.ZEC.phase], ['stopped', 'holding']);
  await f.send({ action: 'stop' }, dashboard);
  assert.equal((await f.read()).ZEC.phase, 'holding', 'another page cannot stop it');
  await f.send({ action: 'stop' });
  assert.equal((await f.read()).ZEC.phase, 'blocked');

  const g = desk();
  await g.hold('ZEC');
  await g.start('JUP');
  assert.equal(g.sessions.active(), true);
  await g.sessions.stop('Emergency stop, disarm or reset.');
  now = await g.read();
  assert.deepEqual([now.ZEC.phase, now.JUP.phase], ['blocked', 'stopped']);
  assert.equal(g.sessions.active(), false);
});

test('a stop or clear that matches no session leaves a resumed holding of an earlier release alone', async () => {
  const f = desk({ [LEGACY]: interrupted('ZEC'), perpsOrderLog: [filled('ZEC')] });
  await f.resume('ZEC');
  const { message } = (await f.read()).ZEC;
  const check = async why => {
    const { ZEC } = await f.read();
    assert.deepEqual([ZEC.phase, ZEC.message], ['holding', message], why);
  };
  for (const named of [{ symbol: 'JUP' }, { id: 'ended' }, { id: 'ended', symbol: 'JUP' }]) {
    await f.send({ action: 'stop', ...named });
    await check('stop ' + JSON.stringify(named));
  }
  await assert.rejects(f.send({ action: 'clear', confirmed: true, id: 'ended' }), /reconciliation/);
  await check('clear');
  // Stop while the start on the other coin still reads the saved records.
  f.slow = [];
  const starting = f.start('JUP'), stopping = f.send({ action: 'stop', symbol: 'JUP' });
  const release = f.slow;
  f.slow = null;
  for (const done of release) done();
  await Promise.all([starting, stopping]);
  assert.equal(f.tabs.size, 1);
  await check('stop during a start');
  f.price.ZEC = 96;
  await f.tick();
  assert.deepEqual(f.presses, ['ZEC close']);
});

test('a heartbeat leaves a session alone until its Jupiter tab is open', async () => {
  const f = desk();
  await f.hold('ZEC');
  let open;
  f.opening = new Promise(resolve => { open = resolve; });
  const starting = f.start('JUP');
  await new Promise(resolve => setImmediate(resolve));
  await f.tick();
  open();
  await starting;
  const { ZEC, JUP } = await f.read();
  assert.deepEqual([ZEC.phase, JUP.phase], ['holding', 'starting']);
});

test('the exits of a held coin can be resumed after a restart, by one session only', async () => {
  const f = desk();
  await f.hold('ZEC');
  f.restart();
  await f.resume('ZEC');
  assert.equal(f.tabs.size, 2);
  f.price.ZEC = 96;
  await f.tick();
  assert.deepEqual(f.presses, ['ZEC open', 'ZEC close']);

  // Only a return to an earlier release can leave two records for one coin.
  const g = desk({ [LEGACY]: interrupted('ZEC'), [LEGACY + '.ZEC']: interrupted('ZEC', { id: 'newer' }), perpsOrderLog: [filled('ZEC')] });
  const { sessions } = await g.send({ action: 'status' });
  g.positions.ZEC = row('ZEC');
  for (const { id, exitReview } of sessions) await g.send({ action: 'start', id, confirmed: true, exitOnly: exitReview });
  assert.equal(g.tabs.size, 1);
  await assert.rejects(g.send({ action: 'start', id: 'unknown', confirmed: true, exitOnly: sessions[0].exitReview }), /Cannot verify/);
});

test('sessions of this page lead, then unresolved records, other pages and results', async () => {
  const f = desk({ [LEGACY]: interrupted('ZEC') });
  await f.send({ action: 'start', route: 'page', symbol: 'SOL', rule: 'channel-600-guard', collateral: '10', entries: 1, confirmed: true }, dashboard);
  await f.start('NEAR');
  await f.start('JUP');
  await f.send({ action: 'stop', symbol: 'JUP' });
  const order = async from => (await f.send({ action: 'status' }, from)).sessions.map(s => s.symbol + ' ' + s.phase);
  assert.deepEqual(await order(monitor), ['NEAR starting', 'ZEC blocked', 'SOL starting', 'JUP stopped']);
  assert.deepEqual(await order(dashboard), ['SOL starting', 'ZEC blocked', 'NEAR starting', 'JUP stopped']);
  await f.send({ action: 'stop' });
  await f.send({ action: 'stop' }, dashboard);
  assert.equal((await order(viewer))[0], 'ZEC blocked', 'strategy activity opens the record that needs the owner');
});

test('a worker restart blocks each held coin, clearing one leaves the other', async () => {
  const f = desk();
  await f.hold('ZEC');
  await f.hold('JUP');
  f.restart();
  const { ZEC, JUP } = await f.read();
  assert.deepEqual([ZEC.phase, JUP.phase], ['blocked', 'blocked']);
  assert.ok(ZEC.exitReview && JUP.exitReview, 'each coin keeps its own entry evidence');
  assert.equal((await f.start('ZEC')).sessions.every(s => s.phase === 'blocked'), true);
  await assert.rejects(f.send({ action: 'clear', confirmed: true, id: 'unknown' }), /reconciliation/);
  const cleared = await f.send({ action: 'clear', confirmed: true, id: ZEC.id });
  assert.deepEqual(cleared.sessions.map(s => s.symbol), ['JUP']);
  assert.equal(f.data[LEGACY + '.ZEC'], undefined);
  assert.ok(f.data[LEGACY + '.JUP']);
});

test('later attempts on other coins cannot push a confirmed entry out of the log', async () => {
  const f = desk({ [LEGACY + '.ZEC']: interrupted('ZEC'), perpsOrderLog: [
    ...Array.from({ length: 25 }, (_, i) => filled('JUP', (t - i) * 1000)), filled('ZEC')] });
  assert.ok((await f.read()).ZEC.exitReview);
  await f.hold('HYPE');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(f.data.perpsOrderLog.length, 21);
  assert.deepEqual([f.data.perpsOrderLog[0].symbol, f.data.perpsOrderLog.at(-1).symbol], ['HYPE', 'ZEC']);
  f.restart();
  assert.ok((await f.read()).ZEC.exitReview);
});

test('twelve trades on one coin keep the evidence that another holding needs', async () => {
  const f = desk();
  await f.hold('ZEC');
  for (let i = 0; i < 12; i++) {
    await f.start('JUP');
    await f.tick();
    f.positions.JUP = row('JUP');
    await f.tick();
    f.price.JUP = 96;
    await f.tick();
    f.positions.JUP = null;
    await f.tick();
    await f.tick();
    assert.equal((await f.read()).JUP.phase, 'stopped', 'trade ' + i);
    f.price.JUP = 100;
    f.time += HOUR * 1000;
    for (const [id, tab] of f.tabs) if (tab.coin === 'JUP') f.tabs.delete(id);
  }
  await new Promise(resolve => setImmediate(resolve));
  assert.ok(f.data.perpsOrderLog.length <= 22);
  f.restart();
  assert.ok((await f.read()).ZEC.exitReview);
});

test('a refused exit keeps the evidence of its entry and is logged again when it goes out', async () => {
  let time = t * 1000;
  const data = {};
  const log = createOrderLog({ get: async () => structuredClone(data), set: async update => Object.assign(data, structuredClone(update)) }, () => ++time, hints);
  const attempt = (symbol, action, code, s = { symbol, rule: 'tv.signal' }) => {
    s.intent = { action, side: 'long', at: ++time };
    log.begin(s);
    log.finish(s, code);
    return s;
  };
  const zec = async () => (await log.read()).filter(r => r.symbol === 'ZEC').map(r => r.action + ' ' + r.events.at(-1).code);
  const others = () => { for (let i = 0; i < 25; i++) attempt('JUP', 'open', 'expired'); };
  const s = attempt('ZEC', 'open', 'opened');
  others();
  attempt('ZEC', 'close', 'refused', s);
  others();
  assert.deepEqual(await zec(), ['open opened'], 'a refused exit pressed nothing');
  // The retry is out while the other coins go on. If it is refused again, the
  // entry is still the last thing that happened.
  s.intent = { action: 'close', side: 'long', at: ++time };
  log.begin(s);
  const times = (await log.read()).map(r => r.at);
  assert.deepEqual(times, times.toSorted((a, b) => b - a), 'newest first');
  others();
  log.finish(s, 'refused');
  assert.deepEqual(await zec(), ['open opened']);
  others();
  attempt('ZEC', 'close', 'closed', s);
  others();
  assert.deepEqual(await zec(), ['close closed', 'open opened']);
  assert.equal(data.perpsOrderLog.length, 22);
});

test('a confirmed entry that storage refused is written later, but unreadable history is never replaced', async () => {
  const settle = () => new Promise(resolve => setImmediate(resolve));
  for (const [broken, before] of [['get'], ['set'], [null, 'unreadable']]) {
    const data = before ? { perpsOrderLog: before } : {};
    let failing = broken;
    const attempt = name => { if (failing === name) throw new Error('private-text'); };
    const log = createOrderLog({ get: async () => { attempt('get'); return structuredClone(data); },
      set: async update => { attempt('set'); Object.assign(data, structuredClone(update)); } }, () => t * 1000, hints);
    const s = { symbol: 'ZEC', rule: 'tv.signal', intent: { action: 'open', side: 'long', at: t * 1000 } };
    log.begin(s);
    log.finish(s, 'opened');
    await settle();
    assert.equal(data.perpsOrderLog, before);
    assert.equal(log.warning, true);
    assert.equal((await log.read())[0].events.at(-1).code, 'opened');
    assert.equal(log.warning, true, 'also after a read');
    // Nothing else is logged while the position is held.
    failing = null;
    log.retry();
    await settle();
    if (before) assert.equal(data.perpsOrderLog, before);
    else assert.equal(data.perpsOrderLog[0].result, 'opened', broken);
    assert.equal(log.warning, Boolean(before), 'the warning ends once the log is complete');
  }
  // A lost read leaves a gap in that reply only.
  let failing = true;
  const log = createOrderLog({ get: async () => { if (failing) throw new Error('private-text'); return {}; } }, () => t * 1000, hints);
  await log.read();
  assert.equal(log.warning, true);
  failing = false;
  await log.read();
  assert.equal(log.warning, false);
});

test('the evidence of an entry reaches storage although its session ended first', async () => {
  const f = desk();
  f.writeFailure = 'perpsOrderLog';
  await f.hold('ZEC');
  await f.send({ action: 'stop' });
  assert.equal(f.data.perpsOrderLog, undefined);
  f.writeFailure = null;
  await f.read();
  await new Promise(resolve => setImmediate(resolve));
  f.restart();
  assert.ok((await f.read()).ZEC.exitReview, 'the exits stay recoverable after a restart');
});

test('a record without a readable coin blocks every start, a damaged coin record blocks that coin', async () => {
  for (const bad of [null, {}, { id: 'x' }, interrupted('ZEC', { symbol: 'JUP' })]) {
    const f = desk({ [LEGACY]: bad });
    const reply = await f.start('JUP');
    assert.equal(reply.recovery, true);
    assert.match(reply.message, /Invalid live checkpoint/);
    assert.equal(f.tabs.size, 0);
    assert.equal(await f.sessions.holds('SOL'), true);
    // The dashboard can clear it once the owner has checked Jupiter.
    const { id } = (await f.send({ action: 'status' }, dashboard)).sessions[0];
    await assert.rejects(f.send({ action: 'clear', id }, dashboard), /reconciliation/);
    await f.send({ action: 'clear', id, confirmed: true }, dashboard);
    await f.start('JUP');
    assert.equal(f.tabs.size, 1);
  }
  for (const bad of [null, {}, interrupted('JUP')]) {
    const f = desk({ [LEGACY + '.ZEC']: bad });
    await f.start('ZEC');
    assert.equal(f.tabs.size, 0);
    await f.start('JUP');
    assert.equal(f.tabs.size, 1);
    assert.deepEqual([await f.sessions.holds('ZEC'), await f.sessions.holds('JUP'), await f.sessions.holds('SOL')], [true, true, false]);
  }
});

test('starts stay closed while the saved records cannot be listed, and one listing serves a worker', async () => {
  const f = desk({ [LEGACY]: interrupted('ZEC') });
  f.storageFailure = true;
  await assert.rejects(f.start('JUP'));
  await assert.rejects(f.send({ action: 'status' }));
  assert.equal(f.tabs.size, 0);
  f.storageFailure = false;
  await f.start('JUP');
  await f.tick();
  await f.read();
  assert.equal(f.tabs.size, 1);
  assert.equal(f.listings, 1);
  for (const symbol of ['', 'jup', 'JUP.ZEC', '__proto__', undefined, 7]) await assert.rejects(f.start('JUP', { symbol }), Error, String(symbol));
  assert.deepEqual(Object.keys(f.data).filter(k => k.startsWith(LEGACY)).sort(), [LEGACY, LEGACY + '.JUP']);
});

test('strategy activity lists every coin and shows the requested one without identifiers', async () => {
  const f = desk({ [LEGACY]: interrupted('ZEC'), perpsOrderLog: [filled('ZEC')] });
  await f.hold('JUP');
  const all = await f.send({ action: 'status' }, viewer);
  assert.deepEqual(all.sessions, [{ symbol: 'JUP', market: 'GUM:JUP', rule: 'tv.signal', phase: 'holding' },
    { symbol: 'ZEC', market: 'GUM:ZEC', rule: 'tv.signal', phase: 'blocked' }]);
  assert.equal(all.symbol, 'JUP');
  assert.equal(all.attempts.length, 2);
  assert.equal((await f.send({ action: 'status', symbol: 'ZEC' }, viewer)).symbol, 'ZEC');
  for (const key of ['id', 'owner', 'token', 'planId']) assert.ok(!JSON.stringify(all).includes('"' + key + '"'), key);
  const reads = f.sent.length;
  f.time += 5000;
  for (const action of ['tick', 'stop', 'clear', 'start']) await assert.rejects(f.send({ ...plan('SOL'), action }, viewer), /own tab|profile/, action);
  assert.equal(f.sent.length, reads, 'a viewer cannot drive a check');
  const idle = await desk().send({ action: 'status' }, viewer);
  assert.deepEqual([idle.phase, idle.sessions, idle.attempts], ['off', [], []]);
});

test('a stop during a slow admission cancels the start before a tab opens', async () => {
  for (const cancel of [f => f.send({ action: 'stop' }), f => f.send({ action: 'stop', symbol: 'JUP' }), f => f.sessions.stop('Emergency stop, disarm or reset.')]) {
    const f = desk();
    f.slow = [];
    const starting = f.start('JUP');
    assert.equal(f.sessions.active(), true);
    const stopping = cancel(f);
    const release = f.slow;
    f.slow = null;
    for (const done of release) done();
    await Promise.all([starting, stopping]);
    assert.equal(f.tabs.size, 0);
    assert.equal(f.sessions.active(), false);
    assert.equal(f.data[LEGACY + '.JUP'], undefined);
    await f.start('JUP');
    assert.equal(f.tabs.size, 1, 'the next start is not affected');
  }
  const f = desk();
  f.slow = [];
  const starting = f.start('JUP');
  const others = [f.send({ action: 'stop' }, dashboard), f.send({ action: 'stop', symbol: 'ZEC' })];
  const release = f.slow;
  f.slow = null;
  for (const done of release) done();
  await Promise.all([starting, ...others]);
  assert.equal(f.tabs.size, 1, 'another page or coin cannot cancel it');
});

test('a stop reaches the start it names at every saved record that start still reads', async () => {
  const cases = {
    exits: ({ id, exitReview }) => [{ action: 'start', id, confirmed: true, exitOnly: exitReview }, { action: 'stop', id, symbol: 'ZEC' }],
    entry: () => [{ ...plan('JUP'), action: 'start', route: 'page', collateral: '10', entries: 1, confirmed: true }, { action: 'stop', symbol: 'JUP' }],
  };
  for (const [name, make] of Object.entries(cases)) {
    for (let n = 0, held = true; held; n++) {
      const f = desk({ [LEGACY + '.ZEC']: interrupted('ZEC'), perpsOrderLog: [filled('ZEC')] });
      const [start, stop] = make((await f.read()).ZEC);
      let reads = 0;
      held = null;
      f.slow = { push(done) { if (reads++ === n) held = done; else done(); } };
      const starting = f.send(start);
      await new Promise(resolve => setImmediate(resolve));
      if (!held) assert.ok(n > 3, name + ' made ' + n + ' reads');
      const opened = f.tabs.size;
      const stopping = f.send(stop);
      f.slow = null;
      held?.();
      await Promise.all([starting, stopping]);
      assert.equal(f.tabs.size, opened, name + ' opened a tab after a stop during read ' + n);
      assert.equal(f.sessions.active(), false, name + ' kept running after a stop during read ' + n);
      assert.ok((await f.read()).ZEC.exitReview, 'the interrupted holding can still be reviewed');
    }
  }
});

test('a stop status that could not be saved keeps its coin closed and leaves the others free', async () => {
  const f = desk();
  await f.hold('ZEC');
  f.writeFailure = true;
  await f.send({ action: 'stop' });
  f.writeFailure = false;
  const { ZEC } = await f.read();
  assert.equal(ZEC.recovery, true);
  assert.match(ZEC.message, /Interrupted live session/);
  await f.start('ZEC');
  assert.equal(f.tabs.size, 1);
  await f.start('JUP');
  assert.equal(f.tabs.size, 2);
});

test('Perps and Classic exclude each other on one coin only', async () => {
  const f = desk({ [LEGACY]: interrupted('ZEC') });
  const calls = [];
  const classic = { active: () => false, holds: async coin => coin === 'SOL', stop() {}, command: async (_, args) => calls.push([args.action, args.symbol]) };
  const live = exclusiveSessions(f.sessions, classic);
  const start = symbol => ({ action: 'start', symbol, market: '1000x:' + symbol });
  await assert.rejects(live.classicLive.command(monitor, start('ZEC')), /ZEC.*reconcile/);
  await live.classicLive.command(monitor, start('JUP'));
  assert.deepEqual(calls, [['start', 'JUP']]);
  const perps = coin => ({ ...plan(coin), action: 'start', route: 'page', collateral: '10', entries: 1, confirmed: true });
  await assert.rejects(live.perpsLive.command(monitor, perps('SOL')), /SOL.*reconcile/);
  assert.equal((await live.perpsLive.command(monitor, perps('JUP'))).phase, 'starting');
  assert.equal(live.active(), true);
  // Only the page that asked can stop a start that waits for the other product.
  let answer;
  classic.holds = () => new Promise(resolve => { answer = resolve; });
  const starting = live.perpsLive.command(monitor, perps('NEAR'));
  await live.perpsLive.command({ ...monitor, documentId: 'other', tab: { id: 6, active: true } }, { action: 'stop', symbol: 'NEAR' });
  answer(false);
  assert.equal((await starting).symbol, 'NEAR');
});
