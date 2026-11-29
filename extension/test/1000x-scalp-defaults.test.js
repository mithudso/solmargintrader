import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { AUTO_DEFAULTS, DEFAULTS_VERSION, moveToDefaults, optionErrors, payoutErrors } from '../src/1000x/scalp-auto.js';
import { SCALP_BOT_SUITE } from '../src/1000x/scalp-bots-data.js';

test('the window starts on the backtest\'s least bad strategy, which Paper and Live can both run', () => {
  const summary = JSON.parse(fs.readFileSync(new URL('../../research/json/scalp-1s-backtest-20261129/summary.json', import.meta.url)));
  const sets = Object.keys(summary.sets);
  const worst = name => Math.min(...sets.map(set => summary.sets[set].results[name]?.meanNetPct ?? -Infinity));
  const least = Object.keys(summary.sets[sets[0]].results).sort((a, b) => worst(b) - worst(a))[0];
  assert.equal(least, 'enter very · reversal+take5 · showing · cd0 · swing off · 100x');
  const bot = SCALP_BOT_SUITE.bots.find(row => row.name.endsWith(least));
  assert.ok(bot, 'it is in the suite');
  const { leverage, ...options } = AUTO_DEFAULTS;
  for (const [key, value] of Object.entries(bot.options)) assert.equal(options[key], value, key);
  assert.equal(leverage, bot.payout.leverage);
  assert.deepEqual(optionErrors('paper', { ...options, maxTrades: 3 }), []);
  assert.deepEqual(optionErrors('live', { ...options, maxTrades: 3 }), [], 'the reversal rule is a way out on its own');
  assert.deepEqual(payoutErrors({ model: '1000x', leverage, feeBps: 7, bufferBps: 20 }), []);
});

test('saved settings move off the old defaults once, and keep what the owner chose', () => {
  const old = { cooldownS: 60, payouts: { SOL: { model: '1000x', leverage: 1000, feeBps: 7, bufferBps: 20 }, BTC: { model: '1000x', leverage: 500 }, ZEC: { model: 'perps', leverage: 1000 } }, afterHold: 'fresh' };
  const moved = moveToDefaults(old);
  assert.equal(moved.cooldownS, 0);
  assert.equal(moved.payouts.SOL.leverage, 100, 'still on the old 1,000x');
  assert.equal(moved.payouts.BTC.leverage, 500, 'a chosen leverage is kept');
  assert.equal(moved.payouts.ZEC.leverage, 1000, 'a Perps payout is not the 1000x default');
  assert.equal(moved.afterHold, 'fresh', 'other choices are kept');
  assert.equal(moved.defaults, DEFAULTS_VERSION);
  assert.equal(moveToDefaults({ cooldownS: 45 }).cooldownS, 45, 'a chosen cooldown is kept');
  const already = { cooldownS: 60, defaults: DEFAULTS_VERSION };
  assert.equal(moveToDefaults(already), already, 'once only: a 60 s cooldown chosen after the move stays');
  assert.equal(moveToDefaults(undefined), undefined);
});
