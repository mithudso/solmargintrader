/** One execution profile. Only closed inputs can cause an entry. An exit
 * always measures from the confirmed venue entry, never a simulated fill. */
import { closedIndicators } from './portfolio-signals.js';
import { instruction } from './portfolio-core.js';

export function liveSignal(cursor, rule, mark, minutes, nowMs) {
  const { time, price } = mark;
  const frame = closedIndicators(minutes, time, rule.step);
  const recovering = !cursor.time || cursor.missing || time - cursor.time > 75;
  if (!(time > cursor.time)) return { direction: 0, message: 'Waiting for a new quote.' };
  cursor.time = time;
  const direction = instruction(cursor, {
    at: time, values: { [rule.step]: frame }, reference: price,
  }, rule, true);
  if (!frame) return { direction: 0, message: 'Waiting for 32 complete bars.' };
  const cross = typeof frame[rule.kind] === 'number';
  const until = (frame.boundary + (cross ? 60 : rule.step)) * 1000;
  const eligible = !recovering && nowMs >= frame.boundary * 1000 && nowMs < until;
  // A delayed observation can reduce risk. Never reopen after its deadline.
  return { direction, until, eligible, message: recovering ? 'Synchronized. Waiting for a new signal.' : cursor.signal };
}

export function exitReason(position, rule, price, direction) {
  const sign = position.side === 'long' ? 1 : -1;
  if (rule.sl && sign * (price - position.entry * (1 - sign * rule.sl / 100)) <= 0) return 'stop loss';
  if (rule.tp && sign * (price - position.entry * (1 + sign * rule.tp / 100)) >= 0) return 'take profit';
  return direction === -sign ? 'opposite signal' : null;
}

const positive = n => Number.isFinite(n) && n > 0;

export function validPosition(row, symbol) {
  return row?.coin === symbol && ['long', 'short'].includes(row.side) &&
    [row.entry, row.mark, row.bust, row.leverage].every(positive) &&
    [row.entryText, row.size, row.collateral].every(x => typeof x === 'string' && x.trim()) &&
    (row.side === 'long' ? row.bust < row.entry : row.bust > row.entry);
}

export function matchesEntry(row, session) {
  if (!validPosition(row, session.symbol) || session.intent?.side !== row.side) return false;
  const amount = Number(session.collateral);
  // Allow normal display rounding, fees and GUM lot rounding, never an
  // oversized, unrelated or unparseable row. Size and collateral must come
  // from separate fields on the page, not a concatenation of USD and units.
  return positive(row.sizeUsd) && positive(row.collateralUsd) &&
    row.sizeUsd <= amount * 10 + 0.01 && row.sizeUsd >= amount * 9 &&
    row.collateralUsd <= amount + 0.01 && row.collateralUsd >= amount * 0.9 &&
    Math.abs(row.entry / session.intent.price - 1) <= 0.02;
}

export function samePosition(row, owned) {
  return owned && validPosition(row, owned.coin) && row.side === owned.side &&
    row.entry === owned.entry && row.entryText === owned.entryText &&
    row.size === owned.size && row.collateral === owned.collateral;
}
