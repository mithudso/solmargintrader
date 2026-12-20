/**
 * Retrospective paperEvidence experiment. The controls are hypothetical trades
 * on the frozen reversal calls, never a recovered history of a Sniper bot.
 * No orders, profiles, browser storage or live controls are read or changed.
 */
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { gunzipSync } from 'node:zlib';

import { EVIDENCE_WARMUP, paperEvidence } from '../../extension/src/1000x/paper-evidence.js';
import { classicNet } from '../../extension/src/1000x/reversal-clock.js';
import { ASSETS } from '../../extension/src/1000x/reversal-study.js';
import { liquidationBps, paperNet } from '../../extension/src/1000x/scalp-auto.js';
import { TRADES_KEPT, tradeRecord } from '../../extension/src/1000x/scalp-trades.js';
import { hourMarks } from './quotes.mjs';

// Hash of the decoded 6,888 verified rows before the additional fresh hour.
const REFERENCE = '150d1360058aba2f6b7858c92af5f3a990aa08626bc414bc9cd1008efafbb297';
const HOUR = 3_600_000;
const page = '1000x', payout = { model: page, leverage: 1000 };
const barrier = liquidationBps(payout);
const bot = sec => ({ id: 'control-' + sec, name: 'Jump control ' + sec, payout });
const check = (rows, symbol, sec) => paperEvidence(rows, { symbol, bot: bot(sec), page });

// A Classic liquidation stops its excursion labels at 7 bp. Auto's legacy
// accounting can survive that move. Replay every observed mark through the
// scheduled exit instead of using a final price or truncated extremes.
export function adapt(call, marks) {
  const { symbol, entry, entry_at: openMs, observation, decision, sign, eligible_close_at: press } = call;
  if (![call.received, call.decision_at, decision, openMs, press, call.close_at].every(Number.isSafeInteger) ||
      ![3, 6].includes(observation) || !ASSETS.includes(symbol) || ![-1, 1].includes(sign) ||
      decision !== call.received + 1000 * observation || call.decision_at >= decision || decision - call.decision_at > 1000 ||
      openMs < decision + 2000 || press !== openMs + 15_000 || call.close_at < press + 2000 ||
      marks[0]?.at !== openMs || marks[0].price !== entry ||
      marks.at(-1).at !== call.close_at || marks.at(-1).price !== call.exit_mark) {
    throw new Error('Unmatched control fills');
  }
  const side = sign > 0 ? 'short' : 'long';
  let last, close, bestBp = 0, worstBp = 0;
  for (const q of marks) {
    if (!Number.isSafeInteger(q.at) || !Number.isSafeInteger(q.received) ||
        q.received < q.at || q.received > q.at + 1000 || !Number.isFinite(q.price) || q.price <= 0 ||
        (last && (q.at <= last.at || q.at - last.at > 1000 || q.received < last.received))) {
      throw new Error('Incomplete control path');
    }
    last = q;
    if (close) continue;
    const bp = -sign * (q.price / entry - 1) * 10_000;
    bestBp = Math.max(bestBp, bp);
    worstBp = Math.min(worstBp, bp);
    if (bp <= -barrier || q.at === call.close_at) close = { bp, at: q.at, price: q.price };
  }
  const result = paperNet({ payout, side, entry, exit: close.price });
  if (!result) throw new Error('Invalid paper payout');
  const owner = bot(observation);
  // The 3 s and 6 s values are observation delays. Each gets a distinct
  // control ID. 15 s is the common simulated holding horizon, never an
  // assertion that a production Sniper actually made a 15 s forecast.
  return tradeRecord({
    paper: true, bot: owner.name, botId: owner.id, side, entry, exit: close.price,
    payout: page, leverage: payout.leverage, netPct: result.percent, liquidated: result.liquidated,
    bp: close.bp, bestBp, worstBp, callMs: decision, openMs, holdUntilMs: press,
    closePressMs: close.at < press ? null : press, atMs: close.at,
  }, { symbol, page, timeframeS: 15 });
}

function controls(archive, symbol, calls, digest) {
  // Process at most two adjacent hours per asset. Calls can cross UTC hours.
  const cache = new Map();
  function get(hour) {
    if (!cache.has(hour)) {
      const iso = new Date(hour * HOUR).toISOString();
      const file = symbol + '-oracle-' + iso.slice(0, 13).replaceAll('-', '') + '.jsonl.gz';
      const bytes = readFileSync(join(archive, symbol, 'oracle', iso.slice(0, 10), file));
      digest.update(file).update(bytes);
      const marks = [...hourMarks(bytes, symbol, hour * HOUR)];
      cache.set(hour, marks);
    }
    return cache.get(hour);
  }
  return calls.map(c => {
    const first = Math.floor(c.entry_at / HOUR), last = Math.floor((c.close_at + 1000) / HOUR);
    for (const key of cache.keys()) if (key < first) cache.delete(key);
    const path = [];
    for (let hour = first; hour <= last; hour++) {
      for (const q of get(hour)) {
        if (q.at > c.close_at) break;
        if (q.at >= c.entry_at) path.push(q);
      }
    }
    const trade = adapt(c, path);
    const score = check([trade], symbol, c.observation);
    if (score.n !== 1 || Math.abs(score.net - c.net) > 1e-8) {
      throw new Error('Classic repricing mismatch on ' + symbol + ' at ' + c.at);
    }
    return trade;
  });
}

// Counterexamples are synthetic. The baseline emulates the former eligibility
// calculation only for valid fixed-fill fixtures where all prior closes precede
// the final call. It does not replay an old extension build.
export function integrity() {
  const scope = { symbol: 'SOL', page, timeframeS: 5 };
  const fixture = (n, bp) => {
    const callMs = Date.UTC(2026, 0, 1) + n * 60_000;
    return tradeRecord({
      paper: true, bot: bot(3).name, botId: bot(3).id, payout: page, leverage: 1000,
      side: 'long', entry: 10000, exit: 10000 + bp, bp, netPct: classicNet(bp),
      callMs, openMs: callMs + 2000, closePressMs: callMs + 17_000, atMs: callMs + 19_000,
      bestBp: Math.max(0, bp), worstBp: Math.min(0, bp),
    }, scope);
  };
  const wins = Array.from({ length: EVIDENCE_WARMUP }, (_, i) => fixture(i, 5));
  const loss = fixture(wins.length, -2);
  const cases = {
    distinct: [...wins, loss],
    duplicate: [...wins.map((_, id) => ({ ...wins[0], id })), loss],
    conflict: [...wins, fixture(0, -2), loss],
    mixed: [...wins, { ...loss, timeframeS: 60 }],
    unknown: [...wins, { ...loss, timeframeS: null }],
    closeAtCall: [...wins.slice(0, -1), { ...wins.at(-1), closeAt: loss.callAt }, loss],
    oneWinner: [...wins.map((_, i) => fixture(i, i ? 0 : 100)), loss],
  };
  return Object.fromEntries(Object.entries(cases).map(([name, fixtureRows]) => {
    const prior = fixtureRows.slice(0, -1).filter(r => r.closeAt < loss.callAt).map(r => r.netPct);
    const total = prior.reduce((a, b) => a + b, 0);
    const pooledWouldAdmitLast = prior.length >= EVIDENCE_WARMUP && total > 0 && total > Math.max(...prior);
    const { n, kept, omitted, warmup } = check(fixtureRows, 'SOL', 3);
    return [name, { pooledWouldAdmitLast, n, kept, omitted, warmup }];
  }));
}

function stress(rows, seconds) {
  const evaluate = input => JSON.stringify(check(input, input[0].symbol, 3));
  const expected = evaluate(rows), reverse = [...rows].reverse();
  const start = performance.now(), samples = [];
  do {
    const begin = performance.now();
    if (evaluate(samples.length % 2 ? reverse : rows) !== expected) throw new Error('Storage order changed results');
    samples.push(performance.now() - begin);
  } while (performance.now() - start < seconds * 1000);
  const elapsedMs = performance.now() - start;
  samples.sort((a, b) => a - b);
  return { rows: rows.length, repeats: samples.length, elapsedMs,
    medianMs: samples[Math.floor(samples.length / 2)], p95Ms: samples[Math.floor(samples.length * 0.95)],
    maxMs: samples.at(-1), peakProcessKiB: process.resourceUsage().maxRSS };
}

// Attribute retained outcomes by period using an independent prefix replay.
// Within one clock and asset the one-minute cooldown prevents overlaps. The
// check below fails if the chronology or the production gate ever diverges.
export function selected(calls, evidence) {
  let previousClose = 0, sum = 0, best = -Infinity;
  const accepted = [];
  for (const [prior, row] of calls.entries()) {
    if (!(previousClose < row.decision && row.decision < row.close_at)) throw new Error('Overlapping controls');
    if (prior >= EVIDENCE_WARMUP && sum > 0 && sum - best > 0) {
      accepted.push({ at: row.at, period: row.period, net: row.net, slip: row.net_slip });
    }
    previousClose = row.close_at;
    best = Math.max(best, row.net);
    sum += row.net;
  }
  const retained = accepted.reduce((a, r) => a + r.net, 0);
  if (accepted.length !== evidence.kept || Math.abs(retained / calls.length - evidence.perOpportunity) > 1e-8) {
    throw new Error('Prefix audit disagrees with the evidence gate');
  }
  return accepted;
}

function main() {
  const file = { type: 'string' };
  const { values: { quotes, archive, output } } = parseArgs({ options: { quotes: file, archive: file, output: file } });
  if (!quotes || !archive) throw new Error('Expected --quotes FILE --archive DIR [--output FILE]');
  const bytes = gunzipSync(readFileSync(quotes));
  if (createHash('sha256').update(bytes).digest('hex') !== REFERENCE) throw new Error('Use verified reference rows');
  const data = bytes.toString().trimEnd().split('\n').map(line => JSON.parse(line));
  const digest = createHash('sha256'), results = [];
  let longest = [];
  const start = performance.now();
  for (const symbol of ASSETS) {
    const calls = data.filter(r => r.symbol === symbol);
    const trades = controls(archive, symbol, calls, digest);
    trades.sort((a, b) => Date.parse(a.closeAt) - Date.parse(b.closeAt) || Date.parse(a.callAt) - Date.parse(b.callAt));
    for (const sec of [3, 6]) {
      const own = trades.filter(t => t.botId === bot(sec).id);
      const recent = trades.slice(-TRADES_KEPT).filter(t => t.botId === bot(sec).id);
      const all = check(own, symbol, sec);
      if (all.n !== own.length) throw new Error('Dropped control calls');
      if (sec === 3 && own.length > longest.length) longest = own;
      results.push({ symbol, observation: sec, all,
        selected: selected(calls.filter(c => c.observation === sec), all), recent: check(recent, symbol, sec),
        autoLiquidations: own.filter(t => t.liquidated).length,
        classicLiquidations: data.filter(r => r.symbol === symbol && r.observation === sec && r.bust).length });
    }
  }
  const audit = {
    scope: 'Hypothetical jump controls with real archived marks and exact paper evidence code. Not bot history.',
    method: 'Each asset and decision clock is independent. Two-second entry, 15-second hold, two-second exit. The 15-second timeframe is a common control partition. No intrabar stop or take instruction.',
    interpretation: 'Original uses the Auto paper payout. Net reprices identical observations using Classic. Per opportunity counts warmup and skips as zero. Recent uses the last 1000 paired-control closes per asset across the two controls.',
    syntheticBaseline: 'The pooled comparison emulates earlier eligibility on the named fixtures, without rerunning a historical build.',
    benchmark: 'Node CPU loop on the longest three-second control, alternating forward and reverse order. No browser, network or live storage timing.',
    reference: REFERENCE, archiveDigest: digest.digest('hex'), replayMs: performance.now() - start,
    controls: results, synthetic: integrity(), load: stress(longest.slice(-TRADES_KEPT), 30),
  };
  if (output) writeFileSync(output, JSON.stringify(audit, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
  console.log(JSON.stringify(audit));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main();
