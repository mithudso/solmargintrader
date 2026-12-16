import test from 'node:test';
import assert from 'node:assert/strict';
import { observe, run, vetoStudy } from './volatility_tests.mjs';

const pilot = run();
const fit = pilot.training;
const ticks = (n = 92) => Array.from({length: n}, (_, i) => ({
  a: 'ZEC', e: (1800000000+i)*1000, r: (1800000000+i)*1000 + 5, p: 100 + i/100,
}));

test('archived magnitude pilot pairs the same 88 settlements as the adaptive study', () => {
  const [s] = pilot.sessions;
  assert.equal(fit.seed.n, 85);
  assert.ok(s.first > fit.end);
  assert.equal(s.events.length, 89);
  assert.equal(s.settled, 88);
  assert.equal(s.pending, 1);
  assert.equal(s.events.at(-1).status, 'pending');
  assert.equal(s.events.at(-1).actual, undefined);
  assert.ok(Math.abs(s.directionMaeBp.adaptive - 7.974106835) < 1e-8);
  assert.equal(s.directionHits.adaptive, 40);
  assert.ok(s.directionMaeBp.adaptive < s.directionMaeBp.frozen);
  assert.equal(s.adaptiveGainBp, s.directionMaeBp.unchanged - s.directionMaeBp.adaptive);
  assert.ok(Math.abs(s.directionMaeBp.unchanged - 7.504651044) < 1e-8);
  assert.ok(Math.abs(s.magnitudeMaeBp.conditional - 4.73942412) < 1e-8);
  assert.ok(Math.abs(s.volatilityMaeBp.median - 2.10904892) < 1e-8);
  assert.deepEqual(pilot.blocks, [s.magnitudeMaeBp.median - s.magnitudeMaeBp.conditional]);
  assert.ok(s.paper.filtered.accepted > 0 && s.paper.filtered.accepted < s.paper.control.eligible);
  assert.equal(s.paper.filtered.accepted, s.paper.random.accepted);
});

test('the developing second and later labels cannot change an issued prediction', () => {
  const data = ticks(), baseline = observe(data, fit).events;
  const known = observe(data.slice(0,32), fit).events[0];
  assert.equal(known.status, 'pending');
  assert.equal(known.issuedMs, data[31].r);
  assert.equal(known.direction.adaptive, known.direction.frozen);
  data[31].p += 1;
  data[60].p -= 1;
  const [changed] = observe(data, fit).events;
  assert.deepEqual(changed.direction, known.direction);
  assert.deepEqual(changed.magnitude, known.magnitude);
  assert.notEqual(changed.actual, baseline[0].actual);
  assert.notEqual(changed.realized, baseline[0].realized);
  assert.notEqual(baseline[1].direction.adaptive, baseline[1].direction.frozen);
});

test('a silent gap or stale quote cancels the issued label and resets warmup', () => {
  for (const data of [ticks(100).filter((_,i) => i !== 40), ticks(41)]) {
    if (data.length === 41) data[40].r += 10000;
    const {events, seed} = observe(data, fit);
    assert.equal(events[0].status, 'canceled');
    assert.equal(events[0].actual, undefined);
    assert.equal(seed.n, fit.seed.n);
    if (data.length > 41) {
      assert.equal(events[1].status, 'pending');
      assert.equal(events[1].issuedMs, data[71].r);
    }
  }
});

test('refuses reused sessions and malformed input clocks or prices', () => {
  const archive = name => new URL('../json/scalp-1s-20261127/'+name+'.jsonl.gz', import.meta.url);
  assert.throws(() => run([archive('ticks-live')]), /overlap/);
  const test = archive('ticks-live-20261128');
  assert.throws(() => run([test,test]), /overlap/);
  assert.throws(() => observe(ticks().reverse(), fit), /unordered/);
  assert.throws(() => observe([{...ticks()[0],p:0}], fit), /Invalid/);
  assert.throws(() => observe([], fit), /Missing/);
});

test('a pending control entry counts against all eligible windows even at a gap', () => {
  const step = {price: 100, call: {ready:true, direction:'up', tier:'strong'}, signal:'up'};
  const tape = [{...step, nowMs:1, allow:true}, null, {...step, nowMs:4000, allow:false}];
  const result = vetoStudy(tape);
  assert.deepEqual(result, vetoStudy(tape));
  assert.equal(result.control.adverseNetPctPerWindow, -100);
  assert.equal(result.filtered.adverseNetPctPerWindow, -50);
  assert.equal(result.filtered.meanNetPctPerTrade, null);
  assert.equal(result.random.accepted, 1);
  assert.equal(result.random.adverseNetPctPerWindow, -50);
  assert.equal(vetoStudy([]).control.adverseNetPctPerWindow, null);
});
