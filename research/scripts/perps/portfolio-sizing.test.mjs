import test from 'node:test';
import assert from 'node:assert/strict';
import { MARKETS } from '../../../extension/src/perps/model.js';
import { makeBook, makeLeg, advanceBook, endBook } from '../../../extension/src/perps/portfolio-core.js';
import { metrics } from './portfolio-study.mjs';
import { STUDY } from '../../../extension/src/perps/portfolio-study.js';
import { SIZING } from '../../../extension/src/perps/portfolio-sizing.js';
import { nextSize, simulate, tails, summaryModule, rotationCheck } from './portfolio-sizing.mjs';

const fixed = { factor: 1, cap: 1 };
const double = { factor: 2, cap: 8 };
const row = { symbol: 'ZEC', rule: 'sma-600-flip' };
const terms = { ...MARKETS.ZEC, baseBps: 3.5, carryBps: 0.1, maintenanceBps: 100,
  liquidationBps: 75, firstTierCap: 10000, maxQty: 25, minOrder: 5, maxOrder: 10000, stepSize: 0.001 };
function tick(i, open, side, market = terms) {
  const time = 1800000000 + 600 * i;
  return { ZEC: { bar: { time, open, close: open, high: open, low: open },
    at: time, reference: open, executable: true, long: market, short: market,
    values: { 600: { boundary: time, sma: side } } } };
}

test('loss ladders reset after the ceiling or a nonloss', () => {
  function ladder(policy) {
    let m = 1;
    return [-1,-1,-1,-1,-1,-1,0,-1,2].map(pnl => (m = nextSize(m, pnl, policy)));
  }
  assert.deepEqual(ladder(double), [2,4,8,1,2,4,1,2,1]);
  assert.deepEqual(ladder({ ...double, cap: 2 }), [2,1,2,1,2,1,1,2,1]);
  assert.deepEqual(ladder({ factor: 1.5, cap: 8 }), [1.5,2.25,3.375,5.0625,7.59375,1,1,1.5,1]);
});

test('fixed sizing reproduces the default engine and a reversal uses the just-closed net loss', () => {
  const events = [tick(0,100,1),tick(1,100,-1),tick(2,95,1)];
  const leg = makeLeg(row.symbol, row.rule, false);
  const book = makeBook([leg]);
  for (const event of events) advanceBook(book, event);
  endBook(book, events.at(-1));
  const baseline = simulate(row, events, false, fixed);
  assert.deepEqual(baseline.result, metrics(book.recent, leg.dd, leg.pnl));
  assert.deepEqual(baseline.trades, book.recent);
  const run = simulate(row, events, false, double);
  assert.equal(run.mean, 1000 / 3);
  assert.ok(run.peakDeposit < 50 && run.peakDeposit > 49);
  assert.ok(run.turnover < 1000 && run.turnover > 999);
  assert.ok(run.trades[1].pnl > 1.9 * baseline.trades[1].pnl);
  assert.equal(run.trades[2].pnl, baseline.trades[2].pnl);
});

test('historical sizing cannot enter forward mode, combine accounts or bypass capital checks', () => {
  const make = () => makeLeg(row.symbol, row.rule, false);
  const options = { historicalSizing: { request: () => 2000, filled: () => assert.fail() } };
  const event = tick(0,100,1);
  assert.throws(() => advanceBook(makeBook([make()]),event,{ ...options, live: true }), /offline leg/);
  assert.throws(() => advanceBook(makeBook([make(),make()]),event,options), /offline leg/);
  const poor = make();
  poor.pnl = -2301;
  advanceBook(makeBook([poor]),event,options);
  assert.equal(poor.position,null);
  assert.equal(poor.status,'Insufficient paper equity');
  assert.throws(() => simulate(row,[event],false,{ ...fixed, base: 2001 }), /Invalid historical size/);
});

test('a lot refusal stops the replay and malformed terms still throw', () => {
  const refused = simulate(row,[tick(0,100,1,{ ...terms, maxQty: 2 }),tick(1,100,-1)],false,fixed);
  assert.equal(refused.refusal,'venue');
  assert.equal(refused.result.trades,0);
  assert.throws(() => simulate(row,[tick(0,100,1,{ ...terms, stepSize: 0 })],false,fixed), /valid position/);
});

test('5% marked drawdown blocks new Auto entries but the existing position can exit', () => {
  const events = [tick(0,100,1),tick(1,93,0),tick(2,101,-1),tick(3,99,1)];
  const policy = { ...fixed, base: 2000 };
  const auto = simulate(row, events, false, policy, true);
  assert.equal(auto.halted,true);
  assert.equal(auto.result.trades,1);
  assert.equal(auto.trades[0].reason,'signal');
  assert.ok(auto.result.net > 0);
  assert.ok(auto.result.dd > 125);
  assert.equal(simulate(row,events,false,policy).result.trades,3);
});

test('resampling uses size-specific trade returns and counts each path once', () => {
  const tapes = new Map([[1,[{ pnl: -1 }]], [2,[{ pnl: -3 }]]]);
  const result = tails(tapes, { factor: 2, cap: 2 }, 8);
  assert.deepEqual(result, { paths: 8, losses: 8, breaches: 8, refusals: 0,
    netP05: -200, median: -200, ddP95: 200 });
  assert.equal(tails(tapes,fixed,8).breaches,0);
});

test('shifted sizes preserve the count of doubles without moving returns between entries', () => {
  const tapes = new Map([[1, [-1, 4, 2].map(pnl => ({ pnl }))], [2, [-3, 7, 5].map(pnl => ({ pnl }))]]);
  // Sizes [1,2,1] net 8. One of the two alternatives ties.
  assert.deepEqual(rotationCheck(tapes, { factor: 2, cap: 2 }), { observed: 8, shifted: 2, atLeast: 1 });
  assert.deepEqual(rotationCheck(tapes, fixed), { observed: 5, shifted: 2, atLeast: 2 });
});

test('compact results include each profile, preserve fixed performance and distinguish the Auto halt', () => {
  const id = r => r.symbol + '/' + r.rule;
  assert.deepEqual(Object.keys(SIZING), STUDY.rows.map(id).sort());
  for (const r of STUDY.rows) {
    const entry = SIZING[id(r)];
    assert.deepEqual(Object.keys(entry),['fixed','double2','step15','double8']);
    assert.equal(entry.fixed.net,Number(r.test.net.toFixed(2)));
    assert.equal(entry.fixed.stress,Number(r.stress.net.toFixed(2)));
    assert.equal(entry.fixed.mean,250);
    assert.equal(entry.fixed.matched,entry.fixed.net);
    for (const value of Object.values(entry)) {
      assert.equal(typeof value.halted,'boolean');
      assert.equal(typeof value.stressHalted,'boolean');
      if (!value.halted) assert.equal(value.auto,value.net);
      if (!value.stressHalted) assert.equal(value.stressAuto,value.stress);
    }
  }
  const ema = SIZING['ZEC/pullback-900-guard'];
  assert.equal(ema.double8.net,113.68);
  assert.equal(ema.double8.auto,-41.71);
  assert.equal(ema.double8.halted,true);
  assert.equal(ema.double2.matched,27.69);
  assert.equal(ema.double2.stressMatched,39.83);
});

test('summary output is stable under row reordering and rejects missing profiles', () => {
  const rows = STUDY.rows.flatMap(({ symbol, rule, test, stress }) =>
    [['test',test],['stress',stress]].map(([window, result]) => {
      const sample = { ...result, meanTarget: 250, halted: false, autoNet: result.net };
      return { symbol, rule, window, fixed: sample, double2: sample, step15: sample, double8: sample };
    }));
  const report = { original: STUDY.sha256, next: 'a'.repeat(64), rows };
  const before = summaryModule(report);
  rows.reverse();
  assert.equal(summaryModule(report),before);
  rows.pop();
  assert.throws(() => summaryModule(report),/Incomplete test profiles/);
});
