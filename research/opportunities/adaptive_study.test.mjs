import test from 'node:test';
import assert from 'node:assert/strict';
import { costScreen, replay, run } from './adaptive_study.mjs';

const ticks = start => Array.from({ length: 92 }, (_, i) => ({
  a: 'ZEC', e: (start + i) * 1000, r: (start + i) * 1000 + 20, p: 100 + i / 100,
}));

test('archived sessions reproduce the production learner on matched ZEC windows', () => {
  const report = run();
  assert.ok(report.train.lastReceiptMs < report.test.firstReceiptMs);
  const zec = report.results.ZEC;
  assert.equal(zec.train.settled, 85);
  assert.equal(zec.test.settled, 88);
  assert.equal(zec.test.pending, 1);
  assert.ok(Math.abs(zec.scores.adaptive.maeBp - 7.974106835) < 1e-8);
  assert.ok(Math.abs(zec.scores.unchanged.maeBp - 7.504651044) < 1e-8);
  assert.equal(zec.scores.unchanged.directionAccuracy, null);
  assert.equal(zec.scores.adaptive.directionHits, 40);
  assert.equal(Object.keys(report.results).length, 5);
});

test('initial forecasts match and only adaptive coefficients learn from test labels', () => {
  const seed = replay('ZEC', ticks(1)).checkpoint;
  const original = structuredClone(seed);
  const future = ticks(1000);
  const { rows } = replay('ZEC', future, seed, seed.w);
  assert.equal(rows.length, 2);
  assert.equal(rows[0].forecasts.adaptive, rows[0].forecasts.frozen);
  assert.notEqual(rows[1].forecasts.adaptive, rows[1].forecasts.frozen);
  for (const row of rows) assert.equal(row.forecasts.pooledFrozen, row.forecasts.frozen);
  const reset = replay('ZEC', future.slice(30), seed, seed.w);
  assert.equal(rows[1].forecasts.frozen, reset.rows[0].forecasts.adaptive);
  future[60].p += 1;
  const changed = replay('ZEC', future, seed, seed.w);
  assert.deepEqual(rows[0].forecasts, changed.rows[0].forecasts);
  assert.notEqual(rows[0].actual, changed.rows[0].actual);
  assert.deepEqual(seed, original);
});

test('reject reused data, receipt disorder and cancel forecasts across gaps', () => {
  const input = ticks(1);
  const seed = replay('ZEC', input).checkpoint;
  assert.throws(() => replay('ZEC', input, seed, seed.w), /overlap/);
  assert.throws(() => replay('ZEC', input.toReversed()), /unordered/);
  input.splice(40, 1);
  const { coverage } = replay('ZEC', input);
  assert.equal(coverage.canceled, 1);
  assert.equal(coverage.settled, 0);
});

test('the cost hurdle only selects on predictions and abstention has no trade average', () => {
  const rows = [{ actual: 100, forecasts: { signal: 1, flat: 0 } },
    { actual: -50, forecasts: { signal: 55, flat: 0 } }];
  const [all, gated] = costScreen(rows, 'signal');
  assert.equal(all.accepted, 2);
  assert.equal(gated.accepted, 1);
  assert.ok(gated.meanNetBpPerTrade < -100);
  assert.equal(gated.meanNetBpPerWindow, gated.meanNetBpPerTrade / 2);
  assert.equal(costScreen(rows, 'flat')[0].meanNetBpPerTrade, null);
});
