/**
 * Fills gaps in a recorded archive from a second, short-lived recording of the
 * same markets, and compares the two where both recorded.
 *
 * The archive is the recorder's output folder (the NAS). The second recording is
 * a copy of another machine's recorder folder, one that was started with
 * --keep-hours and so holds only the last few hours. Rows flow one way: from
 * that copy into the archive, never back.
 *
 * What counts as a gap is decided per venue, not per file: a stream that writes
 * only when something changed is quiet for minutes on a healthy recorder, but a
 * venue as a whole (every Jupiter stream of every coin, or every Coinbase one)
 * never is. A stretch in which the archive has no row at all from a venue is one
 * in which it was not recording that venue, and only rows from inside such a
 * stretch are taken. Outside them the two recordings are compared, not merged:
 * the archive stays what one listener saw.
 *
 * An hour's file is rewritten only as a whole, beside the old one, checked to
 * hold every line the old one held in the same order, and put in its place in
 * one step. A row that came from the second recording carries `h`, the name of
 * the machine it came from; its `r` is that machine's receive time.
 */
import { appendFileSync, existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, renameSync, statSync, unlinkSync, writeFileSync } from 'node:fs';
import { hostname, uptime } from 'node:os';
import { dirname, join, resolve, sep } from 'node:path';
import { gunzipSync, gzipSync } from 'node:zlib';
import { STREAMS, hourStart, safeCoin } from './market-recorder.mjs';

export { hourStart };

/**
 * Which streams stop together. The oracle is one socket and is judged alone: it can drop while Jupiter's
 * polled reads carry on, and it ticks twice a second, so its own silence is unmistakable.
 */
export const VENUES = Object.freeze({
  oracle: Object.freeze(['oracle']),
  jupiter: Object.freeze(['perps-book', 'perps-funding', '1000x-market', 'perps-pool', '1000x-crowd']),
  coinbase: Object.freeze(['coinbase-book', 'coinbase-trades', 'coinbase-depth']),
  // One socket for the Perps order books and trades, judged alone like the oracle: it can drop while the polled reads carry on.
  gum: Object.freeze(['gum-book', 'gum-trades']),
});
/**
 * A venue with no row from any coin for this long was not being recorded. A healthy recorder is silent for well
 * under a second; its own restart takes about five seconds for Jupiter and ten for Coinbase, which stays under this
 * and is not filled.
 */
export const OUTAGE_MS = 15_000;
/** Rows this close to a row the archive has are left out: the two machines' clocks and arrival times differ a little. */
export const EDGE_MS = 1000;
/** An hour is looked at once it has been over this long, so both recorders have closed and compressed it. */
export const SETTLE_MS = 600_000;
/** After this long an hour is taken with whatever the second recording managed to compress, and whatever could be read. */
const GIVE_UP_WAITING_MS = 3_600_000;
/**
 * The second machine's clock is trusted only this far: its rows are placed by its own receive time. No more than
 * EDGE_MS, the margin kept from the archive's own rows, or a row at the edge of a gap could be taken twice.
 */
export const MAX_SKEW_MS = 1000;
/** Written by the fill tool into a folder it is about to copy into for the first time: the folder is its own, marker or not. */
export const COPY_SENTINEL = '.market-recorder-copy';
/** A fill run that started longer ago than this and never finished is taken to have died. */
const LOCK_STALE_MS = 3_600_000;
const HOUR_MS = 3_600_000;
const KEEP_DONE_MS = 7 * 86_400_000;
const HOUR_FILE = /^([A-Z0-9]{1,16})-([a-z0-9-]+)-((\d{4})(\d{2})(\d{2})T(\d{2}))\.jsonl(\.gz|\.gz\.ready|\.gz\.merge|\.gz\.tmp|\.gz\.fill(?:\.\d+)?)?$/;
const HOUR_NAME = /^\d{8}T\d{2}$/;
const HOST = /^[A-Za-z0-9._-]{1,64}$/;
/** What makes two rows the same event, for the streams that have such a thing. */
const IDENTITY = Object.freeze({ oracle: row => row.e, 'coinbase-trades': row => row.tradeId,
  // A transaction can carry more than one fill, so the transaction id alone is not the trade.
  'gum-trades': row => typeof row.txid === 'string' ? `${row.txid}|${row.price}|${row.size}|${row.side}` : undefined });
const VENUE_OF = new Map(Object.entries(VENUES).flatMap(([venue, streams]) => streams.map(stream => [stream, venue])));

const coded = (code, message) => Object.assign(new Error(message), { code });
const isFolder = path => { try { return statSync(path).isDirectory(); } catch { return false; } };
const list = folder => { try { return readdirSync(folder, { withFileTypes: true }); } catch { return []; } };
const iso = ms => new Date(ms).toISOString();

/**
 * Every recorded hour under a recorder folder: its compressed files by
 * `<COIN>/<stream>`, and whether anything of it is still being written or
 * compressed (`unsettled`). `days` (names like 2026-11-28) limits the look to
 * those day folders.
 */
export function listHours(folder, days = null) {
  const hours = new Map();
  for (const coin of list(folder)) {
    if (!coin.isDirectory() || !safeCoin(coin.name)) continue;
    for (const stream of STREAMS) {
      // With `days` given, only those day folders are read: an archive of months is not walked to look at two days of it.
      const dayFolders = days ? [...days].map(name => ({ name, isDirectory: () => true })) : list(join(folder, coin.name, stream));
      for (const day of dayFolders) {
        if (!day.isDirectory()) continue;
        for (const { name } of list(join(folder, coin.name, stream, day.name))) {
          const m = HOUR_FILE.exec(name);
          if (!m || m[1] !== coin.name || m[2] !== stream) continue;
          const entry = hours.get(m[3]) ?? { files: new Map(), unsettled: false, leftovers: [] };
          hours.set(m[3], entry);
          const path = join(folder, coin.name, stream, day.name, name);
          if (m[8] === '.gz') entry.files.set(`${coin.name}/${stream}`, path);
          else if (m[8]?.startsWith('.gz.fill')) entry.leftovers.push(path);
          else entry.unsettled = true;
        }
      }
    }
  }
  return hours;
}

/** A compressed hour file as lines, each with the receive time it sorts by. A line that is not a row keeps the time of the row before it. */
export function readHourFile(path, floor = 0) {
  const text = gunzipSync(readFileSync(path)).toString('utf8');
  const out = [];
  let last = floor;
  for (const line of text.split('\n')) {
    if (!line) continue;
    let row = null;
    try { row = JSON.parse(line); } catch { /* a row cut off by a crash stays a line, and is carried along */ }
    if (row === null || typeof row !== 'object' || Array.isArray(row)) row = null;
    if (row && Number.isFinite(row.r)) last = row.r;
    out.push({ line, r: last, row });
  }
  return out;
}

/**
 * The stretches of [start, end) in which `times` (sorted) has no entry for more
 * than `threshold`. `fromRow` and `toRow` say whether a stretch is bounded by a
 * row or by the edge of the hour.
 */
export function outages(times, start, end, threshold = OUTAGE_MS) {
  const out = [];
  let prev = start, prevIsRow = false;
  for (const t of times) {
    if (t >= end) break;
    if (t - prev > threshold) out.push({ from: prev, to: t, fromRow: prevIsRow, toRow: true });
    if (t >= prev) { prev = t; prevIsRow = true; }
  }
  if (end - prev > threshold) out.push({ from: prev, to: end, fromRow: prevIsRow, toRow: false });
  return out;
}

/** Whether a receive time falls inside one of the stretches, away from the rows that bound it. */
const inside = (r, windows) => windows.some(w => r >= (w.fromRow ? w.from + EDGE_MS : w.from) && r < (w.toRow ? w.to - EDGE_MS : w.to));
/** The same, but generous at the edges: for leaving rows out of a comparison. */
const near = (r, windows) => windows.some(w => r >= w.from - EDGE_MS && r < w.to + EDGE_MS);

function venueTimes(files, streams) {
  const times = [];
  for (const [key, rows] of files) {
    if (!streams.includes(key.split('/')[1])) continue;
    // A row that was filled in earlier is not the recording's own: an hour filled in part must still show its gap.
    for (const entry of rows) if (entry.row && entry.row.h === undefined && Number.isFinite(entry.row.r)) times.push(entry.row.r);
  }
  return times.sort((a, b) => a - b);
}

const quantile = (sorted, q) => sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] : null;

/** How far the two recordings agree on one identified stream, over the time both were recording its venue. */
function compareStream(stream, fields, archive, standby, windows, standbyWindows) {
  const identity = IDENTITY[stream], venue = VENUE_OF.get(stream);
  const result = { both: 0, onlyArchive: 0, onlyStandby: 0, differing: 0, lagMsP50: null, lagMsP95: null };
  const lags = [];
  const keys = new Set([...archive.keys(), ...standby.keys()].filter(key => key.split('/')[1] === stream));
  for (const key of keys) {
    const index = (rows, skip) => {
      const map = new Map();
      for (const { row } of rows ?? []) {
        // A row that was itself filled in from another machine is not the archive's own observation.
        if (!row || row.h !== undefined || !Number.isFinite(row.r) || identity(row) === undefined || near(row.r, skip)) continue;
        map.set(identity(row), row);
      }
      return map;
    };
    const blind = [...windows[venue], ...standbyWindows[venue]];
    const mine = index(archive.get(key), blind), theirs = index(standby.get(key), blind);
    for (const [id, row] of mine) {
      const other = theirs.get(id);
      if (!other) { result.onlyArchive += 1; continue; }
      result.both += 1;
      if (fields.some(field => row[field] !== other[field])) result.differing += 1;
      lags.push(other.r - row.r);
    }
    for (const id of theirs.keys()) if (!mine.has(id)) result.onlyStandby += 1;
  }
  lags.sort((a, b) => a - b);
  result.lagMsP50 = quantile(lags, 0.5); result.lagMsP95 = quantile(lags, 0.95);
  return result;
}

/**
 * How far the second machine's clock is from the venues', by the median of its receive time less the venue's own
 * time on oracle ticks (`e`) and Coinbase rows (`t`). A healthy machine is a fraction of a second late. Null when
 * no row carries both times.
 */
export function clockSkew(files) {
  const late = [];
  for (const [key, rows] of files) {
    const field = key.endsWith('/oracle') ? 'e' : key.includes('/coinbase-') ? 't' : null;
    if (!field) continue;
    for (const { row } of rows) if (row && Number.isFinite(row.r) && Number.isFinite(row[field])) late.push(row.r - row[field]);
  }
  late.sort((a, b) => a - b);
  return quantile(late, 0.5);
}

/**
 * What one hour needs. `archive` and `standby` map `<COIN>/<stream>` to the lines
 * of that hour's file (readHourFile). Returns the stretches each side was not
 * recording a venue, the rows to add per file, and the comparison. Reads nothing
 * and writes nothing.
 */
export function planHour(hour, archive, standby, host) {
  const start = hourStart(hour), end = start + HOUR_MS;
  const skewMs = clockSkew(standby);
  // Its rows would be placed at the wrong times, and rows without an identity doubled: nothing is taken, the hours are only compared.
  const trusted = skewMs === null || Math.abs(skewMs) <= MAX_SKEW_MS;
  const windows = {}, standbyWindows = {};
  for (const [venue, streams] of Object.entries(VENUES)) {
    windows[venue] = outages(venueTimes(archive, streams), start, end);
    standbyWindows[venue] = outages(venueTimes(standby, streams), start, end);
  }
  const additions = new Map();
  for (const [key, rows] of standby) {
    const stream = key.split('/')[1], gaps = windows[VENUE_OF.get(stream)];
    if (!trusted || !gaps?.length) continue;
    const identity = IDENTITY[stream];
    const have = new Set(identity ? (archive.get(key) ?? []).filter(entry => entry.row).map(entry => identity(entry.row)) : []);
    // What an earlier run already put there, for the streams with no identity of their own: the same row is never added
    // twice, whatever machine name it was filed under then.
    const filled = new Set((archive.get(key) ?? []).filter(entry => entry.row?.h !== undefined).map(entry => { const { h: _h, ...rest } = entry.row; return JSON.stringify(rest); }));
    const add = [];
    for (const { row } of rows) {
      if (!row || row.h !== undefined || !Number.isFinite(row.r) || row.r < start || row.r >= end || !inside(row.r, gaps)) continue;
      if (identity && have.has(identity(row))) continue;
      if (filled.has(JSON.stringify(row))) continue;
      add.push({ r: row.r, line: JSON.stringify({ ...row, h: host }) });
    }
    if (add.length) additions.set(key, add.sort((a, b) => a.r - b.r));
  }
  return { windows, standbyWindows, additions, skewMs, trusted,
    compare: { oracle: compareStream('oracle', ['p'], archive, standby, windows, standbyWindows),
      trades: compareStream('coinbase-trades', ['price', 'size', 'side'], archive, standby, windows, standbyWindows) } };
}

/**
 * The lines of a file with rows added in time order. The original lines keep
 * their order whatever their times: an added row goes before the first original
 * line that is later than it.
 */
export function mergeLines(original, added) {
  const out = [];
  let next = 0, top = -Infinity;
  for (const entry of original) {
    top = Math.max(top, entry.r);
    while (next < added.length && added[next].r < top) out.push(added[next++].line);
    out.push(entry.line);
  }
  while (next < added.length) out.push(added[next++].line);
  return out;
}

/**
 * Put the merged lines in place of an hour's file. Refused, and nothing
 * changed, unless the result holds every original line in its original order
 * and the file on disk is still the one that was read (`stamp`; null for an
 * hour the archive has no file for).
 */
export function replaceHourFile(target, original, lines, stamp, present = () => true) {
  const packed = gzipSync(lines.join('\n') + '\n', { level: 9 });
  const back = gunzipSync(packed).toString('utf8').split('\n').filter(Boolean);
  let kept = 0;
  for (const line of back) if (kept < original.length && line === original[kept].line) kept += 1;
  if (kept !== original.length || back.length !== lines.length) throw coded('EFILLCHECK', `The merged copy of ${target} does not hold every original row.`);
  // Checked again here, not only before the compression above, which takes seconds: a network disk that went away
  // meanwhile must not have folders made in its place.
  const gone = () => coded('ENODISK', 'The archive folder is gone or is no longer the same disk.');
  const partial = `${target}.fill.${process.pid}`;
  if (!present()) throw gone();
  mkdirSync(dirname(target), { recursive: true });
  if (!present()) throw gone();
  writeFileSync(partial, packed);
  let now = null;
  try { const s = statSync(target); now = { size: s.size, mtimeMs: s.mtimeMs }; } catch { /* no file there */ }
  const same = stamp === null ? now === null : now !== null && now.size === stamp.size && now.mtimeMs === stamp.mtimeMs;
  if (!same || !present()) { try { unlinkSync(partial); } catch { /* the disk went with it */ } if (same) throw gone(); return false; }
  renameSync(partial, target);
  return true;
}

/** The name the second recording gives itself, from the marker its recorder wrote. */
function standbyHost(from) {
  try {
    const host = JSON.parse(readFileSync(join(from, '_recorder', 'standby'), 'utf8')).host;
    return typeof host === 'string' && HOST.test(host) ? host : null;
  } catch { return null; }
}

function readState(path) {
  try {
    const state = JSON.parse(readFileSync(path, 'utf8'));
    if (!state || typeof state.done !== 'object' || state.done === null || Array.isArray(state.done)) return { done: {} };
    // Only hour names are kept: anything else in a hand-edited file would stop every later run.
    return { done: Object.fromEntries(Object.entries(state.done).filter(([hour]) => HOUR_NAME.test(hour))) };
  } catch { return { done: {} }; }
}

/**
 * The two folders are what they must be, before anything touches either: `into` is an archive (a recorder folder
 * with no short-lived marker), `from` is a marked short-lived copy or does not exist yet or is empty, and neither
 * lies inside the other. Returns whether `from` is still to be filled for the first time. The copy step deletes
 * what its source no longer has, so it must never be pointed at anything else.
 */
export function checkFolders(from, into) {
  if (!isFolder(into)) throw coded('ENOFOLDER', `There is no folder ${into}. Mount the disk, then start again.`);
  if (!isFolder(join(into, '_recorder')) || existsSync(join(into, '_recorder', 'standby'))) {
    throw coded('ENOTARCHIVE', `${into} is not an archive: it must be a recorder folder that was not started with --keep-hours.`);
  }
  // A folder that is not there yet is placed by the real path of the nearest folder above it that is: a link or
  // a second name for the same disk must not hide that one folder lies inside the other.
  const real = path => {
    const rest = [];
    for (let at = resolve(path); ; at = dirname(at)) {
      // The native call gives the name as the disk holds it, so another spelling of the same folder on a disk that
      // ignores case is seen as the same folder.
      try { return join(realpathSync.native(at), ...rest); } catch { /* not there: try the folder above */ }
      if (dirname(at) === at) return resolve(path);
      rest.unshift(at.slice(dirname(at).length).replace(/^[\\/]/, ''));
    }
  };
  const a = real(from), b = real(into);
  if (a === b || a.startsWith(b.endsWith(sep) ? b : b + sep) || b.startsWith(a.endsWith(sep) ? a : a + sep)) {
    throw coded('EOVERLAP', `${from} and ${into} are the same folder, or one lies inside the other.`);
  }
  if (!existsSync(from)) return { fresh: true };
  if (!isFolder(from)) throw coded('ENOTSTANDBY', `${from} is not a folder.`);
  if (existsSync(join(from, '_recorder', 'standby'))) return { fresh: false };
  // A first copy that was cut off before the other machine's marker arrived: still this tool's own folder, still without deletion.
  if (existsSync(join(from, COPY_SENTINEL))) return { fresh: true };
  if (readdirSync(from).length) throw coded('ENOTSTANDBY', `${from} is not a short-lived copy: it holds files and has no _recorder/standby marker.`);
  return { fresh: true };
}

const bootedAt = () => Math.round(Date.now() / 1000 - uptime());

/** Whether a folder is still there and still on the disk with this device number. A folder made in a vanished disk's place is on another. */
export function sameDisk(path, device) {
  try { return statSync(path).dev === device; } catch { return false; }
}

/** One fill run at a time on an archive. Returns the function that releases the lock. */
function lockArchive(into, now) {
  const path = join(into, '_recorder', 'fill.lock'), mine = JSON.stringify({ pid: process.pid, host: hostname(), boot: bootedAt(), at: iso(now) });
  for (let attempt = 0; attempt < 2; attempt++) {
    try { writeFileSync(path, mine, { flag: 'wx' }); return () => { try { unlinkSync(path); } catch { /* already gone */ } }; }
    catch (error) { if (error.code !== 'EEXIST') throw error; }
    let holder = null, age = Infinity;
    try { holder = JSON.parse(readFileSync(path, 'utf8')); age = Date.now() - statSync(path).mtimeMs; } catch { /* unreadable: stale */ }
    let live = false;
    if (holder?.host === hostname() && Number.isSafeInteger(holder.pid) && holder.pid > 1 && Math.abs((holder.boot ?? NaN) - bootedAt()) <= 10 && holder.pid !== process.pid) {
      try { process.kill(holder.pid, 0); live = true; } catch (error) { live = error.code === 'EPERM'; }
    } else if (holder && holder.host !== hostname()) live = age < LOCK_STALE_MS;
    if (live) throw coded('ELOCKED', `Another fill run is working on this archive (process ${holder.pid} on ${holder.host}).`);
    try { unlinkSync(path); } catch { /* someone else removed it */ }
  }
  throw coded('ELOCKED', 'The fill lock could not be taken.');
}

const ranges = windows => Object.fromEntries(Object.entries(windows).map(([venue, list]) => [venue, list.slice(0, 50).map(w => [iso(w.from), iso(w.to)])]));

/**
 * Look at every finished hour of the second recording that has not been looked
 * at yet. Returns { hours: [...], skipped: [...] }.
 *
 *   from: a copy of a recorder folder that was started with --keep-hours;
 *   into: the archive; now: ms; host: a name for the second machine (default: the one in its marker);
 *   dryRun: plan and compare, write nothing.
 */
export function fill({ from, into, now = Date.now(), host = null, dryRun = false, complete = true, log = () => {}, present = null, afterRead = () => {} }) {
  if (!isFolder(from)) throw coded('ENOFOLDER', `There is no folder ${from}.`);
  // Rows go one way. The marker is written by a recorder started with --keep-hours, and only into a folder that was empty.
  checkFolders(from, into);
  if (!existsSync(join(from, '_recorder', 'standby'))) throw coded('ENOTSTANDBY', `${from} is not a short-lived copy: it has no _recorder/standby marker.`);
  const label = host ?? standbyHost(from) ?? 'standby';
  if (!HOST.test(label)) throw coded('EBADHOST', 'The machine name may hold letters, digits, dot, dash and underscore only.');
  const device = statSync(into).dev;
  // A network disk that went away must not be written around: nothing is created under a path that is no longer that disk.
  // (`present` and `afterRead` are handed in only by tests: a disk that goes away, a file that changes, mid-run.)
  present ??= () => sameDisk(into, device);
  const gone = () => coded('ENODISK', 'The archive folder is gone or is no longer the same disk.');
  const statePath = join(into, '_recorder', 'fill-state.json');
  const release = dryRun ? () => {} : lockArchive(into, now);
  try {
    const state = readState(statePath);
    const theirs = listHours(from);
    // The archive is looked at only on the days the second recording holds: reading every folder of a long archive
    // on a network disk would take longer each month.
    const dayOf = hour => `${hour.slice(0, 4)}-${hour.slice(4, 6)}-${hour.slice(6, 8)}`;
    const mine = listHours(into, new Set([...theirs.keys()].map(dayOf)));
    const result = { host: label, hours: [], skipped: [] };

    for (const hour of [...theirs.keys()].sort()) {
      if (state.done[hour]) continue;
      const end = hourStart(hour) + HOUR_MS, standby = theirs.get(hour), archive = mine.get(hour) ?? { files: new Map(), unsettled: false, leftovers: [] };
      const waiting = now < end + GIVE_UP_WAITING_MS;
      if (now < end + SETTLE_MS) { result.skipped.push({ hour, why: 'too recent' }); continue; }
      if (standby.unsettled && waiting) { result.skipped.push({ hour, why: 'the second recording is still closing it' }); continue; }
      if (archive.unsettled) { result.skipped.push({ hour, why: 'the archive is still closing it' }); continue; }
      if (!standby.files.size) continue;

      const unreadable = [];
      const load = (files, side) => {
        const rows = new Map(), stamps = new Map();
        for (const [key, path] of files) {
          try {
            const s = statSync(path);
            rows.set(key, readHourFile(path, hourStart(hour)));
            stamps.set(key, { size: s.size, mtimeMs: s.mtimeMs });
          } catch (error) { unreadable.push({ side, key, reason: String(error?.message ?? error).slice(0, 120) }); }
        }
        return { rows, stamps };
      };
      const a = load(archive.files, 'archive'), s = load(standby.files, 'standby');
      // A read that failed may work next time (a network disk hiccup). The hour waits for that, but not for ever.
      if (unreadable.length && waiting) { result.skipped.push({ hour, why: `${unreadable.length} file(s) could not be read`, unreadable }); continue; }
      // A file one side could not read is left out of both: its rows would all count as seen by one machine only.
      for (const { key } of unreadable) { a.rows.delete(key); s.rows.delete(key); }
      const plan = planHour(hour, a.rows, s.rows, label);
      afterRead(hour);
      const entry = { hour, added: 0, files: 0, refused: 0, windows: ranges(plan.windows), standbyWindows: ranges(plan.standbyWindows), compare: plan.compare, unreadable,
        ...(plan.trusted ? {} : { skewMs: plan.skewMs, notFilled: 'the second machine’s clock is too far from the venues’' }) };

      for (const [key, add] of plan.additions) {
        // A file of the archive that could not be read is left exactly as it is.
        if (archive.files.has(key) && !a.stamps.has(key)) continue;
        entry.added += add.length; entry.files += 1;
        if (dryRun) continue;
        const [coin, stream] = key.split('/');
        const day = `${hour.slice(0, 4)}-${hour.slice(4, 6)}-${hour.slice(6, 8)}`;
        const target = join(into, coin, stream, day, `${coin}-${stream}-${hour}.jsonl.gz`);
        const original = a.rows.get(key) ?? [];
        const done = replaceHourFile(target, original, mergeLines(original, add), a.stamps.get(key) ?? null, present);
        if (!done) { entry.added -= add.length; entry.files -= 1; entry.refused += 1; continue; }
        if (!present()) throw gone();
        appendFileSync(join(into, '_recorder', 'fills.jsonl'), JSON.stringify({ at: iso(now), hour, coin, stream, added: add.length, from: label,
          first: iso(add[0].r), last: iso(add.at(-1).r) }) + '\n');
      }
      result.hours.push(entry);
      if (dryRun) continue;
      if (!present()) throw gone();
      for (const path of archive.leftovers) { try { unlinkSync(path); } catch { /* already gone */ } }
      appendFileSync(join(into, '_recorder', 'compare.jsonl'), JSON.stringify({ at: iso(now), from: label, ...entry }) + '\n');
      // Not done while a file changed under the merge, or while the copy of the second recording may be incomplete:
      // the next run looks at the hour again. What was already added is not added twice.
      if (!entry.refused && complete) state.done[hour] = iso(now);
      for (const old of Object.keys(state.done)) if (hourStart(old) < now - KEEP_DONE_MS) delete state.done[old];
      const partial = `${statePath}.${process.pid}.tmp`;
      writeFileSync(partial, JSON.stringify(state, null, 1) + '\n');
      renameSync(partial, statePath);
      log(`${hour}: ${entry.added} rows added to ${entry.files} files`);
    }
    return result;
  } finally { release(); }
}

export const FILL_USAGE = `Fill gaps in a recorded archive from a second, short-lived recording, and compare the two.

  node tools/market-recorder-fill.mjs --from <folder> [--into /Volumes/dasdata/CoinTradingData]
       [--pull <machine>:<folder>/] [--host <name>] [--dry-run]

--from      a copy of the second recorder's folder (one started with --keep-hours)
--into      the archive the main recorder writes
--pull      first bring --from up to date from another machine with rsync over ssh. --from must then be
            a folder this tool filled before, or empty, or not there yet: the copy deletes what the other
            machine no longer has. If the copy fails, hours are looked at but not marked as done (exit 3)
--host      a name for the second machine in the rows it supplied (default: the name in its folder)
--pull-timeout  seconds the copy may take before it is given up (default 300)
--dry-run   say what would be added, write nothing

Only finished hours are looked at, ten minutes after they end, once each. Rows are taken only
from stretches in which the archive recorded nothing at all from a venue for more than
${OUTAGE_MS / 1000} seconds (the oracle stream, Jupiter's polled reads and Coinbase are judged apart).
Every row taken carries "h": the machine it came from. Nothing is taken from a machine whose clock is more
than ${MAX_SKEW_MS / 1000} second from the venues'. What was
added is listed in _recorder/fills.jsonl, and how the two recordings compared, hour by hour,
in _recorder/compare.jsonl.`;

/** Options of the fill tool. Throws RangeError on anything it does not know. */
export function parseFillArgs(argv, defaults = { into: '/Volumes/dasdata/CoinTradingData', from: null, pull: null, host: null, dryRun: false, pullTimeout: 300 }) {
  const out = { ...defaults };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--dry-run') { out.dryRun = true; continue; }
    if (arg === '--help' || arg === '-h') { out.help = true; continue; }
    if (!['--from', '--into', '--pull', '--host', '--pull-timeout'].includes(arg) || i + 1 >= argv.length) throw new RangeError(`Unknown or incomplete option ${arg}.`);
    const value = argv[++i];
    if (arg === '--pull-timeout') {
      const seconds = value.trim() === '' ? NaN : Number(value);
      if (!Number.isFinite(seconds) || seconds < 1 || seconds > 3600) throw new RangeError('--pull-timeout needs a number of seconds from 1 to 3600.');
      out.pullTimeout = seconds; continue;
    }
    if (arg === '--host') { if (!HOST.test(value)) throw new RangeError('--host may hold letters, digits, dot, dash and underscore only.'); out.host = value; continue; }
    // Handed to rsync as one argument: it must read as machine:folder, never as an option.
    if (arg === '--pull') {
      // One colon only (never rsync's own daemon address), and neither the user nor the machine may begin with a dash.
      if (!/^(?:[A-Za-z0-9][A-Za-z0-9._-]*@)?[A-Za-z0-9][A-Za-z0-9._-]*:(?!\/\/)[A-Za-z0-9._~/][A-Za-z0-9._~/-]*$/.test(value)) throw new RangeError('--pull needs <machine>:<folder>.');
      out.pull = value.endsWith('/') ? value : `${value}/`; continue;
    }
    if (!value.startsWith('/')) throw new RangeError(`${arg} must be an absolute folder.`);
    // After a link, ".." does not lead where the text says, and the folder checks read the text.
    if (value.split('/').includes('..')) throw new RangeError(`${arg} may not contain "..".`);
    out[arg.slice(2)] = value.replace(/\/+$/, '') || '/';
  }
  if (!out.help && !out.from) throw new RangeError('--from is needed: the copy of the second recording.');
  if (!out.help && out.from === out.into) throw new RangeError('--from and --into are the same folder.');
  return out;
}
