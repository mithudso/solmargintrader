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

/**
 * The window's live record of Very strong calls: each one that begins (the first second it shows, or a turn the other
 * way) is scored against the price one timeframe later. Seconds inside one run are not counted again.
 */
export class VeryStrongScore {
  #pending = [];
  #last = null;
  #tally = { hit: 0, miss: 0, flat: 0 };

  /** One closed bar (time in seconds, close) and the Very strong direction at it. */
  observe(bar, direction, horizon) {
    if (!bar || !Number.isSafeInteger(bar.time) || !(bar.close > 0)) return;
    for (const entry of this.#pending) {
      if (entry.settled || bar.time < entry.time + horizon) continue;
      entry.settled = true;
      const move = bar.close - entry.price;
      if (move === 0) this.#tally.flat += 1;
      else if ((move > 0) === (entry.direction === 'up')) this.#tally.hit += 1;
      else this.#tally.miss += 1;
    }
    this.#pending = this.#pending.filter(entry => !entry.settled);
    if (direction && direction !== this.#last) this.#pending.push({ time: bar.time, price: bar.close, direction, settled: false });
    this.#last = direction;
  }

  /** A feed break: calls waiting to be settled cannot be, and the run in progress is over. Counts are kept. */
  reset() { this.#pending = []; this.#last = null; }
  clear() { this.reset(); this.#tally = { hit: 0, miss: 0, flat: 0 }; }
  stats() { const { hit, miss, flat } = this.#tally; return { hit, miss, flat, n: hit + miss, rate: hit + miss ? hit / (hit + miss) : null, waiting: this.#pending.length }; }
}
