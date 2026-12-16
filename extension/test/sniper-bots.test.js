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
