#!/usr/bin/env node
/**
 * Combined signals, an asymmetric hedge, and Perps, at 15 seconds (the owner, 2026-11-29: "What about hedging the risk
 * by putting a 1000x call on the side that is more likely to win and a 500x on the other side? Also what about combing
 * slope awareness, shape awareness, and BTC as a few second predictor? Also what if we do all this on perps at 25-50x
 * instead?").
 *
 *   node tools/scalp-blitz-combos.mjs --calls <export.jsonl.gz> --out <summary.json>
 *
 * On the Pyth oracle recordings (research/scripts/scalp_1s_export_calls.py), each second gets six votes, each +1, -1
 * or 0, read with the window's own code (tools/lib/scalp-backtest.mjs prepare):
 *   call    the strong call's direction;
 *   slope5  the 5 s slope; slope10 the 10 s slope;
 *   shape   the chart's shape over 30 s (trend, V, bowl and so on, by the window's detector);
 *   btc     BTC's last 5 s move, when it is at least twice its usual 5 s move (for the other coins; BTC's own is 0);
 *   jump    this coin's last 1 s move, when it is at least its usual 1 s move.
 * Signals are single votes and combinations of them. Each trade opens the second its signal turns on, fills `delay`
 * seconds later and closes 15 seconds after the fill, and is paid five ways:
 *   1000x Blitz at 1,000x and at 500x (the 1000x payout, liquidated on the path);
 *   the hedge: the signal's side at 1,000x and the other side at 500x, equal collateral, net per pair;
 *   Perps at 25x and 50x: the leveraged move less a fee each way. Jupiter Perps (SOL, BTC, ETH) charges 6 bp plus at
 *   least 1 bp of impact each way; GUM (ZEC, HYPE) 3.5 bp taker. Also with GUM's 0.5 bp maker fee, as if both sides
 *   filled as resting orders (not guaranteed). Liquidation at 25x to 50x is 2% to 4% away, never reached in 15 s here.
 * Nothing is fitted; thresholds are fixed beforehand.
 */
import fs from 'node:fs';
import zlib from 'node:zlib';
import { prepare } from './lib/scalp-backtest.mjs';
import { payoutPercent, bustFraction } from '../src/1000x/scalp-model.js';

export const HORIZON_S = 15, DELAYS_S = Object.freeze([0, 2, 5]);
// Fee each way, bp: Jupiter Perps 6 bp base plus at least 1 bp impact; GUM taker 3.5 bp (docs/JUPITER-PERPS-PAPER.md).
export const PERPS_FEE_BPS = Object.freeze({ SOL: 7, BTC: 7, ETH: 7, ZEC: 3.5, HYPE: 3.5 });
export const MAKER_FEE_BPS = 0.5;

const sign = d => d === 'up' ? 1 : d === 'down' ? -1 : 0;

/** Root mean square of the last `w` one-second log returns of `close` ending at `i`, bp; null without enough bars. */
export function rms(close, i, w) {
  if (i < w) return null;
  let s = 0;
  for (let k = i - w + 1; k <= i; k++) { const r = Math.log(close[k] / close[k - 1]) * 1e4; s += r * r; }
  return Math.sqrt(s / w);
}

/** The six votes at bar i. `btc` is { close: Map(time -> close) } or null. */
export function votes(bars, raw, i, btc) {
  const b = bars[i], slope = w => b.slopes.find(s => s.window === w && s.ready)?.slopeVote ?? 0;
  const v = { call: b.call.tier === 'strong' ? sign(b.call.direction) : 0, slope5: slope(5), slope10: slope(10), shape: sign(b.shape30), btc: 0, jump: 0 };
  const own = rms(raw.close, i, 60);
  if (own > 0 && i >= 1) {
    const r1 = Math.log(raw.close[i] / raw.close[i - 1]) * 1e4;
    if (Math.abs(r1) >= own) v.jump = Math.sign(r1);
  }
  if (btc) {
    const t = raw.time[i], now = btc.close.get(t), then = btc.close.get(t - 5), sigma = btc.rv60.get(t);
    if (now > 0 && then > 0 && sigma > 0) {
      const m5 = Math.log(now / then) * 1e4;
      if (Math.abs(m5) >= 2 * sigma * Math.sqrt(5)) v.btc = Math.sign(m5);
    }
  }
  return v;
}

const agree = (v, keys) => { const s = v[keys[0]]; return s !== 0 && keys.every(k => v[k] === s) ? s : 0; };
/** The signals: a direction (+1, -1 or 0) from the votes. */
export const SIGNALS = Object.freeze({
  'strong call': v => v.call,
  'BTC lead': v => v.btc,
  '1 s jump': v => v.jump,
  'call + 5 s slope + shape': v => agree(v, ['call', 'slope5', 'shape']),
  'call + BTC lead': v => agree(v, ['call', 'btc']),
  'BTC lead + 1 s jump': v => agree(v, ['btc', 'jump']),
  'BTC lead + 5 s slope + shape': v => agree(v, ['btc', 'slope5', 'shape']),
  'call + slopes + shape + BTC lead': v => agree(v, ['call', 'slope5', 'slope10', 'shape', 'btc']),
  '4 or more of 6 votes, none against': v => {
    const xs = Object.values(v), up = xs.filter(x => x > 0).length, down = xs.filter(x => x < 0).length;
    return up >= 4 && !down ? 1 : down >= 4 && !up ? -1 : 0;
  },
});

/** A 1000x Blitz leg at a leverage: liquidated on the path, else the payout at the close. */
export function blitzLeg({ entry, exit, high, low, side, leverage }) {
  const adverse = side > 0 ? (entry - low) / entry : (high - entry) / entry;
  if (adverse >= bustFraction(leverage)) return -100;
  const q = payoutPercent({ entry, mark: exit, side: side > 0 ? 'long' : 'short', leverage });
  return q.liquidated ? -100 : q.percent;
}

/** Every payout of one trade. */
export function payouts({ entry, exit, high, low, side, coin }) {
  const move = Math.log(exit / entry) * 1e4 * side, fee = PERPS_FEE_BPS[coin] ?? 7;
  const b1000 = blitzLeg({ entry, exit, high, low, side, leverage: 1000 }), b500 = blitzLeg({ entry, exit, high, low, side, leverage: 500 });
  const hedge500 = blitzLeg({ entry, exit, high, low, side: -side, leverage: 500 });
  return { moveBp: move, blitz1000: b1000, blitz500: b500, hedge: (b1000 + hedge500) / 2,
    perps25: (move - 2 * fee) * 25 / 100, perps50: (move - 2 * fee) * 50 / 100, perps25maker: (move - 2 * MAKER_FEE_BPS) * 25 / 100 };
}

export function trades(bars, raw, signalOf, delay, btc, coin) {
  const out = [];
  let prev = 0, busyUntil = -1;
  for (let i = 0; i < bars.length; i++) {
    const s = signalOf(votes(bars, raw, i, btc)), on = s !== 0 && s !== prev;
    prev = s;
    if (!on || i < busyUntil) continue;
    const e = i + delay, x = e + HORIZON_S;
    if (x >= bars.length) break;
    let high = -Infinity, low = Infinity;
    for (let k = e + 1; k <= x; k++) { high = Math.max(high, raw.high[k]); low = Math.min(low, raw.low[k]); }
    out.push(payouts({ entry: raw.close[e], exit: raw.close[x], high, low, side: s, coin }));
    busyUntil = x;
  }
  return out;
}

const KEYS = ['blitz1000', 'blitz500', 'hedge', 'perps25', 'perps50', 'perps25maker'];
export function summarize(rows) {
  const n = rows.length;
  if (!n) return { trades: 0 };
  const mean = xs => xs.reduce((a, b) => a + b, 0) / xs.length;
  const se = xs => { const m = mean(xs); return xs.length > 1 ? Math.sqrt(xs.reduce((a, b) => a + (b - m) ** 2, 0) / (xs.length - 1) / xs.length) : null; };
  const moves = rows.map(r => r.moveBp), moved = moves.filter(m => m !== 0);
  const out = { trades: n, hitRate: moved.length ? moved.filter(m => m > 0).length / moved.length : null, meanMoveBp: mean(moves), seMoveBp: se(moves) };
  for (const k of KEYS) { const xs = rows.map(r => r[k]); out[k] = mean(xs); out[`${k}Se`] = se(xs); }
  return out;
}

async function main() {
  const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
  const callsPath = arg('--calls'), outPath = arg('--out');
  if (!callsPath || !outPath) { console.error('usage: node tools/scalp-blitz-combos.mjs --calls <export.jsonl.gz> --out <summary.json>'); process.exit(2); }
  const rows = zlib.gunzipSync(fs.readFileSync(callsPath)).toString('utf8').split('\n').filter(Boolean).map(line => JSON.parse(line));
  const summary = { horizonS: HORIZON_S, delaysS: DELAYS_S, perpsFeeBps: PERPS_FEE_BPS, makerFeeBps: MAKER_FEE_BPS, sets: {} };
  for (const set of [...new Set(rows.map(r => r.set))]) {
    const inSet = rows.filter(r => r.set === set);
    // BTC's closes and its usual one-second move, by second, for the BTC-lead vote of the other coins.
    const btcRows = inSet.filter(r => r.coin === 'BTC');
    const btc = btcRows.length ? { close: new Map(), rv60: new Map() } : null;
    for (const r of btcRows) r.time.forEach((t, i) => { btc.close.set(t, r.close[i]); const v = rms(r.close, i, 60); if (v !== null) btc.rv60.set(t, v); });
    const acc = {};
    for (const r of inSet) {
      const bars = prepare(r), lead = r.coin === 'BTC' ? null : btc;
      for (const [name, signalOf] of Object.entries(SIGNALS)) {
        for (const delay of DELAYS_S) ((acc[name] ??= {})[`${delay}s`] ??= []).push(...trades(bars, r, signalOf, delay, lead, r.coin));
      }
    }
    summary.sets[set] = Object.fromEntries(Object.entries(acc).map(([name, byDelay]) => [name, Object.fromEntries(Object.entries(byDelay).map(([d, list]) => [d, summarize(list)]))]));
  }
  fs.writeFileSync(outPath, JSON.stringify(summary) + '\n');
  console.log(JSON.stringify({ written: outPath, sets: Object.keys(summary.sets) }));
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch(error => { console.error(error.stack); process.exitCode = 1; });
