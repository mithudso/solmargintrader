import assert from 'node:assert/strict';
import test from 'node:test';
import { select } from './portfolio-study.mjs';
import { compareExits } from './portfolio-audit.mjs';

test('exit comparisons match by coin and interval, keep ties and require both cost cases', () => {
  const result = (symbol, variant, net, stress, dd) => ({
    symbol, rule: 'volty-600-' + variant, test: { net, dd }, stress: { net: stress, dd },
  });
  const rows = [result('ETH', 'guard', 4, -1, 2), result('BTC', 'flip', -1, -2, 4),
    result('BTC', 'guard', 1, 2, 1), result('ETH', 'flip', 4, 3, 2)];
  assert.deepEqual(compareExits(rows), { pairs: 2, higherNet: 1, smallerDrawdown: 1, improvedBoth: 1,
    positiveGuard: 1, positiveFlip: 1, medianNetDelta: 1, medianStressDelta: 0 });
  assert.throws(() => compareExits(rows.slice(1)), /Missing counterpart/);
  assert.throws(() => compareExits([...rows, rows[0]]), /Duplicate/);
  assert.throws(() => compareExits([{ ...rows[0], rule: 'volty-900-guard' }, ...rows.slice(1)]), /Missing/);
});

const outcome = (trim = 1, dd = 25) => ({ trim, dd, net: trim + 12, trades: 12, liqs: 0 });
const row = (index, symbol, trim = 1, dd = 25) => ({
  index, symbol, validation: outcome(trim,dd), validationStress: outcome(trim,dd),
});

test('selection uses only validation and excludes single-winner, sparse and liquidated results', () => {
  const sample = [row(0,'BTC',6), row(1,'BTC',9), row(2,'BTC',110), row(3,'SOL',90),
    row(4,'SOL',55), row(5,'ETH',1), row(6,'ETH',50,2500)];
  sample[2].validation.liqs = 1;
  sample[3].validationStress.trades = 9;
  sample[4].validationStress.trim = 0;
  const rank = rows => select(rows).filter(r => r.auto).map(r => r.index);
  assert.deepEqual(rank(sample), [1,5]);
  const changed = sample.map(r => ({...r, test:outcome(r.index * 1000), stress:outcome(1000-r.index)}));
  assert.deepEqual(rank(changed),rank(sample));
  assert.equal(select(sample).filter(r => r.bot).length,6);
});

test('losses cannot improve their score via extra drawdown or very sparse data', () => {
  const sample = [row(0,'BTC',-10,200),row(1,'BTC',-10,30),row(2,'BTC',-1,25)];
  sample[2].validation.trades=2;
  const ranking = select(sample);
  assert.ok(ranking.every(r => !r.eligible && !r.auto));
  assert.ok(ranking.findIndex(r => r.index === 1) < ranking.findIndex(r => r.index === 0));
});
