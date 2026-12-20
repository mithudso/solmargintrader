/**
 * Offline ETH/USD daily attribution. Node 22+, the original pinned verifier
 * bundle and its pinned PineTS 0.13.1 install or offline npm cache are required.
 * Usage: node eth.cjs STUDY_DIRECTORY NEW_RESULT_JSON
 * No account access, alerting, rule fitting or native TradingView execution.
 */
"use strict";

const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { compileFunction } = require("node:vm");

const verifierHash = "b0b9ba62e67f68f59ecaf9246cbfa5c15cd38fe7597b73e12c145a0376e76eb8";
const pineHash = "116b1131d4eccd59db0ec4ddefba879e48a826f38dec08df43b87215c8990a29";
const candlesHash = "7e267e6fc57213c535220208b1d4bf89c49683a8482a80a04144522edb00317e";
const sha = text => createHash("sha256").update(text).digest("hex");
const total = values => values.reduce((a, b) => a + b, 0);
const usd = value => Number(value.toFixed(2));

function loadStudy(directory) {
  // The exact verifier itself checks the nested simulator, public fixtures
  // and PineTS before use. Expose the helpers without running its scenario CLI.
  const harness = fs.readFileSync(path.join(directory, "verify-evidence.cjs"), "utf8");
  assert.equal(sha(harness), verifierHash, "Unexpected ETH verifier");
  const parts = harness.split("\ncheck().catch(");
  assert.equal(parts.length, 2);
  const api = "source, control, cfg, simulate, replay, execute, configured, bars, cut, iso, outcome, at, scenarios";
  const study = compileFunction(parts[0] + "\nreturn {" + api + "}", ["require", "__dirname"])(require, directory);
  assert.equal(sha(study.source), pineHash, "Unexpected ETH Pine version");
  return study;
}

function validate(rows) {
  let lastExit = -1;
  for (const r of rows) {
    assert(Number.isInteger(r.signal) && Number.isInteger(r.exit) && r.signal > lastExit && r.exit > r.signal,
      "Signals must follow the previous exit and precede their own fill");
    assert(r.side === 1 || r.side === -1);
    assert.equal(typeof r.selected, "boolean");
    assert([r.gross, r.beforeCarry, r.net, r.stress].every(Number.isFinite), "Invalid trading cost");
    assert(r.gross >= r.beforeCarry && r.beforeCarry >= r.net && r.net >= r.stress, "Inverted cost model");
    lastExit = r.exit;
  }
}

function amounts(values, signals) {
  // Keep the same denominator across screens. Skips contribute zero.
  const descending = [...values].sort((a, b) => b - a);
  const sum = total(values);
  const drop = n => values.length > n ? usd(total(descending.slice(n))) : null;
  return {
    netUsd: usd(sum),
    perOpportunityUsd: signals ? usd(sum / signals) : null,
    perTradeUsd: values.length ? usd(sum / values.length) : null,
    wins: values.filter(x => x > 0).length,
    withoutLargestUsd: drop(1),
    withoutTwoLargestUsd: drop(2),
  };
}

function summarize(rows, opportunities) {
  const sum = key => total(rows.map(r => r[key]));
  return {
    opportunities,
    trades: rows.length,
    shorts: rows.filter(r => r.side === -1).length,
    grossUsd: usd(sum("gross")),
    feeAndFrictionUsd: usd(sum("gross") - sum("beforeCarry")),
    financingUsd: usd(sum("beforeCarry") - sum("net")),
    base: amounts(rows.map(t => t.net), opportunities),
    stressed: amounts(rows.map(t => t.stress), opportunities),
  };
}

// Exploratory allocation comparison on the same signals and fills. A constant
// fraction matched to this sample is a descriptive control known only ex post.
function sizing(rows) {
  const weights = rows.map(r => r.selected ? 1 : 0.5);
  const uniform = rows.length ? total(weights) / rows.length : null;
  function score(key) {
    return {
      soft: amounts(rows.map((r, i) => r[key] * weights[i]), rows.length),
      uniform: amounts(rows.map(r => r[key] * uniform), rows.length),
    };
  }
  return { fullSizeEquivalents: total(weights), uniform, base: score("net"), stressed: score("stress") };
}

function paired(rows) {
  validate(rows);
  const selected = rows.filter(t => t.selected);
  const passed = rows.filter(t => !t.selected);
  return {
    all: summarize(rows, rows.length),
    screened: summarize(selected, rows.length),
    skipped: summarize(passed, rows.length),
    exploratorySizing: sizing(rows),
    screenMinusAllUsd: usd(-total(passed.map(t => t.net))),
    screenMinusAllStressUsd: usd(-total(passed.map(t => t.stress))),
  };
}

function controls(rows) {
  // Exact descriptive rank under equally weighted subsets, including the
  // observed subset. Dependence and previous selection preclude a p-value.
  validate(rows);
  const kept = rows.filter(t => t.selected);
  const shorts = kept.filter(t => t.side < 0).length;
  const counts = { sameCount: [], sameCountAndDirection: [], sameCountDirectionAndYear: [] };
  const stratum = r => r.signalDate.slice(0, 4) + ":" + r.side;
  const desired = kept.map(stratum).sort();
  const chosen = [];
  function visit(start, needed, nShort, net, stress) {
    if (!needed) {
      const sample = { net, stress };
      counts.sameCount.push(sample);
      if (nShort === shorts) {
        counts.sameCountAndDirection.push(sample);
        // The ordered arrays are chronological. Within a year the order
        // of long and short entries may differ, so compare multisets.
        if (chosen.slice().sort().every((v, i) => v === desired[i])) {
          counts.sameCountDirectionAndYear.push(sample);
        }
      }
      return;
    }
    for (let i = start; i <= rows.length - needed; i++) {
      const r = rows[i];
      chosen.push(stratum(r));
      visit(i + 1, needed - 1, nShort + Number(r.side < 0), net + r.net, stress + r.stress);
      chosen.pop();
    }
  }
  if (!kept.length) return null;
  visit(0, kept.length, 0, 0, 0);
  function describe(samples, key) {
    const target = total(kept.map(r => r[key]));
    const values = samples.map(s => s[key]).sort((a, b) => a - b);
    const n = values.length;
    return {
      observedUsd: usd(target),
      meanUsd: usd(total(values) / n),
      medianUsd: usd((values[Math.floor((n - 1) / 2)] + values[Math.floor(n / 2)]) / 2),
      atLeastObserved: values.filter(v => v >= target - 1e-8).length,
      ties: values.filter(v => Math.abs(v - target) < 1e-8).length,
    };
  }
  return Object.fromEntries(Object.entries(counts).map(([label, samples]) => [label, {
    subsets: samples.length,
    base: describe(samples, "net"),
    stressed: describe(samples, "stress"),
  }]));
}

async function prefixDecision(study, full, signal) {
  // Include the signal close. Withhold the next-open entry bar and every
  // future outcome, including the trade that is about to be admitted.
  const prefix = await study.execute(study.source, study.bars.slice(0, signal + 1));
  for (const field of ["Candidate side", "Evidence entry", "Prior side support",
    "Prior side net (%)", "Prior stressed net (%)", "Prior stressed without best (%)"]) {
    assert.equal(study.at(prefix, field, signal), study.at(full, field, signal),
      "Future data affected " + field + " at " + study.iso(signal));
  }
}

async function run(directory) {
  const s = loadStudy(directory);
  const screened = await s.execute(s.source);
  const unfiltered = { admission: s.control };
  const primary = s.replay(screened, {}, "Default");
  const comparison = s.replay(await s.execute(s.configured(s.source, unfiltered)), unfiltered, "All");
  const candidate = s.simulate({});
  const rows = [];
  for (const t of candidate) {
    const signal = t.entry - 1;
    assert(signal >= s.cut && !t.missingSlots.length);
    await prefixDecision(s, screened, signal);
    const decision = s.at(screened, "Evidence entry", signal);
    assert([0, 1].includes(decision));
    const gross = t.sign * (t.fill - t.price) * t.units / 100;
    rows.push({
      signal, exit: t.exit, side: t.sign, selected: decision === 1,
      signalDate: s.iso(signal), entryDate: s.iso(t.entry), exitDate: s.iso(t.exit),
      priorSideTrades: s.at(screened, "Prior side support", signal),
      gross, beforeCarry: t.net, net: t.after,
      stress: s.outcome(t, s.cfg).stressed * t.price * t.units / 10000,
    });
  }
  const result = paired(rows);
  for (const [report, prior] of [[result.screened, primary], [result.all, comparison]]) {
    assert.deepEqual([report.opportunities, report.trades, report.base.netUsd, report.stressed.netUsd,
      report.base.withoutLargestUsd, report.base.withoutTwoLargestUsd], [prior.candidates, prior.trades,
      prior.after4h, prior.stressHighCarry, prior.withoutBest, prior.withoutTwo]);
  }
  assert.deepEqual([rows.length, result.screened.trades, result.screened.shorts,
    result.screened.base.netUsd, result.screened.stressed.netUsd, result.all.base.netUsd,
    result.all.stressed.netUsd], [23, 6, 6, 88.69, 75.86, 177.68, 156.96]);

  // The legacy target and oscillator settings generate different signals.
  // Reconcile the original controls separately from the matched experiment.
  const legacy = {};
  for (const [label, options, n, baseline] of s.scenarios.filter(([name]) => name.startsWith("Original 18.4%"))) {
    const params = { ...options, ...unfiltered };
    const summary = s.replay(await s.execute(s.configured(s.source, params)), params, label);
    assert.deepEqual([summary.trades, summary.after4h], [n, baseline]);
    legacy[label] = summary;
  }
  assert.equal(Object.keys(legacy).length, 2);

  // Attribute by signal date after one continuous pass. Never reset the
  // history at a reporting boundary or use the exit date as an entry feature.
  const years = [...new Set(rows.map(r => r.signalDate.slice(0, 4)))];
  const exactControls = controls(rows);
  assert.deepEqual(Object.values(exactControls).map(set => set.subsets), [100947, 7, 1]);
  return {
    schema: "eth-daily-paper/v1.1",
    scope: "Reused historical KRAKEN:ETHUSD daily signals. Offline PineTS 0.13.1 with an independent cents replay.",
    sha256: { verifier: verifierHash, pine: pineHash, fourHourCandles: candlesHash },
    settings: {
      usdStart: 2500, usdPerTrade: 200, firstSignalDateAllowed: s.iso(s.cut),
      end: s.iso(s.bars.length - 1), priorClosed: s.simulate({ full: true }).filter(t => t.exit < s.cut).length,
      prefixChecks: rows.length, targetPct: 25.3, costPerFillPct: 0.85, stressCostPerFillPct: 0.9,
      longChargePct: s.cfg.longPct, shortChargePct: s.cfg.shortPct, stressCarryMultiple: s.cfg.carryStress,
      financing: "Base uses four-hour brackets. Stress uses upper daily carry. Costs are assumptions.",
    },
    result,
    bySignalYear: Object.fromEntries(years.map(y => [y, paired(rows.filter(r => r.signalDate.startsWith(y)))])),
    // Restrict the accepted direction without regenerating the opportunity
    // stream. A strategy that also released skipped holding periods may differ.
    allShortsOnSameSignals: summarize(rows.filter(t => t.side === -1), rows.length),
    exactControls,
    legacy,
    limitations: [
      "Subsets include the observed trades. Counts are descriptive, with no independence or prospective claim.",
      "Calendar cohorts include full trade outcomes by signal date with warmup preserved.",
      "Native TradingView fills, one-second trading and future results are unverified.",
      "Sizing scales fees and carry linearly on unchanged fills. Uniform matches aggregate entry allocation in hindsight.",
    ],
    rows,
  };
}

module.exports = { loadStudy, paired, controls, prefixDecision, run };

if (require.main === module) {
  const [directory, destination, ...extra] = process.argv.slice(2);
  if (!directory || !destination || extra.length) {
    throw new Error("Expected STUDY_DIRECTORY NEW_RESULT_JSON");
  }
  run(path.resolve(directory)).then(report => {
    fs.writeFileSync(destination, JSON.stringify(report, null, 2) + "\n", { mode: 0o600, flag: "wx" });
    console.log("ETH matched replay", report.settings.prefixChecks, "decision checks", report.result.screened.base);
  }).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
