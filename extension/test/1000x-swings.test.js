import test from 'node:test';
import assert from 'node:assert/strict';
import { PriceSwings, SWING_STEPS } from '../src/1000x/swings.js';
import { computeIndicators } from '../src/1000x/indicators.js';

const source = Object.freeze({ symbol: 'SOL', feedId: 1, marketAddress: 'A'.repeat(32),
  kind: 'oracle-ohlc', stream: 'fixed_rate@200ms' });
function tick(price, time, identity = source, receivedMs = time + 50) {
  return { symbol: identity?.symbol, sourceIdentity: identity, status: 'backfilling',
    streamStatus: 'live', quote: { price, exchangeMs: time, receivedMs } };
}
function feed(model, price, time, ...rest) {
  const snapshot = tick(price, time, ...rest);
  model.observe(snapshot, snapshot.quote.receivedMs);
  return model.read(snapshot.quote.receivedMs);
}

test('the first reversal fixes the earlier low only when its threshold trades', () => {
  const swings = new PriceSwings('SOL');
  assert.equal(swings.read(0).state, 'waiting');
  assert.equal(feed(swings, 100, 100).state, 'tracking');
  assert.deepEqual(feed(swings, 100.02999, 300).history, []);
  const leg = feed(swings, 100.03, 500);
  assert.equal(leg.state, 'up');
  assert.deepEqual(leg.history, [{ kind: 'low', comparison: null, price: 100, at: 100,
    confirmedAt: 500, receivedAt: 550, confirmationPrice: 100.03, legBp: null, durationMs: null }]);
  assert.ok(Math.abs(leg.legBp - 3) < 1e-9);
  assert.equal(leg.elapsedMs, 400);
  assert.equal(leg.retraceBp, 0);
  assert.deepEqual(leg.forming, { kind: 'high', price: 100.03, at: 500 });
});

test('ties keep the first extreme, a partial retracement moves no confirmed turn', () => {
  const m = new PriceSwings('SOL');
  feed(m, 100, 100);
  const down = feed(m, 99.97, 300);
  assert.equal(down.state, 'down');
  feed(m, 99, 500);
  feed(m, 99, 700);
  const partial = feed(m, 99.02, 900);
  assert.ok(partial.retraceBp > 2 && partial.retraceBp < 3);
  assert.deepEqual(partial.history, down.history);
  const up = feed(m, partial.level, 1100);
  assert.equal(up.state, 'up');
  assert.equal(up.history[0].at, 500);
  assert.equal(up.history[0].confirmedAt, 1100);
  assert.equal(up.history[0].durationMs, 400);
  assert.equal(up.history[0].legBp, -100);
  assert.equal(up.history[1], down.history[0]);
  assert.equal(feed(m, 101, 1300).forming.price, 101);
  assert.equal(up.forming.price, partial.level);
});

test('higher, lower and equal refer to the preceding turn of the same kind', () => {
  const m = new PriceSwings('SOL');
  const states = [100, 101, 100.5, 102, 100.25, 102, 101].map((p, i) => feed(m, p, i * 250));
  assert.deepEqual(states.at(-1).history.map(p => [p.kind, p.comparison]), [
    ['high', 'Equal'], ['low', 'Lower'], ['high', 'Higher'], ['low', 'Higher'], ['high', null], ['low', null],
  ]);
});

test('streaming pivots agree with independent chart ZigZag at every prefix, including after eviction', () => {
  const prices = Array.from({ length: 120 }, (_, i) => 99 + Math.sin(i * .9) * .18 + Math.cos(i * .07) * .1);
  const candles = prices.map((close, i) => ({ time: 100 + i, open: close, high: close, low: close, close }));
  for (const bp of SWING_STEPS) {
    const model = new PriceSwings('SOL', bp);
    const reference = computeIndicators(candles, { zigzag: { reversalPercent: bp / 100 } }).zigzag;
    assert.ok(reference.confirmed.length > 8);
    for (const { time, close } of candles) {
      const { history } = feed(model, close, time * 1000);
      const expected = reference.confirmed.filter(p => p.confirmedAt <= time).slice(-8).reverse();
      assert.deepEqual(history.map(p => ({ time: p.at / 1000, value: p.price,
        kind: p.kind, confirmedAt: p.confirmedAt / 1000 })), expected);
    }
  }
});

test('changing sensitivity cannot reinterpret earlier ticks or re-seed an expired price', () => {
  const m = new PriceSwings('SOL');
  feed(m, 100, 10);
  const current = feed(m, 100.05, 210);
  m.setThreshold(3, 300);
  assert.deepEqual(m.read(300), current);
  assert.throws(() => m.setThreshold(0, 300), RangeError);
  m.setThreshold(20, 300);
  assert.deepEqual(m.read(300), { bp: 20, state: 'tracking', low: 100.05, high: 100.05, history: [] });
  assert.equal(feed(m, 100, 410).state, 'tracking');
  m.setThreshold(5, 2411);
  assert.equal(m.read(2411).state, 'waiting');
});

test('history refresh and chart errors leave a live stream alone, disconnect and stale clock clear it', () => {
  const m = new PriceSwings('SOL');
  feed(m, 100, 100);
  const first = feed(m, 102, 300);
  m.observe({ ...tick(102, 300), intervalSec: 3600, status: 'error' }, 1000);
  assert.deepEqual(m.read(2300), first);
  assert.equal(m.read(2301).state, 'waiting');
  assert.equal(feed(m, 90, 2450).state, 'tracking');
  m.observe({ ...tick(103, 2500), streamStatus: 'connecting' }, 2550);
  assert.deepEqual(m.read(2550).history, []);
  assert.equal(feed(m, 80, 2700).state, 'tracking');
});

test('gaps in either clock and source changes cannot produce a cross-gap pivot', () => {
  for (const [time, id, receipt] of [
    [2401, source, 2451], [2100, source, 2700], [500, { ...source, feedId: 2 }, 550],
    [500, { ...source, marketAddress: 'B'.repeat(32) }, 550],
  ]) {
    const m = new PriceSwings('SOL');
    feed(m, 100, 100);
    feed(m, 110, 300);
    const view = feed(m, 90, time, id, receipt);
    assert.equal(view.state, 'tracking');
    assert.deepEqual(view.history, []);
  }
});

test('bad, stale or contradictory ticks remove directional claims on both clocks', () => {
  for (const bad of [null, tick(99, 400, null), tick(99, 400, { ...source, symbol: 'ETH' }),
    tick(99, 400, { ...source, stream: 'wrong' }), tick(0, 400), tick(NaN, 400), tick(Infinity, 400),
    tick(100, 300), tick(99, 250), tick(99, 320, source, 340), tick(99, 450, source, 400),
    tick(99, 500, source, 950), tick(99, 540, source, NaN), tick(99, NaN)]) {
    const m = new PriceSwings('SOL');
    feed(m, 100, 100);
    feed(m, 110, 300);
    m.observe(bad, 600);
    assert.equal(m.read(600).state, 'waiting');
    assert.deepEqual(m.read(600).history, []);
  }
});
