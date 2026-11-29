import test from 'node:test';
import assert from 'node:assert/strict';

import { AutoTrader, MoveTimer, AUTO_LIMITS, MOVE_LIMITS, TIMEFRAMES, PAPER_TIMING, strongSignal, reversalAgainst, optionErrors, paperTimingErrors } from '../src/1000x/scalp-auto.js';
import { weightedCall, ExperimentBook, CALL_HORIZON } from '../src/1000x/scalp-experiments.js';
import { ScoreBook, cone, HORIZON_S } from '../src/1000x/scalp-model.js';
import { ExitGuard } from '../src/1000x/exit-guard.js';

const T0 = 1_800_000_000_000;
const call = (direction, tier = 'strong', ready = true) => ({ ready, direction, tier });
const mixed = () => call('flat', 'mixed');
const exits = { closeOnReversal: true, closeOnOpposite: false, hasStop: false, maxTrades: 3 };
const started = (mode = 'live', options = exits, first = mixed()) => {
  const auto = new AutoTrader();
  assert.deepEqual(auto.start({ mode, options, call: first, nowMs: T0 }).errors, []);
  return auto;
};
const bar = (auto, c, i, block = '') => auto.onCall({ call: c, nowMs: T0 + i * 1000, block });

test('only a ready, strong, directional call is a signal', () => {
  assert.equal(strongSignal(call('up')), 'up');
  assert.equal(strongSignal(call('down')), 'down');
  for (const c of [call('up', 'lean'), call('up', 'mixed'), call('up', 'strong', false), call('flat'), null, undefined, {}]) assert.equal(strongSignal(c), null);
});

test('a reversal is a lean or strong call against the position, never a mixed one or one in its favour', () => {
  assert.equal(reversalAgainst(call('down', 'lean'), 'long'), true);
  assert.equal(reversalAgainst(call('down', 'strong'), 'long'), true);
  assert.equal(reversalAgainst(call('up', 'lean'), 'short'), true);
  assert.equal(reversalAgainst(call('down', 'mixed'), 'long'), false);
  assert.equal(reversalAgainst(call('up', 'strong'), 'long'), false);
  assert.equal(reversalAgainst(call('down', 'lean', false), 'long'), false);
});

test('a live auto trade needs a way out, a paper one needs a closing rule, and the trade cap is bounded', () => {
  const bare = { closeOnReversal: false, closeOnOpposite: false, hasStop: false, maxTrades: 3 };
  assert.match(optionErrors('live', bare).join(' '), /needs a way out/);
  assert.match(optionErrors('live', bare).join(' '), /Press Close/, 'a stop loss only counts when the window presses Close');
  assert.deepEqual(optionErrors('live', { ...bare, hasStop: true }), []);
  assert.deepEqual(optionErrors('live', { ...bare, closeOnOpposite: true }), []);
  assert.match(optionErrors('paper', { ...bare, hasStop: true }).join(' '), /never end/);
  for (const bad of [0, 21, 1.5, NaN, undefined, '3']) assert.match(optionErrors('live', { ...exits, maxTrades: bad }).join(' '), /Max trades/, String(bad));
  const auto = new AutoTrader();
  assert.equal(auto.start({ mode: 'live', options: bare, call: mixed(), nowMs: T0 }).ok, false);
  assert.equal(auto.mode, 'off');
  assert.equal(auto.start({ mode: 'demo', options: exits, call: mixed(), nowMs: T0 }).ok, false);
});

test('a strong call already showing when auto starts is ignored; the next one is taken', () => {
  const auto = started('live', exits, call('up'));
  assert.equal(bar(auto, call('up'), 1), null, 'the same strong call going on is not new');
  assert.equal(bar(auto, call('up'), 2), null);
  assert.equal(bar(auto, mixed(), 3), null);
  assert.deepEqual(bar(auto, call('up'), 4), { type: 'open', side: 'long', paper: false }, 'it cleared and came back');
});

test('a strong call that turns the other way is a new one', () => {
  const auto = started('live', exits, call('up'));
  assert.deepEqual(bar(auto, call('down'), 1), { type: 'open', side: 'short', paper: false });
});

test('lean and mixed calls never open a trade, and a call still warming up does not either', () => {
  const auto = started();
  for (const [i, c] of [call('up', 'lean'), call('down', 'lean'), mixed(), call('up', 'strong', false)].entries()) assert.equal(bar(auto, c, i), null);
});

test('a signal that cannot be acted on is dropped, not kept for later', () => {
  const auto = started();
  assert.equal(bar(auto, call('up'), 1, 'The Jupiter tab is on another market.'), null);
  assert.equal(bar(auto, call('up'), 2), null, 'the call is still strong but it is not a new one');
  assert.ok(auto.snapshot().log.some(row => row.event === 'skipped' && /another market/.test(row.why)));
});

test('one entry at a time: nothing opens while one is being opened or open', () => {
  const auto = started();
  assert.equal(bar(auto, call('up'), 1)?.type, 'open');
  assert.equal(auto.busy, true);
  assert.equal(bar(auto, mixed(), 2), null);
  assert.equal(bar(auto, call('down'), 3), null, 'an entry is out: a new strong call is not acted on');
  assert.equal(auto.opened({ side: 'long', price: 100, nowMs: T0 + 4000 }), true);
});

test('an entry that fails stops auto, and it never retries', () => {
  const auto = started();
  assert.equal(bar(auto, call('up'), 1)?.type, 'open');
  auto.entryFailed('amount_rejected', T0 + 2000);
  assert.equal(auto.mode, 'off');
  assert.match(auto.status(), /Auto stopped: the entry did not go through \(amount_rejected\)/);
  assert.equal(bar(auto, call('down'), 3), null);
});

test('the cooldown after a close and the trade cap are enforced', () => {
  const auto = started('live', { ...exits, maxTrades: 2 });
  assert.equal(bar(auto, call('up'), 1)?.type, 'open');
  auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000 });
  auto.closed({ price: 100.1, nowMs: T0 + 40_000, reason: 'reversal' });
  assert.equal(auto.onCall({ call: mixed(), nowMs: T0 + 41_000 }), null);
  assert.equal(auto.onCall({ call: call('up'), nowMs: T0 + 45_000 }), null, 'inside the cooldown');
  assert.equal(auto.onCall({ call: mixed(), nowMs: T0 + 46_000 }), null);
  assert.equal(auto.onCall({ call: call('up'), nowMs: T0 + 40_000 + AUTO_LIMITS.cooldownMs }).type, 'open');
  auto.opened({ side: 'long', price: 100, nowMs: T0 + 101_000 });
  auto.closed({ price: 99.9, nowMs: T0 + 140_000, reason: 'reversal' });
  assert.equal(auto.onCall({ call: mixed(), nowMs: T0 + 141_000 }), null);
  assert.equal(auto.onCall({ call: call('down'), nowMs: T0 + 300_000 }), null, 'two trades is the limit');
  assert.equal(auto.mode, 'off');
  assert.match(auto.status(), /limit of 2 trades/);
});

test('close at the first reversal: a lean call against the position closes it once', () => {
  const auto = started();
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000 });
  assert.equal(bar(auto, call('up', 'lean'), 20), null);
  assert.equal(bar(auto, mixed(), 21), null, 'a mixed call is not a reversal');
  assert.deepEqual(bar(auto, call('down', 'lean'), 22), { type: 'close', reason: 'reversal' });
  assert.equal(bar(auto, call('down'), 23), null, 'the close is out: it is not asked for twice');
  auto.retryClose();
  assert.deepEqual(bar(auto, call('down'), 24), { type: 'close', reason: 'reversal' }, 'unless it could not be sent');
});

test('nothing inside the 15 s hold counts: a signal in it is dropped, and the rules apply as normal after it', () => {
  for (const mode of ['live', 'paper']) {
    const both = { closeOnReversal: true, closeOnOpposite: true, hasStop: false, maxTrades: 3 };
    const auto = mode === 'live' ? started('live', both) : paperAuto({ options: both });
    bar(auto, call('up'), 1);
    if (mode === 'live') auto.opened({ side: 'long', price: 100, nowMs: at(2) }); else step(auto, 6, 100);
    const opened = mode === 'live' ? 2 : 6;
    assert.equal(auto.position.holdUntilMs, at(opened + 15));
    // A reversal and a strong opposite call, one second after the position starts: neither counts.
    assert.equal(bar(auto, call('down', 'lean'), opened + 1), null, mode);
    assert.equal(bar(auto, call('down'), opened + 2), null, mode);
    assert.equal(auto.position.closing, false, 'nothing is queued for when the hold ends');
    assert.equal(bar(auto, call('down'), opened + 14.9), null, 'still inside the hold');
    assert.ok(auto.snapshot().log.some(row => row.event === 'hold'), 'it says so once');
    assert.equal(auto.snapshot().log.filter(row => row.event === 'hold').length, 1);
    // Calm calls through the hold do not close at its end either.
    assert.equal(bar(auto, mixed(), opened + 15), null, 'the hold ending is not a signal');
    assert.equal(auto.position.closing, false);
    // After the hold the same rules close it, on a call showing then.
    assert.equal(bar(auto, call('down'), opened + 16).type, 'close', mode);
  }
});

test('after the hold, "the call showing" closes on a call that turned against the trade inside the hold and stayed', () => {
  const auto = started('live', { ...exits, afterHold: 'showing' });
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: at(2) });
  assert.equal(bar(auto, call('down', 'lean'), 5), null, 'inside the hold');
  assert.equal(bar(auto, call('down', 'lean'), 16), null, 'still inside it');
  assert.deepEqual(bar(auto, call('down', 'lean'), 18), { type: 'close', reason: 'reversal' }, 'the first bar after it');
  assert.equal(auto.snapshot().options.afterHold, 'showing');
  assert.equal(new AutoTrader().snapshot().options.afterHold, 'showing', 'the default');
});

test('after the hold, "a new signal only" ignores a call that turned inside the hold and stays against the trade', () => {
  const auto = started('live', { ...exits, closeOnOpposite: true, afterHold: 'fresh' });
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: at(2) });
  assert.equal(bar(auto, call('down'), 5), null, 'inside the hold');
  assert.equal(bar(auto, call('down'), 18), null, 'it began inside the hold: not a new signal');
  assert.equal(bar(auto, call('down'), 25), null, 'and does not become one by lasting');
  assert.equal(bar(auto, mixed(), 26), null, 'it clears');
  assert.equal(bar(auto, call('down', 'lean'), 27).reason, 'reversal', 'then turning against the trade again is a new signal');
});

test('"a new signal only": a signal that begins on the first bar after the hold counts, and each rule is judged on its own', () => {
  const auto = started('live', { closeOnReversal: true, closeOnOpposite: true, hasStop: false, maxTrades: 3, afterHold: 'fresh' });
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: at(2) });
  assert.equal(bar(auto, call('up'), 10), null);
  assert.equal(bar(auto, call('up'), 16), null);
  assert.equal(bar(auto, call('down', 'lean'), 18).reason, 'reversal', 'turned against it on a bar after the hold, not before');
  const second = started('live', { closeOnReversal: true, closeOnOpposite: true, hasStop: false, maxTrades: 3, afterHold: 'fresh' });
  bar(second, call('up'), 1); second.opened({ side: 'long', price: 100, nowMs: at(2) });
  assert.equal(bar(second, call('down', 'lean'), 10), null, 'a lean call against it inside the hold');
  assert.equal(bar(second, call('down', 'lean'), 18), null, 'the same call after: not new');
  assert.equal(bar(second, call('down'), 19).reason, 'opposite', 'but a strong call is a new signal for the opposite rule');
});

test('"a new signal only": a close that could not be sent is tried again on the same signal', () => {
  const auto = started('live', { ...exits, afterHold: 'fresh' });
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: at(2) });
  assert.equal(bar(auto, mixed(), 20), null);
  assert.equal(bar(auto, call('down', 'lean'), 21).reason, 'reversal');
  auto.retryClose();
  assert.equal(bar(auto, call('down', 'lean'), 22).reason, 'reversal', 'no price to close at this second: not lost');
});

test('a paper trade takes the same choice', () => {
  const run = afterHold => {
    const auto = paperAuto({ options: { ...exits, afterHold } });
    bar(auto, call('up'), 1); step(auto, 6, 100);
    bar(auto, call('down', 'lean'), 10);
    return bar(auto, call('down', 'lean'), 22);
  };
  assert.equal(run('showing')?.reason, 'reversal');
  assert.equal(run('fresh'), null);
});

test('close at the next strong opposite call: a lean one does not, a strong one does', () => {
  const auto = started('live', { closeOnReversal: false, closeOnOpposite: true, hasStop: false, maxTrades: 3 });
  bar(auto, call('down'), 1); auto.opened({ side: 'short', price: 100, nowMs: T0 + 2000 });
  assert.equal(bar(auto, call('up', 'lean'), 20), null);
  assert.deepEqual(bar(auto, call('up'), 21), { type: 'close', reason: 'opposite' });
});

test('with neither close rule a trade is left to its stop loss', () => {
  const auto = started('live', { closeOnReversal: false, closeOnOpposite: false, hasStop: true, maxTrades: 3 });
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000 });
  assert.equal(bar(auto, call('down'), 3), null);
});

test('the opposite rule wins when both fire on one bar', () => {
  const auto = started('live', { closeOnReversal: true, closeOnOpposite: true, hasStop: false, maxTrades: 3 });
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000 });
  assert.equal(bar(auto, call('down'), 20).reason, 'opposite');
});

test('the exit rules cannot be switched off while they are the only way out', () => {
  const auto = started();
  assert.equal(auto.update({ closeOnReversal: false }).ok, false);
  assert.equal(auto.snapshot().options.closeOnReversal, true, 'refused: nothing changed');
  assert.equal(auto.update({ closeOnOpposite: true }).ok, true);
  assert.equal(auto.update({ closeOnReversal: false }).ok, true);
});

test('results are signed by side, estimated from the last price, and totalled', () => {
  const auto = started('paper');
  bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000 });
  assert.ok(Math.abs(auto.closed({ price: 100.1, nowMs: T0 + 30_000, reason: 'reversal' }).bp - 10) < 1e-9);
  bar(auto, mixed(), 50);
  assert.equal(auto.onCall({ call: call('down'), nowMs: T0 + 100_000 }).paper, true);
  auto.opened({ side: 'short', price: 100, nowMs: T0 + 100_000 });
  assert.ok(Math.abs(auto.closed({ price: 100.05, nowMs: T0 + 130_000, reason: 'reversal' }).bp + 5) < 1e-9, 'a short loses when price rises');
  assert.deepEqual({ ...auto.summary(), bp: Math.round(auto.summary().bp * 1e6) / 1e6 }, { n: 2, wins: 1, bp: 5 });
  assert.equal(auto.closed({ price: 1, nowMs: T0 }), null, 'nothing is open');
});

test('opened refuses a position it cannot value, and stop leaves an open trade open', () => {
  const auto = started();
  assert.equal(auto.opened({ side: 'long', price: NaN, nowMs: T0 }), false);
  assert.equal(auto.opened({ side: 'sideways', price: 100, nowMs: T0 }), false);
  auto.opened({ side: 'long', price: 100, nowMs: T0 });
  auto.stop('test', T0 + 1);
  assert.equal(auto.mode, 'off');
  assert.equal(auto.position.side, 'long');
  assert.equal(bar(auto, call('down'), 2), null, 'a stopped auto does nothing, not even a close');
  assert.equal(auto.start({ mode: 'live', options: exits, call: mixed(), nowMs: T0 + 3 }).ok, false, 'and will not start over an open trade');
});

/* ------------------------------------------------------------ paper timing -- */

// A paper auto whose close delays are drawn from `draw` (0 gives the shortest, just under 1 the longest).
const paperAuto = ({ options = exits, timing, draw = () => 0 } = {}) => {
  const auto = new AutoTrader({ random: draw });
  assert.deepEqual(auto.start({ mode: 'paper', options, call: mixed(), nowMs: T0, ...(timing ? { timing } : {}) }).errors, []);
  return auto;
};
const at = s => T0 + s * 1000;
const step = (auto, s, price) => auto.paperStep({ nowMs: at(s), price });

test('the paper timing is the owner\'s: 5 s to open, a 15 s hold, 5 to 10 s to close', () => {
  assert.deepEqual({ ...PAPER_TIMING }, { openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10 });
  assert.deepEqual(paperTimingErrors(PAPER_TIMING), []);
  assert.deepEqual(paperTimingErrors({ openS: 0, holdS: 0, closeMinS: 0, closeMaxS: 0 }), [], 'zero turns a delay off');
  for (const bad of [{ ...PAPER_TIMING, openS: -1 }, { ...PAPER_TIMING, holdS: 61 }, { ...PAPER_TIMING, closeMinS: 2.5 }, { ...PAPER_TIMING, closeMaxS: NaN }, { ...PAPER_TIMING, openS: '5' }, null, {}]) {
    assert.match(paperTimingErrors(bad).join(' '), /whole seconds/, JSON.stringify(bad));
  }
  assert.match(paperTimingErrors({ ...PAPER_TIMING, closeMinS: 11 }).join(' '), /longer than the longest/);
  const auto = new AutoTrader();
  assert.equal(auto.start({ mode: 'paper', options: exits, call: mixed(), nowMs: T0, timing: { ...PAPER_TIMING, closeMinS: 11 } }).ok, false);
  assert.equal(auto.mode, 'off');
  assert.equal(auto.start({ mode: 'live', options: exits, call: mixed(), nowMs: T0, timing: { openS: -1 } }).ok, true, 'live is timed by the page, not by these');
});

test('a paper entry starts 5 s after the call, at the price of that moment, not of the call', () => {
  const auto = paperAuto();
  assert.deepEqual(bar(auto, call('up'), 1), { type: 'open', side: 'long', paper: true, landsMs: at(6) });
  assert.equal(auto.position, null, 'nothing is open while the press is in flight');
  assert.equal(auto.busy, true);
  assert.equal(bar(auto, call('down'), 2), null, 'and nothing else opens meanwhile');
  assert.equal(step(auto, 5.75, 100), null);
  assert.equal(auto.position, null, 'not before its time, even with a price');
  assert.equal(step(auto, 6, 101), 'opened');
  assert.equal(auto.position.entry, 101);
  assert.equal(auto.position.atMs, at(6));
  assert.equal(auto.position.holdUntilMs, at(21));
});

test('a close rule inside the hold does nothing; after it, Close is pressed and the close lands 5 to 10 s later', () => {
  for (const [draw, landsS] of [[() => 0, 27], [() => 0.5, 29.5], [() => 0.9999, 32]]) {
    const auto = paperAuto({ draw });
    bar(auto, call('up'), 1); step(auto, 6, 100);
    // The first reversal one second after the position starts: the page would not close it, and it does not count.
    assert.equal(bar(auto, call('down', 'lean'), 7), null);
    assert.deepEqual(bar(auto, call('down', 'lean'), 22), { type: 'close', reason: 'reversal', paper: true, pressMs: at(22), landsMs: at(landsS) });
    assert.equal(bar(auto, call('down'), 23), null, 'the close is asked for once');
    assert.equal(step(auto, landsS - 0.25, 99), null, 'pressed, still landing');
    assert.equal(auto.position.side, 'long');
    assert.equal(step(auto, landsS, 99.5), 'closed');
    const result = auto.snapshot().results.at(-1);
    assert.equal(result.exit, 99.5, 'the exit is the price when the close lands');
    assert.ok(Math.abs(result.bp + 50) < 1e-9);
    assert.equal(result.tookMs, at(landsS) - at(1), 'from the call to the close');
    assert.equal(result.heldMs, at(landsS) - at(6));
    assert.equal(result.closeSignalMs, at(22));
    assert.equal(result.closePressMs, at(22));
  }
});

test('the owner\'s arithmetic: a trade made on the first chance to close takes 25 to 30 s from the call', () => {
  for (const draw of [() => 0, () => 0.3, () => 0.9999]) {
    const auto = paperAuto({ draw });
    bar(auto, call('up'), 0); step(auto, 5, 100);
    bar(auto, call('down', 'lean'), 20);
    const close = auto.position.close;
    assert.ok(close.landsMs - at(0) >= 25_000 && close.landsMs - at(0) <= 30_000, String(close.landsMs - at(0)));
  }
});

test('after the hold a close is pressed at once and still takes its delay', () => {
  const auto = paperAuto({ draw: () => 0.2 });
  bar(auto, call('up'), 1); step(auto, 6, 100);
  assert.deepEqual(bar(auto, call('down', 'lean'), 40), { type: 'close', reason: 'reversal', paper: true, pressMs: at(40), landsMs: at(46) });
  assert.match(auto.status(at(41)), /closing \(reversal\): the close lands in 5 s/);
});

test('a paper close waits for a fresh price; a paper entry with none stops auto and is not counted', () => {
  const auto = paperAuto();
  bar(auto, call('up'), 1); step(auto, 6, 100);
  bar(auto, call('down', 'lean'), 30);
  assert.equal(step(auto, 35, null), null, 'no price: still open');
  assert.equal(step(auto, 36, NaN), null);
  assert.equal(step(auto, 37, 100.2), 'closed');
  assert.equal(auto.snapshot().results.at(-1).atMs, at(37), 'a late price makes a late close, and it says so');
  const second = paperAuto();
  bar(second, call('up'), 1);
  assert.equal(step(second, 6, null), 'failed');
  assert.equal(second.mode, 'off');
  assert.match(second.status(), /no fresh price when it landed/);
  assert.equal(second.summary().n, 0);
  assert.equal(second.busy, false);
});

test('the cooldown counts from the moment the paper close lands', () => {
  const auto = paperAuto();
  bar(auto, call('up'), 1); step(auto, 6, 100);
  bar(auto, call('down', 'lean'), 22); step(auto, 27, 100);
  bar(auto, mixed(), 28);
  assert.equal(auto.onCall({ call: call('up'), nowMs: at(27) + AUTO_LIMITS.cooldownMs - 1000 }), null, 'inside the cooldown');
  bar(auto, mixed(), 100);
  assert.equal(auto.onCall({ call: call('up'), nowMs: at(27) + AUTO_LIMITS.cooldownMs + 1000 })?.type, 'open');
});

test('switching off drops a paper trade under way without counting it', () => {
  const pressed = paperAuto();
  bar(pressed, call('up'), 1);
  assert.equal(pressed.stop('you switched it off', at(2)), 'entry');
  assert.equal(pressed.busy, false);
  assert.equal(step(pressed, 6, 100), null, 'it never lands');
  const open = paperAuto();
  bar(open, call('up'), 1); step(open, 6, 100); bar(open, call('down', 'lean'), 22);
  assert.equal(open.stop('you switched it off', at(8)), 'position');
  assert.equal(open.position, null);
  assert.equal(open.summary().n, 0);
  assert.ok(open.snapshot().log.some(row => row.event === 'stopped' && row.dropped === 'position'));
  assert.deepEqual(open.start({ mode: 'paper', options: exits, call: mixed(), nowMs: at(9) }).errors, [], 'and it can start again');
  const live = started();
  bar(live, call('up'), 1); live.opened({ side: 'long', price: 100, nowMs: at(3) });
  assert.equal(live.stop('test', at(4)), null, 'a live trade is never dropped: it is open on the page');
  assert.equal(live.position.side, 'long');
});

test('the timing is fixed for a run, and other timings are honoured', () => {
  const auto = paperAuto({ timing: { openS: 2, holdS: 0, closeMinS: 3, closeMaxS: 3 } });
  assert.deepEqual(bar(auto, call('up'), 1), { type: 'open', side: 'long', paper: true, landsMs: at(3) });
  step(auto, 3, 100);
  assert.deepEqual(bar(auto, call('down', 'lean'), 3), { type: 'close', reason: 'reversal', paper: true, pressMs: at(3), landsMs: at(6) }, 'no hold: pressed at once');
  assert.deepEqual(auto.timing, { openS: 2, holdS: 0, closeMinS: 3, closeMaxS: 3 });
});

test('the paper status line counts down each step, and a live one has no paper timing', () => {
  const auto = paperAuto();
  bar(auto, call('up'), 1);
  assert.match(auto.status(at(2.5)), /long pressed, the position starts in 4 s/);
  step(auto, 6, 100);
  assert.match(auto.status(at(8)), /long open from 100, no close for 13 s/);
  bar(auto, call('down', 'lean'), 9);
  assert.match(auto.status(at(9)), /long open from 100, no close for 12 s/, 'a signal in the hold changes nothing');
  bar(auto, call('down', 'lean'), 22);
  assert.match(auto.status(at(22)), /closing \(reversal\): the close lands in 5 s/);
  assert.match(auto.status(at(24)), /the close lands in 3 s/);
  const live = started();
  assert.deepEqual(bar(live, call('up'), 1), { type: 'open', side: 'long', paper: false });
  live.opened({ side: 'long', price: 100, nowMs: at(3) });
  assert.equal(live.position.holdUntilMs, at(18), 'the page holds a live position for 15 s too');
  assert.equal(bar(live, call('down', 'lean'), 4), null);
  assert.deepEqual(bar(live, call('down', 'lean'), 19), { type: 'close', reason: 'reversal' });
  assert.equal(live.paperStep({ nowMs: at(30), price: 100 }), null);
  assert.equal(live.snapshot().results.length, 0, 'paperStep never closes a live trade');
});

/* -------------------------------------------------------------- move timer -- */

// A deterministic wobble: the same bars every run.
const wobble = (() => { let s = 12345; return () => { s = (s * 1664525 + 1013904223) % 4294967296; return s / 4294967296 - 0.5; }; })();
const steady = (n, start = 100) => { const out = []; let p = start; for (let i = 0; i < n; i++) { p *= 1 + wobble() * 2e-4; out.push({ time: i, close: p }); } return out; };
const jump = (bars, fraction) => { // the last 30 bars climb by `fraction` in total
  const out = bars.map(b => ({ ...b })), base = out[out.length - 31].close;
  for (let i = 1; i <= 30; i++) out[out.length - 31 + i].close = base * (1 + fraction * i / 30);
  return out;
};

test('a move of four times the usual noise starts a countdown, and a small one does not', () => {
  const quiet = steady(500), timer = new MoveTimer();
  assert.equal(timer.onBars(quiet, T0), null);
  assert.equal(timer.snapshot(T0).phase, 'idle');
  assert.equal(timer.onBars(jump(quiet, 0.0004), T0), null, 'about a third of the move needed');
  assert.equal(timer.onBars(jump(quiet, 0.01), T0), 'triggered');
  const snap = timer.snapshot(T0 + 10_000);
  assert.equal(snap.phase, 'counting');
  assert.equal(snap.trigger.dir, 'up');
  assert.ok(snap.trigger.z >= 4);
  assert.equal(snap.remainingMs, 30_000 - 10_000);
});

test('the usual noise is read from before the move, and a fall is a move too', () => {
  const quiet = steady(500), timer = new MoveTimer();
  assert.equal(timer.onBars(jump(quiet, -0.01), T0), 'triggered');
  assert.equal(timer.snapshot(T0).trigger.dir, 'down');
  const same = new MoveTimer();
  assert.equal(same.onBars(steady(MOVE_LIMITS.windowS + MOVE_LIMITS.minSigmaBars - 1), T0), null, 'too few bars to know the noise');
});

test('the countdown opens a window, the window is scored, and a new timer waits a minute', () => {
  const quiet = steady(500), timer = new MoveTimer(), bars = jump(quiet, 0.01), price = bars.at(-1).close;
  timer.onBars(bars, T0);
  assert.equal(timer.step({ nowMs: T0 + 29_000, price }), null);
  assert.equal(timer.step({ nowMs: T0 + 30_000, price }), 'open');
  assert.equal(timer.snapshot(T0 + 40_000).phase, 'open');
  assert.equal(timer.snapshot(T0 + 40_000).remainingMs, 20_000);
  assert.equal(timer.step({ nowMs: T0 + 59_000, price }), null);
  assert.equal(timer.step({ nowMs: T0 + 60_000, price: price * 1.01 }), 'done');
  const done = timer.snapshot(T0 + 60_000);
  assert.equal(done.phase, 'idle');
  assert.equal(done.last.bigger, true);
  assert.ok(done.last.movedBp > done.last.typicalBp);
  assert.deepEqual(done.tally, { n: 1, bigger: 1 });
  assert.equal(timer.onBars(bars, T0 + 61_000), null, 'locked for a minute after the window');
  assert.equal(timer.onBars(bars, T0 + 60_000 + MOVE_LIMITS.lockMs), 'triggered');
});

test('a quiet window is scored as not bigger than typical', () => {
  const timer = new MoveTimer(), bars = jump(steady(500), 0.01), price = bars.at(-1).close;
  timer.onBars(bars, T0); timer.step({ nowMs: T0 + 30_000, price }); timer.step({ nowMs: T0 + 60_000, price });
  assert.deepEqual(timer.snapshot(T0 + 60_000).tally, { n: 1, bigger: 0 });
  assert.equal(timer.snapshot(T0 + 60_000).last.movedBp, 0);
});

test('with no price when the window opens, the timer drops it and says so rather than scoring a guess', () => {
  const timer = new MoveTimer(), bars = jump(steady(500), 0.01);
  timer.onBars(bars, T0);
  assert.equal(timer.step({ nowMs: T0 + 30_000, price: null }), 'done');
  assert.equal(timer.snapshot(T0 + 31_000).last.abandoned, 'no price');
  assert.deepEqual(timer.snapshot(T0 + 31_000).tally, { n: 0, bigger: 0 });
});

test('a break in the feed forgets the countdown, and the threshold only takes sensible values', () => {
  const timer = new MoveTimer();
  timer.onBars(jump(steady(500), 0.01), T0);
  timer.reset();
  assert.equal(timer.snapshot(T0).phase, 'idle');
  assert.equal(timer.setThreshold(1), false);
  assert.equal(timer.setThreshold(11), false);
  assert.equal(timer.setThreshold(NaN), false);
  assert.equal(timer.setThreshold(6), true);
  assert.equal(timer.threshold, 6);
  assert.equal(timer.onBars(jump(steady(500), 0.0006), T0), null, 'a higher bar needs a bigger move');
});

/* -------------------------------------------------- the guard's new entries -- */

const position = (over = {}) => ({ coin: 'SOL', side: 'long', leverage: 1000, entry: 100, entryText: '$100.0000', bust: 99.902, ...over });
const quote = price => ({ price, exchangeMs: T0, receivedMs: T0 });

test('a position can be watched with no levels only when a signal is to close it', () => {
  const guard = new ExitGuard();
  assert.match(guard.arm({ position: position(), price: 100, nowMs: T0 }).errors.join(' '), /take profit, a stop loss/);
  assert.equal(guard.arm({ position: position(), price: 100, signalOnly: true, nowMs: T0 }).ok, true);
  assert.equal(guard.onQuote(quote(50), T0), null, 'no level, so no price is a trigger');
});

test('a signal presses the guard\'s own close path once, whatever mode the levels use', () => {
  const guard = new ExitGuard();
  guard.arm({ position: position(), price: 100, signalOnly: true, mode: 'alert', nowMs: T0 });
  const action = guard.requestClose({ reason: 'reversal', price: 100.02, nowMs: T0 + 5000 });
  assert.equal(action.type, 'close');
  assert.equal(action.reason, 'reversal');
  assert.deepEqual(action.expect, { coin: 'SOL', side: 'long', leverage: 1000, entryText: '$100.0000' });
  assert.equal(guard.snapshot().state, 'triggered');
  assert.equal(guard.requestClose({ reason: 'opposite', price: 100, nowMs: T0 + 5100 }), null, 'a close that is out is not asked for twice');
  assert.equal(guard.onCloseResult({ clicked: true }, T0 + 5200), false);
  assert.equal(guard.snapshot().state, 'clicked');
  for (let i = 0; i < 3; i++) guard.onPositions([], T0 + 6000 + i, true);
  assert.equal(guard.snapshot().state, 'closed');
});

test('a signal can close a position that has levels too, and nothing closes when nothing is armed', () => {
  const guard = new ExitGuard();
  assert.equal(guard.requestClose({ reason: 'reversal', price: 100, nowMs: T0 }), null);
  guard.arm({ position: position(), price: 100, takeProfit: 100.1, stopLoss: 99.95, mode: 'alert', nowMs: T0 });
  assert.equal(guard.requestClose({ reason: 'opposite', price: null, nowMs: T0 }), null, 'no price, no close');
  assert.equal(guard.requestClose({ reason: 'opposite', price: 100.01, nowMs: T0 }).type, 'close');
  assert.equal(guard.snapshot().mode, 'close');
});

/* ----------------------------------------------------------- timeframes -- */

test('the timeframes are 15, 20 and 30 seconds, and nothing else is accepted', () => {
  assert.deepEqual([...TIMEFRAMES], [15, 20, 30]);
  const timer = new MoveTimer();
  assert.equal(timer.timeframe, 30);
  for (const bad of [10, 25, 45, 0, NaN, '15', null]) assert.equal(timer.setTimeframe(bad), false, String(bad));
  assert.equal(timer.timeframe, 30);
});

test('a shorter timeframe shortens the move, the countdown and the window together', () => {
  const timer = new MoveTimer();
  assert.equal(timer.setTimeframe(15), true);
  const bars = jump(steady(500), 0.01), price = bars.at(-1).close;
  // The same 30 bars climbing now make a 15 second move twice as steep per second: a 15 s move of at least k sigma.
  assert.equal(timer.onBars(bars, T0), 'triggered');
  assert.equal(timer.snapshot(T0).timeframe, 15);
  assert.equal(timer.snapshot(T0 + 5000).remainingMs, 10_000);
  assert.equal(timer.step({ nowMs: T0 + 14_000, price }), null);
  assert.equal(timer.step({ nowMs: T0 + 15_000, price }), 'open');
  assert.equal(timer.snapshot(T0 + 20_000).remainingMs, 10_000);
  assert.equal(timer.step({ nowMs: T0 + 29_000, price }), null);
  assert.equal(timer.step({ nowMs: T0 + 30_000, price }), 'done');
  assert.equal(timer.snapshot(T0 + 30_000).tally.n, 1);
});

test('changing the timeframe drops what was under way and the counts of the other length', () => {
  const timer = new MoveTimer(), bars = jump(steady(500), 0.01), price = bars.at(-1).close;
  timer.onBars(bars, T0); timer.step({ nowMs: T0 + 30_000, price }); timer.step({ nowMs: T0 + 60_000, price });
  assert.equal(timer.snapshot(T0 + 60_000).tally.n, 1);
  timer.onBars(bars, T0 + 200_000);
  assert.equal(timer.snapshot(T0 + 200_000).phase, 'counting');
  assert.equal(timer.setTimeframe(20), true);
  const snap = timer.snapshot(T0 + 200_000);
  assert.equal(snap.phase, 'idle');
  assert.deepEqual(snap.tally, { n: 0, bigger: 0 });
  assert.equal(snap.last, null);
});

const tile = (id, vote) => ({ variant: id, vote, ready: true });

test('a reading is weighed by its hit rate over the timeframe the call is made for', () => {
  // Two readings vote opposite ways. One is good at 15 seconds and poor at 30; the other the reverse.
  const book = { blended: (id, horizon) => ({ a: { 15: 0.6, 30: 0.5 }, b: { 15: 0.5, 30: 0.6 } })[id][horizon] };
  const tiles = [tile('a', 1), tile('b', -1)];
  assert.equal(weightedCall(tiles, book, { horizon: 15 }).direction, 'up');
  assert.equal(weightedCall(tiles, book, { horizon: 30 }).direction, 'down');
  assert.equal(CALL_HORIZON, 30);
  assert.equal(weightedCall(tiles, book).direction, 'down', 'the default is still 30');
  const real = new ExperimentBook();
  assert.ok(Number.isFinite(real.blended('roc_1', 15)) && Number.isFinite(real.blended('roc_1', 20)), 'recorded rates exist at 15 and 20');
});

test('the session score judges each call one timeframe later, and the projection covers the timeframe', () => {
  const call = { ready: true, direction: 'up', tier: 'strong', net: 5 };
  const bars = Array.from({ length: 40 }, (_, i) => ({ time: 1000 + i, close: 100 + (i < 20 ? i * 0.01 : 0.2) }));
  const at = (horizon) => { const b = new ScoreBook(600, horizon); for (const bar of bars) b.observe(bar, call); return b.stats().all; };
  assert.equal(HORIZON_S, 30);
  assert.ok(at(15).n > at(30).n, 'a shorter horizon settles more calls in the same bars');
  const first = new ScoreBook(600, 15);
  for (const bar of bars.slice(0, 16)) first.observe(bar, call);
  assert.equal(first.recent(20)[0].outcome, 'hit', 'settled exactly 15 seconds after it was made');
  for (const horizon of [15, 20, 30]) assert.equal(cone({ price: 100, sigmaBps: 1, horizon }).length, horizon);
  assert.equal(cone({ price: 100, sigmaBps: 1 }).length, 30);
});
