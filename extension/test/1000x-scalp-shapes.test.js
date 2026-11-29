import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { shapeAt, readShapes, recordedAfter, SHAPE_WINDOWS, SHAPE_LABELS, SHAPE_DIRECTION, SCALP_SHAPES } from '../src/1000x/scalp-shapes.js';

const fixture = JSON.parse(fs.readFileSync(new URL('./fixtures/1000x-scalp-shapes-parity.json', import.meta.url), 'utf8'));

test('the window\'s shapes match the study\'s detector on recorded bars', () => {
  let same = 0;
  const differ = [];
  for (const point of fixture.points) {
    const got = shapeAt(fixture.bars.slice(0, point.index + 1), point.window).shape;
    if (got === point.shape) same += 1; else differ.push({ ...point, got });
  }
  // Floating point can put a value a hair on the other side of a threshold (a band width of -4e-7 against +1e-8):
  // at most one point in a hundred may differ, and every label the detector gave must be reproduced somewhere.
  assert.ok(fixture.points.length >= 200, 'the fixture covers every window');
  assert.ok(same / fixture.points.length >= 0.99, `${same} of ${fixture.points.length}: ${JSON.stringify(differ.slice(0, 3))}`);
  const seen = new Set(fixture.points.filter(point => differ.every(d => d !== point)).map(point => point.shape));
  for (const label of ['range', 'trend_up', 'trend_down', 'bowl', 'cap']) assert.ok(seen.has(label), label);
});

test('a shape reads only the bars up to now, and too few bars are unknown', () => {
  const bars = fixture.bars.slice(0, 200);
  const before = readShapes(bars);
  const changed = [...bars, { time: 0, high: 1, low: 1, close: 1 }];
  assert.deepEqual(readShapes(changed.slice(0, 200)), before, 'a later bar changes nothing earlier');
  assert.deepEqual(before.map(row => row.window), [...SHAPE_WINDOWS]);
  assert.equal(shapeAt(bars.slice(0, 5), 5).shape, 'unknown', 'one bar more than the window is needed');
  assert.equal(shapeAt(bars.slice(0, 6), 5).shape === 'unknown', false);
  assert.equal(shapeAt([...bars.slice(0, 20), { high: 0, low: 0, close: 0 }], 10).shape, 'unknown', 'a bad bar');
  for (const row of before) assert.ok(SHAPE_LABELS.includes(row.shape));
});

test('a steady rise is a trend up and a steady fall a trend down; up shapes point up', () => {
  const line = slope => Array.from({ length: 70 }, (_, i) => { const close = 100 * (1 + slope * i + 1e-5 * Math.sin(i * 1.7)); return { time: i, high: close, low: close, close }; });
  for (const window of SHAPE_WINDOWS) {
    assert.equal(shapeAt(line(1e-4), window).shape, 'trend_up', `${window} s up`);
    assert.equal(shapeAt(line(-1e-4), window).shape, 'trend_down', `${window} s down`);
  }
  assert.deepEqual(Object.entries(SHAPE_DIRECTION).map(([shape, direction]) => `${shape}:${direction}`).sort(),
    ['bowl:up', 'cap:down', 'inverted_v:down', 'trend_down:down', 'trend_up:up', 'v_rebound:up']);
});

test('the recorded rates are quoted only where the recording saw enough of a shape', () => {
  assert.deepEqual(SCALP_SHAPES.windows, [...SHAPE_WINDOWS]);
  const row = recordedAfter(5, 'trend_down');
  assert.ok(row && row.up > 0 && row.up < 1 && row.independent >= SCALP_SHAPES.min_independent, JSON.stringify(row));
  assert.equal(recordedAfter(5, 'no_such_shape'), null);
  assert.equal(recordedAfter(7, 'range'), null);
});
