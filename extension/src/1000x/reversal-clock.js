/**
 * Paper only. Reproduce the registered Jupiter Classic 1,000× reversal study
 * on one uninterrupted oracle stream per asset. See research.jump_reversal.
 * Clock values are UTC milliseconds. Net is percent of one independent stake.
 * This study's terms are separate from the historical Auto paper payout.
 */
const SECOND = 1_000, MINUTE = 60_000;
const CURVE = 1983979 / 7259685000;
const RATE = 0.97 * 900;
const EVEN_BP = 0.2 + 10_000 * (0.1 + Math.sqrt(0.01 + 4 * RATE * 0.1 * CURVE)) / (2 * RATE);
const move = (price, base) => (price / base - 1) * 10_000;

// The first mark in history is the last one at or before the trailing
// minute. The impulse is still outside the buffer when this is calculated.
function localRms(history) {
  if (history.length < 30 || history.at(-1).at - history[0].at < MINUTE) return null;
  let squares = 0;
  for (let i = 1; i < history.length; i++) squares += move(history[i].price, history[i - 1].price) ** 2;
  return Math.sqrt(squares / (history.length - 1));
}

function observeJump(jump, observation) {
  const { at, received, start, price, sign, bp, rms, marks } = jump;
  const decision = received + observation * SECOND;
  // The mark that advances the clock to the decision has not been appended.
  const last = marks.at(-1);
  const prior = marks.findLast(q => q.received < decision - SECOND);
  if (!prior || decision - last.at > SECOND || decision - SECOND - prior.at > SECOND) return null;
  let peak = 0;
  for (const q of marks) peak = Math.max(peak, sign * move(q.price, price));
  const progress = sign * move(last.price, price);
  const features = [bp, sign, rms, progress, peak - progress, sign * move(last.price, prior.price)];
  if (!features.every(Number.isFinite)) return null;
  const halfway = (start + price) / 2;
  const retraced = marks.some(q => sign * (q.price - halfway) <= 0);
  return { type: 'decision', at, received, observation, decision, decision_at: last.at,
    decision_price: last.price, start, price, bp, sign, features, retraced };
}

// Classic study terms as of 2026-12-20, continuous stake units.
// https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees.md
// https://docs.jup.ag/user-docs/trade/1000x/trading.md
export function bustBp(leverage = 1000) {
  return [500, 600, 700, 800, 900, 1000].includes(leverage) ? 10_000 / leverage - 3 : null;
}

export function adjusted(bp, leverage = 1000) {
  if (!Number.isFinite(bp) || bustBp(leverage) === null) return null;
  const d = Math.max(bp / 10_000 - 0.00002, 0);
  return Math.min(30, 0.9 * leverage * d * d / (d + CURVE));
}

/** One mark only. A path must stop permanently at its first bust or profit cap. */
export function classicNet(bp, leverage = 1000) {
  const distance = bustBp(leverage);
  if (!Number.isFinite(bp) || distance === null) return null;
  if (bp <= -distance + 1e-9) return -100;
  const fee = leverage / 100;
  if (bp <= 0) return (bp - 1) * fee;
  const g = adjusted(bp, leverage);
  const winFee = 0.03 * g + 0.01 * (Math.max(g - 3, 0) + Math.max(g - 5, 0) + Math.max(g - 7, 0));
  return (g - winFee) * 100 - fee;
}

// Observe the first price at or after each deadline. On an adverse
// fill, recompute all barriers from that worse price, including the exit.
function simulate(marks, decision, side, delay, slipBp = 0) {
  const first = marks.findIndex(q => q.at >= decision + delay);
  if (first < 0) return null;
  const open = marks[first], eligible = open.at + 15 * SECOND;
  const last = marks.findIndex(q => q.at >= eligible + delay);
  if (last < 0) return null;
  const slip = side * slipBp / 10_000;
  const entry = open.price * (1 + slip), exit = marks[last].price * (1 - slip);
  const finalBp = side * move(exit, entry);
  if (!Number.isFinite(finalBp)) return null;
  let mfe = 0, mae = 0;
  for (let i = first; i <= last; i++) {
    const bp = i === last ? finalBp : side * move(marks[i].price, entry);
    if (!Number.isFinite(bp)) return null;
    mfe = Math.max(mfe, bp);
    mae = Math.max(mae, -bp);
    const bust = bp <= -bustBp() + 1e-9;
    if (bust || adjusted(bp) >= 30 || i === last) {
      return { entry_at: open.at, eligible_close_at: eligible, close_at: marks[last].at, entry,
        exit_mark: exit, mark_bp: finalBp, net: classicNet(bp), bust: Number(bust),
        seconds_to_bust: bust ? (marks[i].at - open.at) / SECOND : null,
        early_bust: Number(bust && marks[i].at <= eligible), mfe_bp: mfe, mae_bp: mae,
        touch_even: mfe > EVEN_BP + 1e-9 };
    }
  }
  return null;
}

function outcome(jump, observation) {
  const { at, received, start, price, sign, marks } = jump;
  const decision = received + observation * SECOND;
  const base = simulate(marks, decision, -sign, 2_000);
  const fast = simulate(marks, decision, -sign, 1_000);
  const slow = simulate(marks, decision, -sign, 5_000);
  const slipped = simulate(marks, decision, -sign, 2_000, 0.5);
  if (!base || !fast || !slow || !slipped) return null;
  // The duration is independent of the trade. A hit at the limit and no
  // hit both score 30 seconds, distinguished by the censoring flag.
  const halfway = (start + price) / 2;
  const hit = marks.find(q => q.received <= decision + 30_000 && sign * (q.price - halfway) <= 0);
  return { type: 'outcome', at, observation, decision, ...base,
    remaining_sec: hit ? Math.max(0, hit.received - decision) / SECOND : 30, censored: !hit,
    net_fast: fast.net, net_slow: slow.net, net_slip: slipped.net };
}

export class ReversalClock {
  #history = [];
  #last = null;
  #until = 0;
  #jump = null;

  /** Readiness is based on elapsed oracle time, never on a wall-clock timeout. */
  status() {
    const last = this.#history.at(-1)?.at;
    const span = last === undefined ? 0 : last - this.#history[0].at;
    return {
      warmup: Math.max(0, Math.ceil((MINUTE - span) / SECOND)),
      cooldown: last === undefined ? 0 : Math.max(0, Math.ceil((this.#until - last) / SECOND)),
      observing: this.#jump !== null,
    };
  }

  #cancel(reason) {
    const jump = this.#jump;
    this.#jump = null;
    return { type: 'cancel', at: jump.at, reason };
  }

  /** A lost path cannot be filled in. Keep the cooldown and clock high-water mark. */
  interrupt(reason = 'Quote stream interrupted') {
    this.#history = [];
    return this.#jump ? [this.#cancel(reason)] : [];
  }

  #advance(mark, events) {
    const jump = this.#jump;
    const observation = jump.next;
    if (observation && mark.received >= jump.received + observation * SECOND) {
      const signal = observeJump(jump, observation);
      if (signal) {
        events.push(signal);
        jump.observations.push(observation);
      } else if (observation === 3) {
        // Both arms use the original three-second cohort.
        events.push(this.#cancel('Stale three-second observation'));
        return;
      } else {
        events.push({ type: 'cancel', at: jump.at, observation, reason: 'Stale six-second observation' });
      }
      jump.next = observation === 3 ? 6 : null;
    }
    jump.marks.push(mark);
    if (mark.at < jump.at + MINUTE) return;
    const settled = jump.observations.map(sec => outcome(jump, sec));
    if (settled.every(Boolean)) {
      events.push(...settled);
      this.#jump = null;
    } else events.push(this.#cancel('Unusable price path'));
  }

  /** Supply each raw oracle update once in receipt order. Never supply synthetic bars. */
  observe(quote) {
    const { at, received, price } = quote ?? {};
    const last = this.#last;
    if (!Number.isSafeInteger(at) || at < 0 || !Number.isSafeInteger(received)
        || received < at || received - at > SECOND || received > Number.MAX_SAFE_INTEGER - MINUTE
        || !Number.isFinite(price) || price <= 0 || (last && (at <= last.at || received < last.received))) {
      return this.interrupt('Invalid or out-of-order quote');
    }
    const events = last && at - last.at > SECOND ? this.interrupt('Gap in oracle marks') : [];
    const mark = { at, received, price };
    if (this.#jump) this.#advance(mark, events);
    const history = this.#history, prior = history.at(-1);
    if (prior && at >= this.#until) {
      const change = move(price, prior.price);
      if (Math.abs(change) >= 3 - 1e-9) {
        // Reserve the interval even when the earlier history is insufficient
        // or the future path later breaks. Never substitute a later crossing.
        this.#until = at + MINUTE;
        const rms = localRms(history);
        if (Number.isFinite(rms) && Number.isFinite(change)) {
          this.#jump = { ...mark, start: prior.price, sign: Math.sign(change), bp: Math.abs(change),
            rms, marks: [mark], next: 3, observations: [] };
        } else events.push({ type: 'cancel', at, reason: 'Missing pre-jump volatility' });
      }
    }
    history.push(mark);
    while (history.length > 1 && history[1].at <= at - MINUTE) history.shift();
    this.#last = mark;
    return events;
  }
}
