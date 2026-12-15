import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { appendFileSync, chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, symlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { hostname, tmpdir, uptime } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gunzipSync, gzipSync } from 'node:zlib';
import { STREAMS } from '../tools/lib/market-recorder.mjs';
import { COPY_SENTINEL, EDGE_MS, FILL_USAGE, MAX_SKEW_MS, OUTAGE_MS, SETTLE_MS, VENUES, checkFolders, clockSkew, fill, hourStart, listHours, mergeLines, outages,
  parseFillArgs, planHour, readHourFile, replaceHourFile, sameDisk } from '../tools/lib/market-recorder-fill.mjs';

const TOOL = fileURLToPath(new URL('../tools/market-recorder-fill.mjs', import.meta.url));
const LIB = fileURLToPath(new URL('../tools/lib/market-recorder-fill.mjs', import.meta.url));
const HOUR = '20261128T10', START = hourStart(HOUR), HOUR_MS = 3_600_000, MIN = 60_000;
const LATER = START + HOUR_MS + SETTLE_MS + MIN;

/** Two recorder folders: an archive and a short-lived copy of a second machine's recording. */
function folders() {
  const root = mkdtempSync(join(tmpdir(), 'market-recorder-fill-'));
  const into = join(root, 'archive'), from = join(root, 'standby');
  mkdirSync(join(into, '_recorder'), { recursive: true });
  mkdirSync(join(from, '_recorder'), { recursive: true });
  writeFileSync(join(from, '_recorder', 'standby'), JSON.stringify({ host: '5080', keepHours: 3 }));
  const path = (folder, coin, stream, hour = HOUR, suffix = '.gz') =>
    join(folder, coin, stream, `${hour.slice(0, 4)}-${hour.slice(4, 6)}-${hour.slice(6, 8)}`, `${coin}-${stream}-${hour}.jsonl${suffix}`);
  const put = (folder, coin, stream, rows, hour = HOUR) => {
    const target = path(folder, coin, stream, hour);
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target, gzipSync(rows.map(row => typeof row === 'string' ? row : JSON.stringify(row)).join('\n') + '\n'));
    return target;
  };
  const rows = target => gunzipSync(readFileSync(target)).toString().split('\n').filter(Boolean).map(line => { try { return JSON.parse(line); } catch { return line; } });
  return { root, into, from, path, put, rows, cleanup: () => rmSync(root, { recursive: true, force: true }) };
}

/** Oracle ticks twice a second from `from` to `to` (ms into the hour), received `late` ms after they were made. */
const ticks = (coin, from, to, late = 0, hour = HOUR) => {
  const out = [], start = hourStart(hour);
  for (let t = from; t < to; t += 500) out.push({ a: coin, p: 100 + t / 1e6, e: start + t - 200, r: start + t + late });
  return out;
};
/** Coinbase book rows twice a second. */
const tops = (from, to, late = 0) => {
  const out = [];
  for (let t = from; t < to; t += 500) out.push({ bid: 1, ask: 2, bidSize: 1, askSize: 1, t: START + t - 50, r: START + t + late });
  return out;
};
/** Perps book rows every two seconds: the polled Jupiter reads, which keep coming while the oracle socket is down. */
const polls = (from, to, late = 0) => {
  const out = [];
  for (let t = from; t < to; t += 2000) out.push({ bid: 5 + t / 1e7, r: START + t + late });
  return out;
};
const holed = rows => rows.filter(row => row.r < START + 20 * MIN || row.r >= START + 22 * MIN);
const entries = rows => rows.map(row => ({ line: JSON.stringify(row), r: row.r, row }));

test('every stream belongs to exactly one venue', () => {
  assert.deepEqual(Object.values(VENUES).flat().sort(), [...STREAMS].sort());
  assert.match(FILL_USAGE, new RegExp(`more than\\s+${OUTAGE_MS / 1000} seconds`));
});

test('an hour name is read as UTC, and anything else is refused', () => {
  assert.equal(hourStart('20261128T10'), Date.UTC(2026, 10, 28, 10));
  for (const bad of ['2026112810', '20261128T1', '', '20261128T10.jsonl']) assert.throws(() => hourStart(bad), RangeError);
});

test('a stretch with no row for longer than the threshold is an outage, at the edges of the hour too', () => {
  const end = START + HOUR_MS;
  assert.deepEqual(outages([], START, end), [{ from: START, to: end, fromRow: false, toRow: false }]);
  const steady = []; for (let t = START; t < end; t += 10_000) steady.push(t);
  assert.deepEqual(outages(steady, START, end), [], 'ten seconds is not an outage');
  const holed = steady.filter(t => t < START + 20 * MIN || t >= START + 22 * MIN);
  assert.deepEqual(outages(holed, START, end), [{ from: START + 20 * MIN - 10_000, to: START + 22 * MIN, fromRow: true, toRow: true }]);
  const late = steady.filter(t => t >= START + MIN && t < START + 58 * MIN);
  assert.deepEqual(outages(late, START, end).map(w => [w.from - START, w.to - START, w.fromRow, w.toRow]),
    [[0, MIN, false, true], [58 * MIN - 10_000, HOUR_MS, true, false]]);
  // A row stamped just before the hour, or after it, does not hide or invent an outage.
  assert.equal(outages([START - 5, ...steady, end + 5], START, end).length, 0);
  assert.equal(outages([START + OUTAGE_MS, START + 2 * OUTAGE_MS + 1], START, START + 2 * OUTAGE_MS + 2).length, 1, 'exactly the threshold is not an outage; one more millisecond is');
});

test('rows are taken only from a stretch in which the archive recorded nothing from that venue', () => {
  // The archive lost the oracle stream and Jupiter's polled reads for two minutes and kept Coinbase throughout.
  const archive = new Map([
    ['BTC/oracle', entries(holed(ticks('BTC', 0, HOUR_MS)))],
    ['SOL/perps-book', entries(holed(polls(0, HOUR_MS)))],
    ['BTC/coinbase-book', entries(tops(0, HOUR_MS))],
    ['ZEC/perps-funding', entries([{ rateBps1h: 1, r: START + 5 }])],
  ]);
  const standby = new Map([
    ['BTC/oracle', entries(ticks('BTC', 0, HOUR_MS, 30))],
    ['SOL/perps-book', entries(polls(0, HOUR_MS, 30))],
    ['BTC/coinbase-book', entries(tops(0, HOUR_MS, 30))],
    // One change inside the stretch and one outside it. Neither is in the archive, and only the first is its gap.
    ['ZEC/perps-funding', entries([{ rateBps1h: 1, r: START + 35 }, { rateBps1h: 2, r: START + 21 * MIN }, { rateBps1h: 3, r: START + 40 * MIN }])],
    // A stream the archive has no file for at all.
    ['ANT/perps-book', entries([{ bid: 9, r: START + 21 * MIN + 7 }, { bid: 8, r: START + 50 * MIN }])],
  ]);
  const plan = planHour(HOUR, archive, standby, '5080');
  assert.deepEqual(plan.windows.coinbase, []);
  assert.deepEqual(plan.windows.oracle.map(w => [w.from - START, w.to - START]), [[20 * MIN - 500, 22 * MIN]]);
  assert.deepEqual(plan.windows.jupiter.map(w => [w.from - START, w.to - START]), [[20 * MIN - 2000, 22 * MIN]]);
  assert.deepEqual([...plan.additions.keys()].sort(), ['ANT/perps-book', 'BTC/oracle', 'SOL/perps-book', 'ZEC/perps-funding']);
  const added = plan.additions.get('BTC/oracle').map(entry => JSON.parse(entry.line));
  // Kept a second away from the rows that bound the stretch: 20:00.530 to 21:58.530.
  assert.equal(added.length, 237);
  assert.deepEqual([added[0].r - START, added.at(-1).r - START], [20 * MIN + 530, 22 * MIN - 1470]);
  assert.equal(added.every(row => row.h === '5080' && row.r - START >= 20 * MIN - 500 + EDGE_MS && row.r - START < 22 * MIN - EDGE_MS), true);
  assert.equal(plan.additions.get('SOL/perps-book').length, 60);
  assert.deepEqual(plan.additions.get('ZEC/perps-funding').map(entry => JSON.parse(entry.line).rateBps1h), [2]);
  assert.deepEqual(plan.additions.get('ANT/perps-book').map(entry => JSON.parse(entry.line).bid), [9]);
  // The oracle socket alone dropped, while the polled reads carried on: the oracle is still filled, and only the oracle.
  archive.set('SOL/perps-book', entries(polls(0, HOUR_MS)));
  const socketOnly = planHour(HOUR, archive, standby, '5080');
  assert.deepEqual([socketOnly.windows.oracle.length, socketOnly.windows.jupiter.length, [...socketOnly.additions.keys()]], [1, 0, ['BTC/oracle']]);
});

test('nothing is taken from a machine whose clock is off, and rows filled in earlier do not hide what is still missing', () => {
  const archive = new Map([['BTC/oracle', entries(holed(ticks('BTC', 0, HOUR_MS)))], ['ETH/oracle', entries(holed(ticks('ETH', 0, HOUR_MS)))]]);
  const late = MAX_SKEW_MS + 500;
  const skewed = planHour(HOUR, archive, new Map([['BTC/oracle', entries(ticks('BTC', 0, HOUR_MS, late))]]), 'b');
  assert.deepEqual([skewed.trusted, skewed.skewMs, skewed.additions.size], [false, late + 200, 0]);
  // A clock that is behind is as wrong as one that is ahead.
  const behind = planHour(HOUR, archive, new Map([['BTC/oracle', entries(ticks('BTC', 0, HOUR_MS, -late - 400))]]), 'b');
  assert.deepEqual([behind.trusted, behind.skewMs, behind.additions.size], [false, -late - 200, 0]);
  assert.ok(MAX_SKEW_MS <= EDGE_MS, 'a clock trusted further than the margin kept from the archive’s rows could double a row at a gap’s edge');
  assert.equal(clockSkew(new Map([['BTC/perps-book', entries(polls(0, 10_000))]])), null, 'no row with both times: nothing to judge by');
  assert.equal(clockSkew(new Map([['BTC/coinbase-book', entries(tops(0, 10_000, 30))]])), 80);
  // BTC was filled by an earlier run that stopped before ETH. The stretch is still one in which the archive recorded
  // nothing itself, so ETH is still filled, and BTC is not filled twice.
  const standby = new Map([['BTC/oracle', entries(ticks('BTC', 0, HOUR_MS, 30))], ['ETH/oracle', entries(ticks('ETH', 0, HOUR_MS, 30))]]);
  const first = planHour(HOUR, archive, standby, 'b');
  assert.deepEqual([first.additions.get('BTC/oracle').length, first.additions.get('ETH/oracle').length], [237, 237]);
  const partly = new Map(archive);
  partly.set('BTC/oracle', [...archive.get('BTC/oracle'), ...first.additions.get('BTC/oracle').map(add => ({ line: add.line, r: add.r, row: JSON.parse(add.line) }))]);
  const second = planHour(HOUR, partly, standby, 'b');
  assert.deepEqual([second.windows.oracle.length, [...second.additions.keys()], second.additions.get('ETH/oracle').length], [1, ['ETH/oracle'], 237]);
  // A stream with no identity of its own is not doubled by a second pass either: the same line is never added twice.
  const funding = [{ rateBps1h: 2, r: START + 21 * MIN }];
  const once = planHour(HOUR, new Map(), new Map([['ZEC/perps-funding', entries(funding)]]), 'b');
  const filled = new Map([['ZEC/perps-funding', once.additions.get('ZEC/perps-funding').map(add => ({ line: add.line, r: add.r, row: JSON.parse(add.line) }))]]);
  assert.equal(planHour(HOUR, filled, new Map([['ZEC/perps-funding', entries(funding)]]), 'b').additions.size, 0);
  // Nor when the second machine is given another name the next time.
  assert.equal(planHour(HOUR, filled, new Map([['ZEC/perps-funding', entries(funding)]]), 'another-name').additions.size, 0);
});

test('a venue that kept recording gives nothing, whatever the other venue lost', () => {
  const archive = new Map([['BTC/oracle', entries(ticks('BTC', 0, HOUR_MS))],
    ['BTC/coinbase-book', entries(tops(0, HOUR_MS).filter(row => row.r < START + 30 * MIN || row.r >= START + 31 * MIN))]]);
  const standby = new Map([['BTC/oracle', entries(ticks('BTC', 0, HOUR_MS, 30))], ['BTC/coinbase-book', entries(tops(0, HOUR_MS, 30))],
    ['BTC/coinbase-trades', entries([{ price: 1, size: 1, side: 'buy', tradeId: 7, r: START + 30 * MIN + 20_000 }])]]);
  const plan = planHour(HOUR, archive, standby, 'b');
  assert.deepEqual([...plan.additions.keys()].sort(), ['BTC/coinbase-book', 'BTC/coinbase-trades']);
  assert.equal(plan.additions.get('BTC/coinbase-book').length, 117);
});

test('a tick or a trade the archive already has is not added again, wherever its copy says it arrived', () => {
  const kept = ticks('BTC', 0, HOUR_MS).filter(row => row.r < START + 20 * MIN || row.r >= START + 22 * MIN);
  const same = { ...kept.find(row => row.r === START + 22 * MIN), r: START + 21 * MIN };
  const trade = { price: 5, size: 1, side: 'buy', tradeId: 42, r: START + 21 * MIN };
  const archive = new Map([['BTC/oracle', entries(kept)], ['BTC/coinbase-trades', entries([{ ...trade, r: START + 19 * MIN }])]]);
  const fresh = { a: 'BTC', p: 7, e: START + 21 * MIN - 150, r: START + 21 * MIN + 1 };
  const standby = new Map([['BTC/oracle', entries([same, fresh, { ...fresh, e: fresh.e + 500, r: fresh.r + 500, h: 'c' }])], ['BTC/coinbase-trades', entries([trade])]]);
  const plan = planHour(HOUR, archive, standby, 'b');
  // The tick the archive has is left out, and so is a row the second recording itself only had from a third machine.
  assert.deepEqual(plan.additions.get('BTC/oracle').map(entry => JSON.parse(entry.line).e), [fresh.e]);
  // Coinbase was not recorded at all by this archive, so the whole hour is its gap, and still the trade it has is not doubled.
  assert.equal(plan.additions.has('BTC/coinbase-trades'), false);
});

test('added rows go in by time, and the original lines keep their order whatever their times', () => {
  const original = [{ line: 'a', r: 10 }, { line: 'b', r: 30 }, { line: 'c', r: 20 }, { line: 'torn', r: 20 }, { line: 'd', r: 40 }];
  assert.deepEqual(mergeLines(original, [{ line: 'x', r: 5 }, { line: 'y', r: 25 }, { line: 'z', r: 35 }, { line: 'w', r: 99 }]), ['x', 'a', 'y', 'b', 'c', 'torn', 'z', 'd', 'w']);
  assert.deepEqual(mergeLines([], [{ line: 'x', r: 1 }]), ['x']);
  assert.deepEqual(mergeLines(original, []), ['a', 'b', 'c', 'torn', 'd']);
});

test('an hour file is replaced only by a copy that holds every original line, and only if it has not changed since it was read', () => {
  const f = folders();
  try {
    const target = f.put(f.into, 'BTC', 'oracle', [{ r: 1 }, '{"cut', { r: 3 }]);
    const original = readHourFile(target), before = readFileSync(target);
    assert.deepEqual(original.map(entry => [entry.line, entry.r]), [['{"r":1}', 1], ['{"cut', 1], ['{"r":3}', 3]]);
    const stamp = { size: statSync(target).size, mtimeMs: statSync(target).mtimeMs };
    // A merged copy that lost a line, or reordered two, is refused before anything is written.
    for (const bad of [['{"r":1}', '{"r":2,"h":"b"}', '{"r":3}'], ['{"cut', '{"r":1}', '{"r":3}', 'x']]) {
      assert.throws(() => replaceHourFile(target, original, bad, stamp), error => error.code === 'EFILLCHECK');
    }
    // The recorder added to the file after it was read: left alone, with nothing of ours beside it.
    const older = new Date(Date.now() - 60_000);
    utimesSync(target, older, older);
    assert.equal(replaceHourFile(target, original, ['{"r":1}', '{"cut', '{"r":2,"h":"b"}', '{"r":3}'], stamp), false);
    assert.deepEqual(readFileSync(target), before);
    assert.deepEqual(readdirSync(dirname(target)), ['BTC-oracle-20261128T10.jsonl.gz']);
    // A file that appeared where there was none is not overwritten either.
    assert.equal(replaceHourFile(target, [], ['{"r":2,"h":"b"}'], null), false);
    assert.deepEqual(readFileSync(target), before);
    const fresh = { size: statSync(target).size, mtimeMs: statSync(target).mtimeMs };
    assert.equal(replaceHourFile(target, original, ['{"r":1}', '{"cut', '{"r":2,"h":"b"}', '{"r":3}'], fresh), true);
    assert.deepEqual(f.rows(target), [{ r: 1 }, '{"cut', { r: 2, h: 'b' }, { r: 3 }]);
  } finally { f.cleanup(); }
});

test('a gap in the archive is filled from the second recording, once, and everything else is left as it was', () => {
  const f = folders();
  try {
    const mine = holed(ticks('BTC', 0, HOUR_MS));
    const oracle = f.put(f.into, 'BTC', 'oracle', [...mine.slice(0, 5), '{"a":"BTC","p":1,"e"', ...mine.slice(5)]);
    const book = f.put(f.into, 'BTC', 'coinbase-book', tops(0, HOUR_MS));
    f.put(f.into, 'SOL', 'perps-book', holed(polls(0, HOUR_MS)));
    const bookBytes = readFileSync(book);
    f.put(f.from, 'BTC', 'oracle', ticks('BTC', 0, HOUR_MS, 30));
    f.put(f.from, 'BTC', 'coinbase-book', tops(0, HOUR_MS, 30));
    f.put(f.from, 'SOL', 'perps-book', polls(0, HOUR_MS, 30));
    f.put(f.from, 'ZEC', 'perps-funding', [{ rateBps1h: 2, r: START + 21 * MIN }, { rateBps1h: 3, r: START + 40 * MIN }]);
    // The hour in progress on the second machine, and one that has only just ended.
    f.put(f.from, 'BTC', 'oracle', ticks('BTC', 0, 60_000, 30, '20261128T11'), '20261128T11');
    writeFileSync(f.path(f.from, 'BTC', 'oracle', '20261128T12', ''), '{"r":1}\n');
    // A copy left half made by a run that died.
    writeFileSync(`${oracle}.fill`, 'half');

    const planned = fill({ from: f.from, into: f.into, now: LATER, dryRun: true });
    assert.deepEqual([planned.hours.length, planned.hours[0].added, planned.hours[0].files], [1, 298, 3]);
    assert.equal(existsSync(join(f.into, '_recorder', 'fill.lock')), false, 'a dry run takes no lock');
    assert.equal(existsSync(join(f.into, '_recorder', 'fills.jsonl')) || existsSync(join(f.into, '_recorder', 'fill-state.json')), false, 'a dry run writes nothing');
    assert.equal(f.rows(oracle).length, mine.length + 1);

    const logs = [];
    const result = fill({ from: f.from, into: f.into, now: LATER, log: text => logs.push(text) });
    assert.equal(result.host, '5080', 'the name comes from the second recording\'s own marker');
    assert.deepEqual(result.hours.map(hour => [hour.hour, hour.added, hour.files, hour.refused]), [[HOUR, 298, 3, 0]]);
    assert.equal(existsSync(join(f.into, '_recorder', 'fill.lock')), false, 'the run released its lock');
    assert.deepEqual(result.skipped, [{ hour: '20261128T11', why: 'too recent' }, { hour: '20261128T12', why: 'too recent' }]);
    assert.deepEqual(logs, [`${HOUR}: 298 rows added to 3 files`]);
    const after = f.rows(oracle);
    assert.equal(after.length, mine.length + 1 + 237);
    assert.deepEqual(after.filter(row => typeof row === 'string' || row.h === undefined), [...mine.slice(0, 5), '{"a":"BTC","p":1,"e"', ...mine.slice(5)], 'every original line, in order');
    const added = after.filter(row => row.h === '5080');
    assert.equal(added.length, 237);
    assert.equal(added.every(row => row.r >= START + 20 * MIN && row.r < START + 22 * MIN), true);
    const times = after.filter(row => typeof row !== 'string').map(row => row.r);
    assert.deepEqual(times, [...times].sort((a, b) => a - b), 'in time order');
    assert.deepEqual(readFileSync(book), bookBytes, 'the venue that kept recording was not touched');
    assert.deepEqual(f.rows(f.path(f.into, 'ZEC', 'perps-funding')), [{ rateBps1h: 2, r: START + 21 * MIN, h: '5080' }], 'a file the archive lacked is made, with only the rows from the gap');
    assert.equal(existsSync(`${oracle}.fill`), false);

    const fills = readFileSync(join(f.into, '_recorder', 'fills.jsonl'), 'utf8').trim().split('\n').map(line => JSON.parse(line));
    assert.deepEqual(fills.map(row => [row.coin, row.stream, row.added, row.from]).sort(), [['BTC', 'oracle', 237, '5080'], ['SOL', 'perps-book', 60, '5080'], ['ZEC', 'perps-funding', 1, '5080']]);
    const compared = readFileSync(join(f.into, '_recorder', 'compare.jsonl'), 'utf8').trim().split('\n').map(line => JSON.parse(line));
    assert.equal(compared.length, 1);
    assert.deepEqual(compared[0].windows.oracle, [[new Date(START + 20 * MIN - 500).toISOString(), new Date(START + 22 * MIN).toISOString()]]);
    assert.deepEqual(Object.keys(JSON.parse(readFileSync(join(f.into, '_recorder', 'fill-state.json'), 'utf8')).done), [HOUR]);

    // A second run has nothing to do, and a state file that was lost changes nothing either: the gap is no longer one.
    const bytes = readFileSync(oracle);
    assert.deepEqual(fill({ from: f.from, into: f.into, now: LATER }).hours, []);
    rmSync(join(f.into, '_recorder', 'fill-state.json'));
    assert.deepEqual(fill({ from: f.from, into: f.into, now: LATER }).hours.map(hour => [hour.added, hour.files]), [[0, 0]]);
    assert.deepEqual(readFileSync(oracle), bytes);
  } finally { f.cleanup(); }
});

test('an hour the archive missed entirely is taken whole', () => {
  const f = folders();
  try {
    f.put(f.from, 'SOL', 'oracle', ticks('SOL', 0, 10_000));
    f.put(f.from, 'SOL', 'coinbase-trades', [{ price: 1, size: 2, side: 'sell', tradeId: 9, t: START + 1, r: START + 2 }]);
    const result = fill({ from: f.from, into: f.into, now: LATER, host: 'spare' });
    assert.deepEqual(result.hours.map(hour => [hour.added, hour.files]), [[21, 2]]);
    assert.equal(f.rows(f.path(f.into, 'SOL', 'oracle')).every(row => row.h === 'spare'), true);
    assert.deepEqual(f.rows(f.path(f.into, 'SOL', 'coinbase-trades')), [{ price: 1, size: 2, side: 'sell', tradeId: 9, t: START + 1, r: START + 2, h: 'spare' }]);
  } finally { f.cleanup(); }
});

test('an hour either recorder is still closing waits, and a file that cannot be read is left exactly as it is', () => {
  const f = folders();
  try {
    const standby = f.put(f.from, 'BTC', 'oracle', ticks('BTC', 0, HOUR_MS));
    const plain = f.path(f.into, 'BTC', 'oracle', HOUR, '');
    mkdirSync(dirname(plain), { recursive: true });
    writeFileSync(plain, '{"r":1}\n');
    assert.deepEqual(fill({ from: f.from, into: f.into, now: LATER }).skipped, [{ hour: HOUR, why: 'the archive is still closing it' }]);
    assert.equal(existsSync(join(f.into, '_recorder', 'fill-state.json')), false, 'not marked as done');
    rmSync(plain);
    // The second recording has a file of that hour still plain: wait for it, but not for ever.
    mkdirSync(dirname(f.path(f.from, 'ZEC', 'oracle', HOUR, '')), { recursive: true });
    writeFileSync(f.path(f.from, 'ZEC', 'oracle', HOUR, ''), '{"r":1}\n');
    assert.deepEqual(fill({ from: f.from, into: f.into, now: LATER }).skipped, [{ hour: HOUR, why: 'the second recording is still closing it' }]);
    // An unreadable file in the archive: reported, untouched, and the readable ones are still filled.
    const broken = f.path(f.into, 'BTC', 'oracle');
    writeFileSync(broken, 'not gzip');
    f.put(f.from, 'ETH', 'oracle', ticks('ETH', 0, 5000));
    assert.ok(existsSync(standby));
    const result = fill({ from: f.from, into: f.into, now: START + 2 * HOUR_MS + MIN });
    assert.deepEqual(result.hours.map(hour => [hour.files, hour.unreadable.map(u => [u.side, u.key])]), [[1, [['archive', 'BTC/oracle']]]]);
    assert.equal(readFileSync(broken, 'utf8'), 'not gzip');
    assert.equal(f.rows(f.path(f.into, 'ETH', 'oracle')).length, 10);
  } finally { f.cleanup(); }
});

test('rows go one way: from a short-lived copy into an archive, and never around a missing folder', () => {
  const f = folders();
  try {
    assert.throws(() => fill({ from: f.into, into: f.from, now: LATER }), error => ['ENOTSTANDBY', 'ENOTARCHIVE'].includes(error.code), 'an archive is not a source, nor a copy a destination');
    writeFileSync(join(f.into, '_recorder', 'standby'), '{}');
    assert.throws(() => fill({ from: f.from, into: f.into, now: LATER }), error => error.code === 'ENOTARCHIVE', 'a short-lived copy is not a destination');
    rmSync(join(f.into, '_recorder'), { recursive: true });
    assert.throws(() => fill({ from: f.from, into: f.into, now: LATER }), error => error.code === 'ENOTARCHIVE', 'a folder no recorder wrote is not an archive');
    assert.throws(() => fill({ from: f.from, into: join(f.root, 'absent'), now: LATER }), error => error.code === 'ENOFOLDER');
    assert.throws(() => fill({ from: join(f.root, 'absent'), into: f.into, now: LATER }), error => error.code === 'ENOFOLDER');
    assert.equal(existsSync(join(f.root, 'absent')), false, 'nothing was created in its place');
    mkdirSync(join(f.into, '_recorder'));
    assert.throws(() => fill({ from: f.from, into: f.into, now: LATER, host: 'a b' }), error => error.code === 'EBADHOST');
    // The copy step deletes what its source no longer has. Its target is checked before anything is copied.
    assert.deepEqual(checkFolders(f.from, f.into), { fresh: false });
    assert.deepEqual(checkFolders(join(f.root, 'not-there-yet'), f.into), { fresh: true });
    mkdirSync(join(f.root, 'empty'));
    assert.deepEqual(checkFolders(join(f.root, 'empty'), f.into), { fresh: true });
    writeFileSync(join(f.root, 'empty', 'photo.jpg'), 'x');
    assert.throws(() => checkFolders(join(f.root, 'empty'), f.into), error => error.code === 'ENOTSTANDBY', 'a folder that holds something else is never a copy target');
    for (const overlap of [f.into, `${f.into}/.`, join(f.into, 'BTC'), f.root, '/']) {
      assert.throws(() => checkFolders(overlap, f.into), error => error.code === 'EOVERLAP', overlap);
    }
    assert.throws(() => checkFolders(f.from, f.from), error => error.code === 'ENOTARCHIVE');
    // A link to the archive, a folder not made yet under such a link, and the archive itself reached through a link.
    symlinkSync(f.into, join(f.root, 'link-to-archive'));
    symlinkSync(f.root, join(f.root, 'link-to-parent'));
    for (const hidden of [join(f.root, 'link-to-archive'), join(f.root, 'link-to-archive', 'new', 'deeper'), join(f.root, 'link-to-parent', 'archive', 'standby')]) {
      assert.throws(() => checkFolders(hidden, f.into), error => error.code === 'EOVERLAP', hidden);
    }
    assert.throws(() => checkFolders(join(f.into, 'new'), join(f.root, 'link-to-archive')), error => error.code === 'EOVERLAP');
    // On a disk that ignores case, the same folder spelled otherwise is the same folder.
    const shouted = join(dirname(f.into), 'ARCHIVE');
    if (existsSync(shouted)) assert.throws(() => checkFolders(join(shouted, 'standby'), f.into), error => error.code === 'EOVERLAP');
    // A folder this tool began to fill and could not finish is still its own.
    mkdirSync(join(f.root, 'cut-off', 'SOL'), { recursive: true });
    writeFileSync(join(f.root, 'cut-off', COPY_SENTINEL), '');
    assert.deepEqual(checkFolders(join(f.root, 'cut-off'), f.into), { fresh: true });
    assert.equal(sameDisk(f.into, statSync(f.into).dev), true);
    assert.equal(sameDisk(f.into, statSync(f.into).dev + 1), false, 'a folder on another disk is not the archive');
    assert.equal(sameDisk(join(f.root, 'absent'), statSync(f.into).dev), false);
  } finally { f.cleanup(); }
});

test('the two recordings are compared where both recorded: shared ticks, ticks only one saw, differing values and the arrival lag', () => {
  const mine = ticks('BTC', 0, HOUR_MS), theirs = ticks('BTC', 0, HOUR_MS, 40);
  // The second recording missed five ticks, saw one the archive did not, and has one price that differs.
  const standbyRows = theirs.filter((row, i) => i < 100 || i >= 105);
  standbyRows[200] = { ...standbyRows[200], p: 1 };
  const archiveRows = mine.filter((row, i) => i !== 300);
  const trade = id => ({ price: 5, size: 1, side: 'buy', tradeId: id, r: START + id * 1000 });
  const archive = new Map([['BTC/oracle', entries(archiveRows)], ['BTC/coinbase-trades', entries([1, 2, 3].map(trade))], ['BTC/coinbase-book', entries(tops(0, HOUR_MS))]]);
  const standby = new Map([['BTC/oracle', entries(standbyRows)], ['BTC/coinbase-trades', entries([{ ...trade(1), size: 2 }, trade(2), trade(4)])],
    ['BTC/coinbase-book', entries(tops(0, HOUR_MS, 40))]]);
  const { compare, additions, windows } = planHour(HOUR, archive, standby, 'b');
  assert.deepEqual([windows.oracle, windows.coinbase, additions.size], [[], [], 0]);
  assert.deepEqual(compare.oracle, { both: 7200 - 6, onlyArchive: 5, onlyStandby: 1, differing: 1, lagMsP50: 40, lagMsP95: 40 });
  assert.deepEqual(compare.trades, { both: 2, onlyArchive: 1, onlyStandby: 1, differing: 1, lagMsP50: 0, lagMsP95: 0 });
  // Ticks from a stretch one side was not recording are not counted against the other, and a filled row is not the archive's own.
  const gappy = new Map([['BTC/oracle', entries([...mine.filter(row => row.r < START + 20 * MIN || row.r >= START + 22 * MIN), { ...mine[2500], h: 'b' }])]]);
  const again = planHour(HOUR, gappy, new Map([['BTC/oracle', entries(theirs)]]), 'b').compare.oracle;
  assert.deepEqual([again.onlyArchive, again.onlyStandby, again.differing], [0, 0, 0]);
  // 240 ticks fell in the stretch; the three before it and the two after it are within a second of its edges and left out.
  assert.equal(again.both, 7200 - 240 - 5);
});

test('a recorder folder is listed by hour, with files of other names ignored and anything unfinished noted', () => {
  const f = folders();
  try {
    f.put(f.into, 'BTC', 'oracle', [{ r: 1 }]);
    writeFileSync(f.path(f.into, 'BTC', 'oracle', '20261128T11', ''), '{"r":1}\n');
    writeFileSync(join(dirname(f.path(f.into, 'BTC', 'oracle')), 'notes.txt'), 'x');
    writeFileSync(join(dirname(f.path(f.into, 'BTC', 'oracle')), 'ETH-oracle-20261128T10.jsonl.gz'), 'x');
    mkdirSync(join(f.into, 'lower', 'oracle', '2026-11-28'), { recursive: true });
    writeFileSync(join(f.into, 'lower', 'oracle', '2026-11-28', 'lower-oracle-20261128T10.jsonl.gz'), 'x');
    const hours = listHours(f.into);
    assert.deepEqual([...hours.keys()].sort(), ['20261128T10', '20261128T11']);
    assert.deepEqual([[...hours.get(HOUR).files.keys()], hours.get(HOUR).unsettled, hours.get('20261128T11').unsettled], [['BTC/oracle'], false, true]);
    assert.deepEqual([...listHours(join(f.root, 'absent'))], []);
    // Limited to named days, other days are not read at all, and a named day that is not there is no error.
    f.put(f.into, 'BTC', 'oracle', [{ r: 1 }], '20261101T05');
    assert.deepEqual([...listHours(f.into).keys()].sort(), ['20261101T05', '20261128T10', '20261128T11']);
    assert.deepEqual([...listHours(f.into, new Set(['2026-11-28', '2026-12-25'])).keys()].sort(), ['20261128T10', '20261128T11']);
    assert.deepEqual([...listHours(f.into, new Set()).keys()], []);
  } finally { f.cleanup(); }
});

test('the options are checked before anything runs, and --pull cannot be read as an rsync option', () => {
  assert.deepEqual(parseFillArgs(['--from', '/a/b/', '--pull', '5080:CoinTradingStandby', '--host', 'spare', '--dry-run']),
    { into: '/Volumes/dasdata/CoinTradingData', from: '/a/b', pull: '5080:CoinTradingStandby/', host: 'spare', dryRun: true, pullTimeout: 300 });
  assert.equal(parseFillArgs(['--from', '/a', '--pull-timeout', '45']).pullTimeout, 45);
  for (const bad of ['0', 'soon', '3601', '']) assert.throws(() => parseFillArgs(['--from', '/a', '--pull-timeout', bad]), RangeError, bad);
  assert.equal(parseFillArgs(['--help']).help, true);
  for (const bad of [[], ['--from', 'relative'], ['--from', '/a', '--into', '/a'], ['--from', '/a/link/../b'], ['--from', '/a', '--into', '/b/..'], ['--from', '/a', '--pull', '-e sh:x'], ['--from', '/a', '--pull', '--rsh=x:y'],
    ['--from', '/a', '--pull', 'host'], ['--from', '/a', '--pull', 'host:a b'], ['--from', '/a', '--host', 'a/b'], ['--from'], ['--from', '/a', '--nope', 'x']]) {
    assert.throws(() => parseFillArgs(bad), RangeError, JSON.stringify(bad));
  }
});

test('the tool reports what it did as JSON, refuses a wrong folder with exit 2, and opens no connection to a venue', () => {
  const f = folders();
  try {
    f.put(f.from, 'SOL', 'oracle', ticks('SOL', 0, 3000, 0, '20200101T00'), '20200101T00');
    const run = args => spawnSync(process.execPath, [TOOL, ...args], { encoding: 'utf8' });
    const done = run(['--from', f.from, '--into', f.into]);
    assert.equal(done.status, 0, done.stderr);
    const report = JSON.parse(done.stdout);
    assert.deepEqual([report.host, report.pulled, report.hours.map(hour => [hour.hour, hour.added, hour.files, hour.gaps.jupiter])], ['5080', null, [['20200101T00', 6, 1, 1]]]);
    assert.equal(run(['--from', f.into, '--into', f.from]).status, 2);
    assert.equal(run(['--from', join(f.root, 'absent'), '--into', f.into]).status, 2);
    assert.equal(run([]).status, 2);
    assert.equal(run(['--help']).status, 0);
    for (const path of [TOOL, LIB]) {
      const source = readFileSync(path, 'utf8');
      assert.equal(/fetch\(|WebSocket|https?:\/\/|wss?:\/\/|process\.env|Authorization|api[-_]?key|secret/i.test(source), false, `${path}: files only, no venue, no credential`);
    }
  } finally { f.cleanup(); }
});

test('an hour that could only be filled in part, or whose copy may be incomplete, is looked at again and never filled twice', t => {
  if (process.getuid?.() === 0) return t.skip('the superuser can write to any folder');
  const f = folders();
  const day = dirname(f.path(f.into, 'ETH', 'oracle'));
  try {
    for (const coin of ['BTC', 'ETH']) {
      f.put(f.into, coin, 'oracle', holed(ticks(coin, 0, HOUR_MS)));
      f.put(f.from, coin, 'oracle', ticks(coin, 0, HOUR_MS, 30));
    }
    // ETH's folder cannot be written to: the run fills BTC and then stops with an error.
    chmodSync(day, 0o555);
    assert.throws(() => fill({ from: f.from, into: f.into, now: LATER }), error => error.code === 'EACCES');
    chmodSync(day, 0o755);
    assert.equal(existsSync(join(f.into, '_recorder', 'fill.lock')), false, 'the failed run released its lock');
    assert.deepEqual([f.rows(f.path(f.into, 'BTC', 'oracle')).length, f.rows(f.path(f.into, 'ETH', 'oracle')).length], [7200 - 240 + 237, 7200 - 240]);
    // The next run finishes ETH. BTC's filled rows do not make the stretch look recorded, and are not added again.
    const again = fill({ from: f.from, into: f.into, now: LATER, complete: false });
    assert.deepEqual(again.hours.map(hour => [hour.added, hour.files]), [[237, 1]]);
    assert.deepEqual([f.rows(f.path(f.into, 'BTC', 'oracle')).length, f.rows(f.path(f.into, 'ETH', 'oracle')).length], [7200 - 3, 7200 - 3]);
    // That run was told its copy of the second recording may be incomplete, so the hour is not marked as done...
    assert.equal(existsSync(join(f.into, '_recorder', 'fill-state.json')) && Object.keys(JSON.parse(readFileSync(join(f.into, '_recorder', 'fill-state.json'), 'utf8')).done).length > 0, false);
    // ...and a later run with a whole copy looks again, adds nothing, and marks it.
    assert.deepEqual(fill({ from: f.from, into: f.into, now: LATER }).hours.map(hour => [hour.added, hour.files]), [[0, 0]]);
    assert.deepEqual(Object.keys(JSON.parse(readFileSync(join(f.into, '_recorder', 'fill-state.json'), 'utf8')).done), [HOUR]);
    assert.deepEqual(fill({ from: f.from, into: f.into, now: LATER }).hours, []);
  } finally { try { chmodSync(day, 0o755); } catch { /* already removed */ } f.cleanup(); }
});

test('a file that cannot be read makes the hour wait; a machine with a wrong clock is compared but not used', () => {
  const f = folders();
  try {
    f.put(f.into, 'BTC', 'oracle', holed(ticks('BTC', 0, HOUR_MS)));
    f.put(f.from, 'BTC', 'oracle', ticks('BTC', 0, HOUR_MS, 30));
    const broken = f.path(f.from, 'ETH', 'oracle');
    mkdirSync(dirname(broken), { recursive: true });
    writeFileSync(broken, 'not gzip');
    const waited = fill({ from: f.from, into: f.into, now: LATER });
    assert.deepEqual([waited.hours.length, waited.skipped.map(skip => [skip.hour, skip.why])], [0, [[HOUR, '1 file(s) could not be read']]]);
    assert.equal(f.rows(f.path(f.into, 'BTC', 'oracle')).length, 7200 - 240, 'nothing was filled while a file of the hour could not be read');
    // An hour later it is taken with what can be read.
    const taken = fill({ from: f.from, into: f.into, now: START + 2 * HOUR_MS + MIN });
    assert.deepEqual(taken.hours.map(hour => [hour.added, hour.unreadable.length]), [[237, 1]]);
  } finally { f.cleanup(); }
  const g = folders();
  try {
    g.put(g.into, 'BTC', 'oracle', holed(ticks('BTC', 0, HOUR_MS)));
    g.put(g.from, 'BTC', 'oracle', ticks('BTC', 0, HOUR_MS, 30_000));
    const result = fill({ from: g.from, into: g.into, now: LATER });
    assert.deepEqual(result.hours.map(hour => [hour.added, hour.skewMs, /clock/.test(hour.notFilled)]), [[0, 30_200, true]]);
    assert.equal(g.rows(g.path(g.into, 'BTC', 'oracle')).length, 7200 - 240);
  } finally { g.cleanup(); }
});

test('one fill run at a time, and nothing is made in place of a disk that went away', () => {
  const f = folders();
  try {
    f.put(f.into, 'BTC', 'oracle', holed(ticks('BTC', 0, HOUR_MS)));
    f.put(f.from, 'BTC', 'oracle', ticks('BTC', 0, HOUR_MS, 30));
    const lock = join(f.into, '_recorder', 'fill.lock'), boot = Math.round(Date.now() / 1000 - uptime());
    // A run that is still alive on this machine (the test runner's parent stands in for it).
    writeFileSync(lock, JSON.stringify({ pid: process.ppid, host: hostname(), boot }));
    assert.throws(() => fill({ from: f.from, into: f.into, now: LATER }), error => error.code === 'ELOCKED');
    assert.equal(f.rows(f.path(f.into, 'BTC', 'oracle')).length, 7200 - 240);
    // A lock left by a run that died, or from before this machine last started, is replaced.
    for (const stale of [JSON.stringify({ pid: 2 ** 22 + 4321, host: hostname(), boot }), JSON.stringify({ pid: process.ppid, host: hostname(), boot: boot - 3600 }), 'not json']) {
      writeFileSync(lock, stale);
      assert.equal(fill({ from: f.from, into: f.into, now: LATER, dryRun: true }).hours.length, 1);
      assert.doesNotThrow(() => fill({ from: f.from, into: f.into, now: START - HOUR_MS }), stale);
      assert.equal(existsSync(lock), false);
    }
    // The disk goes away between reading an hour and writing it: no folder and no file is made in its place.
    const target = f.path(f.into, 'ZEC', 'oracle');
    assert.throws(() => replaceHourFile(target, [], ['{"r":1,"h":"b"}'], null, () => false), error => error.code === 'ENODISK');
    assert.equal(existsSync(dirname(target)), false, 'no folder was made');
    let calls = 0;
    assert.throws(() => replaceHourFile(target, [], ['{"r":1,"h":"b"}'], null, () => ++calls < 3), error => error.code === 'ENODISK');
    assert.deepEqual(readdirSync(dirname(target)), [], 'the half-made copy was removed and nothing took the file’s place');
  } finally { f.cleanup(); }
});

test('the copy step runs only into a folder this tool filled, never deletes on a first copy, and a failed copy is a failed run', () => {
  const f = folders();
  try {
    // A stand-in for rsync: it writes down how it was called, and copies a prepared folder or fails.
    const bin = join(f.root, 'bin'), log = join(f.root, 'rsync.log'), source = join(f.root, 'source');
    mkdirSync(bin);
    writeFileSync(join(bin, 'rsync'), '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$FAKE_LOG"\n[ -n "$FAKE_STUBBORN" ] && { echo $$ > "$FAKE_STUBBORN"; trap "" TERM; sleep 30 & wait; wait; }\n[ -n "$FAKE_CODE" ] && exit "$FAKE_CODE"\n[ -n "$FAKE_SLEEP" ] && sleep "$FAKE_SLEEP"\n[ -n "$FAKE_FAIL" ] && exit 23\nfor last; do :; done\n[ -n "$FAKE_PART" ] && { cp -R "$FAKE_SRC"/SOL "$last"; exit 23; }\n[ -n "$FAKE_SRC" ] && cp -R "$FAKE_SRC"/. "$last"\nexit 0\n', { mode: 0o755 });
    const run = (args, env = {}) => spawnSync(process.execPath, [TOOL, ...args], { encoding: 'utf8', env: { ...process.env, PATH: `${bin}:${process.env.PATH}`, FAKE_LOG: log, ...env } });
    const calls = () => existsSync(log) ? readFileSync(log, 'utf8').trim().split('\n') : [];
    f.put(f.into, 'SOL', 'oracle', ticks('SOL', 0, 3000, 0, '20200101T01'), '20200101T01');
    const archiveFile = f.path(f.into, 'SOL', 'oracle', '20200101T01'), archiveBytes = readFileSync(archiveFile);
    // The second machine's recording, as rsync would bring it.
    mkdirSync(join(source, '_recorder'), { recursive: true });
    writeFileSync(join(source, '_recorder', 'standby'), JSON.stringify({ host: 'spare' }));
    f.put(source, 'SOL', 'oracle', ticks('SOL', 0, 3000, 0, '20200101T00'), '20200101T00');

    // Pointed at the archive itself, at a folder inside or around it, or at a folder that holds something else: refused before any copy.
    const other = join(f.root, 'photos');
    mkdirSync(other);
    writeFileSync(join(other, 'a.jpg'), 'x');
    for (const from of [`${f.into}/.`, join(f.into, 'SOL'), f.root, other]) {
      const refused = run(['--from', from, '--into', f.into, '--pull', 'spare:CoinTradingStandby']);
      assert.equal(refused.status, 2, `${from}: ${refused.stderr}`);
    }
    assert.deepEqual(calls(), [], 'rsync was never started');
    assert.deepEqual(readFileSync(archiveFile), archiveBytes);
    assert.equal(existsSync(join(other, 'a.jpg')), true);

    // A dry run copies nothing.
    const copy = join(f.root, 'copy');
    assert.equal(run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby', '--dry-run']).status, 2, 'there is no copy yet to look at');
    assert.deepEqual([calls(), existsSync(copy)], [[], false]);

    // A source that is not a short-lived recording: copied without --delete into the empty folder, then refused.
    const plainSource = join(f.root, 'plain');
    mkdirSync(plainSource);
    writeFileSync(join(plainSource, 'x.txt'), 'x');
    const wrong = run(['--from', join(f.root, 'copy-wrong'), '--into', f.into, '--pull', 'spare:Documents'], { FAKE_SRC: plainSource });
    assert.equal(wrong.status, 2);
    assert.match(wrong.stderr, /not a short-lived recording/);
    assert.equal(calls().at(-1).includes('--delete'), false);

    // The first copy has no --delete; once the marker is there, later ones do. Rows are then filled as usual.
    const first = run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby'], { FAKE_SRC: source });
    assert.equal(first.status, 0, first.stderr);
    const report = JSON.parse(first.stdout);
    assert.deepEqual([report.pulled, report.host, report.hours.map(hour => [hour.hour, hour.added])], [true, 'spare', [['20200101T00', 6]]]);
    assert.match(calls().at(-1), /^-a --exclude=\/\.market-recorder-copy --timeout=60 -e ssh -o BatchMode=yes -o ConnectTimeout=15 -- spare:CoinTradingStandby\/ .*copy\/$/);
    const second = run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby'], { FAKE_SRC: source });
    assert.equal(second.status, 0, second.stderr);
    assert.match(calls().at(-1), /^-a --delete --exclude=\/\.market-recorder-copy --timeout=60 /);
    assert.equal(existsSync(join(copy, COPY_SENTINEL)), true);

    // The other machine is away: the run says so, exits 3, and marks no hour as done.
    f.put(copy, 'SOL', 'oracle', ticks('SOL', 0, 3000, 0, '20200101T02'), '20200101T02');
    const away = run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby'], { FAKE_FAIL: '1' });
    assert.equal(away.status, 3, away.stderr);
    assert.match(away.stderr, /Could not copy from spare:CoinTradingStandby/);
    // (Hours this old are dropped from the list of finished hours at once, so the first hour is looked at again, and adds nothing.)
    assert.deepEqual(JSON.parse(away.stdout).hours.map(hour => [hour.hour, hour.added]), [['20200101T00', 0], ['20200101T02', 6]]);
    assert.equal('20200101T02' in JSON.parse(readFileSync(join(f.into, '_recorder', 'fill-state.json'), 'utf8')).done, false);
    assert.equal(existsSync(join(f.into, '_recorder', 'fill.lock')), false);

    // A first copy cut off before the other machine's marker arrived: the next run takes it up again, still without deletion.
    const cut = join(f.root, 'cut');
    const partial = run(['--from', cut, '--into', f.into, '--pull', 'spare:CoinTradingStandby'], { FAKE_SRC: source, FAKE_PART: '1' });
    assert.equal(partial.status, 3, partial.stderr);
    assert.deepEqual([existsSync(join(cut, 'SOL')), existsSync(join(cut, '_recorder', 'standby')), existsSync(join(cut, COPY_SENTINEL))], [true, false, true]);
    const resumed = run(['--from', cut, '--into', f.into, '--pull', 'spare:CoinTradingStandby'], { FAKE_SRC: source });
    assert.equal(resumed.status, 0, resumed.stderr);
    assert.equal(calls().at(-1).includes('--delete'), false);
    assert.equal(existsSync(join(cut, '_recorder', 'standby')), true);

    // A copy that takes too long is given up, said so, and counted as failed. The tool itself keeps running meanwhile.
    const started = Date.now();
    const slow = run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby', '--pull-timeout', '1'], { FAKE_SRC: source, FAKE_SLEEP: '6' });
    assert.equal(slow.status, 3, slow.stderr);
    assert.match(slow.stderr, /no result within 1 seconds/);
    assert.ok(Date.now() - started < 5000, 'the run did not wait for the slow copy to finish');
    // A copy that ignores the request to end is ended anyway, before the tool reads the folder it was writing to.
    const pidFile = join(f.root, 'rsync.pid');
    // A PID may disappear before our probe even if the tool exited without reaping its child.
    // Record the exit event inside the tool to make that ordering observable on every platform.
    const probe = join(f.root, 'observe-exit.cjs');
    writeFileSync(probe, `
      const { ChildProcess } = require('node:child_process');
      const spawn = ChildProcess.prototype.spawn;
      ChildProcess.prototype.spawn = function (options) {
        if (options.file === 'rsync') this.once('exit', () => {
          require('node:fs').writeFileSync(process.env.FAKE_STUBBORN + '.exit', String(this.pid));
        });
        return spawn.call(this, options);
      };
    `);
    const stubborn = run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby', '--pull-timeout', '1'], { FAKE_SRC: source, FAKE_STUBBORN: pidFile, NODE_OPTIONS: `--require="${probe}"` });
    assert.equal(stubborn.status, 3, stubborn.stderr);
    const left = Number(readFileSync(pidFile, 'utf8'));
    assert.equal(existsSync(pidFile + '.exit'), true, 'the tool must reap the copy before finishing');
    assert.equal(Number(readFileSync(pidFile + '.exit', 'utf8')), left);
    assert.throws(() => process.kill(left, 0), error => error.code === 'ESRCH', 'the copy was still running after the tool ended');
    // Files that vanished from a live recording while it was copied are not a failed copy.
    const vanished = run(['--from', copy, '--into', f.into, '--pull', 'spare:CoinTradingStandby'], { FAKE_SRC: source, FAKE_CODE: '24' });
    assert.deepEqual([vanished.status, JSON.parse(vanished.stdout).pulled], [0, true]);
    const tool = readFileSync(TOOL, 'utf8');
    // The copy must not block the process (its hang watchdog counts turns of the event loop), and the watchdog is running before any folder is touched.
    assert.equal(/spawnSync/.test(tool), false);
    assert.ok(tool.indexOf('await watchdog.ready') > 0 && tool.indexOf('await watchdog.ready') < tool.indexOf('checkFolders(options.from'));
  } finally { f.cleanup(); }
});

test('a file that changes under the merge is left alone and tried again; a disk that goes away mid-run stops it', () => {
  const f = folders();
  try {
    const target = f.put(f.into, 'BTC', 'oracle', holed(ticks('BTC', 0, HOUR_MS)));
    f.put(f.from, 'BTC', 'oracle', ticks('BTC', 0, HOUR_MS, 30));
    const statePath = join(f.into, '_recorder', 'fill-state.json');
    // A state file somebody edited: a key that is not an hour is dropped, not tripped over.
    writeFileSync(statePath, JSON.stringify({ done: { 'not-an-hour': 'x' } }));
    // The recorder adds a late row to the hour after it was read and before it is written.
    const late = { a: 'BTC', p: 1, e: START + 59 * MIN, r: START + 59 * MIN + 59_999 };
    const first = fill({ from: f.from, into: f.into, now: LATER, afterRead: () => appendFileSync(target, gzipSync(`${JSON.stringify(late)}\n`)) });
    assert.deepEqual(first.hours.map(hour => [hour.added, hour.files, hour.refused]), [[0, 0, 1]]);
    assert.equal(f.rows(target).length, 7200 - 240 + 1, 'the file the recorder changed was not replaced');
    assert.deepEqual(JSON.parse(readFileSync(statePath, 'utf8')).done, {}, 'and the hour is not marked as done');
    // Another program's files named like this tool's temporary ones are no obstacle: each run names its own.
    mkdirSync(`${target}.fill`);
    mkdirSync(`${statePath}.tmp`);
    // The disk goes away once the hour has been read: nothing is written, and the run stops with an error.
    let there = true;
    assert.throws(() => fill({ from: f.from, into: f.into, now: LATER, present: () => there, afterRead: () => { there = false; } }), error => error.code === 'ENODISK');
    assert.equal(f.rows(target).length, 7200 - 240 + 1);
    assert.equal(existsSync(join(f.into, '_recorder', 'fills.jsonl')), false);
    // The next run sees the file as it now is and fills it, keeping the late row.
    const second = fill({ from: f.from, into: f.into, now: LATER });
    assert.deepEqual(second.hours.map(hour => [hour.added, hour.files, hour.refused]), [[237, 1, 0]]);
    assert.equal(f.rows(target).filter(row => row.h === undefined).at(-1).r, late.r);
    assert.deepEqual(Object.keys(JSON.parse(readFileSync(statePath, 'utf8')).done), [HOUR]);
  } finally { f.cleanup(); }
});

test('--pull takes a machine and a folder, and nothing that rsync or ssh could read as something else', () => {
  for (const good of ['5080:CoinTradingStandby', 'mitch@5080:CoinTradingStandby/', 'host.lan:~/data/standby', 'h:/abs/path']) {
    assert.match(parseFillArgs(['--from', '/a', '--pull', good]).pull, /\/$/);
  }
  for (const bad of ['rsync://host/module', 'host::module', '-oProxyCommand=x:y', 'a@-J:path', '-J@host:path', 'host:-x', 'host:', ':path', 'host:a;b', 'host:$(x)']) {
    assert.throws(() => parseFillArgs(['--from', '/a', '--pull', bad]), RangeError, bad);
  }
});
