/**
 * Offline historical interventions on the pinned daily ETH candidate clock.
 * Node 22+, the pinned study and offline PineTS bundle used by eth.cjs.
 * Usage: node pine_profit.cjs STUDY_DIRECTORY NEW_RESULT_JSON
 *
 * Freeze: 2025 / 2026 by signal date, $200 per attempt, $2,500 cash, one book
 * per rule. Keep the existing stop, clock and day-two stall. Change one family
 * at a time. Controls use the original 4h charge count and upper daily stress.
 * The 18.4% legacy program has its own signals and is reported separately.
 */
"use strict";

const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { loadStudy } = require("./eth.cjs");

const FOUR = 14400, SLOTS = 6, START = 2500, STAKE = 200, HOLD = 24;
const VOL_HASH = "593ada8920fdd71b08e1b55037ae08f969a507402a720b4db3cff055777deba9";
const sha = s => createHash("sha256").update(s).digest("hex");
const sum = xs => xs.reduce((s, v) => s + v, 0);
const mean = xs => sum(xs) / xs.length;
const usd = v => Number(v.toFixed(2));

function rules() {
  const out = [];
  const add = (family, id, label, config) => out.push({ family, id, label, ...config });
  add("control", "all", "All evidence signals, full target exit", {});
  add("control", "strict", "Original stress and breadth screen", { gate: "strict" });
  add("control", "half", "Half size on screen failures", { soft: true });
  // All is also the shared 100% target control for all three trails.
  for (const trail of ["pivot", "atr", "channel"]) {
    for (const pct of [0, 25, 50, 75]) {
      add("A", trail + pct, "Take " + pct + "% then trail with " + trail, { trail, take: pct / 100 });
    }
  }
  for (const test of ["channel", "progress"]) {
    for (const pct of [0, 25, 50]) {
      add("B", test + "Add" + pct, "Start " + pct + "%, add on 4h " + test, { test, starter: pct / 100 });
    }
  }
  for (const longBp of [0, 2.5]) {
    for (const shortBp of [2, 2.5]) {
      if (!longBp && shortBp === 2) continue;
      add("C", "carry" + longBp + "_" + shortBp, "Long " + longBp + " bp, short " + shortBp + " bp", { longBp, shortBp });
    }
  }
  for (const direction of [1, -1]) {
    for (const rate of direction === 1 ? [0, 2.5] : [2, 2.5]) {
      const side = direction === 1 ? "long" : "short";
      add("C", side + rate, side + " only, " + rate + " bp per charge", { direction, [side + "Bp"]: rate });
    }
  }
  for (const [gate, label] of Object.entries({
    atr: "Breach at least 0.25 prior ATR (14 days)",
    percentile: "Breach at least median absolute return (60 days)",
    range: "Breach at least 5% of prior 20-day channel width",
    volume: "Daily volume at least prior 20-day mean",
    success: "At least three winners in ten preceding same-side signals",
    budget: "Positive prior same-side mean after costs and carry",
    budgetStress: "Positive prior same-side mean after stressed costs and carry",
  })) add(gate.startsWith("budget") ? "E" : "D", gate, label, { gate });
  for (const cooldown of [1, 2]) {
    add("F", "reclaim" + cooldown, "One reclaim in five days after " + cooldown + " close(s)", { cooldown });
  }
  return out;
}

function readTape(directory, study) {
  const daily = fs.readFileSync(path.join(directory, "kraken-ethusd.json"), "utf8");
  assert.equal(sha(daily), VOL_HASH, "Unrecognized daily volume file");
  const volume = new Map(JSON.parse(daily).result.XETHZUSD.map(([time, , , , close, , v]) =>
    [time * 1000, { close: Math.round(Number(close) * 100), volume: Number(v) }]));
  const csv = fs.readFileSync(path.join(directory, "ethusd-4h.csv"), "utf8");
  assert.equal(sha(csv), "7e267e6fc57213c535220208b1d4bf89c49683a8482a80a04144522edb00317e");
  const tape = study.bars.map(b => {
    const row = volume.get(b.openTime);
    const close = Math.round(100 * b.close);
    if (row) {
      assert.equal(close, row.close, "Daily and aggregated close disagree");
      assert(Number.isFinite(row.volume) && row.volume >= 0);
    }
    return { close, high: Math.round(100 * b.high), low: Math.round(100 * b.low),
      slots: Array(SLOTS).fill(null), volume: row?.volume ?? null };
  });
  for (const line of csv.trim().split(/\r?\n/).slice(1)) {
    const [time, open, high, low, close] = line.split(",").map(Number);
    const index = (time - study.bars[0].openTime / 1000) / FOUR;
    const day = tape[Math.floor(index / SLOTS)];
    assert(Number.isInteger(index) && day && !day.slots[index % SLOTS]);
    assert([open, high, low, close].every(p => Number.isSafeInteger(p) && p > 0));
    assert(low <= Math.min(open, close) && high >= Math.max(open, close));
    day.slots[index % SLOTS] = { open, high, low, close };
  }
  return tape;
}

function complete(days, count) {
  return days.length === count && days.every(d => d.slots.every(Boolean));
}

function atr(tape, end) {
  const days = tape.slice(end - 15, end);
  if (end < 15 || !complete(days, 15)) return null;
  return mean(days.slice(1).map((d, j) =>
    Math.max(d.high, days[j].close) - Math.min(d.low, days[j].close)));
}

function channel(days, side) {
  return side > 0 ? Math.max(...days.map(b => b.high)) : Math.min(...days.map(b => b.low));
}

// The candidate bar is complete. Prior ranges, percentiles and volume exclude it.
// Warm-up and shadow labels mature on exit and cannot influence that day's close.
function decision(tape, candidate, history, rule) {
  const { side, signal, selected } = candidate;
  const today = tape[signal], prior = tape.slice(signal - 20, signal);
  const level = channel(prior, side);
  const breach = side * (today.close - level);
  assert(breach > 0, "Candidate did not break prior channel");
  const known = history.filter(t => t.exit < signal && t.side === side);
  const result = (pass, value = null, missing = false) => ({ pass, level, value, missing });
  const unavailable = () => result(false, null, true);
  switch (rule.gate) {
    case "strict": return result(selected);
    case "atr": {
      const a = atr(tape, signal);
      if (!complete(prior, 20) || !a) return unavailable();
      return result(breach >= 0.25 * a, breach / a);
    }
    case "percentile": {
      const days = tape.slice(signal - 61, signal);
      if (!complete(days, 61)) return unavailable();
      const moves = days.slice(1).map((b, j) => Math.abs(b.close / days[j].close - 1)).sort((a,b) => a - b);
      const edge = (moves[29] + moves[30]) / 2;
      return result(breach / level >= edge, edge);
    }
    case "range": {
      const width = channel(prior, 1) - channel(prior, -1);
      if (!complete(prior, 20) || width <= 0) return unavailable();
      return result(breach >= width * 0.05, breach / width);
    }
    case "volume": {
      if (prior.length !== 20 || ![today, ...prior].every(b => Number.isFinite(b.volume))) return unavailable();
      const average = mean(prior.map(b => b.volume));
      return average > 0 ? result(today.volume >= average, today.volume / average) : unavailable();
    }
    case "success": {
      if (known.length < 10) return unavailable();
      const wins = known.slice(-10).filter(t => t.base > 0).length;
      return result(wins >= 3, wins);
    }
    case "budget":
    case "budgetStress": {
      if (known.length < 10) return unavailable();
      // Includes negative outcomes, actual entry and exit notionals, and carry.
      const field = rule.gate === "budget" ? "base" : "stress";
      const grossGains = mean(known.map(t => Math.max(t.gross, 0)));
      const grossLosses = mean(known.map(t => Math.max(-t.gross, 0)));
      const costs = mean(known.map(t => t.gross - t[field]));
      const edge = grossGains - grossLosses - costs;
      return { ...result(edge > 0, edge), support: known.length, grossGains, grossLosses, costs };
    }
    default:
      assert.equal(rule.gate, undefined);
      return result(!rule.direction || side === rule.direction);
  }
}

// Only a trailing stop computed after this close can protect the *next* bar.
// A 2+2 pivot is available at the close two bars after its center.
function nextStop(tape, day, side, stop, trail) {
  const days = tape.slice(day - 4, day + 1);
  if (!complete(days, 5)) return stop;
  let proposed;
  if (trail === "atr") {
    const a = atr(tape, day + 1);
    if (!a) return stop;
    proposed = Math.round(tape[day].close - side * 2 * a);
  } else if (trail === "channel") {
    proposed = channel(days, -side);
  } else {
    assert.equal(trail, "pivot");
    const p = days.map(d => side > 0 ? d.low : d.high);
    if (!p.every((v, i) => i === 2 || side * (v - p[2]) > 0)) return stop;
    proposed = p[2];
  }
  return side * (proposed - stop) > 0 ? proposed : stop;
}

// One unit is 1e-8 ETH, all prices are cents. A later add buys a different
// quantity at its own price. Each lot starts a separate carry clock.
function attempt(tape, candidate, level, rule) {
  const { signal, side, selected } = candidate, entry = signal + 1;
  assert([1, -1].includes(side) && entry < tape.length);
  const basis = tape[signal].close, first = tape[entry].slots[0]?.open;
  assert(first > 0, "Missing entry open");
  const distance = Math.round(basis * 3 / 100);
  let stop = first - side * distance;
  const target = first + side * Math.round(basis * 253 / 1000);
  const allocation = rule.soft && !selected ? STAKE / 2 : STAKE;
  const rate = (side > 0 ? rule.longBp ?? 0 : rule.shortBp ?? 2) / 10000;
  const lots = [], fills = [];
  const starter = rule.starter ?? 1;
  let exitDay = entry + HOLD, reason = "clock", trailing = false;
  function buy(amount, price, step) {
    if (amount > 0) {
      const units = Math.floor(amount * 1e10 / price);
      assert(Number.isSafeInteger(units) && units > 0);
      lots.push({ price, step, units });
    }
  }
  function sell(price, step, kind, fraction = 1) {
    const scheduled = kind === "clock" || kind === "stall" || kind === "end";
    for (const lot of lots) {
      const units = Math.floor(lot.units * fraction);
      if (!units) continue;
      lot.units -= units;
      const principal = units * lot.price / 1e10, proceeds = units * price / 1e10;
      const gross = side * (proceeds - principal);
      const fees = (principal + proceeds) * 0.0085, stressedFees = (principal + proceeds) * 0.009;
      const carry = rate * principal * (1 + step - lot.step);
      const maxStep = scheduled ? step : step + SLOTS - 1 - step % SLOTS;
      const stressedCarry = 2 * rate * principal * (1 + maxStep - lot.step);
      fills.push({ from: lot.step, to: step, entryCents: lot.price, exitCents: price, units, kind, principal,
        gross, fees, carry, stressedFees, stressedCarry, base: gross - fees - carry, stress: gross - stressedFees - stressedCarry });
    }
  }
  const result = (step, kind) => {
    assert(lots.every(lot => lot.units === 0));
    return { signal, side, exit: Math.floor(step / SLOTS), kind, target, stop, added: lots.length === 2,
      delayedOnly: !starter && !!lots.length, trailing, fills };
  };
  buy(allocation * starter, first, entry * SLOTS);
  for (let day = entry; day < tape.length; day++) {
    for (let h = 0; h < SLOTS; h++) {
      const q = tape[day].slots[h], step = day * SLOTS + h;
      assert(q, "An active trade crosses a missing four-hour candle");
      if (day === exitDay || (day === tape.length - 1 && h === SLOTS - 1)) {
        const kind = day === exitDay ? reason : "end";
        sell(q.open, step, kind);
        return result(step, kind);
      }
      const throughStop = side * (q.open - stop) <= 0;
      const throughTarget = side * (q.open - target) >= 0;
      if (day === entry && h === 1 && rule.test) {
        // A new lot needs the same initial bracket intact. An adverse gap
        // closes the starter without opening exposure at an invalid stop.
        const hurdle = rule.test === "channel" ? level : basis;
        if (side * (tape[day].slots[0].close - hurdle) > 0 && !throughStop && !throughTarget) {
          buy(allocation * (1 - starter), q.open, step);
          // The added quantity also risks at most the original distance in
          // cents before gaps. Tighten the common bracket, never widen it.
          const addedStop = q.open - side * distance;
          if (side * (addedStop - stop) > 0) stop = addedStop;
        }
        if (!lots.length) return result(step, "skipped");
      }
      const loss = side > 0 ? q.low <= stop : q.high >= stop;
      const gain = side > 0 ? q.high >= target : q.low <= target;
      // Respect a known opening gap. Otherwise if both barriers hit in a
      // single 4h bucket, take the adverse outcome first.
      if (loss && (trailing || !throughTarget)) {
        sell(throughStop ? q.open : stop, step, "stop");
        return result(step, "stop");
      }
      if (!trailing && gain) {
        sell(throughTarget ? q.open : target, step, "target", rule.take ?? 1);
        if (!lots.some(lot => lot.units)) return result(step, "target");
        trailing = true;
        if (loss) {
          sell(stop, step, "stop");
          return result(step, "stop");
        }
      }
    }
    if (tape[day].stall === side) {
      exitDay = day + 1;
      reason = "stall";
    }
    if (trailing) stop = nextStop(tape, day, side, stop, rule.trail);
  }
  throw new Error("Unresolved open position");
}

// A retry stays attached to the initial signal for winner removal and
// opportunity denominators. A fresh candidate takes precedence if idle.
function replay(tape, candidates, history, rule) {
  let busyThrough = -1, pending = null, position = 0;
  const rows = [];
  for (let day = 0; day < tape.length - 1; day++) {
    const c = candidates[position];
    if (c && c.signal === day) {
      position++;
      pending = null;
      const choice = decision(tape, c, history, rule);
      const busy = day <= busyThrough;
      const row = { ...c, choice, busy, attempts: [] };
      rows.push(row);
      if (busy || !choice.pass) continue;
      const t = attempt(tape, c, choice.level, rule);
      if (!t.fills.length) continue;
      row.attempts.push(t);
      busyThrough = t.exit;
      if (t.kind === "stop" && rule.cooldown) pending = { row, failed: t.exit, inside: false };
    }
    if (!pending || day < pending.failed) continue;
    const { row, failed } = pending;
    if (day > failed + 5) {
      pending = null;
      continue;
    }
    const outside = row.side * (tape[day].close - row.choice.level) > 0;
    if (pending.inside && outside && day - failed >= rule.cooldown) {
      const t = attempt(tape, { signal: day, side: row.side }, row.choice.level, rule);
      row.attempts.push(t);
      busyThrough = t.exit;
      pending = null;
    } else pending.inside = !outside;
  }
  assert.equal(position, candidates.length, "Unordered or unfilled candidate");
  return rows;
}

// Drawdown is from realized fills, including partial closes. Intrabar
// equity lows and available leverage cannot be established from this data.
function performance(rows, key) {
  let peak = START, equity = START, dd = 0, fees = 0, carry = 0;
  const net = [], entered = [];
  for (const row of rows) {
    const before = equity;
    for (const trade of row.attempts) {
      for (const f of trade.fills) {
        fees += key === "base" ? f.fees : f.stressedFees;
        carry += key === "base" ? f.carry : f.stressedCarry;
        equity += f[key];
        peak = Math.max(peak, equity);
        dd = Math.max(dd, peak - equity);
      }
    }
    net.push(equity - before);
    if (row.attempts.length) entered.push(equity - before);
  }
  const sorted = entered.sort((a, b) => b - a);
  return { netUsd: usd(sum(net)), perSignalUsd: net.length ? usd(mean(net)) : null,
    perEntrySignalUsd: entered.length ? usd(mean(entered)) : null,
    withoutTwoUsd: entered.length > 2 ? usd(sum(sorted.slice(2))) : null,
    drawdownUsd: usd(dd), wins: entered.filter(v => v > 0).length,
    feesUsd: usd(fees), carryUsd: usd(carry), endingUsd: usd(equity) };
}

// The opportunity ledger is fixed. Compare filters to the subset with the
// same feature history, and expose missed large gains at evaluation time only.
function attribution(rows, reference) {
  const available = new Set(rows.filter(r => !r.choice.missing).map(r => r.signal));
  const entered = new Set(rows.filter(r => r.attempts.length).map(r => r.signal));
  const eligible = reference.filter(r => available.has(r.signal));
  const net = row => sum(row.attempts.flatMap(t => t.fills.map(f => f.base)));
  const leaders = reference.filter(r => net(r) > 0).sort((a, b) => net(b) - net(a)).slice(0, 2);
  return { eligible: eligible.length, eligibleBaselineUsd: usd(sum(eligible.map(net))),
    referenceLeaders: leaders.length, enteredLeaders: leaders.filter(r => entered.has(r.signal)).length,
    missedLeaderUsd: usd(sum(leaders.filter(r => !entered.has(r.signal)).map(net))) };
}

function summarize(rows, reference = null) {
  const attempts = rows.flatMap(r => r.attempts);
  const skipped = rows.filter(r => !r.attempts.length).length;
  return { signals: rows.length, trades: attempts.length, skipped, busy: rows.filter(r => r.busy).length,
    unavailable: rows.filter(r => r.choice.missing).length, adds: attempts.filter(t => t.added).length,
    delayedOnly: attempts.filter(t => t.delayedOnly).length, reentries: attempts.length - rows.length + skipped,
    truncated: attempts.filter(t => t.kind === "end").length,
    allocatedUsd: usd(sum(attempts.flatMap(t => t.fills.map(f => f.principal)))),
    attribution: reference ? attribution(rows, reference) : null,
    base: performance(rows, "base"), stress: performance(rows, "stress") };
}

async function run(directory) {
  const s = loadStudy(directory);
  const tape = readTape(directory, s);
  // Only append a read-only diagnostic plot. Never infer the direction of
  // a day-two stall from the eventual exit of an overlapping position.
  const source = s.source + '\nplot(stalled ? moveSide : 0, "Signed stall")\n';
  const model = await s.execute(source);
  const strict = s.replay(model, {}, "Strict");
  for (let i = 0; i < tape.length; i++) {
    tape[i].stall = s.at(model, "Signed stall", i);
    assert([-1, 0, 1].includes(tape[i].stall));
  }
  const baseline = s.simulate({});
  assert(baseline.every(t => !t.missingSlots.length));
  const candidates = baseline.map(t => {
    const signal = t.entry - 1;
    const entry = s.at(model, "Evidence entry", signal);
    assert.equal(t.sign, s.at(model, "Candidate side", signal));
    assert([0, 1].includes(entry));
    return { signal, side: t.sign, selected: entry === 1, date: s.iso(signal) };
  });
  for (const { signal, side, selected } of candidates) {
    const prefix = await s.execute(source, s.bars.slice(0, signal + 1));
    assert.equal(s.at(prefix, "Candidate side", signal), side);
    assert.equal(s.at(prefix, "Evidence entry", signal), Number(selected));
    for (let i = 0; i <= signal; i++) {
      assert.equal(s.at(prefix, "Signed stall", i), tape[i].stall, "Future bars changed a stall");
    }
  }
  const history = [...s.simulate({ full: true }).filter(t => t.exit < s.cut), ...baseline]
    .filter(t => !t.missingSlots.length).map(t => ({
      side: t.sign, exit: t.exit, base: t.after, gross: t.sign * (t.fill - t.price) * t.units / 100,
      stress: s.outcome(t, s.cfg).stressed * t.price * t.units / 10000,
    }));
  const controls = {};
  for (const [name, config, count, net] of s.scenarios.filter(([id]) => id.startsWith("Original 18.4%"))) {
    const params = { ...config, admission: s.control };
    const summary = s.replay(await s.execute(s.configured(s.source, params)), params, name);
    assert.deepEqual([summary.trades, summary.after4h], [count, net]);
    controls[name] = summary;
  }
  const reference = replay(tape, candidates, history, {});
  const reports = rules().map(rule => {
    const rows = replay(tape, candidates, history, rule);
    const cohort = year => {
      const inYear = row => row.date.startsWith(year);
      return summarize(rows.filter(inYear), reference.filter(inYear));
    };
    return { ...rule, all: summarize(rows, reference), early: cohort("2025"), late: cohort("2026"), rows };
  });
  const all = reports.find(r => r.id === "all");
  const screened = reports.find(r => r.id === "strict");
  assert.deepEqual([all.all.signals, all.all.trades, all.all.base.netUsd, all.all.stress.netUsd,
    screened.all.trades, screened.all.base.netUsd, screened.all.stress.netUsd],
    [23, 23, 177.68, 156.96, strict.trades, strict.after4h, strict.stressHighCarry]);
  for (let i = 0; i < baseline.length; i++) {
    const t = baseline[i], [attempt] = all.rows[i].attempts;
    assert.equal(attempt.exit, t.exit);
    assert.equal(attempt.fills[0].exitCents, t.fill);
    assert(Math.abs(attempt.fills[0].base - t.after) < 1e-7);
  }
  return {
    schema: "eth-breakout-branches/v1",
    hashes: { pine: sha(s.source), dailyVolume: VOL_HASH, fourHour: sha(fs.readFileSync(path.join(directory, "ethusd-4h.csv"))) },
    protocol: { capital: START, entry: STAKE, legacyTargetPct: 18.4, targetPct: 25.3, stopPct: 3, holdDays: HOLD,
      feeBp: 85, stressBp: 90, longBp: 0, shortBp: 2, carryEveryHours: 4, stressCarryMultiple: 2,
      firstSignalDateAllowed: s.iso(s.cut), lastBar: s.iso(tape.length - 1), split: "2026-01-01",
      prefixChecks: candidates.length, warmupTrades: history.length - baseline.length, units: "USD unless otherwise stated. Dates are UTC.",
      sparseDays: tape.flatMap((d, i) => d.slots.every(Boolean) ? [] : [s.iso(i)]) },
    limitations: [
      "Repeated historical data. No independent live validation or native TradingView fills.",
      "Signal-year attribution after continuous replay. Drawdown uses realized fills and excludes intrabar losses.",
      "The 18.4% legacy controls have their own opportunities. All other rules follow the 25.3% candidate clock.",
      "Shadow positions reserve candidate dates even when a test rule abstains. Positions through the exit day block new signals.",
      "Sparse observations remain in the pinned signal stream. Price normalization rejects incomplete lookbacks. Missing active 4h prices abort the replay.",
      "Four-hour adverse barriers take precedence unless an opening gap resolves the order. No depth or order-size impact model.",
      "Interest charged on entry and each 4h rollover. Stress charges through the last slot on bracket days.",
      "All delayed quantities keep the original signal target bracket. The common stop tightens from the added fill when needed. A gap outside the bracket cancels the add.",
      "ATR is the simple mean of 14 completed daily true ranges. The percentile hurdle uses the prior 60 absolute daily returns.",
      "One retry after a stop requires a fresh inside-to-outside close. It uses new capital and shares its parent opportunity.",
      "Zero exposure contributes zero per original signal. Ex-two removes the two largest entered signal outcomes per book.",
    ],
    controls, rules: reports,
  };
}

module.exports = { rules, decision, nextStop, attempt, replay, summarize, run };

if (require.main === module) {
  const [directory, output, ...extra] = process.argv.slice(2);
  assert(directory && output && !extra.length, "Expected STUDY_DIRECTORY NEW_RESULT_JSON");
  run(path.resolve(directory)).then(data => {
    fs.writeFileSync(output, JSON.stringify(data, null, 2) + "\n", { mode: 0o600, flag: "wx" });
    console.log("ETH breakout interventions", data.rules.length, "rules and", Object.keys(data.controls).length, "legacy controls");
  }).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
