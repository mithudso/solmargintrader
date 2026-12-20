import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { gzipSync } from 'node:zlib';
import { predict } from '../../extension/src/1000x/profit-policy.js';
import { ProfitScores, run } from './profit_scores.mjs';

const names = ['policy', 'edge', 'distance', 'choice', 'adaptive', 'exhaustion', 'cross', 'regime',
  'retention', 'noCross', 'noRegime', 'noExhaustion', 'noRetention'];
const prediction = leverage => ({ leverage, win: 0.75, bust: 0.125, net: 20, stress: 10 });
function event(receivedAt, action = 'follow', leverage = 1000, symbol = 'SOL') {
  const arm = action === 'cash' ? 'cash' : action + leverage;
  const actual = { remainingBp: 8, remainingSec: 4 };
  const byKey = {};
  for (const side of ['follow', 'fade']) {
    for (let multiple = 500; multiple <= 1000; multiple += 100) {
      const key = side + multiple;
      byKey[key] = { win: 0.5, bust: 0.25, net: 2, stress: -2 };
      actual[key] = {
        net: 10, stress: 5, bust: 0, stressBust: 0, endMs: receivedAt + 22_000, stressEndMs: receivedAt + 27_000,
      };
    }
  }
  return {
    receivedAt, symbol, trigger: 'turn',
    decisions: Object.fromEntries(names.map(k => [k, arm])),
    forecast: { action, leverage: action === 'cash' ? null : leverage, at: receivedAt, direction: 'up',
      regime: 'trend', cross: 'mixed', exhausted: false, remainingBp: 7, remainingSec: 2,
      follow: prediction(action === 'follow' ? leverage : 500), fade: prediction(action === 'fade' ? leverage : 600) },
    baseline: { byKey, remainingBp: 11, remainingSec: 10 },
    actual,
  };
}
function scored(...events) {
  const scores = new ProfitScores();
  for (const e of events) scores.add(e);
  return scores.report().groups;
}

test('books lock through the final receipt and remain independent by scenario, asset and rule', () => {
  const entry = event(0);
  entry.decisions.choice = 'cash';
  const groups = scored(entry, event(0, 'follow', 500, 'ETH'), event(22_000), event(22_001));
  const { book, stressBook, events } = groups.SOL.policies.policy;
  assert.equal(book.n, 2);
  assert.equal(stressBook.n, 1);
  assert.equal(events.n, 3);
  assert.equal(groups.SOL.policies.choice.book.n, 1);
  assert.equal(groups.ALL.policies.policy.book.n, 3);
  assert.equal(groups.ALL.policies.policy.book.perSignal, 7.5);
  assert.equal(groups.ALL.policies.policy.stressBook.perSignal, 2.5);
  assert.equal(groups.ALL.policies.cash.book.mean, null);
  assert.equal(groups.ALL.policies.cash.book.perSignal, 0);
  assert.equal(groups.BTC.policies.cash.book.perSignal, null);
  assert.equal(groups.BTC.forecast.follow.net.mae, null);
  assert.equal(groups.ALL.hours[0].matched, 4);
});

test('the first incomplete entry reserves 45 seconds and remains unpriced even if later events win', () => {
  const unresolved = event(10);
  unresolved.actual = null;
  const g = scored(unresolved, event(20), event(45_010), event(45_011)).ALL;
  const { book, events } = g.policies.policy;
  assert.equal(book.n, 1);
  assert.equal(book.missing, 1);
  assert.equal(book.busy, 2);
  assert.equal(book.perSignal, null);
  assert.equal(book.perMatched, 10 / 3);
  assert.equal(events.n, 3);
  assert.equal(g.policies.cash.book.perSignal, 0);
  assert.equal(g.forecast.remainingBp.n, 3);
  assert.equal(g.incomplete, 1);
});

test('forecast quality uses the identical 500x or 600x outcome for both predictions, even on a pass', () => {
  const pass = event(0, 'cash');
  pass.actual.follow500.net = 17;
  pass.baseline.byKey.follow500.net = -5;
  Object.assign(pass.actual.fade600, { net: -100, bust: 1 });
  const f = scored(pass).ALL.forecast;
  assert.equal(f.follow.net.mae, 3);
  assert.equal(f.follow.net.baselineMae, 22);
  assert.equal(f.fade.win.brier, 0.75 ** 2);
  assert.equal(f.fade.bust.brier, 0.875 ** 2);
  assert.equal(f.fade.bust.baselineBrier, 0.75 ** 2);
  assert.equal(f.remainingBp.mae, 1);
  assert.equal(f.remainingSec.baselineMae, 6);
  assert.equal(f.follow.stress.mae, 5);
});

test('the frozen production predictor and all fixed controls share one eligible event stream', () => {
  const row = event(1_000);
  const signal = { ...row.forecast, trigger: row.trigger, symbol: row.symbol };
  const model = { schema: 1, endMs: 500, cells: {
    SOL: [200, 7, 2, ...Array(12).fill([0.7, 0.05, 12, 10, 0.04]).flat()],
  } };
  const scores = scored({ ...row, ...predict(signal, model, true) }).ALL;
  assert.equal(Object.keys(scores.policies).length, 26);
  assert.equal(scores.policies.policy.book.n, 1);
  assert.equal(scores.forecast.follow.net.mae, 2);
  assert.equal(scores.policies.fade800.book.n, 1);
  assert.equal(scores.policies.noRetention.book.n, 1);
});

test('large-win capture requires taking the same side and earning at least 100 percent', () => {
  const cases = [event(0), event(10), event(50_000, 'cash'), event(100_000, 'follow', 500),
    event(150_000, 'fade', 1000)];
  for (const row of cases) row.actual.follow1000.net = 100;
  cases[4].actual.fade1000.net = 101;
  const policy = scored(...cases).ALL.policies.policy;
  assert.equal(policy.book.winners, 5);
  assert.equal(policy.book.captured, 1);
  assert.equal(policy.book.missed, 4);
  assert.equal(policy.book.participated, 2 / 5);
  assert.equal(policy.book.retained, 1 / 5);
  assert.equal(policy.events.retained, 2 / 5);
  assert.equal(policy.stressBook.retained, null);
});

test('paired skip controls preserve exact action mix separately by asset and UTC hour', () => {
  const a = event(0, 'fade', 500), b = event(1, 'cash'), c = event(3_600_000), d = event(0, 'cash', 500, 'BTC');
  a.actual.fade500.net = 50;
  b.actual.fade500.net = -30;
  b.actual.follow1000.net = 90;
  d.actual.fade500.net = 800;
  a.decisions.noCross = 'cash';
  c.trigger = 'refresh';
  c.forecast.cross = 'agree';
  const g = scored(a, b, c, d).ALL;
  const p = g.policies.policy.paired;
  assert.equal(p.n, 4);
  assert.equal(p.randomPerEntry, ((50 - 30) / 2 + 10) / 2);
  assert.equal(p.randomFollowPerEntry, ((10 + 90) / 2 + 10) / 2);
  assert.equal(p.vsRandomPerEntry, 20);
  assert.equal(p.vsRandomPerMatched, 10);
  assert.equal(p.vsFollow1000, (60 - 120) / 4);
  assert.equal(p.vsCash, 15);
  assert.deepEqual(p.hours, { n: 2, traded: 2, beatCash: 2, beatRandom: 1, beatFollow: 0 });
  assert.deepEqual(g.policies.policy.book.actions, { fade500: 1, follow1000: 1 });
  assert.equal(g.policies.cash.paired.randomPerEntry, null);
  assert.equal(g.cohorts.cross.mixed.noCross.n, 0);
  assert.equal(g.cohorts.trigger.refresh.policy.n, 1);
  assert.equal(g.hours.length, 2);
});

test('tails include every bust and removing the two largest outcomes keeps the original decisions', () => {
  const rows = Array.from({ length: 21 }, (_, i) => event(i * 60_000));
  Object.assign(rows[0].actual.follow1000, { net: -100, bust: 1 });
  rows[2].actual.follow1000.net = 300;
  rows[3].actual.follow1000.net = 101;
  const b = scored(...rows).ALL.policies.follow1000.book;
  assert.equal(b.worst, -100);
  assert.equal(b.worst5, -45);
  assert.equal(b.bustRate, 1 / 21);
  assert.equal(b.withoutTwo, 80 / 19);
});

test('reject malformed decisions, clocks, mismatched outcomes and non-finite forecasts', () => {
  for (const edit of [
    x => { x.receivedAt = 20; },
    x => { x.symbol = 'INVALID'; },
    x => { x.forecast.remainingSec = 31; },
    x => { x.baseline.byKey.fade700.bust = -1; },
    x => { x.decisions.edge = 'fade1100'; },
    x => { x.decisions.policy = 'cash'; },
    x => { x.forecast.follow.leverage = 800; },
    x => { x.actual.fade700 = null; },
    x => { x.forecast.follow.win = NaN; },
    x => { x.actual.follow500.endMs = 1999; },
    x => { x.actual.follow500.stressEndMs = 45001; },
    x => { x.actual.follow500.stressBust = 1; },
  ]) {
    const row = event(0);
    edit(row);
    assert.throws(() => new ProfitScores().add(row));
  }
  const group = new ProfitScores();
  group.add(event(45));
  assert.throws(() => group.add(event(45)), /unordered/);
  assert.throws(() => group.add(event(44)), /unordered/);
});

test('gzip evaluation is reproducible, private, exclusive and rejects a malformed tail before publication', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'profit-score-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const input = join(dir, 'events.gz'), output = join(dir, 'result.json');
  const raw = JSON.stringify(event(0));
  writeFileSync(input, gzipSync(raw));
  await assert.rejects(run(input, output), /Unterminated/);
  assert.equal(existsSync(output), false);
  writeFileSync(input, gzipSync(raw + '\n'));
  const { rowsSha256 } = await run(input, output);
  assert.equal(rowsSha256, createHash('sha256').update(raw + '\n').digest('hex'));
  assert.equal(statSync(output).mode & 0o777, 0o600);
  assert.equal(JSON.parse(readFileSync(output)).groups.ALL.signals, 1);
  await assert.rejects(run(input, output), { code: 'EEXIST' });
});
