/**
 * Real results for live trades (the owner, 2026-11-29: test many $5 live trades against reality).
 *
 * The window sees a live position only as a row on the Jupiter page, and its close only as the row leaving. What the
 * trade really paid is in Jupiter's public history of the wallet's closed positions
 * (`https://yolo-api.jup.ag/history/<wallet>/positions`, the page's own History tab): the exit price, the realized PnL
 * after fees, and what was paid back. To read it the window needs the wallet and the position's id. Both come from the
 * public list of open positions it already reads every second for the crowd (crowd.js): the one new position that
 * matches the one this window just opened (market, side, leverage, entry price, opened after the press, and the wallet
 * once known). Anything ambiguous matches nothing, and the trade keeps its estimate.
 *
 * Pure. Prices on the wire are scaled by 1e12 and USDC amounts by 1e6.
 */

export const HISTORY_URL = wallet => `https://yolo-api.jup.ag/history/${wallet}/positions?limit=25`;
// A position opened from this window is listed within this long of the press, or it is not the one.
export const MATCH_WINDOW_MS = 90_000;
// The history is read for this long after a close; a result not there by then is left as an estimate.
export const RECONCILE_MS = 180_000;

const PRICE_SCALE = 1e12, USD_SCALE = 1e6;
const number = text => typeof text === 'string' && /^-?\d+(\.\d+)?$/.test(text) ? Number(text) : typeof text === 'number' && Number.isFinite(text) ? text : NaN;

/** A Solana wallet address: base58, 32 to 44 characters. */
export const walletOk = text => typeof text === 'string' && /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(text);

/** The open positions of one coin from a /positions payload, as { positionId, owner, side, leverage, entry, openedMs, marginUsd }. */
export function openPositions(payload, coin) {
  if (!Array.isArray(payload?.positions)) return [];
  return payload.positions.filter(row => row?.market === coin).map(row => ({
    positionId: typeof row.positionId === 'string' ? row.positionId : null, owner: walletOk(row.owner) ? row.owner : null,
    side: row.side, leverage: row.leverage, entry: number(row.entryPrice) / PRICE_SCALE, openedMs: number(row.openedAt) * 1000, marginUsd: number(row.margin) / USD_SCALE,
  })).filter(row => row.positionId && row.owner && (row.side === 'long' || row.side === 'short'));
}

/** Half a unit of the last decimal the page showed for the entry ("$100.0100" -> 0.00005): how close a match must be. */
function tolerance(entryText, entry) {
  const decimals = /\.(\d+)/.exec(String(entryText ?? ''))?.[1]?.length;
  return Number.isInteger(decimals) ? 0.5 * 10 ** -decimals + 1e-9 : entry * 2e-4;
}

/**
 * The one open position that is the trade this window just opened, or null. `opened` is { coin, side, leverage, entry,
 * entryText, pressedMs, usd } from the page's listed row and the press; `before` the position ids open at the press;
 * `wallet` the owner's wallet once known.
 */
export function matchOpened(positions, opened, { before = new Set(), wallet = null } = {}) {
  const tol = tolerance(opened.entryText, opened.entry);
  const candidates = positions.filter(row => !before.has(row.positionId) && row.side === opened.side
    && (opened.leverage === null || opened.leverage === undefined || row.leverage === opened.leverage)
    && Math.abs(row.entry - opened.entry) <= tol
    && row.openedMs >= opened.pressedMs - 5000 && row.openedMs <= opened.pressedMs + MATCH_WINDOW_MS
    && (!wallet || row.owner === wallet)
    && (opened.usd === null || opened.usd === undefined || Math.abs(row.marginUsd - Number(opened.usd)) < 0.01));
  return candidates.length === 1 ? { ...candidates[0] } : null;
}

/** The closed position with this id from a history payload, as the real result, or null when it is not there yet. */
export function closedResult(history, positionId) {
  const rows = Array.isArray(history) ? history : Array.isArray(history?.positions) ? history.positions : [];
  const row = rows.find(item => item?.positionId === positionId);
  if (!row) return null;
  const exit = number(row.exitPrice) / PRICE_SCALE, pnl = number(row.realizedPnl) / USD_SCALE, margin = number(row.margin) / USD_SCALE, paid = number(row.paid) / USD_SCALE;
  if (!(exit > 0) || !Number.isFinite(pnl) || !(margin > 0)) return null;
  return { realExit: exit, realPnlUsd: Number(pnl.toFixed(6)), marginUsd: margin, paidUsd: Number.isFinite(paid) ? paid : null,
    realNetPct: Number((pnl / margin * 100).toFixed(4)), realCloseReason: typeof row.closeReason === 'string' ? row.closeReason.slice(0, 20) : null,
    closedMs: Number.isFinite(number(row.closedAt)) ? number(row.closedAt) * 1000 : null };
}
