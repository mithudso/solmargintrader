import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { gunzipSync, gzipSync } from 'node:zlib';

import { classicNet } from '../../extension/src/1000x/reversal-clock.js';
import { archiveMarks, replay, run } from './swing_ticks.mjs';

const variants = ['follow', 'fade', 'opposite', 'fadeOpposite', 'slip', 'fast', 'slow', 'perfect',
  'close5', 'close10', 'halfLeverage'];
const jump = t => t < 1_000 ? 100 : 100.04;
function tape(price = jump, end = 100_000, lag = 100) {
  const rows = [];
  for (let at = 0; at <= end; at += 500) rows.push({ at, received: at + lag, price: price(at) });
  return rows;
}
const turns = (marks, audit = {}) => [...replay('SOL', marks, audit)].filter(q => q.bp === 3);
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-8, actual + ' vs ' + expected);

test('one signal per observed confirmation and threshold, regardless of later snapshots', () => {
  const marks = tape(t => t < 500 ? 100 : 100.25);
  const rows = [...replay('ZEC', marks)];
  assert.deepEqual(rows.map(q => q.bp), [3, 5, 10, 20]);
  for (const row of rows) {
    assert.equal(row.symbol, 'ZEC');
    assert.deepEqual([row.kind, row.at, row.confirmedAt, row.receivedAt], ['low', 0, 500, 600]);
    assert.deepEqual([row.price, row.confirmationPrice, row.legBp, row.durationMs], [100, 100.25, null, null]);
    assert.deepEqual([row.comparison, row.priorComparison], [null, null]);
  }
  assert.throws(() => [...replay('UNKNOWN', marks)], /Unsupported/);
});

test('peer and preceding comparisons use only confirmed history, even for equal lows', () => {
  const prices = [100, 100.05, 100.01, 100.07, 100.01, 100.06];
  const rows = turns(tape(t => prices[Math.min(t / 500, 5)]));
  assert.deepEqual(rows.map(q => [q.kind, q.comparison, q.priorComparison]), [
    ['low', null, null], ['high', null, null], ['low', 'Higher', null],
    ['high', 'Higher', 'Higher'], ['low', 'Equal', 'Higher'],
  ]);
  assert.equal(rows[1].durationMs, 500);
  near(rows[1].legBp, 5);
  near(rows[2].legBp, 10_000 * (100.01 / 100.05 - 1));
});

test('only exchange marks after receipt + delay can fill, both legs pay latency', () => {
  const [row] = turns(tape());
  assert.equal(row.receivedAt, 1_100);
  assert.deepEqual([row.follow.entryMs, row.follow.endMs], [3_500, 20_600]);
  assert.deepEqual([row.fast.entryMs, row.fast.endMs], [2_500, 18_600]);
  assert.deepEqual([row.slow.entryMs, row.slow.endMs], [6_500, 26_600]);
  assert.deepEqual([row.close5.entryMs, row.close5.endMs], [3_500, 23_600]);
  assert.deepEqual([row.close10.entryMs, row.close10.endMs], [3_500, 28_600]);
  assert.deepEqual([row.fade.entryMs, row.fade.endMs], [3_500, 20_600]);
  assert.equal(row.follow.net, -10);
  assert.equal(row.fade.net, -10);
  near(row.slip.markBp, 10_000 * (0.99995 / 1.00005 - 1));
  near(row.slip.net, classicNet(row.slip.markBp));
  assert.deepEqual([row.opposite.reason, row.opposite.endMs], ['timeout', 65_600]);
  assert.deepEqual(row.fadeOpposite, { ...row.fade, reason: 'timeout', endMs: 65_600 });
});

test('a short after a confirmed high and its matched long use opposite signs and adverse fills', () => {
  const [row] = turns(tape(t => t < 1_000 ? 100 : t < 20_500 ? 99.96 : 99.94));
  assert.equal(row.kind, 'high');
  near(row.follow.markBp, 10_000 * (1 - 99.94 / 99.96));
  near(row.fade.markBp, -row.follow.markBp);
  near(row.slip.markBp, 10_000 * (1 - 99.94 * 1.00005 / (99.96 * 0.99995)));
  assert.equal(row.follow.net, classicNet(row.follow.markBp));
});

test('the noncausal comparator alone can open before the reversal is visible', () => {
  const [row] = turns(tape(t => t < 10_000 ? 100 : 100.04));
  assert.equal(row.perfect.entryMs, row.at + 2_000);
  assert.ok(row.perfect.entryMs < row.receivedAt);
  assert.ok(row.perfect.net > row.follow.net);
  for (const key of variants.filter(k => k !== 'perfect')) assert.ok(row[key].entryMs > row.receivedAt);
});

test('future mutations cannot change a confirmed pivot, a settled path or an earlier receipt', () => {
  const initial = turns(tape())[0];
  const changed = turns(tape(t => t < 25_000 ? jump(t) : 99.90))[0];
  const prefix = turns(tape(jump, 1_000))[0];
  for (const field of Object.keys(prefix).filter(k => !variants.includes(k))) {
    assert.equal(prefix[field], initial[field]);
    assert.equal(prefix[field], changed[field]);
  }
  assert.equal(prefix.follow, null);
  assert.deepEqual(changed.follow, initial.follow);
  assert.equal(changed.opposite.reason, 'bust');
  assert.equal(initial.opposite.reason, 'timeout');
});

test('an early opposite is latched through the lock, even after another reversal', () => {
  const [row] = turns(tape(t => t < 6_000 ? jump(t) : t < 8_000 ? 100 : 100.04));
  for (const k of ['opposite', 'fadeOpposite']) {
    assert.equal(row[k].reason, 'opposite');
    assert.equal(row[k].endMs, row.follow.endMs);
  }
});

test('late opposites use receipt + exit delay, pre-entry signals and post-timeout signals do not count', () => {
  const trade = when => turns(tape(t => t < when ? jump(t) : 100))[0].opposite;
  assert.equal(trade(2_000).reason, 'timeout');
  assert.equal(trade(63_500).reason, 'timeout');
  assert.deepEqual([trade(30_000).reason, trade(30_000).endMs], ['opposite', 32_600]);
});

test('barriers terminate on the first mark during lock and never recover on a later reversal', () => {
  const [row] = turns(tape(t => t === 5_000 ? 99.96 : t === 6_000 ? 104 : jump(t)));
  assert.deepEqual([row.follow.reason, row.follow.net, row.follow.bust, row.follow.endMs],
    ['bust', -100, 1, 5_100]);
  assert.deepEqual(row.follow, row.opposite);
  const [cap] = turns(tape(t => t === 5_000 ? 104 : t === 6_000 ? 99 : jump(t)));
  assert.deepEqual([cap.follow.reason, cap.follow.bust, cap.follow.endMs], ['cap', 0, 5_100]);
  near(cap.follow.net, classicNet(395));
  assert.equal(cap.fade.reason, 'bust');
  assert.equal(cap.fade.endMs, cap.follow.endMs);
});

test('lower leverage reprices every barrier and the fee, including paths that recover', () => {
  const [row] = turns(tape(t => t === 5_000 ? 99.96 : jump(t)));
  assert.equal(row.follow.bust, 1);
  assert.equal(row.halfLeverage.bust, 0);
  assert.equal(row.halfLeverage.net, -5);
  const [deep] = turns(tape(t => t === 5_000 ? 99.86 : jump(t)));
  assert.equal(deep.halfLeverage.bust, 1);
  const [late] = turns(tape(t => t === 25_000 ? 99.96 : jump(t)));
  assert.equal(late.close5.bust, 0);
  assert.equal(late.close10.bust, 1);
});

test('worse entry prices change the liquidation barrier on intervening marks', () => {
  const [row] = turns(tape(t => t === 7_000 ? 100.04 * (1 - 6.8 / 10_000) : jump(t)));
  assert.equal(row.follow.net, -10);
  assert.equal(row.slip.bust, 1);
  assert.equal(row.slip.endMs, 7_100);
});

test('including early busts, outcomes require the same uninterrupted 75 second window', () => {
  const prices = t => t === 8_000 ? 99.94 : jump(t);
  const [short] = turns(tape(prices, 75_500));
  for (const k of variants) assert.equal(short[k], null);
  assert.equal(turns(tape(prices, 76_000))[0].follow.bust, 1);
});

test('a break in either clock, corrupt tick, duplicate or regression invalidates the entire matched set', () => {
  const variantsOfBreak = [
    marks => { marks.splice(40, 4); },
    marks => { marks[40].received += 1_700; },
    marks => { marks.splice(40, 3); marks[39].received += 500; marks[40].at += 50; },
    marks => { marks[40].price = Infinity; },
    marks => { marks[40].price = 0; },
    marks => { marks[40].received = marks[40].at - 1; },
    marks => { marks[40].received = marks[40].at + 2_001; },
    marks => { marks.splice(40, 0, marks[39]); },
    marks => { marks.splice(40, 0, marks[30]); },
    marks => { marks[39].received += 600; },
  ];
  for (const mutate of variantsOfBreak) {
    const marks = tape(), audit = {};
    mutate(marks);
    const [row] = turns(marks, audit);
    assert.equal(row.receivedAt, 1_100);
    for (const k of variants) assert.equal(row[k], null);
    assert.ok(audit.gaps + audit.outOfOrder + audit.invalid > 0);
  }
});

test('a two-second gap is valid, larger interruptions reset pivot and comparison history', () => {
  const marks = tape();
  marks.splice(40, 3);
  assert.ok(turns(marks)[0].follow);
  const reset = tape(t => t < 20_000 ? jump(t) : t < 25_000 ? 99 : 99.04);
  reset.splice(35, 5);
  const rows = turns(reset);
  assert.deepEqual(rows.map(q => [q.kind, q.at, q.durationMs]), [['low', 0, null], ['low', 20_000, null]]);
});

const fileDate = '2026-01-01', origin = Date.parse(fileDate + 'T00:00:00Z');
function folder(t) {
  const path = mkdtempSync(join(tmpdir(), 'swing-archive-'));
  t.after(() => rmSync(path, { recursive: true, force: true }));
  return path;
}
function write(root, symbol, marks, sealed = false, tail = '') {
  const dir = join(root, symbol, 'oracle', fileDate);
  mkdirSync(dir, { recursive: true });
  const lines = marks.map(({ at, received, price }) =>
    JSON.stringify({ a: symbol, e: at + origin, r: received + origin, p: price }) + '\n').join('') + tail;
  const name = join(dir, symbol + '-oracle-20260101T00.jsonl');
  writeFileSync(name + (sealed ? '.gz' : ''), sealed ? gzipSync(lines) : lines);
}
const options = archive => ({ archive, start: fileDate + 'T00:00Z', end: fileDate + 'T00:01:30.000Z',
  output: join(archive, 'events.jsonl.gz') });

test('UTC cutoff filters exchange and receipt, append-only changes and unfinished lines cannot alter the digest', t => {
  const root = folder(t), marks = tape(), inputs = [], later = [];
  const read = audit => [...archiveMarks(root, 'BTC', origin + 1_050, origin + 10_100, audit)];
  write(root, 'BTC', marks, false, '{"a":"');
  const actual = read(inputs);
  assert.equal(actual[0].at, origin + 1_500);
  assert.equal(actual.at(-1).received, origin + 9_600);
  marks[21].price = 1;
  write(root, 'BTC', marks, false, '{');
  assert.deepEqual(read(later), actual);
  assert.deepEqual(later, inputs);
  write(root, 'BTC', marks.slice(0, 20), false, '{"a":');
  assert.throws(() => read([]), /not reached/);
});

test('hourly rotation preserves continuity while independent evaluation windows start cold', t => {
  const root = folder(t), hour = 3_600_000;
  const marks = tape(t => t < 5_000 ? 100 : 100.04).map(q => ({
    at: hour - 5_000 + q.at, received: hour - 5_000 + q.received, price: q.price,
  }));
  write(root, 'BTC', marks.filter(q => q.received < hour), true);
  const tail = marks.filter(q => q.received >= hour).map(q => JSON.stringify({
    a: 'BTC', e: origin + q.at, r: origin + q.received, p: q.price,
  }) + '\n').join('');
  writeFileSync(join(root, 'BTC', 'oracle', fileDate, 'BTC-oracle-20260101T01.jsonl'), tail);
  const read = start => [...replay('BTC', archiveMarks(root, 'BTC', start, origin + hour + 90_000, []))];
  const [row] = read(origin + hour - 5_000);
  assert.equal(row.confirmedAt, origin + hour);
  assert.equal(row.follow.net, -10);
  assert.deepEqual(read(origin + hour), []);
});

test('invalid shards fail and one corrupt late symbol cannot publish partial results', async t => {
  const root = folder(t), spec = options(root);
  for (const symbol of ['BTC', 'ETH', 'SOL']) write(root, symbol, tape(), true);
  write(root, 'ZEC', tape(), true, 'unterminated');
  await assert.rejects(run(spec), /Truncated/);
  assert.equal(existsSync(spec.output), false);
  assert.equal(readdirSync(root).length, 4);
  write(root, 'BTC', [{ at: 1, received: 3_600_000, price: 10 }], true);
  await assert.rejects(run(spec), /receipt shard/);
  await assert.rejects(run({ ...spec, start: '2026-02-30T00:00Z' }), /UTC/);
  await assert.rejects(run({ ...spec, end: spec.start }), /interval/);
});

test('private exclusive gzip, mixed sealed and partial inputs, and verifiable count and content metadata', async t => {
  const root = folder(t), spec = options(root);
  for (const symbol of ['BTC', 'ETH', 'SOL', 'ZEC']) write(root, symbol, tape(), symbol !== 'BTC');
  const manifest = await run(spec);
  const content = gunzipSync(readFileSync(spec.output));
  const rows = content.toString().trimEnd().split('\n').map(line => JSON.parse(line));
  assert.deepEqual(rows.map(x => x.symbol), ['BTC', 'ETH', 'SOL', 'ZEC']);
  assert.equal(manifest.rowsSha256, createHash('sha256').update(content).digest('hex'));
  assert.equal(manifest.inputs.length, 4);
  assert.equal(manifest.counts.BTC.turns, 1);
  assert.equal(manifest.counts.SOL.matched, 1);
  assert.equal(statSync(spec.output).mode & 0o777, 0o600);
  await assert.rejects(run(spec), { code: 'EEXIST' });
  assert.deepEqual(gunzipSync(readFileSync(spec.output)), content);
});
