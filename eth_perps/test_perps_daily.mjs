import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { RULES } from '../extension/src/perps/portfolio-signals.js';
import { workbenchPresets } from '../extension/src/perps/strategies.js';
import { collect } from './perps_daily.mjs';

const flat = n => Array.from({ length: n }, (_, i) => [i * 86400, 100, 101, 99, 100, 30]);
const path = fileURLToPath(new URL('./perps_daily.mjs', import.meta.url));

test('stdin contract returns one daily rule per family and every permitted workbench ID', () => {
  const rows = flat(50);
  const child = spawnSync(process.execPath, [path], { input: JSON.stringify({ symbol: 'ZEC', rows }), encoding: 'utf8' });
  assert.equal(child.status, 0, child.stderr);
  assert.deepEqual(JSON.parse(child.stdout), collect({ symbol: 'ZEC', rows }));
  for (const symbol of ['ZEC', 'HYPE', 'NEAR', 'JUP', 'BNB', 'BTC', 'ETH', 'SOL']) {
    const result = collect({ symbol, rows });
    const ids = new Set([
      ...RULES.map(r => 'perps.portfolio.' + r.kind),
      ...workbenchPresets(symbol).map(p => 'perps.workbench.' + p.id),
    ]);
    assert.deepEqual(new Set(Object.keys(result)), ids);
    assert.equal(ids.size, symbol === 'ZEC' ? 81 : 13);
    for (const { title, rule, target } of Object.values(result)) {
      assert.ok(title && rule);
      assert.equal(target.length, rows.length);
      assert.ok(target.every(v => [-1, 0, 1].includes(v)));
    }
  }
});

test('future days never change a completed daily decision, including archived ensembles', () => {
  const rows = flat(210).map(([time], i) => {
    const p = 100 + Math.round(12 * Math.sin(i / 6)) + (i % 35 ? 0 : 20);
    return [time, p, p + 3, p - 3, p + i % 3 - 1, 10 + i];
  });
  const full = collect({ symbol: 'ZEC', rows });
  for (const n of [1, 7, 31, 32, 33, 83, 168]) {
    const prefix = collect({ symbol: 'ZEC', rows: rows.slice(0, n) });
    for (const [id, { target }] of Object.entries(full)) {
      assert.deepEqual(prefix[id].target, target.slice(0, n), id);
    }
  }
});

test('channel uses the prior frame, skips ambiguous wicks, resolves opening gaps and holds to reversal', () => {
  const rows = flat(36);
  rows[32] = [32 * 86400, 100, 102, 98, 101, 5];
  rows[33] = [33 * 86400, 103, 104, 97, 101, 5];
  rows[35] = [35 * 86400, 100, 101, 96, 98, 5];
  const signals = collect({ symbol: 'BNB', rows });
  assert.deepEqual(signals['perps.portfolio.channel'].target.slice(31), [0, 0, 1, 1, -1]);
});

test('a ZEC pivot needs two confirming right bars, then one cent beyond its level', () => {
  const rows = flat(9);
  rows[4][2] = 102;
  rows[7][2] = 102;
  rows[8][2] = 102.01;
  const result = collect({ symbol: 'ZEC', rows });
  assert.deepEqual(result['perps.workbench.zec-pivot-10m'].target, [0, 0, 0, 0, 0, 0, 0, 0, 1]);
});

test('a cross persists through neutral days while a reversion reaching cash exits without shorting', () => {
  const rows = flat(36);
  rows[32] = [32 * 86400, 100, 101, 89, 90, 10];
  rows[33] = [33 * 86400, 90, 92, 89, 91, 10];
  const result = collect({ symbol: 'JUP', rows });
  assert.deepEqual(result['perps.portfolio.sma'].target.slice(31), [0, -1, -1, -1, -1]);
  assert.deepEqual(result['perps.workbench.zec-zscore'].target.slice(31), [0, 1, 1, 0, 0]);
});

test('unknown, malformed and noncontiguous inputs fail before producing targets', () => {
  assert.throws(() => collect({ symbol: 'X', rows: flat(1) }), /Unsupported/);
  for (const rows of [[], [[0]], [[0, 1, 2, 2, 1, 1]], [[0, 1, 2, 1, NaN, 1]], [[1, 1, 2, 1, 1, 1]],
    [flat(1)[0], flat(3)[2]], flat(2).reverse()]) {
    assert.throws(() => collect({ symbol: 'HYPE', rows }));
  }
});
