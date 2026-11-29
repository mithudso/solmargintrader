import test from 'node:test';
import assert from 'node:assert/strict';

import { SIGNALS, payouts, rms, PERPS_FEE_BPS } from '../tools/scalp-blitz-combos.mjs';

test('combined signals need every named vote the same way', () => {
  const v = { call: 1, slope5: 1, slope10: 1, shape: 1, btc: 1, jump: 0 };
  assert.equal(SIGNALS['call + BTC lead'](v), 1);
  assert.equal(SIGNALS['call + BTC lead']({ ...v, btc: -1 }), 0);
  assert.equal(SIGNALS['call + slopes + shape + BTC lead']({ ...v, shape: 0 }), 0);
  assert.equal(SIGNALS['4 or more of 6 votes, none against'](v), 1);
  assert.equal(SIGNALS['4 or more of 6 votes, none against']({ ...v, jump: -1 }), 0, 'one vote against');
  assert.equal(rms([100, 100, 100], 2, 2), 0);
  assert.equal(rms([100, 100], 1, 2), null);
});

test('the hedge, Perps and maker figures follow their payouts', () => {
  const flat = payouts({ entry: 100, exit: 100, high: 100, low: 100, side: 1, coin: 'ZEC' });
  assert.ok(Math.abs(flat.blitz1000 - -2) < 1e-9 && Math.abs(flat.blitz500 - -1) < 1e-9);
  assert.ok(Math.abs(flat.hedge - -1.5) < 1e-9, 'both legs pay their close fee');
  assert.ok(Math.abs(flat.perps25 - -2 * PERPS_FEE_BPS.ZEC * 25 / 100) < 1e-9);
  assert.ok(Math.abs(flat.perps25maker - -0.25) < 1e-9);
  const up = payouts({ entry: 100, exit: 100.1, high: 100.1, low: 100, side: 1, coin: 'SOL' });
  assert.ok(Math.abs(up.perps50 - (Math.log(100.1 / 100) * 1e4 - 14) * 50 / 100) < 1e-9);
  assert.ok(up.hedge < up.blitz1000, 'the other side at 500x loses part of the win');
});
