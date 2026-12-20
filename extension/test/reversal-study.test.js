import test from 'node:test';
import assert from 'node:assert/strict';
import { forecast, historyKey, LIMIT, mergeHistory, readBundle, ReversalStudy, summarize, TARGETS } from '../src/1000x/reversal-study.js';

function fit(sec, net = -1) {
  const six = Array(6).fill(0);
  const five = Array(5).fill(0);
  return {
    cohort: { observation: sec, symbol: 'SOL' },
    features: ['bp', 'sign', 'local_rms', 'progress', 'retreat', 'last_second'], targets: TARGETS,
    neighbors: { mean: six, scale: six.map(() => 1), x: Array(81).fill(six),
      y: Array.from({ length: 81 }, (_, i) => [i < 20 ? 1 : 0, i < 40 ? 1 : 0, 3, 5, i === 80 ? 999 : net]) },
    stack: { columns: [0, 1, 2, 3, 4], mean: five, scale: five.map(() => 1), weights: [0, 0, 0, 0, 1], intercept: 0 },
    cutoffs: { early_bust: 0.25, touch_even: 0.5, mfe_bp: 3, remaining_sec: 5, net: -1, rank: -1 },
  };
}
function bundle(net) {
  const six = Array(6).fill(0);
  return { 3: fit(3, net), 6: fit(6, net),
    prior: { center: [0, 0.2], mean: six, offset: six, scale: six.map(() => 1),
      coefficients: six.map(() => [0, 0]), risk_cutoff: 0.2 } };
}
const decision = (at = 1000, observation = 3) => ({
  type: 'decision', at, observation, decision: at + observation * 1000,
  features: [4, 1, 0, 0, 0, 0], retraced: false, bp: 4, sign: 1,
});
const outcome = (at = 1000, observation = 3, net = -1) => ({
  type: 'outcome', at, observation, net, net_slip: net - 10, net_fast: net + 1, net_slow: net - 1,
  early_bust: 0, bust: 0, touch_even: true, mfe_bp: 4, remaining_sec: 10, censored: false,
});

test('unknown or tampered model bundles fail closed', async () => {
  await assert.rejects(readBundle(new Uint8Array(), 'SOL'), /Wrong model/);
  await assert.rejects(readBundle(new Uint8Array(2268060), 'BTC'), /checksum/);
  assert.equal(forecast(bundle(), 'ZEC', decision()), null);
  assert.equal(forecast(bundle(), 'SOL', { ...decision(), features: [4, 1, null, 0, 0, 0] }), null);
  assert.notEqual(historyKey('BTC'), historyKey('SOL'));
});

test('stable neighbor tie order and inclusive rank thresholds do not imply positive net', () => {
  const result = forecast(bundle(), 'SOL', decision());
  assert.deepEqual(result.predicted, { early_bust: 0.25, touch_even: 0.5, mfe_bp: 3, remaining_sec: 5, net: -1 });
  assert.equal(result.joint, -1);
  for (const rule of [...TARGETS, 'rank', 'old_risk']) assert.equal(result.keep[rule], true);
  assert.equal(result.keep.joint, false);
  assert.equal(forecast(bundle(0), 'SOL', decision()).keep.joint, false);
  assert.equal(forecast(bundle(), 'SOL', decision(1000, 6)).keep.old_risk, undefined);
});

test('exploratory rule rejects already retraced moves and dependence on one neighbor', () => {
  const model = bundle();
  model[3].neighbors.y[0][4] = 100;
  const r = forecast(model, 'SOL', decision());
  assert.equal(r.keep.joint, true);
  assert.equal(r.withoutBest, -1);
  assert.equal(r.keep.robust, false);
  assert.equal(forecast(bundle(1), 'SOL', decision()).keep.robust, true);
  assert.equal(forecast(bundle(1), 'SOL', { ...decision(), retraced: true }).keep.robust, false);
});

test('future labels cannot change selections, cross clocks or resurrect a canceled path', () => {
  const study = new ReversalStudy('SOL', bundle());
  assert.equal(study.consume(outcome()), null);
  study.consume(decision());
  study.consume(decision(1000, 6));
  study.consume({ type: 'cancel', at: 1000, observation: 6 });
  assert.equal(study.consume(outcome(1000, 6)), null);
  assert.equal(study.consume(outcome(999)), null);
  const r = study.consume({ ...outcome(), keep: { joint: true }, joint: 900 });
  assert.equal(r.keep.joint, false);
  assert.equal(r.joint, -1);
  assert.equal(study.consume(outcome()), null);
  study.consume(decision());
  study.consume({ type: 'cancel', at: 1000 });
  assert.equal(study.consume(outcome()), null);
});

test('settled ledger deduplicates, bounds size, rejects incomplete records and counts cash correctly', () => {
  const study = new ReversalStudy('SOL', bundle());
  const rows = [-2, 9].map((net, i) => {
    study.consume(decision(1000 + i));
    return study.consume(outcome(1000 + i, 3, net));
  });
  const data = mergeHistory(rows, [null, { ...rows[0], at: 5, net: NaN }, { ...rows[0], net: 999 }]);
  assert.equal(data.length, 2);
  assert.deepEqual(mergeHistory([], [
    { ...rows[0], net: -100 }, { ...rows[0], net_slow: -101 },
    { ...rows[0], predicted: { ...rows[0].predicted, early_bust: 1.1 } },
    { ...rows[0], keep: { ...rows[0].keep, robust: true } },
  ]), []);
  const report = summarize(data, 3);
  assert.equal(report.touches, 2);
  assert.equal(report.survived, 1);
  assert.equal(report.waitError, 5);
  const all = report.policies.find(p => p.name === 'all');
  assert.equal(all.net, 3.5);
  assert.equal(all.withoutBest, -2);
  assert.equal(all.slip, -6.5);
  const joint = report.policies.find(p => p.name === 'joint');
  assert.equal(joint.net, null);
  assert.equal(joint.perSignal, 0);
  assert.equal(summarize(data, 6).policies[0].perSignal, null);
  const bounded = mergeHistory([], Array.from({ length: LIMIT + 4 }, (_, i) => ({ ...rows[0], at: i + 1 })));
  assert.equal(bounded.length, LIMIT);
  assert.equal(bounded.at(-1).at, 5);
});
