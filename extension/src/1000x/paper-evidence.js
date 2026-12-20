/** Retrospective Classic comparison on completed control trades. Pure and paper only. */
import { adjusted, bustBp, classicNet } from './reversal-clock.js';
import { TIMEFRAMES } from './scalp-auto.js';

// An exploratory minimum for this diagnostic, not a fitted decision threshold.
export const EVIDENCE_WARMUP = 20;
// tradeRecord saves excursions to 0.001 bp. Prices retain their original precision.
const HALF_UNIT = 0.00050001;
const finite = Number.isFinite;
const mean = (sum, n) => n ? sum / n : null;

function clock(value) {
  const ms = typeof value === 'string' ? Date.parse(value) : NaN;
  return finite(ms) && new Date(ms).toISOString() === value ? ms : NaN;
}

function reprice(row, symbol, bot, barrier) {
  // botOutcomes resolves legacy names only where unique in this roster.
  if (row?.mode !== 'paper' || row.page !== '1000x' || row.payout !== '1000x' || row.symbol !== symbol ||
      row.leverage !== bot.payout.leverage || !finite(row.netPct) || row.netPct < -100 ||
      typeof row.bot !== 'string' || !row.bot.trim() || /^Blitz\b/.test(row.bot) ||
      (row.botId != null ? row.botId !== bot.id : row.bot !== bot.name && row.bot !== bot.displayName)) return null;
  const { side, entry, exit, bestBp, worstBp, leverage, timeframeS } = row;
  if (!TIMEFRAMES.includes(timeframeS)) return null;
  const call = clock(row.callAt), open = clock(row.openAt), close = clock(row.closeAt);
  if (!(call > 0 && call <= open && open < close) || (side !== 'long' && side !== 'short') ||
      ![entry, exit, bestBp, worstBp].every(finite) || entry <= 0 || exit <= 0 || bestBp < 0 || worstBp > 0) return null;
  const bp = (side === 'long' ? 1 : -1) * (exit / entry - 1) * 10_000;
  if (!finite(bp) || bp > bestBp + HALF_UNIT || bp < worstBp - HALF_UNIT) return null;

  // Treat a rounded touch of the loss barrier conservatively. A rounded
  // high alone must not create a cap win. If both barriers could have been
  // hit, extrema cannot tell which occurred first. Omit that pair entirely.
  const bust = worstBp - HALF_UNIT <= -barrier;
  const high = Math.max(bp, bestBp - HALF_UNIT);
  const cap = adjusted(high, leverage) === 30;
  if (adjusted(bestBp + HALF_UNIT, leverage) === 30 && (bust || !cap)) return null;
  if (!bust && row.liquidated === true) return null;
  if (!bust && !cap) {
    // A delayed fill cannot legitimize a close requested inside the lock.
    const press = clock(row.closePressAt);
    if (!(press >= open + 15_000 && press <= close)) return null;
  }
  const net = bust ? -100 : classicNet(cap ? high : bp, leverage);
  return finite(net) ? { call, open, close, side, entry, exit, net, timeframeS, original: row.netPct } : null;
}

/** Use the current botOutcomes scope. Never alter its history or the collector. */
export function paperEvidence(rows, { symbol, page, bot }) {
  if (page !== '1000x' || bot.payout.model !== '1000x' || !Number.isInteger(bot.payout.leverage)) return null;
  const barrier = bustBp(bot.payout.leverage);
  if (!(barrier > 0)) return null;
  // Multiple windows can save one signal under different row IDs. Count it
  // once, or discard the group when the fills or results disagree.
  const unique = new Map();
  for (const row of rows) {
    const trade = reprice(row, symbol, bot, barrier);
    if (!trade) continue;
    const key = trade.timeframeS + '/' + trade.call;
    const previous = unique.get(key);
    if (previous === undefined) unique.set(key, trade);
    else if (previous && Object.keys(trade).some(k => previous[k] !== trade[k])) unique.set(key, null);
  }
  const entries = [...unique.values()].filter(Boolean).sort((a, b) => a.call - b.call || a.timeframeS - b.timeframeS);
  const settled = [...entries].sort((a, b) => a.close - b.close);
  const byHorizon = new Map();
  let prior = 0, kept = 0, retained = 0, warmup = 0;
  for (const trade of entries) {
    if (!byHorizon.has(trade.timeframeS)) byHorizon.set(trade.timeframeS, { n: 0, total: 0, best: -Infinity });
    // Consult only results available strictly before the call, even for a
    // delayed entry. Skips still settle in the control and inform later calls.
    while (prior < settled.length && settled[prior].close < trade.call) {
      const { net, timeframeS } = settled[prior++];
      const history = byHorizon.get(timeframeS);
      history.n++;
      history.total += net;
      history.best = Math.max(history.best, net);
    }
    const { n, total, best } = byHorizon.get(trade.timeframeS);
    if (n < EVIDENCE_WARMUP) warmup++;
    else if (total > 0 && total - best > 0) {
      kept++;
      retained += trade.net;
    }
  }
  const n = entries.length;
  const sum = entries.reduce((s, t) => s + t.net, 0);
  const peak = entries.reduce((x, t) => Math.max(x, t.net), -Infinity);
  return {
    n, omitted: rows.length - n, horizons: byHorizon.size, warmup, kept,
    original: mean(entries.reduce((s, t) => s + t.original, 0), n),
    net: mean(sum, n), best: n ? peak : null, withoutBest: n > 1 ? (sum - peak) / (n - 1) : null,
    perTrade: mean(retained, kept), perOpportunity: mean(retained, n), delta: mean(retained - sum, n),
  };
}
