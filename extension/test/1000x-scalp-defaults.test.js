import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { AUTO_DEFAULTS, DEFAULTS_VERSION, moveToDefaults, optionErrors, payoutErrors, tradeablePayoutErrors, LEVERAGES_1000X } from '../src/1000x/scalp-auto.js';
import { SCALP_BOT_SUITE } from '../src/1000x/scalp-bots-data.js';

test('the window starts on the backtest\'s least bad strategy that 1000x can trade, which Paper and Live can both run', () => {
  const summary = JSON.parse(fs.readFileSync(new URL('../../research/json/scalp-1s-backtest-20261129/summary.json', import.meta.url)));
  const sets = Object.keys(summary.sets);
  const worst = name => Math.min(...sets.map(set => summary.sets[set].results[name]?.meanNetPct ?? -Infinity));
  // 1000x offers 500x to 1,000x only, so the backtest's 100x rows cannot be traded there.
  const least = Object.keys(summary.sets[sets[0]].results).filter(name => LEVERAGES_1000X.includes(Number(/ (\d+)x$/.exec(name)[1]))).sort((a, b) => worst(b) - worst(a))[0];
  assert.equal(least, 'enter strong · opposite+take5 · fresh · cd60 · swing on-very · 500x');
  const bot = SCALP_BOT_SUITE.bots.find(row => row.name.endsWith(least));
  assert.ok(bot, 'it is in the suite');
  const { leverage, ...options } = AUTO_DEFAULTS;
  for (const [key, value] of Object.entries(bot.options)) assert.equal(options[key], value, key);
  assert.equal(leverage, bot.payout.leverage);
  assert.deepEqual(optionErrors('paper', { ...options, maxTrades: 3 }), []);
  assert.deepEqual(optionErrors('live', { ...options, maxTrades: 3 }), [], 'the reversal rule is a way out on its own');
  assert.deepEqual(tradeablePayoutErrors({ model: '1000x', leverage, feeBps: 7, bufferBps: 20 }), []);
  // The suite's bots are all tradeable too.
  for (const row of SCALP_BOT_SUITE.bots) assert.deepEqual(tradeablePayoutErrors(row.payout), [], row.name);
});

test('a paper trade on the 1000x payout is paid only at a leverage 1000x offers', () => {
  assert.deepEqual(LEVERAGES_1000X, [500, 600, 700, 800, 900, 1000]);
  assert.match(tradeablePayoutErrors({ model: '1000x', leverage: 100 }).join(), /only at 500×/);
  assert.match(tradeablePayoutErrors({ model: '1000x', leverage: 550 }).join(), /only at 500×/);
  assert.deepEqual(tradeablePayoutErrors({ model: '1000x', leverage: 700 }), []);
  assert.deepEqual(payoutErrors({ model: '1000x', leverage: 100 }), [], 'the engine itself still pays any leverage, for the tests');
  assert.deepEqual(tradeablePayoutErrors({ model: 'perps', leverage: 25, feeBps: 3.5, bufferBps: 175, maxLeverage: 250 }), [], 'Perps takes lower leverage');
});

test('saved settings move off the old defaults once, and keep what the owner chose', () => {
  const old = { cooldownS: 0, afterHold: 'showing', payouts: { SOL: { model: '1000x', leverage: 1000, feeBps: 7, bufferBps: 20 }, BTC: { model: '1000x', leverage: 800 }, ZEC: { model: 'perps', leverage: 1000 } }, timeframe: 15 };
  const moved = moveToDefaults(old);
  assert.equal(moved.afterHold, 'fresh', 'still on the old reading');
  assert.equal(moved.payouts.SOL.leverage, 500, 'still on the old 1,000x');
  assert.equal(moved.payouts.BTC.leverage, 800, 'a chosen leverage is kept');
  assert.equal(moved.payouts.ZEC.leverage, 1000, 'a Perps payout is not the 1000x default');
  assert.equal(moved.cooldownS, 0, 'a saved cooldown is kept');
  assert.equal(moved.timeframe, 15, 'other choices are kept');
  assert.equal(moved.defaults, DEFAULTS_VERSION);
  assert.equal(moveToDefaults({}).cooldownS, 60, 'no saved cooldown: the default');
  const already = { afterHold: 'showing', defaults: DEFAULTS_VERSION };
  assert.equal(moveToDefaults(already), already, 'once only: the call showing chosen after the move stays');
  assert.equal(moveToDefaults(undefined), undefined);
});

test('saved settings move step by step: a choice made after one move is not undone by the next', () => {
  const v1 = moveToDefaults({ afterHold: 'showing', paperTiming: { openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10 } });
  assert.equal(v1.afterHold, 'fresh');
  assert.equal(v1.paperTiming.openS, 2, 'the old 5 s open delay moves to 2 s');
  assert.equal(v1.defaults, DEFAULTS_VERSION);
  const v2 = moveToDefaults({ defaults: 2, afterHold: 'showing', paperTiming: { openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10 } });
  assert.equal(v2.afterHold, 'showing', 'chosen after the move to 2: kept');
  assert.equal(v2.paperTiming.openS, 2);
  assert.equal(moveToDefaults({ defaults: 2, paperTiming: { openS: 4, holdS: 15, closeMinS: 5, closeMaxS: 10 } }).paperTiming.openS, 4, 'a chosen delay is kept');
  const done = { defaults: DEFAULTS_VERSION, paperTiming: { openS: 5 } };
  assert.equal(moveToDefaults(done), done, 'once only');
});

test('Auto gets its own levels once: the Order box levels it used are copied, and the Order box keeps them', () => {
  // The owner's saved window before the split: distances that press Close, which live Auto used.
  const used = moveToDefaults({ defaults: 3, mode: 'close', unit: 'bp', takeProfit: '10', stopLoss: '4.95' });
  assert.deepEqual([used.autoTakeProfit, used.autoStopLoss, used.takeProfit, used.stopLoss], ['10', '4.95', '10', '4.95']);
  assert.equal(used.defaults, DEFAULTS_VERSION);
  // Alert only, or prices: Auto never counted them, so Auto starts with none.
  const alert = moveToDefaults({ defaults: 3, mode: 'alert', unit: 'bp', takeProfit: '10', stopLoss: '5' });
  assert.deepEqual([alert.autoTakeProfit, alert.autoStopLoss], ['', '']);
  const prices = moveToDefaults({ defaults: 3, mode: 'close', unit: 'price', takeProfit: '101.2', stopLoss: '99.8' });
  assert.deepEqual([prices.autoTakeProfit, prices.autoStopLoss], ['', '']);
  // Once only: Auto's levels cleared after the move stay cleared.
  const cleared = { defaults: DEFAULTS_VERSION, mode: 'close', unit: 'bp', takeProfit: '10', stopLoss: '5', autoTakeProfit: '', autoStopLoss: '' };
  assert.equal(moveToDefaults(cleared), cleared);
  // A window saved before any of this (no version) moves all the way, levels included.
  assert.equal(moveToDefaults({ mode: 'close', stopLoss: '3' }).autoStopLoss, '3');
});
