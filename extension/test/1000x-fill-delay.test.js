import test from 'node:test';
import assert from 'node:assert/strict';

import { TickTape, measureFill, fillSummary, cleanFills, FILLS_KEPT, TAPE_MS } from '../src/1000x/fill-delay.js';

const T = 1_800_000_000_000;

test('a press is measured against the block time and the first tick at its fill price', () => {
  const tape = new TickTape();
  // The logged press of 2026-11-29: the fill price first published 0.73 s after the press, then held for seconds.
  for (const [s, p] of [[-0.67, 70.20071252], [0.33, 70.20071252], [0.73, 70.201896], [1.33, 70.201896], [2.33, 70.201896]]) tape.push(T + s * 1000, p);
  const m = measureFill({ pressedMs: T, openedMs: T + 2000, entry: 70.201896, tape });
  assert.deepEqual(m, { pressedMs: T, blockS: 2.5, firstS: 0.7 }, 'the block second counted at its middle');
  assert.equal(measureFill({ pressedMs: T, openedMs: T + 1000, entry: 70.3, tape }).firstS, null, 'a price never published');
  assert.equal(measureFill({ pressedMs: NaN, openedMs: T, entry: 1, tape }), null);
});

test('the tape keeps three minutes, in order', () => {
  const tape = new TickTape();
  tape.push(T, 1); tape.push(T, 2); tape.push(T - 5, 3);
  assert.equal(tape.size, 1, 'a tick no newer than the last is ignored');
  tape.push(T + TAPE_MS + 1, 4);
  assert.equal(tape.size, 1, 'older than three minutes is dropped');
  assert.equal(tape.firstAt(1, T), null);
});

test('the summary gives the median press-to-block delay as the paper open delay', () => {
  assert.equal(fillSummary([]), null);
  const fills = [1.8, 2.2, 2.4, 5.1, 1.9].map((blockS, i) => ({ pressedMs: T + i, blockS, firstS: blockS - 0.5 }));
  assert.deepEqual(fillSummary(fills), { n: 5, medianBlockS: 2.2, minBlockS: 1.8, maxBlockS: 5.1, medianFirstS: 1.7, openDelayS: 2 });
  assert.equal(cleanFills([...Array(80)].map((_, i) => ({ pressedMs: i, blockS: 2, firstS: null }))).length, FILLS_KEPT);
  assert.equal(cleanFills([{ pressedMs: 1, blockS: 500, firstS: null }, null, { pressedMs: 1, blockS: 'x' }]).length, 0, 'nonsense is dropped');
});
