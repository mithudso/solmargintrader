import assert from 'node:assert/strict';
import test from 'node:test';

import { adapt, integrity, selected } from './bots.mjs';
import { paperEvidence } from '../../extension/src/1000x/paper-evidence.js';

const call = {
  symbol: 'ETH', observation: 3, sign: -1, received: 1000, decision: 4000,
  decision_at: 3950, entry: 10000, entry_at: 6000, eligible_close_at: 21000,
  close_at: 23000, exit_mark: 10010,
};
const market = { page: '1000x', symbol: 'ETH',
  bot: { id: 'control-3', name: 'Jump control 3', payout: { leverage: 1000, model: '1000x' } } };
const path = low => Array.from({ length: 18 }, (_, i) => ({
  at: call.entry_at + i * 1000, received: call.entry_at + i * 1000 + 50,
  price: i === 17 ? call.exit_mark : i === 1 ? low : call.entry,
}));

test('a 7 bp dip followed by recovery is a Classic loss even when the Auto mark wins', () => {
  const record = adapt(call, path(9993));
  assert.equal(record.timeframeS, 15);
  assert.equal(record.mode, 'paper');
  assert.equal(record.botId, 'control-3');
  assert.equal(record.liquidated, false);
  assert.ok(record.netPct > 0);
  assert.equal(paperEvidence([record], market).net, -100);
});

test('a deeper liquidation cannot recover and no voluntary close is inferred inside the lock', () => {
  const record = adapt(call, path(9990));
  assert.equal(record.exit, 9990);
  assert.equal(Date.parse(record.closeAt), 7000);
  assert.equal(record.closePressAt, null);
  assert.equal(record.liquidated, true);
  assert.equal(record.netPct, -100);
  assert.equal(paperEvidence([record], market).net, -100);
});

test('misaligned calls, missing fills, stale marks, unknown clocks and broken paths are rejected', () => {
  const marks = path(9999);
  for (const edits of [{ decision_at: 4000 }, { decision: 3999 }, { observation: 5 },
    { entry_at: 5000 }, { exit_mark: 1 }, { sign: 0 }, { eligible_close_at: 20999 }]) {
    assert.throws(() => adapt({ ...call, ...edits }, marks), /Unmatched/);
  }
  assert.throws(() => adapt(call, []), /Unmatched/);
  assert.throws(() => adapt(call, marks.slice(1)), /Unmatched/);
  assert.throws(() => adapt(call, marks.filter((_, i) => i !== 2)), /Incomplete/);
  marks[3].received = marks[3].at + 1001;
  assert.throws(() => adapt(call, marks), /Incomplete/);
});

test('the current screen isolates horizons and conflicting groups under deliberately contaminated histories', () => {
  const fixtures = integrity();
  assert.equal(fixtures.distinct.kept, 1);
  assert.equal(fixtures.conflict.omitted, 2);
  assert.equal(fixtures.duplicate.omitted, 19);
  for (const k of ['duplicate', 'mixed', 'conflict', 'unknown']) {
    assert.equal(fixtures[k].pooledWouldAdmitLast, true);
    assert.equal(fixtures[k].kept, 0);
  }
  for (const k of ['oneWinner', 'closeAtCall']) {
    assert.equal(fixtures[k].pooledWouldAdmitLast, false);
    assert.equal(fixtures[k].kept, 0);
  }
});

test('prefix attribution matches the actual production screen and refuses overlapping decisions', () => {
  const fixtures = Array.from({ length: 21 }, (_, i) => ({
    decision: 60_000 * (i + 1), close_at: 60_000 * (i + 1) + 19_000, net: i === 20 ? -100 : 5,
  }));
  const evidence = { kept: 1, perOpportunity: -100 / 21 };
  assert.equal(selected(fixtures, evidence)[0].net, -100);
  assert.throws(() => selected(fixtures, { ...evidence, kept: 0 }), /disagrees/);
  fixtures[19].close_at = fixtures[20].decision;
  assert.throws(() => selected(fixtures, evidence), /Overlapping/);
});
