/**
 * Crowd watch: who is winning on 1000x right now, for one coin.
 *
 * The 1000x page's "Top uPnL" watch list ranks the open positions by unrealized PnL. Its data is the public
 * `https://yolo-api.jup.ag/positions` read: every open position (market, side, leverage, margin, entry, unrealized
 * PnL) and a line per market (position count, long and short notional). This module reads one such payload, takes the
 * coin's ten positions with the highest unrealized PnL, and counts how many are long or short and at 500x, 1000x or
 * another leverage (the owner, 2026-11-29). It also keeps the per-second history the window records.
 *
 * The top of the list is the trades that are winning, so it leans the way price has just moved: a crowd of winning
 * longs follows a rise. It is a read of the crowd, not a forecast; the window scores it live before anything leans on it.
 *
 * Pure: no network, clock or storage. Prices on the wire are scaled by 1e12 and USDC amounts by 1e6.
 */

export const CROWD_ENDPOINT = 'https://yolo-api.jup.ag/positions';
export const CROWD_TOP = 10;
// A read older than this is not shown as current, and Very strong does not use it.
export const CROWD_STALE_MS = 5_000;
// The top ten lean one way when this share of them is on one side.
export const CROWD_LEAN = 0.6;
// With fewer open positions than this the coin has no crowd worth reading.
export const CROWD_MIN = 3;
export const CROWD_KEPT_S = 3600;

const PRICE_SCALE = 1e12, USD_SCALE = 1e6;
const number = text => typeof text === 'string' && /^-?\d+(\.\d+)?$/.test(text) ? Number(text) : typeof text === 'number' && Number.isFinite(text) ? text : NaN;

/** One open position as the window uses it, or null when a field is missing or unusable. */
function position(row) {
  if (!row || typeof row !== 'object') return null;
  const side = row.side, leverage = row.leverage, margin = number(row.margin) / USD_SCALE, upnl = number(row.unrealizedPnl) / USD_SCALE;
  const entry = number(row.entryPrice) / PRICE_SCALE, openedMs = number(row.openedAt) * 1000;
  if ((side !== 'long' && side !== 'short') || !Number.isInteger(leverage) || leverage < 1 || !(margin > 0) || !Number.isFinite(upnl) || !(entry > 0)) return null;
  return { side, leverage, margin, upnl, entry, openedMs: Number.isFinite(openedMs) ? openedMs : null };
}

/**
 * The crowd on `coin` from one /positions payload. Returns { ok: false, reason } when the payload cannot be read;
 * otherwise { ok: true, updatedMs, top: [...up to ten positions, best first], counts, all }.
 * counts: { n, long, short, x1000, x500, other, longShare } over the top ten; all: every open position on the coin.
 */
export function readCrowd(payload, coin) {
  if (!payload || typeof payload !== 'object' || !Array.isArray(payload.positions) || !Array.isArray(payload.markets)) return { ok: false, reason: 'unreadable' };
  const updatedMs = number(payload.updatedAt) * 1000;
  if (!(updatedMs > 0)) return { ok: false, reason: 'no time' };
  const rows = payload.positions.filter(row => row?.market === coin);
  const open = rows.map(position);
  // One unreadable row of this coin and the ranking cannot be trusted: refuse it rather than rank around a gap.
  if (open.some(row => row === null)) return { ok: false, reason: 'a position could not be read' };
  const market = payload.markets.find(row => row?.market === coin);
  const top = [...open].sort((a, b) => b.upnl - a.upnl).slice(0, CROWD_TOP);
  const counts = { n: top.length, long: 0, short: 0, x1000: 0, x500: 0, other: 0, longShare: null };
  for (const row of top) {
    counts[row.side] += 1;
    if (row.leverage === 1000) counts.x1000 += 1; else if (row.leverage === 500) counts.x500 += 1; else counts.other += 1;
  }
  counts.longShare = top.length ? counts.long / top.length : null;
  const longNotional = number(market?.longNotional) / USD_SCALE, shortNotional = number(market?.shortNotional) / USD_SCALE;
  const all = { n: open.length, long: open.filter(row => row.side === 'long').length, short: open.filter(row => row.side === 'short').length,
    longNotional: Number.isFinite(longNotional) ? longNotional : null, shortNotional: Number.isFinite(shortNotional) ? shortNotional : null,
    upnl: open.reduce((sum, row) => sum + row.upnl, 0) };
  return { ok: true, updatedMs, top, counts, all };
}

/** The way the top ten lean: 'up' (mostly long), 'down' (mostly short) or null (split, too few, or no read). */
export function crowdLean(crowd, nowMs) {
  if (!crowd?.ok || !(nowMs - crowd.updatedMs <= CROWD_STALE_MS) || crowd.counts.n < CROWD_MIN) return null;
  const share = crowd.counts.longShare;
  return share >= CROWD_LEAN ? 'up' : share <= 1 - CROWD_LEAN ? 'down' : null;
}

/** One flat row per read, as the window keeps and the recorder writes it. */
export function crowdRow(crowd, receivedMs) {
  const c = crowd.counts;
  return { r: receivedMs, t: crowd.updatedMs, top: c.n, long: c.long, short: c.short, x1000: c.x1000, x500: c.x500, other: c.other,
    open: crowd.all.n, openLong: crowd.all.long, openShort: crowd.all.short, longNotional: crowd.all.longNotional, shortNotional: crowd.all.shortNotional,
    topUpnl: crowd.top.map(row => Number(row.upnl.toFixed(2))), topSide: crowd.top.map(row => row.side === 'long' ? 'L' : 'S'), topLeverage: crowd.top.map(row => row.leverage) };
}

/** The session's crowd reads, one per server update, the last hour kept. */
export class CrowdHistory {
  #rows = [];

  /** Keep a read; a repeat of the same server update is not a new row. Returns true when kept. */
  add(crowd, receivedMs) {
    if (!crowd?.ok) return false;
    if (this.#rows.at(-1)?.t === crowd.updatedMs) return false;
    this.#rows.push(crowdRow(crowd, receivedMs));
    while (this.#rows.length && this.#rows[0].r < receivedMs - CROWD_KEPT_S * 1000) this.#rows.shift();
    return true;
  }

  get length() { return this.#rows.length; }
  last() { return this.#rows.at(-1) ? { ...this.#rows.at(-1) } : null; }
  rows() { return this.#rows.map(row => ({ ...row })); }
  clear() { this.#rows = []; }
}
