import { MARKETS, liquidationPrice, planPosition, settle } from './model.js';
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
const equalMoney = (a, b) => Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) < 1e-6;
const validTotals = b => Number.isSafeInteger(b.trades) && Number.isSafeInteger(b.wins)
  && b.trades >= b.wins && b.wins >= 0 && b.fees >= 0 && b.dd >= 0 && b.peak >= 0;

// Only the latest signal interval retains its spent bits. Missing indicators
// can advance the mark, but cannot advance that interval or produce an entry.
function entryRecorded(bot, trade) {
  return trade.openedAt < bot.boundary ||
    (trade.openedAt < bot.boundary + RULE_BY_ID.get(bot.rule).step &&
      (bot.spent & (trade.direction === 1 ? 1 : 2)) !== 0);
}

function validLeg(bot, expected, lastTick) {
  if (!bot || bot.symbol !== expected.symbol || bot.rule !== expected.rule || bot.auto !== expected.auto ||
      typeof bot.status !== 'string' || typeof bot.signal !== 'string' || (bot.mark !== null && !finiteTime(bot.mark)) ||
      !RULE_BY_ID.has(bot.rule) || ![bot.pnl, bot.unrealized, bot.dd, bot.peak, bot.trades, bot.wins,
        bot.carry, bot.fees, bot.boundary, bot.lastPoint].every(Number.isFinite) ||
      !validTotals(bot) || bot.lastPoint < 0 || bot.lastPoint > (lastTick ? lastTick + 5 : 0)
      || (bot.lastPoint === 0) !== (bot.mark === null) || bot.boundary < 0 || bot.boundary > bot.lastPoint
      || !Number.isInteger(bot.spent) || bot.spent < 0 || bot.spent > 3) return false;
  const { step, tp, sl } = RULE_BY_ID.get(bot.rule);
  if (bot.boundary % step !== 0 || (bot.missing !== true && bot.lastPoint >= bot.boundary + step)) return false;
  const p = bot.position;
  if (p === null) return bot.unrealized === 0;
  // Check the frozen entry terms, not today's order limits. A valid position
  // must remain closable when the venue changes the minimum or leverage.
  return p && p.venue === MARKETS[bot.symbol].venue && [1,-1].includes(p.direction)
    && [p.entry, p.deposit, p.size, p.units, p.openedAt, p.time].every(finiteTime)
    && p.stop === (sl ? p.entry * (1 - p.direction * sl / 100) : null)
    && p.take === (tp ? p.entry * (1 + p.direction * tp / 100) : null)
    && p.market?.venue === p.venue && p.slippageBps === 2 && p.networkUsd === 0.01
    && [p.openCost, p.feeBps, p.market.maintenanceBps, p.collateral].every(finiteTime)
    && p.time === bot.lastPoint && p.openedAt <= p.time && entryRecorded(bot, p) && p.size <= NOTIONAL + 1e-6
    && Number.isFinite(p.carry) && finiteTime(p.market.baseBps)
    && (p.venue === 'JLP' ? p.market.feed === MARKETS[bot.symbol].feed && finiteTime(p.linearBps)
      : p.linearBps === 0 && Number.isFinite(p.market.liquidationBps) && p.market.liquidationBps >= 0)
    && equalMoney(p.size, 10 * p.deposit) && equalMoney(p.size, p.units * p.entry)
    && equalMoney(p.feeBps, p.market.baseBps + p.linearBps)
    && equalMoney(p.openCost, p.size * p.feeBps / 10000 + p.networkUsd)
    && equalMoney(p.collateral, p.deposit - p.openCost)
    && equalMoney(p.liquidation, liquidationPrice(p, p.carry))
    && equalMoney(bot.unrealized, settle(p, { price: bot.mark, reason: 'mark' }, p.carry).pnl);
}

function reconciles({ auto, bots, recent }) {
  const shared = bots.filter(b => b.auto);
  const sum = key => shared.reduce((n, b) => n + b[key], 0);
  if (!validTotals(auto) || auto.peak < Math.max(CAPITAL, auto.marked)
      || !equalMoney(auto.equity, CAPITAL + sum('pnl')) || !equalMoney(auto.marked, auto.equity + sum('unrealized'))
      || !['trades', 'wins', 'fees', 'carry'].every(key => equalMoney(auto[key], sum(key)))) return false;

  // The journal is a rolling tail, so only reconcile a leg's dollar totals
  // while all its exits are still present. Auto and its twin have distinct P&L.
  const count = bots.reduce((n, b) => n + b.trades, 0);
  if (recent.length !== Math.min(count, 250)) return false;
  const totals = new Map(bots.map(b => [b, { trades: 0, wins: 0, pnl: 0, fees: 0, carry: 0 }]));
  for (const row of recent) {
    const bot = bots.find(b => row?.symbol === b.symbol && row.rule === b.rule && row.auto === b.auto);
    if (!bot || ![1, -1].includes(row.direction) || !['take', 'stop', 'signal', 'liquidation', 'news'].includes(row.reason)
        || (row.reason === 'news' && !row.auto)
        || ![row.entry, row.price, row.openedAt, row.time, row.fees].every(finiteTime)
        || row.time < row.openedAt || row.time > bot.lastPoint || !entryRecorded(bot, row)
        || !Number.isFinite(row.pnl) || !Number.isFinite(row.carry)) return false;
    const total = totals.get(bot);
    total.trades++;
    if (row.pnl > 0) total.wins++;
    total.pnl += row.pnl;
    total.fees += row.fees;
    total.carry += row.carry;
  }
  return bots.every(b => {
    const total = totals.get(b);
    if (total.trades > b.trades || total.wins > b.wins || total.trades - total.wins > b.trades - b.wins) return false;
    return total.trades < b.trades || ['pnl', 'fees', 'carry'].every(key => equalMoney(b[key], total[key]));
  });
}

function verify(state, rule) {
  const { id, legs } = identity(rule);
  if (state?.version !== 1 || state.id !== id || typeof state.running !== 'boolean'
      || (state.newsExits !== undefined && (rule !== null || typeof state.newsExits !== 'boolean'))
      || typeof state.halted !== 'boolean' || !Number.isSafeInteger(state.epoch) || state.epoch < 1
      || !finiteTime(state.started) || state.started > 8640000000000
      || !Number.isFinite(state.lastTick) || state.lastTick > 8640000000000 || (state.lastTick !== 0 && state.lastTick < state.started)
      || !Array.isArray(state.recent) || state.recent.length > 250
      || !Array.isArray(state.bots) || state.bots.length !== legs.length || !legs.every((leg, i) => validLeg(state.bots[i], leg, state.lastTick))
      || !state.auto || !validMoney(state.auto) || ![state.auto.equity, state.auto.dd, state.auto.marked,
        state.auto.peak, state.auto.fees, state.auto.carry, state.auto.trades, state.auto.wins].every(Number.isFinite)
      || state.bots.filter(b => b.auto && b.position).length > MAX_OPEN
      || !reconciles(state)) {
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

// A worker heartbeat can advance even when an individual feed fails. A mark
// older than the acceptance window at the last check could not have filled.
export function staleMark(bot, lastTick, now) {
  if (!bot.lastPoint) return Boolean(lastTick);
  return now - bot.lastPoint > 75 || bot.lastPoint > now + 5 || lastTick - bot.lastPoint > 20;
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
    news: feed.news, at: time, decisionAt: now, reference: price, values, long, short, executable: true, entryBlocked };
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
