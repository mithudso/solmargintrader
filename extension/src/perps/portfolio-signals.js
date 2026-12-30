import { aggregateMinutes } from './strategies.js';

export const SYMBOLS = Object.freeze(['BTC', 'ETH', 'SOL', 'HYPE', 'ZEC']);
export const STEPS = [600, 900];
const families = [
  ['channel', 'Price Channel', 'Long at the highest high of 20 closed bars, short at the lowest low. Each side fires once per interval.'],
  ['volty', 'ATR breakout', 'Long or short 1.5 times the 10-bar mean true range above or below the last close. Each side fires once per interval.'],
  ['sma', 'SMA crossover', 'Long when SMA 9 crosses above SMA 18 and short on a cross below.'],
  ['macd', 'MACD', 'Long when MACD 8/17 crosses above its 6-bar signal EMA and short on a cross below. EMAs start at the first of 32 bars.'],
  ['rsi', 'RSI reversal', 'Long when 14-bar simple RSI recovers above 30 and short when it falls below 70.'],
  ['bands', 'Bollinger reclaim', 'Long when the close returns inside the lower 20-bar, two-deviation band and short on re-entry below the upper band.'],
  ['pullback', 'EMA trend pullback', 'Long on a close back above EMA 9 while EMA 9 is above EMA 21. Short on the opposite setup. Both use 32 bars.'],
  ['squeeze', 'Range expansion', 'Long on a close above the prior 12 highs or short below 12 lows when the last true range exceeds 1.5 times its prior 10-bar mean.'],
];

export const RULES = Object.freeze(families.flatMap(([kind, family, description]) =>
  STEPS.flatMap(step => [false, true].map(bracket => Object.freeze({
    id: kind + '-' + step + (bracket ? '-guard' : '-flip'), kind, family, step,
    name: family + ' · ' + step / 60 + 'm · ' + (bracket ? '3% / 1.5%' : 'Signal'),
    description: description + ' Reverse on an opposite signal.' + (bracket ? ' Exit at +3% or −1.5% price movement if earlier.' : ' No fixed stop or target.'),
    tp: bracket ? 3 : 0, sl: bracket ? 1.5 : 0,
  })))));

export const RULE_BY_ID = new Map(RULES.map(r => [r.id, r]));
const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
const cross = (a, b) => a <= 0 && b > 0 ? 1 : a >= 0 && b < 0 ? -1 : 0;

function ema(values, n) {
  let previous = values[0];
  return values.map(x => (previous += (x - previous) * 2 / (n + 1)));
}

function rsi(values) {
  let up = 0, down = 0;
  for (let i = values.length - 14; i < values.length; i++) {
    const move = values[i] - values[i - 1];
    up += Math.max(0, move);
    down += Math.max(0, -move);
  }
  return up + down ? 100 * up / (up + down) : 50;
}

function bands(values) {
  const w = values.slice(-20);
  const avg = mean(w);
  const dev = Math.sqrt(mean(w.map(x => (x - avg) ** 2)));
  return { lower: avg - 2 * dev, upper: avg + 2 * dev };
}

// Exactly 32 complete, contiguous bars. All warm-up and EMA seeds are identical
// in the live worker and replay, including at the beginning of an evaluation.
export function indicators(bars, boundary, step) {
  if (bars.length !== 32 || bars.some((b, i) => b.time !== boundary - (32 - i) * step ||
      b.partial || b.closed === false || ![b.open,b.high,b.low,b.close].every(v => Number.isFinite(v) && v > 0) ||
      b.high < Math.max(b.open,b.close) || b.low > Math.min(b.open,b.close))) return null;
  const c = bars.map(b => b.close);
  const last = c.at(-1), before = c.at(-2);
  const e9 = ema(c, 9), e21 = ema(c, 21), e17 = ema(c, 17);
  const macd = ema(c, 8).map((v, i) => v - e17[i]);
  const line = ema(macd, 6);
  const ranges = bars.slice(1).map((b, i) => Math.max(b.high, c[i]) - Math.min(b.low, c[i]));
  const delta = 1.5 * mean(ranges.slice(-10));
  const spread = a => mean(a.slice(-9)) - mean(a.slice(-18));
  const prior = c.slice(0, -1);
  const old = bands(prior), next = bands(c);
  const r = rsi(c), previous = rsi(prior);
  const trend = cross(before - e9.at(-2), last - e9.at(-1));
  const extremes = a => ({ upper: Math.max(...a.map(b => b.high)), lower: Math.min(...a.map(b => b.low)) });
  const range = extremes(bars.slice(-13, -1));
  const wide = ranges.at(-1) > 1.5 * mean(ranges.slice(-11, -1));
  return {
    boundary, channel: extremes(bars.slice(-20)), volty: { upper: last + delta, lower: last - delta },
    sma: cross(spread(prior), spread(c)),
    macd: cross(macd.at(-2) - line.at(-2), macd.at(-1) - line.at(-1)),
    rsi: previous <= 30 && r > 30 ? 1 : previous >= 70 && r < 70 ? -1 : 0,
    bands: before <= old.lower && last > next.lower ? 1 : before >= old.upper && last < next.upper ? -1 : 0,
    pullback: trend === Math.sign(e9.at(-1) - e21.at(-1)) ? trend : 0,
    pullbackDetails: { previous: before, previousEma: e9.at(-2), close: last, fast: e9.at(-1), slow: e21.at(-1) },
    squeeze: wide ? last > range.upper ? 1 : last < range.lower ? -1 : 0 : 0,
  };
}

export function closedIndicators(minutes, time, step) {
  const end = Math.floor(time / step) * step;
  if (!Array.isArray(minutes)) return null;
  const slice = minutes.filter(b => b.time >= end - 32 * step && b.time < end);
  if (slice.length !== 32 * step / 60 || slice.some((b, i) =>
    b.time !== end - 32 * step + i * 60 || (i && b.gapBefore))) return null;
  return indicators(aggregateMinutes(slice, step), end, step);
}
