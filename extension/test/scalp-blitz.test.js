import test from 'node:test';
import assert from 'node:assert/strict';

import { blitzNet, trades, summarize, HORIZON_S } from '../tools/scalp-blitz.mjs';

test('a Blitz trade pays the 1000x payout at the close, or is liquidated on the path', () => {
  const flat = blitzNet({ entry: 100, exit: 100, high: 100, low: 100, side: 1, leverage: 500 });
  assert.ok(Math.abs(flat.net - -1) < 1e-9, `the close fee alone at 500x is 1% of the collateral: ${flat.net}`);
  assert.deepEqual(blitzNet({ entry: 100, exit: 100.1, high: 100.1, low: 99.79, side: 1, leverage: 500 }), { net: -100, liquidated: true }, 'a dip past the bust on the way');
  assert.ok(blitzNet({ entry: 100, exit: 100.1, high: 100.1, low: 99.85, side: 1, leverage: 500 }).net > 30, 'a 10 bp win that only dipped');
  assert.equal(blitzNet({ entry: 100, exit: 99.9, high: 100.2, low: 99.9, side: -1, leverage: 500 }).liquidated, true, 'a short whose high passed its bust');
  assert.ok(blitzNet({ entry: 100, exit: 100.01, high: 100.01, low: 100, side: 1, leverage: 500 }).net < 0, 'a 1 bp win does not cover the close fee');
});

test('trades open when a signal turns on, fill after the delay, and close 15 s after the fill', () => {
  const n = 80, close = Array.from({ length: n }, (_, i) => 100 + (i >= 12 ? 0.05 : 0));
  const raw = { close, high: close, low: close };
  const bars = close.map((c, i) => ({ i, on: i >= 10 && i < 40 ? 1 : 0 }));
  const signalOf = bar => bar.on;
  const now = trades(bars, raw, signalOf, 0);
  assert.equal(now.length, 1, 'a signal that stays on is one trade');
  assert.ok(now[0].moveBp > 4.9 && now[0].moveBp < 5.1);
  const late = trades(bars, raw, signalOf, 5);
  assert.equal(late[0].moveBp, 0, 'a fill 5 s later has missed the step');
  const faded = trades(bars, raw, signalOf, 0, true);
  assert.ok(faded[0].moveBp < 0 && faded[0].side === -1);
  const sum = summarize(now);
  assert.equal(sum.trades, 1);
  assert.equal(sum.hitRate, 1);
  assert.equal(HORIZON_S, 15);
});
