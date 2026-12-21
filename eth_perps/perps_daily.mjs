/** Daily adaptations of the Jupiter board and workbench. Caller supplies
 * completed UTC bars only. Each target is observable at that bar's close
 * and first executable at the following open. No portfolio or broker state.
 */
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { RULES, indicators } from '../extension/src/perps/portfolio-signals.js';
import { consumeStops, practiceSignals, usesStops, workbenchPresets } from '../extension/src/perps/strategies.js';

const DAY = 86400;
const MARKETS = new Set(['BTC', 'ETH', 'SOL', 'ZEC', 'HYPE', 'NEAR', 'JUP', 'BNB']);
// The two native steps and both exit policies share the same daily entry.
const FAMILIES = new Map(RULES.map(rule => [rule.kind, rule]));
const STOP_RULE = 'Use prior levels. A gap fires first. Skip ambiguous two-way touches from flat. Reverse on an opposite trigger.';

function dailyBars(rows) {
  if (!Array.isArray(rows) || !rows.length) throw new Error('Missing daily history');
  return rows.map((row, i) => {
    if (!Array.isArray(row) || row.length !== 6) throw new Error('Expected UTC seconds and OHLCV');
    const [time, open, high, low, close, volume] = row;
    if (!Number.isSafeInteger(time) || time < 0 || time % DAY !== 0 || (i && time !== rows[i - 1][0] + DAY) ||
        ![open, high, low, close, volume].every(n => Number.isFinite(n) && n > 0) ||
        high < Math.max(open, close) || low > Math.min(open, close)) throw new Error('Invalid or discontinuous daily history');
    return { time, open, high, low, close, volume, closed: true };
  });
}

// A crossover of zero means hold. A zero allocation means exit. A stop level
// formed on day i cannot trade on day i, even if that day crossed it.
function targets(bars, kind, signals) {
  let held = 0;
  return bars.map((bar, i) => {
    if (usesStops(kind)) {
      const previous = signals[i - 1];
      if (previous) held = consumeStops(bar, previous, held).entry?.direction ?? held;
    } else {
      const signal = signals[i];
      if (typeof signal === 'number') held = signal || held;
      else if (signal && 'direction' in signal) held = signal.direction || held;
      else if (signal) held = Number(signal.weight > 0);
    }
    return held;
  });
}

function memberRule({ strategy, params: p }) {
  if (strategy === 'rsi') return `Wilder RSI(${p.period}) < ${p.oversold}, exit > ${p.exit_level}`;
  if (strategy === 'zscore') return `Sample z-score(${p.window}) ≤ ${p.entry_z}, exit ≥ ${p.exit_z}`;
  if (strategy === 'bb_reversion') return `Close below ${p.window}-bar lower band (${p.num_std} population SD), exit above mean`;
  throw new Error('Unknown archive member');
}

function workbenchRule(preset) {
  if (usesStops(preset.kind)) return `${preset.details}. ${STOP_RULE}`;
  if (preset.kind === 'sma') return preset.details + '.';
  const details = preset.members?.map(memberRule).join(' · ') ?? {
    mean: 'Wilder RSI(14) < 30, exit > 50 · Sample z-score(20) ≤ −2, exit ≥ 0 · Close below 20-bar lower band (2 population SD), exit above mean',
    zscore: 'Sample z-score(20) ≤ −2, exit ≥ 0',
    bands: 'Close below 20-bar lower band (2 population SD), exit above mean',
  }[preset.kind];
  if (!details) throw new Error('Unknown workbench rule');
  return `${details}. Long while any member is active, flat when all are out.`;
}

export function collect({ symbol, rows }) {
  if (!MARKETS.has(symbol)) throw new Error('Unsupported paper market');
  const bars = dailyBars(rows);
  const out = {};
  const frames = bars.map((bar, i) => i < 31 ? null : indicators(bars.slice(i - 31, i + 1), bar.time + DAY, DAY));
  for (const [kind, rule] of FAMILIES) {
    const entry = rule.description.split(' Reverse on an opposite signal.')[0];
    out['perps.portfolio.' + kind] = {
      title: 'Daily · ' + rule.family,
      rule: entry + ' ' + (usesStops(kind) ? STOP_RULE : 'Hold until the opposite signal.'),
      target: targets(bars, kind, frames.map(frame => frame?.[kind])),
    };
  }
  // The registry gates archived families and the cent-tick Pivot/SMA
  // adapters to ZEC. Keep the source IDs even for equivalent daily rules.
  for (const preset of workbenchPresets(symbol)) {
    const signals = practiceSignals(bars, { ...preset, step: DAY });
    out['perps.workbench.' + preset.id] = {
      title: 'Daily adaptation of ' + preset.name,
      rule: workbenchRule(preset),
      target: targets(bars, preset.kind, signals),
    };
  }
  return out;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.stdout.write(JSON.stringify(collect(JSON.parse(readFileSync(0, 'utf8')))) + '\n');
}
