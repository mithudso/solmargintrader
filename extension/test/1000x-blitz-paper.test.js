import test from 'node:test';
import assert from 'node:assert/strict';

import { BlitzPaper, blitzErrors, rv60, BLITZ_DEFAULTS, BUSY_WARMUP_S } from '../src/1000x/blitz-paper.js';
import { payoutPercent } from '../src/1000x/scalp-model.js';

const T0 = 1_800_000_000_000, at = s => T0 + s * 1000;
const call = (direction, tier = 'strong') => ({ ready: true, direction, tier, net: direction === 'up' ? 0.9 : -0.9 });
const mixed = { ready: true, direction: 'flat', tier: 'mixed', net: 0 };

test('settings Blitz cannot trade are refused, and the defaults are a 15 s Blitz at 1,000x', () => {
  assert.deepEqual(blitzErrors(BLITZ_DEFAULTS), []);
  assert.equal(BLITZ_DEFAULTS.timerS, 15);
  assert.match(blitzErrors({ ...BLITZ_DEFAULTS, leverage: 100 }).join(), /only at 500×/);
  assert.match(blitzErrors({ ...BLITZ_DEFAULTS, timerS: 20 }).join(), /15 s, 30 s, 1 min or 5 min/);
  assert.equal(new BlitzPaper().start({ leverage: 400 }).ok, false);
  assert.equal(rv60(Array.from({ length: 60 }, () => ({ close: 100 }))), null, 'needs 61 bars');
  assert.equal(rv60(Array.from({ length: 61 }, () => ({ close: 100 }))), 0);
});

test('on the call: fills after the delay, cannot close early, and closes at the timer on the 1000x payout', () => {
  const b = new BlitzPaper();
  assert.equal(b.start({ ...BLITZ_DEFAULTS, openDelayS: 2 }, { call: call('up') }).ok, true);
  assert.equal(b.onBar({ call: call('up'), nowMs: at(0) }), null, 'a call already showing does not open');
  b.onBar({ call: mixed, nowMs: at(1) });
  const pressed = b.onBar({ call: call('up'), nowMs: at(2) });
  assert.deepEqual(pressed.legs.map(l => l.side), ['long']);
  assert.equal(b.paperStep({ nowMs: at(3), price: 100 }), null, 'not filled before the delay');
  b.paperStep({ nowMs: at(4), price: 100 });
  assert.match(b.status(at(5)), /long open, closes in 14 s/);
  assert.equal(b.onBar({ call: call('down'), nowMs: at(6) }), null, 'one Blitz at a time, and an opposite call cannot close it');
  assert.equal(b.paperStep({ nowMs: at(18), price: 100.05 }), null);
  const done = b.paperStep({ nowMs: at(19), price: 100.06 });
  assert.equal(done.closeMs - done.openMs, 15_000);
  assert.ok(Math.abs(done.netPct - payoutPercent({ entry: 100, mark: 100.06, side: 'long', leverage: 1000 }).percent) < 1e-9);
  assert.equal(b.tally.trades, 1);
  assert.equal(b.tally.ahead, 1);
});

test('liquidation stays active until the timer ends', () => {
  const b = new BlitzPaper();
  b.start({ ...BLITZ_DEFAULTS, openDelayS: 0 }, { call: mixed });
  b.onBar({ call: call('down'), nowMs: at(0) });
  b.paperStep({ nowMs: at(0), price: 100 });
  const done = b.paperStep({ nowMs: at(5), price: 100.11 });
  assert.equal(done.legs[0].liquidated, true, 'a short 11 bp under water at 1,000x');
  assert.equal(done.netPct, -100);
  assert.equal(b.tally.liquidated, 1);
});

test('the pair opens a long and a short when the minute is busy, and pays on a big move either way', () => {
  const b = new BlitzPaper();
  b.start({ ...BLITZ_DEFAULTS, what: 'pair', busyPct: 99, openDelayS: 0 });
  let s = 0;
  // Quiet minutes to learn from, the last one among the quietest.
  for (; s < BUSY_WARMUP_S; s++) assert.equal(b.onBar({ call: mixed, vol: 0.59 - (s % 10) / 100, nowMs: at(s) }), null);
  assert.match(b.status(at(s)), /busiest hundredth/);
  const pressed = b.onBar({ call: mixed, vol: 3, nowMs: at(s) });
  assert.deepEqual(pressed.legs.map(l => l.side), ['long', 'short']);
  b.paperStep({ nowMs: at(s), price: 100 });
  b.paperStep({ nowMs: at(s + 5), price: 100.2 });
  const done = b.paperStep({ nowMs: at(s + 15), price: 100.25 });
  const [long, short] = done.legs;
  assert.equal(short.liquidated, true);
  assert.ok(long.netPct > 100, `the long: ${long.netPct}`);
  assert.ok(done.netPct > 0, 'a 25 bp move pays the pair at 1,000x');
  assert.equal(b.onBar({ call: mixed, vol: 3, nowMs: at(s + 16) }), null, 'still busy: not a new onset');
});

test('a Blitz with no price when it is due is dropped, and stopping drops one under way', () => {
  const b = new BlitzPaper();
  b.start({ ...BLITZ_DEFAULTS, openDelayS: 0 }, { call: mixed });
  b.onBar({ call: call('up'), nowMs: at(0) });
  assert.equal(b.paperStep({ nowMs: at(11), price: NaN }), null);
  assert.equal(b.busy, false);
  assert.match(b.status(at(12)), /waiting/);
  b.onBar({ call: mixed, nowMs: at(13) });
  b.onBar({ call: call('up'), nowMs: at(14) });
  b.stop('you stopped it');
  assert.equal(b.running, false);
  assert.equal(b.tally.trades, 0);
});
