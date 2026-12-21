import { MARKETS, planPosition } from './model.js';
import { closedIndicators, RULE_BY_ID, SYMBOLS, STEPS } from './portfolio-signals.js';
import { advanceBook, makeBook, makeLeg, NOTIONAL, MAX_OPEN, CAPITAL } from './portfolio-core.js';
import { STUDY } from './portfolio-study.js';

export const PORTFOLIO_ID = 'perps-paper-v1-' + STUDY.sha256.slice(0, 16);
const roster = [true, false].flatMap(auto => STUDY.rows.filter(r => auto ? r.auto : r.bot)
  .map(r => ({ symbol: r.symbol, rule: r.rule, auto })));

// A trial is bound to one explicitly chosen HYPE rule. It never joins the
// frozen Auto roster or shares capital with a comparison leg.
export const HYPE_RULES = Object.freeze(STUDY.rows.filter(r => r.symbol === 'HYPE').map(r => r.rule));

function identity(rule) {
  if (rule === null) return { id: PORTFOLIO_ID, legs: roster };
  if (!HYPE_RULES.includes(rule) || !RULE_BY_ID.has(rule)) throw new Error('Unknown HYPE strategy.');
  return { id: PORTFOLIO_ID + '/HYPE/' + rule, legs: [{ symbol: 'HYPE', rule, auto: true }] };
}

const finiteTime = t => Number.isFinite(t) && t > 0;
const validMoney = obj => Object.values(obj).every(Number.isFinite);

function validLeg(bot, expected) {
  if (!bot || bot.symbol !== expected.symbol || bot.rule !== expected.rule || bot.auto !== expected.auto ||
      typeof bot.status !== 'string' || typeof bot.signal !== 'string' || (bot.mark !== null && !finiteTime(bot.mark)) ||
      !RULE_BY_ID.has(bot.rule) || ![bot.pnl, bot.unrealized, bot.dd, bot.peak, bot.trades, bot.wins,
        bot.carry, bot.fees, bot.boundary, bot.lastPoint].every(Number.isFinite) ||
      !Number.isInteger(bot.spent) || bot.spent < 0 || bot.spent > 3) return false;
  const p = bot.position;
  const { tp, sl } = RULE_BY_ID.get(bot.rule);
  return p === null || (p && p.venue === MARKETS[bot.symbol].venue && [1,-1].includes(p.direction)
    && [p.entry, p.deposit, p.size, p.units, p.openedAt, p.time].every(finiteTime)
    && p.stop === (sl ? p.entry * (1 - p.direction * sl / 100) : null)
    && p.take === (tp ? p.entry * (1 + p.direction * tp / 100) : null)
    && p.market?.venue === p.venue && p.slippageBps === 2 && p.networkUsd === 0.01
    && [p.openCost, p.feeBps, p.market.maintenanceBps, p.collateral].every(finiteTime)
    && p.time === bot.lastPoint && p.openedAt <= p.time && p.size <= NOTIONAL + 1e-6
    && Math.abs(p.size - 10 * p.deposit) < 1e-6 && Number.isFinite(p.carry));
}

function verify(state, rule) {
  const { id, legs } = identity(rule);
  if (state?.version !== 1 || state.id !== id || typeof state.running !== 'boolean'
      || typeof state.halted !== 'boolean' || !Number.isSafeInteger(state.epoch) || state.epoch < 1
      || !finiteTime(state.started) || state.started > 8640000000000
      || !Number.isFinite(state.lastTick) || state.lastTick > 8640000000000 || (state.lastTick !== 0 && state.lastTick < state.started)
      || !Array.isArray(state.recent) || state.recent.length > 250
      || (rule !== null && state.recent.some(row => row?.symbol !== 'HYPE' || row.rule !== rule || row.auto !== true))
      || !Array.isArray(state.bots) || state.bots.length !== legs.length || !legs.every((leg, i) => validLeg(state.bots[i], leg))
      || !state.auto || !validMoney(state.auto) || ![state.auto.equity, state.auto.dd, state.auto.marked,
        state.auto.peak, state.auto.fees, state.auto.carry, state.auto.trades, state.auto.wins].every(Number.isFinite)
      || state.bots.filter(b => b.auto && b.position).length > MAX_OPEN
      || Math.abs(state.bots.filter(b => b.auto).reduce((sum,b) => sum + b.pnl, CAPITAL) - state.auto.equity) > 1e-5) {
    throw new Error('Invalid portfolio checkpoint. No paper changes applied.');
  }
}

export function createPortfolio(now, rule = null) {
  if (!finiteTime(now)) throw new Error('Invalid start time');
  const { id, legs } = identity(rule);
  const book = makeBook(legs.map(r => makeLeg(r.symbol, r.rule, r.auto)));
  return { ...book, version: 1, id, epoch: 1, running: true, started: now, lastTick: 0 };
}

export function portfolioActive(state, rule = null) {
  if (!state) return false;
  verify(state, rule);
  // The original book also contains comparisons that continue after a halt.
  return (state.running && (rule === null || !state.halted)) || state.bots.some(bot => bot.position);
}

export function setPortfolioRunning(state, running, now, rule = null) {
  verify(state, rule);
  if (rule !== null && running && state.halted) throw new Error('This HYPE trial reached its drawdown halt.');
  if (typeof running !== 'boolean' || state.running === running || !finiteTime(now)
      || now < Math.max(state.started, state.lastTick)) throw new Error('Invalid paper control or clock.');
  const next = structuredClone(state);
  next.running = running;
  next.epoch++;
  for (const bot of next.bots) {
    bot.recover = true;
    bot.status = running ? 'Waiting for new mark' : bot.position ? 'Exit only' : 'Paused';
  }
  return next;
}

function eventFor(symbol, feed, now) {
  const { mark, long, short } = feed?.snapshot ?? {};
  const { venue, feed: feedId } = MARKETS[symbol];
  if (feed?.issue || !finiteTime(mark?.time) || !finiteTime(mark?.price) || mark.time < now - 20 || mark.time > now + 5)
    return { issue: 'No fresh market mark' };
  const { price, time } = mark;
  let entryBlocked = false;
  for (const [i, m] of [long, short].entries()) {
    if (m?.venue !== venue || (feedId && m.feed !== feedId) || !Number.isFinite(m.carryBps) ||
        (venue === 'JLP' && m.carryBps < 0)) return { issue: 'Invalid market terms' };
    // New-size constraints may change while a position is open. A valid
    // mark and carry still settle it under the originally modeled terms.
    if (!Number.isFinite(m.max) || m.max < 10 || !finiteTime(m.baseBps) ||
        !finiteTime(m.maintenanceBps)) entryBlocked = true;
    try {
      planPosition({ sizing: 'notional', amount: NOTIONAL, leverage: 10, tp: 0, sl: 0,
        slippageBps: 2, additiveBps: 0, networkUsd: 0.01 }, m, price, i ? -1 : 1);
    } catch { entryBlocked = true; }
  }
  const values = {};
  if (!feed.historyIssue) {
    for (const step of STEPS) values[step] = closedIndicators(feed.history, time, step);
  }
  return { bar: { time, open: price, close: price, high: price, low: price },
    at: time, reference: price, values, long, short, executable: true, entryBlocked };
}

export function advancePortfolio(state, feeds, now, rule = null) {
  if (!portfolioActive(state, rule) || !finiteTime(now) || now <= state.lastTick || now < state.started) return state;
  const events = {};
  for (const symbol of rule === null ? SYMBOLS : ['HYPE']) events[symbol] = eventFor(symbol, feeds?.[symbol], now);
  const next = structuredClone(state);
  advanceBook(next, events, { running: next.running, live: true });
  next.lastTick = now;
  verify(next, rule);
  return next;
}
