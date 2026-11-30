import test from 'node:test';
import assert from 'node:assert/strict';

import { callOf, veryNoCrowd, prepare, seeded, runStrategy, summarize, strategyGrid, STRONG, LEAN, SIDES, sideReport, SIDE_MIN_TRADES, regimeOf, ClusteredMean, regimeReport, REGIME_MIN_TRADES } from '../tools/lib/scalp-backtest.mjs';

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

test('a one-sided run refuses every entry the other way, swings included, and keeps its closing rules', () => {
  // Strong up, then strong down, in turn: a two-sided run swings both ways; a short-only one only shorts.
  const n = 900, time = [], close = [], score = [], ready = [];
  for (let i = 0; i < n; i++) {
    time.push(1_800_000_000 + i);
    close.push(100 * (1 + 0.3e-4 * Math.sin(i / 25)));
    const phase = i % 150;
    // Each strong call lasts 20 s, so it still shows when the close it caused lands: that is when a swing opens.
    score.push(phase >= 1 && phase <= 20 ? 0.9 : phase >= 76 && phase <= 95 ? -0.9 : 0);
    ready.push(true);
  }
  const stretch = prepare({ time, close, high: close, low: close, score, ready });
  const strategy = strategyGrid().find(s => s.name === 'enter strong · opposite · showing · cd0 · swing on · 100x');
  assert.ok(strategy, 'a swinging strategy');
  const sides = r => new Set(r.map(x => x.side));
  assert.deepEqual([...sides(runStrategy([stretch], strategy))].sort(), ['long', 'short']);
  const short = runStrategy([stretch], strategy, 7, { only: 'short' }), long = runStrategy([stretch], strategy, 7, { only: 'long' });
  assert.ok(short.length > 0 && short.every(r => r.side === 'short'), 'short only: no long, not even as a swing');
  assert.ok(long.length > 0 && long.every(r => r.side === 'long'));
  assert.ok(short.every(r => r.reason === 'opposite'), 'a short still closes on the strong call the other way');
  assert.deepEqual(SIDES, [null, 'short', 'long']);
  assert.throws(() => runStrategy([stretch], strategy, 7, { only: 'up' }), /only must be/);
});

test('the side report counts, medians and best of each side, and calls a verdict only when every recording agrees', () => {
  const r = (mean, se = 1, trades = 50) => ({ trades, meanNetPct: mean, seNetPct: se });
  const summary = { strategies: 3, sets: {
    up: { seconds: 7200, driftBp: 120, results: {
      a: { shortOnly: r(-5), longOnly: r(-2) }, b: { shortOnly: r(-1), longOnly: r(3, 1) }, c: { shortOnly: r(2, 0.5), longOnly: r(1) },
      thin: { shortOnly: r(9, 1, SIDE_MIN_TRADES - 1), longOnly: r(0) },
    } },
    flat: { seconds: 3600, driftBp: -10, results: { a: { shortOnly: r(-3), longOnly: r(-1) }, b: { shortOnly: r(-2), longOnly: r(-1) } } },
  } };
  const report = sideReport(summary);
  assert.equal(report.strategies, 3);
  const up = report.sets.find(s => s.set === 'up');
  assert.deepEqual({ compared: up.compared, shortBeatsLong: up.shortBeatsLong, medianShortOnly: up.medianShortOnly, medianLongOnly: up.medianLongOnly, coinHours: up.coinHours, driftBp: up.driftBp },
    { compared: 3, shortBeatsLong: 1, medianShortOnly: -1, medianLongOnly: 1, coinHours: 2, driftBp: 120 }, 'a strategy short of trades on a side is not compared');
  assert.deepEqual({ positiveShortOnly: up.positiveShortOnly, positiveLongOnly: up.positiveLongOnly }, { positiveShortOnly: 1, positiveLongOnly: 1 });
  assert.equal(up.bestShortOnly.strategy, 'c', 'the best short-only of those with enough trades');
  assert.equal(up.bestLongOnly.strategy, 'b');
  assert.equal(report.verdict, 'long', 'long-only did better in most strategies on every recording');
  assert.equal(report.anyShortOnlyPositive, true);
  summary.sets.flat.results.a.shortOnly = r(5); summary.sets.flat.results.b.shortOnly = r(4);
  assert.equal(sideReport(summary).verdict, 'mixed', 'recordings that disagree give no verdict');
  assert.deepEqual(sideReport({}), { strategies: null, sets: [], verdict: 'mixed', anyShortOnlyPositive: false });
});

test('the market of a call comes from its own slopes only, and a gate refuses entries outside it', () => {
  assert.equal(regimeOf(-1, -2), 'both down');
  assert.equal(regimeOf(1, 2), 'both up');
  assert.equal(regimeOf(-1, 2), 'mixed');
  assert.equal(regimeOf(0, -2), 'mixed', 'a flat slope is not a direction');
  assert.equal(regimeOf(null, -2), 'unknown');
  assert.equal(regimeOf(-1, NaN), 'unknown');
  // Clustered standard error by hand: clusters a = [1, 3], b = [5]; mean 3; residual sums -2 and +2.
  const m = new ClusteredMean();
  m.add(1, 'a'); m.add(3, 'a'); m.add(5, 'b'); m.add(NaN, 'b');
  assert.deepEqual(m.result, { trades: 3, clusters: 2, mean: 3, se: Math.sqrt((4 + 4) * 2) / 3 });
  assert.deepEqual(new ClusteredMean().result, { trades: 0, clusters: 0, mean: null, se: null });
  // A short-only run gated to a "down market" that only the second half of the stretch is in.
  const n = 900, time = [], close = [], score = [], ready = [];
  for (let i = 0; i < n; i++) {
    time.push(1_800_000_000 + i); close.push(100 * (1 + 0.3e-4 * Math.sin(i / 25)));
    const phase = i % 150; score.push(phase >= 1 && phase <= 20 ? 0.9 : phase >= 76 && phase <= 95 ? -0.9 : 0); ready.push(true);
  }
  const bars = prepare({ time, close, high: close, low: close, score, ready });
  bars.forEach((bar, i) => { bar.slope1h = i < 450 ? 1 : -1; bar.slope1d = -1; });
  const strategy = strategyGrid().find(s => s.name === 'enter strong · opposite · showing · cd0 · swing on · 100x');
  const gated = runStrategy([bars], strategy, 7, { only: 'short', gate: bar => (regimeOf(bar.slope1h, bar.slope1d) === 'both down' ? '' : 'not down') });
  const free = runStrategy([bars], strategy, 7, { only: 'short' });
  assert.ok(gated.length > 0 && gated.length < free.length, `gated ${gated.length} of ${free.length}`);
  assert.ok(gated.every(r => r.side === 'short' && (r.callMs / 1000 - time[0]) >= 450), 'every gated entry was called in the down half');
});

test('the regime report: medians, sure counts and short against long, per market', () => {
  const c = (mean, se = 1, trades = REGIME_MIN_TRADES) => ({ net: { trades, clusters: 10, mean, se } });
  const summary = { seconds: 100, drift30sBp: { 'both down': { mean: -0.01 } }, results: {
    a: { shortOnly: { 'both down': c(3, 1) }, longOnly: { 'both down': c(-1) }, shortInDown: { all: c(3, 1) }, longInUp: {} },
    b: { shortOnly: { 'both down': c(-4) }, longOnly: { 'both down': c(-2) }, shortInDown: { all: c(-4) }, longInUp: {} },
    thin: { shortOnly: { 'both down': c(50, 1, REGIME_MIN_TRADES - 1) }, longOnly: { 'both down': c(0) }, shortInDown: {}, longInUp: {} },
  } };
  const r = regimeReport(summary, ['all', 'both down']);
  assert.deepEqual(r.variants.shortOnly['both down'], { strategies: 2, trades: 2 * REGIME_MIN_TRADES, medianNetPct: -0.5, surePositive: 1, sureNegative: 1 });
  assert.deepEqual(r.shortVsLong['both down'], { strategies: 2, shortBetter: 1, medianGap: 1 });
  assert.equal(r.variants.shortInDown.all.surePositive, 1);
  assert.deepEqual(r.variants.longInUp.all, { strategies: 0, trades: 0, medianNetPct: null, surePositive: 0, sureNegative: 0 });
  assert.equal(r.drift30sBp['both down'].mean, -0.01);
});
