import test from 'node:test';
import assert from 'node:assert/strict';

import { PaperBots, MAX_BOTS } from '../src/1000x/paper-bots.js';
import { SCALP_BOT_SUITE } from '../src/1000x/scalp-bots-data.js';
import { optionErrors, payoutErrors } from '../src/1000x/scalp-auto.js';

const T0 = 1_800_000_000_000, at = s => T0 + s * 1000;
const call = (direction, tier = 'strong') => ({ ready: true, direction, tier });
const mixed = () => call('flat', 'mixed');
const reversal = { closeOnReversal: true, afterHold: 'showing', cooldownS: 0 };
const opposite = { closeOnOpposite: true, afterHold: 'showing', cooldownS: 0 };

test('bots run side by side, each on its own engine, and only running bots trade', () => {
  const bots = new PaperBots({ random: () => 0 });
  assert.equal(bots.add({ id: 'a', name: 'Reversal at 100x', options: reversal, payout: { model: '1000x', leverage: 100 } }).ok, true);
  assert.equal(bots.add({ id: 'b', name: 'Opposite at 100x', options: opposite, payout: { model: '1000x', leverage: 100 } }).ok, true);
  assert.equal(bots.add({ id: 'c', name: 'Never started', options: reversal }).ok, true);
  assert.equal(bots.add({ id: 'a', name: 'dup', options: reversal }).ok, false, 'ids are unique');
  bots.start('a', { call: mixed(), nowMs: at(0) });
  bots.start('b', { call: mixed(), nowMs: at(0) });
  assert.equal(bots.running, 2);
  const tick = (s, price) => bots.paperStep({ nowMs: at(s), price });
  const bar = (s, c, price = 100) => bots.onCall({ call: c, nowMs: at(s), price, slopes: null, context: null });
  bar(1, call('up'));
  tick(6, 100);
  bar(22, call('down', 'lean'), 100.2);   // a reversal: bot a presses Close; bot b waits for a strong call
  bar(23, call('down'), 100.2);           // strong opposite: bot b presses Close
  const closedA = tick(27, 100.2);
  assert.deepEqual(closedA.map(c => c.bot.id), ['a']);
  const closedB = tick(28, 100.1);
  assert.deepEqual(closedB.map(c => c.bot.id), ['b']);
  const list = bots.list(at(30));
  assert.deepEqual(list.map(b => [b.id, b.running, b.tally.trades]), [['a', true, 1], ['b', true, 1], ['c', false, 0]]);
  assert.ok(list[0].tally.netPct > list[1].tally.netPct, 'a closed higher than b');
  assert.equal(list[0].options.forever, true, 'a bot runs until stopped');
  // Losing the feed at fill time must leave collection On without counting
  // the missed entry, inventing a fill or repeating the same call.
  bar(31, mixed());
  bar(32, call('up'));
  assert.deepEqual(tick(37, null), []);
  assert.equal(bots.running, 2);
  bar(38, call('up'));
  tick(43, 100);
  assert.ok(bots.list().every(b => !b.status.includes('long open')));
  bar(44, mixed());
  bar(45, call('up'));
  tick(50, 100);
  assert.equal(bots.list().filter(b => b.status.includes('long open')).length, 2);
  bots.stopAll(at(51));
  assert.equal(bots.running, 0);
  assert.equal(bots.remove('c'), true);
  assert.equal(bots.size, 2);
});

test('invalid settings cannot start and a full suite and custom roster still has one slot per Sniper and interval', () => {
  const bots = new PaperBots();
  bots.add({ id: 'x', name: 'No way out', options: { afterHold: 'showing', cooldownS: 0 } });
  const result = bots.start('x', { call: mixed(), nowMs: at(0) });
  assert.equal(result.ok, false);
  assert.match(bots.list()[0].error, /closing rule/);
  for (let i = 0; i < MAX_BOTS; i++) bots.add({ id: `k${i}`, name: `k${i}`, options: reversal });
  assert.equal(bots.size, MAX_BOTS);
  assert.equal(bots.add({ id: 'over', name: 'over', options: reversal }).ok, false);
  const steps = [300, 3600, 86400];
  for (const step of steps) {
    for (const rule of [...Array.from({ length: 25 }, (_, i) => i + 1), 'v2', 'btc200']) {
      const id = `sniper-${step}-${rule}`;
      const spec = { id, name: id, options: reversal, sniper: { id: rule, step, asset: 'SOL' } };
      if ([18, 24].includes(rule)) {
        assert.ok(!bots.add(spec).ok);
        continue;
      }
      assert.equal(bots.runningState(id), null);
      assert.ok(bots.add(spec).ok);
      assert.ok(!bots.add({ ...spec, id: 'duplicate' }).ok);
      assert.equal(bots.runningState(id), false);
      assert.ok(bots.start(id, { call: null, nowMs: at(0) }).ok);
      assert.equal(bots.runningState(id), true);
    }
  }
  assert.equal(bots.size, MAX_BOTS + 75);
  assert.deepEqual([...bots.runningSteps()], steps);
  bots.stopAll(at(1));
  assert.equal(bots.runningSteps().size, 0);
  assert.ok(!bots.add({ id: 'another', name: 'extra', options: reversal }).ok);
});

test('the built-in suite is the backtest\'s closest candidates, each one a setting Paper can run', () => {
  const suite = SCALP_BOT_SUITE.bots;
  assert.ok(suite.length >= 4 && suite.length <= MAX_BOTS);
  assert.equal(new Set(suite.map(b => b.id)).size, suite.length);
  assert.match(suite[0].name, /^A · enter strong · reversal · showing · cd60 · swing off · 1000x$/, 'the control comes first');
  for (const bot of suite) {
    assert.deepEqual(optionErrors('paper', { ...bot.options, forever: true }), [], bot.name);
    assert.deepEqual(payoutErrors(bot.payout), [], bot.name);
    assert.equal(bot.backtest.length, 4, 'four samples');
    assert.ok(bot.why.length > 10);
  }
  const bots = new PaperBots();
  for (const bot of suite) assert.equal(bots.add({ ...bot, origin: 'suite' }).ok, true);
  assert.ok(bots.startAll({ call: mixed(), nowMs: at(0) }).every(r => r.ok));
});
