import test from 'node:test';
import assert from 'node:assert/strict';
import { gzipSync } from 'node:zlib';

import { compare, hourMarks, replay } from './quotes.mjs';
import { TARGETS } from '../../extension/src/1000x/reversal-study.js';

function model(observation) {
  const six = Array(6).fill(0), five = Array(5).fill(0);
  return {
    cohort: { symbol: 'BTC', observation },
    features: ['bp', 'sign', 'local_rms', 'progress', 'retreat', 'last_second'], targets: TARGETS,
    neighbors: { x: Array(80).fill(six), y: Array(80).fill([0, 1, 4, 7, 2]),
      mean: six, scale: six.map(() => 1) },
    means: Object.fromEntries(TARGETS.map(k => [k, 1])),
    stack: { columns: [4], intercept: 0, mean: five, scale: [1], weights: [1] },
    cutoffs: { early_bust: 0.5, touch_even: 0.5, mfe_bp: 2, remaining_sec: 10, net: 1, rank: 1 },
  };
}
const zeros = Array(6).fill(0);
const bundle = {
  3: model(3), 6: model(6),
  prior: { mean: zeros, scale: zeros.map(() => 1), offset: zeros, center: [0, 0],
    coefficients: zeros.map(() => [0, 0]), risk_cutoff: 0.1 },
};

function series(after = 100, cutoff = 73_000) {
  const marks = [];
  for (let t = 0; t <= 125_000; t += 500) {
    marks.push({ at: t, received: t, price: t < 65_000 ? 100 : t < cutoff ? 100.04 : after });
  }
  return marks;
}
const run = (marks, end = 126_000) => replay('BTC', bundle, marks, [{ start: 0, end, period: 'fresh' }]);

test('the decision receipt is excluded and the six-second clock can use the next observation', () => {
  const { rows: [a, b] } = run(series(100, 68_000));
  assert.deepEqual([a.decision_at, a.decision_price, a.retracedBefore, a.keep_robust], [67_500, 100.04, false, true]);
  assert.deepEqual([b.decision_at, b.decision_price, b.retracedBefore, b.keep_robust], [70_500, 100, true, false]);
  assert.equal(a.remaining_sec, 0);
  assert.equal(a.received, b.received);
  assert.equal(b.keep_old_risk, null);
});

test('altering future prices changes the simulated outcome but neither decision', () => {
  const { rows: actual } = run(series());
  const { rows: changed } = run(series(100.15, 74_000));
  const inputs = row => Object.fromEntries(Object.entries(row).filter(([name]) =>
    /^(pred_|keep_|decision|received|retracedBefore|withoutBest|progress|retreat|last_second)/.test(name)));
  assert.equal(actual.length, 2);
  assert.deepEqual(actual.map(inputs), changed.map(inputs));
  assert.notDeepEqual(actual.map(r => r.net), changed.map(r => r.net));
  assert.equal(changed[0].bust, 1);
});

test('incomplete or interrupted paths cannot settle and the right window edge is exclusive', () => {
  const broken = run(series().filter(q => q.at < 79_000 || q.at > 81_000));
  assert.equal(broken.audit.decisions, 2);
  assert.equal(broken.audit.cancellations['Gap in oracle marks'], 1);
  assert.equal(broken.rows.length, 0);
  assert.equal(run(series().slice(0, -1)).rows.length, 0);
  assert.equal(run(series(), 125_000).rows.length, 0);
});

test('duplicate or unordered quotes invalidate the input', () => {
  const marks = series();
  assert.throws(() => run([...marks, marks.at(-1)]), /Duplicate/);
  assert.throws(() => run([marks[1], marks[0]]), /out-of-order/);
});

test('truncated files, partial edges, wrong assets and receipts outside the hour fail', () => {
  const compress = rows => gzipSync(rows.map(q => JSON.stringify(q)).join('\n'));
  const q = t => ({ a: 'BTC', e: t, r: t + 50, p: 100 });
  const read = rows => [...hourMarks(compress(rows), 'BTC', 0)];
  const start = q(100), end = q(3_599_900);
  const rows = [...Array.from({ length: 7200 }, (_, i) => q(i * 500)), end];
  assert.equal(read(rows).length, rows.length);
  assert.throws(() => read([start, end]), /Missing minute/);
  assert.throws(() => read([start]), /Partial/);
  assert.throws(() => read([end]), /Partial/);
  assert.throws(() => read([start, { ...end, a: 'SOL' }]), /wrong shard/);
  assert.throws(() => read([start, q(3_600_000)]), /wrong shard/);
  assert.throws(() => [...hourMarks(compress([start, end]).subarray(0, -5), 'BTC', 0)]);
});

test('the reference check rejects extra, missing, duplicated or altered outcomes', () => {
  const { rows } = run(series());
  const names = Object.keys(rows[0]);
  const encode = records => [names.join(','), ...records.map(r => names.map(k =>
    typeof r[k] === 'boolean' ? r[k] ? 'True' : 'False' : r[k]).join(','))].join('\n');
  const csv = encode(rows);
  assert.equal(compare(rows, csv).rows, 2);
  assert.throws(() => compare([rows[0]], csv), /Missing/);
  assert.throws(() => compare(rows, encode([rows[0]])), /Unexpected/);
  assert.throws(() => compare(rows, encode([rows[0], rows[0]])), /duplicate/);
  assert.throws(() => compare([rows[0], rows[0]], csv), /Duplicate/);
  assert.throws(() => compare([{ ...rows[0], net: 0 }, rows[1]], csv), /mismatch/);
});
