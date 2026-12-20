import assert from 'node:assert/strict';
import test from 'node:test';
import { breakout, INTERVALS, isDirectional, marketPresets, signalMap, TV_PRESETS, workbenchPresets } from '../src/perps/strategies.js';
import { PaperBroker, replay } from '../src/perps/replay.js';
import { beginPaper, observePaper, stopPaperEntries } from '../src/perps/workbench.js';

const terms = {
  venue: 'GUM', max: 50, baseBps: 3.5, maintenanceBps: 100, liquidationBps: 75, carryBps: 0.125,
  firstTierCap: 10000, maxOrder: 20000, minOrder: 5, maxQty: 25, stepSize: 0.001,
};
const market = { long: terms, short: terms };
const settings = {
  sizing: 'notional', amount: 250, leverage: 10, tp: 0, sl: 0, slippageBps: 2, additiveBps: 0, networkUsd: 0.01,
};
const bar = (time, open = 100, high = open, low = open) => ({ time, open, high, low, close: open, closed: true });
const rows = count => Array.from({ length: count }, (_, i) => bar(i * 60, 100, 101, 99));
const preset = id => TV_PRESETS.find(p => p.id === id);
const feed = (history, time, price) => {
  const mark = { time, price };
  return { history, snapshot: { mark, points: [mark], ...market }, issue: '' };
};
const options = (strategy, now) => ({
  asset: 'ZEC', settings, direction: 0, strategy, now, makeId: () => 'run',
});

test('five directional ZEC presets are confined to the paper workbench', () => {
  assert.deepEqual(TV_PRESETS.map(p => p.id).sort(), [
    'zec-channel-10m', 'zec-channel-15m', 'zec-pivot-10m', 'zec-pivot-15m', 'zec-sma-15m',
  ]);
  assert.deepEqual(workbenchPresets('ZEC').slice(-5), TV_PRESETS);
  for (const p of TV_PRESETS) {
    assert.ok(isDirectional(p));
    assert.ok(p.id.endsWith('-' + INTERVALS[p.step]));
    assert.ok(!workbenchPresets('SOL').includes(p) && !marketPresets('ZEC').includes(p));
  }
  assert.equal(isDirectional(workbenchPresets('ZEC').find(p => p.kind === 'volty')), true);
  assert.equal(isDirectional(workbenchPresets('ZEC').find(p => p.kind === 'mean')), false);
  assert.throws(() => beginPaper(null, feed(rows(315), 18900, 100),
    { ...options('zec-channel-15m', 18900), asset: 'SOL' }), /Unknown paper strategy/);
});

test('Price Channel needs 21 closes, uses precisely the most recent 20 extremes and adds no tick', () => {
  const history = rows(210);
  history[0] = bar(0, 100, 140, 60);
  history[10].high = 103.49;
  history[209].low = 95.71;
  const p = preset('zec-channel-10m');
  const decisions = signalMap(history, p);
  assert.equal(decisions.get(20 * 600), null);
  assert.deepEqual(decisions.get(21 * 600), { upper: 103.49, lower: 95.71 });
  assert.equal(decisions.get(21 * 600 - 60), undefined);
  for (const invalid of [{ closed: false }, { partial: true }, { low: NaN }, { high: 93 }]) {
    const incomplete = [...history.slice(0, -1), { ...history.at(-1), ...invalid }];
    assert.equal(signalMap(incomplete, p).get(21 * 600), undefined);
  }
});

test('Pivot Reversal confirms strict 4/2 pivots after both right bars and disarms each side independently', () => {
  const history = rows(90);
  history[40] = bar(40 * 60, 100, 104.79, 94.29);
  history[70].high = 104.8;
  history[89].low = 94.28;
  const p = preset('zec-pivot-10m');
  const decisions = signalMap(history, p);
  assert.equal(decisions.get(6 * 600), null);
  assert.deepEqual(decisions.get(7 * 600), { upper: 104.8, lower: 94.28 });
  assert.deepEqual(decisions.get(8 * 600), { upper: null, lower: 94.28 });
  assert.deepEqual(decisions.get(9 * 600), { upper: null, lower: null });
  assert.equal(breakout(bar(0, 100), decisions.get(8 * 600)), null);
  history[39].high = 104.79;
  history[61].low = 94.29;
  assert.deepEqual(signalMap(history, p).get(7 * 600), { upper: null, lower: null });
});

test('SMA 9/18 waits for two averages, crosses strictly from equality and holds until a new cross', () => {
  const history = rows(21 * 15);
  history[19 * 15 - 1] = bar(19 * 900 - 60, 101);
  history[21 * 15 - 1] = bar(21 * 900 - 60, 98);
  const decisions = signalMap(history, preset('zec-sma-15m'));
  assert.equal(decisions.get(18 * 900), null);
  assert.deepEqual(decisions.get(19 * 900), { direction: 1 });
  assert.deepEqual(decisions.get(20 * 900), { direction: 0 });
  assert.deepEqual(decisions.get(21 * 900), { direction: -1 });
});

test('appending future bars cannot rewrite any earlier decision and a missing minute restarts every warmup', () => {
  const history = rows(450);
  history.at(-1).high = 135;
  history.at(-1).close = 120;
  for (const p of TV_PRESETS) {
    const boundary = 22 * p.step;
    const prefix = signalMap(history.slice(0, boundary / 60), p);
    const full = signalMap(history, p);
    assert.ok(prefix.get(boundary));
    assert.deepEqual([...full].slice(0, prefix.size), [...prefix]);
    const gap = signalMap(history.filter(row => row.time !== boundary - 60), p);
    assert.equal(gap.get(boundary), undefined);
    assert.equal(gap.get(boundary + p.step), null);
  }
});

test('a paper stop is consumed once, ignores a null side and skips ambiguous touches from flat', () => {
  const broker = new PaperBroker({ ...settings, tp: 1 });
  const context = { ...market, decisionKind: 'pivot' };
  const decision = Object.freeze({ upper: null, lower: 99 });
  broker.observe(bar(60, 100), { ...context, decision });
  assert.equal(broker.position, null);
  broker.observe(bar(120, 98.9), context);
  assert.equal(broker.position.direction, -1);
  broker.observe(bar(180, 97), context);
  assert.equal(broker.ledger[0].reason, 'take');
  broker.observe(bar(240, 98.8), context);
  assert.equal(broker.position, null);
  assert.deepEqual(broker.signal, { upper: null, lower: null });
  const both = { ...context, decision: { upper: 101, lower: 99 } };
  broker.observe(bar(300, 100, 102, 98), both);
  assert.equal(broker.position, null);
  broker.observe(bar(360, 102, 102, 98), both);
  assert.equal(broker.position.direction, 1);
  assert.ok(broker.position.entry > 102);
});

test('confirmed SMA reversals fill at the next open with fees and funding, subject to gap protection', () => {
  const broker = new PaperBroker({ ...settings, sl: 1 });
  const context = direction => ({ ...market, decisionKind: 'sma', decision: { direction } });
  broker.observe(bar(1800), context(1));
  broker.observe(bar(2700), context(0));
  assert.equal(broker.position.openedAt, 1800);
  broker.observe(bar(3600, 100, 100, 97), context(-1));
  assert.equal(broker.position.direction, -1);
  assert.equal(broker.ledger[0].reason, 'signal');
  assert.ok(broker.ledger[0].pnl < 0 && broker.ledger[0].carry > 0);
  assert.ok(broker.ledger[0].openCost > 0 && broker.ledger[0].closeCost > 0);
  broker.observe(bar(4500, 102), context(1));
  assert.equal(broker.position, null);
  assert.equal(broker.ledger[1].reason, 'stop');
});

test('paper replay applies a direction filter to entries and respects the opposite signal as an exit', () => {
  const broker = new PaperBroker(settings, { entryDirection: -1 });
  const context = { ...market, decisionKind: 'channel' };
  broker.observe(bar(0, 98), { ...context, decision: { upper: 101, lower: 99 } });
  assert.equal(broker.position.direction, -1);
  broker.observe(bar(60, 102), context);
  assert.equal(broker.position, null);
  assert.equal(broker.ledger[0].reason, 'signal');
  const history = rows(210);
  history.push(bar(12600, 102), bar(12660, 98));
  const result = replay(history, preset('zec-channel-10m'), settings, market, 0, 12720);
  assert.equal(result.trades, 2);
  assert.equal(result.refused, 0);
  assert.ok(result.returnPct < 0);
});

test('workbench checkpoints preserve both sides, trainable settlements and stopped entry state', () => {
  const history = rows(315);
  const now = 315 * 60;
  const opts = options('zec-channel-15m', now);
  const { account } = beginPaper(null, feed(history, now, 100), opts);
  const entry = observePaper(account, feed(history, now + 5, 101.1), now + 5, () => 'long');
  assert.equal(entry.account.broker.position.direction, 1);
  const reversal = observePaper(entry.account, feed(history, now + 10, 98.9), now + 10, () => 'short');
  const [trade] = reversal.trades;
  assert.equal(trade.strategy, opts.strategy);
  assert.equal(trade.step, 900);
  assert.equal(trade.id, 'long');
  assert.equal(trade.features.length, 22);
  assert.equal(reversal.account.broker.position.id, 'short');
  const paused = stopPaperEntries(entry.account, entry.account.runId);
  const held = observePaper(paused.account, feed(history, now + 10, 98.9), now + 10, () => 'unexpected');
  assert.equal(held.account.broker.position.id, 'long');
});

test('workbench skips an old SMA cross at start and drops expired stops while a new candle is missing', () => {
  const history = rows(285);
  const now = 285 * 60;
  history.at(-1).close = 101;
  const initial = beginPaper(null, feed(history, now, 100), options('zec-sma-15m', now));
  const next = observePaper(initial.account, feed(history, now + 5, 101), now + 5, () => 'unexpected');
  assert.equal(next.account.broker.position, null);
  const boundary = 330 * 60;
  const incomplete = rows(329);
  let { account } = beginPaper(null, feed(incomplete, boundary - 1, 100), options('zec-channel-15m', boundary - 1));
  for (const offset of [5, 25, 45]) {
    ({ account } = observePaper(account, feed(incomplete, boundary + offset, 105), boundary + offset, () => 'unexpected'));
    assert.equal(account.broker.position, null);
    assert.equal(account.broker.signal, null);
    assert.equal(account.broker.refused, 0);
  }
  assert.equal(account.running, false);
  assert.match(account.notice, /closed signal candle/);
});
