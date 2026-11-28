/**
 * Auto entry and signal exits for the 1s scalp window, and the big-move timer.
 *
 * AutoTrader decides; it never touches the page. The window asks it once per closed bar what to do,
 * does the pressing through the same paths a hand press uses (entry-plan.js, exit-guard.js), and
 * reports back what happened. Anything it cannot explain stops it: it fails closed, never retries
 * an entry, and never opens a second trade while one is open or being opened.
 *
 * MoveTimer watches for a big move and runs a countdown. What it can honestly say is when to
 * look, not which way: see docs/JUPITER-1000X-SCALP.md and research/papers/LAG-STUDY.md.
 *
 * Pure. Callers pass the clock and the data.
 */

const finite = value => typeof value === 'number' && Number.isFinite(value);
const positive = value => finite(value) && value > 0;

export const AUTO_LIMITS = Object.freeze({
  maxTradesDefault: 3,
  maxTradesCeiling: 20,
  // After a close, no new entry for this long, so a flickering call cannot turn into a stream of trades.
  cooldownMs: 60_000,
});

/** The direction of a strong call ('up' or 'down'), or null for anything else, including a call still warming up. */
export function strongSignal(call) {
  return call?.ready === true && call.tier === 'strong' && (call.direction === 'up' || call.direction === 'down') ? call.direction : null;
}

const opposite = side => side === 'long' ? 'down' : 'up';

/** True when the call leans or is strong against a position: the first sign of a reversal not in its favour. */
export function reversalAgainst(call, side) {
  return call?.ready === true && (call.tier === 'strong' || call.tier === 'lean') && call.direction === opposite(side);
}

const clean = options => ({
  closeOnReversal: options?.closeOnReversal === true,
  closeOnOpposite: options?.closeOnOpposite === true,
  hasStop: options?.hasStop === true,
  maxTrades: options?.maxTrades,
});

/** Why these options cannot run in this mode, as a list of plain sentences; empty when they can. */
export function optionErrors(mode, options) {
  const errors = [], o = clean(options);
  if (!Number.isInteger(o.maxTrades) || o.maxTrades < 1 || o.maxTrades > AUTO_LIMITS.maxTradesCeiling) {
    errors.push(`Max trades must be a whole number from 1 to ${AUTO_LIMITS.maxTradesCeiling}.`);
  }
  const signalExit = o.closeOnReversal || o.closeOnOpposite;
  if (mode === 'paper' && !signalExit) errors.push('A paper trade has no stop loss, so turn a closing rule On or it would never end.');
  if (mode === 'live' && !signalExit && !o.hasStop) errors.push('A live auto trade needs a way out: a stop loss with Press Close chosen, or a closing rule turned On. Without one nothing would end the trade but the bust.');
  return errors;
}

export class AutoTrader {
  #mode = 'off';
  #options = clean({});
  #lastSignal = null;
  #position = null;
  #pending = false;
  #trades = 0;
  #lastCloseMs = null;
  #results = [];
  #log = [];
  #stopped = '';

  #note(event, detail, nowMs) {
    this.#log.push({ at: nowMs, event, ...detail });
    if (this.#log.length > 60) this.#log.shift();
  }

  /** Start waiting for the next strong call. A strong call that is already showing does not count: it must clear or turn first. */
  start({ mode, options, call, nowMs }) {
    if (mode !== 'paper' && mode !== 'live') return { ok: false, errors: ['Unknown auto mode.'] };
    if (this.#mode !== 'off') return { ok: false, errors: ['Auto is already running.'] };
    const errors = optionErrors(mode, options);
    if (this.#position || this.#pending) errors.push('A trade from this window is still open.');
    if (errors.length) return { ok: false, errors };
    this.#mode = mode;
    this.#options = clean(options);
    this.#lastSignal = strongSignal(call);
    this.#trades = 0;
    this.#lastCloseMs = null;
    this.#stopped = '';
    this.#note('started', { mode, ...this.#options }, nowMs);
    return { ok: true, errors: [] };
  }

  /**
   * Stop acting, entries and signal exits both. A trade that is open stays open: the window must say so, because a
   * trade with no stop loss then has no exit left.
   */
  stop(reason, nowMs) {
    if (this.#mode === 'off') return;
    this.#note('stopped', { reason, open: Boolean(this.#position) }, nowMs);
    this.#mode = 'off';
    this.#pending = false;
    this.#stopped = reason;
  }

  /** Change the exit options while running. Refused if the result would leave a trade with no way out. */
  update(options) {
    const merged = { ...this.#options, ...options };
    const errors = this.#mode === 'off' ? [] : optionErrors(this.#mode, merged);
    if (errors.length) return { ok: false, errors };
    this.#options = clean(merged);
    return { ok: true, errors: [] };
  }

  get mode() { return this.#mode; }
  get position() { return this.#position ? { ...this.#position } : null; }
  get busy() { return this.#pending || Boolean(this.#position); }

  /**
   * One closed bar. `block` is why an entry could not be pressed right now ('' when it could).
   * Returns { type: 'open', side, paper } or { type: 'close', reason } or null.
   */
  onCall({ call, nowMs, block = '' }) {
    if (this.#mode === 'off') return null;
    const signal = strongSignal(call), fresh = signal !== null && signal !== this.#lastSignal;
    this.#lastSignal = signal;
    const position = this.#position;
    if (position) {
      if (position.closing) return null;
      const against = opposite(position.side);
      let reason = null;
      if (this.#options.closeOnOpposite && signal === against) reason = 'opposite';
      else if (this.#options.closeOnReversal && reversalAgainst(call, position.side)) reason = 'reversal';
      if (!reason) return null;
      position.closing = true;
      this.#note('close-signal', { reason, side: position.side }, nowMs);
      return { type: 'close', reason };
    }
    if (!fresh || this.#pending) return null;
    if (this.#trades >= this.#options.maxTrades) {
      this.stop(`reached its limit of ${this.#options.maxTrades} trade${this.#options.maxTrades === 1 ? '' : 's'}`, nowMs);
      return null;
    }
    if (this.#lastCloseMs !== null && nowMs - this.#lastCloseMs < AUTO_LIMITS.cooldownMs) {
      this.#note('skipped', { signal, why: 'cooling down after the last trade' }, nowMs);
      return null;
    }
    if (block) { this.#note('skipped', { signal, why: block }, nowMs); return null; }
    this.#pending = true;
    this.#note('entry-signal', { signal }, nowMs);
    return { type: 'open', side: signal === 'up' ? 'long' : 'short', paper: this.#mode === 'paper' };
  }

  /** The trade is open: for a live trade, the position was listed with its real entry price. */
  opened({ side, price, nowMs }) {
    if (!['long', 'short'].includes(side) || !positive(price)) return false;
    this.#pending = false;
    this.#position = { side, entry: price, atMs: nowMs, closing: false };
    this.#trades += 1;
    this.#note('opened', { side, price }, nowMs);
    return true;
  }

  /** A close signal could not be acted on this second (no fresh price): let the next bar raise it again. */
  retryClose() {
    if (this.#position) this.#position.closing = false;
  }

  /** The entry did not happen (or its outcome is unknown). Auto stops: it never retries, and never guesses. */
  entryFailed(reason, nowMs) {
    this.#pending = false;
    this.stop(`the entry did not go through (${reason})`, nowMs);
  }

  /** The trade has ended. `price` is the last price seen, so a live result is an estimate. */
  closed({ price, nowMs, reason = null }) {
    const position = this.#position;
    if (!position) return null;
    this.#position = null;
    this.#lastCloseMs = nowMs;
    const bp = positive(price) ? (position.side === 'long' ? 1 : -1) * (price / position.entry - 1) * 1e4 : null;
    const result = { side: position.side, entry: position.entry, exit: positive(price) ? price : null, bp, reason, paper: this.#mode === 'paper', atMs: nowMs, heldMs: nowMs - position.atMs };
    this.#results.push(result);
    if (this.#results.length > 50) this.#results.shift();
    this.#note('closed', { reason, bp }, nowMs);
    return result;
  }

  /** A short line for the window. */
  status() {
    const o = this.#options, left = `${this.#trades}/${o.maxTrades}`;
    if (this.#mode === 'off') return this.#stopped ? `Auto stopped: ${this.#stopped}.` : 'Auto is off.';
    const mode = this.#mode === 'paper' ? 'Paper' : 'LIVE';
    if (this.#pending) return `${mode}: opening a trade…`;
    if (this.#position) {
      const p = this.#position;
      return `${mode}: ${p.side} open from ${p.entry}${p.closing ? ', closing now' : ''}. Trades ${left}.`;
    }
    return `${mode}: waiting for the next strong call. Trades ${left}.`;
  }

  summary() {
    const done = this.#results.filter(r => r.bp !== null);
    return { n: done.length, wins: done.filter(r => r.bp > 0).length, bp: done.reduce((sum, r) => sum + r.bp, 0) };
  }

  snapshot() {
    return { mode: this.#mode, options: { ...this.#options }, position: this.position, pending: this.#pending, trades: this.#trades,
      results: this.#results.map(r => ({ ...r })), log: this.#log.map(e => ({ ...e })), stopped: this.#stopped };
  }
}

/** The timeframes the window offers: how far ahead a call looks, and the length of the timer's move, countdown and window. */
export const TIMEFRAMES = Object.freeze([15, 20, 30]);

export const MOVE_LIMITS = Object.freeze({
  // The defaults, for the 30 second timeframe. The move, the countdown and the window all take the chosen timeframe.
  windowS: 30,
  // The usual noise is measured on the bars before the move, never on the move itself.
  sigmaBars: 600,
  minSigmaBars: 300,
  // After a window closes, no new timer for this long.
  lockMs: 60_000,
  kDefault: 4,
  kMin: 2,
  kMax: 10,
  // Median of |N(0,1)|: the size of the middle 30 second move, in sigmas.
  medianAbs: 0.6745,
});

/**
 * A big move is a move over one timeframe (30 seconds unless chosen otherwise) of k times the usual noise over that
 * time. It starts a countdown of one timeframe to the moment the move's followers are expected, then holds a window
 * of one timeframe open and scores it afterwards.
 * Direction is not predicted: the study found the next minute moves 1.3 to 2 times as far, either way.
 */
export class MoveTimer {
  #k = MOVE_LIMITS.kDefault;
  #windowS = MOVE_LIMITS.windowS;
  #phase = 'idle';
  #trigger = null;
  #dueMs = 0;
  #untilMs = 0;
  #startPrice = null;
  #typicalBp = null;
  #lockUntilMs = 0;
  #last = null;
  #tally = { n: 0, bigger: 0 };

  get threshold() { return this.#k; }

  setThreshold(k) {
    if (!finite(k) || k < MOVE_LIMITS.kMin || k > MOVE_LIMITS.kMax) return false;
    this.#k = k;
    return true;
  }

  get timeframe() { return this.#windowS; }

  /** Change the timeframe. Anything under way is dropped: its countdown and scoring were for the other length. */
  setTimeframe(seconds) {
    if (!TIMEFRAMES.includes(seconds)) return false;
    this.#windowS = seconds;
    this.reset();
    // Scored against a different length: counts from the other timeframe would not mean the same.
    this.#tally = { n: 0, bigger: 0 };
    this.#last = null;
    return true;
  }

  /** Closed bars so far (oldest first, each with a `close`). Returns 'triggered' on the bar that starts a countdown. */
  onBars(bars, nowMs) {
    if (this.#phase !== 'idle' || nowMs < this.#lockUntilMs) return null;
    const W = this.#windowS, last = bars.length - 1;
    if (last < W + MOVE_LIMITS.minSigmaBars) return null;
    const close = i => bars[i].close;
    if (![close(last), close(last - W)].every(positive)) return null;
    const move = Math.log(close(last) / close(last - W)) * 1e4;
    const end = last - W, from = Math.max(1, end - MOVE_LIMITS.sigmaBars + 1), returns = [];
    for (let i = from; i <= end; i++) {
      if (!positive(close(i)) || !positive(close(i - 1))) return null;
      returns.push(Math.log(close(i) / close(i - 1)) * 1e4);
    }
    if (returns.length < MOVE_LIMITS.minSigmaBars) return null;
    const mean = returns.reduce((s, v) => s + v, 0) / returns.length;
    const sd = Math.sqrt(returns.reduce((s, v) => s + (v - mean) ** 2, 0) / (returns.length - 1));
    if (!(sd > 0)) return null;
    const z = move / (sd * Math.sqrt(W));
    if (Math.abs(z) < this.#k) return null;
    this.#trigger = { atMs: nowMs, dir: move > 0 ? 'up' : 'down', bp: move, z, sigmaBp: sd };
    this.#dueMs = nowMs + this.#windowS * 1000;
    this.#phase = 'counting';
    return 'triggered';
  }

  /** Move the clock. Returns 'open' when the window starts and 'done' when it has been scored. */
  step({ nowMs, price }) {
    if (this.#phase === 'counting' && nowMs >= this.#dueMs) {
      if (!positive(price)) { this.#abandon(nowMs, 'no price'); return 'done'; }
      this.#phase = 'open';
      this.#untilMs = nowMs + this.#windowS * 1000;
      this.#startPrice = price;
      this.#typicalBp = MOVE_LIMITS.medianAbs * this.#trigger.sigmaBp * Math.sqrt(this.#windowS);
      return 'open';
    }
    if (this.#phase === 'open' && nowMs >= this.#untilMs) {
      if (!positive(price)) { this.#abandon(nowMs, 'no price'); return 'done'; }
      const moved = Math.abs(Math.log(price / this.#startPrice)) * 1e4, bigger = moved > this.#typicalBp;
      this.#tally.n += 1;
      if (bigger) this.#tally.bigger += 1;
      this.#last = { movedBp: moved, typicalBp: this.#typicalBp, bigger, trigger: { ...this.#trigger } };
      this.#finish(nowMs);
      return 'done';
    }
    return null;
  }

  #abandon(nowMs, why) {
    this.#last = { abandoned: why, trigger: { ...this.#trigger } };
    this.#finish(nowMs);
  }

  #finish(nowMs) {
    this.#phase = 'idle';
    this.#lockUntilMs = nowMs + MOVE_LIMITS.lockMs;
    this.#trigger = null;
    this.#startPrice = null;
  }

  /** Forget a countdown when the price stream breaks: bars across a gap prove nothing. */
  reset() {
    this.#phase = 'idle'; this.#trigger = null; this.#startPrice = null; this.#lockUntilMs = 0;
  }

  snapshot(nowMs) {
    const remainingMs = this.#phase === 'counting' ? Math.max(0, this.#dueMs - nowMs) : this.#phase === 'open' ? Math.max(0, this.#untilMs - nowMs) : null;
    return { phase: this.#phase, threshold: this.#k, timeframe: this.#windowS, trigger: this.#trigger ? { ...this.#trigger } : null, remainingMs,
      last: this.#last ? { ...this.#last } : null, tally: { ...this.#tally } };
  }
}
