/**
 * Backtest the scalp window's paper strategies on recorded one-second bars (the owner, 2026-11-29: "back test all of
 * the different paper trade strategies against the current data and see if there are any clear losers").
 *
 * It drives the window's own AutoTrader (src/1000x/scalp-auto.js) in Paper mode, bar by bar, with the window's own
 * slope ladder, shapes and Turn read-out, so a backtested trade is the trade the window would have made: the same
 * entries on a new strong call, the same 5 s open, 15 s hold, 5 to 10 s close, the same closing rules, cooldown and
 * swing, and the same 1000x payout with liquidation checked every second. The call at each second comes from the
 * recordings (research/scripts/scalp_1s_export_calls.py).
 *
 * What it cannot do: the crowd is not recorded, so Very strong here is the other four votes (strong call, 5 and 10 s
 * slopes, 30 s shape) without it; prices are the oracle's one-second closes, so a liquidation between two closes is
 * caught at the second close; a trade still open when a recording's stretch ends is dropped, as Paper drops one when it
 * stops.
 *
 * Pure apart from what it is given.
 */

import { AutoTrader, strongSignal } from '../../src/1000x/scalp-auto.js';
import { readSlopes } from '../../src/1000x/scalp-model.js';
import { readShapes } from '../../src/1000x/scalp-shapes.js';
import { turnRead } from '../../src/1000x/very-strong.js';
import { slopeBps, vote } from '../../src/1000x/scalp-indicators.js';

export const STRONG = 0.75, LEAN = 0.375;
// The paper timing the backtest of 2026-11-29 ran with (research/papers/SCALP-PAPER-BACKTEST.md), kept so it reproduces.
export const BACKTEST_TIMING = Object.freeze({ openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10 });
const BUFFER = 301;

/** The window's call from a recorded weighted score. */
export function callOf(score, ready) {
  if (!ready) return { ready: false, direction: 'flat', tier: 'warming', net: 0 };
  const strength = Math.abs(score), direction = score > 0 ? 'up' : score < 0 ? 'down' : 'flat';
  return { ready: true, direction, tier: strength >= STRONG ? 'strong' : strength >= LEAN ? 'lean' : 'mixed', net: score };
}

/** Very strong without the crowd: the strong call with the 5 and 10 s slopes and the 30 s shape all its way. */
export function veryNoCrowd(call, slopes, shapes) {
  if (call.tier !== 'strong' || call.direction === 'flat') return null;
  const s = call.direction === 'up' ? 1 : -1;
  const slope = window => slopes.find(row => row.window === window && row.ready)?.slopeVote;
  const shape = shapes.find(row => row.window === 30)?.direction;
  return slope(5) === s && slope(10) === s && shape === call.direction ? call.direction : null;
}

/**
 * Everything a strategy reads at each second of one recorded stretch, computed once: the bar, the call, the slope
 * ladder, the shapes, Very strong (no crowd) and Turn. Only bars up to each second are used.
 */
export function prepare(stretch) {
  const out = [], buffer = [];
  for (let i = 0; i < stretch.time.length; i++) {
    const bar = { time: stretch.time[i], open: stretch.close[i], high: stretch.high[i], low: stretch.low[i], close: stretch.close[i] };
    buffer.push(bar);
    if (buffer.length > BUFFER) buffer.shift();
    const call = callOf(stretch.score[i], stretch.ready[i]);
    const slopes = readSlopes(buffer), shapes = readShapes(buffer);
    const priorSlopeVote = buffer.length >= 40 ? vote(slopeBps(buffer.slice(0, buffer.length - 10), 30)) : null;
    const turn = turnRead({ call, slopes, shapes, priorSlopeVote });
    out.push({ time: bar.time, close: bar.close, call, slopes: slopes.map(({ window, ready, slopeVote }) => ({ window, ready, slopeVote })),
      very: veryNoCrowd(call, slopes, shapes), turn: turn.direction, shape30: shapes.find(row => row.window === 30)?.direction ?? null });
  }
  return out;
}

/** A small seeded generator, so that every strategy draws the same close delays in the same order. */
export function seeded(seed) {
  let state = seed >>> 0 || 1;
  return () => { state = (Math.imul(state, 1664525) + 1013904223) >>> 0; return state / 2 ** 32; };
}

/** The sides a run may enter: both (null), or one only, the other's entries refused as a busy page would refuse them. */
export const SIDES = Object.freeze([null, 'short', 'long']);

/**
 * Run one strategy over prepared stretches. Returns every closed paper trade's result. `gate(bar, side)`, when given,
 * returns why an entry that way may not open at this bar ('' when it may), as a regime filter does
 * (research/papers/SHORT-ONLY-REGIMES.md). `only` 'short' or 'long'
 * refuses every entry the other way, swings included, through the AutoTrader's own `block`; closing rules and
 * everything else are unchanged (the owner, 2026-11-29: does the short-only pattern hold on the scalp?).
 */
export function runStrategy(stretches, strategy, seed = 7, { only = null, gate = null } = {}) {
  if (!SIDES.includes(only)) throw new Error(`only must be 'short', 'long' or null, not ${only}`);
  const refused = only === 'short' ? 'up' : only === 'long' ? 'down' : null;
  const results = [];
  for (const bars of stretches) {
    const auto = new AutoTrader({ random: seeded(seed) });
    const options = { maxTrades: 1, forever: true, ...strategy.options };
    const started = auto.start({ mode: 'paper', options, call: bars[0]?.call ?? null, nowMs: (bars[0]?.time ?? 0) * 1000, timing: strategy.timing ?? BACKTEST_TIMING, payout: strategy.payout });
    if (!started.ok) throw new Error(`${strategy.name}: ${started.errors.join(' ')}`);
    for (const bar of bars) {
      const nowMs = bar.time * 1000;
      // Each result is taken as it closes: the AutoTrader keeps only its last 200, and a long stretch has more.
      const event = auto.paperStep({ nowMs, price: bar.close });
      if (event === 'closed' || event === 'liquidated') results.push(auto.snapshot().results.at(-1));
      // `gate(bar, side)` may refuse an entry too ('' lets it through): a regime filter reads only this bar and before.
      const signal = strongSignal(bar.call);
      const block = refused && signal === refused ? `${only} only` : gate && signal ? gate(bar, signal === 'up' ? 'long' : 'short') : '';
      auto.onCall({ call: bar.call, nowMs, price: bar.close, slopes: bar.slopes, context: { veryStrong: bar.very, turn: bar.turn }, block });
      if (auto.mode === 'off') break;
    }
    if (auto.mode !== 'off') auto.stop('end of the recording', ((bars.at(-1)?.time ?? 0) + 1) * 1000);
  }
  return results;
}

/** Mean, standard error, win rate and the rest of one strategy's trades. */
export function summarize(results) {
  const net = results.map(r => r.netPct).filter(Number.isFinite), n = net.length;
  const mean = n ? net.reduce((s, v) => s + v, 0) / n : null;
  const sd = n > 1 ? Math.sqrt(net.reduce((s, v) => s + (v - mean) ** 2, 0) / (n - 1)) : null;
  const moves = results.map(r => r.bp).filter(Number.isFinite);
  return {
    trades: n,
    meanNetPct: mean,
    seNetPct: sd !== null ? sd / Math.sqrt(n) : null,
    winRate: n ? net.filter(v => v > 0).length / n : null,
    liquidated: results.filter(r => r.liquidated).length,
    meanMoveBp: moves.length ? moves.reduce((s, v) => s + v, 0) / moves.length : null,
    totalNetPct: n ? net.reduce((s, v) => s + v, 0) : 0,
    meanTookS: n ? results.reduce((s, r) => s + r.tookMs / 1000, 0) / results.length : null,
  };
}

/** The closing-rule sets: every rule alone and the useful pairs, each with and without take what you can get. */
const RULES = Object.freeze({
  reversal: { closeOnReversal: true },
  opposite: { closeOnOpposite: true },
  second: { closeOnSecondOpposite: true },
  'reversal+opposite': { closeOnReversal: true, closeOnOpposite: true },
  'reversal+take5': { closeOnReversal: true, closeOnTake: true, takeSlopeS: 5 },
  'opposite+take5': { closeOnOpposite: true, closeOnTake: true, takeSlopeS: 5 },
  'second+take5': { closeOnSecondOpposite: true, closeOnTake: true, takeSlopeS: 5 },
  'opposite+take10': { closeOnOpposite: true, closeOnTake: true, takeSlopeS: 10 },
});
const SWINGS = Object.freeze({
  off: {}, on: { swing: true }, 'on-very': { swing: true, swingNeed: 'very' }, 'on-slope5': { swing: true, swingSlope: true, swingSlopeS: 5 },
});
export const LEVERAGES = Object.freeze([1000, 500, 100]);
// Which strong calls open a trade: any, a Turn only, or Very strong (without the crowd) only.
export const ENTRIES = Object.freeze(['strong', 'turn', 'very']);

/** Every strategy the window can be set to, from its closing rules, after-hold reading, cooldown, swing and leverage. */
export function strategyGrid() {
  const grid = [];
  for (const entryNeed of ENTRIES) for (const [rule, ruleOptions] of Object.entries(RULES)) {
    const opposing = ruleOptions.closeOnOpposite || ruleOptions.closeOnSecondOpposite;
    for (const afterHold of ['showing', 'fresh']) {
      for (const cooldownS of [0, 60]) {
        // A swing follows only a close on a strong opposite call; with the reversal rule alone it never happens.
        for (const [swing, swingOptions] of Object.entries(opposing ? SWINGS : { off: {} })) {
          for (const leverage of LEVERAGES) {
            grid.push({ name: `enter ${entryNeed} · ${rule} · ${afterHold} · cd${cooldownS} · swing ${swing} · ${leverage}x`, entryNeed, rule, afterHold, cooldownS, swing, leverage,
              options: { ...ruleOptions, afterHold, cooldownS, entryNeed, ...swingOptions }, payout: { model: '1000x', leverage } });
          }
        }
      }
    }
  }
  return grid;
}

const median = values => {
  if (!values.length) return null;
  const s = [...values].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
// A strategy is compared, and can be someone's best, only with this many trades on the side in question.
export const SIDE_MIN_TRADES = 20;

/**
 * The short-only against long-only answer from a `--sides` summary, set by set (research/papers/SHORT-ONLY-SCALP.md):
 * how many strategies did better short-only, the medians, how many were positive with 95% confidence, the best of each,
 * and the set's drift. `verdict` is 'short' or 'long' when that side did better in most strategies on every set, else
 * 'mixed'. Pure: the scalp window shows this, and the helper prints it.
 */
export function sideReport(summary) {
  const sets = [];
  for (const [set, data] of Object.entries(summary?.sets ?? {})) {
    const rows = Object.entries(data.results ?? {}).filter(([, r]) => r?.shortOnly && r?.longOnly);
    if (!rows.length) continue;
    const enough = side => rows.filter(([, r]) => r[side].trades >= SIDE_MIN_TRADES && Number.isFinite(r[side].meanNetPct));
    const both = rows.filter(([, r]) => r.shortOnly.trades >= SIDE_MIN_TRADES && r.longOnly.trades >= SIDE_MIN_TRADES
      && Number.isFinite(r.shortOnly.meanNetPct) && Number.isFinite(r.longOnly.meanNetPct));
    const positive = side => enough(side).filter(([, r]) => Number.isFinite(r[side].seNetPct) && r[side].meanNetPct - 1.96 * r[side].seNetPct > 0).length;
    const best = side => {
      const top = enough(side).sort((a, b) => b[1][side].meanNetPct - a[1][side].meanNetPct)[0];
      return top ? { strategy: top[0], meanNetPct: top[1][side].meanNetPct, seNetPct: top[1][side].seNetPct, trades: top[1][side].trades } : null;
    };
    const shortBeatsLong = both.filter(([, r]) => r.shortOnly.meanNetPct > r.longOnly.meanNetPct).length;
    sets.push({
      set, coinHours: Number.isFinite(data.seconds) ? data.seconds / 3600 : null, driftBp: Number.isFinite(data.driftBp) ? data.driftBp : null,
      compared: both.length, shortBeatsLong,
      medianShortOnly: median(both.map(([, r]) => r.shortOnly.meanNetPct)), medianLongOnly: median(both.map(([, r]) => r.longOnly.meanNetPct)),
      positiveShortOnly: positive('shortOnly'), positiveLongOnly: positive('longOnly'),
      bestShortOnly: best('shortOnly'), bestLongOnly: best('longOnly'),
    });
  }
  const leans = sets.filter(s => s.compared > 0).map(s => (s.shortBeatsLong * 2 > s.compared ? 'short' : s.shortBeatsLong * 2 < s.compared ? 'long' : 'tie'));
  const verdict = leans.length && leans.every(l => l === 'short') ? 'short' : leans.length && leans.every(l => l === 'long') ? 'long' : 'mixed';
  return { strategies: summary?.strategies ?? null, sets, verdict, anyShortOnlyPositive: sets.some(s => s.positiveShortOnly > 0) };
}

/**
 * The market a trade was called in, from the 1 h and 1 d slopes at its call second (each an OLS slope of log price
 * over the window ending at that second: nothing later). 'unknown' while a window is not yet full.
 */
export function regimeOf(slope1h, slope1d) {
  if (!Number.isFinite(slope1h) || !Number.isFinite(slope1d)) return 'unknown';
  if (slope1h < 0 && slope1d < 0) return 'both down';
  if (slope1h > 0 && slope1d > 0) return 'both up';
  return 'mixed';
}

/** Running mean with a standard error clustered on `cluster` (trades the same coin-day are not independent). */
export class ClusteredMean {
  #n = 0; #sum = 0; #clusters = new Map();
  add(value, cluster) {
    if (!Number.isFinite(value)) return;
    this.#n += 1; this.#sum += value;
    const c = this.#clusters.get(cluster) ?? { n: 0, sum: 0 };
    c.n += 1; c.sum += value; this.#clusters.set(cluster, c);
  }
  get result() {
    const n = this.#n, mean = n ? this.#sum / n : null, k = this.#clusters.size;
    if (!n) return { trades: 0, clusters: 0, mean: null, se: null };
    // Liang-Zeger: the residual sum of each cluster, squared, with the small-sample factor k / (k - 1).
    let ss = 0;
    for (const c of this.#clusters.values()) ss += (c.sum - c.n * mean) ** 2;
    const se = k > 1 ? Math.sqrt(ss * k / (k - 1)) / n : null;
    return { trades: n, clusters: k, mean, se };
  }
}

export const REGIME_MIN_TRADES = 30;

/**
 * The answer from a scalp-regimes summary: per variant (shortOnly, longOnly, shortInDown, longInUp) and market, the
 * strategies with at least REGIME_MIN_TRADES trades there, the median of their mean net % per trade, and how many were
 * positive or negative with 95% confidence (clustered error); and per market, how many strategies did better short-only
 * than long-only. Pure.
 */
export function regimeReport(summary, markets = ['all', 'both down', 'both up', 'mixed', '1h down', '1h up', '1d down', '1d up']) {
  const rows = Object.values(summary?.results ?? {});
  const cell = (r, variant, market) => r?.[variant]?.[market]?.net ?? null;
  const enough = c => c && c.trades >= REGIME_MIN_TRADES && Number.isFinite(c.mean);
  const variants = {};
  for (const variant of ['shortOnly', 'longOnly', 'shortInDown', 'longInUp']) {
    variants[variant] = {};
    for (const market of markets) {
      const cells = rows.map(r => cell(r, variant, market)).filter(enough);
      const sure = sign => cells.filter(c => Number.isFinite(c.se) && sign * c.mean - 1.96 * c.se > 0).length;
      variants[variant][market] = { strategies: cells.length, trades: cells.reduce((s, c) => s + c.trades, 0),
        medianNetPct: median(cells.map(c => c.mean)), surePositive: sure(1), sureNegative: sure(-1) };
    }
  }
  const shortVsLong = {};
  for (const market of markets) {
    const pairs = rows.map(r => [cell(r, 'shortOnly', market), cell(r, 'longOnly', market)]).filter(([s, l]) => enough(s) && enough(l));
    shortVsLong[market] = { strategies: pairs.length, shortBetter: pairs.filter(([s, l]) => s.mean > l.mean).length,
      medianGap: median(pairs.map(([s, l]) => s.mean - l.mean)) };
  }
  return { strategies: rows.length, seconds: summary?.seconds ?? null, drift30sBp: summary?.drift30sBp ?? null, variants, shortVsLong };
}
