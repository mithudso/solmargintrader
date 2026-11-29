/**
 * The shape of the recent chart, on 1 second bars, over the last 5, 10, 15, 20, 30 and 60 seconds.
 *
 * A port of the shape-aware study's detector (research/scripts/shape_study.py detect_shapes; research/papers/
 * SHAPE-AWARE-SPOT.md), applied to the scalp window's own bars at each window instead of 48 hourly candles (the owner,
 * 2026-11-29). Each label is an observed geometry of the bars up to now, never a later pivot:
 *
 *   range        path efficiency (net move / total movement) under 0.25
 *   trend_up/down  efficiency 0.25 or more; the net move gives the direction
 *   v_rebound    first half fell and second half rose, each more than twice the window's one-bar noise, and price back above a third of the range
 *   inverted_v   the mirror
 *   bowl / cap   a parabola fits the log closes (R² >= 0.80, bend >= 0.15 of the noise) with its turn inside the window
 *   compression  the fitted highs fall and lows rise, the band narrowing to 10% to 65% of its start
 *
 * Later rules win: compression over bowl or cap, over V or inverted V, over trend or range. A parity test checks this
 * port against the Python detector on recorded bars. The study's detector needs 12 bars; the 5 and 10 second windows
 * here run the same arithmetic on fewer, which the owner asked for, and their labels are noisier for it.
 *
 * Pure.
 */

import { SCALP_SHAPES } from './scalp-shapes-data.js';

export { SCALP_SHAPES };
export const SHAPE_WINDOWS = Object.freeze([5, 10, 15, 20, 30, 60]);
export const SHAPE_LABELS = Object.freeze(['unknown', 'range', 'trend_up', 'trend_down', 'v_rebound', 'inverted_v', 'bowl', 'cap', 'compression']);
// The way each shape points, as geometry: a rise, a turn up and a bowl point up; their mirrors down; the rest nowhere.
export const SHAPE_DIRECTION = Object.freeze({ trend_up: 'up', v_rebound: 'up', bowl: 'up', trend_down: 'down', inverted_v: 'down', cap: 'down' });
export const SHAPE_TEXT = Object.freeze({ unknown: 'warming', range: 'range', trend_up: 'trend up', trend_down: 'trend down', v_rebound: 'V rebound',
  inverted_v: 'inverted V', bowl: 'bowl', cap: 'cap', compression: 'compression' });

/** Least squares of `y` on a fixed design over x = linspace(-1, 1, n): [x², x, 1] (degree 2) or [x, 1] (degree 1). */
function fit(y, degree) {
  const n = y.length, xs = Array.from({ length: n }, (_, i) => n === 1 ? 0 : -1 + 2 * i / (n - 1));
  const cols = degree === 2 ? [x => x * x, x => x, () => 1] : [x => x, () => 1], k = cols.length;
  const ata = Array.from({ length: k }, () => new Array(k).fill(0)), aty = new Array(k).fill(0);
  for (let i = 0; i < n; i++) {
    const row = cols.map(f => f(xs[i]));
    for (let r = 0; r < k; r++) { aty[r] += row[r] * y[i]; for (let c = 0; c < k; c++) ata[r][c] += row[r] * row[c]; }
  }
  const beta = solve(ata, aty);
  if (!beta) return null;
  let sum = 0, squares = 0;
  for (const v of y) { sum += v; squares += v * v; }
  let explained = 0;
  for (let r = 0; r < k; r++) for (let c = 0; c < k; c++) explained += beta[r] * ata[r][c] * beta[c];
  const total = Math.max(squares - sum * sum / n, 0), residual = Math.max(squares - explained, 0);
  return { beta, r2: Math.min(1, Math.max(0, 1 - residual / Math.max(total, 1e-12))) };
}

/** Gaussian elimination with partial pivoting; null when the system is singular. */
function solve(a, b) {
  const n = b.length, m = a.map((row, i) => [...row, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(m[r][c]) > Math.abs(m[p][c])) p = r;
    if (Math.abs(m[p][c]) < 1e-15) return null;
    [m[c], m[p]] = [m[p], m[c]];
    for (let r = 0; r < n; r++) {
      if (r === c) continue;
      const f = m[r][c] / m[c][c];
      for (let j = c; j <= n; j++) m[r][j] -= f * m[c][j];
    }
  }
  return m.map((row, i) => row[n] / row[i]);
}

const std = values => {
  const mean = values.reduce((s, v) => s + v, 0) / values.length;
  return Math.sqrt(values.reduce((s, v) => s + (v - mean) ** 2, 0) / (values.length - 1));
};

/**
 * The shape of the last `window` bars (oldest first, each with high, low and close), or { shape: 'unknown' } while there
 * are too few. Also returns where price sits in the window's range and the path efficiency, as the study's detector does.
 */
export function shapeAt(bars, window) {
  const unknown = { shape: 'unknown', direction: null, position: null, efficiency: null };
  // One bar more than the window: the one-bar noise needs the move into the window's first bar.
  if (!Array.isArray(bars) || !Number.isInteger(window) || window < 5 || bars.length < window + 1) return unknown;
  const span = bars.slice(-(window + 1));
  if (!span.every(bar => bar.close > 0 && bar.high > 0 && bar.low > 0)) return unknown;
  const all = span.map(bar => Math.log(bar.close)), p = all.slice(1);
  const W = window, last = W - 1;
  const quad = fit(p, 2), hp = fit(span.slice(1).map(bar => Math.log(bar.high)), 1), lp = fit(span.slice(1).map(bar => Math.log(bar.low)), 1);
  if (!quad || !hp || !lp) return unknown;
  const [a, b] = quad.beta, r2 = quad.r2;
  const close = span.at(-1).close;
  const high = Math.max(...span.slice(1).map(bar => bar.high)), low = Math.min(...span.slice(1).map(bar => bar.low));
  const position = high > low ? Math.min(1, Math.max(0, (close - low) / (high - low))) : 0.5;
  let path = 0;
  for (let i = 1; i <= last; i++) path += Math.abs(p[i] - p[i - 1]);
  const net = p[last] - p[0];
  const efficiency = path > 0 ? Math.abs(net) / path : 0;
  const mid = Math.floor(W / 2);
  const left = p[last - mid] - p[0], right = p[last] - p[last - mid];
  const rv = std(all.slice(1).map((v, i) => v - all[i]));
  const bend = Math.abs(a) / Math.max(rv * Math.sqrt(W), 1e-12);
  const vertex = Math.abs(2 * a) > 1e-12 ? -b / (2 * a) : NaN;
  const [hs, hi] = hp.beta, [ls, li] = lp.beta;
  const startWidth = (hi - hs) - (li - ls), endWidth = (hi + hs) - (li + ls);
  const contraction = endWidth / Math.max(startWidth, 1e-12);
  const wedge = hs < 0 && ls > 0 && endWidth > 0 && contraction < 0.65 && contraction > 0.1;
  const inside = vertex > -0.8 && vertex < 0.8;
  let shape = efficiency < 0.25 ? 'range' : net > 0 ? 'trend_up' : net < 0 ? 'trend_down' : 'unknown';
  if (left < -2 * rv && right > 2 * rv && position > 0.35) shape = 'v_rebound';
  if (left > 2 * rv && right < -2 * rv && position < 0.65) shape = 'inverted_v';
  if (a > 0 && r2 >= 0.8 && bend >= 0.15 && inside) shape = 'bowl';
  if (a < 0 && r2 >= 0.8 && bend >= 0.15 && inside) shape = 'cap';
  if (wedge) shape = 'compression';
  return { shape, direction: SHAPE_DIRECTION[shape] ?? null, position, efficiency };
}

/** Every window's shape at once, in SHAPE_WINDOWS order. */
export const readShapes = bars => SHAPE_WINDOWS.map(window => ({ window, ...shapeAt(bars, window) }));

/**
 * What the recording says followed this shape over this window: { up, n, bp } for the next `window` seconds, or null when
 * it was not seen often enough to quote (scalp-shapes-data.js).
 */
export function recordedAfter(window, shape) {
  const row = SCALP_SHAPES.measured?.[String(window)]?.[shape];
  return row && row.independent >= SCALP_SHAPES.min_independent ? row : null;
}
