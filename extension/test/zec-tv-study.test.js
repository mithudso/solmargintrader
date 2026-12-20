import test from 'node:test';
import assert from 'node:assert/strict';
import { clears, runWindow, selectValidation } from '../../research/scripts/perps/lib/zec-tv-study.mjs';
import { TV_PRESETS } from '../src/perps/strategies.js';
import { ZEC_STUDY as study } from '../src/perps/zec-study.js';

const config = { leverage: 10, mode: 'taker', tp: 0, sl: 0 };
const market = {
  long: { ...study.terms.long, carryBps: 1 },
  short: { ...study.terms.short, carryBps: 1 },
};
function replay(bars, signals, changes = {}) {
  const minutes = bars.map((bar, i) => ({
    bar: { time: 3540 + i * 60, open: 100, low: 100, high: 100, close: 100, trades: 1, ...bar },
    market,
  }));
  const window = { bars: minutes, to: minutes.at(-1).bar.time + 60, closingMarket: market };
  const map = new Map(signals.map(([index, direction]) => [minutes[index].bar.time, { direction }]));
  return runWindow(window, { kind: 'sma' }, map, { ...config, ...changes });
}

test('ZEC comparison covers each strategy, leverage, bracket and execution case once', () => {
  assert.equal(study.split - study.from, 49 * 86400);
  assert.equal(study.end - study.split, 31 * 86400);
  const required = new Set();
  for (const { id } of TV_PRESETS) {
    for (const leverage of [10, 15, 20, 25, 50]) {
      for (const exit of ['0/0', '0.5/0.1', '0.5/0.3', '1.5/0.8']) {
        for (const mode of ['taker', 'maker', 'stress']) required.add([id, leverage, exit, mode].join());
      }
    }
  }
  for (const row of study.rows) {
    assert.ok(required.delete([row.id, row.leverage, row.tp + '/' + row.sl, row.mode].join()));
    for (const result of [row.validation, row.test]) {
      assert.ok(Object.values(result).every(Number.isFinite));
      assert.ok(result.trim <= result.net && result.liqs <= result.trades && result.wins <= result.trades);
    }
  }
  assert.equal(required.size, 0);
  assert.equal(study.rows.length, 300);
});

test('selection is validation-only, with cash allowed and lower leverage winning ties', () => {
  const row = { ...config, validation: { net: 3, trim: 1, trades: 10, refused: 0, liqs: 0, dd: 1 } };
  const better = { ...row, validation: { ...row.validation, net: 4 } };
  for (const fail of [{ trim: 0 }, { trades: 9 }, { refused: 1 }, { liqs: 1 }]) {
    assert.equal(selectValidation([{ ...row, validation: { ...row.validation, ...fail } }]), null);
  }
  assert.equal(selectValidation([{ ...better, mode: 'maker' }, { ...row, leverage: 15 }, row]), 2);
  assert.equal(selectValidation([{ ...row, test: { net: 30 } }, { ...better, test: { net: -100 } }]), 1);
  assert.equal(selectValidation(study.rows.map(({ test, qualified, ...rest }) => rest)), study.selected);
});

test('frozen replay separates the original pick from the hindsight and 50× results', () => {
  const pick = study.rows[study.selected];
  assert.equal(pick.id, 'zec-channel-15m');
  assert.equal(pick.test.trim, -2.701871);
  assert.ok(!pick.qualified);
  const candidates = study.rows.filter(r => r.qualified);
  assert.equal(candidates.length, 1);
  const [candidate] = candidates;
  assert.equal(candidate.id, 'zec-channel-10m');
  assert.equal(candidate.leverage, 10);
  assert.equal(candidate.test.net, 20.129418);
  assert.equal(candidate.delayed.validation.trim, -1.679847);
  assert.equal(candidate.delayed.test.net, 14.330339);
  assert.equal(study.rows.filter(row => row.delayed).length, 4);
  const stress = study.rows.find(r => r.id === candidate.id && r.leverage === 10 && r.mode === 'stress' && !r.tp);
  assert.ok([candidate, stress].every(r => clears(r.validation) && clears(r.test)));
  assert.ok(study.rows.filter(r => r.leverage === 50).every(r => r.test.net < 0 && r.test.liqs > 0));
});

test('a resting order requires a next-minute retest, a full tick through and no gap or new decision', () => {
  const maker = { mode: 'maker' };
  for (const bar of [{ low: 99.98 }, { open: 99.97, low: 99.95 }, { trades: 0 }]) {
    const result = replay([{}, bar, { low: 99.9 }], [[0, 1]], maker);
    assert.equal(result.trades, 0);
    assert.equal(result.missed, 1);
  }
  assert.equal(replay([{}, { low: 99.97 }], [[0, 1], [1, 0]], maker).missed, 1);
  assert.equal(replay([{}], [[0, -1]], maker).missed, 1);
  for (const [side, bar] of [[1, { low: 99.97 }], [-1, { high: 100.03 }]]) {
    const result = replay([{}, bar], [[0, side]], maker);
    assert.equal(result.trades, 1);
    assert.equal(result.missed, 0);
    assert.equal(result.fundingUsd, 0);
    // 0.5 bp maker plus 3.5 bp taker on about $250, plus two network charges.
    assert.ok(Math.abs(result.feesUsd - 0.12) < 0.0001);
  }
});

test('empty minutes expire crosses but still charge signed hourly funding on held positions', () => {
  const bars = [{}, { trades: 0 }, {}];
  assert.equal(replay(bars, [[1, 1]]).trades, 0);
  for (const side of [-1, 1]) {
    const result = replay(bars, [[0, side], [1, -side]]);
    assert.equal(result.trades, 1);
    assert.ok(Math.abs(result.fundingUsd - side * 0.025) < 0.0001);
    assert.equal(result.net, replay([{}], [[0, side]]).net);
    assert.ok(replay(bars, [[0, side]], { mode: 'stress' }).net < result.net);
  }
  assert.throws(() => replay([{}, { trades: 0 }], [[0, 1]]), /tradable closing print/);
});
