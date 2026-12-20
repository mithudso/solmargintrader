import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { gunzipSync, gzipSync } from 'node:zlib';
import { KEYS, MARKETS, predict, unpack } from '../../extension/src/1000x/profit-policy.js';
import { PROFIT_DATA } from '../../extension/src/1000x/profit-data.js';
import { opportunities, run, train, WINDOWS } from './sniper_profit.mjs';

const flatAfterTurn = t => t < 30_000 ? 100 : 100.04;
function marks(end = 75_000, price = flatAfterTurn, start = 0) {
  return Array.from({ length: end / 500 + 1 }, (_, i) => {
    const at = start + i * 500;
    return { at, received: at + 100, price: price(i * 500) };
  });
}

test('a turn and refresh use receipt times and all arms require the same 45s clearance', () => {
  const audit = {};
  const rows = [...opportunities('SOL', marks(), [], audit)];
  assert.deepEqual(audit, { marks: 151, resets: 1, decisions: 10, incomplete: 9 });
  assert.deepEqual(rows.slice(0, 2).map(r => [r.signal.at, r.signal.trigger]), [[30100, 'turn'], [35100, 'refresh']]);
  assert.ok(rows.slice(1).every(r => r.actual === null));
  assert.equal([...opportunities('SOL', marks(74_500))][0].actual, null);
  const { actual } = rows[0];
  assert.equal(actual.remainingBp, 0);
  assert.equal(actual.remainingSec, 0);
  for (const key of KEYS) {
    const leg = actual[key];
    // Receipt at 30100 + 2s misses the 32000 exchange mark. Entry is 32500.
    assert.equal(leg.endMs, 52600);
    assert.equal(leg.stressEndMs, 57600);
    assert.equal(leg.net, -Number(key.match(/\d+/)[0]) / 100);
    assert.ok(leg.stress < leg.net);
  }
});

test('appending a price reversal cannot rewrite an earlier signal or change its decision', () => {
  const start = PROFIT_DATA.endMs;
  const prefix = marks(35_000, flatAfterTurn, start);
  const before = [...opportunities('BTC', prefix)];
  const after = [...opportunities('BTC', marks(80_000, t => t <= 35_000 ? flatAfterTurn(t) : 99, start))];
  assert.equal(before.length, 2);
  for (const [i, { signal, actual }] of before.entries()) {
    assert.equal(actual, null);
    assert.deepEqual(after[i].signal, signal);
    assert.deepEqual(predict(after[i].signal, PROFIT_DATA, true), predict(signal, PROFIT_DATA, true));
    assert.equal(after[i].actual.follow1000.bust, Number(i === 0));
  }
});

test('continuation ends on the next turn and an intralock bust survives a rebound', () => {
  const tape = marks(75_000, t => t < 35_000 ? flatAfterTurn(t) : t < 36_000 ? 100.07 : t < 37_000 ? 99.96 : 101);
  const [{ actual }] = opportunities('ZEC', tape);
  assert.equal(actual.remainingSec, 5);
  assert.ok(Math.abs(actual.remainingBp - 3 / 1.0004) < 1e-9);
  assert.deepEqual(actual.follow1000, {
    net: -100, bust: 1, endMs: 36100, stress: -100, stressBust: 1, stressEndMs: 36100,
  });
  assert.equal(actual.follow500.bust, 0);
  assert.ok(actual.follow500.net > 100);
});

test('a down swing includes the 30s boundary and excludes the next, larger drop', () => {
  const tape = marks(75_000, t => t < 30_000 ? 100 : t < 60_000 ? 99.96 : t === 60_000 ? 99.90 : 99.2);
  const [{ signal, actual }] = opportunities('SOL', tape);
  assert.equal(signal.direction, 'down');
  assert.equal(actual.remainingSec, 30);
  assert.ok(Math.abs(actual.remainingBp - 6 / 0.9996) < 1e-9);
});

test('peer ticks at the decision receipt are excluded and a missing reference stays unavailable', () => {
  const peer = symbol => [symbol, marks(30_000, t => t < 29_000 ? 100 : t < 30_000 ? 100.02 : 99).values()];
  const target = marks(30_000);
  const cross = peers => [...opportunities('SOL', target, peers)][0].signal.cross;
  assert.equal(cross([peer('BTC'), peer('ETH')]), 'agree');
  assert.equal(cross([peer('BTC')]), 'unavailable');
  function* corruptTail() {
    yield { at: 40_000, received: 40_100, price: 100 };
    throw Error('damaged final shard');
  }
  assert.throws(() => [...opportunities('SOL', target, [['ETH', corruptTail()]])], /damaged final shard/);
});

test('gaps censor pending outcomes and require another warm-up', () => {
  const audit = {};
  const tape = marks(40_000).concat(marks(75_000, flatAfterTurn, 45_000));
  const rows = [...opportunities('ETH', tape, [], audit)];
  assert.equal(audit.resets, 2);
  assert.deepEqual(rows.filter(r => r.actual).map(r => r.signal.at), [75_100]);
  assert.deepEqual(rows.slice(0, 3).map(r => r.signal.at), [30_100, 35_100, 40_100]);
  assert.equal(audit.incomplete, rows.length - 1);
  assert.throws(() => [...opportunities('SOL', [null])], /Unattributed receipt boundary/);
  assert.throws(() => [...opportunities('SOL', tape, [['BTC', [null].values()]])], /Unattributed receipt boundary/);
});

test('training counts each complete observation once per bin and requires 60 samples', () => {
  const tape = [...opportunities('SOL', marks(400_000))];
  const complete = tape.filter(r => r.actual).slice(0, 60);
  const cutoff = 500_000;
  assert.deepEqual(train([...complete.slice(0, 59), tape.at(-1)], cutoff).cells, {});
  const model = train(complete, cutoff);
  const estimates = unpack(model.cells.SOL);
  assert.equal(estimates.samples, 60);
  assert.equal(estimates.byKey.follow1000.net, -10);
  assert.equal(estimates.byKey.fade500.net, -5);
  assert.equal(estimates.byKey.follow1000.large, 0);
  assert.ok(estimates.byKey.follow1000.stress < -10);
  const { signal } = complete[0];
  for (const at of [undefined, NaN, cutoff - 1]) {
    assert.throws(() => predict({ ...signal, at }, model), /unavailable for this date/);
  }
  const evaluation = predict({ ...signal, at: cutoff }, model, true);
  assert.deepEqual(evaluation.baseline, estimates);
  assert.equal(evaluation.decisions.policy, 'cash');
});

test('training refuses crossed boundaries, invalid clocks and nonfinite observations', () => {
  const [row] = opportunities('SOL', marks());
  const cutoff = 90_000;
  for (const at of [-1, NaN, cutoff]) {
    assert.throws(() => train([{ signal: { ...row.signal, at }, actual: null }], cutoff), /Training decision/);
  }
  assert.throws(() => train([row], NaN), /Invalid training cutoff/);
  for (const field of ['endMs', 'stressEndMs']) {
    for (const value of [NaN, row.signal.at - 1, cutoff]) {
      const copy = structuredClone(row);
      copy.actual.fade500[field] = value;
      assert.throws(() => train([copy], cutoff), /Training outcome/);
    }
  }
  row.actual.fade500.stress = Infinity;
  assert.throws(() => train([row], cutoff), /Nonfinite training observation/);
});

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
test('offline replay binds model and JSONL digests to disjoint times and never overwrites results', async t => {
  const root = mkdtempSync(join(tmpdir(), 'sniper-replay-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const [start, end] = WINDOWS.reserved.map(Date.parse);
  const output = join(root, 'opportunities.gz');
  let now = end - 1;
  t.mock.method(Date, 'now', () => now);
  await assert.rejects(run('reserved', root, output), /still open/);
  assert.equal(existsSync(output), false);
  now = end;
  const iso = new Date(start).toISOString();
  for (const symbol of MARKETS) {
    const shard = join(root, symbol, 'oracle', iso.slice(0, 10),
      symbol + '-oracle-' + iso.slice(0, 13).replaceAll('-', '') + '.jsonl.gz');
    mkdirSync(dirname(shard), { recursive: true });
    const lines = marks(75_000, flatAfterTurn, start).map(({ at, received, price }) =>
      JSON.stringify({ a: symbol, e: at, r: received, p: price }) + '\n');
    writeFileSync(shard, gzipSync(lines.join('')), { flag: 'wx' });
  }
  const receipt = await run('reserved', root, output);
  const bytes = gunzipSync(readFileSync(output));
  const rows = bytes.toString().trim().split('\n').map(line => JSON.parse(line));
  assert.equal(rows.length, 40);
  assert.equal(rows.filter(r => r.actual).length, 4);
  assert.ok(rows.every(r => r.receivedAt >= start && r.receivedAt < end && r.forecast.at === r.receivedAt));
  assert.equal(receipt.rowsSha256, sha256(bytes));
  const model = readFileSync(new URL('../../extension/src/1000x/profit-data.js', import.meta.url));
  assert.equal(receipt.modelSha256, sha256(model));
  // Freeze the estimates used for this study before inspecting the reserved interval.
  assert.equal(receipt.modelSha256, '9c65409ef50140b3881e3e86a159a88dadd148c114e9387c49e3f03e8443a9b2');
  assert.equal(PROFIT_DATA.endMs, Date.parse(WINDOWS.train[1]));
  for (const name of ['history', 'later', 'reserved']) assert.ok(Date.parse(WINDOWS[name][0]) >= PROFIT_DATA.endMs);
  await assert.rejects(run('reserved', root, output), { code: 'EEXIST' });
  assert.deepEqual(gunzipSync(readFileSync(output)), bytes);
});
