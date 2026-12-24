import { MARKETS } from './model.js';
import { decodeHistory, JUPITER_ENDPOINTS } from '../1000x/feed.js';
import { extensionConnected } from '../core/page-runtime.js';

const PERPS = 'https://perps-api.jup.ag/v1/';
const GUM = 'https://api.gum.ag/app/perps/';
const PRICES = PERPS + 'pyth/fixed_rate%40200ms/prices';
const decimal = value => typeof value === 'number' ? value
  : typeof value === 'string' && /^-?\d+(\.\d+)?$/.test(value) ? Number(value) : NaN;
const positive = value => Number.isFinite(value) && value > 0;

function marketFor(asset) {
  if (!Object.hasOwn(MARKETS, asset)) throw new Error('Unsupported Perps market.');
  return MARKETS[asset];
}

// Jupiter routes by ticker alone. Its JLP routes cannot distinguish a
// same-ticker GUM contract. A fresh catalog row must verify every GUM order.
export function monitorMarket(key) {
  const match = typeof key === 'string' && /^(JLP|GUM):([A-Z][A-Z0-9]{0,11})$/.exec(key);
  if (!match) return null;
  const [, venue, symbol] = match;
  const known = MARKETS[symbol];
  if (known?.venue === 'JLP') return venue === 'JLP' ? { ...known, symbol } : null;
  return venue === 'GUM' ? { venue, symbol } : null;
}

function snapshotMarket(asset, key) {
  if (key === undefined) return marketFor(asset);
  const market = monitorMarket(key);
  if (!market || market.symbol !== asset) throw new Error('Unsupported monitor market.');
  return market;
}

const failure = (code, message) => Object.assign(new Error(message), { code });
const inExtension = () => globalThis.location?.protocol === 'chrome-extension:';

// A panel iframe can survive its extension. The old frame loses Chrome's
// host access, even though fetch and the rest of its JavaScript still run.
export function marketContextActive() {
  return !inExtension() || extensionConnected(); // Offline research scripts also use this module.
}

function requireContext() {
  if (!marketContextActive()) throw failure('market_context_lost', 'Extension reloaded. Refresh the Jupiter tab.');
}

async function requireGumAccess(signal) {
  // Do not start an unprivileged request. GUM does not send a CORS grant.
  // The old extension may disappear before a pending permission check settles.
  let cancel;
  const aborted = new Promise((_, reject) => {
    cancel = () => reject(signal.reason);
    signal.addEventListener('abort', cancel, { once: true });
  });
  let granted;
  try {
    granted = await Promise.race([chrome.permissions.contains({ origins: [GUM + '*'] }), aborted]);
  } catch {
    signal.throwIfAborted();
    throw failure('market_context_lost', 'Cannot verify extension access. Refresh the Jupiter tab.');
  } finally {
    signal.removeEventListener('abort', cancel);
  }
  requireContext();
  if (granted !== true) {
    throw failure('market_permission_required', 'GUM data blocked. Check Chrome site access for api.gum.ag.');
  }
}

export async function readJson(url, signal) {
  const timeout = AbortSignal.timeout(10000);
  const lifetime = signal ? AbortSignal.any([signal, timeout]) : timeout;
  try {
    lifetime.throwIfAborted();
    requireContext();
    if (inExtension() && String(url).startsWith(GUM)) {
      await requireGumAccess(lifetime);
      lifetime.throwIfAborted();
      requireContext();
    }
    const response = await fetch(url, {
      signal: lifetime, credentials: 'omit', redirect: 'error', cache: 'no-store',
    });
    requireContext();
    if (!response.ok) throw failure('market_http_error', `Public market request returned HTTP ${response.status}.`);
    const payload = await response.json();
    lifetime.throwIfAborted();
    requireContext();
    return payload;
  } catch (error) {
    requireContext();
    signal?.throwIfAborted();
    if (error?.name === 'SyntaxError') throw failure('market_response_invalid', 'Public market data is invalid.');
    if (error?.name === 'TypeError' || timeout.aborted) {
      throw failure('market_network_unavailable', 'Public market data is temporarily unavailable.');
    }
    throw error;
  }
}

export function jlpTerms(asset, payload, direction) {
  const market = marketFor(asset);
  const baseBps = decimal(payload?.openFeePercent) * 100;
  const maxImpactBps = decimal(payload?.maxPriceImpactFeePercent) * 100;
  const carryBps = decimal(direction === 1 ? payload?.longBorrowRatePercent : payload?.shortBorrowRatePercent) * 100;
  if (market.venue !== 'JLP' || !positive(baseBps) || !positive(maxImpactBps) || !(carryBps >= 0)) {
    throw new Error('JLP fee or borrow fields are unavailable.');
  }
  return { ...market, baseBps, maxImpactBps, carryBps, maintenanceBps: 20 };
}

function gumRow(asset, catalog, now) {
  const matches = Array.isArray(catalog) ? catalog.filter(row => row?.symbol === asset) : [];
  const row = matches[0];
  if (matches.length !== 1 || !positive(row.markPrice) || !positive(row.timestamp)
      || row.timestamp < now - 20 || row.timestamp > now + 5) {
    throw new Error('GUM mark unavailable.');
  }
  return row;
}

export function gumTerms(asset, catalog, funding, now, key) {
  const market = snapshotMarket(asset, key);
  const row = gumRow(asset, catalog, now);
  const tier = row?.riskTiers?.[0];
  const limits = row?.orderLimitConfig?.market;
  if (market.venue !== 'GUM' || funding?.symbol !== asset
      || !Number.isFinite(funding.rateBps1h) || !positive(funding.fundingUpdateTimestamp)
      || funding.fundingUpdateTimestamp < now - 300 || funding.fundingUpdateTimestamp > now + 5
      || (key === undefined && !positive(row?.makerFeeBps))
      || ![row?.maxLeverage, row?.takerFeeBps,
        row?.liquidationFeeBps, tier?.maintenanceMarginRatioBps,
        tier?.notionalCap, limits?.maxOpenOrderNotional, limits?.minOrderNotional,
        limits?.maxOpenOrderQty, row?.stepSize].every(positive)) {
    throw new Error('GUM mark, funding or maintenance fields are unavailable.');
  }
  const monitor = key === undefined ? {} : {
    active: row.status === 'active',
    tierMax: tier.maxLeverage, minQty: limits.minOrderQty, maxCloseQty: limits.maxCloseOrderQty,
    maxCloseOrder: limits.maxCloseOrderNotional, maxPosition: row.maxAccountPositionNotional,
    room: positive(row.maxMarketOpenInterest) && Number.isFinite(row.openInterest) && row.openInterest >= 0
      ? row.maxMarketOpenInterest - row.openInterest : 0,
  };
  return {
    terms: { ...market, ...monitor, address: row.pubkey, max: row.maxLeverage, baseBps: row.takerFeeBps, makerBps: row.makerFeeBps,
      maintenanceBps: tier.maintenanceMarginRatioBps, firstTierCap: tier.notionalCap,
      maxOrder: limits.maxOpenOrderNotional, minOrder: limits.minOrderNotional,
      maxQty: limits.maxOpenOrderQty, stepSize: row.stepSize, liquidationBps: row.liquidationFeeBps, carryBps: funding.rateBps1h },
    mark: { time: row.timestamp, price: row.markPrice },
  };
}

export function parseJlpPrices(asset, value, now) {
  const market = marketFor(asset);
  if (market.venue !== 'JLP' || !Array.isArray(value?.data) || value.data.length > 150) {
    throw new Error('Invalid Pyth price response.');
  }
  const byTime = new Map();
  for (const row of value.data) {
    if (row?.price_feed_id !== market.feed || !Number.isSafeInteger(row.feed_update_timestamp)
        || !Number.isSafeInteger(row.price) || !Number.isInteger(row.exponent) || Math.abs(row.exponent) > 18) continue;
    const point = { price: row.price * 10 ** row.exponent, time: row.feed_update_timestamp / 1000000 };
    if (positive(point.price) && point.time >= now - 25 && point.time <= now + 2) {
      if (byTime.has(point.time) && byTime.get(point.time).price !== point.price) throw new Error('Conflicting oracle samples.');
      byTime.set(point.time, point);
    }
  }
  const points = [...byTime.values()].sort((a, b) => a.time - b.time);
  if (!points.length || points.at(-1).time < now - 12) throw new Error('Pyth price is stale.');
  return points;
}

export function parseGumMinutes(asset, payload) {
  if (!Array.isArray(payload) || payload.length > 5000) throw new Error('Invalid GUM candle response.');
  const seen = new Map();
  for (const row of payload) {
    if (row?.s !== asset || row.i !== '1m' || !Number.isSafeInteger(row.t) || row.t % 60000
        || row.T !== row.t + 60000 || ![row.o, row.h, row.l, row.c].every(positive)
        || row.h < Math.max(row.o, row.c, row.l) || row.l > Math.min(row.o, row.c, row.h)) {
      throw new Error('Invalid GUM candle row.');
    }
    const candle = { time: row.t / 1000, open: row.o, high: row.h, low: row.l, close: row.c };
    if (seen.has(candle.time) && JSON.stringify(seen.get(candle.time)) !== JSON.stringify(candle)) {
      throw new Error('Conflicting GUM candles.');
    }
    seen.set(candle.time, candle);
  }
  return [...seen.values()].sort((a, b) => a.time - b.time);
}

export async function readMinutes(asset, from, to, signal) {
  const market = marketFor(asset);
  const query = new URLSearchParams({ from: String(from), to: String(to) });
  if (market.venue === 'JLP') {
    query.set('symbol', asset + 'USD');
    query.set('resolution', '1');
    const rows = decodeHistory(await readJson(JUPITER_ENDPOINTS.history + '?' + query, signal), {
      intervalSec: 60, nowMs: Date.now(),
    });
    return rows.filter(row => row.time >= from && row.time + 60 <= to && row.closed);
  }
  query.set('interval', '1m');
  const rows = parseGumMinutes(asset, await readJson(GUM + 'ohlcv/' + asset + '?' + query, signal));
  return rows.filter(row => row.time >= from && row.time + 60 <= to);
}

async function jlpPoints(asset, market, now, signal) {
  const query = new URLSearchParams({ feedId: String(market.feed), fromMs: String((now - 11) * 1000), toMs: String((now - 1) * 1000) });
  return parseJlpPrices(asset, await readJson(PRICES + '?' + query, signal), now);
}

// A held position needs its own verified price even when opening is paused
// or the funding / borrowing service is unavailable. Never switch contracts.
export async function readExitPrices(asset, signal, key, plan) {
  const market = snapshotMarket(asset, key);
  const now = Math.floor(Date.now() / 1000);
  if (market.venue === 'JLP') {
    if (plan.feed !== market.feed) throw new Error('JLP feed changed.');
    const points = await jlpPoints(asset, market, now, signal);
    return { points, mark: points.at(-1) };
  }
  const row = gumRow(asset, await readJson(GUM + 'markets', signal), now);
  if (!plan.address || row.pubkey !== plan.address) throw new Error('GUM market changed.');
  return { mark: { time: row.timestamp, price: row.markPrice } };
}

export async function readSnapshot(asset, signal, key) {
  const market = snapshotMarket(asset, key);
  const now = Math.floor(Date.now() / 1000);
  if (market.venue === 'JLP') {
    const [pool, points] = await Promise.all([
      readJson(PERPS + 'pool-info?mint=' + market.mint, signal),
      jlpPoints(asset, market, now, signal),
    ]);
    return { points, mark: points.at(-1), long: jlpTerms(asset, pool, 1), short: jlpTerms(asset, pool, -1) };
  }
  const [catalog, funding] = await Promise.all([readJson(GUM + 'markets', signal), readJson(GUM + 'fundingRate/' + asset, signal)]);
  const { terms, mark } = gumTerms(asset, catalog, funding, now, key);
  return { points: [mark], mark, long: terms, short: terms };
}
