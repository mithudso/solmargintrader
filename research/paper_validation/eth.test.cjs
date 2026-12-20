"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { paired, controls, prefixDecision, loadStudy } = require("./eth.cjs");

function trade(i, net, side, selected) {
  return {
    signal: i * 3, exit: i * 3 + 2, side, selected,
    signalDate: i < 2 ? "2025-04-29" : "2026-03-17",
    gross: net + 3, beforeCarry: net + 1, net, stress: net - 2,
  };
}

const rows = [trade(0, 10, 1, true), trade(1, -5, -1, true),
  trade(2, 6, 1, false), trade(3, 8, -1, false)];

test("half-size screen failures match total entry allocation and scale stressed losses too", () => {
  const s = paired(rows).exploratorySizing;
  assert.equal(s.fullSizeEquivalents, 3);
  assert.equal(s.uniform, 0.75);
  assert.equal(s.base.soft.netUsd, 12);
  assert.equal(s.base.uniform.netUsd, 14.25);
  assert.equal(s.stressed.soft.netUsd, 6);
  assert.equal(s.stressed.uniform.netUsd, 8.25);
  assert.equal(s.stressed.soft.withoutTwoLargestUsd, -5);
  assert.equal(paired([]).exploratorySizing.uniform, null);
});

test("skips count as zero per signal, absent trade means stay unavailable", () => {
  const result = paired(rows);
  assert.equal(result.screened.base.perOpportunityUsd, 1.25);
  assert.equal(result.screened.base.perTradeUsd, 2.5);
  assert.equal(result.screened.base.withoutLargestUsd, -5);
  assert.equal(result.screened.base.withoutTwoLargestUsd, null);
  assert.equal(result.screened.financingUsd, 2);
  assert.equal(result.screened.feeAndFrictionUsd, 4);
  assert.equal(result.screenMinusAllUsd, -14);
  assert.equal(result.screenMinusAllStressUsd, -10);
  assert.equal(result.all.base.withoutTwoLargestUsd, 1);
  const none = rows.slice(2);
  assert.equal(paired(none).screened.base.perTradeUsd, null);
  assert.equal(paired(none).screened.base.perOpportunityUsd, 0);
  assert.equal(controls(none), null);
});

test("control subsets match actual count and side, include the observed set and preserve ties", () => {
  const { sameCount, sameCountAndDirection, sameCountDirectionAndYear } = controls(rows);
  assert.equal(sameCount.subsets, 6);
  assert.equal(sameCountAndDirection.subsets, 4);
  assert.equal(sameCountDirectionAndYear.subsets, 1);
  const oneYear = controls(rows.map(r => ({ ...r, signalDate: "2025-04-29" })));
  assert.equal(oneYear.sameCountDirectionAndYear.subsets, 4);
  assert.equal(sameCountAndDirection.base.atLeastObserved, 3);
  assert.equal(sameCountAndDirection.base.ties, 1);
  assert.equal(sameCountAndDirection.base.meanUsd, 9.5);
  assert.equal(sameCountAndDirection.stressed.medianUsd, 5.5);
  const tied = controls(rows.map((r, i) => trade(i, 0, -1, r.selected)));
  assert.equal(tied.sameCountAndDirection.stressed.ties, 6);
});

test("overlap, duplicate signals, nonfinite or inconsistent costs fail closed", () => {
  for (const patch of [{ signal: 2 }, { net: NaN }, { net: 99 }, { selected: 1 }, { side: 0 }]) {
    assert.throws(() => paired([rows[0], { ...rows[1], ...patch }]));
  }
  assert.throws(() => controls([rows[0], rows[0]]));
});

test("a choice affected by the next open fails a truncated history", async () => {
  const bars = [10, 8, 50];
  const study = {
    bars, at: r => r.choice, iso: String,
    execute: async (_source, data) => {
      assert.deepEqual(data, [10, 8]);
      return { choice: Number(data[2] > 8) };
    },
  };
  await assert.rejects(prefixDecision(study, { choice: 1 }, 1), /Future data affected/);
  await prefixDecision(study, { choice: 0 }, 1);
});

test("a changed private verifier cannot run", t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "eth-paper-test-"));
  const file = path.join(root, "verify-evidence.cjs");
  t.after(() => { fs.unlinkSync(file); fs.rmdirSync(root); });
  fs.writeFileSync(file, 'throw new Error("executed")');
  assert.throws(() => loadStudy(root), /Unexpected ETH verifier/);
});
