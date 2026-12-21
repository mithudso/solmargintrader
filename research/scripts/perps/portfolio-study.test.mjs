import assert from 'node:assert/strict';
import test from 'node:test';
import { select } from './portfolio-study.mjs';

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
