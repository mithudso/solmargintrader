import { positionNews } from '../core/risk.js';
import { barrier, carryCost, liquidationPrice, planPosition, settle } from './model.js';
import { RULE_BY_ID } from './portfolio-signals.js';

export const CAPITAL = 2500;
export const NOTIONAL = 250;
export const MAX_OPEN = 2;
const directionName = d => d === 1 ? 'Long' : d === -1 ? 'Short' : 'No cross';
const CROSS_SECONDS = 60;

export function makeLeg(symbol, rule, auto) {
  return { symbol, rule, auto, position: null, pnl: 0, unrealized: 0, peak: 0, dd: 0,
    trades: 0, wins: 0, fees: 0, carry: 0, mark: null, lastPoint: 0, boundary: 0,
    spent: 0, missing: false, status: 'Waiting for data', signal: 'Warming up' };
}

export function makeBook(bots) {
  return { bots, halted: false, auto: { equity: CAPITAL, marked: CAPITAL, peak: CAPITAL,
    trades: 0, wins: 0, fees: 0, carry: 0, dd: 0 }, recent: [] };
}

function close(book, bot, time, exit) {
  const p = bot.position;
  const trade = settle(p, exit, p.carry);
  const fees = trade.openCost + trade.closeCost;
  bot.pnl += trade.pnl;
  bot.fees += fees;
  bot.carry += trade.carry;
  bot.trades++;
  if (trade.pnl > 0) bot.wins++;
  if (bot.auto) {
    book.auto.equity += trade.pnl;
    book.auto.fees += fees;
    book.auto.carry += trade.carry;
    book.auto.trades++;
    if (trade.pnl > 0) book.auto.wins++;
  }
  book.recent.push({ symbol: bot.symbol, rule: bot.rule, auto: bot.auto, direction: p.direction,
    openedAt: p.openedAt, entry: p.entry, time, price: trade.price, reason: trade.reason,
    fees, carry: trade.carry, pnl: trade.pnl, ...(exit.evidence && { news: exit.evidence }) });
  delete bot.newsAnchor;
  bot.position = null;
  bot.unrealized = 0;
}

function mark(bot, price) {
  const p = bot.position;
  bot.unrealized = p ? settle(p, { price, reason: 'mark' }, p.carry).pnl : 0;
  const net = bot.pnl + bot.unrealized;
  bot.peak = Math.max(bot.peak, net);
  bot.dd = Math.max(bot.dd, bot.peak - net);
}

function risk(book) {
  let open = 0;
  const a = book.auto;
  a.marked = a.equity;
  for (const bot of book.bots) {
    if (bot.auto && bot.position) {
      open++;
      a.marked += bot.unrealized;
    }
  }
  a.peak = Math.max(a.peak, a.marked);
  a.dd = Math.max(a.dd, a.peak - a.marked);
  if (a.marked <= 0.95 * a.peak) book.halted = true;
  return open;
}

export function breakoutDirection({ upper, lower }, reference) {
  return upper > lower ? reference >= upper ? 1 : reference <= lower ? -1 : 0 : 0;
}

// A crossover expires after the first minute. Stop-style triggers are sampled
// at observed marks and can fire once per side until the next closed bar.
export function instruction(bot, event, rule, describe) {
  const { at, values, reference } = event;
  const v = values?.[rule.step];
  if (!v || v.boundary !== Math.floor(at / rule.step) * rule.step) {
    bot.missing = true;
    if (describe) bot.signal = 'Waiting for 32 complete bars';
    return 0;
  }
  if (bot.boundary !== v.boundary) {
    bot.boundary = v.boundary;
    bot.spent = 0;
  }
  const signal = v[rule.kind];
  let side;
  if (typeof signal === 'number') {
    side = at - v.boundary < CROSS_SECONDS ? signal : 0;
    if (describe) bot.signal = directionName(signal) + (signal && !side ? ' · expired' : '');
  } else {
    const { upper, lower } = signal;
    side = breakoutDirection(signal, reference);
    if (describe) bot.signal = 'Long ≥ ' + upper.toFixed(2) + (bot.spent & 1 ? ' used' : '') +
      ' · Short ≤ ' + lower.toFixed(2) + (bot.spent & 2 ? ' used' : '');
  }
  bot.missing = false;
  const bit = side === 1 ? 1 : side === -1 ? 2 : 0;
  if (!bit || (bot.spent & bit)) return 0;
  bot.spent |= bit;
  return side;
}

function review(book, bot, event, live) {
  const { bar, long, short } = event;
  const p = bot.position;
  const { open, time } = bar;
  if (p) {
    const terms = p.direction === 1 ? long : short;
    if (live && p.venue === 'GUM' && Math.floor(time / 3600) - Math.floor(p.time / 3600) > 1) {
      bot.fundingEstimated = true;
    }
    p.carry += carryCost({ ...p, market: terms }, p.time, time, open);
    p.time = time;
    p.liquidation = liquidationPrice(p, p.carry);
  }
  bot.mark = open;
  const recovery = live && (!bot.lastPoint || time - bot.lastPoint > 75 || bot.missing || bot.recover);
  bot.lastPoint = time;
  bot.recover = false;
  const rule = RULE_BY_ID.get(bot.rule);
  const side = instruction(bot, event, rule, live);
  // A minute with no trades still accrues carry but cannot fill a stop.
  if (!event.executable) {
    mark(bot, open);
    return 0;
  }
  const protective = p && barrier(p, { open, high: open, low: open }, p.carry);
  const news = !protective && live && p && bot.auto && book.newsExits === true && positionNews(event.news, {
    symbol: bot.symbol, side: p.direction === 1 ? 'long' : 'short', opened: p.openedAt,
    mark: { time, price: open }, now: event.decisionAt, anchor: recovery ? null : bot.newsAnchor, enabled: true,
  });
  if (news) {
    bot.newsAnchor = news.anchor;
    book.newsStatus = news.message;
  }
  if (protective) close(book, bot, time, protective);
  else if (news?.close) close(book, bot, time, { reason: 'news', price: open, evidence: news.evidence });
  else if (p && side === -p.direction) close(book, bot, time, { reason: 'signal', price: open });
  mark(bot, open);
  if (live) bot.status = bot.missing ? 'Candles unavailable' : recovery ? 'Recovery · exits only'
    : bot.position ? directionName(bot.position.direction) : 'Watching';
  if (protective || news?.close || recovery || bot.position || !side) return 0;
  // A late mark can still close a position. Only open if the worker is
  // deciding inside the signal window, including the new side of a reversal.
  if (live) {
    const windowSeconds = typeof event.values[rule.step][rule.kind] === 'number' ? CROSS_SECONDS : rule.step;
    const age = event.decisionAt - bot.boundary;
    if (!(age >= 0 && age < windowSeconds)) {
      bot.status = 'Signal expired';
      return 0;
    }
  }
  return side;
}

function enter(bot, event, side, stress, amount) {
  const { tp, sl } = RULE_BY_ID.get(bot.rule);
  const { open, time } = event.bar;
  const settings = { sizing: 'notional', amount, leverage: 10, tp, sl,
    slippageBps: stress ? 5 : 2, additiveBps: stress ? 1 : 0, networkUsd: 0.01 };
  const proposal = planPosition(settings, side === 1 ? event.long : event.short, open, side);
  bot.position = { ...proposal, openedAt: time, time, carry: 0 };
  bot.status = directionName(side);
}

// Exit every market before allocating scarce slots in frozen validation order.
// An exit that happens later inside a historical minute cannot free an earlier slot.
export function advanceBook(book, events, { running = true, live = false, stress = false, historicalSizing } = {}) {
  // Size comparisons require isolated accounts. Keep forward paper runs fixed.
  if (historicalSizing && (live || book.bots.length !== 1)) throw new Error('Historical sizing requires one offline leg.');
  let staleHolding = false;
  for (const bot of book.bots) {
    const e = events[bot.symbol];
    bot.pending = 0;
    bot.updated = false;
    if (!e || e.issue || e.bar.time <= bot.lastPoint) {
      if (live && (!e || e.issue)) {
        bot.status = e?.issue || 'No fresh mark';
        bot.recover = true;
        bot.signal = 'Waiting for data';
      }
      if (bot.auto && bot.position && (!e || e.issue || bot.recover)) staleHolding = true;
      continue;
    }
    bot.updated = true;
    bot.pending = review(book, bot, e, live);
  }
  let open = risk(book);
  for (const bot of book.bots) {
    const side = bot.pending;
    bot.pending = 0;
    if (!running || (bot.auto && book.halted)) {
      if (live && !bot.recover) bot.status = bot.position ? 'Exit only' : running ? 'Risk halt' : 'Paused';
      continue;
    }
    if (!side) continue;
    const amount = historicalSizing ? historicalSizing.request(book.recent.at(-1)) : NOTIONAL;
    if (!Number.isFinite(amount) || amount <= 0 || amount > 8 * NOTIONAL) throw new Error('Invalid historical size.');
    const available = bot.auto ? book.auto.marked - open * NOTIONAL / 10 : CAPITAL + bot.pnl;
    if (events[bot.symbol].entryBlocked) {
      bot.status = 'New size refused';
    } else if (bot.auto && (open >= MAX_OPEN || staleHolding)) {
      bot.status = staleHolding ? 'Stale portfolio mark' : 'Two positions open';
    } else if (available < amount / 10) {
      bot.status = 'Insufficient paper equity';
    } else {
      enter(bot, events[bot.symbol], side, stress, amount);
      historicalSizing?.filled(bot.position.size);
      if (bot.auto) open++;
    }
  }
  for (const bot of book.bots) {
    const e = events[bot.symbol];
    if (!bot.updated || !e?.executable || !bot.position) continue;
    const { time, close: price } = e.bar;
    const exit = barrier(bot.position, e.bar, bot.position.carry);
    if (exit) close(book, bot, time, exit);
    mark(bot, price);
  }
  risk(book);
  if (live) {
    // The two pass flags belong only to this tick. Never checkpoint them.
    for (const bot of book.bots) {
      delete bot.pending;
      delete bot.updated;
    }
    if (book.recent.length > 250) book.recent.splice(0, book.recent.length - 250);
  }
}

// Historical evaluation only. Attribute still-open exposure at the final mark,
// including modeled closing costs. Never feed that settlement back into Auto.
export function endBook(book, events) {
  for (const bot of book.bots) {
    if (!bot.position) continue;
    const { time, close: price } = events[bot.symbol].bar;
    const p = bot.position;
    // Value the ending minute immediately before the next hourly GUM transfer.
    // JLP accrues continuously, including the final minute of exposure.
    if (p.venue === 'JLP') p.carry += carryCost(p, p.time, time + 60, price);
    close(book, bot, time + 60, { reason: 'end-mark', price });
    mark(bot, price);
  }
  risk(book);
}
