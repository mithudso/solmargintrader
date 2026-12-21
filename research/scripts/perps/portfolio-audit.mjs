/** Offline checks against the original five-market capture. Never refits a rule. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { validatePortfolio } from './portfolio-capture.mjs';
import { prepare } from './portfolio-study.mjs';
import { STUDY } from '../../../extension/src/perps/portfolio-study.js';
import { closedIndicators, RULES, STEPS, SYMBOLS } from '../../../extension/src/perps/portfolio-signals.js';
import { liveSignal } from '../../../extension/src/perps/live-strategy.js';

const median = values => {
  const sorted = values.toSorted((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return (sorted[mid] + sorted[sorted.length - 1 - mid]) / 2;
};

// Hold coin, strategy, interval and window fixed. Keep losses, ties and
// failed validation rows. These are correlated pairs, not independent trials.
export function compareExits(rows) {
  const pairs = new Map();
  for (const { symbol, rule, test, stress } of rows) {
    const match = /^([a-z]+)-(600|900)-(guard|flip)$/.exec(rule);
    assert.ok(match, 'Unknown exit comparison');
    assert.ok([test.net, test.dd, stress.net, stress.dd].every(Number.isFinite));
    const [, kind, step, variant] = match;
    const id = [symbol, kind, step].join('/');
    if (!pairs.has(id)) pairs.set(id, {});
    assert.ok(!pairs.get(id)[variant], 'Duplicate profile ' + id);
    pairs.get(id)[variant] = { test, stress };
  }
  const sample = [...pairs.values()];
  assert.ok(sample.length && sample.every(p => p.guard && p.flip), 'Missing counterpart');
  const diff = (p, cost, metric) => p.guard[cost][metric] - p.flip[cost][metric];
  const both = condition => sample.filter(p => ['test', 'stress'].every(cost => condition(p, cost))).length;
  return {
    pairs: sample.length,
    higherNet: both((p, cost) => diff(p, cost, 'net') > 0),
    smallerDrawdown: both((p, cost) => diff(p, cost, 'dd') < 0),
    improvedBoth: both((p, cost) => diff(p, cost, 'net') > 0 && diff(p, cost, 'dd') < 0),
    positiveGuard: both((p, cost) => p.guard[cost].net > 0),
    positiveFlip: both((p, cost) => p.flip[cost].net > 0),
    medianNetDelta: median(sample.map(p => diff(p, 'test', 'net'))),
    medianStressDelta: median(sample.map(p => diff(p, 'stress', 'net'))),
  };
}

// Reference side at the open of a minute. Record each side once per
// interval without using the live cursor, cached indicators or spent mask.
function referenceSide(seen, rule, values, bar) {
  const value = values[rule.kind];
  const side = typeof value === 'number' ? (bar.time === values.boundary ? value : 0)
    : value.upper <= value.lower ? 0 : bar.open >= value.upper ? 1 : bar.open <= value.lower ? -1 : 0;
  if (!side || seen.get(side) === values.boundary) return 0;
  seen.set(side, values.boundary);
  return side;
}

export function auditSignals(capture) {
  validatePortfolio(capture);
  const feeds = prepare(capture);
  let checked = 0, triggered = 0, frames = 0, empty = 0;
  for (const symbol of SYMBOLS) {
    const { minutes } = capture.markets[symbol];
    const cache = {};
    const checks = RULES.map(rule => ({ rule, cursor: { time: 0 }, seen: new Map() }));
    for (let time = STUDY.split; time < STUDY.end; time += 60) {
      const { bar, values, executable } = feeds[symbol](time, false, STUDY.split);
      if (!executable) { empty++; continue; }
      for (const step of STEPS) {
        const end = Math.floor(time / step) * step;
        if (cache[step]?.boundary === end) continue;
        const stop = (end - capture.start) / 60;
        // No future minutes, current partial bar or current minute are supplied.
        const prefix = minutes.slice(stop - 32 * step / 60, stop);
        cache[step] = closedIndicators(prefix, time, step);
        assert.ok(cache[step], 'Incomplete frame');
        assert.deepEqual(cache[step], values[step], symbol + ' frame mismatch at ' + time);
        frames++;
      }
      for (const { rule, cursor, seen } of checks) {
        const expected = referenceSide(seen, rule, values[rule.step], bar);
        const signal = liveSignal(cursor, rule, { time, price: bar.open }, cache[rule.step], time * 1000);
        // Compare raw triggers only. Recovery, risk and wallet state separately
        // determine whether an observed trigger is eligible for execution.
        if (expected !== signal.direction) assert.fail([symbol, rule.id, time, expected, signal.direction].join(' '));
        checked++;
        if (expected) triggered++;
      }
    }
  }
  return { frames, checked, triggered, empty };
}

async function main() {
  const { values } = parseArgs({ options: { capture: { type: 'string' } } });
  if (!values.capture) throw new Error('Use --capture FILE for the original offline capture.');
  const bytes = await readFile(values.capture);
  assert.equal(createHash('sha256').update(bytes).digest('hex'), STUDY.sha256);
  console.log(auditSignals(JSON.parse(bytes)));
  for (const symbol of [...SYMBOLS, 'All']) {
    const result = compareExits(STUDY.rows.filter(r => symbol === 'All' || symbol === r.symbol));
    assert.equal(result.pairs, (symbol === 'All' ? SYMBOLS.length : 1) * RULES.length / 2);
    console.log(symbol, JSON.stringify(result));
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
