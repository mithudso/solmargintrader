/**
 * Paper Blitz: 1000x's Blitz mode played on paper, to forward-test it without money (the owner, 2026-11-29: yes to a
 * Paper Blitz mode with a fixed timer and the long-and-short pair; research/papers/BLITZ-15S.md).
 *
 * A Blitz position closes when its timer ends (15 s, 30 s, 1 min or 5 min), at the price then, win or lose. It cannot be
 * closed before, and it is liquidated if the price reaches its bust price on the way
 * (docs.jup.ag/user-docs/trade/1000x/trading#blitz-mode). It trades at 500x to 1,000x only.
 *
 * Two ways to open:
 * - 'call': a long or a short when a new strong call turns on (or a Turn, or a Very strong call). The study found these
 *   right 59% to 67% of the time 15 s later when filled at once, on moves too small for the payout.
 * - 'pair': a long and a short together, a bet on the size of the move alone, opened when the last minute's volatility
 *   reaches the session's busiest tenth or hundredth. The loser loses at most its collateral; the winner pays more than
 *   in proportion. It pays only on moves past about 15 bp at 1,000x; the study found it closest to even on ZEC's busiest
 *   hundredth of minutes, inside its error.
 *
 * The fill lands after the window's paper open delay, at the price then. Each leg's net is the 1000x payout
 * (quotePosition, exact on Jupiter's settlements), or -100% if liquidated. One Blitz at a time. It presses nothing on
 * the Jupiter page. Pure: no clock, storage or DOM.
 */

import { payoutPercent, bustFraction } from './scalp-model.js';
import { LEVERAGES_1000X } from './scalp-auto.js';

export const BLITZ_TIMERS_S = Object.freeze([15, 30, 60, 300]);
export const BLITZ_WHAT = Object.freeze(['call', 'pair']);
export const BLITZ_ENTRIES = Object.freeze(['strong', 'turn', 'very']);
// The session's busiest tenth or hundredth of minutes, by the last minute's volatility.
export const BLITZ_BUSY_PCT = Object.freeze([90, 99]);
export const BLITZ_DEFAULTS = Object.freeze({ timerS: 15, what: 'call', entryNeed: 'strong', busyPct: 99, leverage: 1000, openDelayS: 5 });
// The busy cut means nothing until half an hour of seconds has been seen; it keeps the last six hours.
export const BUSY_WARMUP_S = 1800;
const HISTORY_S = 6 * 3600;
// A fill that has had no price for this long after it was due is dropped, uncounted.
const NO_PRICE_MS = 10_000;

/** The last minute's volatility: root mean square of the 60 latest one-second log returns, bp. Null until 61 bars. */
export function rv60(bars) {
  if (!Array.isArray(bars) || bars.length < 61) return null;
  let sum = 0;
  for (let i = bars.length - 60; i < bars.length; i++) {
    const a = bars[i - 1]?.close, b = bars[i]?.close;
    if (!(a > 0 && b > 0)) return null;
    const r = Math.log(b / a) * 1e4;
    sum += r * r;
  }
  return Math.sqrt(sum / 60);
}

export function blitzErrors(o) {
  const errors = [];
  if (!BLITZ_TIMERS_S.includes(o?.timerS)) errors.push('Blitz timers are 15 s, 30 s, 1 min or 5 min.');
  if (!BLITZ_WHAT.includes(o?.what)) errors.push('Open either on the call or a long and a short together.');
  if (o?.what === 'call' && !BLITZ_ENTRIES.includes(o?.entryNeed)) errors.push('Choose which calls open a Blitz.');
  if (o?.what === 'pair' && !BLITZ_BUSY_PCT.includes(o?.busyPct)) errors.push('Choose how busy the minute must be.');
  if (!LEVERAGES_1000X.includes(o?.leverage)) errors.push('Blitz trades only at 500×, 600×, 700×, 800×, 900× or 1,000×.');
  if (!Number.isInteger(o?.openDelayS) || o.openDelayS < 0 || o.openDelayS > 60) errors.push('The open delay must be 0 to 60 s.');
  return errors;
}

const signalOf = (call, context, need) => {
  if (!call?.ready || call.tier !== 'strong') return 0;
  const dir = call.direction === 'up' ? 1 : call.direction === 'down' ? -1 : 0;
  if (!dir || need === 'strong') return dir;
  const read = need === 'turn' ? context?.turn : context?.veryStrong;
  return read === call.direction ? dir : 0;
};
const sideName = s => s > 0 ? 'long' : 'short';
const tally = () => ({ trades: 0, legs: 0, ahead: 0, netPct: 0, liquidated: 0 });

export class BlitzPaper {
  #o = null;
  #trade = null;
  #prev = 0;
  #busyWas = true;
  #history = [];
  #cut = null;
  #cutAtMs = -Infinity;
  #tally = tally();
  #note = '';
  #nextId = 1;

  get running() { return this.#o !== null; }
  get busy() { return this.#trade !== null; }
  get options() { return this.#o ? { ...this.#o } : null; }
  get tally() { return { ...this.#tally, meanNetPct: this.#tally.trades ? this.#tally.netPct / this.#tally.trades : null }; }

  /** Start; it waits for the next new signal, as Auto does. Returns { ok, errors }. */
  start(options, { call = null, context = null } = {}) {
    const o = { ...BLITZ_DEFAULTS, ...options };
    const errors = blitzErrors(o);
    if (errors.length) return { ok: false, errors };
    this.#o = o;
    this.#trade = null;
    // A call or a busy minute already showing does not count: only the next one opens.
    this.#prev = signalOf(call, context, o.entryNeed);
    this.#busyWas = true;
    this.#note = '';
    return { ok: true, errors: [] };
  }

  /** Stop. A Blitz under way is dropped uncounted, as Paper does. */
  stop(reason = 'stopped') {
    if (!this.#o) return;
    this.#o = null;
    this.#trade = null;
    this.#note = `Stopped: ${reason}.`;
  }

  /** The busy cut now: the chosen percentile of the last minute's volatility over the session, or null while warming. */
  busyCut(nowMs, pct = this.#o?.busyPct ?? BLITZ_DEFAULTS.busyPct) {
    if (this.#history.length < BUSY_WARMUP_S) return null;
    if (nowMs - this.#cutAtMs >= 60_000 || this.#cut?.pct !== pct) {
      // Sorted once a minute: the cut moves slowly, and six hours of seconds is a large sort to repeat every second.
      const sorted = Float64Array.from(this.#history).sort();
      this.#cut = { pct, value: sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * pct / 100))] };
      this.#cutAtMs = nowMs;
    }
    return this.#cut.value;
  }

  get warmed() { return Math.min(this.#history.length, BUSY_WARMUP_S); }

  /** One closed bar. `vol` is rv60 of the bars up to it. Returns a scheduled Blitz, or null. */
  onBar({ call, context, vol, nowMs }) {
    if (Number.isFinite(vol)) {
      this.#history.push(vol);
      if (this.#history.length > HISTORY_S) this.#history.splice(0, this.#history.length - HISTORY_S);
    }
    if (!this.#o) return null;
    const o = this.#o;
    let sides = null;
    if (o.what === 'call') {
      const s = signalOf(call, context, o.entryNeed), onset = s !== 0 && s !== this.#prev;
      this.#prev = s;
      if (onset) sides = [sideName(s)];
    } else {
      const cut = this.busyCut(nowMs), busy = cut !== null && Number.isFinite(vol) && vol >= cut;
      const onset = busy && !this.#busyWas;
      this.#busyWas = busy;
      if (onset) sides = ['long', 'short'];
    }
    if (!sides || this.#trade) return null;
    this.#trade = { id: this.#nextId++, what: o.what, timerS: o.timerS, leverage: o.leverage, pressMs: nowMs, dueMs: nowMs + o.openDelayS * 1000,
      openMs: null, closeAtMs: null, entry: null, vol, cut: o.what === 'pair' ? this.#cut?.value ?? null : null,
      callTier: call?.tier ?? null, callNet: call?.net ?? null,
      legs: sides.map(side => ({ side, exit: null, netPct: null, liquidated: false, closeMs: null, bestBp: 0, worstBp: 0 })) };
    return { ...this.#trade, legs: this.#trade.legs.map(leg => ({ ...leg })) };
  }

  /** Move the Blitz on the clock. Returns the Blitz that ended now (all its legs), or null. */
  paperStep({ nowMs, price }) {
    const t = this.#trade;
    if (!t) return null;
    const ok = Number.isFinite(price) && price > 0;
    if (t.openMs === null) {
      if (nowMs < t.dueMs) return null;
      if (!ok) {
        if (nowMs - t.dueMs > NO_PRICE_MS) { this.#trade = null; this.#note = 'A Blitz was dropped: no price when it was due to fill.'; }
        return null;
      }
      t.openMs = nowMs; t.entry = price; t.closeAtMs = nowMs + t.timerS * 1000;
      return null;
    }
    const bust = bustFraction(t.leverage);
    for (const leg of t.legs) {
      if (leg.closeMs !== null || !ok) continue;
      const way = leg.side === 'long' ? 1 : -1, bp = way * Math.log(price / t.entry) * 1e4;
      leg.bestBp = Math.max(leg.bestBp, bp); leg.worstBp = Math.min(leg.worstBp, bp);
      // Liquidation stays active until the timer ends.
      if (-way * (price - t.entry) / t.entry >= bust) Object.assign(leg, { exit: price, netPct: -100, liquidated: true, closeMs: nowMs });
    }
    // Every leg liquidated: the Blitz is over before its timer.
    if (t.legs.every(leg => leg.closeMs !== null)) return this.#finish(nowMs);
    if (nowMs < t.closeAtMs || !ok) return null;
    for (const leg of t.legs) {
      if (leg.closeMs !== null) continue;
      const q = payoutPercent({ entry: t.entry, mark: price, side: leg.side, leverage: t.leverage });
      Object.assign(leg, { exit: price, netPct: q.liquidated ? -100 : q.percent, liquidated: q.liquidated, closeMs: nowMs });
    }
    return this.#finish(nowMs);
  }

  #finish(nowMs) {
    const t = this.#trade;
    this.#trade = null;
    const netPct = t.legs.reduce((s, leg) => s + leg.netPct, 0) / t.legs.length;
    const k = this.#tally;
    k.trades += 1; k.legs += t.legs.length; k.netPct += netPct;
    if (netPct > 0) k.ahead += 1;
    k.liquidated += t.legs.filter(leg => leg.liquidated).length;
    return { ...t, closeMs: nowMs, netPct, legs: t.legs.map(leg => ({ ...leg })) };
  }

  /** What it is doing, in words. */
  status(nowMs) {
    if (!this.#o) return this.#note || 'Paper Blitz is off.';
    const o = this.#o, t = this.#trade, timer = o.timerS < 60 ? `${o.timerS} s` : `${o.timerS / 60} min`;
    if (t && t.openMs === null) return `Blitz ${timer}: ${t.legs.map(l => l.side).join(' and ')} pressed, filling in ${Math.max(0, Math.ceil((t.dueMs - nowMs) / 1000))} s.`;
    if (t) return `Blitz ${timer}: ${t.legs.map(l => `${l.side}${l.liquidated ? ' (liquidated)' : ''}`).join(' and ')} open, closes in ${Math.max(0, Math.ceil((t.closeAtMs - nowMs) / 1000))} s.`;
    if (o.what === 'call') return `Blitz ${timer} at ${o.leverage}×: waiting for the next ${o.entryNeed === 'turn' ? 'Turn' : o.entryNeed === 'very' ? 'Very strong call' : 'strong call'}.`;
    const cut = this.busyCut(nowMs);
    return cut === null
      ? `Blitz ${timer} pair at ${o.leverage}×: learning how busy this coin gets (${Math.floor(this.warmed / 60)} of ${BUSY_WARMUP_S / 60} min).`
      : `Blitz ${timer} pair at ${o.leverage}×: waiting for a minute in the session's busiest ${o.busyPct === 99 ? 'hundredth' : 'tenth'} (volatility ≥ ${cut.toFixed(2)} bp a second).`;
  }
}
