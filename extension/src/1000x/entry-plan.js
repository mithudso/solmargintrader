/**
 * Opening a Jupiter 1000x position from the 1s scalp window.
 *
 * The window never builds or signs anything. It asks the page bridge to press
 * the page's own size button and its own Long or Short button; Jupiter builds
 * the trade and the wallet signs it. This module holds the checks made before
 * that request and the bookkeeping after it: which request is out, and which
 * newly listed position is the one it opened. Pure; callers pass the clock.
 */

export const ENTRY_LIMITS = Object.freeze({
  // How long to wait for the new position to be listed before saying it was not seen.
  appearMs: 60_000,
  // A wallet prompt can be answered late. A position listed within this time is still adopted and its levels armed.
  lateMs: 600_000,
});

// Replies that do not say whether the page pressed. The request may still have gone through.
const UNKNOWN_OUTCOME = new Set(['page_timeout', 'page_unreachable', 'page_no_reply', 'extension_unreachable', 'extension_error', 'page_read_failed', 'no_reply']);

/** Share of the page's own "Max" amount. The page has buttons for all but three quarters. */
export const SIZE_FRACTIONS = Object.freeze([0.25, 0.5, 0.75, 1]);

const positive = value => typeof value === 'number' && Number.isFinite(value) && value > 0;

/**
 * An exact amount in dollars (the owner, 2026-11-29: to test live trades at the page's smallest entry, $5). The page's
 * amount field is in the pay token selected on the page, so a dollar amount is typed only when that token is a dollar
 * stablecoin: "5" in a SOL field would be 5 SOL.
 */
export const MIN_USD = 5;
export const MAX_USD = 100_000;
export const DOLLAR_TOKENS = Object.freeze(['USDC', 'USDT', 'JupUSD']);

/** A typed dollar amount as the plain decimal the page is given ("5", "12.5"), or null: at most two decimals, $5 to $100,000. */
export function usdAmount(text) {
  const match = /^\s*\$?\s*(\d{1,6}(?:\.\d{1,2})?)\s*$/.exec(String(text ?? ''));
  if (!match) return null;
  const value = Number(match[1]);
  if (!(value >= MIN_USD && value <= MAX_USD)) return null;
  return String(value);
}

/** The pay token and the amount available, from the page's balance line ("15.80352 JupUSD"), or nulls. */
export function balanceOf(balanceText) {
  const match = /^((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s+([A-Za-z][A-Za-z0-9]{1,11})$/.exec(String(balanceText ?? '').trim());
  return match ? { amount: Number(match[1].replaceAll(',', '')), token: match[2] } : { amount: null, token: null };
}

/**
 * Check an entry before anything is sent. `levels` are distances in basis
 * points from the fill (null for none); they become prices only once the
 * position is listed with its real entry. `bustBps` is the adverse move that
 * liquidates at the page's current leverage.
 */
export function validateEntry({ side, fraction, usd = null, takeProfitBps = null, stopLossBps = null, bustBps, form, closing = false, pending, expectMode = 'Classic' }) {
  const errors = [];
  if (side !== 'long' && side !== 'short') errors.push('Choose long or short.');
  if (usd !== null) {
    // An exact dollar amount instead of a share of the balance.
    if (usdAmount(usd) === null) errors.push(`Type a dollar amount from $${MIN_USD} to $${MAX_USD.toLocaleString('en-US')}, with at most two decimals.`);
    else if (form?.recognized) {
      const { amount, token } = balanceOf(form.balanceText);
      if (!DOLLAR_TOKENS.includes(token)) errors.push(`An exact dollar amount needs a dollar pay token selected on the Jupiter page (${DOLLAR_TOKENS.join(', ')}); it shows ${token ?? 'none that can be read'}.`);
      else if (amount === null || Number(usdAmount(usd)) > amount) errors.push(`$${usdAmount(usd)} is more than the ${amount ?? '?'} ${token} available on the Jupiter page.`);
    }
  } else if (!SIZE_FRACTIONS.includes(fraction)) errors.push('Choose a size: a quarter, half, three quarters, all, or an exact dollar amount.');
  if (pending) errors.push('An entry request is already out. Wait for it to finish.');
  // Only a close that is being pressed this moment stands in the way: two presses on one page at once could cross.
  if (closing) errors.push('A close is being pressed on the Jupiter page right now. Press again in a moment.');
  if (!form?.recognized) errors.push('The order form on the Jupiter tab could not be read.');
  else {
    if (!positive(form.leverage)) errors.push('The page’s leverage could not be read.');
    // 1000x must be in its Classic mode; a Perps order form must be on its Market tab.
    if (form.mode !== expectMode) errors.push(expectMode === 'Classic' ? 'Only Classic mode is supported. Switch the Jupiter page to Classic.' : `Only ${expectMode} orders are supported. Select ${expectMode} on the Jupiter order form.`);
    if (form.busy) errors.push('The Jupiter page is busy with another request.');
    // Whether the page's own Long or Short button is enabled is not asked here. The page keeps it disabled until an
    // amount is in its field, and the amount is set as part of the press: the bridge checks the button after that.
  }
  for (const [label, value] of [['Take profit', takeProfitBps], ['Stop loss', stopLossBps]]) {
    if (value !== null && !positive(value)) errors.push(`${label} must be a positive distance in basis points.`);
  }
  if (stopLossBps !== null && positive(stopLossBps)) {
    if (bustBps === 0) errors.push('At this leverage the estimated liquidation is too close for any stop loss to act first: lower the leverage or clear the stop loss.');
    else if (!positive(bustBps)) errors.push('The page’s leverage could not be read, so the stop loss cannot be checked against the bust distance.');
    else if (stopLossBps >= bustBps) errors.push(`Stop loss is at or beyond the bust distance (${bustBps.toFixed(1)} bp); the position would be liquidated first.`);
  }
  return { ok: errors.length === 0, errors };
}

/**
 * The listed position this entry opened: the one row for that market and side
 * that was not there before, or null. Rows are counted, not just named, so a
 * new position with the same entry text as an old one is still found.
 */
export function newPosition({ before, positions, coin, side, leverage = null, keyOf }) {
  const seen = new Map();
  for (const key of before) seen.set(key, (seen.get(key) ?? 0) + 1);
  const fresh = [];
  for (const row of positions) {
    const key = keyOf(row), left = seen.get(key) ?? 0;
    if (left > 0) seen.set(key, left - 1);
    else if (row.coin === coin && row.side === side && (leverage === null || row.leverage === leverage)) fresh.push(row);
  }
  return fresh.length === 1 ? fresh[0] : null;
}

/**
 * One entry at a time: idle -> sent -> opened | unseen | failed. One press sends.
 * A request that is out is never repeated. A reply that does not say whether
 * the page pressed leaves the entry out and watched, never marked as failed.
 */
export class EntryTracker {
  #state = 'idle';
  #request = null;
  #note = '';

  /** A press. The request goes out at once, unless one is already out. */
  begin({ side, fraction, usd = null, takeProfitBps, stopLossBps, mode, before, nowMs }) {
    if (this.#state === 'sent') return { send: false, reason: 'pending' };
    this.#state = 'sent';
    this.#request = { side, fraction, usd, takeProfitBps, stopLossBps, mode, before: [...before], at: nowMs };
    this.#note = '';
    return { send: true };
  }

  /** The bridge's reply to the one request. */
  onReply(reply, nowMs) {
    if (this.#state !== 'sent') return;
    const reason = reply?.clicked === true ? null : reply?.reason ?? 'no_reply';
    if (reason === null || UNKNOWN_OUTCOME.has(reason)) {
      // uncertain: the page may have pressed; keep watching for the position rather than invite a second entry.
      this.#request = { ...this.#request, clickedAt: nowMs, uncertain: reason !== null, amountText: reply?.amountText ?? null, leverage: reply?.leverage ?? null };
      this.#note = reason ?? '';
      return;
    }
    this.#state = 'failed';
    this.#note = reason;
  }

  /**
   * Call on every poll: with the position list when it was read completely,
   * with null otherwise, so the wait still ends when the page cannot be read.
   * Returns the opened position once, or null.
   */
  onPositions({ positions, coin, keyOf, nowMs }) {
    const watching = (this.#state === 'sent' || this.#state === 'unseen') && this.#request?.clickedAt;
    if (!watching) return null;
    const opened = Array.isArray(positions) ? newPosition({ before: this.#request.before, positions, coin, side: this.#request.side,
      leverage: this.#request.leverage, keyOf }) : null;
    if (opened) {
      this.#state = 'opened';
      return { position: opened, request: { ...this.#request } };
    }
    const waited = nowMs - this.#request.clickedAt;
    if (this.#state === 'sent' && waited >= ENTRY_LIMITS.appearMs) { this.#state = 'unseen'; this.#note = 'position_not_seen'; }
    // After the late window nothing listed can be tied to this request any more.
    if (this.#state === 'unseen' && waited >= ENTRY_LIMITS.lateMs) this.#request = { ...this.#request, clickedAt: null };
    return null;
  }

  reset() {
    if (this.#state === 'sent') return false;
    this.#state = 'idle'; this.#request = null; this.#note = '';
    return true;
  }

  get pending() { return this.#state === 'sent'; }
  snapshot() { return { state: this.#state, request: this.#request ? { ...this.#request } : null, note: this.#note }; }
}
