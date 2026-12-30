import test from 'node:test';
import assert from 'node:assert/strict';
import { runCommand } from '../src/core/commands.js';
import { perpsEntryBlock } from '../src/core/risk.js';
import { createPerpsAuto } from '../src/perps/live-auto.js';
import { liveSignal, exitReason } from '../src/perps/live-strategy.js';
import { closedIndicators, RULES, SYMBOLS } from '../src/perps/portfolio-signals.js';
import { MARKETS } from '../src/perps/model.js';
import { gumTerms, monitorMarket, readExitPrices, readSnapshot } from '../src/perps/market.js';

const url = 'chrome-extension://example/src/perps/portfolio.html';
const sender = { id: 'example', url, documentId: 'doc', frameId: 0, tab: { id: 3, active: true } };
const venue = { ...sender, url: 'https://jup.ag/perps/long/USDC-SOL', documentId: 'jup', tab: { id: 9 } };
const start = { action: 'start', route: 'page', symbol: 'SOL', rule: 'channel-600-guard', collateral: '10', entries: 1, confirmed: true };
const t = 1800000000;
const terms = { ...MARKETS.SOL, baseBps: 6, maxImpactBps: 50, maintenanceBps: 20, carryBps: 1 };
const candles = (from, end) => Array.from({ length: (end - from) / 60 }, (_, i) =>
  ({ time: from + 60 * i, high: 100, low: 98, open: 99, close: 99, closed: true }));
const row = { coin: 'SOL', side: 'long', entry: 100, entryText: '$100.00', mark: 100, bust: 90.5,
  leverage: 10, collateral: '$10.00', collateralUsd: 10, size: '$100.001 SOL', sizeBase: '1', sizeUsd: 100 };
const settings = () => ({ stopGeneration: 3, killSwitch: false });
const monitor = { ...sender, url: 'chrome-extension://example/src/ui/paper-monitor.html#market=JLP%3ASOL', documentId: 'monitor' };
const selected = { ...start, market: 'JLP:SOL', rule: 'tv.signal', planId: 'a'.repeat(32) };
const observer = { ...sender, documentId: 'activity', tab: { id: 11 }, url: url.replace('portfolio.html', 'activity.html#market=BTC') };

test('strategy activity observes the bound profile without a heartbeat, new grant or account data', async () => {
  const f = setup();
  const read = () => f.send({ action: 'status' }, observer);
  assert.equal((await read()).phase, 'off');
  await f.holdLong();
  const before = structuredClone([f.data, f.actions, f.presses]);
  const live = await read();
  assert.equal(live.symbol, 'SOL');
  assert.equal(live.rule, start.rule);
  assert.deepEqual(live.position, { side: 'long', entry: 100, opened: (t + 10) * 1000 });
  assert.deepEqual([live.upper, live.lower, live.tp, live.sl], [100, 98, 3, 1.5]);
  assert.ok(live.events.some(e => e.phase === 'opening' && e.message.includes('long')));
  assert.ok(!JSON.stringify(live).includes(f.account.wallet));
  for (const key of ['id', 'owner', 'token', 'intent', 'grant', 'account', 'planId', 'document']) assert.ok(!(key in live));
  assert.ok(!('events' in f.data.perpsLiveCheckpoint));
  for (const action of ['start', 'tick', 'clear', 'stop']) await assert.rejects(f.send({ ...start, action }, observer));
  for (const from of [venue, { ...observer, frameId: 2 }, { ...observer, url: observer.url.replace('activity', 'activity2') }])
    await assert.rejects(f.send({ action: 'status' }, from));
  assert.deepEqual([f.data, f.actions, f.presses], before);
  await f.tick(104);
  assert.ok((await read()).events.some(e => e.phase === 'closing' && e.message.includes('take profit')));
  await f.send({ action: 'stop' });
  assert.equal((await read()).events.at(-1).phase, 'blocked');
  f.restart();
  assert.equal((await read()).phase, 'blocked');
  assert.equal((await read()).events, undefined);
});

test('monitor activity records the selected conditions, missing signal and bounded history', async () => {
  const f = monitorSetup({ entry: 'First cross', eligible: false, entryWait: 'signal' });
  await f.startMonitor();
  for (let i = 0; i < 45; i++) {
    f.disconnected = i % 2 === 1;
    await f.advance();
  }
  const s = await f.send({ action: 'status' }, observer);
  assert.deepEqual([s.market, s.rule, s.entry, s.side, s.hold, s.sl, s.tp],
    [selected.market, selected.rule, 'First cross', 'long', 86400, 3, 6]);
  assert.equal(s.events.length, 40);
  assert.match(s.events.at(-1).message, /entry signal/);
  assert.match(s.events.at(-2).message, /current monitor/);
  assert.equal(f.presses.length, 0);
});

test('venue shortcuts open only internal views without starting a session', async () => {
  const f = setup();
  assert.deepEqual(await f.send({ action: 'activity' }, venue), { opened: true });
  assert.equal(f.tabs[0].url, url.replace('portfolio.html', 'activity.html') + '#session=SOL');
  const bnb = { ...venue, url: 'https://jup.ag/perps/short/USDC-BNB?other=1#strategy=unknown' };
  assert.deepEqual(await f.send({ action: 'opportunities', symbol: 'BTC', confirmed: true }, bnb), { opened: true });
  const monitorPage = 'chrome-extension://example/src/ui/paper-monitor.html';
  assert.equal(f.tabs[1].url, monitorPage + '#trade?coin=BNB');
  const nvda = { ...venue, url: 'https://jup.ag/perps/long/JupUSD-NVDA?coin=BTC' };
  await f.send({ action: 'opportunities', symbol: 'BTC', confirmed: true }, nvda);
  assert.equal(f.tabs[2].url, monitorPage + '#trade?coin=NVDA');
  await f.send({ action: 'activity' }, nvda);
  assert.equal(f.tabs[3].url, url.replace('portfolio.html', 'activity.html') + '#session=NVDA');
  await f.send({ action: 'opportunities' }, { ...venue, url: 'https://jup.ag/perps' });
  assert.equal(f.tabs[4].url, monitorPage + '#opportunities');
  await assert.rejects(f.send({ action: 'opportunities' }, { ...bnb, frameId: 2 }));
  await assert.rejects(f.send({ action: 'opportunities' }, { ...bnb, url: 'https://jup.ag/swap' }));
  assert.equal(f.tabs.length, 5);
  assert.equal((await f.send({ action: 'status' })).phase, 'off');
  assert.deepEqual(f.actions, []);
});

test('an old entry signal cannot describe an ongoing hold after an outage or when only price and time govern exits', async () => {
  for (const on_flat of [true, false]) {
    const f = monitorSetup({ on_flat });
    await f.startMonitor();
    await f.advance();
    f.account.position = { ...row };
    f.disconnected = true;
    await f.advance();
    const s = await f.send({ action: 'status' }, observer);
    assert.equal(s.phase, 'holding');
    assert.equal(s.signalAt, t + 5);
    assert.match(s.signal, on_flat ? /Signal unavailable/ : /price and time exits only/);
  }
});

function monitorSetup(patch = {}, overrides = {}) {
  const f = setup(overrides);
  f.document = monitor.documentId;
  f.url = monitor.url;
  f.signal = { market: selected.market, id: selected.rule, planId: selected.planId, eligible: true, tradable: true,
    interval: 3600, bar: t - 3600, side: 'long', stop: 0.03, target: 0.06, hold: 86400, on_flat: false, ...patch };
  f.venue = { ...venue, url: 'https://jup.ag/perps/' + f.signal.side + '/USDC-' + f.signal.market.split(':')[1] };
  f.startMonitor = args => f.send({ ...selected, ...args }, monitor);
  f.advance = (price = 100) => f.tick(price, monitor);
  return f;
}

function setup(overrides = {}) {
  let seq = 0;
  const data = {}, actions = [], tabs = [], presses = [];
  const f = { data, actions, tabs, presses, time: t * 1000, price: 99, settings: settings(), document: 'doc',
    account: { ok: true, wallet: '8HkS…4kPz', position: null, balance: 100, side: 'long' } };
  const deps = {
    now: () => f.time, uuid: () => 'session-0000000000' + ++seq,
    runtime: { id: 'example', getURL: path => 'chrome-extension://example/' + path,
      getContexts: async () => {
        if (f.contextFailure) throw new Error('private-text');
        return [{ documentId: f.document, tabId: 3, frameId: 0 }];
      } },
    configStore: { getRuntime: async () => f.settings, get: async key => key === 'limits' ? { killSwitch: f.halt ?? false } : null },
    windows: { update: async (id, props) => { (f.focused ??= []).push([id, props]); } },
    storage: {
      get: async () => structuredClone(data),
      set: async update => {
        if (f.writeFailure || (f.logFailure && update.perpsOrderLog)) throw new Error('Unavailable');
        Object.assign(data, structuredClone(update));
      },
      remove: async key => { delete data[key]; },
    },
    tabs: {
      onRemoved: { addListener(callback) { f.removeTab = callback; } },
      get: async id => {
        if (id === 9 && f.tabGone) throw new Error('No tab with id: 9.');
        return { id, active: true, windowId: 7, status: 'complete', discarded: id === 9 && Boolean(f.discarded),
          url: id === 9 ? f.tabUrl : f.url ?? url };
      },
      create: async arg => {
        if (f.createFailure) throw new Error('private-text');
        tabs.push(arg);
        return { id: 9 };
      },
      getZoom: async () => 1,
      setZoomSettings: async (id, opts) => { f.scope = [id, opts]; },
      getZoomSettings: async () => ({ scope: f.zoomScope ?? 'per-tab' }),
      update(id, props) {
        if (f.keepFailure === 'throw') throw new Error('Unsupported');
        if (f.keepFailure) return Promise.reject(new Error('Unsupported'));
        if (props.active) (f.front ??= []).push(id);
        else (f.kept ??= []).push([id, props]);
        return Promise.resolve({ id, windowId: 7 });
      },
      setZoom: async (id, value) => { (f.zoom ??= []).push([id, value]); },
      async sendMessage(tab, msg, options) {
        assert.equal(tab, 9);
        assert.deepEqual(options, { frameId: 0 });
        assert.equal(msg.type, 'perpsLiveSession');
        actions.push(msg.action);
        if (msg.action === 'bind') { f.bound = msg; return f.binding ?? { ok: true, bound: true }; }
        if (msg.action === 'read') {
          f.lastRead = msg;
          if (f.unreachable) throw new Error('private-text');
          return f.read ?? structuredClone(f.account);
        }
        if (msg.action === 'report') {
          (f.reports ??= []).push(msg);
          return { ok: true };
        }
        if (msg.action === 'stop') {
          f.stopCode = msg.stopCode;
          return f.revoke ?? { ok: true, stopped: true };
        }
        const grant = (stage, args = {}, source = f.venue ?? venue) => f.send({
          action: 'permit', stage, id: msg.permit, ...args,
        }, source).then(r => r.permitted);
        if (f.hook) await f.hook(grant);
        if (f.refusal) return { ok: false, reason: f.refusal };
        const stage = msg.action === 'open' ? 'submit' : 'quick';
        if (!await grant(stage)) return { ok: false, reason: 'session_stopped' };
        f.duplicatePermit = await grant(stage);
        if (stage === 'quick' && !await grant('confirm')) return { ok: false, reason: 'session_stopped' };
        presses.push({ msg, checkpoint: structuredClone(data.perpsLiveCheckpoint) });
        if (f.uncertain) throw new Error('Lost response');
        return { ok: true, clicked: true, observations: f.observations };
      },
    },
    minutes: async (symbol, from, end) => {
      f.historyReads = (f.historyReads ?? 0) + 1;
      if (f.gap) return [];
      return candles(from, end).map(bar => ({
        ...bar,
        get high() { f.highReads = (f.highReads ?? 0) + 1; return bar.high; },
      }));
    },
    monitorSignal: async args => {
      f.monitorArgs = args;
      if (f.disconnected) throw new Error('Offline');
      await f.delay;
      return { at: f.time / 1000, ...f.signal };
    },
    exitPrices: async () => ({ mark: { time: f.markTime ?? f.time / 1000, price: f.price } }),
    snapshot: async (asset, abort, market) => {
      f.requested = { asset, market };
      await f.hold;
      return { mark: { time: f.markTime ?? f.time / 1000 - (f.stale ? 30 : 0), price: f.price },
        long: f.terms ?? terms, short: f.terms ?? terms };
    },
    ...overrides,
  };
  f.restart = () => { f.manager = createPerpsAuto(deps); };
  f.restart();
  f.send = (args, from = sender) => runCommand({ name: 'perpsLiveAuto', args,
    deps: { store: {}, perpsLive: f.manager, sender: from } });
  f.tick = (price, from = sender) => {
    f.time += 5000;
    f.price = price;
    return f.send({ action: 'tick' }, from);
  };
  f.prime = async args => {
    assert.equal((await f.send({ ...start, ...args })).phase, 'starting');
    assert.equal((await f.tick(99)).phase, 'waiting');
    assert.equal(f.presses.length, 0);
  };
  f.holdLong = async args => {
    await f.prime(args);
    assert.equal((await f.tick(100)).phase, 'opening');
    f.account.position = { ...row };
    assert.equal((await f.tick(100)).phase, 'holding');
  };
  return f;
}

test('only the active top-level Perps dashboard can authorize exact reviewed limits', async () => {
  const f = setup();
  assert.equal((await f.tick(100)).phase, 'off');
  await assert.rejects(runCommand({ name: 'perpsLiveAuto', args: start, deps: { store: {} } }), /Chrome/);
  for (const patch of [{ id: 'other' }, { frameId: 1 }, { documentId: '' }, { url: url + '?spoof' }, { url: venue.url }])
    await assert.rejects(f.send(start, { ...sender, ...patch }), /dashboard/);
  for (const patch of [{ confirmed: false }, { symbol: 'FAKE' }, { rule: 'bad' }, { entries: 11 }, { entries: 0 },
    { entries: 2, collateral: '50.01' }, { collateral: '1e1' }, { collateral: '1.001' }, { collateral: '0' }, { leverage: 100 }])
    await assert.rejects(f.send({ ...start, ...patch }));
  assert.equal((await f.send(start, { ...sender, tab: { id: 3, active: false } })).phase, 'stopped');
  f.settings.killSwitch = true;
  assert.equal((await f.send(start)).phase, 'stopped');
  assert.deepEqual(f.tabs, []);
});

test('an order on another coin holds back a reversal but never the exit before it', async () => {
  for (const seconds of [20, 80]) {
    let busy = false;
    const f = setup({ others: () => [{ ordering: () => busy, uses: () => false, live: () => null }] });
    await f.holdLong({ entries: 2, rule: 'channel-600-flip' });
    busy = true;
    assert.equal((await f.tick(97)).phase, 'closing');
    assert.equal(f.presses[1].checkpoint.intent.reason, 'opposite signal');
    f.account.position = null;
    for (let i = 0; i < seconds / 5; i++) await f.tick(97);
    assert.equal(f.presses.length, 2);
    busy = false;
    for (let i = 0; i < 3; i++) await f.tick(97);
    // After more than 75 seconds without a reading the signal is out of date.
    assert.deepEqual(f.presses.slice(2).map(p => p.msg.action + ' ' + p.msg.side), seconds === 20 ? ['open short'] : []);
  }
});

test('a new signal is not spent while an order on another coin holds back entries', async () => {
  let busy = true;
  const f = setup({ others: () => [{ ordering: () => busy, uses: () => false, live: () => null }] });
  await f.prime();
  for (let i = 0; i < 3; i++) assert.match((await f.tick(100)).message, /order on another coin/);
  assert.equal(f.presses.length, 0);
  busy = false;
  assert.equal((await f.tick(100)).phase, 'opening');
  // A price that came back in the meantime is no longer a signal.
  busy = true;
  const g = setup({ others: () => [{ ordering: () => busy, uses: () => false, live: () => null }] });
  await g.prime();
  await g.tick(100);
  busy = false;
  assert.equal((await g.tick(99)).phase, 'waiting');
  assert.equal(g.presses.length, 0);
});

test('five markets bind to their own dedicated USDC tabs and all 32 strategy IDs are recognized', async () => {
  for (const symbol of SYMBOLS) for (const rule of RULES) {
    const f = setup();
    const result = await f.send({ ...start, symbol, rule: rule.id });
    assert.equal(result.rule, rule.id);
    assert.equal(f.tabs[0].url, 'https://jup.ag/perps/long/USDC-' + symbol);
    assert.equal(f.presses.length, 0);
  }
});

test('the default monitor review permits one 10× entry of at most 10 USDC, tied to one document and strategy', async () => {
  const f = monitorSetup();
  await assert.rejects(f.send(selected), /profile/);
  await assert.rejects(f.send(start, monitor), /profile/);
  for (const patch of [{ confirmed: false }, { entries: 2 }, { collateral: '10.01' }, { planId: 'x' },
    { market: 'JLP:BTC' }, { market: 'GUM:SOL' }, { market: '1000x:SOL' }, { rule: '<unknown>' }])
    await assert.rejects(f.startMonitor(patch));
  assert.deepEqual(f.tabs, []);
  assert.equal((await f.startMonitor()).owner, true);
  assert.equal((await f.send({ action: 'stop' })).owner, false);
  assert.equal((await f.tick(100)).phase, 'starting');
  assert.deepEqual(f.actions, []);
  assert.equal((await f.advance()).phase, 'opening');
  const { market, rule, planId } = selected;
  assert.deepEqual(f.monitorArgs, { market, rule, planId });
  assert.equal(f.historyReads, undefined);
  assert.deepEqual(f.requested, { asset: 'SOL', market });
  assert.equal(f.presses[0].checkpoint.planId, planId);
  assert.equal(f.presses[0].checkpoint.market, market);
  assert.equal(f.presses[0].msg.collateral, '10');
  assert.equal(f.presses[0].msg.side, 'long');
  assert.equal(f.presses[0].msg.expires, f.time + 12000);
  assert.equal(f.duplicatePermit, false);
  f.restart();
  const status = await f.send({ action: 'status' }, monitor);
  assert.equal(status.recovery, true);
  assert.equal(status.planId, planId);
  assert.equal((await f.advance()).phase, 'blocked');
  const clear = { action: 'clear', confirmed: true, id: status.id };
  await assert.rejects(f.send(clear), /reconciliation/);
  assert.equal((await f.send(clear, monitor)).phase, 'off');
  assert.equal(f.presses.length, 1);
});

test('a reviewed Perps opening acts on its own candle and side once and keeps its exits after expiry', async () => {
  const f = monitorSetup({ side: 'short' });
  const opening = { side: 'short', interval: 3600, bar: t - 3600 };
  f.time += 3580000;
  const started = await f.startMonitor({ opening });
  assert.equal(started.entryDeadline, (t + 3600) * 1000);
  assert.equal(f.tabs[0].url, 'https://jup.ag/perps/short/USDC-SOL');
  assert.equal((await f.advance()).phase, 'opening');
  assert.equal(f.presses[0].msg.side, 'short');
  f.account.position = { ...row, side: 'short', bust: 109.5 };
  assert.equal((await f.advance()).phase, 'holding');
  f.time = started.entryDeadline;
  assert.equal((await f.advance(104)).phase, 'closing');
  assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
});

test('Perps declines changed and expired openings without waiting for a future entry', async () => {
  const opening = { side: 'long', interval: 3600, bar: t - 3600 };
  for (const patch of [{ side: 'other' }, { bar: t }, { bar: t - 7200 }, { interval: 60 }]) {
    const f = monitorSetup();
    await assert.rejects(f.startMonitor({ opening: { ...opening, ...patch } }), /expired or changed/);
    assert.deepEqual(f.tabs, []);
  }
  for (const patch of [{ side: 'short' }, { eligible: false }, { entryWait: 'breakout' }]) {
    const f = monitorSetup(patch);
    await f.startMonitor({ opening });
    assert.equal((await f.advance()).phase, 'stopped');
    assert.equal(f.presses.length, 0);
  }
  const f = monitorSetup();
  f.time += 3598000;
  await f.startMonitor({ opening });
  f.signal.bar = t;
  assert.match((await f.advance()).message, /opening expired/);
  assert.deepEqual(f.presses, []);
});

test('Perps rechecks the selected opening at the final submit permission', async () => {
  const f = monitorSetup();
  await f.startMonitor({ opening: { side: 'long', interval: 3600, bar: t - 3600 } });
  f.hook = () => { f.signal.entryWait = 'breakout'; };
  await f.advance();
  assert.equal(f.presses.length, 0);
  assert.equal(f.actions.filter(a => a === 'open').length, 1);
});

test('a compact monitor gets a separate wide window, fits only its own tab and requires a fresh account read', async () => {
  const opened = [];
  const f = monitorSetup({}, { windows: { create: async opts => { opened.push(opts); return { tabs: [{ id: 9 }] }; } } });
  await f.startMonitor();
  assert.equal(f.tabs.length, 1);
  f.binding = { ok: false, reason: 'focus_required' };
  assert.match((await f.advance()).message, /to the front/);
  assert.deepEqual(f.actions, ['bind']);
  f.binding = null;
  f.read = { ok: false, reason: 'compact_layout', width: 627 };
  assert.match((await f.advance()).message, /Fitting the Positions table/);
  assert.deepEqual(opened, [{ tabId: 9, focused: true, state: 'maximized' }]);
  f.read = { ok: false, reason: 'compact_layout', width: 1280 };
  assert.match((await f.advance()).message, /Fitting the Positions table/);
  assert.deepEqual(f.scope, [9, { mode: 'automatic', scope: 'per-tab' }]);
  assert.match((await f.advance()).message, /Undock DevTools/);
  assert.deepEqual(f.zoom, [[9, 0.87]]);
  assert.deepEqual(f.presses, []);
  f.read = null;
  assert.equal((await f.advance()).phase, 'opening');
  assert.equal(f.presses.length, 1);
});

test('failed account checks and unsupported tab zoom never change site zoom or authorize an entry', async () => {
  for (const [reason, url] of [['account_read_failed'], ['compact_layout'], ['compact_layout', 'https://jup.ag/perps/long/USDC-ETH']]) {
    const f = monitorSetup();
    await f.startMonitor();
    f.tabUrl = url;
    f.zoomScope = url ? 'per-tab' : 'per-origin';
    f.read = { ok: false, reason, width: 1280 };
    const result = await f.advance();
    assert.match(result.message, /No new entries/);
    assert.equal(f.zoom, undefined);
    assert.equal(result.used, 0);
    assert.deepEqual(f.presses, []);
  }
});

test('BNB pivot reports the current signal on the first clean read after a dialog', async () => {
  const market = 'GUM:BNB', address = 'a'.repeat(44), rule = 'tv.pivot_points_standard';
  const f = monitorSetup({ market, address, id: rule, eligible: false, entryWait: 'signal',
    interval: 86400, bar: t - t % 86400 - 86400 });
  f.terms = gumTerms('BNB', gumCatalog('BNB', address), { symbol: 'BNB', rateBps1h: 0, fundingUpdateTimestamp: t }, t, market).terms;
  await f.startMonitor({ market, symbol: 'BNB', rule });
  f.read = { ok: false, reason: 'dialog_open' };
  assert.match((await f.advance()).message, /dialog is open/);
  assert.equal(f.requested, undefined);
  assert.equal(f.reports, undefined);
  f.read = null;
  const waiting = await f.advance();
  assert.equal(waiting.phase, 'waiting');
  assert.match(waiting.message, /entry signal/);
  assert.equal(f.lastRead.label, undefined);
  assert.equal(f.reports.length, 1);
  assert.equal(f.reports[0].readAt, f.lastRead.readAt);
  assert.equal(f.reports[0].label, rule + ' · ' + waiting.message);
  assert.deepEqual(f.presses, []);
  assert.equal(waiting.used, 0);

  f.signal.eligible = true;
  delete f.signal.entryWait;
  const pending = await f.advance();
  assert.equal(pending.phase, 'opening');
  f.read = { ok: false, reason: 'dialog_open' };
  assert.match((await f.advance()).message, /dialog is open/);
  f.read = null;
  assert.equal((await f.advance()).message, pending.message);
  assert.match(f.reports.at(-1).label, /No automatic retry/);
  assert.equal(f.presses.length, 1);
});

test('daily breakout needs a fresh confirmation and can enter far from the signal close', async () => {
  const market = 'GUM:JUP', address = 'a'.repeat(44), rule = 'rotation.breakout';
  const f = monitorSetup({ market, address, id: rule, eligible: false, entryWait: 'breakout',
    interval: 86400, bar: t - t % 86400 - 86400 });
  f.terms = gumTerms('JUP', gumCatalog('JUP', address), { symbol: 'JUP', rateBps1h: 0, fundingUpdateTimestamp: t }, t, market).terms;
  await f.startMonitor({ market, symbol: 'JUP', rule });
  const wait = await f.advance(102);
  assert.equal(wait.phase, 'waiting');
  assert.match(wait.message, /cross the breakout level/);
  assert.equal(wait.used, 0);
  assert.deepEqual(f.presses, []);
  f.signal.eligible = true;
  delete f.signal.entryWait;
  assert.equal((await f.advance(105)).phase, 'opening');
  assert.equal(f.presses.length, 1);
  assert.equal(f.presses[0].msg.symbol, 'JUP');
});

test('known pre-permit refusal spends no entry, while a refusal after a permit stays locked', async () => {
  for (const permitted of [false, true]) {
    const f = monitorSetup();
    f.refusal = 'submit_unavailable';
    if (permitted) f.hook = grant => grant('submit');
    await f.startMonitor();
    const result = await f.advance();
    assert.equal(result.used, Number(permitted));
    const [attempt] = (await f.send({ action: 'status' }, observer)).attempts;
    assert.equal(attempt.events.at(-1).code, permitted ? 'unconfirmed' : 'refused');
    assert.match(attempt.outcome, /10× order quote/);
    assert.equal(result.phase, permitted ? 'blocked' : 'stopped');
    assert.equal(result.recovery, permitted);
    assert.match(result.message, permitted ? /No retry/ : /quote.*No order was submitted/);
    assert.equal(Boolean(f.data.perpsLiveCheckpoint), permitted);
    assert.deepEqual(f.presses, []);
  }
});

test('missing, stale, invalid, ineligible or substituted monitor readings have no fallback', async () => {
  for (const patch of [{ market: 'GUM:SOL' }, { id: 'other' }, { planId: 'b'.repeat(32) }, { at: t - 10 },
    { at: t + 6 }, { bar: t }, { bar: t - 7200 }, { interval: 0 }, { interval: 60, bar: t - 60 }, { bar: t - 3601 },
    { side: 'both' }, { target: null }, { stop: NaN }, { hold: -1 }, { on_flat: null },
    { eligible: false }, { tradable: null }]) {
    const f = monitorSetup(patch);
    await f.startMonitor();
    await f.advance();
    assert.deepEqual(f.presses, [], JSON.stringify(patch));
  }
  const f = monitorSetup();
  f.disconnected = true;
  await f.startMonitor();
  assert.equal((await f.advance()).phase, 'waiting');
  assert.deepEqual(f.presses, []);
  f.disconnected = false;
  assert.equal((await f.advance()).phase, 'opening');
});

test('monitor entries expire at the next bar and a changed checkpoint revokes the click permit', async () => {
  for (const change of ['bar', 'planId', 'market']) {
    const f = monitorSetup();
    f.time += 3590000;
    await f.startMonitor();
    f.hook = async () => {
      if (change === 'bar') f.time += 5000;
      else f.data.perpsLiveCheckpoint[change] = 'replaced';
    };
    assert.equal((await f.advance()).phase, 'blocked');
    assert.deepEqual(f.presses, []);
  }
});

test('the confirmed fill sets the selected exits even after disconnection, then the session is exits-only', async () => {
  for (const [price, reason] of [[107.1, 'take profit'], [97.96, 'stop loss'], [101, 'holding time reached']]) {
    const f = monitorSetup({ hold: 20, on_flat: true });
    await f.startMonitor();
    await f.advance();
    f.account.position = { ...row, entry: 101, entryText: '$101.00' };
    f.disconnected = true;
    assert.equal((await f.advance(106)).phase, 'holding');
    if (reason === 'holding time reached') f.time += 10000;
    assert.equal((await f.advance(price)).phase, 'closing');
    assert.equal(f.presses[1].checkpoint.intent.reason, reason);
    f.account.position = null;
    assert.equal((await f.advance()).phase, 'closing');
    assert.equal((await f.advance()).phase, 'stopped');
    await f.advance();
    assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
  }
});

test('monitor closes a short only on known loss of its own direction when the study changes', async () => {
  const f = monitorSetup({ side: 'short', on_flat: true });
  f.time += 3585000;
  await f.startMonitor();
  await f.advance();
  assert.equal(f.presses[0].msg.side, 'short');
  f.account.position = { ...row, side: 'short', bust: 109 };
  Object.assign(f.signal, { side: 'long', planId: 'b'.repeat(32), lost: null, target: 0.0001 });
  assert.equal((await f.advance(99)).phase, 'holding');
  assert.equal(f.monitorArgs.side, 'short');
  assert.equal(f.monitorArgs.planId, selected.planId);
  assert.equal(f.monitorArgs.opened, t - 3600);
  f.signal.lost = true;
  f.signal.bar = t;
  assert.equal((await f.advance(99)).phase, 'closing');
  assert.equal(f.presses[1].checkpoint.intent.reason, 'signal lost');
});

test('the final monitor permit checks the exact side, active contract, current signal and frozen settings again', async () => {
  for (const change of [{ eligible: false }, { tradable: false }, { planId: 'b'.repeat(32) },
    { market: 'GUM:SOL' }, { id: 'tv.other' }, { side: 'short' }, { hold: 12 }, { target: 0.01 },
    { stop: 0.05 }, { on_flat: true }, { route: 'https://jup.ag/perps/short/USDC-SOL' },
    { route: 'https://jup.ag/perps/long/USDC-ETH' }]) {
    const f = monitorSetup();
    f.hook = async () => {
      if (change.route) f.venue.url = change.route;
      else Object.assign(f.signal, change);
    };
    await f.startMonitor();
    assert.equal((await f.advance()).phase, 'blocked');
    assert.deepEqual(f.presses, []);
  }
});

test('both directions on daily and additional GUM markets bind to the requested contract without using the dashboard rules', async () => {
  for (const symbol of ['SOL', 'BTC', 'ETH', 'HYPE', 'ZEC', 'NEAR', 'JUP', 'BNB', 'NVDA', 'L2', 'Z12345678901']) {
    const isPool = MARKETS[symbol]?.venue === 'JLP';
    const market = (isPool ? 'JLP:' : 'GUM:') + symbol;
    for (const side of ['long', 'short']) {
      const address = isPool ? null : 'z'.repeat(44);
      const daily = symbol.length === 3 || symbol === 'NEAR' || symbol === 'HYPE';
      const rule = daily ? 'tv.trend' : '60m.trend.' + side;
      const interval = daily ? 86400 : 3600;
      const f = monitorSetup({ id: rule, market, side, address, interval, bar: t - (t % interval) - interval });
      f.terms = isPool ? { ...terms, ...MARKETS[symbol] } : { venue: 'GUM', symbol, address, active: true,
        max: 25, baseBps: 3.5, carryBps: 0.1, maintenanceBps: 100, liquidationBps: 75, tierMax: 25,
        stepSize: 0.1, minQty: 0.1, minOrder: 5, maxQty: 20, maxOrder: 500, firstTierCap: 500,
        maxCloseQty: 20, maxCloseOrder: 500, maxPosition: 300, room: 400 };
      const opening = symbol === 'NVDA' ? { interval, side, bar: f.signal.bar } : undefined;
      await f.startMonitor({ market, symbol, rule, ...(opening && { opening }) });
      assert.equal((await f.advance()).phase, 'opening');
      assert.deepEqual(f.monitorArgs, { market, rule, planId: selected.planId });
      assert.equal(f.tabs[0].url, 'https://jup.ag/perps/' + (opening?.side ?? 'long') + '/USDC-' + symbol);
      assert.equal(f.presses.length, 1);
      const { msg, checkpoint } = f.presses[0];
      assert.deepEqual([msg.action, msg.side, msg.symbol, msg.collateral, msg.reference], ['open', side, symbol, '10', 100]);
      assert.deepEqual([checkpoint.market, checkpoint.rule, checkpoint.planId, checkpoint.used], [market, rule, selected.planId, 1]);
      if (opening) assert.equal(checkpoint.entryDeadline, (opening.bar + 2 * interval) * 1000);
      assert.equal(f.duplicatePermit, false);
      assert.equal(f.historyReads, undefined);
    }
  }
});

function gumCatalog(symbol, address) {
  return [{ symbol, status: 'active', pubkey: address, timestamp: t, markPrice: 100, maxLeverage: 25,
    takerFeeBps: 4, liquidationFeeBps: 75, stepSize: 0.1, openInterest: 400,
    maxMarketOpenInterest: 5000, maxAccountPositionNotional: 5000,
    riskTiers: [{ maintenanceMarginRatioBps: 50, notionalCap: 5000, maxLeverage: 25 }],
    orderLimitConfig: { market: { minOrderQty: 0.1, maxOpenOrderQty: 50, maxCloseOrderQty: 50,
      minOrderNotional: 5, maxOpenOrderNotional: 5000, maxCloseOrderNotional: 5000 } } }];
}

test('monitor GUM routes require unique matching market keys, exact addresses, size and exit terms', async () => {
  for (const key of ['JLP:NEAR', 'GUM:SOL', 'GUM:BTC', 'GUM:ETH', 'GUM:JUP/', 'GUM:bad', '1000x:JUP'])
    assert.equal(monitorMarket(key), null);
  const address = 'a'.repeat(44), market = 'GUM:NEAR', symbol = 'NEAR';
  const catalog = gumCatalog(symbol, address);
  const funding = { symbol, rateBps1h: -1, fundingUpdateTimestamp: t };
  assert.throws(() => gumTerms(symbol, catalog, funding, t, 'GUM:HYPE'));
  assert.throws(() => gumTerms(symbol, [...catalog, ...catalog], funding, t, market));
  const terms = gumTerms(symbol, catalog, funding, t, market).terms;
  for (const patch of [{ address: 'b'.repeat(44) }, { active: false }, { maxCloseOrder: 80 }, { maxCloseQty: 0.5 },
    { tierMax: 5 }, { room: 90 }, { minQty: 2 }, { maxPosition: 80 }, {}]) {
    const f = monitorSetup({ market, address });
    f.terms = { ...terms, ...patch };
    await f.startMonitor({ market, symbol });
    assert.equal(f.tabs[0].url, f.venue.url);
    await f.advance();
    assert.equal(f.presses.length, Object.keys(patch).length ? 0 : 1);
  }
});

for (const [market, dashboard] of [['JLP:SOL', false], ['GUM:NEAR', false], ['JLP:SOL', true], ['GUM:HYPE', true]]) {
  test(market + (dashboard ? ' dashboard' : ' monitor') + ' requires terms to enter and protects exits on its pinned mark alone', async context => {
    const symbol = market.split(':')[1], pool = market === 'JLP:SOL';
    const address = pool ? null : 'a'.repeat(44);
    const f = monitorSetup({ market, address, hold: 60 }, { snapshot: readSnapshot, exitPrices: readExitPrices });
    let termsDown = true, changed = false, stale = false, termReads = 0;
    context.mock.method(Date, 'now', () => f.time);
    context.mock.method(globalThis, 'fetch', async url => {
      const timestamp = f.time / 1000 - (stale ? 60 : 0);
      if (url.includes('/pool-info?')) {
        termReads++;
        if (termsDown) return new Response('', { status: 503 });
        return Response.json({ openFeePercent: 0.06, maxPriceImpactFeePercent: 0.5,
          longBorrowRatePercent: 0.01, shortBorrowRatePercent: 0.02 });
      }
      if (url.includes('/fundingRate/')) {
        termReads++;
        return Response.json({ symbol, rateBps1h: 0.2, fundingUpdateTimestamp: timestamp - (termsDown ? 600 : 0) });
      }
      if (url.includes('/prices?feedId=6&')) return Response.json({ data: [{
        price_feed_id: changed ? 2 : 6, feed_update_timestamp: timestamp * 1e6, price: f.price, exponent: 0,
      }] });
      if (url.endsWith('/markets')) {
        const data = gumCatalog(symbol, changed ? 'b'.repeat(44) : address);
        Object.assign(data[0], { timestamp, markPrice: f.price, makerFeeBps: 1 });
        return Response.json(data);
      }
      throw new Error('Unexpected mock endpoint.');
    });
    if (dashboard) {
      f.document = sender.documentId;
      f.url = url;
      f.advance = price => f.tick(price ?? 100);
      await f.send({ ...start, symbol });
    } else await f.startMonitor({ market, symbol });
    assert.equal((await f.advance()).phase, 'waiting');
    assert.deepEqual(f.presses, []);
    termsDown = false;
    if (dashboard) assert.equal((await f.advance(99)).phase, 'waiting');
    assert.equal((await f.advance()).phase, 'opening');
    const expected = dashboard ? 3 : 2;
    assert.equal(termReads, expected);
    f.account.position = { ...row, coin: symbol, size: '$100.001 ' + symbol };
    termsDown = changed = true;
    assert.equal((await f.advance(95)).phase, 'holding');
    changed = false;
    stale = true;
    assert.equal((await f.advance(95)).phase, 'holding');
    stale = false;
    assert.equal((await f.advance(pool ? 95 : 107)).phase, 'closing');
    assert.equal(f.presses[1].checkpoint.intent.reason, pool ? 'stop loss' : 'take profit');
    assert.equal(termReads, expected);
  });
}

test('JLP remembers the first post-fill stop or target after a price recovery and closes against the fresh mark', async context => {
  let f, samples;
  context.mock.method(Date, 'now', () => f.time);
  context.mock.method(globalThis, 'fetch', async () => Response.json({ data: samples.map(([offset, price]) => ({
    price_feed_id: 6, feed_update_timestamp: (t + offset) * 1e6, price, exponent: 0,
  })) }));
  for (const [first, second, reason] of [[96, 110, 'stop loss'], [108, 96, 'take profit']]) {
    f = monitorSetup({}, { exitPrices: readExitPrices });
    await f.startMonitor();
    await f.advance();
    f.account.position = { ...row };
    samples = [[9, 100], [7, 92]]; // Unconfirmed while that price was recorded.
    assert.equal((await f.advance()).phase, 'holding');
    samples = [[14, 100], [13, second], [11, first], [7, 92]];
    assert.equal((await f.advance()).phase, 'closing');
    assert.equal(f.presses[1].checkpoint.intent.reason, reason);
    assert.equal(f.presses[1].checkpoint.intent.price, 100);
  }
});

test('dashboard ignores a pre-order mark and still protects a confirmed position when a stop retraces between checks', async () => {
  let points;
  const f = setup({ exitPrices: async () => ({ points, mark: points.at(-1) }) });
  await f.prime();
  f.markTime = t + 8;
  assert.equal((await f.tick(100)).phase, 'opening');
  f.account.position = { ...row };
  points = [{ time: t + 9, price: 96 }];
  f.markTime = t + 9;
  assert.equal((await f.tick(96)).phase, 'holding');
  f.markTime = null;
  points = [{ time: t + 12, price: 96 }, { time: t + 16, price: 99 }];
  assert.equal((await f.tick(99)).phase, 'holding');
  points = [{ time: t + 21, price: 97 }, { time: t + 22, price: 105 }, { time: t + 24, price: 99 }];
  assert.equal((await f.tick(99)).phase, 'closing');
  assert.equal(f.presses[1].checkpoint.intent.reason, 'stop loss');
  assert.equal(f.presses[1].checkpoint.intent.price, 99);
});

test('an earlier pause does not let a price from before the next order close the next position', async () => {
  for (const paused of [false, true]) {
    const f = setup();
    await f.holdLong({ entries: 2 });
    if (paused) {
      f.unreachable = true;
      assert.match((await f.tick(100)).message, PAUSED);
      f.unreachable = false;
      assert.equal((await f.tick(100)).phase, 'holding');
    }
    assert.equal((await f.tick(104)).phase, 'closing');
    f.account.position = null;
    await f.tick(104);
    assert.equal((await f.tick(104)).phase, 'waiting');
    for (let i = 0; i < 125; i++) await f.tick(99);
    f.markTime = f.time / 1000 + 4;
    assert.equal((await f.tick(100)).phase, 'opening');
    f.account.position = { ...row };
    // Newer than the last price this session used, but older than its order.
    f.markTime = f.presses.at(-1).checkpoint.intent.at / 1000 - 0.5;
    const held = await f.tick(98);
    assert.equal(held.phase, 'holding', 'paused before: ' + paused);
    assert.match(held.message, /newer price/);
    assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close', 'open']);
    f.markTime = null;
    assert.equal((await f.tick(98)).phase, 'closing');
  }
});

test('startup distinguishes a connection prompt from unreadable or conflicting wallet labels and stops on loss', async () => {
  for (const [reason, hint] of [
    ['wallet_disconnected', /Connect Wallet.*Jupiter tab/],
    ['wallet_unverified', /wallet button/i],
    ['wallet_ambiguous', /multiple wallet/i],
  ]) {
    const f = setup();
    await f.send(start);
    f.read = { ok: false, reason };
    const first = await f.tick(100);
    assert.equal(first.phase, 'starting');
    assert.match(first.message, hint);
    assert.match(first.message, /No new entries/);
    f.read = null;
    assert.equal((await f.tick(100)).phase, 'waiting');
    f.read = { ok: false, reason };
    assert.equal((await f.tick(100)).phase, 'stopped');
    assert.deepEqual(f.presses, []);
  }
});

test('account conflicts stop startup immediately and cannot auto-resume after positions disappear', async () => {
  for (const reason of ['existing_positions', 'open_orders', 'existing_positions_and_orders']) {
    const f = setup();
    await f.send(start);
    f.read = { ok: false, reason };
    const first = await f.tick(100);
    assert.equal(first.phase, 'stopped');
    assert.equal(first.message.includes('A position is already open for SOL.'), reason !== 'open_orders');
    assert.equal(first.message.includes('Jupiter shows open orders.'), reason !== 'existing_positions');
    assert.match(first.message, /Nothing was changed/);
    assert.equal(f.stopCode, reason);
    assert.equal(first.stopCode, reason);
    assert.equal(f.data.perpsLiveCheckpoint, undefined);
    f.read = null;
    assert.equal((await f.tick(100)).phase, 'stopped');
    assert.deepEqual(f.presses, []);
  }
});

test('retiring the dashboard and revoking permission produce distinct reasons without an entry', async () => {
  for (const code of ['dashboard_closed', 'disabled']) {
    const f = setup();
    await f.prime();
    if (code === 'dashboard_closed') f.document = 'replacement';
    else f.halt = true;
    assert.equal((await f.tick(100)).phase, 'stopped');
    assert.equal(f.stopCode, code);
    assert.deepEqual(f.presses, []);
  }
});

test('one grant across tabs, only the owner or its bound venue can advance the frozen profile', async () => {
  const f = setup();
  const stranger = { ...sender, documentId: 'other' };
  await f.prime();
  assert.equal((await f.send({ ...start, symbol: 'HYPE' }, stranger)).symbol, 'SOL');
  await f.tick(101, stranger);
  assert.equal(f.presses.length, 0);
  await f.tick(100, venue);
  assert.equal(f.tabs.length, 1);
  const { msg, checkpoint } = f.presses[0];
  assert.equal(f.duplicatePermit, false);
  assert.deepEqual([msg.side, msg.symbol, msg.collateral], ['long', 'SOL', '10']);
  assert.equal(checkpoint.intent.action, 'open');
  assert.equal(checkpoint.used, 1);
  assert.ok(!JSON.stringify(f.data).includes(f.account.wallet));
  assert.ok(!JSON.stringify(f.data).includes(msg.token));
  assert.equal((await f.send({ action: 'stop' }, venue)).recovery, true);
});

test('wait for confirmed open, use the real entry for protection and confirm flat twice before completing', async () => {
  const f = setup();
  await f.prime();
  await f.tick(100);
  assert.equal((await f.tick(104)).phase, 'opening');
  assert.equal(f.presses.length, 1);
  f.account.position = { ...row, entry: 101, entryText: '$101.00' };
  assert.equal((await f.tick(103)).phase, 'holding');
  assert.equal((await f.tick(104.04)).phase, 'closing');
  assert.equal(f.presses[1].msg.position.entry, 101);
  assert.equal(f.presses[1].checkpoint.intent.reason, 'take profit');
  assert.equal((await f.tick(105)).phase, 'closing');
  f.account.position = null;
  assert.equal((await f.tick(105)).phase, 'closing');
  assert.equal((await f.tick(105)).phase, 'stopped');
  assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
  assert.deepEqual(Object.keys(f.data), ['perpsOrderLog']);
  const s = await f.send({ action: 'status' }, observer);
  assert.equal(s.confirmedEntries, 1);
  assert.deepEqual(s.attempts.map(a => [a.action, a.events.at(-1).code]), [['close', 'closed'], ['open', 'opened']]);
  assert.deepEqual(s.attempts[0].events.map(e => e.code), ['requested', 'quick', 'confirm', 'clicked', 'still_open', 'first_flat', 'closed']);
});

test('a signal-only reversal waits for the old position to disappear, then spends a second grant', async () => {
  const f = setup();
  await f.holdLong({ entries: 2, rule: 'channel-600-flip' });
  assert.equal((await f.tick(97)).phase, 'closing');
  assert.equal(f.presses[1].checkpoint.intent.reason, 'opposite signal');
  await f.tick(97);
  f.account.position = null;
  await f.tick(97);
  assert.equal(f.presses.length, 2);
  assert.equal((await f.tick(97)).phase, 'opening');
  assert.equal(f.presses[2].msg.side, 'short');
  assert.equal(f.presses[2].checkpoint.used, 2);
});

test('guarded short uses symmetric price exits, unguarded short waits for the opposite signal', () => {
  const short = { ...row, side: 'short' }, guard = { tp: 3, sl: 1.5 };
  assert.equal(exitReason(short, guard, 97, 0), 'take profit');
  assert.equal(exitReason(short, guard, 101.51, 0), 'stop loss');
  assert.equal(exitReason(short, { tp: 0, sl: 0 }, 150, 0), null);
  assert.equal(exitReason(short, guard, 100, 1), 'opposite signal');
});

test('a protective exit cannot turn the same channel break into another trade after confirmation', async () => {
  const f = setup();
  await f.holdLong({ entries: 2 });
  assert.equal((await f.tick(97)).phase, 'closing');
  assert.equal(f.presses[1].checkpoint.intent.reason, 'stop loss');
  f.account.position = null;
  await f.tick(97);
  await f.tick(97);
  await f.tick(97);
  assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
});

test('reuse one completed frame per interval while still checking the newest price', async () => {
  const f = setup();
  await f.prime();
  const reads = f.highReads;
  assert.ok(reads > 0);
  for (let i = 0; i < 118; i++) await f.tick(99);
  assert.equal(f.historyReads, 1);
  assert.equal(f.highReads, reads);
  assert.equal((await f.tick(100)).phase, 'opening');
  assert.equal(f.historyReads, 2);
  assert.equal(f.highReads, 2 * reads);
});

test('Stop records an unresolved position immediately even if the venue does not acknowledge', async t => {
  const f = setup();
  await f.holdLong();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  f.revoke = new Promise(() => {});
  const stop = f.send({ action: 'stop' });
  await new Promise(done => setImmediate(done));
  assert.equal((await Promise.race([stop, Promise.resolve(null)]))?.phase, 'blocked');
  assert.equal(f.data.perpsLiveCheckpoint.phase, 'blocked');
  assert.equal(f.manager.active(), false);
  t.mock.timers.tick(12001);
});

test('a channel reversal that has already retraced by the second flat read cannot reopen', async () => {
  const f = setup();
  await f.holdLong({ entries: 2, rule: 'channel-600-flip' });
  await f.tick(97);
  f.account.position = null;
  await f.tick(97);
  await f.tick(99);
  await f.tick(99);
  assert.equal(f.presses.length, 2);
});

test('stops spend the triggering side even if it retraces during settlement or the frame is unavailable', async () => {
  for (const nextBar of [false, true]) {
    const f = setup();
    await f.holdLong({ entries: 2 });
    if (nextBar) {
      while (f.time < (t + 595) * 1000) await f.tick(99);
      f.gap = true;
    }
    const reads = f.historyReads;
    assert.equal((await f.tick(97)).phase, 'closing');
    assert.equal(f.historyReads, reads, 'price protection cannot wait for candles');
    f.account.position = null;
    await f.tick(99);
    await f.tick(99);
    f.gap = false;
    await f.tick(99);
    assert.equal((await f.tick(97)).phase, 'waiting');
    assert.equal(f.presses.length, 2);
  }
});

test('a recent but out-of-order or conflicting price cannot cause a stop or target exit', async () => {
  for (const delay of [0, 5]) {
    const f = setup();
    await f.holdLong();
    f.markTime = f.time / 1000 - delay;
    assert.equal((await f.tick(104)).phase, 'holding');
    assert.equal(f.presses.length, 1);
    f.markTime = null;
    assert.equal((await f.tick(104)).phase, 'closing');
  }
});

test('the reviewed deadline and full saved order must still match at the last permission check', async () => {
  for (const field of ['symbol', 'collateral', 'rule', 'entries', 'used', 'entryDeadline', 'price', 'expires']) {
    const f = setup();
    await f.prime();
    assert.equal((await f.send({ action: 'status' })).entryDeadline, (t + 86400) * 1000);
    f.hook = () => {
      const record = f.data.perpsLiveCheckpoint;
      if (field in record.intent) record.intent[field] += 1;
      else delete record[field];
    };
    assert.equal((await f.tick(100)).phase, 'blocked', field);
    assert.equal(f.presses.length, 0);
  }
});

test('a nonresponding venue cannot keep a tick or Stop pending indefinitely', async t => {
  const f = setup();
  await f.holdLong();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  f.read = f.revoke = new Promise(() => {});
  const tick = f.tick(97);
  await new Promise(done => setImmediate(done));
  t.mock.timers.tick(12001);
  await new Promise(done => setImmediate(done));
  const result = await Promise.race([tick, Promise.resolve(null)]);
  assert.equal(result?.phase, 'holding');
  assert.match(result.message, /did not answer.*paused/i);
  assert.equal(f.presses.length, 1);
  assert.equal((await f.send({ action: 'stop' })).phase, 'blocked');
  assert.equal(f.manager.active(), false);
  t.mock.timers.tick(12001);
});

test('final permit must match this order, stage, tab, generation and a still-running worker', async () => {
  for (const change of ['clock', 'disarm', 'halt', 'owner', 'stop', 'record', 'restart']) {
    const f = setup(), denied = [];
    await f.prime();
    f.hook = async grant => {
      denied.push(await grant('quick'), await grant('submit', { id: 'stale' }),
        await grant('submit', {}, sender), await grant('submit', {}, { ...venue, tab: { id: 17 } }));
      if (change === 'clock') f.time += 13000;
      if (change === 'disarm') f.settings.stopGeneration++;
      if (change === 'halt') f.halt = true;
      if (change === 'owner') f.document = 'replacement';
      if (change === 'stop') await f.send({ action: 'stop' });
      if (change === 'record') delete f.data.perpsLiveCheckpoint;
      if (change === 'restart') f.restart();
    };
    await f.tick(100);
    assert.deepEqual(denied, [false,false,false,false]);
    assert.equal(f.presses.length, 0, change);
    assert.equal((await f.send({ action: 'status' })).phase, 'blocked', change);
  }
});

test('a long wait for a reversal exit invalidates reopening even inside the same channel bar', async () => {
  const f = setup();
  await f.holdLong({ entries: 2, rule: 'channel-600-flip' });
  assert.equal((await f.tick(97)).phase, 'closing');
  for (let i = 0; i < 14; i++) await f.tick(97);
  f.account.position = null;
  await f.tick(97);
  assert.equal((await f.tick(97)).phase, 'waiting');
  assert.equal(f.presses.length, 2);
});

test('funding can move the collateral of a held position without ending its exits', async () => {
  const f = setup();
  await f.holdLong();
  const settle = usd => Object.assign(f.account.position, { collateral: '$' + usd.toFixed(2), collateralUsd: usd });
  for (const usd of [9.99, 9.4, 6.05, 10.2]) {
    settle(usd);
    assert.equal((await f.tick(100)).phase, 'holding', String(usd));
  }
  assert.equal((await f.tick(104)).phase, 'closing');
  settle(10.19);
  assert.equal((await f.tick(104)).phase, 'closing');
  f.account.position = null;
  await f.tick(104);
  assert.equal((await f.tick(104)).phase, 'stopped');
  assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
  assert.equal(f.data.perpsLiveCheckpoint, undefined);
});

test('unreadable orders between empty frames reset the flat confirmation', async () => {
  const f = setup();
  await f.holdLong();
  await f.tick(98);
  f.account.position = null;
  assert.equal((await f.tick(98)).phase, 'closing');
  f.account.ok = false;
  await f.tick(98);
  f.account.ok = true;
  assert.equal((await f.tick(98)).phase, 'closing');
  assert.equal((await f.tick(98)).phase, 'stopped');
});

test('lost response, worker loss and a new dashboard can never replay the previous intent', async () => {
  const f = setup();
  await f.prime();
  f.uncertain = true;
  const before = await f.tick(100);
  assert.equal(before.phase, 'blocked');
  assert.equal(before.recovery, true);
  assert.match(before.diagnostic, /No acknowledgment/);
  f.restart();
  await f.tick(101);
  assert.equal((await f.send(start)).phase, 'blocked');
  assert.equal(f.presses.length, 1);
  const clear = { action: 'clear', id: before.id, confirmed: true };
  await assert.rejects(f.send({ ...clear, id: 'wrong' }));
  await assert.rejects(f.send({ ...clear, confirmed: false }));
  assert.equal((await f.send(clear)).phase, 'off');
  assert.equal(f.tabs.length, 1);
});

test('no automatic resumption, even on a worker restart while flat or during venue confirmation', async () => {
  for (const price of [99,100]) {
    const f = setup();
    await f.prime();
    await f.tick(price);
    f.restart();
    assert.equal((await f.tick(100)).phase, 'blocked');
    assert.equal((await f.send(start)).phase, 'blocked');
    assert.equal(f.tabs.length, 1);
    assert.ok(f.presses.length <= 1);
  }
});

test('stop, disarm, loss of source, concurrent heartbeats or failed journal cannot race into a press', async () => {
  for (const fail of ['stop', 'kill', 'limits', 'source', 'journal', 'remove', 'generation']) {
    const f = setup();
    await f.prime();
    let resolve;
    f.hold = new Promise(done => { resolve = done; });
    const tick = f.tick(100);
    await new Promise(done => setImmediate(done));
    await f.send({ action: 'tick' }, venue);
    if (fail === 'stop') await f.send({ action: 'stop' });
    if (fail === 'kill') f.settings.killSwitch = true;
    if (fail === 'limits') f.halt = true;
    if (fail === 'source') f.document = 'new-doc';
    if (fail === 'journal') f.writeFailure = true;
    if (fail === 'remove') f.removeTab(9);
    if (fail === 'generation') f.settings.stopGeneration++;
    resolve();
    const result = await tick;
    assert.ok(['stopped', 'blocked'].includes(result.phase), fail);
    assert.equal(f.presses.length, 0, fail);
  }
});

test('pre-existing, mismatched and externally modified positions never get adopted or closed', async () => {
  for (const field of ['existing', 'sizeUsd', 'collateralUsd', 'entry', 'side', 'coin', 'wallet', 'replacement']) {
    const f = setup();
    await f.prime();
    if (field !== 'existing') await f.tick(100);
    f.account.position = { ...row };
    if (field === 'wallet') f.account.wallet = 'other';
    else if (field === 'replacement') {
      await f.tick(100);
      Object.assign(f.account.position, { size: '$124.001.24 SOL', sizeBase: '1.24', sizeUsd: 124 });
    } else f.account.position[field] = { side: 'short', coin: 'HYPE', sizeUsd: 140, collateralUsd: undefined, entry: 80 }[field];
    assert.equal((await f.tick(104)).phase, 'blocked', field);
    assert.equal(f.presses.filter(p => p.msg.action === 'close').length, 0);
    if (field === 'existing') assert.equal(f.presses.length, 0);
  }
});

test('an absent order response cannot trigger a timeout retry or count as flat', async () => {
  for (const open of [true,false]) {
    const f = setup();
    if (open) {
      await f.prime();
      await f.tick(100);
    } else {
      await f.holdLong();
      await f.tick(98);
    }
    for (let i = 0; i < 20; i++) await f.tick(100);
    assert.equal((await f.tick(101)).phase, 'blocked');
    assert.equal(f.presses.length, open ? 1 : 2);
  }
});

test('incomplete history or a stale quote cannot authorize an entry, recovery consumes the current signal', async () => {
  for (const condition of ['gap', 'stale', 'orders']) {
    const f = setup();
    await f.prime();
    // Keep sampling during a bar change in this fixture.
    if (condition === 'gap') {
      for (let i = 0; i < 118; i++) await f.tick(99);
    }
    f[condition] = true;
    if (condition === 'orders') f.account.ok = false;
    await f.tick(100);
    f[condition] = false;
    f.account.ok = true;
    await f.tick(101);
    await f.tick(102);
    assert.equal(f.presses.length, 0, condition);
  }
});

test('first interval and expired crossings cannot authorize a trade', () => {
  const kind = RULES.find(r => r.id === 'sma-600-flip');
  const history = candles(t - 32 * 600, t);
  history[history.length - 1] = { ...history.at(-1), close: 100 };
  for (const [time, now, eligible] of [[0,t,false], [t-5,t+10,true], [t-5,t+60,false]]) {
    const frame = closedIndicators(history, t + 1, kind.step);
    const signal = liveSignal({ time, boundary: 0, spent: 0 }, kind, { time:t+1, price:100 }, frame, now*1000);
    assert.equal(signal.direction, 1);
    assert.equal(signal.eligible, eligible);
  }
});

test('a running pullback waits below EMA 9, then acts once on the next closed crossover', async () => {
  const f = setup({ minutes: async (_asset, from, end) => candles(from, end).map((bar, i) => {
    const price = end > t && i >= 31 * 15 ? 100 : i < 27 * 15 ? 98 : i < 30 * 15 ? 100 : 98.8;
    return { ...bar, close: price };
  }) });
  await f.prime({ rule: 'pullback-900-guard' });
  assert.equal((await f.tick(99)).message, 'No cross');
  const state = await f.send({ action: 'status' }, observer);
  assert.equal(state.used, 0);
  assert.equal(state.boundary, t);
  assert.ok(state.pullback.close < state.pullback.fast && state.pullback.previous < state.pullback.previousEma);
  assert.ok(state.pullback.fast > state.pullback.slow);
  for (let i = 0; i < 15; i++) {
    f.time += 54000;
    await f.tick(99);
  }
  assert.equal(f.presses.length, 0);
  assert.equal((await f.tick(100)).phase, 'opening');
  assert.equal(f.presses.length, 1);
  await f.tick(100);
  assert.equal(f.presses.length, 1);
});

test('entry rails reject missing fees, terms, margin, account and stale prices without touching the grid', () => {
  const s = { ...start, used: 0, started: t*1000, wallet: 'account' };
  const a = { ok: true, balance: 10, position: null, wallet: s.wallet };
  const q = { mark: { time:t, price:100 }, short: terms };
  const check = (account, quote, market = MARKETS.SOL, stamp = t*1000) => perpsEntryBlock(s, account, quote, market, 'short', stamp);
  assert.equal(check(a,q), null);
  for (const k of ['feed','mint','max','baseBps','carryBps','maintenanceBps','maxImpactBps']) {
    assert.ok(check(a, { ...q, short: { ...terms, [k]: undefined } }), k);
  }
  for (const patch of [{balance: 9}, {balance: NaN}, {wallet: 'b'}, {position: undefined}]) assert.ok(check({ ...a, ...patch }, q));
  for (const patch of [{ time:t-21 }, { price:0 }, { time: t+6 }]) assert.ok(check(a, { ...q, mark: { ...q.mark, ...patch } }));
  assert.ok(check(a, q, MARKETS.SOL, s.started + 86400000));
  const gum = { ...MARKETS.HYPE, address: 'a'.repeat(44), carryBps:-1, baseBps:3.5, liquidationBps:75, maintenanceBps:100,
    minOrder:5, maxOrder:1500, maxQty:10, firstTierCap:10000, stepSize:0.1 };
  assert.equal(check(a, { ...q, short:gum }, MARKETS.HYPE), null);
  for (const patch of [{address:null},{address:'HYPE'},{maxQty:0.3},{maxOrder:50},{stepSize:0},{minOrder:110},{firstTierCap:90}])
    assert.ok(check(a, { ...q, short:{ ...gum, ...patch } }, MARKETS.HYPE));
});

const activity = f => f.send({ action: 'status' }, observer);

test('ZEC dialog, recovery and 90 s without a position preserve a single unconfirmed attempt through clear', async () => {
  const market = 'GUM:ZEC', address = 'a'.repeat(44), rule = 'perps.workbench.sol-volty';
  const f = monitorSetup({ market, address, id: rule, interval: 86400, bar: t - t % 86400 - 86400 });
  f.terms = gumTerms('ZEC', gumCatalog('ZEC', address), { symbol: 'ZEC', rateBps1h: 0, fundingUpdateTimestamp: t }, t, market).terms;
  await f.startMonitor({ market, symbol: 'ZEC', rule });
  const open = await f.advance();
  assert.equal(open.phase, 'opening');
  assert.equal(open.confirmedEntries, 0);
  f.read = { ok: false, reason: 'dialog_open', observations: [{ code: 'wallet_prompt', at: f.time + 1000 }] };
  await f.advance();
  f.read = null;
  for (let i = 0; i < 18; i++) await f.advance();
  const state = await activity(f);
  assert.deepEqual([state.phase, state.used, state.confirmedEntries], ['blocked', 1, 0]);
  assert.equal(f.stopCode, 'confirmation_timeout');
  assert.match(state.diagnostic, /unknown.*wallet confirmation/i);
  assert.doesNotMatch(state.diagnostic, /dialog is open/i);
  const [attempt] = state.attempts;
  assert.equal(attempt.symbol, 'ZEC');
  assert.equal(attempt.rule, rule);
  assert.deepEqual(attempt.events.map(e => e.code),
    ['requested', 'submit', 'clicked', 'wallet_prompt', 'page_dialog_open', 'account_restored', 'no_position', 'timeout']);
  assert.equal(f.presses.length, 1);
  f.restart();
  assert.deepEqual((await activity(f)).attempts, state.attempts);
  assert.equal((await f.send({ action: 'clear', id: open.id, confirmed: true }, monitor)).phase, 'off');
  f.restart();
  const cleared = await activity(f);
  assert.equal(cleared.phase, 'off');
  assert.deepEqual(cleared.attempts, state.attempts);
  assert.equal(f.presses.length, 1);
});

test('visible wallet rejection, simulation and transaction errors remain evidence, never automatic retries', async () => {
  for (const [code, clue] of [['wallet_rejected', /wallet rejection/i], ['simulation_failed', /simulation failure/i],
    ['insufficient_funds', /insufficient funds/i], ['transaction_failed', /failed transaction/i], ['network_error', /network error/i]]) {
    const f = setup();
    await f.prime();
    await f.tick(100);
    f.read = { ok: false, reason: 'dialog_open', observations: [{ at: f.time, code }] };
    await f.tick(100);
    f.read = null;
    for (let i = 0; i < 18; i++) await f.tick(100);
    const status = await activity(f);
    assert.equal(status.phase, 'blocked');
    assert.match(status.diagnostic, clue);
    assert.equal(status.confirmedEntries, 0);
    assert.equal(f.presses.length, 1);
  }
});

test('page data cannot forge a verified fill or inject diagnostic text or identifiers', async () => {
  const f = setup();
  await f.prime();
  const at = f.time + 5000;
  f.observations = [{ at, code: 'success_reported', message: 'private-text', wallet: f.account.wallet },
    { at, code: 'opened' }, { at: 1, code: 'wallet_prompt' }, { at: at + 1, code: 'slippage' },
    { at, code: 'private-text' }, null, { at, code: '__proto__' }];
  await f.tick(100);
  const pending = await activity(f);
  const codes = pending.attempts[0].events.map(e => e.code);
  assert.deepEqual(codes, ['requested', 'submit', 'clicked', 'success_reported']);
  assert.equal(pending.confirmedEntries, 0);
  assert.equal(pending.phase, 'opening');
  assert.equal((await f.send({ action: 'status' })).attempts, undefined);
  f.account.position = { ...row };
  await f.tick(100);
  const held = await activity(f);
  assert.equal(held.confirmedEntries, 1);
  assert.equal(held.attempts[0].events.at(-1).code, 'opened');
  assert.doesNotMatch(JSON.stringify([held, f.data.perpsOrderLog]), /private-text|8HkS|session-000|token|permitId/);
});

test('unreadable account, mismatched position, and last read with a late position are distinct', async () => {
  for (const reason of ['positions_unverified', 'changed', 'late_match']) {
    const f = setup();
    await f.prime();
    await f.tick(100);
    if (reason === 'positions_unverified') {
      f.read = { ok: false, reason };
      for (let i = 0; i < 12; i++) await f.tick(100);
    } else {
      if (reason === 'late_match') for (let i = 0; i < 18; i++) await f.tick(100);
      f.account.position = { ...row, side: reason === 'changed' ? 'short' : 'long' };
    }
    assert.equal((await f.tick(100)).phase, 'blocked');
    const [attempt] = (await activity(f)).attempts;
    assert.ok(attempt.events.some(e => e.code === reason || e.code === 'page_' + reason));
    assert.equal(f.presses.length, 1);
  }
});

test('diagnostic storage failure is visible and cannot change permission, Stop or confirmed monitoring', async () => {
  const f = setup();
  f.logFailure = true;
  await f.holdLong();
  assert.equal((await activity(f)).logWarning, true);
  assert.equal((await f.tick(104)).phase, 'closing');
  assert.equal(f.presses.length, 2);
  assert.equal((await f.send({ action: 'stop' })).phase, 'blocked');
  assert.equal(f.data.perpsLiveCheckpoint.phase, 'blocked');
  assert.equal(f.data.perpsOrderLog, undefined);
  assert.equal((await activity(f)).attempts[0].events.at(-1).code, 'stopped');
});

test('worker interruption marks an in-flight request unknown and never restores its grant', async () => {
  const f = setup();
  await f.prime();
  await f.tick(100);
  await new Promise(resolve => setImmediate(resolve));
  f.restart();
  const interrupted = await activity(f);
  assert.equal(interrupted.phase, 'blocked');
  assert.match(interrupted.attempts[0].outcome, /interrupted.*unknown/i);
  assert.equal((await f.send(start)).phase, 'blocked');
  assert.equal(f.presses.length, 1);
});

test('order history retains the newest 20 attempts and discards unknown stored data on reload', async () => {
  const f = setup();
  for (let i = 0; i < 22; i++) {
    f.refusal = 'submit_unavailable';
    await f.prime();
    assert.equal((await f.tick(100)).phase, 'stopped');
  }
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(f.data.perpsOrderLog.length, 20);
  const first = f.data.perpsOrderLog[0];
  first.result = 'opened';
  first.extra = 'private-data';
  first.events.push({ at: f.time, code: 'private-data' });
  f.data.perpsOrderLog[1].rule = 'bad/identifier';
  f.restart();
  const s = await activity(f);
  assert.equal(s.logWarning, true);
  assert.match(s.attempts[0].outcome, /interrupted.*unknown/i);
  assert.equal(s.attempts.length, 19);
  assert.equal(s.attempts[0].at, f.time);
  assert.doesNotMatch(JSON.stringify(s), /private-data|bad\/identifier/);
});

async function pausedHolding(legacy = false) {
  const f = monitorSetup();
  await f.startMonitor();
  assert.equal((await f.advance()).phase, 'opening');
  f.account.position = { ...row };
  assert.equal((await f.advance()).phase, 'holding');
  f.account.position = { ...row, size: '$101.001 SOL', sizeUsd: 101, mark: 101 };
  assert.equal((await f.advance(101)).phase, 'holding');
  await f.send({ action: 'stop' }, monitor);
  const { holding } = f.data.perpsLiveCheckpoint;
  assert.deepEqual(holding, { side: 'long', entry: 100, opened: (t + 5) * 1000, sizeBase: '1' });
  if (legacy === true) f.data.perpsLiveCheckpoint.holding = { entry: row.entry, side: row.side };
  // Release 0.70.1 also saved the collateral at the fill.
  if (legacy === '0.70.1') holding.collateral = '10';
  f.restart();
  const status = await f.send({ action: 'status' }, monitor);
  assert.equal(status.phase, 'blocked');
  assert.equal(status.exitReview.opened, (t + 5) * 1000);
  assert.equal(status.exitReview.sizeBase, legacy === true ? undefined : '1');
  assert.ok(!('collateral' in status.exitReview));
  // Funding settled while nothing was watching.
  Object.assign(f.account.position, { collateral: '$9.97', collateralUsd: 9.97 });
  f.resume = { action: 'start', confirmed: true, id: status.id,
    exitOnly: { ...status.exitReview, sizeBase: '1' } };
  return f;
}

test('explicit exit-only review checks the fill and original clock and can only close once', async () => {
  for (const legacy of [true, false, '0.70.1']) {
    const f = await pausedHolding(legacy);
    assert.equal((await f.send(f.resume, monitor)).phase, 'starting');
    assert.equal((await f.advance(101)).phase, 'holding');
    assert.deepEqual(f.bound.exitOnly, { entry: 100, side: 'long', opened: (t + 5) * 1000, sizeBase: '1' });
    Object.assign(f.account.position, { collateral: '$9.96', collateralUsd: 9.96 });
    f.account.position.size = '$97.001 SOL';
    f.account.position.sizeUsd = 97;
    assert.equal((await f.advance(97)).phase, 'closing');
    f.account.position = null;
    await f.advance();
    assert.equal((await f.advance()).phase, 'stopped');
    assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
    await assert.rejects(f.send(f.resume, monitor));
  }
});

test('exit recovery refuses edited terms, stale evidence, an unverified row and a failed close', async () => {
  for (const patch of [{ entry: 101 }, { side: 'short' }, { opened: 2 }, { sl: 0.001 }, { sizeBase: '0.99' },
    { sizeBase: '1.01' }, { sizeBase: 'NaN' }, { hold: 900 }, { tp: 20 }]) {
    const f = await pausedHolding();
    Object.assign(f.resume.exitOnly, patch);
    await assert.rejects(f.send(f.resume, monitor));
    assert.equal(f.tabs.length, 1);
  }
  for (const fault of ['missing', 'wrong', 'orders', 'price', 'plan', 'intent', 'log', 'wallet', 'halt']) {
    const f = await pausedHolding(true);
    if (fault === 'plan') f.signal.planId = 'f'.repeat(32);
    if (fault === 'intent') f.data.perpsLiveCheckpoint.intent = { action: 'close' };
    if (fault === 'log') { delete f.data.perpsOrderLog; f.restart(); }
    if (['plan', 'intent', 'log'].includes(fault)) {
      await assert.rejects(f.send(f.resume, monitor));
    } else {
      if (fault === 'halt') f.halt = true;
      await f.send(f.resume, monitor);
      if (fault === 'missing') f.account.position = null;
      if (fault === 'wrong') f.account.position.sizeBase = '0.9';
      if (fault === 'price') f.account.position.entry = 99;
      if (fault === 'orders') f.read = { ok: false, reason: 'open_orders' };
      if (fault === 'wallet') { await f.advance(); f.account.wallet = 'different'; }
      assert.equal((await f.advance(92)).phase, 'blocked', fault);
    }
    assert.equal(f.presses.length, 1);
    assert.ok(f.data.perpsLiveCheckpoint.holding);
  }
});

// Each way a confirmed holding with nothing in flight can lose its monitor
// although the position never changed.
const HOURS = 3600000;
const PAUSED = /Exit monitoring is paused/;

async function heldMonitor(patch, overrides) {
  const f = monitorSetup({ hold: 24 * 86400, ...patch }, overrides);
  await f.startMonitor();
  assert.equal((await f.advance()).phase, 'opening');
  f.account.position = { ...row };
  assert.equal((await f.advance()).phase, 'holding');
  return f;
}
async function heldDashboard() {
  const f = setup();
  await f.holdLong();
  f.advance = (price = 100) => f.tick(price);
  return f;
}
// The computer sleeps after the request leaves and before the reply arrives.
function sleepDuringRead(f, ms, reply = structuredClone(f.account)) {
  f.read = { then(resolve) { f.read = null; f.time += ms; resolve(reply); } };
}

test('a holding outlasts sleep between checks and still takes its approved exits on a fresh read', async () => {
  for (const hold of [heldMonitor, heldDashboard]) for (const [price, reason] of [[96, 'stop loss'], [107, 'take profit']]) {
    const f = await hold();
    f.time += 14 * HOURS;
    const awake = await f.advance();
    assert.equal(awake.phase, 'holding');
    assert.doesNotMatch(awake.message, PAUSED, 'the same check verified the wallet and position again');
    assert.ok((await activity(f)).events.some(e => /computer slept/.test(e.message) && PAUSED.test(e.message)));
    assert.equal(f.presses.length, 1);
    assert.equal((await f.advance(price)).phase, 'closing');
    assert.equal(f.presses[1].checkpoint.intent.reason, reason);
    f.account.position = null;
    await f.advance();
    assert.equal((await f.advance()).phase, 'stopped');
    assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
  }
});

test('sleep or a frozen tab during a page read pauses a holding and discards the late reply', async () => {
  for (const hold of [heldMonitor, heldDashboard]) for (const ms of [12000, 40000, 8 * HOURS]) {
    const f = await hold();
    // The reply describes the page before the gap. Nothing in it may count.
    sleepDuringRead(f, ms, { ...f.account, wallet: 'other', position: null });
    const paused = await f.advance(90);
    assert.equal(paused.phase, 'holding');
    assert.match(paused.message, PAUSED);
    assert.equal(f.data.perpsLiveCheckpoint.phase, 'holding');
    assert.equal(f.presses.length, 1);
    const resumed = await f.advance();
    assert.equal(resumed.phase, 'holding');
    assert.doesNotMatch(resumed.message, PAUSED);
    assert.equal((await f.advance(96)).phase, 'closing');
  }
});

test('a night of short wakes that each cut a check off keeps one holding and presses once at the end', async () => {
  const f = await heldMonitor();
  for (let i = 0; i < 52; i++) {
    f.time += 900000;
    if (i % 2) sleepDuringRead(f, 900000);
    else f.unreachable = true;
    assert.equal((await f.advance(90)).phase, 'holding');
    f.unreachable = false;
  }
  assert.equal(f.presses.length, 1);
  assert.equal((await f.advance(90)).phase, 'closing');
  assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
});

test('a Jupiter tab that answers nothing for minutes leaves the holding paused until it answers', async t => {
  const f = await heldMonitor();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  for (let i = 0; i < 20; i++) {
    f.read = new Promise(() => {});
    const tick = f.advance(90);
    await new Promise(done => setImmediate(done));
    f.time += 12000;
    t.mock.timers.tick(12001);
    const paused = await tick;
    assert.equal(paused.phase, 'holding');
    assert.match(paused.message, /did not answer.*Keep it visible.*paused/);
  }
  t.mock.timers.reset();
  f.read = null;
  assert.equal(f.presses.length, 1);
  assert.doesNotMatch((await f.advance()).message, PAUSED);
  assert.equal((await f.advance(107)).phase, 'closing');
});

test('an unreadable account after wake, in a throttled tab or through an outage never ends a holding', async () => {
  for (const reason of ['positions_unverified', 'account_read_failed', 'orders_unverified', 'dialog_open', 'wallet_unverified',
    'wallet_ambiguous', 'wallet_disconnected', 'page_busy', 'compact_layout', 'open_orders', 'other_position', undefined]) {
    const f = await heldMonitor();
    f.time += 5 * HOURS;
    f.read = { ok: false, reason };
    for (let i = 0; i < 30; i++) {
      const paused = await f.advance(90);
      assert.equal(paused.phase, 'holding', reason);
      assert.match(paused.message, PAUSED);
      f.time += 57000; // Hidden tabs can run their timers once a minute.
    }
    assert.equal(f.presses.length, 1);
    f.read = null;
    assert.doesNotMatch((await f.advance()).message, PAUSED);
    assert.equal((await f.advance(96)).phase, 'closing');
  }
});

test('a transient Chrome failure in the permission check, tab message or journal does not end a holding', async () => {
  for (const [fault, checks] of [['contextFailure', 20], ['unreachable', 12]]) {
    const f = await heldMonitor();
    f[fault] = true;
    for (let i = 0; i < checks; i++) {
      const paused = await f.advance(90);
      assert.equal(paused.phase, 'holding', fault);
      assert.match(paused.message, PAUSED);
      assert.doesNotMatch(JSON.stringify([paused, f.data]), /private-text/);
    }
    assert.equal(f.presses.length, 1);
    f[fault] = false;
    assert.doesNotMatch((await f.advance()).message, PAUSED);
    assert.equal((await f.advance(96)).phase, 'closing');
  }
  const f = monitorSetup();
  await f.startMonitor();
  await f.advance();
  f.account.position = { ...row };
  f.writeFailure = true;
  const paused = await f.advance(90);
  assert.equal(paused.phase, 'holding');
  assert.match(paused.message, /could not save.*paused/i);
  f.writeFailure = false;
  assert.equal((await f.advance()).phase, 'holding');
  assert.equal(f.data.perpsLiveCheckpoint.phase, 'holding', 'the confirmed holding reaches storage on recovery');
  assert.equal(f.data.perpsLiveCheckpoint.intent, undefined);
});

test('a Jupiter tab that stays open with nothing to answer for a minute has lost the session', async () => {
  const f = await heldMonitor();
  f.unreachable = true;
  // A night of sleep is not a minute without a page.
  for (let i = 0; i < 4; i++) {
    f.time += 8 * HOURS;
    assert.equal((await f.advance(90)).phase, 'holding');
  }
  for (let i = 0; i < 10; i++) assert.equal((await f.advance(90)).phase, 'holding');
  f.unreachable = false;
  assert.doesNotMatch((await f.advance()).message, PAUSED);
  f.unreachable = true;
  for (let i = 0; i < 12; i++) assert.equal((await f.advance(90)).phase, 'holding');
  const ended = await f.advance(90);
  assert.equal(ended.phase, 'blocked');
  assert.match(ended.message, /crashed or left Jupiter.*Inspect Jupiter/);
  assert.equal(f.data.perpsLiveCheckpoint.message, ended.message);
  assert.equal(f.presses.length, 1);
});

test('a clock correction to before the fill pauses a holding and keeps its exits', async () => {
  const f = await heldMonitor();
  f.time -= 15000;
  for (let i = 0; i < 3; i++) {
    assert.equal((await f.advance(96)).phase, 'holding', 'no price older than the last one can act');
    assert.equal(f.presses.length, 1);
  }
  assert.ok((await activity(f)).events.some(e => PAUSED.test(e.message)));
  assert.equal((await f.advance(96)).phase, 'closing');
});

// Jupiter can render an empty table for a while after a wake or a reconnect.
// Nothing here asked for a close, so only a lasting absence ends the watch.
async function absent(f) {
  for (let i = 0; i < 6; i++) {
    const missing = await f.advance(90);
    assert.equal(missing.phase, 'holding');
    assert.match(missing.message, /not listed.*again/i);
  }
}

test('a missing position ends the session only after half a minute of verified empty reads', async () => {
  for (const hold of [heldMonitor, heldDashboard]) {
    const f = await hold();
    f.account.position = null;
    await absent(f);
    f.account.position = { ...row };
    assert.equal((await f.advance()).phase, 'holding');
    f.account.position = null;
    await absent(f);
    // An unreadable check in between resets the count.
    f.read = { ok: false, reason: 'positions_unverified' };
    await f.advance(90);
    f.read = null;
    await absent(f);
    const done = await f.advance(90);
    assert.equal(done.phase, 'stopped');
    assert.equal(done.recovery, false);
    assert.equal(done.stopCode, 'complete');
    assert.match(done.message, /complete/);
    assert.equal(f.data.perpsLiveCheckpoint, undefined);
    assert.equal(f.presses.length, 1);
  }
});

test('an empty table beside a redrawn wallet button needs half a minute too, and never counts as a verified close', async () => {
  for (const hold of [heldMonitor, heldDashboard]) {
    const f = await hold();
    const unlisted = async count => {
      f.read = { ok: false, reason: 'position_unlisted' };
      for (let i = 0; i < count; i++) {
        const missing = await f.advance(90);
        assert.equal(missing.phase, 'holding');
        assert.match(missing.message, /lists no position.*paused/);
      }
    };
    await unlisted(6);
    f.read = null;
    assert.doesNotMatch((await f.advance()).message, PAUSED);
    await unlisted(6);
    f.time += 5 * HOURS;
    await unlisted(6);
    const ended = await f.advance(90);
    assert.equal(ended.phase, 'blocked');
    assert.match(ended.message, /lists no position.*Inspect Jupiter/);
    assert.equal(f.data.perpsLiveCheckpoint.holding.sizeBase, '1');
    assert.equal(f.presses.length, 1);
  }
});

test('a failure to open the Jupiter tab ends the start with a plain cause', async () => {
  const f = monitorSetup();
  f.createFailure = true;
  const ended = await f.startMonitor();
  assert.equal(ended.phase, 'stopped');
  assert.match(ended.message, /could not open the dedicated Jupiter tab/);
  assert.doesNotMatch(JSON.stringify([ended, f.data]), /private-text/);
});

test('an owner close of an exit-only holding also completes', async () => {
  const f = await pausedHolding();
  await f.send(f.resume, monitor);
  assert.equal((await f.advance(101)).phase, 'holding');
  f.time += 9 * HOURS;
  assert.equal((await f.advance(101)).phase, 'holding');
  f.account.position = null;
  await absent(f);
  assert.equal((await f.advance()).phase, 'stopped');
  assert.equal(f.data.perpsLiveCheckpoint, undefined);
  assert.equal(f.presses.length, 1);
});

test('a close the page refused before permission keeps the exits and is decided again on fresh data', async () => {
  for (const reason of ['page_changed', 'page_busy', 'wallet_unverified']) {
    const f = await heldMonitor();
    f.refusal = reason;
    for (let i = 0; i < 30; i++) {
      const kept = await f.advance(96);
      assert.equal(kept.phase, 'holding', reason);
      assert.match(kept.message, /Exit due: stop loss\. Nothing was sent\..*again/);
      assert.equal(f.data.perpsLiveCheckpoint.intent, undefined);
    }
    assert.equal(f.presses.length, 1);
    // The checks share one row, so the confirmed entry stays in the log.
    const { attempts } = await activity(f);
    assert.deepEqual(attempts.map(a => [a.action, a.events.at(-1).code]), [['close', 'refused'], ['open', 'opened']]);
    f.refusal = null;
    // A bounce does not undo a stop that was touched.
    assert.equal((await f.advance(100)).phase, 'closing');
    assert.equal(f.presses[1].checkpoint.intent.reason, 'stop loss');
    assert.equal(f.presses[1].checkpoint.intent.price, 100, 'the request carries the current price');
    f.account.position = null;
    await f.advance();
    assert.equal((await f.advance()).phase, 'stopped');
    assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close']);
  }
});

test('an exit that came due before an outage is decided on the price after it', async () => {
  for (const [price, phase] of [[100, 'holding'], [96, 'closing']]) {
    const f = await heldMonitor();
    f.refusal = 'page_changed';
    assert.equal((await f.advance(96)).phase, 'holding');
    f.refusal = null;
    f.time += HOURS;
    assert.equal((await f.advance(100)).phase, 'holding');
    assert.equal((await f.advance(price)).phase, phase);
  }
});

test('a refused reversal exit on the dashboard is not forgotten', async () => {
  const f = setup();
  await f.holdLong({ rule: 'channel-600-flip' });
  f.refusal = 'page_changed';
  assert.match((await f.tick(97)).message, /Exit due: opposite signal/);
  f.refusal = null;
  // The channel trigger is spent and the price is back inside the channel.
  assert.equal((await f.tick(99)).phase, 'closing');
  assert.equal(f.presses[1].checkpoint.intent.reason, 'opposite signal');
});

test('the dedicated tab comes to the front for each press, and a refusal by Chrome changes nothing', async () => {
  const f = await heldMonitor();
  assert.deepEqual(f.front, [9]);
  await f.advance(96);
  assert.deepEqual(f.front, [9, 9]);
  assert.deepEqual(f.focused, [[7, { focused: true }], [7, { focused: true }]]);
  assert.equal(f.presses.length, 2);
});

test('a page that keeps refusing a close cannot keep taking the focus, and nothing is pressed while it is hidden', async () => {
  const f = await heldMonitor();
  f.refusal = 'page_changed';
  const closes = () => f.actions.filter(action => action === 'close').length;
  await f.advance(96);
  assert.equal(f.front.length, 2);
  for (let i = 0; i < 12; i++) await f.advance(96);
  assert.equal(closes(), 13, 'a visible page is asked again at every check');
  assert.equal(f.front.length, 2);
  // The owner moved to another tab. It comes back twice a minute at most.
  f.account.hidden = true;
  for (let i = 0; i < 24; i++) {
    const before = [closes(), f.front.length];
    assert.match((await f.advance(96)).message, /Exit due: stop loss/);
    assert.equal(closes() - before[0], f.front.length - before[1]);
  }
  assert.equal(f.front.length, 6);
  // Back in view, the exit goes out at the next check.
  f.account.hidden = undefined;
  f.refusal = null;
  assert.equal((await f.advance(96)).phase, 'closing');
  assert.equal(f.front.length, 6);
  assert.equal(f.presses.length, 2);
});

test('a refused close leaves the holding recoverable after a restart', async () => {
  const f = await heldMonitor();
  f.refusal = 'page_changed';
  assert.equal((await f.advance(96)).phase, 'holding');
  f.restart();
  const status = await f.send({ action: 'status' }, monitor);
  assert.equal(status.phase, 'blocked');
  assert.equal(status.exitReview?.sizeBase, '1');
});

test('a close that got permission, or a page that lost the session, still ends without a retry', async () => {
  for (const [refusal, permitted] of [['page_changed', true], ['position_mismatch', false], ['session_unavailable', false], ['request_unverified', false]]) {
    const f = await heldMonitor();
    f.refusal = refusal;
    if (permitted) f.hook = grant => grant('quick');
    const ended = await f.advance(96);
    assert.equal(ended.phase, 'blocked', refusal);
    assert.match(ended.message, /No retry/);
    assert.equal(f.data.perpsLiveCheckpoint.intent.action, 'close');
    f.refusal = f.hook = null;
    assert.equal((await f.advance(96)).phase, 'blocked');
    assert.equal(f.presses.length, 1);
  }
});

test('no exit uses an account read or price from before a gap', async () => {
  // Sleep while the price loads. The quote is current, the account read is not.
  let f, nap = 0;
  const exitPrices = async () => {
    f.time += nap;
    nap = 0;
    return { mark: { time: f.markTime ?? f.time / 1000, price: f.price } };
  };
  f = monitorSetup({}, { exitPrices });
  await f.startMonitor();
  await f.advance();
  f.account.position = { ...row };
  await f.advance();
  nap = HOURS;
  const paused = await f.advance(96);
  assert.equal(paused.phase, 'holding');
  assert.match(paused.message, PAUSED);
  assert.match(f.reports.at(-1).label, /paused/, 'the Jupiter banner cannot keep saying Watching');
  assert.equal(f.presses.length, 1);
  assert.equal((await f.advance(96)).phase, 'closing');

  // A short gap leaves an older price inside the 20 s freshness window.
  const g = await heldMonitor();
  sleepDuringRead(g, 12000);
  await g.advance();
  g.markTime = g.time / 1000 - 13;
  assert.equal((await g.advance(96)).phase, 'holding');
  assert.equal(g.presses.length, 1);
  g.markTime = null;
  assert.equal((await g.advance(96)).phase, 'closing');
});

test('an entry cannot use an account read from before a gap', async () => {
  let f;
  f = monitorSetup({}, { snapshot: async () => {
    f.time += 60000;
    return { mark: { time: f.time / 1000, price: 100 }, long: terms, short: terms };
  } });
  await f.startMonitor();
  assert.equal((await f.advance()).phase, 'stopped');
  assert.deepEqual(f.presses, []);
});

test('definite changes after a gap still end a holding without a press', async () => {
  for (const [change, message] of Object.entries({
    wallet: /wallet changed/, wallet_changed: /wallet changed/, page_changed: /page changed/,
    size: /changed/, side: /changed/, permission: /permission was revoked/, owner: /closed or reloaded/,
    reloaded: /Jupiter tab.*reloaded/, discarded: /unloaded.*Jupiter tab/, gone: /Jupiter tab.*closed/, removed: /tab closed/,
  })) {
    const f = await heldMonitor();
    f.time += 6 * HOURS;
    if (change === 'wallet') f.account.wallet = 'other';
    if (change === 'size') f.account.position.sizeBase = '2';
    if (change === 'side') Object.assign(f.account.position, { side: 'short', bust: 110 });
    if (change.includes('_')) f.read = { ok: false, reason: change };
    if (change === 'permission') f.settings.stopGeneration++;
    if (change === 'owner') f.document = 'replacement';
    if (change === 'reloaded') {
      f.read = { ok: false, reason: 'session_unavailable' };
      await f.advance(90);
    }
    if (['discarded', 'gone'].includes(change)) {
      f.unreachable = true;
      f[change === 'gone' ? 'tabGone' : 'discarded'] = true;
    }
    if (change === 'removed') f.removeTab(9);
    const ended = await f.advance(90);
    assert.equal(ended.phase, 'blocked', change);
    assert.match(ended.message, message, change);
    assert.match(ended.message, /Inspect Jupiter/);
    assert.equal(f.data.perpsLiveCheckpoint.message, ended.message);
    assert.equal(f.presses.length, 1, change);
    f.read = null;
    assert.equal((await f.advance(90)).phase, 'blocked');
    assert.equal(f.presses.length, 1);
  }
});

test('a starting or waiting session and a pending request still end on a gap with a plain cause', async () => {
  for (const phase of ['starting', 'waiting', 'opening', 'closing']) for (const gap of ['between', 'during', 'unreachable']) {
    const f = monitorSetup({ eligible: phase === 'opening' || phase === 'closing' });
    await f.startMonitor();
    if (phase !== 'starting') await f.advance();
    if (phase === 'closing') {
      f.account.position = { ...row };
      await f.advance();
      await f.advance(96);
    }
    assert.equal((await f.send({ action: 'status' }, monitor)).phase, phase);
    const presses = f.presses.length;
    if (gap === 'between') f.time += HOURS;
    if (gap === 'during') sleepDuringRead(f, HOURS);
    if (gap === 'unreachable') f.unreachable = true;
    const ended = await f.advance();
    const pending = ['opening', 'closing'].includes(phase);
    assert.equal(ended.phase, pending ? 'blocked' : 'stopped', phase + ' ' + gap);
    assert.match(ended.message, { between: /Clock or monitoring interrupted/, during: /slept|suspended/, unreachable: /could not reach/ }[gap]);
    assert.doesNotMatch(JSON.stringify([ended, f.data]), /private-text/);
    f.unreachable = false;
    await f.advance();
    assert.equal(f.presses.length, presses);
  }
});

test('a paused holding never survives the worker, and Stop still works while paused', async () => {
  for (const end of ['restart', 'stop']) {
    const f = await heldMonitor();
    f.unreachable = true;
    assert.match((await f.advance()).message, PAUSED);
    f.unreachable = false;
    if (end === 'restart') f.restart();
    else await f.send({ action: 'stop' }, monitor);
    assert.equal((await f.advance(90)).phase, 'blocked');
    assert.equal(f.presses.length, 1);
  }
});

test('Chrome is asked to keep both session tabs loaded, and a refusal changes nothing', async () => {
  const f = monitorSetup();
  await f.startMonitor();
  await f.advance();
  assert.deepEqual(f.kept, [[9, { autoDiscardable: false }], [3, { autoDiscardable: false }]]);
  await f.send({ action: 'stop' }, monitor);
  assert.deepEqual(f.kept.slice(2), [[9, { autoDiscardable: true }], [3, { autoDiscardable: true }]], 'only while the session runs');
  for (const mode of ['throw', 'reject']) {
    const g = monitorSetup();
    g.keepFailure = mode;
    await g.startMonitor();
    assert.equal((await g.advance()).phase, 'opening');
    assert.equal((await g.send({ action: 'stop' }, monitor)).phase, 'blocked');
  }
});

function apiFixture(options = {}) {
  const address = 'a'.repeat(44), sent = [];
  const f = monitorSetup({ market: 'GUM:BNB', symbol: 'BNB', address }, {
    news: () => options.report,
    gumApi: async (request, permit) => {
      sent.push(request);
      if (request.action === 'read') {
        if (options.readError) return { ok: false, error: options.readError };
        if (options.unavailable) return null;
        return { ok: true, wallet: 'd'.repeat(64), balance: options.balance ?? 10, position: f.position ?? null,
          address: options.changed ? 'b'.repeat(44) : address, verified: options.unknown ? null : request.pending };
      }
      if (options.refusal) return { ok: false, error: options.refusal };
      await options.before?.(f);
      if (await permit(1)) {
        await options.between?.(f);
        if (await permit(2)) {
          f.published = (f.published ?? 0) + 1;
          if (options.lost) return null;
          return { ok: true, pending: true };
        }
      }
      return null;
    },
  });
  f.sent = sent;
  f.terms = { venue: 'GUM', symbol: 'BNB', address, active: true, max: 50, baseBps: 3.5, maintenanceBps: 100,
    carryBps: 1, liquidationBps: 75, stepSize: 0.01, maxQty: 15, firstTierCap: 10000, minOrder: 5, maxOrder: 10000,
    tierMax: 50, minQty: 0.01, maxCloseQty: 15, maxCloseOrder: 10000, maxPosition: 100000, room: 10000 };
  f.begin = (review = {}) => {
    const args = { ...selected, symbol: 'BNB', market: 'GUM:BNB', ...review };
    delete args.route;
    return f.send(args, monitor);
  };
  return f;
}

test('API entry and reduce-only exit use one account, two permits and no Jupiter tab', async () => {
  const f = apiFixture();
  assert.equal((await f.begin()).route, 'api');
  assert.equal((await f.advance()).phase, 'opening');
  assert.equal(f.published, 1);
  f.position = { ...row, coin: 'BNB', size: '0.85 BNB', sizeBase: '0.85', sizeUsd: 85, entryText: '100' };
  assert.equal((await f.advance()).phase, 'holding');
  assert.equal((await f.advance(107)).phase, 'closing');
  assert.equal(f.published, 2);
  assert.deepEqual(f.sent.filter(x => x.action !== 'read').map(x => [x.action, x.number, x.sizeBase, x.entry]),
    [['open', 1, undefined, undefined], ['close', 1, '0.85', '100']]);
  f.position = null;
  await f.advance();
  assert.equal((await f.advance()).phase, 'stopped');
  assert.deepEqual([f.tabs, f.actions, f.presses], [[], [], []]);
  assert.ok(!JSON.stringify(f.data).includes('d'.repeat(64)));
});

test('transient checks before permission preserve the reviewed window and require a fresh decision', async () => {
  for (const code of ['gum_read_unavailable', 'gum_stale_account', 'gum_stale_market',
    'gum_insufficient_depth', 'gum_plan_budget_changed', 'gum_intent_expired', 'gum_signal_unavailable']) {
    const options = { readError: 'gum_read_unavailable', refusal: code };
    if (code === 'gum_intent_expired' || code === 'gum_signal_unavailable') {
      delete options.refusal;
      options.before = f => { if (code === 'gum_intent_expired') f.time += 13000; else f.disconnected = true; };
    }
    const f = apiFixture(options);
    const { entryDeadline } = await f.begin();
    assert.equal((await f.advance()).phase, 'starting');
    delete options.readError;
    const refused = await f.advance();
    assert.deepEqual([refused.phase, refused.used, refused.entryDeadline], ['waiting', 0, entryDeadline]);
    const [attempt] = (await f.send({ action: 'status' }, observer)).attempts;
    assert.deepEqual(attempt.events.map(e => e.code), ['requested', code, 'refused']);
    assert.match(attempt.outcome, /No order sent\. .+/);
    assert.equal(f.data.perpsLiveCheckpoint.intent, undefined);
    delete options.before;
    delete options.refusal;
    f.disconnected = false;
    f.signal.eligible = false;
    assert.equal((await f.advance()).phase, 'waiting');
    assert.equal(f.published, undefined);
    f.signal.eligible = true;
    assert.equal((await f.advance()).phase, 'opening');
    assert.equal(f.published, 1);
    assert.deepEqual(f.sent.filter(r => r.action === 'open').map(r => r.number), [1, 1]);
  }
});

test('permanent, changed and unknown API refusals survive restart with only safe reasons', async () => {
  for (const [options, code] of [
    [{ refusal: 'gum_insufficient_collateral' }, 'gum_insufficient_collateral'],
    [{ refusal: 'gum_pending_order' }, 'gum_pending_order'],
    [{ refusal: 'private-text' }, 'gum_unverified'],
    [{ between: f => { f.signal.side = 'short'; } }, 'gum_signal_changed'],
  ]) {
    const f = apiFixture(options);
    await f.begin();
    assert.equal((await f.advance()).phase, 'stopped');
    await new Promise(resolve => setImmediate(resolve));
    f.restart();
    const [attempt] = (await f.send({ action: 'status' }, observer)).attempts;
    assert.deepEqual(attempt.events.slice(-2).map(e => e.code), [code, 'refused']);
    assert.ok(!JSON.stringify(f.data).includes('private-text'));
    assert.equal(f.published, undefined);
  }
});

test('a pending API close survives an 87 second gap for receipt checks only', async () => {
  for (const receipt of ['settled', 'missing', 'mismatch', 'restart']) {
    const options = {};
    const f = apiFixture(options);
    await f.begin({ entries: 2, entryDays: 1 });
    await f.advance();
    f.position = { ...row, coin: 'BNB', size: '0.85 BNB', sizeBase: '0.85', sizeUsd: 85, entryText: '100' };
    assert.equal((await f.advance()).phase, 'holding');
    options.lost = true;
    assert.equal((await f.advance(107)).phase, 'closing');
    f.position = null;
    f.time += 82000;
    if (receipt === 'missing') options.readError = 'gum_missing_intent';
    if (receipt === 'mismatch') options.unknown = true;
    if (receipt === 'restart') f.restart();
    assert.equal((await f.advance()).phase, receipt === 'restart' ? 'blocked' : 'closing');
    const result = await f.advance();
    assert.equal(result.phase, receipt === 'settled' ? 'stopped' : 'blocked');
    const [attempt] = (await f.send({ action: 'status' }, observer)).attempts;
    if (receipt === 'settled') assert.deepEqual(attempt.events.slice(-4).map(e => e.code),
      ['gum_permission_only', 'gum_gap', 'first_flat', 'closed']);
    else assert.doesNotMatch(attempt.outcome, /confirmed closed/);
    assert.equal(f.published, 2);
    assert.equal(f.sent.filter(r => r.action === 'close').length, 1);
  }
});

test('lost API response stays locked without a matching receipt, even with a plausible position', async () => {
  const f = apiFixture({ lost: true, unknown: true });
  await f.begin();
  await f.advance();
  f.position = { ...row, coin: 'BNB', size: '1 BNB' };
  assert.equal((await f.advance()).phase, 'opening');
  f.time += 70000;
  await f.advance();
  f.time += 20000;
  assert.equal((await f.advance()).phase, 'blocked');
  f.restart();
  assert.equal((await f.begin()).phase, 'blocked');
  assert.equal(f.published, 1);
});

test('GUM API failures never request a wallet or allow a stale plan to publish', async () => {
  for (const options of [
    { balance: 0.01 }, { unavailable: true }, { changed: true },
    { between: f => { f.signal.side = 'short'; } },
    { between: f => { f.settings.killSwitch = true; } },
    { between: f => { f.data.perpsLiveCheckpoint.collateral = '9'; } },
    { between: f => f.send({ action: 'stop' }, monitor) },
  ]) {
    const f = apiFixture(options);
    await f.begin();
    await f.advance();
    assert.deepEqual([f.tabs, f.actions, f.published], [[], [], undefined]);
  }
  const f = monitorSetup();
  await assert.rejects(f.startMonitor({ route: 'api' }), /no verified/);
  assert.deepEqual(f.tabs, []);
});

test('native port requires the original worker for sign and send, fails closed on disconnect', async () => {
  const { createGumApi } = await import('../src/perps/gum-api.js');
  for (const stop of ['sign', 'publish', 'disconnect', 'early', 'none']) {
    let message, disconnect;
    const approvals = [], sent = [];
    const runtime = {
      connectNative(name) {
        assert.equal(name, 'com.mitchhudson.solmargintrader_perps');
        return {
          onMessage: { addListener(fn) { message = fn; } },
          onDisconnect: { addListener(fn) { disconnect = fn; } },
          postMessage(data) { sent.push(data); }, disconnect() {},
        };
      },
    };
    const result = createGumApi(runtime)({ action: 'open' }, async stage => {
      approvals.push(stage);
      return stop !== (stage === 1 ? 'sign' : 'publish');
    });
    if (stop === 'early') await message({ ok: true });
    await message({ authorize: 'a'.repeat(32) });
    if (stop === 'disconnect') disconnect();
    await message({ authorize: 'b'.repeat(32) });
    await message({ ok: true, pending: true });
    assert.equal((await result)?.ok === true, stop === 'none');
    assert.deepEqual(approvals, stop === 'early' ? [] : ['sign', 'disconnect'].includes(stop) ? [1] : [1, 2]);
    assert.equal(sent.length, ({ early: 1, sign: 1, publish: 2, disconnect: 2, none: 3 })[stop]);
  }
});

test('repeat permission is bounded and cannot extend an opportunity or a dashboard request', async () => {
  const f = monitorSetup();
  for (const change of [{ entries: 1 }, { entries: 11 }, { entries: 2.5 }, { entryDays: 365 },
    { collateral: '10.01' }, { opening: { interval: 3600, bar: t - 3600, side: 'long' } }]) {
    await assert.rejects(f.startMonitor({ entries: 2, entryDays: 7, ...change }));
  }
  await assert.rejects(setup().send({ ...start, entries: 2, entryDays: 7 }));
  assert.deepEqual(f.tabs, []);
  const session = await f.startMonitor({ entries: 10, entryDays: 30 });
  assert.equal(session.entryDeadline, f.time + 30 * 86400000);
  assert.equal(session.entries, 10);
});

test('JLP waits for a closed candle after both flat reads and never repeats beyond the limit', async () => {
  const f = monitorSetup();
  f.time += 3560000;
  await f.startMonitor({ entries: 2, entryDays: 7 });
  for (let i = 1; i <= 2; i++) {
    assert.equal((await f.advance()).phase, 'opening');
    f.account.position = { ...row };
    assert.equal((await f.advance()).confirmedEntries, i);
    assert.equal((await f.advance(107)).phase, 'closing');
    f.account.position = null;
    assert.equal((await f.advance()).phase, 'closing');
    assert.equal((await f.advance()).phase, i === 1 ? 'waiting' : 'stopped');
    if (i === 1) {
      assert.match((await f.advance()).message, /new signal/);
      assert.equal((await f.advance()).used, 1);
      f.signal.bar = t;
    }
  }
  assert.equal((await f.advance()).phase, 'stopped');
  assert.deepEqual(f.presses.map(p => p.msg.action), ['open', 'close', 'open', 'close']);
});

test('GUM repeat uses the next receipt number and exit-only recovery revokes unused entries', async () => {
  const f = apiFixture();
  f.time += 3560000;
  const first = await f.begin({ entries: 3, entryDays: 7 });
  const pos = { ...row, coin: 'BNB', size: '0.85 BNB', sizeBase: '0.85', sizeUsd: 85, entryText: '100' };
  assert.equal((await f.advance()).phase, 'opening');
  f.position = pos;
  assert.equal((await f.advance()).phase, 'holding');
  assert.equal((await f.advance(107)).phase, 'closing');
  f.position = null;
  await f.advance();
  assert.equal((await f.advance()).phase, 'waiting');
  await f.advance();
  await f.advance();
  f.signal.bar = t;
  assert.equal((await f.advance()).phase, 'opening');
  f.position = pos;
  assert.equal((await f.advance()).confirmedEntries, 2);
  await f.send({ action: 'stop' }, monitor);
  f.restart();
  const saved = await f.send({ action: 'status' }, monitor);
  assert.equal(saved.phase, 'blocked');
  assert.ok(saved.exitReview);
  const resumed = await f.send({ action: 'start', confirmed: true, id: saved.id, exitOnly: saved.exitReview }, monitor);
  assert.equal(resumed.exitsOnly, true);
  assert.equal((await f.advance()).phase, 'holding');
  assert.equal((await f.advance(107)).phase, 'closing');
  f.position = null;
  await f.advance();
  assert.equal((await f.advance()).phase, 'stopped');
  assert.deepEqual(f.sent.filter(r => r.action !== 'read').map(r => [r.action, r.number]),
    [['open', 1], ['close', 1], ['open', 2], ['close', 2]]);
  assert.ok(f.sent.every(r => r.planId === selected.planId && r.session === first.id &&
    r.entries === 3 && r.entryDays === 7 && r.entryDeadline === first.entryDeadline));
  assert.equal(f.published, 4);
});

test('daily repeats require a new direction after exit, even on the next candle', async () => {
  const { newMonitorSignal } = await import('../src/core/risk.js');
  const interval = 86400, bar = Math.floor(t / interval) * interval, closed = (bar + 60) * 1000;
  for (const since of [bar - interval, undefined, null, bar + 1, bar + interval]) {
    assert.equal(newMonitorSignal(closed, { interval, bar, since }), false);
  }
  assert.equal(newMonitorSignal(closed, { interval, bar, since: bar }), true);
  assert.equal(newMonitorSignal((bar + interval) * 1000, { interval, bar, since: bar }), false);
});

function incident(at) {
  const sources = ['coindesk', 'decrypt'];
  return { version: '1.0.0', at, sources, reports: sources.map((source, i) => ({
    source, asset: 'SOL', kind: 'halt', id: String(i).repeat(24), published: at - 2, seen: at - 1,
  })) };
}

test('reviewed news exits reduce only the confirmed holding, record evidence and end after two flat reads', async () => {
  let report;
  const f = setup({ news: () => report });
  await f.holdLong({ newsExits: true, entries: 2 });
  report = incident(f.time / 1000 + 4);
  assert.equal((await f.tick(100)).phase, 'holding');
  assert.equal((await f.tick(99.4)).phase, 'closing');
  assert.equal(f.presses.length, 2);
  const { msg, checkpoint } = f.presses[1];
  assert.equal(msg.action, 'close');
  assert.deepEqual(msg.position, row);
  assert.match(checkpoint.intent.news, /coindesk|decrypt/);
  assert.equal(checkpoint.newsExits, true);
  const audit = await f.send({ action: 'status' }, observer);
  assert.ok(audit.attempts[0].events.some(event => event.message.includes(report.reports[0].id)));
  assert.equal((await f.tick(99)).phase, 'closing');
  f.account.position = null;
  assert.equal((await f.tick(99)).phase, 'closing');
  assert.equal((await f.tick(99)).phase, 'stopped');
  assert.equal(f.presses.length, 2);
});

test('news defaults to watch only and cannot bypass an account change, a halt, or an uncertain close', async () => {
  for (const scenario of ['watch', 'changed', 'halt', 'unknown', 'expired', 'stop']) {
    let report;
    const f = setup({ news: () => report });
    await f.holdLong(scenario === 'watch' ? {} : { newsExits: true });
    report = incident(f.time / 1000 + 4);
    await f.tick(100);
    if (scenario === 'changed') f.account.position = { ...row, sizeBase: '9', size: '900' };
    if (scenario === 'halt') f.halt = true;
    if (scenario === 'unknown') f.uncertain = true;
    if (scenario === 'expired') report = null;
    await f.tick(scenario === 'stop' ? 97 : 99.4);
    await f.tick(99.4);
    if (scenario === 'stop') assert.equal(f.presses[1].checkpoint.intent.news, undefined);
    assert.equal(f.presses.length, ['unknown', 'stop'].includes(scenario) ? 2 : 1, scenario);
  }
});

test('the news rule uses the matching GUM holding and both signing permits without a page fallback', async () => {
  const options = {};
  const f = apiFixture(options);
  await f.begin({ newsExits: true, entries: 2, entryDays: 1 });
  assert.equal((await f.advance()).phase, 'opening');
  f.position = { ...row, coin: 'BNB', size: '0.85 BNB', sizeBase: '0.85', sizeUsd: 85, entryText: '100' };
  assert.equal((await f.advance()).phase, 'holding');
  options.report = incident(f.time / 1000 + 4);
  for (const r of options.report.reports) r.asset = 'BNB';
  assert.equal((await f.advance(100)).phase, 'holding');
  assert.equal((await f.advance(99.4)).phase, 'closing');
  assert.equal(f.published, 2);
  assert.equal(f.sent.at(-1).sizeBase, '0.85');
  assert.equal(f.sent.at(-1).action, 'close');
  assert.equal(f.sent.at(-1).reference, 99.4);
  assert.equal(f.tabs.length, 0);
  f.position = null;
  await f.advance();
  assert.equal((await f.advance()).phase, 'stopped');
});
