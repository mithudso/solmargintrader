#!/usr/bin/env node
/**
 * Short only in down markets (research/papers/SHORT-ONLY-REGIMES.md). Over calls tagged with each second's 1 h and 1 d
 * slopes (an OLS slope of log price over the window ending at that second: nothing later), it runs each chosen paper
 * strategy four ways: short-only, long-only, short-only entering only in a down market (both slopes below zero) and
 * long-only entering only in an up market. Every trade is filed under the market at its call second. Means carry a
 * standard error clustered on coin-day.
 *
 *   node tools/scalp-regimes.mjs --calls <calls.jsonl.gz> --out <summary.json> [--every 13]
 *
 * Strategies: the paper-bot suite plus every `--every`th strategy of the 936-strategy grid.
 */
import fs from 'node:fs';
import zlib from 'node:zlib';
import readline from 'node:readline';
import { prepare, runStrategy, strategyGrid, regimeOf, ClusteredMean, regimeReport } from './lib/scalp-backtest.mjs';
import { SCALP_BOT_SUITE } from '../src/1000x/scalp-bots-data.js';

const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const callsPath = arg('--calls'), outPath = arg('--out'), every = Number(arg('--every') ?? 13);
if (!callsPath || !outPath || !(every >= 1)) { console.error('usage: node tools/scalp-regimes.mjs --calls <calls.jsonl.gz> --out <summary.json> [--every 13]'); process.exit(2); }

const grid = strategyGrid(), byName = new Map(grid.map(s => [s.name, s]));
const suite = SCALP_BOT_SUITE.bots.map(b => byName.get(b.name.replace(/^[A-Z] · /, ''))).filter(Boolean);
const chosen = [...new Map([...suite, ...grid.filter((_, i) => i % every === 0)].map(s => [s.name, s])).values()];
const down = bar => bar.slope1h < 0 && bar.slope1d < 0, up = bar => bar.slope1h > 0 && bar.slope1d > 0;
const VARIANTS = {
  shortOnly: { only: 'short' },
  longOnly: { only: 'long' },
  shortInDown: { only: 'short', gate: bar => (down(bar) ? '' : 'not a down market') },
  longInUp: { only: 'long', gate: bar => (up(bar) ? '' : 'not an up market') },
};
const REGIMES = ['all', 'both down', 'both up', 'mixed', 'unknown', '1h down', '1h up', '1d down', '1d up'];
const tally = new Map(chosen.map(s => [s.name, Object.fromEntries(Object.keys(VARIANTS).map(v => [v, Object.fromEntries(REGIMES.map(r => [r, { net: new ClusteredMean(), move: new ClusteredMean() }]))]))]));
// The market's own 30 s move after a second, by regime: what a side earns with no signal at all.
const drift = Object.fromEntries(['both down', 'both up', 'mixed'].map(r => [r, new ClusteredMean()]));
let seconds = 0, stretches = 0;
const started = Date.now();

const input = readline.createInterface({ input: fs.createReadStream(callsPath).pipe(zlib.createGunzip()), crlfDelay: Infinity });
for await (const text of input) {
  if (!text.trim()) continue;
  const stretch = JSON.parse(text), bars = prepare(stretch);
  bars.forEach((bar, i) => { bar.slope1h = stretch.slope1h?.[i] ?? null; bar.slope1d = stretch.slope1d?.[i] ?? null; });
  const t0 = bars[0].time, cluster = `${stretch.coin}:${Math.floor(t0 / 86400)}`;
  const at = sec => { const b = bars[sec - t0]; return b && b.time === sec ? b : bars.find(x => x.time === sec) ?? null; };
  for (let i = 0; i + 30 < bars.length; i += 10) {
    const r = regimeOf(bars[i].slope1h, bars[i].slope1d);
    if (drift[r]) drift[r].add(Math.log(bars[i + 30].close / bars[i].close) * 1e4, cluster);
  }
  for (const strategy of chosen) {
    for (const [variant, opts] of Object.entries(VARIANTS)) {
      for (const trade of runStrategy([bars], strategy, 7, opts)) {
        const bar = at(Math.floor(trade.callMs / 1000)), cells = tally.get(strategy.name)[variant];
        const regime = regimeOf(bar?.slope1h, bar?.slope1d), labels = ['all', regime];
        if (Number.isFinite(bar?.slope1h)) labels.push(bar.slope1h < 0 ? '1h down' : '1h up');
        if (Number.isFinite(bar?.slope1d)) labels.push(bar.slope1d < 0 ? '1d down' : '1d up');
        for (const label of labels) { cells[label].net.add(trade.netPct, cluster); cells[label].move.add(trade.bp, cluster); }
      }
    }
  }
  seconds += bars.length; stretches += 1;
  console.error(`${stretch.coin} ${new Date(t0 * 1000).toISOString().slice(0, 10)}: ${stretches} stretches, ${((Date.now() - started) / 1000).toFixed(0)} s`);
}

const results = Object.fromEntries([...tally].map(([name, variants]) => [name, Object.fromEntries(Object.entries(variants).map(([v, cells]) =>
  [v, Object.fromEntries(Object.entries(cells).map(([r, c]) => [r, { net: c.net.result, moveBp: c.move.result }]))]))]));
const summary = { generatedBy: 'extension/tools/scalp-regimes.mjs', calls: callsPath, seconds, stretches, strategies: chosen.map(s => s.name),
  drift30sBp: Object.fromEntries(Object.entries(drift).map(([r, c]) => [r, c.result])), results };
summary.report = regimeReport(summary);
fs.writeFileSync(outPath, `${JSON.stringify(summary)}\n`);
const pct = v => (Number.isFinite(v) ? `${v >= 0 ? '+' : ''}${v.toFixed(2)}%` : '—');
for (const [variant, markets] of Object.entries(summary.report.variants)) {
  console.error(`${variant}: ${Object.entries(markets).map(([m, c]) => `${m} ${pct(c.medianNetPct)} (${c.surePositive}+/${c.sureNegative}- of ${c.strategies})`).join(' · ')}`);
}
console.error(`short better than long: ${Object.entries(summary.report.shortVsLong).map(([m, c]) => `${m} ${c.shortBetter}/${c.strategies}`).join(' · ')}`);
console.log(JSON.stringify({ written: outPath, strategies: chosen.length, seconds, stretches }));
