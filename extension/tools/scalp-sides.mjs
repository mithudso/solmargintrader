#!/usr/bin/env node
/**
 * Short only or long only on the 1000x scalp, in one command: export the recorded calls, backtest every paper
 * strategy both ways, short-only and long-only (scalp-backtest.mjs --sides), and report which side did better.
 * The scalp window launches it through the soltui command scalp.sides (soltui/scalp_sides.py); it also runs by hand:
 *
 *   node tools/scalp-sides.mjs [--python <interpreter with numpy>] [--out-dir <dir>] [--json]
 *
 * The export needs a Python with numpy. In order: --python, $SCALP_SIDES_PYTHON, `uv run --with numpy`, then
 * /opt/homebrew/bin/python3 if it has numpy. (The first python3 on the PATH may have none: that is how the documented
 * command failed for the owner on 2026-11-29.) Writes summary.json.gz and report.json under the out dir
 * (default ~/.local/state/solmargintrader/scalp-sides/<UTC time>) and latest-report.json beside it. --json prints the
 * report as one line on stdout; otherwise a table. About four minutes.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { prepare, runStrategy, summarize, strategyGrid, sideReport } from './lib/scalp-backtest.mjs';

const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const asJson = process.argv.includes('--json');
const say = text => process.stderr.write(`${text}\n`);
const fail = text => { say(`scalp-sides: ${text}`); process.exit(1); };

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const base = path.join(os.homedir(), '.local/state/oracle-leverage/dual-quotes');
const live = ['ticks-live.jsonl.gz', 'ticks-live-20261128.jsonl.gz'].map(f => path.join(repo, 'research/json/scalp-1s-20261127', f));
const stamp = new Date().toISOString().replace(/[:.]/g, '-');
const outDir = path.resolve(arg('--out-dir') ?? path.join(os.homedir(), '.local/state/solmargintrader/scalp-sides', stamp));

const runs = (cmd, args) => spawnSync(cmd, args, { encoding: 'utf8', cwd: repo }).status === 0;
const which = name => {
  const dirs = [...(process.env.PATH ?? '').split(':'), path.join(os.homedir(), '.local/bin'), '/opt/homebrew/bin', '/usr/local/bin'];
  return dirs.map(d => path.join(d, name)).find(p => { try { fs.accessSync(p, fs.constants.X_OK); return true; } catch { return false; } }) ?? null;
};
/** argv prefix that runs Python with numpy, or null. */
function python() {
  const given = arg('--python') ?? process.env.SCALP_SIDES_PYTHON;
  if (given) return runs(given, ['-c', 'import numpy']) ? [given] : fail(`${given} has no numpy`);
  const uv = which('uv');
  if (uv) return [uv, 'run', '-q', '--no-project', '--python', '3.13', '--with', 'numpy', 'python'];
  if (runs('/opt/homebrew/bin/python3', ['-c', 'import numpy'])) return ['/opt/homebrew/bin/python3'];
  return null;
}

for (const file of [base, ...live]) if (!fs.existsSync(file)) fail(`missing recording: ${file}`);
const py = python() ?? fail('no Python with numpy: pass --python <path>, set SCALP_SIDES_PYTHON, or install uv');
fs.mkdirSync(outDir, { recursive: true });
const calls = path.join(outDir, 'calls.jsonl.gz');
say(`scalp-sides: exporting the recorded calls with ${py.slice(0, 1).join(' ')}…`);
const exported = spawnSync(py[0], [...py.slice(1), '-m', 'research.scalp_1s_export_calls', '--base', base, ...live.flatMap(f => ['--live', f]), '--out', calls],
  { encoding: 'utf8', cwd: repo, maxBuffer: 64 * 1024 * 1024 });
if (exported.status !== 0) fail(`the export failed: ${(exported.stderr || exported.stdout || '').trim().split('\n').slice(-3).join(' | ')}`);

const sets = new Map();
for (const line of zlib.gunzipSync(fs.readFileSync(calls)).toString('utf8').split('\n')) {
  if (!line.trim()) continue;
  const stretch = JSON.parse(line);
  if (!sets.has(stretch.set)) sets.set(stretch.set, []);
  sets.get(stretch.set).push(prepare(stretch));
}
const grid = strategyGrid(), summary = { generatedBy: 'extension/tools/scalp-sides.mjs', strategies: grid.length, sets: {} };
for (const [set, stretches] of sets) {
  say(`scalp-sides: ${set}, ${grid.length} strategies three ways…`);
  const results = {};
  for (const strategy of grid) {
    const both = runStrategy(stretches, strategy);
    results[strategy.name] = { ...summarize(both), longTrades: summarize(both.filter(r => r.side === 'long')), shortTrades: summarize(both.filter(r => r.side === 'short')),
      shortOnly: summarize(runStrategy(stretches, strategy, 7, { only: 'short' })), longOnly: summarize(runStrategy(stretches, strategy, 7, { only: 'long' })) };
  }
  summary.sets[set] = { seconds: stretches.reduce((s, bars) => s + bars.length, 0), driftBp: stretches.reduce((s, bars) => s + Math.log(bars.at(-1).close / bars[0].close) * 1e4, 0), results };
}
const report = { generatedAt: new Date().toISOString(), outDir, ...sideReport(summary) };
fs.writeFileSync(path.join(outDir, 'summary.json.gz'), zlib.gzipSync(JSON.stringify(summary)));
fs.writeFileSync(path.join(outDir, 'report.json'), `${JSON.stringify(report, null, 1)}\n`);
fs.writeFileSync(path.join(path.dirname(outDir), 'latest-report.json'), `${JSON.stringify(report, null, 1)}\n`);
fs.rmSync(calls, { force: true });

if (asJson) process.stdout.write(`${JSON.stringify(report)}\n`);
else {
  const pct = v => (v === null ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`);
  console.log(`Short only or long only, ${report.strategies} strategies. Verdict: ${report.verdict}${report.anyShortOnlyPositive ? '' : '; no short-only strategy positive with 95% confidence'}.`);
  for (const s of report.sets) console.log(`${s.set}: drift ${s.driftBp >= 0 ? '+' : ''}${s.driftBp?.toFixed(0)} bp · short-only beat long-only in ${s.shortBeatsLong}/${s.compared} · median ${pct(s.medianShortOnly)} vs ${pct(s.medianLongOnly)} · best short-only ${pct(s.bestShortOnly?.meanNetPct ?? null)}`);
  console.log(`Written to ${outDir}`);
}
