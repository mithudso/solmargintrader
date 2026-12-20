import test from 'node:test';
import assert from 'node:assert/strict';
import { beginPaper, beginPanelPaper, closePaper, managePaper, observePanelPaper,
  resumeZecAuto, startZecAuto, stopPaperEntries, zecAutoActive } from '../src/perps/workbench.js';

const now = 1800000000;
const terms = { venue: 'GUM', max: 50, baseBps: 3.5, maintenanceBps: 100, liquidationBps: 75, carryBps: 0.125,
  firstTierCap: 10000, maxOrder: 20000, minOrder: 5, maxQty: 200, stepSize: 0.001 };
const minutes = (end, count = 360) => Array.from({ length: count }, (_, i) => ({
  time: end - (count - i) * 60, open: 100, high: 101, low: 99, close: 100, closed: true,
}));
function feed(time, price = 100, history = minutes(Math.floor(time / 60) * 60)) {
  const mark = { time, price };
  return { history, snapshot: { mark, points: [mark], long: terms, short: terms } };
}
const id = value => () => value;
const opt = { now, makeId: id('run1'), strategy: 'zec-channel-10m' };
const custom = { ...opt, asset: 'ZEC', direction: 0, settings: {
  leverage: 10, sizing: 'collateral', amount: 250, tp: 0, sl: 0, slippageBps: 2, networkUsd: 0.01, additiveBps: 0,
} };
const start = () => startZecAuto(null, feed(now), opt).account;
const advance = (account, offset, price = 100, name = 'pos') =>
  observePanelPaper(account, feed(now + offset, price), now + offset, id(name));

test('10x trial arms both sides at fixed exposure and only consumes subsequent marks', () => {
  for (const strategy of ['zec-channel-10m', 'zec-channel-15m']) {
    const a = startZecAuto(null, feed(now), { ...opt, strategy }).account;
    assert.equal(a.broker.entryDirection, 0);
    assert.equal(a.broker.settings.sizing, 'notional');
    assert.equal(a.broker.settings.amount, 250);
    assert.equal(a.broker.settings.leverage, 10);
    assert.equal(a.broker.position, null);
    assert.equal(a.step, strategy.endsWith('10m') ? 600 : 900);
    assert.deepEqual(a.broker.signal, { upper: 101, lower: 99 });
    assert.equal(advance(a, 0, 102), null);
    const buy = advance(a, 31, 101.5).account;
    assert.equal(buy.broker.position.direction, 1);
    assert.ok(buy.broker.position.deposit <= 25 && buy.broker.position.deposit > 24);
    assert.equal(advance(buy, 31, 98), null);
    const sell = advance(buy, 62, 98.8, 'short');
    assert.equal(sell.trades.length, 1);
    assert.equal(sell.trades[0].reason, 'signal');
    assert.equal(sell.account.broker.position.direction, -1);
    assert.ok(sell.trades[0].pnl < 0);
  }
});

test('adopting an already running account preserves its collateral, sizing and previous results', () => {
  const old = beginPaper(null, feed(now), custom).account;
  old.exits = 4;
  old.broker.equity = 910;
  assert.ok(zecAutoActive(old));
  const synced = advance(old, 630).account;
  assert.equal(synced.zecAuto, 1);
  assert.equal(synced.runId, old.runId);
  assert.equal(synced.exits, 4);
  assert.equal(synced.broker.equity, 910);
  assert.deepEqual(synced.broker.settings, custom.settings);
  assert.equal(synced.lastDecision, now + 600);
  const result = advance(synced, 661, 102).account;
  assert.ok(result.broker.position.deposit <= 250 && result.broker.position.deposit > 249);
  assert.equal(result.broker.position.entryFeatures.length, 22);
  assert.equal(old.lastPoint, now);
});

test('pausing a pre-upgrade run before the first observation preserves its resume control', () => {
  const old = beginPaper(null, feed(now), custom).account;
  const paused = stopPaperEntries(old, old.runId).account;
  assert.equal(paused.zecAuto, 1);
  assert.equal(zecAutoActive(paused), false);
  const next = resumeZecAuto(paused, feed(now + 10), { runId: old.runId, now: now + 10, makeId: id('run2') });
  assert.equal(next.account.running, true);
  assert.deepEqual(next.account.broker.settings, old.broker.settings);
});

test('manual, inactive, alternate market, Volty and different leverage profiles stay outside the background owner', () => {
  const trial = beginPanelPaper(null, feed(now), custom).account;
  assert.equal(trial.zecAuto, 1);
  const old = beginPaper(null, feed(now), custom).account;
  for (const a of [null, { ...old, running: false }, { ...old, asset: 'SOL' }, { ...old, strategy: null },
    { ...old, strategy: 'zec-volty-10-1.5' }, { ...old, runId: '' }, { ...old, step: 900 }, { ...old, zecAuto: 2 },
    { ...old, broker: { ...old.broker, settings: { ...custom.settings, leverage: 25 } } }]) {
    assert.equal(zecAutoActive(a), false);
  }
  assert.throws(() => startZecAuto(old, feed(now), opt), /already/);
  assert.throws(() => startZecAuto(null, feed(now), { ...opt, strategy: 'zec-sma-15m' }), /Channel/);
});

test('invalid or stale feeds cannot start the trader or act on stale stops', () => {
  const a = start();
  for (const f of [feed(now - 30), feed(now + 8), feed(now, NaN), feed(now)]) {
    if (f.snapshot.mark.time === now && Number.isFinite(f.snapshot.mark.price))
      f.snapshot.short = { ...terms, carryBps: NaN };
    assert.throws(() => startZecAuto(null, f, opt));
    assert.equal(observePanelPaper(a, f, now, id('none')), null);
  }
  const expired = feed(now + 5, 106);
  assert.equal(observePanelPaper(a, expired, now + 45, id('none')), null);
});

test('a missed interval consumes a crossed trigger with no fictitious fill and re-arms on a new decision', () => {
  const a = advance(start(), 150, 104).account;
  assert.ok(a.running);
  assert.equal(a.broker.position, null);
  assert.equal(a.broker.signal.upper, null);
  assert.equal(advance(a, 180, 105).account.broker.position, null);
  const restored = advance(a, 600, 100).account;
  assert.equal(restored.broker.signal.upper, 101);
  assert.equal(advance(restored, 631, 102).account.broker.position.direction, 1);
});

test('a temporary gap in closed candles suspends entries and recovers without stale-trigger execution', () => {
  let a = start();
  const h = minutes(now);
  h.splice(-180, 1);
  const f = feed(now + 25, 104, h);
  assert.throws(() => startZecAuto(null, f, { ...opt, now: now + 25 }));
  a = observePanelPaper(a, f, now + 25, id('no')).account;
  assert.equal(a.awaitingChannel, true);
  assert.equal(a.broker.signal.upper, null);
  assert.equal(a.broker.position, null);
  a = advance(a, 55).account;
  assert.equal(a.awaitingChannel, false);
  assert.equal(advance(a, 65, 105).account.broker.position, null);
  assert.equal(advance(a, 85, 97).account.broker.position.direction, -1);
});

test('a delayed boundary cannot trade old levels or future candles', () => {
  const a = beginPanelPaper(null, feed(now + 585), { ...custom, now: now + 585 }).account;
  const h = minutes(now + 600);
  h.at(-1).high = 105;
  const missing = observePanelPaper(a, feed(now + 605, 103, h.slice(0, -1)), now + 605, id('no')).account;
  assert.equal(missing.broker.position, null);
  assert.equal(missing.broker.signal, null);
  h.push({ ...h.at(-1), time: now + 600, high: 130 });
  const live = observePanelPaper(missing, feed(now + 625, 103, h), now + 625, id('no')).account;
  assert.equal(live.broker.signal.upper, 105);
  assert.equal(live.broker.position, null);
});

test('pause holds reversal exits, prevents any new order and never resumes by alarm', () => {
  const long = advance(start(), 10, 102).account;
  assert.equal(stopPaperEntries(long, 'outdated-run'), null);
  const paused = stopPaperEntries(long, long.runId).account;
  assert.ok(zecAutoActive(paused));
  assert.equal(paused.running, false);
  const closed = advance(paused, 41, 97);
  assert.equal(closed.trades[0].reason, 'signal');
  assert.equal(closed.account.broker.position, null);
  assert.equal(closed.account.running, false);
  assert.equal(zecAutoActive(closed.account), false);
  assert.equal(advance(closed.account, 70, 102), null);
});

test('resume keeps a held position and custom sizing, rotates run id and rejects an old control', () => {
  const held = advance(beginPanelPaper(null, feed(now), custom).account, 10, 102).account;
  const paused = stopPaperEntries(held, held.runId).account;
  const req = { runId: held.runId, now: now + 40, makeId: id('newRun') };
  const resumed = resumeZecAuto(paused, feed(now + 40), req).account;
  assert.equal(resumed.runId, 'newRun');
  assert.equal(resumed.broker.position.id, held.broker.position.id);
  assert.deepEqual(resumed.broker.settings, custom.settings);
  assert.equal(stopPaperEntries(resumed, held.runId), null);
  assert.throws(() => resumeZecAuto(resumed, feed(now + 40), req));
  const closed = closePaper(resumed, feed(now + 50), held.broker.position.id, now + 50);
  assert.equal(zecAutoActive(closed.account), false);
  assert.equal(closed.account.zecAuto, undefined);
});

test('price exits retain precedence even with no history and the first mark after sleep can liquidate', () => {
  const long = advance(start(), 30, 102).account;
  const protectedLong = managePaper(long, 'pos', { tp: 0, sl: 1, armedAt: now + 31 }).account;
  const noBars = feed(now + 200, 99, []);
  const result = observePanelPaper(protectedLong, noBars, now + 200, id('none'));
  assert.equal(result.trades[0].reason, 'stop');
  assert.equal(result.account.broker.position, null);
  const bust = advance(long, 700, 80);
  assert.equal(bust.trades[0].reason, 'liquidation');
  assert.equal(bust.account.broker.position, null);
});

test('resumption never invents historical entries or reopens a position closed by the current mark', () => {
  const held = advance(start(), 15, 102).account;
  const paused = stopPaperEntries(held, held.runId).account;
  const update = resumeZecAuto(paused, feed(now + 60, 98), {
    runId: paused.runId, now: now + 60, makeId: id('run2'),
  });
  assert.equal(update.trades[0].reason, 'signal');
  assert.equal(update.account.broker.position, null);
  assert.equal(update.account.lastPoint, now + 60);
});
