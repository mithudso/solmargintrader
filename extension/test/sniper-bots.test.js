import test from 'node:test';
import assert from 'node:assert/strict';

import { PaperBots } from '../src/1000x/paper-bots.js';

const boundary = 1_800_000_000;
const at = s => (boundary + s) * 1000;
const call = (direction, tier = 'strong') => ({ ready: true, direction, tier });
const up = call('up'), down = call('down'), mixed = call('flat', 'mixed');
const options = { closeOnOpposite: true, afterHold: 'showing', cooldownS: 0, swing: true };
const filter = { id: 17, step: 300 };
const bot = { id: 's', name: 'Sniper 17 · 5m', options, origin: 'sniper', sniper: filter };
const row = { id: 17, status: 'long', weight: 0.4 };
const scan = { as_of: boundary, expires_at: boundary + 300, step: 300, rows: [row] };

const market = { ...scan, asset: 'SOL', version: 1, source: 'Coinbase spot', v2: {
  asset: 'SOL', version: 2, step: 300, as_of: boundary, day: boundary - boundary % 86400,
  trend: true, switch: false, breakout: false, pulse: true, status: 'long', reason: 'Confirmed',
  weight: 0.5, btc: 1, breadth: 3, regime: 'Strong uptrend',
  metrics: { rsi: 62, atr: 3, volume: 1, volatility: 60, gap: 5, stress: 3, price: 100 },
  leaders: ['ETH', 'SOL', 'BTC', 'LINK', 'LTC'].map((asset, i) =>
    ({ asset, above: i < 3, day: 0, week: 4 - i, month: -3 })),
} };
const composite = { ...bot, sniper: { id: 'v2', step: 300, asset: 'SOL' } };

test('Sniper v2 requires a matching, complete market and an independent strong call', () => {
  const accepted = (patch, signal = up, time = at(0)) => {
    const bots = running(composite);
    const data = { ...market, v2: { ...market.v2, ...patch } };
    bots.onCall({ call: signal, price: 100, nowMs: time, scans: new Map([[300, data]]) });
    return bots.list(time)[0].status.includes('pressed');
  };
  assert.ok(accepted({}));
  assert.ok(!accepted({}, mixed));
  assert.ok(!accepted({}, up, at(300)));
  const control = { ...composite, id: 'control', sniper: { ...composite.sniper, id: 'btc200' } };
  const bots = running(composite, control);
  const neutral = { ...market, v2: { ...market.v2, btc: 0, status: 'cash', weight: 0 } };
  bots.onCall({ call: up, price: 100, nowMs: at(1), scans: new Map([[300, neutral]]) });
  assert.deepEqual(bots.list(at(1)).map(b => b.status.includes('pressed')), [false, true]);
  const { leaders } = market.v2;
  for (const patch of [{ asset: 'BTC' }, { step: 3600 }, { btc: 0 }, { regime: 'Distribution' },
    { trend: false }, { weight: 1 }, { pulse: false }, { breadth: 4 }, { breakout: true },
    { day: boundary }, { leaders: leaders.slice(1) }, { leaders: [...leaders].reverse() },
    { leaders: [...leaders.slice(0, 4), leaders[3]] }, { metrics: { ...market.v2.metrics, gap: NaN } }]) {
    assert.ok(!accepted(patch));
  }
});

test('BTC 200 refuses contradictory trend inputs even when the displayed gap is positive', () => {
  const bots = running({ ...composite, sniper: { ...composite.sniper, id: 'btc200' } });
  const scan = { ...market, v2: { ...market.v2, btc: -1, status: 'cash', weight: 0 } };
  bots.onCall({ call: up, nowMs: at(1), price: 100, scans: new Map([[300, scan]]) });
  assert.doesNotMatch(bots.list(at(1))[0].status, /pressed/);
});

test('A v2 position still receives exit calls after its market data expires', () => {
  const bots = running(composite);
  bots.onCall({ call: up, price: 100, nowMs: at(299), scans: new Map([[300, market]]) });
  bots.paperStep({ price: 100, nowMs: at(301) });
  assert.match(bots.list(at(301))[0].status, /long open/);
  bots.onCall({ call: down, price: 100, nowMs: at(318), scans: null });
  const result = bots.paperStep({ price: 100, nowMs: at(323) });
  assert.equal(result.length, 1);
  assert.equal(result[0].result.side, 'long');
});

function running(...specs) {
  const bots = new PaperBots({ random: () => 0 });
  for (const spec of specs) assert.equal(bots.add(spec).ok, true);
  assert.ok(bots.startAll({ call: mixed, nowMs: at(-1) }).every(r => r.ok));
  return bots;
}

test('Sniper bots reject missing, invalid and hedged rules and keep their own binding', () => {
  const bots = new PaperBots();
  for (const sniper of [undefined, null, {}, { ...filter, step: '300' }, { ...filter, step: 1 },
    ...[0, 1.1, 18, 24, 26, '1'].map(id => ({ ...filter, id }))]) {
    assert.equal(bots.add({ ...bot, sniper }).ok, false);
  }
  assert.equal(bots.add({ ...bot, origin: 'custom', sniper: null }).ok, false);
  const rule = { ...filter };
  assert.equal(bots.add({ ...bot, sniper: rule }).ok, true);
  rule.id = 3;
  bots.list()[0].sniper.id = 4;
  assert.deepEqual(bots.list()[0].sniper, filter);
  assert.equal(bots.list()[0].options.swing, false);
  assert.equal(options.swing, true);
});

test('numeric rules retain their window asset and refuse a different market or source', () => {
  const rule = { ...bot, sniper: { ...filter, asset: 'SOL' } };
  const accepts = patch => {
    const bots = running(rule);
    assert.equal(bots.list()[0].sniper.asset, 'SOL');
    bots.onCall({ call: up, nowMs: at(1), price: 100, scans: new Map([[300, { ...market, ...patch }]]) });
    return bots.list(at(1))[0].status.includes('pressed');
  };
  assert.ok(accepts({}));
  for (const patch of [{ asset: 'BTC' }, { asset: null }, { version: 2 }, { source: 'unknown' }])
    assert.ok(!accepts(patch));
  assert.equal(new PaperBots().add({ ...bot, sniper: { ...filter, asset: '' } }).ok, false);
});

test('Sniper requires matching fresh, nonzero long exposure and a strong up call at the press', () => {
  const accepted = (sniper, nowMs = at(1), signal = up, price = 100) => {
    const bots = running(bot);
    bots.onCall({ call: signal, nowMs, price, scans: new Map([[300, sniper]]) });
    return bots.list(Number.isFinite(nowMs) ? nowMs : at(1))[0].status.includes('pressed');
  };
  assert.equal(accepted(scan, at(0)), true);
  assert.equal(accepted(scan, at(300) - 1), true);
  for (const time of [at(0) - 1, at(300), NaN]) assert.equal(accepted(scan, time), false);
  for (const price of [null, Infinity, '100', 0]) assert.equal(accepted(scan, at(1), up, price), false);
  for (const signal of [down, mixed, call('up', 'lean'), { ...up, ready: false }]) assert.equal(accepted(scan, at(1), signal), false);
  for (const invalid of [null, undefined, {}, { ...scan, step: 3600, expires_at: boundary + 3600 },
    { ...scan, expires_at: boundary + 301 }, { ...scan, as_of: boundary - 1, expires_at: boundary + 299 },
    { ...scan, rows: [row, row] }, { ...scan, rows: [] }, { ...scan, rows: null }]) assert.equal(accepted(invalid), false);
  for (const invalid of [{ id: 7 }, { status: 'cash' }, { status: 'unavailable' },
    ...[0, -1, NaN, Infinity, 1.1, '1'].map(weight => ({ weight }))]) {
    assert.equal(accepted({ ...scan, rows: [{ ...row, ...invalid }] }), false);
  }
});

test('A blocked call cannot open later, and the Sniper filter leaves other paper bots alone', () => {
  const bots = running(bot, { ...bot, id: 'other', sniper: { id: 7, step: 300 } }, { id: 'control', name: 'Control', options });
  const open = s => bots.list(at(s)).filter(b => b.status.includes('pressed')).map(b => b.id);
  bots.onCall({ call: up, price: 100, nowMs: at(0), scans: null });
  assert.deepEqual(open(0), ['control']);
  bots.onCall({ call: up, price: 100, nowMs: at(1), scans: new Map([[300, scan]]) });
  assert.deepEqual(open(1), ['control']);
  bots.onCall({ call: mixed, price: 100, nowMs: at(2), scans: new Map([[300, scan]]) });
  bots.onCall({ call: up, price: 100, nowMs: at(3), scans: new Map([[300, scan]]) });
  assert.deepEqual(open(3), ['s', 'control']);
});

test('Scan expiry cannot cancel an accepted paper fill or hide opposite calls after the hold', () => {
  const bots = running({ ...bot, options: { ...options, closeOnOpposite: false, closeOnSecondOpposite: true } });
  bots.onCall({ call: up, price: 100, nowMs: at(299), scans: new Map([[300, scan]]) });
  bots.paperStep({ price: 100, nowMs: at(301) });
  assert.match(bots.list(at(301))[0].status, /long open/);
  bots.noteCall({ call: down, nowMs: at(317) });
  bots.onCall({ call: mixed, price: 100, nowMs: at(317), scans: null });
  bots.onCall({ call: down, price: 100, nowMs: at(318), scans: new Map([[300, scan]]) });
  assert.deepEqual(bots.paperStep({ price: 100, nowMs: at(322) }), []);
  const closed = bots.paperStep({ price: 100, nowMs: at(323) });
  assert.equal(closed.length, 1);
  assert.equal(closed[0].bot.name, bot.name);
  assert.equal(closed[0].result.side, 'long');
  assert.equal(closed[0].result.reason, 'second');
  assert.equal(bots.list()[0].tally.trades, 1);
});

test('Running paper bots on different intervals use independent snapshots', () => {
  const hourly = { ...bot, id: 'h', sniper: { id: 17, step: 3600 } };
  const bots = running(bot, hourly);
  const h = { ...scan, step: 3600, expires_at: boundary + 3600 };
  const scans = new Map([[300, scan], [3600, h]]);
  bots.onCall({ call: up, nowMs: at(301), price: 100, scans });
  assert.deepEqual(bots.list(at(301)).map(b => b.status.includes('pressed')), [false, true]);
});
