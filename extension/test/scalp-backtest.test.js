import test from 'node:test';
import assert from 'node:assert/strict';

import { callOf, veryNoCrowd, prepare, seeded, runStrategy, summarize, strategyGrid, STRONG, LEAN } from '../tools/lib/scalp-backtest.mjs';

test('the recorded score becomes the window call; the grid covers every setting once', () => {
  assert.deepEqual(callOf(0.8, true), { ready: true, direction: 'up', tier: 'strong', net: 0.8 });
  assert.deepEqual(callOf(-0.5, true), { ready: true, direction: 'down', tier: 'lean', net: -0.5 });
  assert.equal(callOf(0.1, true).tier, 'mixed');
  assert.equal(callOf(0.9, false).tier, 'warming');
  assert.deepEqual([STRONG, LEAN], [0.75, 0.375]);
  const grid = strategyGrid();
  assert.equal(grid.length, 936);
  assert.equal(new Set(grid.map(s => s.name)).size, grid.length);
  assert.ok(grid.every(s => !s.options.swing || s.options.closeOnOpposite || s.options.closeOnSecondOpposite), 'a swing only where an opposite call can close');
  const a = seeded(7), b = seeded(7);
  assert.deepEqual([a(), a(), a()], [b(), b(), b()], 'the same draws for every strategy');
  const strong = { tier: 'strong', direction: 'up' }, slopes = [{ window: 5, ready: true, slopeVote: 1 }, { window: 10, ready: true, slopeVote: 1 }];
  assert.equal(veryNoCrowd(strong, slopes, [{ window: 30, direction: 'up' }]), 'up');
  assert.equal(veryNoCrowd(strong, slopes, [{ window: 30, direction: null }]), null);
});

test('a strategy runs the window\'s own paper trades over a recorded stretch', () => {
  // Strong up for 3 s, then mixed; price rises 0.5 bp a second for a minute, then falls back: one trade per burst.
  const n = 600, time = [], close = [], score = [], ready = [];
  for (let i = 0; i < n; i++) {
    time.push(1_800_000_000 + i);
    close.push(100 * (1 + 0.5e-4 * (i % 120 < 60 ? i % 120 : 120 - (i % 120))));
    score.push(i % 120 >= 1 && i % 120 <= 3 ? 0.9 : i % 120 >= 40 && i % 120 <= 42 ? -0.5 : 0);
    ready.push(i >= 0);
  }
  const stretch = prepare({ time, close, high: close, low: close, score, ready });
  assert.equal(stretch.length, n);
  const strategy = strategyGrid().find(s => s.name === 'enter strong · reversal · showing · cd0 · swing off · 100x');
  const results = runStrategy([stretch], strategy);
  assert.ok(results.length >= 4, `trades: ${results.length}`);
  assert.ok(results.every(r => r.paper && r.side === 'long' && r.reason === 'reversal' && r.bp > 0), 'each long closes on the lean down, in profit');
  const sum = summarize(results);
  assert.equal(sum.trades, results.length);
  assert.ok(sum.meanNetPct > 0 && sum.winRate === 1 && sum.liquidated === 0);
  assert.deepEqual(summarize([]), { trades: 0, meanNetPct: null, seNetPct: null, winRate: null, liquidated: 0, meanMoveBp: null, totalNetPct: 0, meanTookS: null });
});
