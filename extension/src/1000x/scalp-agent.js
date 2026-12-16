// New entries are paper experiments. Neither this module nor Astra has an order transport.
import { paperFilter } from './agent-filter.js';
import { quoteFresh, GUARD_LIMITS } from './exit-guard.js';
import { AutoTrader, AUTO_DEFAULTS, PAPER_TIMING } from './scalp-auto.js';
import { AGENT_PAYOUT, AGENT_BUST_BP } from './agent-terms.js';
import { AGENT_EVIDENCE, AGENT_STUDY } from './agent-evidence.js';

const sign = direction => direction === 'up' ? 1 : direction === 'down' ? -1 : 0;
const num = x => Number.isFinite(x) ? x : null;
export const agentPrice = (feed, market, now) => feed?.symbol === market && feed.streamStatus === 'live'
  && quoteFresh(feed.quote, now) ? feed.quote.price : null;

export function evaluateAgent({ feed, market, now, view, bar, timeframe, inverse, pageOk, occupied }) {
  const price = agentPrice(feed, market, now);
  const expiry = price === null ? 0 : Math.min(feed.quote.exchangeMs, feed.quote.receivedMs) + GUARD_LIMITS.quoteMaxAgeMs;
  const prior = AGENT_EVIDENCE[market];
  const sample = prior?.candidate;
  const reason = price === null ? 'No fresh matching oracle quote'
    : !pageOk ? 'Check the matching Jupiter Classic tab'
    : occupied ? 'Position or entry pending'
    : !prior ? 'No matching market study'
    : timeframe !== 30 || inverse ? 'Select 30s with inverse votes off'
    : !view?.call?.ready || view.timeframe !== timeframe || view.call.inverse !== inverse ? 'Warming up'
    : !bar || bar.filled || !(now >= bar.time * 1000 && now - bar.time * 1000 < 3000) ? 'Waiting for a fresh bar'
    : paperFilter(view.call, view.forecasts, view.slopes);
  // Re-used samples cannot promote a strategy, even if the gross forecast looks attractive.
  const side = reason ? 'WAIT' : view.call.direction === 'up' ? 'LONG' : 'SHORT';
  return { reason, side, expiry, price, prior, sample };
}

export function evidenceText({ sample, prior }) {
  const row = sample ?? prior;
  const history = row?.trades ? (sample ? 'Candidate' : 'Default') + ' replay · ' + row.trades + ' trades · '
    + row.meanNetPct.toFixed(2) + '% mean net · ' + row.maxDrawdownPct.toFixed(2) + '% drawdown'
    : 'No matching replay';
  return history + ' · No untouched holdout · ' + AGENT_STUDY.positiveAll + '/' + AGENT_STUDY.strategies + ' passed the earlier study';
}

export function startAgent(engine, call, nowMs) {
  return engine.start({ mode: 'paper', options: { ...AUTO_DEFAULTS, swing: false, maxTrades: AGENT_STUDY.minTrades },
    payout: AGENT_PAYOUT, timing: PAPER_TIMING, call, nowMs });
}
export function paperAgent() { return new AutoTrader({ agentTerms: true }); }

// Project fields individually. Never forward a raw tab, storage, wallet, log, position or bot object.
export function advisorySnapshot({ market, now, feed, bar, timeframe, inverse, view, context, decision, fills,
  positions, totals, bots, stats, histories }) {
  const prior = decision.sample ?? decision.prior;
  const count = bots.reduce((sum, row) => sum + row.tally.trades, 0);
  const metrics = {
    price: decision.price, quoteAgeMs: now - feed.quote.exchangeMs, barAgeMs: now - bar?.time * 1000,
    timeframeS: timeframe, inverseVotes: Number(inverse), score: view?.call?.ready ? view.call.score : null,
    sigmaBps: view?.sigma, veryStrong: sign(context.veryStrong), turn: sign(context.turn),
    crowdLong: context.crowdLong, crowdShort: context.crowdShort, crowd500: context.crowd500, crowd1000: context.crowd1000,
    positionCount: positions, entryBlocked: 1, eligible: 0, agentSide: 0,
    leverage: AGENT_PAYOUT.leverage, bustBps: AGENT_BUST_BP, openDelayS: PAPER_TIMING.openS, holdS: PAPER_TIMING.holdS,
    closeMinS: PAPER_TIMING.closeMinS, closeMaxS: PAPER_TIMING.closeMaxS, fillMedianS: fills?.medianBlockS, fills: fills?.n ?? 0,
    priorTrades: prior?.trades, priorNetPct: prior?.meanNetPct, priorDrawdownPct: prior?.maxDrawdownPct,
    priorLiquidations: prior?.liquidated, sessionTrades: totals.paid, sessionNetPct: totals.paid ? totals.netPct / totals.paid : null,
    botTrades: count, botNetPct: count ? bots.reduce((sum, row) => sum + row.tally.netPct, 0) / count : null,
    sessionHitRate: stats.rate, sessionCalls: stats.n,
  };
  for (const [i, tile] of (view?.tiles ?? []).entries()) {
    metrics['vote' + i] = tile.ready ? tile.vote : null;
    metrics['reading' + i] = tile.ready ? tile.value : null;
    metrics['weight' + i] = view.call.ready ? view.call.weights[i] : null;
  }
  for (const row of view?.slopes ?? []) {
    metrics['slope' + row.window] = row.slope;
    metrics['accel' + row.window] = row.change;
  }
  for (const row of view?.shapes ?? []) {
    metrics['shape' + row.window] = sign(row.direction);
    metrics['range' + row.window] = row.position;
    metrics['efficiency' + row.window] = row.efficiency;
  }
  for (const [horizon, direction] of Object.entries(view?.forecasts ?? {})) metrics['forecast' + horizon] = sign(direction);
  for (const { horizon, history } of histories) metrics['hitRate' + horizon] = history.stats().all.rate;
  return { market, metrics: Object.fromEntries(Object.entries(metrics).map(([key, value]) => [key, num(value)])) };
}

export async function askOpinion(snapshot, send, timeoutMs = 50_000) {
  let timer;
  try {
    const timeout = new Promise(resolve => { timer = setTimeout(() => resolve(null), timeoutMs); });
    const reply = await Promise.race([send({ type: 'askAstra', snapshot }), timeout]);
    if (reply === null) return 'Astra timed out. No order sent.';
    const result = reply?.result;
    if (result?.error === 'Astra timed out after 45 seconds.') return 'Astra timed out. No order sent.';
    if (result?.ok === true && ['UP', 'DOWN', 'MIXED', 'UNKNOWN'].includes(result.bias) && result.side === 'WAIT' && typeof result.reason === 'string' && result.reason.length <= 150) {
      return 'Astra · WAIT · Bias ' + result.bias + ' · ' + result.reason;
    }
  } catch { /* No transport error details in the UI. */ }
  finally { clearTimeout(timer); }
  return 'Astra Max Ultrafast unavailable. Check the native host, Codex sign-in and tier.';
}
