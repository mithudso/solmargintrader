import test from 'node:test';
import assert from 'node:assert/strict';
import { validScan } from '../src/1000x/sniper.js';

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

test('A missing, duplicated, hedged or inconsistent result invalidates the entire scan', () => {
  for (const invalid of [null, rows.slice(1), [...rows, long], [rows[1], ...rows.slice(1)]]) {
    assert.equal(valid({ ...scan, rows: invalid }), false);
  }
  for (const id of [18, 24]) assert.equal(valid({ ...scan, rows: rows.with(id - 1, { ...long, id }) }), false);
  for (const diff of [{ status: 'cash' }, { status: 'short' }, { weight: 0 }, { weight: 2 }, { trades: -1 }, { net_pct: NaN }]) {
    assert.equal(valid({ ...scan, rows: [{ ...long, ...diff }, ...rows.slice(1)] }), false);
  }
});
