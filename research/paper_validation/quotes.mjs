/**
 * Offline audit of the installed Classic paper clocks. No account, network,
 * order or database APIs. Only the original model and sealed UTC shards enter
 * the forecast. The independent reference CSV is read after scoring.
 */
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { gunzipSync, gzipSync } from 'node:zlib';

import { ReversalClock } from '../../extension/src/1000x/reversal-clock.js';
import { ASSETS, MODEL_SHA, ReversalStudy, TARGETS, readBundle } from '../../extension/src/1000x/reversal-study.js';

const HOUR = 3_600_000, MINUTE = 60_000;
const REFERENCE = '9e160171cf305087a050aad2ac196d10353c3dccfd75211e06e8dad5b563279a';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const window = (period, start, end) => ({ period, start: Date.parse(start), end: Date.parse(end) });
// Match the original historical and rolling-snapshot clock resets. A full
// previous hour seeds volatility and the cooldown before the first signal.
const HISTORICAL = [
  window('historical', '2026-12-18T00:00Z', '2026-12-20T08:00Z'),
  window('later', '2026-12-20T10:00Z', '2026-12-20T14:00Z'),
];
const SNAPSHOT = [
  window('pilot', '2026-12-20T15:00Z', '2026-12-20T15:10Z'),
  window('forward', '2026-12-20T15:25Z', '2026-12-20T15:40Z'),
];
const FRESH = window('fresh', '2026-12-20T17:00Z', '2026-12-20T18:00Z');

// Record the exact compressed inputs, including history hours with zero jumps.
function* shard(root, symbol, start, digest) {
  const end = start + HOUR;
  if (Date.now() < end) throw new Error('Hour still open');
  const iso = new Date(start).toISOString(), day = iso.slice(0, 10);
  const stamp = iso.slice(0, 13).replaceAll('-', '');
  const name = join(symbol, 'oracle', day, symbol + '-oracle-' + stamp + '.jsonl.gz');
  const raw = readFileSync(join(root, name));
  digest.update(name).update(sha(raw));
  yield* hourMarks(raw, symbol, start, name);
}

export function* hourMarks(raw, symbol, start, name = symbol) {
  const end = start + HOUR;
  let first, last;
  for (const line of gunzipSync(raw).toString().trimEnd().split('\n')) {
    const { a, e, r, p } = JSON.parse(line);
    // Shards are named by receipt. A publication can cross the hour boundary.
    if (a !== symbol || !Number.isSafeInteger(e) || !Number.isSafeInteger(r) ||
        r < start || r >= end || !Number.isFinite(p) || p <= 0) {
      throw new Error('Malformed mark or wrong shard ' + name);
    }
    // Shorter outages cancel the affected paths in the paper clock. A lost
    // full trigger interval prevents us claiming coverage of this whole hour.
    if (last !== undefined && e - last >= MINUTE) throw new Error('Missing minute in ' + name);
    first ??= e;
    last = e;
    yield { at: e, received: r, price: p };
  }
  if (first > start + 1000 || last < end - 1000) throw new Error('Partial hour ' + name);
}

function training(model) {
  const index = model.targets.indexOf('remaining_sec');
  const active = model.neighbors.y.map(y => y[index]).filter(x => x > 0).sort((a, b) => a - b);
  const n = active.length;
  return {
    ...prefix('mean_', model.means),
    active_mean: n ? active.reduce((a, b) => a + b, 0) / n : null,
    active_median: n ? (active[Math.floor(n / 2)] + active[Math.floor((n - 1) / 2)]) / 2 : null,
  };
}

function prefix(key, values) {
  return Object.fromEntries(Object.entries(values).map(([name, value]) => [key + name, value]));
}

function flatten(symbol, period, signal, outcome, record, baseline) {
  const { features: [, , local_rms, progress, retreat, last_second], start, price,
    received, decision_at, decision_price } = signal;
  const { type, ...path } = outcome;
  const { keep, predicted, joint, ...result } = record;
  return {
    symbol, period, received, decision_at, decision_price, start, price,
    local_rms, progress, retreat, last_second, hour: Math.floor(record.at / HOUR),
    ...path, ...result, ...baseline, ...prefix('pred_', predicted), pred_joint: joint,
    keep_old_risk: null, ...prefix('keep_', keep),
    net_cost: record.net - 1, net_no_flat: record.bust ? record.net : record.net + 10,
  };
}

// Each session owns a new clock. Do not fill missing marks, repair their order
// or reconstruct forecasts from the saved outcomes.
export function replay(symbol, bundle, marks, windows) {
  const clock = new ReversalClock(), study = new ReversalStudy(symbol, bundle);
  const baselines = { 3: training(bundle[3]), 6: training(bundle[6]) };
  const signals = new Map(), rows = [];
  const audit = { asset: symbol, periods: windows.map(w => w.period), marks: 0, gaps: 0,
    stale: 0, cancellations: {}, decisions: 0, completed: 0 };
  let prev;
  for (const mark of marks) {
    if (prev && (mark.at <= prev.at || mark.received < prev.received)) {
      throw new Error('Duplicate or out-of-order mark');
    }
    audit.marks++;
    if (prev && mark.at - prev.at > 1000) audit.gaps++;
    if (mark.received < mark.at || mark.received - mark.at > 1000) audit.stale++;
    prev = mark;
    for (const event of clock.observe(mark)) {
      const cohort = windows.find(w => event.at >= w.start && event.at + MINUTE < w.end);
      if (!cohort) continue;
      const row = study.consume(event);
      const sec = event.observation;
      if (event.type === 'cancel') {
        audit.cancellations[event.reason] = (audit.cancellations[event.reason] ?? 0) + 1;
        if (sec) signals.delete(sec);
        else signals.clear();
      } else if (event.type === 'decision') {
        if (event.decision_at >= event.decision || !study.pending.has(sec)) {
          throw new Error('Unavailable or noncausal forecast');
        }
        signals.set(sec, event);
        audit.decisions++;
      } else {
        const signal = signals.get(sec);
        if (!row || signal?.at !== row.at || row.decision !== signal.received + sec * 1000 ||
            event.entry_at < row.decision + 2000 || event.close_at < event.entry_at + 17000 ||
            event.close_at >= cohort.end) throw new Error('Invalid settlement');
        rows.push(flatten(symbol, cohort.period, signal, event, row, baselines[sec]));
        signals.delete(sec);
      }
    }
  }
  audit.completed = rows.length;
  audit.unsettled = signals.size;
  return { rows, audit };
}

const FIELDS = [
  'period', 'received', 'decision', 'decision_at', 'decision_price', 'start', 'price',
  'bp', 'sign', 'local_rms', 'progress', 'retreat', 'last_second', 'hour', 'entry_at',
  'eligible_close_at', 'close_at', 'entry', 'exit_mark', 'mark_bp', 'net', 'net_cost',
  'net_no_flat', 'net_fast', 'net_slow', 'net_slip', 'bust', 'early_bust', 'mae_bp',
  'mfe_bp', 'seconds_to_bust', 'remaining_sec', 'censored', 'touch_even',
  'pred_joint', 'keep_joint', 'keep_rank', 'keep_old_risk', 'active_mean', 'active_median',
  ...TARGETS.flatMap(t => ['pred_' + t, 'keep_' + t, 'mean_' + t]),
];

const key = r => [r.symbol, r.at, r.observation].join('/');

// Pinned pandas export has no quoted fields. No saved values flow into rows.
export function compare(rows, csv) {
  if (csv.includes('"')) throw new Error('Unexpected CSV encoding');
  const [header, ...lines] = csv.trimEnd().split(/\r?\n/);
  const names = header.split(',');
  const missing = new Map(rows.map(r => [key(r), r]));
  if (missing.size !== rows.length) throw new Error('Duplicate replay key');
  for (const line of lines) {
    const fields = line.split(',');
    const ref = Object.fromEntries(names.map((n, i) => [n, fields[i]]));
    const id = key(ref), row = missing.get(id);
    if (!row) throw new Error('Missing replay or duplicate reference ' + id);
    for (const field of FIELDS) {
      const v = row[field], expected = ref[field];
      const equal = typeof v === 'number' ? expected !== '' && Math.abs(+expected - v) <= 1e-8
        : typeof v === 'boolean' ? expected === (v ? 'True' : 'False')
        : v === null ? expected === '' : typeof v === 'string' && v === expected;
      if (!equal) throw new Error('Reference mismatch ' + id + ' ' + field);
    }
    missing.delete(id);
  }
  if (missing.size) throw new Error('Unexpected replay rows ' + missing.size);
  return { rows: rows.length, fields: FIELDS.length, tolerance: 1e-8, sha256: sha(csv) };
}

function* files(root, symbol, start, end, digest) {
  for (let t = start; t < end; t += HOUR) yield* shard(root, symbol, t, digest);
}

async function main() {
  const path = { type: 'string' };
  const { values: { archive, model, reference, output, fresh } } = parseArgs({
    options: { archive: path, model: path, reference: path, output: path, fresh: { type: 'boolean' } },
  });
  if (!archive || !model || !reference) {
    throw new Error('Required arguments --archive DIR --model FILE --reference FILE [--output FILE] [--fresh]');
  }
  const begin = performance.now();
  const bytes = readFileSync(model), rows = [], audits = [], digest = createHash('sha256');
  for (const symbol of ASSETS) {
    const bundle = await readBundle(bytes, symbol);
    function run(start, end, windows) {
      const stream = files(archive, symbol, start, end, digest);
      const scored = replay(symbol, bundle, stream, windows);
      rows.push(...scored.rows);
      audits.push(scored.audit);
    }
    run(HISTORICAL[0].start - HOUR, HISTORICAL[1].end, HISTORICAL);
    run(HISTORICAL[1].end, HISTORICAL[1].end + 2 * HOUR, SNAPSHOT);
    if (fresh) run(FRESH.start, FRESH.end, [FRESH]);
  }
  const replayMs = performance.now() - begin;
  const csv = gunzipSync(readFileSync(reference));
  if (sha(csv) !== REFERENCE) throw new Error('Reference study changed');
  const verified = compare(rows.filter(r => r.period !== 'fresh'), csv.toString());
  if (verified.rows !== 6888) throw new Error('Reference population changed');
  rows.sort((a, b) => a.at - b.at || a.symbol.localeCompare(b.symbol) || a.observation - b.observation);
  const compressed = gzipSync(rows.map(r => JSON.stringify(r)).join('\n') + '\n');
  if (output) writeFileSync(output, compressed, { flag: 'wx', mode: 0o600 });
  console.log(JSON.stringify({ verified, model: MODEL_SHA, shards: digest.digest('hex'),
    rows: rows.length, output: sha(compressed), replayMs, peakKiB: process.resourceUsage().maxRSS, audits }));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
