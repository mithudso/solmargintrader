import { ARCHIVE_PRESETS } from './archive-presets.js';

/** Prior-study candidates. Presets retain the published cadence and signal parameters. */
export const PRESETS = Object.freeze([
  { id: 'zec-mean', name: 'ZEC · RSI + Z-score + Bollinger', assets: ['ZEC'], step: 300, kind: 'mean',
    source: 'Native Coinbase study, 697f3b1dd4526147f43ca3d4; +2.49% spot test at 10+2 bps',
    details: 'RSI 14/30/50 · z-score 20/−2/0 · Bollinger 20/2' },
  { id: 'zec-zscore', name: 'ZEC · Z-score reversion', assets: ['ZEC'], step: 300, kind: 'zscore',
    source: 'Native Coinbase study, 4aee6542900bfaad23c1c74f; +3.92% spot test, four sells',
    details: '20 closes · enter at −2 · exit at 0' },
  { id: 'zec-bands', name: 'ZEC · Bollinger reversion', assets: ['ZEC'], step: 300, kind: 'bands',
    source: 'Native Coinbase study, b7d879144b7c11147d802536; +3.42% spot test, four sells',
    details: '20 closes · 2 population standard deviations' },
  { id: 'sol-volty', name: 'SOL · Volty stop breakout', assets: ['SOL'], step: 3600, kind: 'volty',
    length: 4, factor: 0.75, source: 'Native Coinbase study, validation-leading worst-path Volty; +2.69% worst-path test',
    details: '4-bar SMA of true range · 0.75× · opposite stop reverses' },
  { id: 'eth-volty', name: 'ETH · Volty stop breakout', assets: ['ETH'], step: 3600, kind: 'volty',
    length: 5, factor: 0.75, source: 'Native Coinbase study, validation-leading worst-path Volty; +0.43% worst-path test',
    details: '5-bar SMA of true range · 0.75× · opposite stop reverses' },
  ...ARCHIVE_PRESETS,
]);

export const marketPresets = asset => PRESETS.filter(preset => preset.assets.includes(asset) || preset.kind !== 'archive');

const ZEC_WORKBENCH_VOLTY = Object.freeze({
  id: 'zec-volty-10-1.5', name: 'ZEC · Volty 10 × 1.5', assets: ['ZEC'], step: 300, kind: 'volty',
  length: 10, factor: 1.5, source: 'Frozen ZEC GUM 25× study', details: '10-bar SMA of true range · 1.5×',
  bracket: { tp: 0, sl: 0.8 },
});

// These ZEC paper rules are deliberately separate from the archived sweep registry.
function tvPreset(kind, name, minutes, details) {
  return Object.freeze({
    id: `zec-${kind}-${minutes}m`, name: `ZEC · ${name} · ${minutes}m`,
    assets: ['ZEC'], step: minutes * 60, kind, details,
    source: 'TradingView rule adapted for ZEC GUM paper trading',
  });
}

export const TV_PRESETS = Object.freeze([
  ...[15, 10].map(m => tvPreset('channel', 'Price Channel', m, '20-bar high and low · breakout stops')),
  ...[10, 15].map(m => tvPreset('pivot', 'Pivot Reversal', m, 'Strict 4 left / 2 right · one tick beyond pivot')),
  tvPreset('sma', 'SMA 9/18 cross', 15, 'Reverse on a confirmed 9/18 crossover'),
]);

export const usesStops = kind => kind === 'volty' || kind === 'channel' || kind === 'pivot';
export const isDirectional = preset => usesStops(preset?.kind) || preset?.kind === 'sma';

export function workbenchPresets(asset) {
  const presets = marketPresets(asset);
  return asset === 'ZEC' ? [ZEC_WORKBENCH_VOLTY, ...presets, ...TV_PRESETS] : presets;
}

export const INTERVALS = Object.freeze({ 60: '1m', 300: '5m', 600: '10m', 900: '15m', 3600: '1h' });
export const RISK_PRESETS = Object.freeze({
  original: { tp: 0, sl: 0 },
  tight: { tp: 0.5, sl: 0.3 },
  wide: { tp: 1.5, sl: 0.8 },
});

/** Only complete, epoch-aligned windows can drive the strategy. */
export function aggregateMinutes(rows, step) {
  const result = [];
  const needed = step / 60;
  if (!Number.isSafeInteger(needed) || needed < 1) throw new Error('Invalid candle cadence.');
  let current = null;
  let count = 0;
  for (const row of rows) {
    if (row.closed === false || row.partial === true || !Number.isSafeInteger(row.time)
        || ![row.open, row.high, row.low, row.close].every(value => Number.isFinite(value) && value > 0)
        || row.high < Math.max(row.open, row.close) || row.low > Math.min(row.open, row.close)) continue;
    const start = Math.floor(row.time / step) * step;
    if (start !== current?.time) {
      current = row.time === start ? { ...row, time: start } : null;
      count = current ? 1 : 0;
    } else if (row.time === start + count * 60) {
      current.high = Math.max(current.high, row.high);
      current.low = Math.min(current.low, row.low);
      current.close = row.close;
      count += 1;
    } else {
      current = null;
      count = 0;
    }
    if (count === needed && current) result.push(current);
  }
  return result;
}

const RSI = { strategy: 'rsi', params: { period: 14, oversold: 30, exit_level: 50 } };
const ZSCORE = { strategy: 'zscore', params: { window: 20, entry_z: -2, exit_z: 0 } };
const BANDS = { strategy: 'bb_reversion', params: { window: 20, num_std: 2 } };

function memberState(spec) {
  const params = spec.params;
  const rsi = spec.strategy === 'rsi';
  const warmup = rsi ? params.period + 1 : params.window;
  let age = 0;
  let previous = null;
  let gain = 0;
  let loss = 0;
  let held = false;
  const closes = [];
  return {
    reset() {
      age = 0;
      previous = null;
      gain = loss = 0;
      held = false;
      closes.length = 0;
    },
    update(close) {
      age += 1;
      if (rsi) {
        if (previous !== null) {
          const delta = close - previous;
          const rise = Math.max(delta, 0);
          const fall = Math.max(-delta, 0);
          const period = params.period;
          gain = (gain * (age <= period + 1 ? period : period - 1) + rise) / period;
          loss = (loss * (age <= period + 1 ? period : period - 1) + fall) / period;
        }
        previous = close;
        if (age <= warmup) return null;
        const value = loss <= 1e-15 ? (gain > 0 ? 100 : 50) : 100 - 100 / (1 + gain / loss);
        if (!held && value < params.oversold) held = true;
        else if (held && value > params.exit_level) held = false;
      } else {
        closes.push(close);
        if (closes.length > params.window) closes.shift();
        if (age <= warmup) return null;
        const mean = closes.reduce((sum, n) => sum + n, 0) / params.window;
        const squares = closes.reduce((sum, n) => sum + (n - mean) ** 2, 0);
        if (spec.strategy === 'zscore') {
          const z = squares > 0 ? (close - mean) / Math.sqrt(squares / (params.window - 1)) : 0;
          if (!held && z <= params.entry_z) held = true;
          else if (held && z >= params.exit_z) held = false;
        } else {
          if (!held && close < mean - params.num_std * Math.sqrt(squares / params.window)) held = true;
          else if (held && close > mean) held = false;
        }
      }
      return Number(held);
    },
  };
}

// Mirrors the source-specific Price Channel, strict Pivot and two-SMA adapters.
// One ZEC GUM tick is $0.01. Integer ticks preserve equality at the SMA boundary.
function tvSignals(bars, { step, kind }) {
  let start = 0;
  let upper = null;
  let lower = null;
  let previous = null;
  return bars.map((bar, i) => {
    if (i && bar.time !== bars[i - 1].time + step) {
      start = i;
      upper = lower = previous = null;
    }
    const count = i - start + 1;
    if (kind === 'channel') {
      // The original close[20] guard needs an extra close before the first channel.
      if (count <= 20) return null;
      const window = bars.slice(i - 19, i + 1);
      return { upper: Math.max(...window.map(b => b.high)), lower: Math.min(...window.map(b => b.low)) };
    }
    if (kind === 'pivot') {
      if (count < 7) return null;
      const pivot = bars[i - 2];
      const neighbors = bars.slice(i - 6, i + 1).filter((_, j) => j !== 4);
      if (neighbors.every(b => b.high < pivot.high)) upper = (Math.round(pivot.high * 100) + 1) / 100;
      else if (upper !== null && bar.high >= upper) upper = null;
      if (neighbors.every(b => b.low > pivot.low)) lower = (Math.round(pivot.low * 100) - 1) / 100;
      else if (lower !== null && bar.low <= lower) lower = null;
      return { upper, lower };
    }
    if (count < 18) return null;
    // sign(SMA9 - SMA18) equals the sign of the difference of the two nine-bar sums.
    let difference = 0;
    for (let j = i - 8; j <= i; j += 1) {
      difference += Math.round(bars[j].close * 100) - Math.round(bars[j - 9].close * 100);
    }
    const prior = previous;
    previous = difference;
    if (prior === null) return null;
    return { direction: difference > 0 && prior <= 0 ? 1 : difference < 0 && prior >= 0 ? -1 : 0 };
  });
}

export function practiceSignals(bars, preset) {
  if (isDirectional(preset) && preset.kind !== 'volty') return tvSignals(bars, preset);
  const rules = preset.members ?? { mean: [RSI, ZSCORE, BANDS], zscore: [ZSCORE], bands: [BANDS] }[preset.kind] ?? [];
  const members = rules.map(memberState);
  let previous = null;
  const ranges = [];
  return bars.map(bar => {
    if (previous && bar.time !== previous.time + preset.step) {
      previous = null;
      ranges.length = 0;
      for (const member of members) member.reset();
    }
    if (preset.kind === 'volty') {
      if (previous) {
        ranges.push(Math.max(bar.high - bar.low, Math.abs(bar.high - previous.close), Math.abs(bar.low - previous.close)));
        if (ranges.length > preset.length) ranges.shift();
      }
      previous = bar;
      if (ranges.length < preset.length) return null;
      const offset = preset.factor * ranges.reduce((sum, n) => sum + n, 0) / preset.length;
      return offset > 0 ? { upper: bar.close + offset, lower: bar.close - offset } : null;
    }
    previous = bar;
    const votes = members.map(member => member.update(bar.close));
    return !votes.length || votes.includes(null) ? null
      : { weight: votes.reduce((sum, vote) => sum + (vote ?? 0), 0) / votes.length };
  });
}

/** Decisions become available only after the complete signal bar closes. */
export function signalMap(minutes, preset) {
  const bars = aggregateMinutes(minutes, preset.step);
  const signals = practiceSignals(bars, preset);
  return new Map(bars.map((bar, i) => [bar.time + preset.step, signals[i]]));
}

export function breakout(bar, signal, direction = 0) {
  const long = direction !== 1 && Number.isFinite(signal.upper) && signal.upper > 0 && bar.high >= signal.upper;
  const short = direction !== -1 && Number.isFinite(signal.lower) && signal.lower > 0 && bar.low <= signal.lower;
  if (long === short) return null;
  return long
    ? { direction: 1, price: Math.max(bar.open, signal.upper) }
    : { direction: -1, price: Math.min(bar.open, signal.lower) };
}

// Gaps are observed before wicks. From flat, skip ambiguous two-sided touches.
// Consume crossed stops once, even on a disabled side. Keep shared signals immutable.
export function consumeStops(bar, signal, direction) {
  const opening = { open: bar.open, high: bar.open, low: bar.open };
  const entry = breakout(opening, signal, direction) ?? breakout(bar, signal, direction);
  const { upper, lower } = signal;
  const remaining = {
    upper: upper !== null && bar.high >= upper ? null : upper,
    lower: lower !== null && bar.low <= lower ? null : lower,
  };
  return { entry, remaining };
}
