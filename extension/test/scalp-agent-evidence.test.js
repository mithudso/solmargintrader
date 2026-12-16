import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { scoreReplay } from '../tools/scalp-agent-evidence.mjs';
import { AGENT_STUDY, AGENT_EVIDENCE } from '../src/1000x/agent-evidence.js';
import { AGENT_PAYOUT, AGENT_BUST_BP } from '../src/1000x/agent-terms.js';
import { AUTO_DEFAULTS, PAPER_TIMING } from '../src/1000x/scalp-auto.js';

test('agent replay compares fixed collateral to flat and tracks peak-to-trough losses chronologically', () => {
  const trade = (netPct, atMs) => ({ netPct, atMs, liquidated: netPct === -100 });
  const result = scoreReplay([trade(100, 1), trade(-100, 2), trade(-50, 3), trade(20, 4)]);
  assert.equal(result.netUsd, -3);
  assert.equal(result.meanNetPct, -7.5);
  assert.equal(result.liquidated, 1);
  assert.equal(result.maxDrawdownPct, Number((100 * 15 / 1010).toFixed(4)));
  assert.equal(scoreReplay([]).meanNetPct, null);
  assert.throws(() => scoreReplay([trade(1, 1), trade(1, 1)]));
  assert.throws(() => scoreReplay([trade(null, 1)]));
  assert.throws(() => scoreReplay([trade(-101, 1)]));
});

test('seen Jupiter recordings stay disarmed and bind every asset to the archived input bytes', () => {
  const study = AGENT_STUDY;
  assert.deepEqual(study.timing, PAPER_TIMING);
  assert.equal(study.leverage, AUTO_DEFAULTS.leverage);
  assert.equal(study.untouched, false);
  assert.deepEqual(study.replayTerms, AGENT_PAYOUT);
  assert.equal(study.bustBp, AGENT_BUST_BP);
  assert.deepEqual(study.flat, { netUsd: 0, maxDrawdownPct: 0 });
  assert.equal(study.strategies, 936);
  assert.equal(study.tradable, 624);
  assert.equal(study.positiveAll, 0);
  assert.equal(Object.keys(study.sha256).length, 3);
  for (const [path, hash] of Object.entries(study.sha256)) {
    const file = readFileSync(new URL('../../' + path, import.meta.url));
    assert.equal(createHash('sha256').update(file).digest('hex'), hash, path);
  }
  assert.deepEqual(Object.keys(AGENT_EVIDENCE), ['BTC', 'ETH', 'HYPE', 'SOL', 'ZEC']);
  for (const original of Object.values(AGENT_EVIDENCE)) {
    assert.notEqual(original.netUsd, original.legacy.netUsd);
    for (const row of [original, original.candidate]) {
      assert.equal(row.eligible, false);
      assert.match(row.reason, /No untouched holdout/);
      assert.equal(row.sessions.length, 2);
      assert.equal(row.trades, row.sessions[0].trades + row.sessions[1].trades);
      assert.ok(Math.abs(row.netUsd - row.sessions[0].netUsd - row.sessions[1].netUsd) < 0.0002);
      assert.ok(row.trades < study.minTrades);
    }
  }
});
