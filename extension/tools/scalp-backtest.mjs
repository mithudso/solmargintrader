#!/usr/bin/env node
/**
 * Backtest every paper strategy of the 1s scalp window on recorded bars (tools/lib/scalp-backtest.mjs).
 *
 *   node tools/scalp-backtest.mjs --calls <export.jsonl.gz> --out <summary.json> [--only <set name>] [--sides]
 *
 * --sides also runs every strategy as a short-only and a long-only account, and splits the two-sided run's trades by
 * side; it adds each set's price drift (research/papers/SHORT-ONLY-SCALP.md).
 *
 * The calls file comes from research/scripts/scalp_1s_export_calls.py. Prints one line per strategy and set.
 */
import fs from 'node:fs';
import zlib from 'node:zlib';
import { prepare, runStrategy, summarize, strategyGrid } from './lib/scalp-backtest.mjs';

const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const callsPath = arg('--calls'), outPath = arg('--out'), only = arg('--only'), sides = process.argv.includes('--sides');
if (!callsPath || !outPath) { console.error('usage: node tools/scalp-backtest.mjs --calls <export.jsonl.gz> --out <summary.json> [--only <set>] [--sides]'); process.exit(2); }

const sets = new Map();
for (const line of zlib.gunzipSync(fs.readFileSync(callsPath)).toString('utf8').split('\n')) {
  if (!line.trim()) continue;
  const stretch = JSON.parse(line);
  if (only && stretch.set !== only) continue;
  if (!sets.has(stretch.set)) sets.set(stretch.set, []);
  sets.get(stretch.set).push(prepare(stretch));
}
const grid = strategyGrid(), summary = { generatedBy: 'extension/tools/scalp-backtest.mjs', calls: callsPath, strategies: grid.length, sets: {} };
for (const [set, stretches] of sets) {
  const started = Date.now();
  summary.sets[set] = { seconds: stretches.reduce((s, bars) => s + bars.length, 0), results: {} };
  // The price change over the set, summed over its stretches: the side a one-sided account takes is mostly this.
  if (sides) summary.sets[set].driftBp = stretches.reduce((s, bars) => s + Math.log(bars.at(-1).close / bars[0].close) * 1e4, 0);
  for (const strategy of grid) {
    const both = runStrategy(stretches, strategy);
    summary.sets[set].results[strategy.name] = !sides ? summarize(both) : {
      ...summarize(both), longTrades: summarize(both.filter(r => r.side === 'long')), shortTrades: summarize(both.filter(r => r.side === 'short')),
      shortOnly: summarize(runStrategy(stretches, strategy, 7, { only: 'short' })), longOnly: summarize(runStrategy(stretches, strategy, 7, { only: 'long' })),
    };
  }
  console.error(`${set}: ${grid.length} strategies over ${summary.sets[set].seconds} seconds in ${((Date.now() - started) / 1000).toFixed(1)} s`);
}
fs.writeFileSync(outPath, JSON.stringify(summary, null, 1) + '\n');
console.log(JSON.stringify({ written: outPath, sets: [...sets.keys()], strategies: grid.length }));
