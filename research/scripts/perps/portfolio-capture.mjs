/** Public 1-minute Jupiter Perps history. The output is an offline study input. */
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { JUPITER_ENDPOINTS } from '../../../extension/src/1000x/feed.js';
import { parseGumMinutes, readJson, readMinutes, readSnapshot } from '../../../extension/src/perps/market.js';
import { MARKETS } from '../../../extension/src/perps/model.js';
import { validateCapture } from './lib/zec-gum-replay.mjs';

const GUM = 'https://api.gum.ag/app/perps/';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');

async function retry(fn) {
  for (let attempt = 0; ; attempt++) {
    try { return await fn(); }
    catch (error) {
      if (attempt >= 2) throw error;
      await delay(1500 * 2 ** attempt);
    }
  }
}

async function pages(from, end, step, load) {
  const rows = [];
  for (let t = from; t < end; t += 3 * step) {
    const starts = [t, t + step, t + 2 * step].filter(start => start < end);
    const results = await Promise.all(starts.map(start => retry(() => load(start, Math.min(start + step, end)))));
    for (const page of results) rows.push(...page);
    await delay(125);
  }
  return rows;
}

async function gumMinutes(asset, from, to) {
  const data = await readJson(GUM + 'ohlcv/' + asset + '?' + new URLSearchParams({ from, to, interval: '1m' }));
  const bars = parseGumMinutes(asset, data);
  if (bars.length !== data.length || data.some(row => !Number.isSafeInteger(row.n) || row.n < 0)) {
    throw new Error(asset + ': missing trade count or duplicate GUM minute');
  }
  const counts = new Map(data.map(row => [row.t / 1000, row.n]));
  return bars.filter(bar => bar.time >= from && bar.time < to).map(bar => ({ ...bar, trades: counts.get(bar.time) }));
}

async function distributions(asset, start, end) {
  const query = new URLSearchParams({ startTime: start, endTime: end - 3600, limit: 500 });
  const { entries } = await readJson(GUM + 'fundingRate/' + asset + '/history?' + query);
  if (!Array.isArray(entries) || entries.some(row => row.symbol !== asset)) throw new Error('Invalid funding symbol');
  return entries.toReversed();
}

function sourcesFor(asset) {
  return MARKETS[asset].venue === 'GUM' ? {
    market: GUM + 'markets', candles: GUM + 'ohlcv/' + asset, funding: GUM + 'fundingRate/' + asset + '/history',
  } : {
    market: 'https://perps-api.jup.ag/v1/pool-info?mint=' + MARKETS[asset].mint,
    candles: JUPITER_ENDPOINTS.history + '?symbol=' + asset + 'USD&resolution=1',
  };
}

function validateSources(asset, sources) {
  if (!Object.entries(sourcesFor(asset)).every(([key, url]) => sources?.[key] === url)) {
    throw new Error(asset + ': unexpected market source');
  }
}

function market(asset, capturedAt, long, short, minutes, funding) {
  return {
    asset, capturedAt, sources: sourcesFor(asset),
    assumptions: long.venue === 'GUM' ? 'Trade candles, hourly historical funding and snapshot fees and limits'
      : 'Pyth price bars, side-specific snapshot borrow rates, fees and impact model held constant',
    long, short, minutes, funding: funding.map(({ timestamp, rateBps1h }) => ({ time: timestamp, rateBps1h })),
  };
}

async function collect(asset, start, end, zecFile) {
  if (asset === 'ZEC' && zecFile) {
    const bytes = await readFile(zecFile);
    const zec = JSON.parse(bytes);
    validateCapture(zec);
    validateSources(asset, zec.sources);
    if (zec.start !== start || zec.end !== end) throw new Error('ZEC window mismatch');
    return { ...market(asset, zec.capturedAt, zec.terms.long, zec.terms.short, zec.minutes, zec.funding), sourceSha256: sha(bytes) };
  }
  const { long, short } = await retry(() => readSnapshot(asset));
  const capturedAt = new Date().toISOString();
  const gum = long.venue === 'GUM';
  // Stay below the public endpoints' page limits. Validate the stitched
  // result rather than padding incomplete responses with invented prices.
  const minutes = await pages(start, end, (gum ? 900 : 4320) * 60, async (from, to) => {
    if (gum) return gumMinutes(asset, from, to);
    return (await readMinutes(asset, from, to)).map(({ time, open, high, low, close, volume }) => ({
      time, open, high, low, close, volume,
    }));
  });
  // A carried position can settle funding exactly at the right boundary.
  const funding = gum ? await pages(start, end + 3600, 168 * 3600, (from, to) => distributions(asset, from, to)) : [];
  return market(asset, capturedAt, long, short, minutes, funding);
}

const assets = ['BTC', 'ETH', 'SOL', 'ZEC', 'HYPE'];
const positive = value => Number.isFinite(value) && value > 0;

function validateWindow(start, end) {
  if (![start, end].every(t => Number.isSafeInteger(t) && t > 0 && t % 3600 === 0)
      || start >= end || end > Date.now() / 1000 || end - start > 90 * 86400) {
    throw new Error('Supply two past UTC hours up to 90 days apart.');
  }
}

function validateTerms(asset, terms) {
  const { venue, feed, mint, impactStep } = MARKETS[asset];
  if (terms?.venue !== venue || !positive(terms.max) || terms.max < 10 || !positive(terms.baseBps)
      || !positive(terms.maintenanceBps) || !Number.isFinite(terms.carryBps)
      || (venue === 'JLP' && (terms.feed !== feed || terms.mint !== mint || terms.impactStep !== impactStep
        || !positive(terms.maxImpactBps) || terms.carryBps < 0))
      || (venue === 'GUM' && ![terms.firstTierCap, terms.maxOrder, terms.minOrder, terms.stepSize,
        terms.maxQty, terms.liquidationBps, terms.makerBps].every(positive))) {
    throw new Error(asset + ': invalid 10x market terms');
  }
}

export function validatePortfolio({ version, start, end, markets }) {
  validateWindow(start, end);
  if (version !== 1 || !markets || Object.keys(markets).length !== assets.length) {
    throw new Error('Expected a version 1 five-market capture.');
  }
  for (const asset of assets) {
    const m = markets[asset];
    const gum = MARKETS[asset].venue === 'GUM';
    if (m?.asset !== asset || !(Date.parse(m.capturedAt) / 1000 >= end)) throw new Error(asset + ': invalid market identity');
    validateSources(asset, m.sources);
    validateTerms(asset, m.long);
    validateTerms(asset, m.short);
    if (!Array.isArray(m.minutes) || m.minutes.length !== (end - start) / 60
        || m.minutes.some(({ time, high, low, open, close, trades, volume }, i) =>
          time !== start + 60 * i || ![high, low, open, close].every(positive)
          || low > Math.min(open, close) || high < Math.max(open, close)
          || (volume !== undefined && (!Number.isFinite(volume) || volume < 0))
          || (!gum && trades !== undefined)
          || (gum && (!Number.isSafeInteger(trades) || trades < 0 || (!trades && high !== low))))) {
      throw new Error(asset + ': malformed OHLC or discontinuous minutes');
    }
    if (!Array.isArray(m.funding) || m.funding.length !== (gum ? (end - start) / 3600 + 1 : 0)
        || m.funding.some(({ time, rateBps1h }, i) => time !== start + 3600 * i || !Number.isFinite(rateBps1h))) {
      throw new Error(asset + ': invalid hourly funding history');
    }
  }
}

export async function capturePortfolio(start, end, zecFile) {
  validateWindow(start, end);
  const capture = { version: 1, start, end, markets: {} };
  for (const asset of assets) {
    capture.markets[asset] = await collect(asset, start, end, zecFile);
  }
  validatePortfolio(capture);
  return capture;
}

async function main() {
  const keys = ['start', 'end', 'output', 'zec', 'check'];
  const { values } = parseArgs({ options: Object.fromEntries(keys.map(k => [k, { type: 'string' }])) });
  let bytes;
  if (values.check) {
    if (Object.keys(values).length > 1) throw new Error('Use --check FILE alone.');
    bytes = await readFile(values.check, 'utf8');
    validatePortfolio(JSON.parse(bytes));
  } else {
    if (!values.output) throw new Error('Use --start ISO --end ISO --output FILE [--zec FILE], or --check FILE.');
    const start = Date.parse(values.start ?? '') / 1000;
    const end = Date.parse(values.end ?? '') / 1000;
    const capture = await capturePortfolio(start, end, values.zec);
    bytes = JSON.stringify(capture) + '\n';
    await writeFile(values.output, bytes, { flag: 'wx', mode: 0o600 });
  }
  console.log(JSON.stringify({ assets, sha256: sha(bytes) }));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
