/**
 * Offline Jupiter Classic 1,000× study. Each row is one detected turn,
 * independent of whether an uninterrupted outcome path exists. No orders.
 * Times are UTC milliseconds and net is percent of one independent stake.
 */
import { createHash } from 'node:crypto';
import { createWriteStream, existsSync, readFileSync } from 'node:fs';
import { link, mkdtemp, rm } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { createGzip, gunzipSync } from 'node:zlib';

import { LIVE_ORACLE } from '../../extension/src/1000x/oracle-live-model.js';
import { adjusted, bustBp, classicNet } from '../../extension/src/1000x/reversal-clock.js';
import { PriceSwings, SWING_STEPS } from '../../extension/src/1000x/swings.js';

const SYMBOLS = ['BTC', 'ETH', 'SOL', 'ZEC'];
const GAP = LIVE_ORACLE.graceMs, CLEARANCE = 75_000, HOUR = 3_600_000;
const DELAY = 2_000, LOCK = 15_000, TIMEOUT = 60_000;
const EMPTY = Object.freeze({ follow: null, fade: null, opposite: null, fadeOpposite: null,
  slip: null, fast: null, slow: null, perfect: null, close5: null, close10: null, halfLeverage: null });

function firstMark(marks, deadline) {
  let lo = 0, hi = marks.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (marks[mid].at < deadline) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

function simulate(marks, side, decision, {
  delay = DELAY, exitDelay = delay, leverage = 1000, slipBp = 0, turns, index,
} = {}) {
  // The first exchange mark after submission + delay can never have been
  // in hand at submission. A receipt-only search could fill a stale quote.
  const first = firstMark(marks, decision + delay), open = marks[first];
  if (!open) return null;
  let request = open.at + LOCK, reason = 'fixed';
  if (turns) {
    const deadline = open.at + TIMEOUT;
    request = deadline;
    reason = 'timeout';
    for (let i = index + 1; i < turns.length; i++) {
      const turn = turns[i];
      if (turn.receivedAt > deadline) break;
      if (turn.receivedAt < open.at || turn.kind === turns[index].kind) continue;
      // Latch the first contrary signal even if price turns back in the lock.
      request = Math.max(open.at + LOCK, turn.receivedAt);
      reason = 'opposite';
      break;
    }
  }
  const last = firstMark(marks, request + exitDelay);
  if (last === marks.length) return null;
  const slip = side * slipBp / 10_000, entry = open.price * (1 + slip);
  if (!Number.isFinite(entry) || entry <= 0) return null;
  for (let i = first; i <= last; i++) {
    const q = marks[i], price = i === last ? q.price * (1 - slip) : q.price;
    const markBp = side * (price / entry - 1) * 10_000;
    if (!Number.isFinite(markBp)) return null;
    const bust = markBp <= -bustBp(leverage) + 1e-9, cap = adjusted(markBp, leverage) >= 30;
    if (bust || cap || i === last) {
      return { net: classicNet(markBp, leverage), bust: Number(bust), entryMs: open.at, endMs: q.received,
        markBp, reason: bust ? 'bust' : cap ? 'cap' : reason };
    }
  }
  return null;
}

function matched(marks, turns, index) {
  const { kind, receivedAt, at } = turns[index];
  // Apply one clearance requirement even to early liquidations. Never
  // select by whether a particular strategy finished before an outage.
  if (marks.at(-1).received < receivedAt + CLEARANCE) return EMPTY;
  const side = kind === 'low' ? 1 : -1;
  const outcomes = {
    follow: simulate(marks, side, receivedAt),
    fade: simulate(marks, -side, receivedAt),
    opposite: simulate(marks, side, receivedAt, { turns, index }),
    fadeOpposite: simulate(marks, -side, receivedAt, { turns, index }),
    slip: simulate(marks, side, receivedAt, { slipBp: 0.5 }),
    fast: simulate(marks, side, receivedAt, { delay: 1_000 }),
    slow: simulate(marks, side, receivedAt, { delay: 5_000 }),
    // Exploratory comparisons fit entirely inside the original 75s clearance.
    close5: simulate(marks, side, receivedAt, { exitDelay: 5_000 }),
    close10: simulate(marks, side, receivedAt, { exitDelay: 10_000 }),
    halfLeverage: simulate(marks, side, receivedAt, { leverage: 500 }),
    // Noncausal diagnostic only. Assumes the eventual extreme is known at publication.
    perfect: simulate(marks, side, at),
  };
  return Object.values(outcomes).every(Boolean) ? outcomes : EMPTY;
}

function* segment(symbol, marks) {
  if (marks.length < 2) return;
  // The archive carries asset, price and clocks only. This stable synthetic
  // identity satisfies the detector's session fence. It is no attestation
  // about the original market address, feed ID or sampling interval.
  const sourceIdentity = { symbol, stream: 'fixed_rate@200ms', kind: 'oracle-ohlc',
    feedId: SYMBOLS.indexOf(symbol) + 1, marketAddress: 'A'.repeat(32) };
  const turns = [];
  const detectors = SWING_STEPS.map(bp => ({ bp, model: new PriceSwings(symbol, bp), history: [] }));
  for (const { at: exchangeMs, received: receivedMs, price } of marks) {
    const quote = { exchangeMs, receivedMs, price };
    const snapshot = { symbol, streamStatus: 'live', sourceIdentity, quote };
    for (const { bp, model, history } of detectors) {
      model.observe(snapshot, receivedMs);
      const [pivot, previous] = model.read(receivedMs).history;
      if (pivot?.confirmedAt !== exchangeMs) continue;
      const row = { symbol, bp, ...pivot, priorComparison: previous?.comparison ?? null };
      turns.push({ history, index: history.length });
      history.push(row);
    }
  }
  for (const { history, index } of turns) {
    yield { ...history[index], ...matched(marks, history, index) };
  }
}

function valid(q) {
  return q && Number.isFinite(q.price) && q.price > 0 && Number.isSafeInteger(q.at) && q.at >= 0
    && Number.isSafeInteger(q.received) && q.received >= q.at && q.received <= 8.64e15
    && q.received - q.at <= GAP;
}

export function* replay(symbol, marks, audit = {}) {
  if (!SYMBOLS.includes(symbol)) throw new Error('Unsupported archive symbol');
  Object.assign(audit, { marks: 0, invalid: 0, outOfOrder: 0, gaps: 0, turns: 0, matched: 0 });
  let previous, block = [];
  function* flush() {
    for (const row of segment(symbol, block)) {
      audit.turns++;
      if (row.follow) audit.matched++;
      yield row;
    }
    block = [];
  }
  for (const q of marks) {
    audit.marks++;
    if (!valid(q)) {
      audit.invalid++;
      yield* flush();
      continue;
    }
    // Preserve the high-water mark across a reset to avoid replaying an
    // older prefix. Distinct publications can share a receipt millisecond.
    if (previous && (q.at <= previous.at || q.received < previous.received)) {
      audit.outOfOrder++;
      yield* flush();
      continue;
    }
    if (previous && (q.at - previous.at > GAP || q.received - previous.received > GAP)) {
      audit.gaps++;
      yield* flush();
    }
    previous = q;
    block.push(q);
  }
  yield* flush();
}

// File boundaries follow receipts. Filter on both clocks and freeze at the
// first complete record past the fence. Appends after it cannot affect the
// scores or the digest. Partial final lines never count as complete records.
export function* archiveMarks(root, symbol, start, end, inputs) {
  for (let hour = Math.floor(start / HOUR) * HOUR; hour < end; hour += HOUR) {
    const iso = new Date(hour).toISOString();
    const name = join(symbol, 'oracle', iso.slice(0, 10),
      symbol + '-oracle-' + iso.slice(0, 13).replaceAll('-', '') + '.jsonl');
    const file = join(root, name), sealed = existsSync(file + '.gz');
    if (!sealed && hour + HOUR <= end) throw new Error('Missing sealed shard ' + name);
    const bytes = sealed ? gunzipSync(readFileSync(file + '.gz')) : readFileSync(file);
    const lines = bytes.toString().split('\n'), tail = lines.pop();
    if (sealed && tail) throw new Error('Truncated sealed shard ' + name);
    const digest = createHash('sha256');
    let fenced = false, count = 0;
    for (const line of lines) {
      const { a, e, r, p } = JSON.parse(line);
      if (a !== symbol || !Number.isSafeInteger(r) || r < hour || r >= hour + HOUR)
        throw new Error('Wrong symbol or receipt shard ' + name);
      if (r >= end) {
        fenced = true;
        break;
      }
      if (r < start) continue;
      if (e < start && Number.isSafeInteger(e) && r - e <= GAP && !count) continue;
      digest.update(line).update('\n');
      count++;
      yield e < start ? null : { at: e, received: r, price: p };
    }
    if (!sealed && !fenced) throw new Error('Open shard has not reached cutoff ' + name);
    if (!count) throw new Error('Empty archive window in ' + name);
    inputs.push({ name: name + (sealed ? '.gz' : ''), count, sha256: digest.digest('hex') });
  }
}

function parseUTC(input) {
  const match = /^(\d{4}-\d\d-\d\dT\d\d:\d\d)(:\d\d)?(\.\d{3})?Z$/.exec(input);
  const value = Date.parse(input);
  if (!match || !Number.isFinite(value) ||
      new Date(value).toISOString() !== match[1] + (match[2] || ':00') + (match[3] || '.000') + 'Z')
    throw new Error('Expected valid UTC ISO timestamp');
  return value;
}

export async function run({ archive, start, end, output }) {
  const startMs = parseUTC(start), endMs = parseUTC(end);
  if (!archive || !output || startMs >= endMs || endMs > Date.now())
    throw new Error('Require --archive --start --end --output and a closed UTC interval');
  const inputs = [], counts = {}, digest = createHash('sha256');
  function* lines() {
    for (const symbol of SYMBOLS) {
      counts[symbol] = {};
      const ticks = archiveMarks(archive, symbol, startMs, endMs, inputs);
      for (const row of replay(symbol, ticks, counts[symbol])) {
        const line = JSON.stringify(row) + '\n';
        digest.update(line);
        yield line;
      }
    }
  }
  // Publish in one exclusive step. A bad late shard cannot leave a partial
  // file at the requested path, even when earlier rows were already scored.
  const temp = await mkdtemp(join(dirname(output), '.swing-ticks-'));
  const staged = join(temp, 'rows.jsonl.gz');
  try {
    await pipeline(Readable.from(lines()), createGzip(),
      createWriteStream(staged, { flags: 'wx', mode: 0o600 }));
    await link(staged, output);
  } finally {
    await rm(temp, { recursive: true, force: true });
  }
  return { schema: 1, startMs, endMs, counts, inputs, inputHashScope: 'included JSONL bytes',
    rowsSha256: digest.digest('hex'), thresholdsBp: SWING_STEPS, clearanceMs: CLEARANCE,
    delayMs: DELAY, lockMs: LOCK, timeoutMs: TIMEOUT, maxGapMs: GAP, leverage: 1_000,
    sourceIdentity: 'synthetic per asset', diagnosticOnly: ['perfect'], netUnit: 'percent of stake',
    exploratory: ['close5', 'close10', 'halfLeverage'] };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const options = Object.fromEntries(['archive', 'start', 'end', 'output'].map(name => [name, { type: 'string' }]));
  const { values } = parseArgs({ options });
  console.log(JSON.stringify(await run(values)));
}
