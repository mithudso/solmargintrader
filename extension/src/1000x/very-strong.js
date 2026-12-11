/**
 * Very strong: a strong call that everything else the window reads agrees with (the owner, 2026-11-29).
 *
 * Five votes, each up, down or none: the call itself (strong only), the 5 second slope, the 10 second slope, the
 * chart's shape over the call's timeframe (scalp-shapes.js), and the crowd, the coin's ten best open 1000x positions
 * (crowd.js; mostly long or mostly short). The call is Very strong only when it is strong and all four others point
 * the same way. A vote with nothing to read (a slope still warming, a shape with no direction, no fresh crowd read)
 * is not agreement, so a missing input can only take Very strong away, never give it.
 *
 * Nothing here was measured before it was built: the crowd has no recording yet. VeryStrongScore keeps the window's
 * own live record of how each Very strong call turned out one timeframe later.
 *
 * Turn (the owner, 2026-11-29) is the other kind of strong call: one that marks a turn rather than extending a move. On the
 * recordings, counted from an entry 5 seconds late, these kept more of their move than calls that extended one, and Very
 * strong calls kept less (research/papers/SIGNAL-SHADOW.md, "By context"). A strong call is a Turn when any of these holds:
 * the slope over the 30 seconds before it is against it; the slope over the 30 seconds that ended 10 seconds before it is
 * against it; the chart was a range over the last 30 seconds; or the chart is a V in its last third over 10, 30 or 60
 * seconds (a V rebound with price back in the top third of its range for an up call, an inverted V in the bottom third for
 * a down call). A V in its last third that came out of the prior slope the other way was the best of these on the
 * recordings, and is marked as such. TurnScore keeps the live record, as for Very strong.
 *
 * Pure.
 */

import { strongSignal } from './scalp-auto.js';
import { crowdLean } from './crowd.js';
import { SHAPE_WINDOWS } from './scalp-shapes.js';

const SLOPE_WINDOWS = Object.freeze([5, 10]);
const toDirection = vote => vote === 1 ? 'up' : vote === -1 ? 'down' : null;

/** The shape window that matches a timeframe: the same length, or the longest one under it. */
export function shapeWindowFor(timeframe) {
  return SHAPE_WINDOWS.includes(timeframe) ? timeframe : [...SHAPE_WINDOWS].reverse().find(window => window <= timeframe) ?? SHAPE_WINDOWS[0];
}

/**
 * { direction: 'up' | 'down' | null, agree, parts: [{ key, label, vote }] }. `direction` is set only when every vote
 * agrees with a strong call. `agree` counts the votes with the call's direction (or, without a strong call, none).
 */
export function veryStrong({ call, slopes, shapes, crowd, timeframe, nowMs }) {
  const strong = strongSignal(call);
  const slope = window => toDirection((Array.isArray(slopes) ? slopes : []).find(row => row?.window === window && row.ready)?.slopeVote);
  const shapeWindow = shapeWindowFor(timeframe);
  const shape = (Array.isArray(shapes) ? shapes : []).find(row => row?.window === shapeWindow)?.direction ?? null;
  const parts = [
    { key: 'call', label: 'strong call', vote: strong },
    ...SLOPE_WINDOWS.map(window => ({ key: `slope${window}`, label: `${window} s slope`, vote: slope(window) })),
    { key: 'shape', label: `${shapeWindow} s shape`, vote: shape },
    { key: 'crowd', label: 'crowd', vote: crowdLean(crowd, nowMs) },
  ];
  const agree = strong ? parts.filter(part => part.vote === strong).length : 0;
  return { direction: strong && agree === parts.length ? strong : null, agree, of: parts.length, parts };
}

const sign = direction => direction === 'up' ? 1 : -1;
const V_WINDOWS = Object.freeze([10, 30, 60]);

/** A V in its last third for a call this way, over one window's shape (scalp-shapes.js shapeAt). */
function lateV(row, direction) {
  if (!row || row.position === null || row.position === undefined) return false;
  return direction === 'up' ? row.shape === 'v_rebound' && row.position > 2 / 3 : row.shape === 'inverted_v' && row.position < 1 / 3;
}

/**
 * { direction: 'up' | 'down' | null, reasons: [...], best }. `priorSlopeVote` is the sign (+1, -1, 0, or null when not
 * ready) of the slope over the 30 seconds that ended 10 seconds before now. `best` is a V in its last third coming out of
 * that prior slope the other way.
 */
export function turnRead({ call, slopes, shapes, priorSlopeVote }) {
  const strong = strongSignal(call);
  if (!strong) return { direction: null, reasons: [], best: false };
  const s = sign(strong), rows = Array.isArray(shapes) ? shapes : [];
  const trailing = (Array.isArray(slopes) ? slopes : []).find(row => row?.window === 30 && row.ready)?.slopeVote;
  const priorAgainst = priorSlopeVote === -s, shape30 = rows.find(row => row?.window === 30)?.shape;
  const vWindows = V_WINDOWS.filter(window => lateV(rows.find(row => row?.window === window), strong));
  const reasons = [
    ...(trailing === -s ? ['the 30 s slope is against it'] : []),
    ...(priorAgainst ? ['the 30 s before the last 10 went the other way'] : []),
    ...(shape30 === 'range' || shape30 === 'compression' ? ['it comes out of a 30 s range'] : []),
    ...(vWindows.length ? [`a V in its last third over ${vWindows.join(', ')} s`] : []),
  ];
  return { direction: reasons.length ? strong : null, reasons, best: priorAgainst && vWindows.length > 0 };
}

/**
 * The window's live record of Very strong (or Turn) calls, on two clocks: from the call, and from the entry, which starts
 * `delayS` seconds after it (the paper open delay: a trade on the call starts there, and on the recordings most of a
 * call's edge was gone by then; research/papers/SIGNAL-SHADOW.md). Each call that begins (the first second it shows, or
 * a turn the other way) is scored `horizon` seconds after each start. Seconds inside one run are not counted again. The
 * entry clock is the one a trade lives on.
 */
export class VeryStrongScore {
  // Also the record of Turn calls: the same scoring, a second instance.
  #pending = [];
  #last = null;
  #tally = { call: { hit: 0, miss: 0, flat: 0 }, entry: { hit: 0, miss: 0, flat: 0 } };

  #score(clock, from, to, direction) {
    const move = to - from, tally = this.#tally[clock];
    if (move === 0) tally.flat += 1;
    else if ((move > 0) === (direction === 'up')) tally.hit += 1;
    else tally.miss += 1;
  }

  /** One closed bar (time in seconds, close), the direction at it, the horizon and the entry delay, in seconds. */
  observe(bar, direction, horizon, delayS = 0) {
    if (!bar || !Number.isSafeInteger(bar.time) || !(bar.close > 0)) return;
    for (const entry of this.#pending) {
      if (entry.entryPrice === null && bar.time >= entry.time + entry.delayS) entry.entryPrice = bar.close;
      if (!entry.callDone && bar.time >= entry.time + horizon) { entry.callDone = true; this.#score('call', entry.price, bar.close, entry.direction); }
      if (!entry.entryDone && entry.entryPrice !== null && bar.time >= entry.time + entry.delayS + horizon) {
        entry.entryDone = true; this.#score('entry', entry.entryPrice, bar.close, entry.direction);
      }
    }
    this.#pending = this.#pending.filter(entry => !(entry.callDone && entry.entryDone));
    if (direction && direction !== this.#last) {
      const delay = Number.isInteger(delayS) && delayS >= 0 ? delayS : 0;
      this.#pending.push({ time: bar.time, price: bar.close, direction, delayS: delay, entryPrice: delay === 0 ? bar.close : null, callDone: false, entryDone: false });
    }
    this.#last = direction;
  }

  /** A feed break: calls waiting to be settled cannot be, and the run in progress is over. Counts are kept. */
  reset() { this.#pending = []; this.#last = null; }
  clear() { this.reset(); this.#tally = { call: { hit: 0, miss: 0, flat: 0 }, entry: { hit: 0, miss: 0, flat: 0 } }; }

  /** { call, entry }: each { hit, miss, flat, n, rate }; and how many calls are still waiting on either clock. */
  stats() {
    const read = ({ hit, miss, flat }) => ({ hit, miss, flat, n: hit + miss, rate: hit + miss ? hit / (hit + miss) : null });
    return { call: read(this.#tally.call), entry: read(this.#tally.entry), waiting: this.#pending.length };
  }
}
