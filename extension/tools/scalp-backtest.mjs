#!/usr/bin/env node
/**
 * Backtest every paper strategy of the 1s scalp window on recorded bars (tools/lib/scalp-backtest.mjs).
 *
 *   node tools/scalp-backtest.mjs --calls <export.jsonl.gz> --out <summary.json> [--only <set name>]
 *
 * The calls file comes from research/scripts/scalp_1s_export_calls.py. Prints one line per strategy and set.
 */
import fs from 'node:fs';
import zlib from 'node:zlib';
import { prepare, runStrategy, summarize, strategyGrid } from './lib/scalp-backtest.mjs';

const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const callsPath = arg('--calls'), outPath = arg('--out'), only = arg('--only');
if (!callsPath || !outPath) { console.error('usage: node tools/scalp-backtest.mjs --calls <export.jsonl.gz> --out <summary.json> [--only <set>]'); process.exit(2); }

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
  for (const strategy of grid) summary.sets[set].results[strategy.name] = summarize(runStrategy(stretches, strategy));
  console.error(`${set}: ${grid.length} strategies over ${summary.sets[set].seconds} seconds in ${((Date.now() - started) / 1000).toFixed(1)} s`);
}
fs.writeFileSync(outPath, JSON.stringify(summary, null, 1) + '\n');
console.log(JSON.stringify({ written: outPath, sets: [...sets.keys()], strategies: grid.length }));
