import assert from 'node:assert/strict';
import test from 'node:test';
import { ReversalClock, adjusted, bustBp, classicNet } from '../src/1000x/reversal-clock.js';

// Same synthetic tape as the Python study. A positive move after the jump
// favors a reversal. Publication and receipt differ by 150 ms.
function tape(moves = {}, sign = 1, end = 125_000) {
  const ticks = [];
  for (let at = 0; at <= end; at += 500) {
    const price = at < 65_000 ? 100 - sign * 0.06 : 100 - sign * (moves[at] ?? 0) / 100;
    ticks.push({ at, received: at + 150, price });
  }
  return ticks;
}

function replay(ticks, clock = new ReversalClock()) {
  return ticks.flatMap(q => clock.observe(q));
}

function close(actual, expected) {
  assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) < 1e-8, `${actual} vs ${expected}`);
}

test('both directions reproduce Python Classic study fills, excursions, slippage and delays', () => {
  for (const sign of [-1, 1]) {
    const ticks = tape({ 66000: -2, 67000: 1, 71000: -6.6, 87500: 4, 88500: 1, 90500: 2, 96500: 3 }, sign);
    const clock = new ReversalClock();
    const final = ticks.pop();
    const signals = replay(ticks, clock);
    assert.deepEqual(signals.map(s => [s.type, s.at, s.observation, s.decision, s.decision_at]),
      [['decision', 65000, 3, 68150, 67500], ['decision', 65000, 6, 71150, 70500]]);
    const [a, b] = clock.observe(final);
    assert.deepEqual([a, b].map(s => [s.type, s.observation, s.entry_at, s.eligible_close_at, s.close_at]),
      [['outcome', 3, 70500, 85500, 87500], ['outcome', 6, 73500, 88500, 90500]]);
    close(a.net, 9.2964441431);
    assert.equal(a.net_slip, -100);
    close(a.mae_bp, 6.6);
    close(a.mfe_bp, 4);
    close(b.net, -3.7599826591);
    close(b.net_fast, -8.4185105006);
    close(b.net_slow, 2.3702843244);
    close(b.net_slip, sign > 0 ? -8.4179845300 : -8.4190363521);
    assert.equal(b.touch_even, true);
    assert.ok(b.net < 0);
  }
});

test('decision features exclude the exact receipt cutoff and all later prices', () => {
  for (const observation of [3, 6]) {
    const cutoff = 65_000 + 1_000 * observation;
    const before = { [cutoff - 1500]: -1, [cutoff - 1000]: -2, [cutoff - 500]: 1 };
    const pick = rows => replay(rows).find(e => e.observation === observation && e.type === 'decision');
    const signal = pick(tape(before));
    const altered = tape({ ...before, [cutoff]: 4, [cutoff + 2500]: -8 });
    assert.deepEqual(pick(altered), signal);
    assert.equal(pick(altered.filter(q => q.at < cutoff)), undefined);
    assert.equal(signal.retraced, false);
    const expected = [6.003602161297472, 1, 0, -1, 3, (99.99 / 100.01 - 1) * 10000];
    expected.forEach((v, i) => close(signal.features[i], v));
  }
});

test('prior RMS starts at the last mark at least 60s before the pre-jump mark', () => {
  const ticks = tape();
  // Only the return ending at 5s is included. The 4s to 4.5s return
  // and the jump itself must be excluded.
  ticks[9].price += 0.01;
  const [signal] = replay(ticks);
  close(signal.features[2], Math.abs((99.94 / 99.95 - 1) * 10_000) / Math.sqrt(120));
  const warm = replay(ticks.filter(q => q.at > 4500));
  assert.equal(warm.length, 1);
  assert.equal(warm[0].type, 'cancel');
  assert.match(warm[0].reason, /volatility/);
});

test('half retracement retains earlier hits and distinguishes a 30s hit from censoring', () => {
  for (const sign of [-1, 1]) {
    for (const [at, wait, censored, already] of [
      [67000, 0, false, true], [68000, 0, false, false], [70000, 2.3, false, false],
      [98000, 30, false, false], [98500, 30, true, false],
    ]) {
      const ticks = tape({ [at]: 4 }, sign);
      if (at === 70000) ticks.find(q => q.at === at).received += 300;
      const [first, second, result] = replay(ticks);
      assert.equal(first.retraced, already);
      assert.equal(second.retraced, at < 71000);
      assert.equal(result.remaining_sec, wait);
      assert.equal(result.censored, censored);
    }
  }
});

test('a liquidation on either deadline absorbs recovery and an earlier profit cap absorbs loss', () => {
  for (const [at, early, bust] of [[85500, 1, 1], [86000, 0, 1], [87500, 0, 1], [88000, 0, 0]]) {
    const result = replay(tape({ [at]: -7, [at + 500]: 400 }))[2];
    assert.equal(result.early_bust, early);
    assert.equal(result.bust, bust);
    assert.equal(result.mfe_bp, 0);
    assert.equal(result.touch_even, false);
    assert.equal(result.net, bust ? -100 : -10);
    assert.equal(result.seconds_to_bust, bust ? (at - 70500) / 1000 : null);
  }
  const capped = replay(tape({ 71000: 400, 72000: -9 }))[2];
  close(capped.net, 2825);
  close(capped.mfe_bp, 400);
  assert.equal(capped.bust, 0);
  assert.equal(capped.touch_even, true);
});

test('Classic fees, deadband, profit brackets, cost hurdle and leverage-dependent liquidation', () => {
  for (const leverage of [500, 600, 700, 800, 900, 1000]) {
    const distance = 10000 / leverage - 3;
    assert.equal(bustBp(leverage), distance);
    assert.equal(classicNet(-distance, leverage), -100);
    assert.ok(classicNet(-distance + 0.01, leverage) > -100);
    assert.equal(classicNet(0.2, leverage), -leverage / 100);
    assert.equal(classicNet(-1, leverage), -leverage / 50);
    close(adjusted(1, leverage), adjusted(1) * leverage / 1000);
    assert.equal(adjusted(1000, leverage), 30);
  }
  for (const invalid of [0, 499, 750, null, NaN, '1000', Infinity]) {
    assert.equal(bustBp(invalid), null);
    assert.equal(classicNet(1, invalid), null);
    assert.equal(adjusted(1, invalid), null);
  }
  assert.equal(classicNet(NaN), null);
  assert.equal(adjusted(Infinity), null);
  for (const [bp, expected] of [[50, 400.8883330885], [60, 486.9451101963],
    [80, 657.6976534121], [120, 995.9035542856]]) close(classicNet(bp), expected);
  for (const delta of [-1e-6, 0, 1e-6]) {
    const result = replay(tape({ 87500: 2.6324328358800266 + delta }))[2];
    assert.equal(result.touch_even, delta > 0);
  }
});

test('both decisions need fresh earlier receipts, a stale six-second arm preserves the first arm', () => {
  for (const cutoff of [68000, 71000]) {
    const ticks = tape();
    ticks.find(q => q.at === cutoff - 500).received = cutoff + 150;
    // A prior quote published 1150 ms ago fails the freshness check.
    const events = replay(ticks);
    if (cutoff === 68000) assert.deepEqual(events.map(e => e.type), ['cancel']);
    else assert.deepEqual(events.map(e => [e.type, e.observation]), [['decision', 3], ['cancel', 6], ['outcome', 3]]);
  }
});

test('breaks and invalid marks cancel both pending observations, preserve cooldown and require warm-up', () => {
  for (const bad of [null, { price: 0 }, { price: NaN }, { at: 71000 }, { at: 71500.1 },
    { received: 71000 }, { received: 72501 }, { at: 73000, received: 73100 }, 'interrupt']) {
    const clock = new ReversalClock();
    assert.equal(replay(tape({}, 1, 71000), clock).length, 2);
    const cancelled = bad === 'interrupt' ? clock.interrupt() :
      clock.observe(bad && { at: 71500, received: 71650, price: 100, ...bad });
    assert.equal(cancelled.length, 1);
    assert.equal(cancelled[0].type, 'cancel');
    assert.equal(cancelled[0].at, 65000);
    const after = tape({ 74000: 10, 126000: -8 }, 1, 126000).filter(q => q.at >= 73500);
    const events = replay(after, clock);
    assert.deepEqual(events.map(e => [e.type, e.at]), [['cancel', 126000]]);
    assert.match(events[0].reason, /volatility/);
    assert.deepEqual(clock.interrupt(), []);
  }
});

test('exact 3 bp crossing and exact 60s cooldown permit settlement and a new opportunity on one mark', () => {
  const ticks = tape({}, 1, 185000);
  for (const q of ticks) q.price = q.at < 65000 ? 100 : q.at < 125000 ? 100.03 : 100.07;
  const rows = replay(ticks);
  assert.deepEqual(rows.map(e => e.at), [65000, 65000, 65000, 65000, 125000, 125000, 125000, 125000]);
  assert.deepEqual(rows.map(e => e.type), ['decision', 'decision', 'outcome', 'outcome',
    'decision', 'decision', 'outcome', 'outcome']);
});

test('readiness distinguishes warmup, cooldown, observing and a fresh trigger', () => {
  const clock = new ReversalClock();
  const feed = tape();
  const until = t => { while (feed[0]?.at <= t) clock.observe(feed.shift()); };
  until(5000);
  assert.equal(clock.status().warmup, 55);
  until(60000);
  assert.equal(clock.status().warmup, 0);
  until(65000);
  assert.equal(clock.status().observing, true);
  clock.interrupt();
  until(70000);
  assert.deepEqual(clock.status(), { warmup: 56, cooldown: 55, observing: false });
  const cold = new ReversalClock();
  replay(tape({}, 1, 70000).slice(22), cold);
  assert.deepEqual(cold.status(), { warmup: 1, cooldown: 55, observing: false });
});
