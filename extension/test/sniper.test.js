import test from 'node:test';
import assert from 'node:assert/strict';
import { sniperPanel, validScan } from '../src/1000x/sniper.js';

const close = 1_800_000_000;
const rows = Array.from({ length: 25 }, (_, i) => ({
  id: i + 1, name: 'Rule ' + (i + 1), status: 'unavailable', reason: 'Needs data', weight: null, trades: null, net_pct: null,
}));
const long = { ...rows[0], status: 'long', reason: '', weight: 0.25, trades: 2, net_pct: -1.2 };
rows[0] = long;
rows[1] = { ...rows[1], status: 'cash', reason: '', weight: 0, trades: 0 };
const scan = { version: 1, source: 'Coinbase spot', asset: 'SOL', step: 3600, bars: 300, as_of: close, expires_at: close + 3600, regime: 'Uncertain', rows };
const valid = data => validScan(data, 'SOL', 3600, close * 1000);

test('Spot scans have an exact UTC close, asset, interval, version, size and expiry', () => {
  assert.ok(valid(scan));
  for (const changes of [{ version: 2 }, { asset: 'ETH' }, { step: 300 }, { source: 'unknown' },
    { bars: 99 }, { bars: 1501 }, { as_of: close - 1, expires_at: close + 3599 }, { expires_at: close + 3601 }]) {
    assert.equal(valid({ ...scan, ...changes }), false);
  }
  for (const now of [NaN, close * 1000 - 1, (close + 3600) * 1000]) assert.equal(validScan(scan, 'SOL', 3600, now), false);
});

test('a partial spot scan recovers v2 and BTC 200 before expiry without polling for unrelated bots', async t => {
  const ready = { ...scan, v2: {
    asset: 'SOL', version: 2, step: scan.step, as_of: close, day: close - close % 86400,
    trend: true, switch: false, breakout: false, pulse: true, status: 'long', reason: 'Confirmed',
    weight: 1, btc: 1, breadth: 3, regime: 'Strong uptrend',
    metrics: { rsi: 62, atr: 3, volume: 1, volatility: 20, gap: 5, stress: 3, price: 100 },
    leaders: ['ETH', 'SOL', 'BTC', 'LINK', 'LTC'].map((asset, i) =>
      ({ asset, above: i < 3, day: 0, week: 4 - i, month: -3 })),
  } };
  const previous = { chrome: globalThis.chrome, document: globalThis.document };
  globalThis.document = { getElementById: () => ({ addEventListener() {} }) };
  let response = scan, calls = 0, active = 'v2', now = close * 1000;
  globalThis.chrome = { runtime: { async sendMessage() {
    calls++;
    if (!response) throw new Error('native host offline');
    return { result: { ok: true, result: response } };
  } } };
  t.mock.method(Date, 'now', () => now);
  const panel = sniperPanel({ asset: 'SOL', runningSteps: () => new Set([scan.step]),
    botState: id => id === active });
  t.after(() => { panel.dispose(); Object.assign(globalThis, previous); });
  const advance = async ms => {
    now += ms;
    panel.sync();
    await Promise.resolve();
  };
  await advance(0);
  assert.equal(panel.scans.get(scan.step), scan);
  await advance(59999);
  assert.equal(calls, 1);
  await advance(1);
  assert.equal(calls, 2);
  active = 17;
  await advance(60000);
  assert.equal(calls, 2);
  active = 'btc200';
  response = ready;
  await advance(1);
  assert.equal(panel.scans.get(scan.step), ready);
  await advance(60000);
  assert.equal(calls, 3);
  response = null;
  await advance(scan.expires_at * 1000 - now);
  assert.equal(calls, 4);
  assert.equal(panel.scans.has(scan.step), false);
});

test('A missing, duplicated, hedged or inconsistent result invalidates the entire scan', () => {
  for (const invalid of [null, rows.slice(1), [...rows, long], [rows[1], ...rows.slice(1)]]) {
    assert.equal(valid({ ...scan, rows: invalid }), false);
  }
  for (const id of [18, 24]) assert.equal(valid({ ...scan, rows: rows.with(id - 1, { ...long, id }) }), false);
  for (const diff of [{ status: 'cash' }, { status: 'short' }, { weight: 0 }, { weight: 2 }, { trades: -1 }, { net_pct: NaN }]) {
    assert.equal(valid({ ...scan, rows: [{ ...long, ...diff }, ...rows.slice(1)] }), false);
  }
});
