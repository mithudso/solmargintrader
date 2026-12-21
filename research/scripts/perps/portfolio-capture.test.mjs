import test from 'node:test';
import assert from 'node:assert/strict';
import { capturePortfolio, validatePortfolio } from './portfolio-capture.mjs';

const start = Date.UTC(2025, 0, 1) / 1000;
const end = start + 16 * 3600; // two GUM pages, including one partial page
const sequence = (n, fn) => Array.from({ length: n }, (_, i) => fn(i));

function fixture(url) {
  const { hostname, pathname, searchParams: q } = new URL(url);
  const now = Math.floor(Date.now() / 1000);
  const from = Number(q.get('from'));
  const to = Number(q.get('to'));
  if (hostname === 'perps-api.jup.ag') {
    if (pathname.endsWith('/pool-info')) return {
      openFeePercent: 0.06, maxPriceImpactFeePercent: 0.94, longBorrowRatePercent: 0.002, shortBorrowRatePercent: 0.001,
    };
    if (pathname.endsWith('/prices')) return { data: [{
      price_feed_id: Number(q.get('feedId')), feed_update_timestamp: now * 1e6, price: 100, exponent: 0,
    }] };
    if (pathname.endsWith('/history')) {
      const t = sequence((to - from) / 60, i => from + i * 60);
      const values = t.map(() => 100);
      return { s: 'ok', t, o: values, h: values, l: values, c: values, v: t.map(() => 0) };
    }
  }
  if (hostname === 'api.gum.ag') {
    const asset = pathname.split('/').at(-1);
    if (pathname.endsWith('/markets')) return ['HYPE', 'ZEC'].map(symbol => ({
      symbol, timestamp: now, markPrice: 100, maxLeverage: 25, stepSize: 0.01,
      takerFeeBps: 3.5, makerFeeBps: 0.5, liquidationFeeBps: 75,
      riskTiers: [{ maintenanceMarginRatioBps: 200, notionalCap: 25000 }],
      orderLimitConfig: { market: { maxOpenOrderNotional: 20000, minOrderNotional: 5, maxOpenOrderQty: 250 } },
    }));
    if (pathname.includes('/ohlcv/')) {
      return sequence((to - from) / 60 + 1, i => ({
        s: asset, i: '1m', t: (from + i * 60) * 1000, T: (from + (i + 1) * 60) * 1000,
        o: 100, h: 100, l: 100, c: 100, n: i,
      }));
    }
    if (pathname.endsWith('/history')) return {
      entries: sequence(17, i => ({ symbol: pathname.split('/').at(-2), timestamp: end - i * 3600, rateBps1h: -i / 10 })),
    };
    if (pathname.includes('/fundingRate/')) return { symbol: asset, rateBps1h: 0.13, fundingUpdateTimestamp: now };
  }
  throw new Error('Unexpected endpoint');
}

test('public capture clips inclusive pages, preserves zero trades and orders funding through the closing hour', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(options.credentials, 'omit');
    assert.equal(options.method ?? 'GET', 'GET');
    assert.equal(options.redirect, 'error');
    return { ok: true, json: async () => fixture(url) };
  });
  const capture = await capturePortfolio(start, end);
  const { HYPE, ETH } = capture.markets;
  assert.equal(HYPE.minutes.length, 960);
  assert.equal(HYPE.minutes[900].trades, 0);
  assert.equal(HYPE.minutes.at(-1).time, end - 60);
  assert.equal(HYPE.funding.length, 17);
  assert.deepEqual(HYPE.funding[0], { time: start, rateBps1h: -1.6 });
  assert.equal(HYPE.funding.at(-1).time, end);
  assert.equal(ETH.long.carryBps, 0.2);
  assert.equal(ETH.short.carryBps, 0.1);
  assert.equal(ETH.minutes[0].volume, 0);
  assert.equal(ETH.minutes[0].trades, undefined);
  assert.deepEqual(ETH.funding, []);
  for (const invalidate of [
    x => delete x.markets.SOL,
    x => x.markets.BTC.minutes.splice(99, 1),
    x => { x.markets.BTC.minutes[9].time += 60; },
    x => { x.markets.ETH.short.carryBps = NaN; },
    x => { x.markets.ETH.long.feed = 1; },
    x => { x.markets.SOL.sources = x.markets.BTC.sources; },
    x => { x.markets.ZEC.minutes[0].high = 101; },
    x => { x.markets.ZEC.minutes[8].low = 101; },
    x => { x.markets.HYPE.minutes[2].trades = -1; },
    x => x.markets.HYPE.funding.pop(),
    x => { x.markets.HYPE.funding[0].rateBps1h = null; },
  ]) {
    const changed = structuredClone(capture);
    invalidate(changed);
    assert.throws(() => validatePortfolio(changed));
  }
});

test('invalid windows fail before any public read', async t => {
  const read = t.mock.method(globalThis, 'fetch', () => { throw new Error('Unexpected request'); });
  await assert.rejects(capturePortfolio(start + 60, end), /past UTC hours/);
  await assert.rejects(capturePortfolio(end, start), /past UTC hours/);
  await assert.rejects(capturePortfolio(start, start + 91 * 86400), /past UTC hours/);
  assert.equal(read.mock.callCount(), 0);
});
