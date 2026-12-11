import test from 'node:test';
import assert from 'node:assert/strict';

import { AutoTrader, MoveTimer, AUTO_LIMITS, MOVE_LIMITS, TIMEFRAMES, PAPER_TIMING, PAYOUT_DEFAULT, strongSignal, reversalAgainst, optionErrors, paperTimingErrors, payoutErrors, liquidationBps, perpsLiquidationBps, paperNet, TAKE_SLOPES, TAKE_SLOPE_DEFAULT_S } from '../src/1000x/scalp-auto.js';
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

test('an auto trade needs a way out, a closing rule or Auto’s stop loss, in Paper as live; and the trade cap is bounded', () => {
  const bare = { closeOnReversal: false, closeOnOpposite: false, hasStop: false, maxTrades: 3 };
  assert.match(optionErrors('live', bare).join(' '), /needs a way out/);
  assert.match(optionErrors('live', bare).join(' '), /Auto’s stop loss/, 'without a closing rule, live needs Auto’s stop loss');
  assert.deepEqual(optionErrors('live', { ...bare, hasStop: true }), []);
  assert.deepEqual(optionErrors('live', { ...bare, closeOnOpposite: true }), []);
  assert.deepEqual(optionErrors('paper', { ...bare, hasStop: true }), [], 'Paper plays Auto’s stop loss too (0.42.0)');
  assert.match(optionErrors('paper', bare).join(' '), /needs a way out: Auto’s stop loss, or a closing rule/);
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
  const { n, wins, bp, paid, liquidated } = auto.summary();
  assert.deepEqual({ n, wins, bp: Math.round(bp * 1e6) / 1e6, paid, liquidated }, { n: 2, wins: 1, bp: 5, paid: 2, liquidated: 0 });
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

/* ------------------------------------------------------------ paper payout -- */

const near = (actual, expected, why) => assert.ok(Math.abs(actual - expected) < 1e-6, `${why ?? ''} ${actual} != ${expected}`);
const PERPS_SOL = Object.freeze({ model: 'perps', leverage: 50, feeBps: 7, bufferBps: 20, maxLeverage: 250 });

test('the lower the leverage, the further away the liquidation, and terms that cannot be paid are refused', () => {
  assert.deepEqual({ ...PAYOUT_DEFAULT }, { model: '1000x', leverage: 1000, feeBps: 7, bufferBps: 20 });
  near(liquidationBps({ model: '1000x', leverage: 1000 }), 9.8, 'the page\'s bust at 1,000x');
  near(liquidationBps({ model: '1000x', leverage: 100 }), 99.8);
  near(liquidationBps({ model: '1000x', leverage: 1 }), 9999.8);
  // docs/JUPITER-PERPS-PAPER.md: about 0.06% at 250x and 1.66% at 50x on SOL; 2.22% at 25x on ZEC (here 2.18%).
  near(liquidationBps({ ...PERPS_SOL, leverage: 250 }), 6);
  near(liquidationBps(PERPS_SOL), 166);
  near(liquidationBps({ model: 'perps', leverage: 25, feeBps: 3.5, bufferBps: 175 }), 218);
  // Beta liquidation (https://docs.jup.ag/user-docs/trade/perps/beta-markets#liquidation): the collateral, already less the
  // open's 3.5 bp taker fee, must cover the maintenance margin, the close's taker fee and the 0.75% liquidation fee. The
  // window's live estimate showed 100 bp on ZEC at 50x and 200 bp on HYPE at 25x before 0.48.0, the margin alone.
  near(perpsLiquidationBps(50, 3.5, 100 + 75), 18, 'ZEC at 50x');
  near(perpsLiquidationBps(25, 3.5, 200 + 75), 118, 'HYPE at 25x');
  near(perpsLiquidationBps(12.5, 3.5, 175), 618, 'a leverage the page shows need not be whole');
  assert.equal(perpsLiquidationBps(0.5, 3.5, 175), null);
  assert.equal(perpsLiquidationBps(50, Number.NaN, 175), null);
  assert.deepEqual(payoutErrors(PAYOUT_DEFAULT), []);
  assert.deepEqual(payoutErrors(PERPS_SOL), []);
  for (const leverage of [0, -1, 1001, 2.5, NaN, '50']) assert.match(payoutErrors({ model: '1000x', leverage }).join(' '), /whole number from 1 to 1,000/, String(leverage));
  assert.match(payoutErrors({ model: 'spot', leverage: 10 }).join(' '), /how a paper trade is paid/);
  assert.match(payoutErrors({ ...PERPS_SOL, leverage: 251 }).join(' '), /at most 250/);
  assert.match(payoutErrors({ ...PERPS_SOL, maxLeverage: null }).join(' '), /no market for this coin/);
  assert.match(payoutErrors({ ...PERPS_SOL, feeBps: -1 }).join(' '), /fee must be/);
  assert.match(payoutErrors({ ...PERPS_SOL, bufferBps: NaN }).join(' '), /buffer must be/);
  assert.match(payoutErrors({ ...PERPS_SOL, leverage: 300, maxLeverage: 1000 }).join(' '), /use up the whole collateral/);
  const auto = new AutoTrader();
  assert.equal(auto.start({ mode: 'paper', options: exits, call: mixed(), nowMs: T0, payout: { ...PERPS_SOL, leverage: 251 } }).ok, false);
  assert.equal(auto.start({ mode: 'live', options: exits, call: mixed(), nowMs: T0, payout: { model: 'spot' } }).ok, true, 'live is paid by the page');
});

test('a paper trade is paid net of fees: the 1000x payout pays nothing under 0.2 bp, and Perps takes a fee each way', () => {
  const at1000 = { model: '1000x', leverage: 1000 };
  // Price moved for the trade, and it still lost: the close fee is 2% of the collateral at 1,000x.
  near(paperNet({ payout: at1000, side: 'long', entry: 100, exit: 100.001 }).percent, -2, 'a 0.1 bp win');
  assert.ok(paperNet({ payout: at1000, side: 'long', entry: 100, exit: 100.01 }).percent < 0, 'a 1 bp win does not cover the fee');
  assert.ok(paperNet({ payout: at1000, side: 'long', entry: 100, exit: 100.05 }).percent > 20, 'a 5 bp win pays');
  near(paperNet({ payout: at1000, side: 'long', entry: 100, exit: 99.95 }).percent, -52, '5 bp against at 1,000x and the fee');
  near(paperNet({ payout: at1000, side: 'short', entry: 100, exit: 99.95 }).percent, paperNet({ payout: at1000, side: 'long', entry: 100, exit: 100.05 }).percent, 'a short is the mirror');
  assert.deepEqual(paperNet({ payout: at1000, side: 'long', entry: 100, exit: 99.9 }), { percent: -100, liquidated: true }, '10 bp against is past the bust');
  near(paperNet({ payout: { model: '1000x', leverage: 10 }, side: 'long', entry: 100, exit: 100.001 }).percent, -0.02, 'the fee scales with leverage');
  // Perps: (move - 2 fees) x leverage. 20 bp for the trade less 14 bp of fees at 50x is 3% of the collateral.
  near(paperNet({ payout: PERPS_SOL, side: 'long', entry: 100, exit: 100.2 }).percent, 3);
  near(paperNet({ payout: PERPS_SOL, side: 'short', entry: 100, exit: 100.2 }).percent, -17);
  assert.deepEqual(paperNet({ payout: PERPS_SOL, side: 'long', entry: 100, exit: 98.3 }), { percent: -100, liquidated: true });
  for (const bad of [{ entry: 0 }, { exit: NaN }, { side: 'flat' }, { payout: { model: '1000x', leverage: 0 } }]) {
    assert.equal(paperNet({ payout: at1000, side: 'long', entry: 100, exit: 100, ...bad }), null, JSON.stringify(bad));
  }
});

test('a paper trade is liquidated the moment the price goes past its liquidation distance, even inside the hold', () => {
  const auto = new AutoTrader({ random: () => 0 });
  auto.start({ mode: 'paper', options: exits, call: mixed(), nowMs: T0 });
  bar(auto, call('up'), 1);
  assert.equal(auto.paperStep({ nowMs: T0 + 6000, price: 100 }), 'opened');
  assert.equal(auto.paperStep({ nowMs: T0 + 7000, price: 100.03 }), null);
  assert.equal(auto.paperStep({ nowMs: T0 + 8000, price: 99.91 }), null, '9 bp against is inside the 9.8 bp bust');
  assert.match(auto.status(T0 + 8000), /liquidated 9\.8 bp against/);
  assert.equal(auto.paperStep({ nowMs: T0 + 9000, price: 99.9 }), 'liquidated', 'inside the hold: the page does not wait');
  const result = auto.snapshot().results.at(-1);
  assert.deepEqual({ reason: result.reason, netPct: result.netPct, liquidated: result.liquidated, payout: result.payout, leverage: result.leverage }, { reason: 'liquidated', netPct: -100, liquidated: true, payout: '1000x', leverage: 1000 });
  near(result.bestBp, 3, 'the best the trade saw');
  near(result.worstBp, -10, 'and the worst');
  assert.equal(auto.summary().liquidated, 1);
  assert.equal(auto.position, null);
  // The same path at 100x survives: the liquidation is 99.8 bp away.
  const low = new AutoTrader({ random: () => 0 });
  low.start({ mode: 'paper', options: exits, call: mixed(), nowMs: T0, payout: { model: '1000x', leverage: 100 } });
  bar(low, call('up'), 1); low.paperStep({ nowMs: T0 + 6000, price: 100 });
  assert.equal(low.paperStep({ nowMs: T0 + 9000, price: 99.9 }), null);
  assert.equal(low.position.side, 'long');
});

test('the cooldown after a close is the owner\'s to choose, from 0 to 600 seconds', () => {
  for (const cooldownS of [-1, 601, 2.5, '60', NaN]) assert.match(optionErrors('paper', { ...exits, cooldownS }).join(' '), /cooldown must be whole seconds/, String(cooldownS));
  assert.deepEqual(optionErrors('paper', { ...exits, cooldownS: 0 }), []);
  const after = cooldownS => {
    const auto = new AutoTrader();
    auto.start({ mode: 'live', options: { ...exits, cooldownS }, call: mixed(), nowMs: T0 });
    bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000 }); auto.closed({ price: 100, nowMs: T0 + 40_000 });
    bar(auto, mixed(), 41);
    return auto;
  };
  assert.equal(after(0).onCall({ call: call('down'), nowMs: T0 + 42_000 })?.type, 'open', 'no wait at all');
  const long = after(300);
  assert.equal(long.onCall({ call: call('down'), nowMs: T0 + 40_000 + 299_000 }), null, 'five minutes');
  bar(long, mixed(), 341);
  assert.equal(long.onCall({ call: call('down'), nowMs: T0 + 40_000 + 301_000 })?.type, 'open');
  assert.equal(new AutoTrader().start({ mode: 'paper', options: { ...exits, cooldownS: 700 }, call: mixed(), nowMs: T0 }).ok, false);
});

test('swing: a trade closed by a strong call the other way is followed by one that way while the call still shows', () => {
  const swinging = (swing, closeAt = 25) => {
    const auto = paperAuto({ options: { ...exits, closeOnReversal: false, closeOnOpposite: true, swing } });
    bar(auto, call('up'), 1); step(auto, 6, 100);
    assert.equal(bar(auto, call('down'), closeAt)?.reason, 'opposite');
    assert.equal(step(auto, closeAt + 5, 100), 'closed');
    return auto;
  };
  const on = swinging(true);
  assert.match(on.status(at(30)), /swinging short/);
  assert.deepEqual(bar(on, call('down'), 31), { type: 'open', side: 'short', paper: true, landsMs: at(36) }, 'the same call, still showing, opens the other way at once');
  assert.equal(step(on, 36, 100), 'opened');
  assert.equal(on.position.swing, true);
  assert.equal(bar(swinging(false), call('down'), 31), null, 'off: that call is not new, and the cooldown runs');
  const faded = swinging(true);
  assert.equal(bar(faded, call('down', 'lean'), 31), null, 'the call has faded: no swing');
  assert.equal(bar(faded, call('down'), 32), null, 'and it is not taken up again later, inside the cooldown');
  // A close by the reversal rule is not a strong call the other way: no swing.
  const reversal = paperAuto({ options: { ...exits, swing: true } });
  bar(reversal, call('up'), 1); step(reversal, 6, 100);
  assert.equal(bar(reversal, call('down'), 25)?.reason, 'reversal');
  step(reversal, 30, 100);
  assert.equal(bar(reversal, call('down'), 31), null);
});

test('swing filters: only on a Very strong call, and only with the chosen slope pointing the new way', () => {
  // A long closed by a strong down call, with Swing on and the given filters. Returns the auto at the moment the close lands.
  const closed = filters => {
    const auto = paperAuto({ options: { ...exits, closeOnReversal: false, closeOnOpposite: true, swing: true, ...filters } });
    bar(auto, call('up'), 1); step(auto, 6, 100);
    bar(auto, call('down'), 25); step(auto, 30, 100);
    return auto;
  };
  const down = (slopeVote, window = 5) => [{ window, ready: true, slopeVote }];
  const onBar = (auto, s, { very = null, slopes = null } = {}) => auto.onCall({ call: call('down'), nowMs: at(s), slopes, context: { veryStrong: very } });
  // Very strong only: a plain strong call waits, and swings the bar it turns Very strong.
  const very = closed({ swingNeed: 'very' });
  assert.equal(onBar(very, 31, { very: null }), null);
  assert.match(very.status(at(31)), /a swing short waits while the call shows: the call is not Very strong/);
  assert.equal(onBar(very, 32, { very: 'up' }), null, 'Very strong the other way does not count');
  assert.equal(onBar(very, 33, { very: 'down' })?.side, 'short');
  // Slope: the 10 s slope must point down; flat or up waits.
  const slope = closed({ swingSlope: true, swingSlopeS: 10 });
  assert.equal(onBar(slope, 31, { slopes: down(0, 10) }), null, 'flat');
  assert.equal(onBar(slope, 32, { slopes: down(-1, 5) }), null, 'only the chosen window counts');
  assert.match(slope.status(at(32)), /the 10 s slope does not point down/);
  assert.equal(onBar(slope, 33, { slopes: down(-1, 10) })?.side, 'short');
  // Both: each must hold on the same bar.
  const both = closed({ swingNeed: 'very', swingSlope: true });
  assert.equal(onBar(both, 31, { very: 'down', slopes: down(1) }), null);
  assert.equal(onBar(both, 32, { very: null, slopes: down(-1) }), null);
  assert.equal(onBar(both, 33, { very: 'down', slopes: down(-1) })?.side, 'short');
  // A swing still waiting when its call fades is dropped, and the cooldown applies again.
  const faded = closed({ swingNeed: 'very' });
  onBar(faded, 31);
  assert.equal(faded.onCall({ call: mixed(), nowMs: at(32) }), null);
  assert.equal(onBar(faded, 33, { very: 'down' }), null, 'not new, and inside the cooldown');
  // The defaults keep the plain behaviour.
  assert.equal(onBar(closed({}), 31)?.side, 'short');
  const o = closed({ swingNeed: 'sideways', swingSlopeS: 7 }).snapshot().options;
  assert.deepEqual([o.swingNeed, o.swingSlope, o.swingSlopeS], ['strong', false, 5]);
});

test('the second strong opposite call closes the trade; the first does not, and one that only lingers counts once', () => {
  const second = { ...exits, closeOnReversal: false, closeOnOpposite: false, closeOnSecondOpposite: true };
  assert.deepEqual(optionErrors('paper', second), [], 'it is a way out on its own');
  for (const afterHold of ['showing', 'fresh']) {
    const auto = paperAuto({ options: { ...second, afterHold } });
    bar(auto, call('up'), 1); step(auto, 6, 100);
    assert.equal(bar(auto, call('down'), 10), null, 'inside the hold nothing counts');
    bar(auto, mixed(), 11);
    assert.equal(bar(auto, call('down'), 22), null, 'the first, after the hold');
    assert.equal(bar(auto, call('down'), 23), null, 'still the first');
    bar(auto, call('up'), 24);
    assert.deepEqual(bar(auto, call('down'), 25), { type: 'close', reason: 'second', paper: true, pressMs: at(25), landsMs: at(30) }, afterHold);
    step(auto, 30, 100);
    assert.equal(auto.snapshot().results.at(-1).oppositeCalls, 2);
  }
  // A strong call against the trade when the hold ends: the first under 'showing', not a call at all under 'fresh'.
  const lingering = afterHold => {
    const auto = paperAuto({ options: { ...second, afterHold } });
    bar(auto, call('up'), 1); step(auto, 6, 100);
    bar(auto, call('down'), 20);
    bar(auto, call('down'), 22);
    bar(auto, mixed(), 23);
    return bar(auto, call('down'), 24);
  };
  assert.equal(lingering('showing')?.reason, 'second');
  assert.equal(lingering('fresh'), null);
});

// A slope ladder with every window ready and the given direction for `window`, others up.
const ladder = (window, vote) => TAKE_SLOPES.map(w => ({ window: w, ready: true, slopeVote: w === window ? vote : 1 }));

test('take what you can get: after the hold, a trade in profit after fees closes once the slope stops going its way', () => {
  assert.deepEqual(TAKE_SLOPES, [5, 10, 20, 30, 60, 300]);
  assert.equal(TAKE_SLOPE_DEFAULT_S, 5);
  const take = { ...exits, closeOnReversal: false, closeOnOpposite: true, closeOnTake: true };
  const make = (options = take, payout = LOW) => { const auto = paperAuto({ options, payout }); bar(auto, mixed(), 0); bar(auto, call('up'), 1); step(auto, 6, 100); return auto; };
  const onBar = (auto, s, price, vote, window = 5, c = mixed()) => auto.onCall({ call: c, nowMs: at(s), price, slopes: ladder(window, vote) });
  const auto = make();
  assert.equal(onBar(auto, 10, 101, 0), null, 'inside the hold nothing counts');
  assert.equal(onBar(auto, 22, 101, 1), null, 'in profit, and the slope still rises');
  assert.equal(onBar(auto, 23, 99, -1), null, 'the slope turned, but the trade is losing');
  assert.equal(onBar(auto, 24, 100.001, 0), null, 'a 0.1 bp gain does not cover the close fee');
  assert.deepEqual(onBar(auto, 25, 101, 0), { type: 'close', reason: 'take', paper: true, pressMs: at(25), landsMs: at(30) }, 'flat is not positive');
  // A short takes the mirror: a slope that is not falling.
  const short = paperAuto({ options: take });
  bar(short, mixed(), 0); bar(short, call('down'), 1); step(short, 6, 100);
  assert.equal(onBar(short, 22, 99, -1), null);
  assert.equal(onBar(short, 23, 99, 1)?.reason, 'take');
  // The slope it watches is the one chosen; a slope that is not ready, or no price, does nothing.
  const slow = make({ ...take, takeSlopeS: 60 });
  assert.equal(onBar(slow, 22, 101, -1, 5), null, 'the 5 s slope is not the one chosen');
  assert.equal(slow.onCall({ call: mixed(), nowMs: at(23), price: 101, slopes: [{ window: 60, ready: false, slopeVote: null }] }), null);
  assert.equal(onBar(slow, 24, null, -1, 60), null, 'no fresh price');
  assert.equal(onBar(slow, 25, 101, -1, 60)?.reason, 'take');
  // It never stands alone: a losing trade would have no way out.
  assert.match(optionErrors('paper', { ...exits, closeOnReversal: false, closeOnTake: true }).join(' '), /not a way out on its own/);
  assert.match(optionErrors('live', { ...exits, closeOnReversal: false, closeOnTake: true }).join(' '), /Auto’s stop loss/);
  assert.deepEqual(optionErrors('live', { ...exits, closeOnReversal: false, closeOnTake: true, hasStop: true }), []);
});

test('take what you can get values a live trade by the page payout at its listed leverage, and not at all without it', () => {
  const options = { ...exits, closeOnReversal: false, closeOnOpposite: true, closeOnTake: true };
  const live = (leverage) => {
    const auto = new AutoTrader();
    auto.start({ mode: 'live', options, call: mixed(), nowMs: T0 });
    bar(auto, call('up'), 1); auto.opened({ side: 'long', price: 100, nowMs: T0 + 2000, leverage });
    return auto;
  };
  const flat = ladder(5, 0);
  assert.equal(live(1000).onCall({ call: mixed(), nowMs: T0 + 20_000, price: 100.01, slopes: flat }), null, '1 bp at 1,000x is a loss after the close fee');
  assert.deepEqual(live(1000).onCall({ call: mixed(), nowMs: T0 + 20_000, price: 100.05, slopes: flat }), { type: 'close', reason: 'take' });
  assert.equal(live(null).onCall({ call: mixed(), nowMs: T0 + 20_000, price: 100.05, slopes: flat }), null, 'no leverage, no value: it does not fire');
  assert.equal(live(1000).onCall({ call: mixed(), nowMs: T0 + 10_000, price: 100.05, slopes: flat }), null, 'the page\'s 15 s hold');
});

test('a bar that closed in a batch is counted for the second opposite call, though only the last bar is acted on', () => {
  const second = { ...exits, closeOnReversal: false, closeOnSecondOpposite: true };
  const auto = paperAuto({ options: second });
  bar(auto, call('up'), 1); step(auto, 6, 100);
  bar(auto, mixed(), 22);
  // Two bars closed at once: strong down then a lean. The first is only noted; the second is the one acted on.
  auto.noteCall({ call: call('down'), nowMs: at(23) });
  assert.equal(bar(auto, call('down', 'lean'), 24), null);
  assert.equal(bar(auto, call('down'), 25)?.reason, 'second', 'the call on the batched bar was the first');
  // noteCall never acts, and does nothing with no trade open or inside the hold.
  const idle = paperAuto({ options: second });
  assert.equal(idle.noteCall({ call: call('down'), nowMs: at(1) }), undefined);
  bar(idle, call('up'), 1); step(idle, 6, 100);
  idle.noteCall({ call: call('down'), nowMs: at(10) });
  assert.equal(idle.position.oppositeCalls, 0, 'inside the hold nothing counts');
});

test('what the window read at the call goes with the trade, and an overdue paper close says it waits for a price', () => {
  const auto = paperAuto();
  auto.onCall({ call: call('up'), nowMs: at(1), context: { crowdLong: 7, crowdShort: 3, shape: 'trend_up', veryStrong: 'up' } });
  step(auto, 6, 100);
  bar(auto, call('down', 'lean'), 22);
  assert.match(auto.status(at(27)), /the close lands in 0 s/);
  assert.match(auto.status(at(40)), /the close is 13 s overdue, waiting for a fresh price/);
  step(auto, 41, 100);
  assert.deepEqual(auto.snapshot().results.at(-1).context, { crowdLong: 7, crowdShort: 3, shape: 'trend_up', veryStrong: 'up' });
});

test('enter on a Turn only, or on a Very strong call only; any strong call by default', () => {
  const entry = (entryNeed, context) => { const auto = paperAuto({ options: { ...exits, entryNeed } }); return auto.onCall({ call: call('up'), nowMs: at(1), context }); };
  assert.equal(entry(undefined, null)?.type, 'open', 'any strong call');
  assert.equal(entry('turn', { turn: null }), null);
  assert.equal(entry('turn', { turn: 'down' }), null, 'a Turn the other way');
  assert.equal(entry('turn', { turn: 'up' })?.type, 'open');
  assert.equal(entry('very', { veryStrong: null, turn: 'up' }), null);
  assert.equal(entry('very', { veryStrong: 'up' })?.type, 'open');
  const auto = paperAuto({ options: { ...exits, entryNeed: 'sideways' } });
  assert.equal(auto.snapshot().options.entryNeed, 'strong');
});

test('paper may run up to 10,000 trades or for ever; live keeps its cap of 20', () => {
  assert.deepEqual(optionErrors('paper', { ...exits, maxTrades: 10_000 }), []);
  assert.match(optionErrors('paper', { ...exits, maxTrades: 10_001 }).join(' '), /from 1 to 10,000/);
  assert.match(optionErrors('live', { ...exits, maxTrades: 21 }).join(' '), /from 1 to 20 for a live run/);
  assert.deepEqual(optionErrors('paper', { ...exits, maxTrades: NaN, forever: true }), [], 'for ever needs no cap');
  assert.match(optionErrors('live', { ...exits, forever: true }).join(' '), /Run forever is for Paper only/);
  // For ever: past any number of trades, a new strong call still opens one.
  const auto = paperAuto({ options: { ...exits, maxTrades: 1, forever: true, cooldownS: 0 } });
  for (let i = 0; i < 5; i++) {
    const s0 = 1 + i * 60;
    assert.equal(bar(auto, mixed(), s0)?.type, undefined);
    assert.equal(bar(auto, call('up'), s0 + 1)?.type, 'open', `trade ${i + 1}`);
    step(auto, s0 + 6, 100);
    bar(auto, call('down', 'lean'), s0 + 22);
    assert.equal(step(auto, s0 + 27, 100), 'closed');
  }
  assert.equal(auto.mode, 'paper');
  assert.match(auto.status(at(400)), /Trades 5\/∞/);
});

test('a paper result carries what the trades table needs', () => {
  const auto = paperAuto({ payout: { ...PERPS_SOL }, options: { ...exits, cooldownS: 30 } });
  auto.onCall({ call: { ...call('up'), net: 0.42 }, nowMs: at(1) });
  step(auto, 6, 100);
  step(auto, 8, 100.3);
  bar(auto, call('down', 'lean'), 22);
  assert.equal(step(auto, 27, 100.2), 'closed');
  const r = auto.snapshot().results.at(-1);
  assert.deepEqual({ id: r.id, side: r.side, callMs: r.callMs, openMs: r.openMs, holdUntilMs: r.holdUntilMs, closeSignalMs: r.closeSignalMs, closePressMs: r.closePressMs, atMs: r.atMs,
    callTier: r.callTier, callNet: r.callNet, payout: r.payout, leverage: r.leverage, feeBps: r.feeBps, bufferBps: r.bufferBps, liqBps: r.liqBps, reason: r.reason, cooldownS: r.options.cooldownS, openS: r.timing.openS },
  { id: 1, side: 'long', callMs: at(1), openMs: at(6), holdUntilMs: at(21), closeSignalMs: at(22), closePressMs: at(22), atMs: at(27),
    callTier: 'strong', callNet: 0.42, payout: 'perps', leverage: 50, feeBps: 7, bufferBps: 20, liqBps: 166, reason: 'reversal', cooldownS: 30, openS: 5 });
  near(r.bp, 20); near(r.bestBp, 30); near(r.worstBp, 0); near(r.netPct, 3);
  assert.equal(r.liquidated, false);
  const { paid, ahead, netPct } = auto.summary();
  assert.deepEqual({ paid, ahead }, { paid: 1, ahead: 1 });
  near(netPct, 3);
});

/* ------------------------------------------------------------ paper timing -- */

// A paper auto whose close delays are drawn from `draw` (0 gives the shortest, just under 1 the longest). The timing tests
// move the price by whole percents, so they pay at 10x: at the default 1,000x those moves would liquidate the trade.
const LOW = Object.freeze({ model: '1000x', leverage: 10 });
// These tests count the steps of a 5 s open, the default until 2026-11-29; the default itself is checked separately.
const T5 = Object.freeze({ openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10 });
const paperAuto = ({ options = exits, timing = T5, draw = () => 0, payout = LOW, levels = null } = {}) => {
  const auto = new AutoTrader({ random: draw });
  assert.deepEqual(auto.start({ mode: 'paper', options, call: mixed(), nowMs: T0, payout, timing, levels }).errors, []);
  return auto;
};
const at = s => T0 + s * 1000;
const step = (auto, s, price) => auto.paperStep({ nowMs: at(s), price });

test('the paper timing is the owner\'s: 5 s to open, a 15 s hold, 5 to 10 s to close', () => {
  assert.deepEqual({ ...PAPER_TIMING }, { openS: 2, holdS: 15, closeMinS: 5, closeMaxS: 10 });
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

/* ------------------------------------------------ Auto's levels in Paper -- */

// The owner's levels (10 bp take profit, 4.95 bp stop loss) at 500x, where the liquidation is 19.8 bp away.
const X500 = Object.freeze({ model: '1000x', leverage: 500 });
const OWNER_LEVELS = Object.freeze({ takeProfitBps: 10, stopLossBps: 4.95 });

test('Paper plays Auto’s stop loss as live: crossed inside the hold, Close is pressed when the hold ends and lands after its delay', () => {
  const auto = paperAuto({ payout: X500, levels: OWNER_LEVELS });
  bar(auto, call('up'), 1);
  assert.equal(step(auto, 6, 100), 'opened');
  assert.match(auto.status(at(6)), /take profit 10 bp, stop loss 4\.95 bp/);
  near(auto.position.levels.takeProfit, 100.1, 'resolved from the entry as the live watch resolves it');
  near(auto.position.levels.stopLoss, 99.9505);
  assert.equal(step(auto, 7, 99.96), null, '4 bp against is inside the stop');
  assert.equal(step(auto, 8, 99.95), 'level', 'the first price past the stop, inside the hold');
  const close = auto.position.close;
  assert.deepEqual({ reason: close.reason, signalMs: close.signalMs, pressMs: close.pressMs, landsMs: close.landsMs, price: close.price },
    { reason: 'stopLoss', signalMs: at(8), pressMs: at(21), landsMs: at(26), price: 99.95 }, 'pressed as the 15 s hold ends, landing 5 s later');
  assert.match(auto.status(at(9)), /closing \(stop loss\): Close is pressed when the hold ends in 12 s, and the close lands in 17 s/);
  assert.equal(step(auto, 10, 100.05), null, 'a trigger is not taken back when the price returns, as live');
  assert.equal(bar(auto, call('down', 'lean'), 22), null, 'a close already out is not asked for again');
  assert.equal(step(auto, 25.75, 100.1), null, 'pressed, still landing');
  assert.equal(step(auto, 26, 100.02), 'closed');
  const r = auto.snapshot().results.at(-1);
  assert.deepEqual({ reason: r.reason, exit: r.exit, closeSignalMs: r.closeSignalMs, closePressMs: r.closePressMs, takeProfitBps: r.takeProfitBps, stopLossBps: r.stopLossBps },
    { reason: 'stopLoss', exit: 100.02, closeSignalMs: at(8), closePressMs: at(21), takeProfitBps: 10, stopLossBps: 4.95 }, 'the exit is the price when the close lands');
});

test('after the hold a level presses Close at once; a short’s levels are mirrored', () => {
  const long = paperAuto({ payout: X500, levels: OWNER_LEVELS, draw: () => 0.5 });
  bar(long, call('up'), 1); step(long, 6, 100);
  assert.equal(step(long, 30, 100.1), 'level');
  assert.deepEqual({ reason: long.position.close.reason, pressMs: long.position.close.pressMs, landsMs: long.position.close.landsMs }, { reason: 'takeProfit', pressMs: at(30), landsMs: at(37.5) });
  assert.equal(step(long, 37.5, 100.12), 'closed');
  assert.equal(long.snapshot().results.at(-1).reason, 'takeProfit');
  const short = paperAuto({ payout: X500, levels: OWNER_LEVELS });
  bar(short, call('down'), 1); step(short, 6, 100);
  assert.equal(short.position.side, 'short');
  assert.equal(step(short, 30, 99.91), null, 'a fall is in a short’s favour: 9 bp is short of the take profit');
  assert.equal(step(short, 31, 100.05), 'level');
  assert.equal(short.position.close.reason, 'stopLoss', 'the stop of a short is above its entry');
});

test('a closing rule already out keeps its close; a level does not press a second one', () => {
  const auto = paperAuto({ payout: X500, levels: OWNER_LEVELS });
  bar(auto, call('up'), 1); step(auto, 6, 100);
  assert.equal(bar(auto, call('down', 'lean'), 22).reason, 'reversal');
  assert.equal(step(auto, 23, 99.9), null);
  assert.equal(auto.position.close.reason, 'reversal');
  assert.equal(step(auto, 27, 99.9), 'closed');
  assert.equal(auto.snapshot().results.at(-1).reason, 'reversal');
});

test('a stop pressed inside the hold can still be overtaken by the liquidation, as on the page', () => {
  const auto = paperAuto({ payout: { model: '1000x', leverage: 1000 }, levels: OWNER_LEVELS });
  bar(auto, call('up'), 1); step(auto, 6, 100);
  assert.equal(step(auto, 8, 99.95), 'level');
  assert.equal(step(auto, 9, 99.9), 'liquidated', '10 bp against passes the 9.8 bp bust before the close lands');
  assert.equal(auto.snapshot().results.at(-1).reason, 'liquidated');
});

test('with no close delay, a level after the hold closes on the same price', () => {
  const auto = paperAuto({ payout: X500, levels: OWNER_LEVELS, timing: { openS: 0, holdS: 0, closeMinS: 0, closeMaxS: 0 } });
  bar(auto, call('up'), 1);
  assert.equal(step(auto, 1, 100), 'opened');
  assert.equal(step(auto, 2, 99.95), 'closed');
  const r = auto.snapshot().results.at(-1);
  assert.deepEqual({ reason: r.reason, exit: r.exit }, { reason: 'stopLoss', exit: 99.95 });
});

test('Paper refuses a stop at or beyond its liquidation, a level that is not a distance, and a claimed stop it was not given', () => {
  const bare = { closeOnReversal: false, closeOnOpposite: false, hasStop: false, maxTrades: 3 };
  const start = (levels, options = bare, payout = { model: '1000x', leverage: 1000 }) => new AutoTrader().start({ mode: 'paper', options, call: mixed(), nowMs: T0, payout, levels });
  assert.match(start({ stopLossBps: 10 }).errors.join(' '), /at or beyond the liquidation distance \(9\.8 bp at 1,000×\)/, 'as a live entry refuses one at or beyond the bust');
  assert.match(start({ stopLossBps: 9.8 }).errors.join(' '), /at or beyond/);
  const alone = new AutoTrader();
  assert.deepEqual(alone.start({ mode: 'paper', options: bare, call: mixed(), nowMs: T0, payout: { model: '1000x', leverage: 1000 }, levels: { stopLossBps: 4.95 } }).errors, [], 'a stop alone is a way out');
  assert.equal(alone.snapshot().options.hasStop, true);
  assert.deepEqual(alone.levels, { takeProfitBps: null, stopLossBps: 4.95 });
  assert.match(start(null, { ...bare, hasStop: true }).errors.join(' '), /needs a way out/, 'the box saying so is not enough: Paper must be given the stop');
  assert.match(start({ takeProfitBps: -1, stopLossBps: 4.95 }).errors.join(' '), /take profit must be a positive distance/);
  assert.deepEqual(start({ takeProfitBps: 10 }, { ...bare, closeOnOpposite: true }).errors, [], 'a take profit alone needs a closing rule beside it');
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

test('the timeframes are 5, 10, 15, 20, 30 and 60 seconds, and nothing else is accepted', () => {
  assert.deepEqual([...TIMEFRAMES], [5, 10, 15, 20, 30, 60]);
  const timer = new MoveTimer();
  assert.equal(timer.timeframe, 30);
  for (const bad of [3, 25, 45, 90, 0, NaN, '15', null]) assert.equal(timer.setTimeframe(bad), false, String(bad));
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
