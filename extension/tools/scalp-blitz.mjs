#!/usr/bin/env node
/**
 * The scalp window's own calls as 15 second Blitz trades (the owner, 2026-11-29: "Blitz lets you set a timer of 15
 * seconds ... is there a strategy that more reliably has a known price variation 15s later?").
 *
 *   node tools/scalp-blitz.mjs --calls <export.jsonl.gz> --out <summary.json>
 *
 * The calls are the window's weighted grid replayed second by second over the Pyth oracle recordings
 * (research/scripts/scalp_1s_export_calls.py). At each second the window's own code reads the call, the slope ladder,
 * the shapes, Very strong (without the crowd, which is not recorded) and Turn (tools/lib/scalp-backtest.mjs prepare).
 * A trade opens on the second a signal turns on, fills `delay` seconds later at that second's close, and closes at the
 * close 15 seconds after the fill, as Blitz does; it is liquidated if the second's high or low passes the bust price on
 * the way. Its net is the 1000x payout (quotePosition, exact on Jupiter's settlements) at 500x and 1,000x, the
 * leverages 1000x offers at its ends. A trade waits for the previous one to end. Both following and fading each signal
 * are counted. Nothing is fitted.
 */
import fs from 'node:fs';
import zlib from 'node:zlib';
import { prepare } from './lib/scalp-backtest.mjs';
import { payoutPercent, bustFraction } from '../src/1000x/scalp-model.js';

export const HORIZON_S = 15, DELAYS_S = Object.freeze([0, 2, 5]), LEVERAGES = Object.freeze([500, 1000]);

const sign = d => d === 'up' ? 1 : d === 'down' ? -1 : 0;
const slopeWay = (bar, w) => bar.slopes.find(s => s.window === w && s.ready)?.slopeVote ?? 0;

/** The signals: each a direction (+1, -1 or 0) at every bar. */
export const SIGNALS = Object.freeze({
  'strong call': bar => bar.call.tier === 'strong' ? sign(bar.call.direction) : 0,
  'strong call, 5 s slope its way': bar => bar.call.tier === 'strong' && slopeWay(bar, 5) === sign(bar.call.direction) ? sign(bar.call.direction) : 0,
  'strong call, 5 s slope against': bar => bar.call.tier === 'strong' && slopeWay(bar, 5) === -sign(bar.call.direction) ? sign(bar.call.direction) : 0,
  'Very strong (no crowd)': bar => sign(bar.very),
  'Turn': bar => sign(bar.turn),
  'lean or strong call': bar => bar.call.tier === 'strong' || bar.call.tier === 'lean' ? sign(bar.call.direction) : 0,
});

/** One Blitz trade's net % at a leverage: liquidated on the path, else the payout at the close. */
export function blitzNet({ entry, exit, high, low, side, leverage }) {
  const adverse = side > 0 ? (entry - low) / entry : (high - entry) / entry;
  if (adverse >= bustFraction(leverage)) return { net: -100, liquidated: true };
  const q = payoutPercent({ entry, mark: exit, side: side > 0 ? 'long' : 'short', leverage });
  return { net: q.liquidated ? -100 : q.percent, liquidated: q.liquidated };
}

/** Every trade of one signal over one prepared stretch (bars carry time, close; raw carries high and low). */
export function trades(bars, raw, signalOf, delay, fade = false) {
  const out = [];
  let prev = 0, busyUntil = -1;
  for (let i = 0; i < bars.length; i++) {
    const s = signalOf(bars[i]), on = s !== 0 && s !== prev;
    prev = s;
    if (!on || i < busyUntil) continue;
    const e = i + delay, x = e + HORIZON_S;
    if (x >= bars.length) break;
    const side = fade ? -s : s;
    let high = -Infinity, low = Infinity;
    for (let k = e + 1; k <= x; k++) { high = Math.max(high, raw.high[k]); low = Math.min(low, raw.low[k]); }
    const entry = raw.close[e], exit = raw.close[x];
    const move = Math.log(exit / entry) * 1e4 * side;
    const row = { i, side, moveBp: move };
    for (const leverage of LEVERAGES) row[`net${leverage}`] = blitzNet({ entry, exit, high, low, side, leverage }).net;
    out.push(row);
    busyUntil = x;
  }
  return out;
}

export function summarize(rows) {
  const n = rows.length;
  if (!n) return { trades: 0 };
  const mean = xs => xs.reduce((a, b) => a + b, 0) / xs.length;
  const se = xs => { const m = mean(xs); return xs.length > 1 ? Math.sqrt(xs.reduce((a, b) => a + (b - m) ** 2, 0) / (xs.length - 1) / xs.length) : null; };
  const moves = rows.map(r => r.moveBp), moved = moves.filter(m => m !== 0);
  const out = { trades: n, hitRate: moved.length ? moved.filter(m => m > 0).length / moved.length : null, meanMoveBp: mean(moves), seMoveBp: se(moves),
    meanSizeBp: mean(moves.map(Math.abs)) };
  for (const leverage of LEVERAGES) {
    const nets = rows.map(r => r[`net${leverage}`]);
    Object.assign(out, { [`net${leverage}`]: mean(nets), [`se${leverage}`]: se(nets), [`liquidated${leverage}`]: nets.filter(v => v === -100).length / n });
  }
  return out;
}

async function main() {
  const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
  const callsPath = arg('--calls'), outPath = arg('--out');
  if (!callsPath || !outPath) { console.error('usage: node tools/scalp-blitz.mjs --calls <export.jsonl.gz> --out <summary.json>'); process.exit(2); }
  const lines = zlib.gunzipSync(fs.readFileSync(callsPath)).toString('utf8').split('\n').filter(Boolean);
  const bySet = new Map();
  for (const line of lines) {
    const row = JSON.parse(line);
    const bars = prepare(row);
    for (const [name, signalOf] of Object.entries(SIGNALS)) {
      for (const delay of DELAYS_S) {
        for (const fade of [false, true]) {
          const key = `${fade ? 'fade' : 'follow'} ${name}`;
          const acc = bySet.get(row.set) ?? new Map(); bySet.set(row.set, acc);
          const list = acc.get(`${key}|${delay}`) ?? []; acc.set(`${key}|${delay}`, list);
          list.push(...trades(bars, row, signalOf, delay, fade));
        }
      }
    }
  }
  const summary = { horizonS: HORIZON_S, delaysS: DELAYS_S, leverages: LEVERAGES, sets: {} };
  for (const [set, acc] of bySet) {
    summary.sets[set] = {};
    for (const [key, list] of acc) {
      const [rule, delay] = key.split('|');
      (summary.sets[set][rule] ??= {})[`${delay}s`] = summarize(list);
    }
  }
  fs.writeFileSync(outPath, JSON.stringify(summary) + '\n');
  console.log(JSON.stringify({ written: outPath, sets: Object.keys(summary.sets) }));
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch(error => { console.error(error.stack); process.exitCode = 1; });
