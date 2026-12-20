/** Session-only directional changes in an identified Pyth stream. No bar
 * backfill, learner state, trade signals or callbacks into the order path. */
import { oracleIdentity } from './oracle-model.js';
import { LIVE_ORACLE } from './oracle-live-model.js';

export const SWING_STEPS = Object.freeze([3, 5, 10, 20]);
const MAX_AGE = LIVE_ORACLE.graceMs;
const HISTORY = 8;
const move = (from, to) => (to - from) / from * 10_000;
const atLevel = (price, bp) => price + price * (bp / 10_000);

function fresh(tick, now) {
  return tick && Number.isSafeInteger(now) && now <= 8.64e15
    && Number.isFinite(tick.price) && tick.price > 0
    && Number.isFinite(tick.exchangeMs) && tick.exchangeMs >= 0
    && Number.isFinite(tick.receivedMs) && tick.exchangeMs <= tick.receivedMs
    && tick.receivedMs <= now && now - tick.exchangeMs <= MAX_AGE;
}

export class PriceSwings {
  #symbol;
  #bp;
  #source;
  #last;
  #low;
  #high;
  #history;
  #reason;

  constructor(symbol, bp = SWING_STEPS[0]) {
    if (!SWING_STEPS.includes(bp)) throw new RangeError('Unsupported swing threshold');
    this.#symbol = symbol;
    this.#bp = bp;
    this.reset();
  }

  reset(reason = 'Waiting for fresh quotes') {
    this.#last = this.#high = this.#low = this.#source = null;
    this.#history = [];
    this.#reason = reason;
  }

  setThreshold(bp, now) {
    if (!SWING_STEPS.includes(bp)) throw new RangeError('Unsupported swing threshold');
    if (bp === this.#bp) return;
    this.#bp = bp;
    const last = this.#last, source = this.#source;
    this.reset();
    if (fresh(last, now)) this.#seed(last, source);
  }

  #seed(tick, source) {
    this.#source = source;
    this.#last = this.#high = this.#low = tick;
    this.#history = [];
  }

  observe(snapshot, now) {
    if (snapshot?.streamStatus !== 'live') return this.reset();
    let identity;
    try { identity = oracleIdentity(snapshot); }
    catch { return this.reset('Price source unavailable'); }
    if (identity.market !== this.#symbol) return this.reset('Market changed');
    const quote = snapshot.quote;
    if (!fresh(quote, now)) return this.reset('Waiting for a current price');
    const { price, exchangeMs, receivedMs } = quote;
    const last = this.#last;
    const tick = { price, exchangeMs, receivedMs };
    if (!last || identity.source !== this.#source) return this.#seed(tick, identity.source);
    // A history refresh can republish a snapshot. It must never advance the
    // swing or refresh an old receipt. Reject conflicting observations.
    if (exchangeMs === last.exchangeMs && price === last.price) return;
    if (exchangeMs <= last.exchangeMs || receivedMs < last.receivedMs) return this.reset('Quote order changed');
    if (exchangeMs - last.exchangeMs > MAX_AGE || receivedMs - last.receivedMs > MAX_AGE)
      return this.#seed(tick, identity.source);
    this.#last = tick;
    if (price > this.#high.price) this.#high = tick;
    if (price < this.#low.price) this.#low = tick;

    // While finding the first leg, both turns are possible. Thereafter the
    // last confirmed kind determines which extreme may be confirmed next.
    const previous = this.#history[0];
    const low = previous?.kind !== 'low' && price > this.#low.price && price >= atLevel(this.#low.price, this.#bp);
    const high = previous?.kind !== 'high' && price < this.#high.price && price <= atLevel(this.#high.price, -this.#bp);
    if (!low && !high) return;
    const pivot = low ? this.#low : this.#high;
    const legBp = previous ? move(previous.price, pivot.price) : null;
    if (legBp !== null && !Number.isFinite(legBp)) return this.reset('Price range unavailable');
    // Alternation puts the last comparable high or low two pivots back.
    const peer = this.#history[1];
    const comparison = !peer ? null : pivot.price > peer.price ? 'Higher' : pivot.price < peer.price ? 'Lower' : 'Equal';
    this.#history.unshift(Object.freeze({
      comparison,
      kind: low ? 'low' : 'high', price: pivot.price, at: pivot.exchangeMs,
      confirmedAt: exchangeMs, receivedAt: receivedMs, confirmationPrice: price, legBp,
      durationMs: previous ? pivot.exchangeMs - previous.at : null,
    }));
    if (this.#history.length > HISTORY) this.#history.pop();
    this.#high = this.#low = tick;
  }

  read(now) {
    if (this.#last && !fresh(this.#last, now)) this.reset('Quote expired · waiting for fresh prices');
    const base = { bp: this.#bp, history: this.#history.slice() };
    if (!this.#last) return { ...base, state: 'waiting', reason: this.#reason };
    const latest = this.#history[0];
    const { price, exchangeMs } = this.#last;
    if (!latest) return { ...base, state: 'tracking', low: this.#low.price, high: this.#high.price };
    const up = latest.kind === 'low', extreme = up ? this.#high : this.#low;
    const legBp = move(latest.price, price);
    const retraceBp = Math.abs(move(extreme.price, price));
    const level = atLevel(extreme.price, up ? -this.#bp : this.#bp);
    if (![legBp, retraceBp, level].every(Number.isFinite) || level <= 0) {
      this.reset('Price range unavailable');
      return this.read(now);
    }
    return { ...base, state: up ? 'up' : 'down', legBp, elapsedMs: exchangeMs - latest.at,
      forming: { kind: up ? 'high' : 'low', price: extreme.price, at: extreme.exchangeMs },
      retraceBp, level };
  }
}
