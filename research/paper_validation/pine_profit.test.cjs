"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { rules, decision, nextStop, attempt, replay, summarize } = require("./pine_profit.cjs");

const signal = 64, entry = signal + 1;
const opportunity = { signal, side: 1, selected: false, date: "2025-06-09" };
const control = { id: "all" };
const byId = id => rules().find(r => r.id === id);
const close = (a, b) => assert(Math.abs(a - b) < 1e-7, a + " != " + b);

function data(side = 1) {
  return Array.from({ length: 100 }, (_, day) => {
    const p = day < signal ? 10000 : 10000 + 500 * side;
    const q = { open: p, high: p + 100, low: p - 100, close: p };
    return { ...q, slots: Array.from({ length: 6 }, () => ({ ...q })), volume: 100, stall: 0 };
  });
}

test("all six families use unique rule names, with one full-target control", () => {
  const variants = rules();
  assert.equal(variants.length, 37);
  assert.equal(new Set(variants.map(r => r.id)).size, variants.length);
  assert.deepEqual([...new Set(variants.map(r => r.family))], ["control", "A", "B", "C", "D", "E", "F"]);
  assert.deepEqual([...new Set(variants.filter(x => x.family === "A").map(x => x.take))], [0, 0.25, 0.5, 0.75]);
});

test("decision filters cannot read the next open, same-day settlements or future trades", () => {
  const tape = data();
  const prior = Array.from({ length: 10 }, (_, i) => ({
    side: 1, exit: signal - 10 + i, gross: i < 4 ? 20 : -5, base: i < 4 ? 17 : -8, stress: i < 4 ? 10 : -11,
  }));
  const pending = { side: 1, exit: signal, gross: 1e9, base: 1e9, stress: 1e9 };
  for (const r of rules()) {
    const prefix = decision(tape.slice(0, signal + 1), opportunity, prior, r);
    const full = decision(tape, opportunity, [...prior, pending, { ...pending, exit: signal + 1 }], r);
    assert.deepEqual(prefix, full);
  }
  const gate = id => decision(tape, opportunity, prior, byId(id));
  assert.equal(gate("success").pass, true);
  assert.equal(gate("budget").pass, true);
  assert.equal(gate("budgetStress").pass, false);
  assert.equal(gate("budgetStress").support, 10);
  assert.equal(gate("budget").grossGains, 8);
  assert.equal(gate("budget").grossLosses, 3);
  assert.equal(gate("budget").costs, 3);
  assert.equal(decision(tape, opportunity, prior.slice(1), byId("success")).missing, true);
});

test("ATR, channel, returns and volume reject incomplete inputs", () => {
  const tape = data();
  const gate = id => decision(tape, opportunity, [], byId(id));
  for (const id of ["atr", "range", "percentile", "volume"]) assert.equal(gate(id).pass, true);
  tape[signal].volume = 1;
  assert.equal(gate("volume").pass, false);
  tape[signal - 4].slots[3] = null;
  tape[signal - 4].volume = null;
  for (const id of ["atr", "range", "percentile", "volume"]) assert.equal(gate(id).missing, true);
});

test("bracket size comes from the signal close and anchors to the next open", () => {
  const tape = data();
  const first = tape[entry].slots[0];
  Object.assign(first, { open: 10600, high: 13500, low: 10400 });
  const trade = attempt(tape, opportunity, 10100, control);
  assert.equal(trade.kind, "target");
  assert.equal(trade.stop, 10285);
  assert.equal(trade.target, 13257);
  assert.equal(trade.fills[0].from, entry * 6);
  assert.equal(trade.fills[0].to, entry * 6);
  assert.equal(trade.fills[0].entryCents, 10600);
  const q = trade.fills[0];
  close(q.base, q.gross - 0.0085 * q.units * (10600 + 13257) / 1e10);
  first.low = 10100;
  assert.equal(attempt(tape, opportunity, 10100, control).kind, "stop");
});

test("a gap through a stop settles at the adverse open and future candles cannot undo it", () => {
  const tape = data();
  const q = tape[entry].slots[3];
  Object.assign(q, { open: 10000, low: 9850, high: 14100 });
  const a = attempt(tape, opportunity, 10100, control);
  assert.equal(a.fills[0].exitCents, 10000);
  assert.equal(a.kind, "stop");
  assert.deepEqual(attempt(tape.slice(0, entry + 1), opportunity, 10100, control), a);
  tape[entry].slots[2] = null;
  assert.throws(() => attempt(tape, opportunity, 10100, control), /missing four-hour/);
});

test("partial exits conserve integer units, charge each leg and keep the time limit", () => {
  const tape = data();
  tape[entry].slots[3].high = 13500;
  const first = attempt(tape, opportunity, 10100, control).fills[0];
  for (const pct of [0, 25, 50, 75]) {
    const t = attempt(tape, opportunity, 10100, byId("pivot" + pct));
    assert.equal(t.exit, entry + 24);
    assert.equal(t.kind, "clock");
    assert.equal(t.fills.length, pct === 0 ? 1 : 2);
    assert.equal(t.fills.reduce((total, q) => total + q.units, 0), first.units);
    for (const q of t.fills) {
      close(q.fees, (q.entryCents + q.exitCents) * q.units * 0.0085 / 1e10);
      close(q.stress, q.gross - q.stressedFees);
    }
  }
});

test("a pivot has two right observations and cannot tighten stops before confirmation", () => {
  const tape = data();
  tape[68].low = 10200;
  assert.equal(nextStop(tape, 69, 1, 10000, "pivot"), 10000);
  assert.equal(nextStop(tape, 70, 1, 10000, "pivot"), 10200);
  assert.equal(nextStop(tape, 70, 1, 10300, "pivot"), 10300);
  assert.equal(nextStop(tape, 70, 1, 10000, "channel"), 10200);
  const a = nextStop(tape, 70, 1, 9600, "atr");
  assert(a >= 9600 && a < 10500);
  tape[71].low = 5000;
  assert.equal(nextStop(tape, 70, 1, 9600, "atr"), a);
  tape[68].high = 10800;
  assert.equal(nextStop(tape, 70, -1, 11200, "pivot"), 10800);
  assert.equal(nextStop(tape, 70, -1, 10600, "pivot"), 10600);
});

test("first 4h progress gates the next open, with separate entry prices and tightened stop", () => {
  const tape = data(), slots = tape[entry].slots;
  slots[0].close = 10560;
  slots[1].open = 10600;
  slots[1].low = 10250;
  const t = attempt(tape, opportunity, 10100, byId("progressAdd25"));
  assert.equal(t.added, true);
  assert.equal(t.kind, "stop");
  assert.deepEqual(t.fills.map(f => f.entryCents), [10500, 10600]);
  assert.deepEqual(t.fills.map(f => f.exitCents), [10285, 10285]);
  assert.deepEqual(t.fills.map(f => f.from), [entry * 6, entry * 6 + 1]);
  assert.deepEqual(t.fills.map(f => Math.round(f.principal)), [50, 150]);
  slots[0].close = 10490;
  assert.equal(attempt(tape, opportunity, 10100, byId("progressAdd0")).fills.length, 0);
  assert.equal(attempt(tape, opportunity, 10100, byId("channelAdd50")).added, true);
  slots[0].low = 10000;
  assert.equal(attempt(tape, opportunity, 10100, byId("channelAdd50")).added, false);
  assert.equal(attempt(tape, opportunity, 10100, byId("channelAdd0")).fills.length, 0);
});

test("no averaging through a gap and no delayed fill if first barrier already settled", () => {
  const tape = data();
  Object.assign(tape[entry].slots[1], { open: 10000, low: 9900 });
  const t = attempt(tape, opportunity, 10100, byId("channelAdd50"));
  assert.equal(t.added, false);
  assert.equal(t.fills[0].exitCents, 10000);
  assert.equal(t.fills.length, 1);
  assert.equal(attempt(tape, opportunity, 10100, byId("channelAdd0")).fills.length, 0);
});

test("long and short carry differ, stress upper bound counts the correct elapsed buckets", () => {
  const tape = data(-1);
  tape[entry].slots[3].high = 9900;
  const short = { ...opportunity, side: -1 };
  const t = attempt(tape, short, 9900, { test: "channel", starter: 0.5 });
  assert.equal(t.kind, "stop");
  for (const [i, f] of t.fills.entries()) {
    close(f.carry, f.principal * (4 - i) * 2 / 10000);
    close(f.stressedCarry, f.principal * (6 - i) * 4 / 10000);
  }
  const bullish = data();
  bullish[entry].stall = 1;
  const cash = attempt(bullish, opportunity, 10100, control);
  assert.equal(cash.fills[0].carry, 0);
  const financed = attempt(bullish, opportunity, 10100, { longBp: 2.5 });
  const [fill] = financed.fills;
  assert.equal(fill.to, (entry + 1) * 6);
  close(fill.carry, fill.principal * 0.00025 * 7);
  close(fill.stressedCarry, 2 * fill.carry);
});

test("reclaim requires a new confirmed crossing within the cooldown and permits one retry", () => {
  const tape = data();
  tape[entry].slots[0].low = 9950;
  tape[entry].close = 10000;
  tape[entry + 2].slots[0].low = 9950;
  tape[entry + 2].close = 10000;
  const book = id => summarize(replay(tape, [opportunity], [], byId(id)));
  assert.equal(book("reclaim1").trades, 2);
  assert.equal(book("reclaim2").trades, 2);
  assert.equal(book("reclaim1").reentries, 1);
  tape[entry + 2].close = 10500;
  assert.equal(book("reclaim2").trades, 1);
  for (let i = 1; i <= 5; i++) tape[entry + i].close = 10000;
  assert.equal(book("reclaim1").reentries, 0);
});

test("never re-enter on exit day and preserve opportunity denominators on cash or busy signals", () => {
  const tape = data();
  const later = { ...opportunity, signal: entry + 1, selected: true };
  tape[entry].stall = 1;
  tape[later.signal].close = 10800;
  const rows = replay(tape, [opportunity, later], [], control);
  const report = summarize(rows);
  assert.equal(report.trades, 1);
  assert.equal(report.busy, 1);
  close(report.base.perSignalUsd, Number((report.base.netUsd / 2).toFixed(2)));
  const cash = summarize(replay(tape, [opportunity], [], byId("strict")));
  assert.equal(cash.base.perSignalUsd, 0);
  assert.equal(cash.base.perEntrySignalUsd, null);
  assert.equal(cash.base.withoutTwoUsd, null);
});

test("a candidate arriving while a runner is active is skipped even if favorable", () => {
  const tape = data();
  tape[entry].slots[0].high = 13500;
  const later = { ...opportunity, signal: entry + 2 };
  tape[later.signal].close = 14000;
  assert.equal(summarize(replay(tape, [opportunity, later], [], byId("pivot50"))).busy, 1);
  assert.equal(summarize(replay(tape, [opportunity, later], [], control)).busy, 0);
});

test("missing feature days are separate from discretionary skips and winner retention is ex post", () => {
  const tape = data();
  tape[entry].slots[0].high = 13500;
  tape[signal - 4].slots[1] = null;
  const reference = replay(tape, [opportunity], [], control);
  const report = summarize(replay(tape, [opportunity], [], byId("atr")), reference);
  assert.equal(report.unavailable, 1);
  assert.equal(report.attribution.eligible, 0);
  assert.equal(report.attribution.enteredLeaders, 0);
  assert.equal(report.attribution.missedLeaderUsd, summarize(reference).base.netUsd);
  const strict = summarize(replay(tape, [opportunity], [], byId("strict")), reference);
  assert.equal(strict.unavailable, 0);
  assert.equal(strict.attribution.eligible, 1);
  assert.equal(strict.attribution.eligibleBaselineUsd, summarize(reference).base.netUsd);
});
