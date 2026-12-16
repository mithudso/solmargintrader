/**
 * Rebuild with node tools/scalp-agent-evidence.mjs from the extension directory.
 * Both captures already influenced strategy selection. No result of this replay
 * can certify an untouched holdout or enable a funded entry.
 */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { pathToFileURL } from 'node:url';
import { AutoTrader, AUTO_DEFAULTS, PAPER_TIMING, LEVERAGES_1000X } from '../src/1000x/scalp-auto.js';
import { AGENT_PAYOUT, AGENT_BUST_BP } from '../src/1000x/agent-terms.js';
import { paperFilter } from '../src/1000x/agent-filter.js';
import { SecondBars } from '../src/1000x/scalp-indicators.js';
import { quoteFresh } from '../src/1000x/exit-guard.js';
import { readSlopes } from '../src/1000x/scalp-model.js';
import {
  CALL_HORIZON, DEFAULT_ASSIGNMENTS, ExperimentBook, PROMOTION, findPromotions, readSlots, weightedCall,
} from '../src/1000x/scalp-experiments.js';
import { seeded, strategyGrid, summarize } from './lib/scalp-backtest.mjs';

const files = ['ticks-live.jsonl.gz', 'ticks-live-20261128.jsonl.gz'];
const markets = ['BTC', 'ETH', 'HYPE', 'SOL', 'ZEC'];
const source = 'research/json/scalp-1s-backtest-20261129/summary.json';
const stake = 10, bankroll = 1000;
// Research screens only. The sample requirement follows the compendium's
// request for a few hundred trades. Neither value sets the owner's risk limits.
const minTrades = 300, maxDrawdownPct = 10;
const round = v => v === null ? null : Number(v.toFixed(4));

/** Closed trades in arrival order, fixed stake, drawdown from the running equity peak. */
export function scoreReplay(results) {
  let peak = bankroll, balance = bankroll, drawdown = 0, previous = -Infinity;
  for (const { netPct, atMs } of results) {
    assert(Number.isFinite(netPct) && netPct >= -100 && Number.isSafeInteger(atMs) && atMs > previous);
    assert(balance >= stake, 'Insufficient paper balance for next entry');
    previous = atMs;
    balance += stake * netPct / 100;
    peak = Math.max(peak, balance);
    drawdown = Math.max(drawdown, 100 * (1 - balance / peak));
  }
  const { trades, meanNetPct, seNetPct, liquidated } = summarize(results);
  return { trades, meanNetPct: round(meanNetPct), seNetPct: round(seNetPct), liquidated,
    netUsd: round(balance - bankroll), maxDrawdownPct: round(drawdown) };
}

function paperRun(name, nowMs) {
  const agentTerms = name !== 'legacy';
  const auto = new AutoTrader({ random: seeded(7), agentTerms });
  const payout = agentTerms ? AGENT_PAYOUT : { model: '1000x', leverage: AUTO_DEFAULTS.leverage };
  const start = auto.start({ mode: 'paper', nowMs, call: null, payout, timing: PAPER_TIMING,
    options: { ...AUTO_DEFAULTS, swing: name !== 'candidate' && AUTO_DEFAULTS.swing, maxTrades: 1, forever: true } });
  assert(start.ok, start.errors.join(' '));
  return { name, auto, results: [] };
}

/** A fresh window per capture. Prevent future bars, stale fills or invented crowd votes. */
function replay(ticks) {
  const runs = ['current', 'legacy', 'candidate'].map(name => paperRun(name, ticks[0].r));
  const book = new ExperimentBook(), seconds = new SecondBars(), locks = {};
  const assignments = { ...DEFAULT_ASSIGNMENTS };
  let last = -Infinity, exchange = -Infinity;
  for (const { e: exchangeMs, r: nowMs, p: price } of ticks) {
    const quote = { price, exchangeMs, receivedMs: nowMs };
    assert(quoteFresh(quote, nowMs) && exchangeMs >= exchange && nowMs >= last, 'Bad quote sequence');
    last = nowMs;
    exchange = exchangeMs;
    // Fill at the first recorded receipt on or after each due time.
    for (const { auto, results } of runs) {
      const event = auto.paperStep({ nowMs, price });
      assert.notEqual(event, 'failed');
      if (event === 'closed' || event === 'liquidated') results.push(auto.snapshot().results.at(-1));
    }
    const count = seconds.push(quote);
    if (!count) continue;
    assert.equal(count, 1, 'Discontinuous recording');
    const bars = seconds.bars, nowS = bars.at(-1).time, readings = book.observe(bars);
    if (nowS % PROMOTION.everyS === 0) {
      for (const { slot, to } of findPromotions({ assignments, book, locks, nowS })) {
        assignments[slot] = to;
        locks[slot] = nowS;
      }
    }
    const tiles = readSlots(assignments, readings, bars.length);
    const call = weightedCall(tiles, book);
    const direction = horizon => weightedCall(tiles, book, { horizon, measured: null }).direction;
    const slopes = readSlopes(bars);
    const filter = paperFilter(call, { 5: direction(5), 15: direction(15) }, slopes);
    for (const { name, auto } of runs) {
      const block = name === 'candidate' ? filter : '';
      auto.onCall({ call, slopes, nowMs, price, context: { veryStrong: null }, block });
    }
  }
  return Object.fromEntries(runs.map(({ name, auto, results }) =>
    [name, { results, unfinished: auto.stop('end of capture', last) }]));
}

function report(runs) {
  const score = scoreReplay(runs.flatMap(run => run.results));
  const reasons = ['No untouched holdout'];
  if (score.trades < minTrades) reasons.push('too few trades');
  if (score.netUsd <= 0) reasons.push('did not beat flat');
  if (score.maxDrawdownPct > maxDrawdownPct) reasons.push('excess drawdown');
  return { eligible: false, reason: reasons.join(' · '), ...score,
    sessions: runs.map(({ results, unfinished }) => ({ ...scoreReplay(results), unfinished })) };
}

function build() {
  const sha256 = {};
  function load(path) {
    const bytes = readFileSync(new URL('../../' + path, import.meta.url));
    sha256[path] = createHash('sha256').update(bytes).digest('hex');
    return bytes;
  }
  const { sets } = JSON.parse(load(source));
  const grid = strategyGrid(), names = ['base_first_60pct', 'base_after_60pct', ...files];
  assert.deepEqual(Object.keys(sets), names);
  const positiveAll = grid.filter(({ name }) => names.map(key => {
    const row = sets[key].results[name];
    assert(row.trades > 0 && Number.isFinite(row.meanNetPct));
    return row.meanNetPct;
  }).every(mean => mean > 0)).length;
  const recordings = files.map(file => {
    const raw = gunzipSync(load('research/json/scalp-1s-20261127/' + file)).toString().trim();
    const ticks = raw.split('\n').map(line => JSON.parse(line));
    assert.deepEqual([...new Set(ticks.map(tick => tick.a))].sort(), markets);
    return ticks;
  });
  const dates = recordings.map(rows => new Date(rows[0].r).toISOString());
  assert.equal(AUTO_DEFAULTS.leverage, AGENT_PAYOUT.leverage);
  const study = { source, dates, sha256, gridTerms: 'legacy 0.2 bp close', strategies: grid.length,
    replayTerms: AGENT_PAYOUT, bustBp: AGENT_BUST_BP,
    tradable: grid.filter(row => LEVERAGES_1000X.includes(row.leverage)).length, positiveAll,
    leverage: AUTO_DEFAULTS.leverage, horizonS: CALL_HORIZON, timing: PAPER_TIMING,
    minTrades, maxDrawdownPct, collateralUsd: stake, bankrollUsd: bankroll,
    flat: { netUsd: 0, maxDrawdownPct: 0 }, untouched: false };
  const evidence = {};
  for (const market of markets) {
    const runs = recordings.map(rows => replay(rows.filter(tick => tick.a === market)));
    evidence[market] = { ...report(runs.map(row => row.current)),
      legacy: scoreReplay(runs.flatMap(row => row.legacy.results)),
      candidate: report(runs.map(row => row.candidate)) };
  }
  return '// Generated by extension/tools/scalp-agent-evidence.mjs. Both recordings were previously seen.\n'
    + '// Published terms scenario and legacy comparison at tick receipt times. Crowd unavailable, so swings requiring it cannot fire.\n'
    + '// Candidate disables swings and applies the scalper paperFilter to new entries only.\n'
    + '// Drawdown uses closed trades only. Unfinished entries or positions are excluded and identified.\n'
    + `export const AGENT_STUDY = Object.freeze(${JSON.stringify(study, null, 2)});\n`
    + `export const AGENT_EVIDENCE = Object.freeze(${JSON.stringify(evidence, null, 2)});\n`;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const output = new URL('../src/1000x/agent-evidence.js', import.meta.url);
  const generated = build();
  if (process.argv.includes('--check')) assert.equal(generated, readFileSync(output, 'utf8'));
  else writeFileSync(output, generated);
}
