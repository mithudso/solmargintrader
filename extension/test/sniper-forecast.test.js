// Offline, arrival-order replay. Never seeds the browser's model.
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { SecondBars } from '../src/1000x/scalp-indicators.js';
import { SniperForecast } from '../src/1000x/sniper-forecast.js';
import { quoteFresh } from '../src/1000x/exit-guard.js';

import test from 'node:test';
import assert from 'node:assert/strict';

function advance(model, start, end) {
  for (let time = start; time <= end; time++) model.observe({ time, close: 100 + time / 100 });
}

test('forecast is frozen until maturity, scored before learning and isolated on reload', () => {
  const m = new SniperForecast('ZEC');
  advance(m, 1, 31);
  const first = structuredClone(m.pending);
  assert.equal(first.due, 61);
  assert.equal(first.price, 100.31);
  advance(m, 32, 60);
  assert.deepEqual(m.pending, first);
  assert.equal(m.state.n, 0);
  const saved = m.observe({ time: 61, close: 100.61 });
  assert.equal(saved.n, 1);
  assert.equal(saved.mae, saved.flat);
  assert.ok(m.pending.price > 100.61);
  const prediction = m.pending.price;
  advance(m, 61, 91);
  assert.equal(m.state.n, 2);
  assert.ok(Math.abs(2*m.state.mae - saved.mae - 1e4*Math.abs(100.91 - prediction)/100.61) < 1e-8);
  const resumed = new SniperForecast('ZEC', JSON.parse(JSON.stringify(saved)));
  advance(resumed, 1, 61);
  assert.deepEqual(resumed.state, saved);
  assert.equal(resumed.pending, null);
  assert.equal(new SniperForecast('BTC', saved).state.n, 0);
  assert.equal(new SniperForecast('ZEC', { ...saved, w: [1, 2, 3, NaN] }).state.n, 0);
});

test('gaps, synthetic closes and malformed observations cancel outstanding labels', () => {
  for (const bad of [null, { time: 61, close: 120, filled: true }, { time: 61, close: NaN }, { time: 62, close: 101 }]) {
    const m = new SniperForecast('ZEC');
    advance(m, 1, 60);
    assert.match(m.describe(60000), /due in 2s/);
    assert.doesNotMatch(m.describe(62000), /due in/);
    m.observe(bad);
    assert.equal(m.pending, null);
    assert.equal(m.state.n, 0);
  }
});

test('arrival-order ZEC oracle replay compares identical settled windows', t => {
  const model = new SniperForecast('ZEC');
  let last = 0;
  for (const name of ['ticks-live', 'ticks-live-20261128']) {
    const url = new URL('../../research/json/scalp-1s-20261127/' + name + '.jsonl.gz', import.meta.url);
    const bars = new SecondBars();
    model.interrupt();
    const before = model.state.n;
    for (const line of gunzipSync(readFileSync(url)).toString().trim().split('\n')) {
      const { a, e, p, r } = JSON.parse(line);
      if (a !== 'ZEC' || e <= last) continue;
      last = e;
      const quote = { price: p, exchangeMs: e, receivedMs: r };
      bars.push(quote);
      const bar = bars.bars.at(-1);
      model.observe(quoteFresh(quote, r) && bar?.time === Math.floor(e / 1000) - 1 ? bar : null);
    }
    t.diagnostic(name + ' new labels ' + (model.state.n - before) + ' cumulative ' + JSON.stringify(model.state));
  }
  assert.equal(model.state.n, 173);
  assert.ok(Number.isFinite(model.state.mae) && model.state.flat > 0);
});
