// Offline only. Session one supplies coefficients, never bars or pending labels,
// to session two. No changes to the extension's saved state or policy.
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
import { SniperForecast } from '../../extension/src/1000x/sniper-forecast.js';
import { SecondBars } from '../../extension/src/1000x/scalp-indicators.js';
import { quoteFresh } from '../../extension/src/1000x/exit-guard.js';

const coins = ['BTC', 'ETH', 'HYPE', 'SOL', 'ZEC'];
const mean = xs => xs.reduce((a, b) => a + b, 0) / xs.length;

function load(name) {
  const raw = readFileSync(new URL('../json/scalp-1s-20261127/' + name + '.jsonl.gz', import.meta.url));
  const ticks = gunzipSync(raw).toString().trim().split('\n').map(line => JSON.parse(line));
  validate(ticks);
  return {
    ticks,
    source: {
      name, sha256: createHash('sha256').update(raw).digest('hex'),
      firstReceiptMs: ticks[0].r, lastReceiptMs: ticks.at(-1).r,
    },
  };
}

function validate(ticks) {
  if (!ticks.length) throw Error('Empty session');
  let previous = 0;
  for (const { a, e, r, p } of ticks) {
    if (!coins.includes(a) || !Number.isSafeInteger(e) || !Number.isSafeInteger(r) ||
        e <= 0 || r <= 0 || r < previous || !Number.isFinite(p) || p <= 0) {
      throw Error('Invalid or unordered tick');
    }
    previous = r;
  }
}

// Rewarm on exactly 31 closes. No test label is presented to a frozen model.
function predict(asset, checkpoint, closes) {
  const frozen = new SniperForecast(asset, checkpoint);
  for (const bar of closes) frozen.observe(bar);
  if (!frozen.pending || frozen.state.n !== checkpoint.n) throw Error('Invalid frozen forecast');
  return frozen.pending.bps;
}

export function replay(asset, ticks, seed, sharedWeights) {
  validate(ticks);
  const bars = new SecondBars(), model = new SniperForecast(asset, seed);
  if (seed && (model.state.n !== seed.n || ticks[0].e <= (seed.end + 1) * 1000)) {
    throw Error('Training checkpoint mismatch or overlap');
  }
  const rows = [];
  let last = 0, issued = 0, settled = 0, prediction, stale = 0;
  for (const { a, e, p, r } of ticks) {
    if (a !== asset || e <= last) continue;
    last = e;
    const quote = { price: p, exchangeMs: e, receivedMs: r };
    bars.push(quote);
    const bar = bars.bars.at(-1);
    const fresh = quoteFresh(quote, r);
    if (!fresh) stale++;
    const prior = model.pending;
    const checkpoint = model.observe(fresh && bar?.time === Math.floor(e / 1000) - 1 ? bar : null);
    if (checkpoint) {
      settled++;
      if (seed) {
        if (bar.time !== prior.due || prediction.due !== prior.due) throw Error('Unmatched settlement');
        rows.push({ ...prediction, actual: 1e4 * (bar.close / prior.base - 1) });
      }
    }
    if (model.pending && model.pending !== prior) {
      issued++;
      if (seed) {
        const closes = bars.bars.slice(-31);
        prediction = {
          due: model.pending.due,
          forecasts: {
            adaptive: model.pending.bps,
            frozen: predict(asset, seed, closes),
            pooledFrozen: predict(asset, { ...seed, w: sharedWeights }, closes),
            unchanged: 0,
            momentum: 1e4 * (bar.close / closes[0].close - 1),
          },
        };
      }
    }
  }
  const pending = Number(Boolean(model.pending));
  return { checkpoint: model.state, rows, coverage: {
    issued, settled, canceled: issued - settled - pending, pending, staleTicks: stale,
  } };
}

// Optimistic feasibility screen only. The oracle is not an executable quote.
// Each accepted event is an independent fully closed long. No compounding.
export function costScreen(rows, key, sideBp = 27) {
  const f = sideBp / 10000;
  const hurdle = 1e4 * 2 * f / (1 - f);
  return [0, hurdle].map(threshold => {
    const accepted = rows.filter(row => row.forecasts[key] > threshold);
    const net = accepted.map(row => 1e4 * ((1 + row.actual / 1e4) * (1-f)/(1+f) - 1));
    return {
      thresholdBp: threshold, oneWayBp: sideBp, accepted: accepted.length,
      meanNetBpPerTrade: net.length ? mean(net) : null,
      meanNetBpPerWindow: net.reduce((a, b) => a+b, 0) / rows.length,
    };
  });
}

function summarize(rows) {
  if (!rows.length) throw Error('No matched outcomes');
  const loss = (r, k) => Math.abs(r.forecasts[k] - r.actual);
  return Object.fromEntries(Object.keys(rows[0].forecasts).map(k => {
    const calls = rows.filter(r => r.actual !== 0 && r.forecasts[k] !== 0);
    const hits = calls.filter(r => Math.sign(r.forecasts[k]) === Math.sign(r.actual)).length;
    return [k, {
      hypotheticalLong: costScreen(rows, k),
      maeBp: mean(rows.map(r => loss(r, k))),
      directionCalls: calls.length,
      directionHits: hits,
      directionAccuracy: calls.length ? hits / calls.length : null,
      meanAbsoluteLossMinusFrozenBp: mean(rows.map(r => loss(r, k) - loss(r, 'frozen'))),
    }];
  }));
}

export function run() {
  const train = load('ticks-live'), test = load('ticks-live-20261128');
  if (train.source.lastReceiptMs >= test.source.firstReceiptMs ||
      Math.max(...train.ticks.map(t => t.e)) >= Math.min(...test.ticks.map(t => t.e))) {
    throw Error('Sessions overlap');
  }
  const fitted = coins.map(asset => replay(asset, train.ticks));
  if (fitted.some(f => !f.coverage.settled)) throw Error('No training labels');
  const shared = fitted[0].checkpoint.w.map((_, i) => mean(fitted.map(f => f.checkpoint.w[i])));
  return {
    design: '30s non-overlapping Jupiter oracle forecasts. Pooled frozen weights average five session-one coin models equally. Momentum repeats the trailing 30s return. Direction excludes zero predictions and flat outcomes.',
    limitations: 'Two previously inspected sessions. Oracle close errors omit executable prices and costs. No evidence of profitability or independent confirmation.',
    train: train.source, test: test.source,
    results: Object.fromEntries(coins.map((asset, i) => {
      const { rows, coverage } = replay(asset, test.ticks, fitted[i].checkpoint, shared);
      return [asset, { train: fitted[i].coverage, test: coverage, scores: summarize(rows) }];
    })),
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(JSON.stringify(run(), null, 2));
}
