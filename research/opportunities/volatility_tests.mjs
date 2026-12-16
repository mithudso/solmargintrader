// Offline Jupiter ZEC pilot. Every test session restarts from the same training
// coefficients. Bar histories, pending labels and paper positions never carry.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { SniperForecast } from '../../extension/src/1000x/sniper-forecast.js';
import { SecondBars } from '../../extension/src/1000x/scalp-indicators.js';
import { quoteFresh } from '../../extension/src/1000x/exit-guard.js';
import { readTiles, scalpCall } from '../../extension/src/1000x/scalp-model.js';
import { AutoTrader, strongSignal } from '../../extension/src/1000x/scalp-auto.js';
import { SCALP_BOT_SUITE } from '../../extension/src/1000x/scalp-bots-data.js';
import { seeded } from '../../extension/tools/lib/scalp-backtest.mjs';
import { replay } from './adaptive_study.mjs';

const archive = name => new URL('../json/scalp-1s-20261127/' + name + '.jsonl.gz', import.meta.url);
const hash = data => createHash('sha256').update(data).digest('hex');
const mean = xs => xs.length ? xs.reduce((a,b) => a+b, 0) / xs.length : null;
const median = xs => {
  if (!xs.length) throw Error('Insufficient training labels');
  const ordered = xs.toSorted((a,b) => a-b);
  return (ordered[Math.floor((xs.length-1)/2)] + ordered[Math.floor(xs.length/2)]) / 2;
};

function load(path) {
  const raw = readFileSync(path);
  const bytes = raw[0] === 31 && raw[1] === 139 ? gunzipSync(raw) : raw;
  const ticks = bytes.toString().trim().split('\n').map(line => JSON.parse(line));
  return { ticks, sha256: hash(raw) };
}

function frozen(seed, closes) {
  const model = new SniperForecast('ZEC', seed);
  for (const bar of closes) model.observe(bar);
  if (model.state.n !== seed.n || !model.pending) throw Error('Frozen model mismatch');
  return model.pending.bps;
}

// Retain the prediction at issuance even when its outcome never arrives.
export function observe(ticks, fit) {
  const bars = new SecondBars(), model = new SniperForecast('ZEC', fit?.seed);
  const events = [], tape = [];
  let last = 0, previous = 0, stale = 0, duplicates = 0, lastSignal = null, pending;
  let first = Infinity, end = 0;
  for (const {a, e, p, r} of ticks) {
    if (![e,r].every(t => Number.isSafeInteger(t) && t > 0) || r < previous ||
        !Number.isFinite(p) || p <= 0) throw Error('Invalid or unordered tick');
    previous = r;
    first = Math.min(first, r, e);
    end = Math.max(end, r, e);
    if (a !== 'ZEC') continue;
    if (e <= last) { duplicates++; continue; }
    last = e;
    const quote = {price: p, exchangeMs: e, receivedMs: r};
    if (!quoteFresh(quote, r)) {
      // Avoid letting a stale quote contribute to the next closed bar.
      stale++;
      bars.reset();
    } else {
      bars.push(quote);
    }
    const bar = bars.bars.at(-1);
    const gap = !bar || bar.filled || bar.time !== Math.floor(e/1000)-1;
    const prior = model.pending;
    const checkpoint = model.observe(gap ? null : bar);
    if (prior && prior !== model.pending) {
      if (checkpoint) {
        if (bar.time !== prior.due) throw Error('Unexpected label time');
        pending.status = 'settled';
        pending.actual = 1e4 * (bar.close / prior.base - 1);
        pending.realized = variation(bars.bars.slice(-31));
      } else {
        pending.status = 'canceled';
      }
      pending.resolvedMs = r;
    }
    if (gap) {
      if (tape.length && tape.at(-1)) tape.push(null);
      lastSignal = null;
      if (bar) {
        bars.reset();
        bars.push(quote);
      }
      continue;
    }
    const current = model.pending;
    if (current && current !== prior) {
      const closes = bars.bars.slice(-31);
      const trail = variation(closes);
      pending = {issuedMs: r, due: current.due, trail, status: 'pending'};
      if (fit) {
        pending.direction = {
          adaptive: current.bps, frozen: frozen(fit.seed, closes), pooled: frozen(fit.pooled, closes),
          unchanged: 0, momentum: 1e4 * (bar.close / closes[0].close - 1),
        };
        pending.magnitude = {
          conditional: trail > fit.split ? fit.high : fit.low, median: fit.median,
          persistence: Math.abs(pending.direction.momentum), adaptiveAbs: Math.abs(current.bps),
        };
      }
      events.push(pending);
    }
    if (!fit) continue;
    const step = {nowMs: r, price: p};
    if (tape.at(-1)?.bar !== bar.time) {
      step.call = scalpCall(readTiles(bars.bars));
      const signal = strongSignal(step.call);
      if (signal && signal !== lastSignal) {
        step.signal = signal;
        step.allow = !!current && (signal === 'up' ? current.bps > 0 : current.bps < 0);
      }
      lastSignal = signal;
    }
    step.bar = bar.time;
    tape.push(step);
  }
  if (!last) throw Error('Missing ZEC ticks');
  return {events, tape, first, end, stale, duplicates, seed: model.state};
}

// Root sum of squared 1s returns, distinct from the absolute net 30s move.
function variation(closes) {
  return Math.hypot(...closes.slice(1).map((v,i) => 1e4 * (v.close / closes[i].close - 1)));
}

function train(ticks) {
  const {seed, events, end} = observe(ticks);
  const rows = events.filter(row => row.status === 'settled');
  const split = median(rows.map(r => r.trail));
  const magnitude = rs => median(rs.map(r => Math.abs(r.actual)));
  const weights = [seed.w, ...['BTC','ETH','HYPE','SOL'].map(a => {
    const {checkpoint} = replay(a, ticks);
    if (!checkpoint.n) throw Error('Missing training asset');
    return checkpoint.w;
  })];
  return {
    seed, pooled: {...seed, w: seed.w.map((_,i) => mean(weights.map(w => w[i])))},
    split, median: magnitude(rows), low: magnitude(rows.filter(r => r.trail <= split)),
    high: magnitude(rows.filter(r => r.trail > split)), volatility: median(rows.map(r => r.realized)), end,
  };
}

function paper(tape, mask) {
  const control = SCALP_BOT_SUITE.bots.find(b => b.id === 'suite-1');
  // Bind delay randomness to the same clock across arms, even after a veto.
  let clock, auto, started = 0, trades = 0, total = 0, eligible = 0, accepted = 0;
  for (const tick of tape) {
    if (!tick) { auto = null; continue; }
    const {nowMs, price, call, signal} = tick;
    clock = nowMs;
    if (!auto) {
      auto = new AutoTrader({random: () => seeded(clock)()});
      const result = auto.start({mode: 'paper', options: {...control.options, forever: true, maxTrades: 1},
        payout: control.payout, call: null, nowMs});
      if (!result.ok) throw Error(result.errors.join(' '));
    }
    const event = auto.paperStep({nowMs, price});
    if (event === 'closed' || event === 'liquidated') {
      trades++;
      total += auto.snapshot().results.at(-1).netPct;
    }
    if (!call) continue;
    const block = signal && !mask[eligible] ? 'forecast veto' : '';
    if (signal) { eligible++; if (!block) accepted++; }
    if (auto.onCall({call, nowMs, price, block})?.type === 'open') started++;
  }
  const unresolved = started - trades;
  return {eligible, accepted, started, trades, unresolved,
    meanNetPctPerTrade: trades ? total/trades : null,
    // Bound each interrupted position or unfilled intent by total stake loss.
    adverseNetPctPerWindow: eligible ? (total - unresolved*100)/eligible : null};
}

export function vetoStudy(tape) {
  const entries = tape.filter(t => t?.signal);
  const mask = entries.map(t => t.allow);
  const control = paper(tape, mask.map(() => true)), filtered = paper(tape, mask);
  // A conditional randomization control, never a tradable rule. Shuffle vetoes
  // within each direction, preserving the number accepted before cooldown.
  const groups = ['up','down'].map(s => entries.flatMap((t,i) => t.signal === s ? [i] : []));
  const random = seeded(20261216);
  const draws = Array.from({length: 99}, () => {
    const copy = mask.slice();
    for (const group of groups) {
      for (let i = group.length-1; i > 0; i--) {
        const a = group[i], b = group[Math.floor(random()*(i+1))];
        [copy[a],copy[b]] = [copy[b],copy[a]];
      }
    }
    return paper(tape, copy);
  });
  return {control, filtered, random: {draws: draws.length, accepted: draws[0].accepted,
    meanTrades: mean(draws.map(d => d.trades)), meanUnresolved: mean(draws.map(d => d.unresolved)),
    meanNetPctPerTrade: mean(draws.map(d => d.meanNetPctPerTrade).filter(Number.isFinite)),
    adverseNetPctPerWindow: mean(draws.map(d => d.adverseNetPctPerWindow).filter(Number.isFinite))}};
}

function score(session, fit) {
  const {events, tape, first, end, stale, duplicates} = session;
  const rows = events.filter(row => row.status === 'settled');
  const mae = fn => mean(rows.map(r => Math.abs(fn(r))));
  const metric = (key,fn) => Object.fromEntries(Object.keys(events[0]?.[key] ?? {}).map(k => [k,fn(k)]));
  const magnitudeMaeBp = metric('magnitude', k => mae(r => Math.abs(r.actual) - r.magnitude[k]));
  const directionMaeBp = metric('direction', k => mae(r => r.actual - r.direction[k]));
  return {first, end, stale, duplicates, issued: events.length, settled: rows.length,
    pending: events.filter(r => r.status === 'pending').length,
    canceled: events.filter(r => r.status === 'canceled').length,
    magnitudeMaeBp, directionMaeBp,
    // Adaptation has to beat both the same starting model and a flat forecast.
    adaptiveGainBp: rows.length ? Math.min(directionMaeBp.frozen, directionMaeBp.unchanged)
      - directionMaeBp.adaptive : null,
    directionHits: metric('direction', k => rows.filter(r => r.actual*r.direction[k] > 0).length),
    volatilityMaeBp: {persistence: mae(r => r.realized-r.trail), median: mae(r => r.realized-fit.volatility)},
    improvementBp: rows.length ? magnitudeMaeBp.median - magnitudeMaeBp.conditional : null,
    paper: vetoStudy(tape), events};
}

export function run(paths = []) {
  const model = readFileSync(new URL('../../extension/src/1000x/sniper-forecast.js', import.meta.url));
  const modelSha256 = hash(model);
  if (modelSha256 !== '85a7dc775ab0e2c3c0c01c4dc0e794d5a17c9f3347e20a916662eda33193997d') {
    throw Error('Forecast source changed. Register a new model version.');
  }
  const training = load(archive('ticks-live'));
  if (training.sha256 !== 'a3237899d3f654e944dbb9e7ec9be823515eac4081bf1d957511ccf06b9db59c') {
    throw Error('Training archive changed');
  }
  const fit = train(training.ticks);
  let cutoff = fit.end;
  const sessions = (paths.length ? paths : [archive('ticks-live-20261128')]).map(path => {
    const {ticks, sha256} = load(path);
    const session = observe(ticks, fit);
    if (session.first <= cutoff) throw Error('Test sessions overlap or precede training');
    cutoff = session.end;
    return {sha256, ...score(session, fit)};
  });
  return {scope: 'Exploratory ZEC 30s oracle replay. Paper A uses fixed tile votes and simulated timing and payouts. No execution evidence.',
    training: {sha256: training.sha256, modelSha256, ...fit}, sessions,
    blocks: sessions.map(s => s.improvementBp).filter(Number.isFinite)};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(JSON.stringify(run(process.argv.slice(2))));
}
