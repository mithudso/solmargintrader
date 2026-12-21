import test from 'node:test';
import assert from 'node:assert/strict';
import { runCommand } from '../src/core/commands.js';
import { perpsEntryBlock } from '../src/core/risk.js';
import { createPerpsAuto } from '../src/perps/live-auto.js';
import { liveSignal, exitReason } from '../src/perps/live-strategy.js';
import { closedIndicators, RULES, SYMBOLS } from '../src/perps/portfolio-signals.js';
import { MARKETS } from '../src/perps/model.js';

const url = 'chrome-extension://example/src/perps/portfolio.html';
const sender = { id: 'example', url, documentId: 'doc', frameId: 0, tab: { id: 3, active: true } };
const venue = { ...sender, url: 'https://jup.ag/perps/long/USDC-SOL', documentId: 'jup', tab: { id: 9 } };
const start = { action: 'start', symbol: 'SOL', rule: 'channel-600-guard', collateral: '10', entries: 1, confirmed: true };
const t = 1800000000;
const terms = { ...MARKETS.SOL, baseBps: 6, maxImpactBps: 50, maintenanceBps: 20, carryBps: 1 };
const candles = (from, end) => Array.from({ length: (end - from) / 60 }, (_, i) =>
  ({ time: from + 60 * i, high: 100, low: 98, open: 99, close: 99, closed: true }));
const row = { coin: 'SOL', side: 'long', entry: 100, entryText: '$100.00', mark: 100, bust: 90.5,
  leverage: 10, collateral: '$10.00', collateralUsd: 10, size: '$100.001 SOL', sizeUsd: 100 };
const settings = () => ({ stopGeneration: 3, killSwitch: false });

function setup() {
  let seq = 0;
  const data = {}, actions = [], tabs = [], presses = [];
  const f = { data, actions, tabs, presses, time: t * 1000, price: 99, settings: settings(), document: 'doc',
    account: { ok: true, wallet: '8HkS…4kPz', position: null, balance: 100, side: 'long' } };
  const deps = {
    now: () => f.time, uuid: () => 'session-0000000000' + ++seq,
    runtime: { id: 'example', getURL: path => 'chrome-extension://example/' + path,
      getContexts: async () => [{ documentId: f.document, tabId: 3, frameId: 0 }] },
    configStore: { getRuntime: async () => f.settings, get: async key => key === 'limits' ? { killSwitch: f.halt ?? false } : null },
    storage: {
      get: async () => structuredClone(data),
      set: async update => {
        if (f.writeFailure) throw new Error('Unavailable');
        Object.assign(data, structuredClone(update));
      },
      remove: async key => { delete data[key]; },
    },
    tabs: {
      onRemoved: { addListener(callback) { f.removeTab = callback; } },
      get: async id => ({ id, active: true, windowId: 7, status: 'complete', url }),
      create: async arg => { tabs.push(arg); return { id: 9 }; },
      async sendMessage(tab, msg, options) {
        assert.equal(tab, 9);
        assert.deepEqual(options, { frameId: 0 });
        assert.equal(msg.type, 'perpsLiveSession');
        actions.push(msg.action);
        if (msg.action === 'bind') return { ok: true, bound: true };
        if (msg.action === 'read') return f.read ?? structuredClone(f.account);
        if (msg.action === 'stop') {
          f.stopCode = msg.stopCode;
          return f.revoke ?? { ok: true, stopped: true };
        }
        const grant = (stage, args = {}, source = venue) => f.send({
          action: 'permit', stage, id: msg.permit, ...args,
        }, source).then(r => r.permitted);
        if (f.hook) await f.hook(grant);
        const stage = msg.action === 'open' ? 'submit' : 'quick';
        if (!await grant(stage)) return { ok: false, reason: 'session_stopped' };
        f.duplicatePermit = await grant(stage);
        if (stage === 'quick' && !await grant('confirm')) return { ok: false, reason: 'session_stopped' };
        presses.push({ msg, checkpoint: structuredClone(data.perpsLiveCheckpoint) });
        if (f.uncertain) throw new Error('Lost response');
        return { ok: true, clicked: true };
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
    snapshot: async () => {
      await f.hold;
      return { mark: { time: f.markTime ?? f.time / 1000 - (f.stale ? 30 : 0), price: f.price }, long: terms, short: terms };
    },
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

test('five markets bind to their own dedicated USDC tabs and all 32 strategy IDs are recognized', async () => {
  for (const symbol of SYMBOLS) for (const rule of RULES) {
    const f = setup();
    const result = await f.send({ ...start, symbol, rule: rule.id });
    assert.equal(result.rule, rule.id);
    assert.equal(f.tabs[0].url, 'https://jup.ag/perps/long/USDC-' + symbol);
    assert.equal(f.presses.length, 0);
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
    assert.match(first.message, /zero positions and zero open orders across this account/);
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
  assert.deepEqual(f.data, {});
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
  assert.equal(result?.phase, 'blocked');
  assert.equal(f.presses.length, 1);
  assert.equal(f.manager.active(), false);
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
      f.account.position.size = '$124.00';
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
  const gum = { ...MARKETS.HYPE, carryBps:-1, baseBps:3.5, liquidationBps:75, maintenanceBps:100,
    minOrder:5, maxOrder:1500, maxQty:10, firstTierCap:10000, stepSize:0.1 };
  assert.equal(check(a, { ...q, short:gum }, MARKETS.HYPE), null);
  for (const patch of [{maxQty:0.3},{maxOrder:50},{stepSize:0},{minOrder:110},{firstTierCap:90}])
    assert.ok(check(a, { ...q, short:{ ...gum, ...patch } }, MARKETS.HYPE));
});
