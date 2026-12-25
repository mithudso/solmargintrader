/** One execution profile. Only closed inputs can cause an entry. An exit
 * always measures from the confirmed venue entry, never a simulated fill. */
import { breakoutDirection, instruction } from './portfolio-core.js';

// Display the selected rule's current checks, independent of paper rankings.
// Only monitorPlan and the final permit can authorize an entry.
export function entryStatus(signal) {
  if (signal?.tradable === false) return 'Waiting for a tradable market.';
  if (signal?.eligible === true) return 'Entry signal active. Jupiter account and market checks still apply.';
  switch (signal?.entryWait) {
    case 'market': return 'Waiting for a tradable market.';
    case 'bar': return 'Waiting for the latest closed candle.';
    case 'terms': return 'Waiting for updated venue terms.';
    case 'signal': return 'Waiting for this strategy’s entry signal.';
    case 'breakout': return 'Waiting for the price to cross the breakout level again.';
    case 'basis': {
      const { entryClose: close, maxBasis: limit } = signal;
      if (!(Number.isFinite(close) && close > 0 && Number.isFinite(limit) && limit > 0 && limit < 1)) {
        return 'Waiting for the mark to return to the strategy’s entry range.';
      }
      const price = n => '$' + Number(n.toPrecision(7));
      return 'Waiting for the mark to return within ' + Number((limit * 100).toFixed(4)) +
        '% of the signal close. Entry range ≈ ' + price(close * (1 - limit)) + ' to ' + price(close * (1 + limit)) + '.';
    }
    default: return 'Waiting for the selected strategy to signal on a tradable market.';
  }
}

// The monitor timestamps bars at their open. A signal from the last closed
// bar can act only inside the very next bar, with a current native quote.
// Match the source monitor's 12 second maximum quote age.
export function monitorDeadline(session, signal, nowMs) {
  if (!signal || signal.market !== session.market || signal.id !== session.rule) return 0;
  const { at, interval, bar } = signal;
  if (![3600, 86400].includes(interval) || ![at, bar].every(x => Number.isSafeInteger(x) && x > 0) ||
      bar % interval || at < bar + interval || at * 1000 > nowMs ||
      (session.plan && (interval !== session.plan.interval || bar < session.plan.bar))) return 0;
  const until = Math.min(at + 12, bar + 2 * interval) * 1000;
  return Number.isSafeInteger(until) && nowMs < until ? until : 0;
}

export function monitorPlan(session, signal) {
  if (!signal || signal.planId !== session.planId || signal.eligible !== true || signal.tradable !== true ||
      !['long', 'short'].includes(signal.side) || !Number.isSafeInteger(signal.hold) ||
      !Number.isSafeInteger(signal.hold * 1000) || signal.hold <= 0 || typeof signal.on_flat !== 'boolean' ||
      ![signal.stop, signal.target].every(x => Number.isFinite(x) && x > 0 && x < 1)) return null;
  // Entry and exit configuration stays with this trade if the next study
  // ranks another plan first. Convert fractions into exitReason percentages.
  return { sl: signal.stop * 100, tp: signal.target * 100, hold: signal.hold, on_flat: signal.on_flat,
    interval: signal.interval, bar: signal.bar };
}

export function liveSignal(cursor, rule, mark, frame, nowMs) {
  const { time, price } = mark;
  const recovering = !cursor.time || cursor.missing || time - cursor.time > 75;
  if (!(time > cursor.time)) return { direction: 0, message: 'Waiting for a new quote.' };
  cursor.time = time;
  // The protective press has priority over downloading the next frame.
  // Spend any trigger at the actual stop/target mark once its frame is
  // available, even if the price moved back during venue confirmation.
  if (cursor.protectiveMarks && frame?.boundary === Math.floor(time / rule.step) * rule.step) {
    for (const exit of cursor.protectiveMarks) {
      if (exit.time < frame.boundary) continue;
      instruction(cursor, {
        at: exit.time, values: { [rule.step]: frame }, reference: exit.price,
      }, rule, false);
    }
    cursor.protectiveMarks = null;
  }
  const direction = instruction(cursor, {
    at: time, values: { [rule.step]: frame }, reference: price,
  }, rule, true);
  if (cursor.missing) return { direction: 0, message: 'Waiting for 32 complete bars.' };
  const cross = typeof frame[rule.kind] === 'number';
  const until = (frame.boundary + (cross ? 60 : rule.step)) * 1000;
  const eligible = !recovering && nowMs >= frame.boundary * 1000 && nowMs < until;
  // A delayed observation can reduce risk. Never reopen after its deadline.
  // Recheck the underlying trigger on the post-close mark even though its
  // original signal has already been spent by the opposite-side exit.
  const currentSide = cross ? frame[rule.kind] : breakoutDirection(frame[rule.kind], price);
  return { direction, currentSide, until, eligible, message: recovering ? 'Synchronized. Waiting for a new signal.' : cursor.signal };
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
    [row.entry, row.mark, row.bust, row.leverage, row.sizeUsd, row.collateralUsd].every(positive) &&
    typeof row.sizeBase === 'string' && /^(?:0|[1-9]\d*)(?:\.\d*[1-9])?$/.test(row.sizeBase) && positive(Number(row.sizeBase)) &&
    [row.entryText, row.size, row.collateral].every(x => typeof x === 'string' && x.trim()) &&
    row.size.endsWith(' ' + symbol) &&
    (row.side === 'long' ? row.bust < row.entry : row.bust > row.entry);
}

export function matchesEntry(row, session) {
  if (!validPosition(row, session.symbol) || session.intent?.side !== row.side) return false;
  const amount = Number(session.collateral);
  // Allow normal display rounding, fees and GUM lot rounding, never an
  // oversized, unrelated or unparseable row. Size and collateral must come
  // from separate fields on the page, not a concatenation of USD and units.
  return row.sizeUsd <= amount * 10 + 0.01 && row.sizeUsd >= amount * 9 &&
    row.collateralUsd <= amount + 0.01 && row.collateralUsd >= amount * 0.9 &&
    Math.abs(row.entry / session.intent.price - 1) <= 0.02;
}

// Coin, side, entry price and base quantity identify a holding. The dollar
// value moves with every mark, and GUM settles hourly funding straight into
// an isolated position's collateral, so neither may end the watch. Both only
// have to stay readable.
export function samePosition(row, owned) {
  return owned && validPosition(row, owned.coin) && row.side === owned.side &&
    row.entry === owned.entry && row.entryText === owned.entryText && row.sizeBase === owned.sizeBase;
}
