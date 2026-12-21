/** Matched offline experiment. Never changes the frozen ranking or forward account. */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { validatePortfolio } from './portfolio-capture.mjs';
import { prepare, metrics } from './portfolio-study.mjs';
import { STUDY } from '../../../extension/src/perps/portfolio-study.js';
import { SYMBOLS } from '../../../extension/src/perps/portfolio-signals.js';
import { advanceBook, endBook, makeBook, makeLeg, NOTIONAL, CAPITAL } from '../../../extension/src/perps/portfolio-core.js';

const round = value => Number(value.toFixed(6));
const policies = {
  fixed: { factor: 1, cap: 1 }, double2: { factor: 2, cap: 2 },
  step15: { factor: 1.5, cap: 8 }, double8: { factor: 2, cap: 8 },
};

export function nextSize(multiplier, pnl, { factor, cap }) {
  return pnl < 0 && multiplier * factor <= cap ? multiplier * factor : 1;
}

// Request size after any same-minute reversal has settled. The fixed comparator
// matches mean requested dollars. Report actual filled dollars after lot rounding.
export function simulate(row, events, stress, policy, auto = false) {
  const leg = makeLeg(row.symbol, row.rule, auto);
  const book = makeBook([leg]);
  const base = policy.base ?? NOTIONAL;
  let multiplier = 1, target = 0, turnover = 0, peakDeposit = 0, refusal = null;
  const historicalSizing = {
    request(last) {
      multiplier = nextSize(multiplier, last?.pnl, policy);
      return base * multiplier;
    },
    filled(size) {
      target += base * multiplier;
      turnover += size;
      peakDeposit = Math.max(peakDeposit, size / 10);
    },
  };
  const options = { stress, historicalSizing };
  for (const tick of events) {
    try {
      advanceBook(book, tick, options);
    } catch (error) {
      if (!/^Size must fit |^Liquidation crosses /.test(error.message)) throw error;
      refusal = 'venue';
      break;
    }
    if (leg.status === 'Insufficient paper equity' || leg.status === 'New size refused') {
      refusal = leg.status;
      break;
    }
    if (book.halted && !leg.position) break;
  }
  endBook(book, events.at(-1));
  const result = metrics(book.recent, leg.dd, leg.pnl);
  const mean = leg.trades ? target / leg.trades : base;
  return { trades: book.recent, mean, result, halted: book.halted, refusal,
    turnover: round(turnover), peakDeposit: round(peakDeposit) };
}

function evaluate(row, events, stress, policy, expected) {
  const run = simulate(row, events, stress, policy);
  if (expected) assert.deepEqual(run.result, expected, row.symbol + ' ' + row.rule + ' fixed baseline changed');
  // Peak equity starts at CAPITAL and cannot fall. Below $125 drawdown a
  // 5% halt is impossible. Otherwise run the actual Auto exit-only path.
  const guarded = run.result.dd < 0.05 * CAPITAL ? run : simulate(row, events, stress, policy, true);
  return { ...run.result, meanTarget: round(run.mean), turnover: run.turnover, peakDeposit: run.peakDeposit,
    refusal: run.refusal, halted: guarded.halted, autoNet: guarded.result.net, autoTrades: guarded.result.trades,
    autoDD: guarded.result.dd, autoRefusal: guarded.refusal };
}

// Circular blocks share their starting indexes across policies. Use each
// size's own lot-rounded, fee-inclusive tape, never rescale realized P&L.
export function tails(tapes, policy, paths = 2000) {
  let seed = 20261220, losses = 0, breaches = 0, refusals = 0;
  const nets = [], drawdowns = [];
  for (let i = 0; i < paths; i++) {
    let net = 0, peak = 0, dd = 0, breach = false, size = 1, index = 0, stopped = false;
    for (let j = 0; j < 100; j++) {
      if (j % 5 === 0) {
        seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
        index = Math.floor(seed / 2 ** 32 * tapes.get(1).length);
      }
      if (stopped) continue;
      if (CAPITAL + net < size * NOTIONAL / 10) {
        stopped = true;
        refusals++;
        continue;
      }
      const tape = tapes.get(size);
      const pnl = tape[index++ % tape.length].pnl;
      net += pnl;
      peak = Math.max(peak, net);
      dd = Math.max(dd, peak - net);
      if (CAPITAL + net <= 0.95 * (CAPITAL + peak)) breach = true;
      size = nextSize(size, pnl, policy);
    }
    losses += Number(net < 0);
    breaches += Number(breach);
    nets.push(net);
    drawdowns.push(dd);
  }
  const quantile = (values, p) => round(values.sort((a,b) => a - b)[Math.ceil(p * paths) - 1]);
  return { paths, losses, breaches, refusals, netP05: quantile(nets, 0.05),
    median: quantile(nets, 0.5), ddP95: quantile(drawdowns, 0.95) };
}

// Rotate the realized sizes against the same ordered trades. This placebo
// preserves the number and clustering of large bets. It is not tradable.
export function rotationCheck(tapes, policy) {
  let size = 1;
  const sizes = tapes.get(1).map((_, i) => {
    const used = size;
    size = nextSize(size, tapes.get(used)[i].pnl, policy);
    return used;
  });
  const outcomes = sizes.map((_, offset) => {
    let net = 0;
    for (let i = 0; i < sizes.length; i++) {
      const multiple = sizes[(i + offset) % sizes.length];
      if (net + CAPITAL < multiple * NOTIONAL / 10) throw new Error('Unfundable placebo');
      net += tapes.get(multiple)[i].pnl;
    }
    return round(net);
  });
  const [observed, ...others] = outcomes;
  return { observed, shifted: others.length, atLeast: others.filter(value => value >= observed).length };
}

function resample(row, events, stress) {
  const tapes = new Map();
  for (const size of [1, 2, 4, 8, 1.5, 2.25, 3.375, 5.0625, 7.59375]) {
    const run = simulate(row, events, stress, { ...policies.fixed, base: size * NOTIONAL });
    if (!run.trades.length || run.refusal) throw new Error('Incomplete sizing tape');
    tapes.set(size, run.trades);
    assert.deepEqual(run.trades.map(identity), tapes.get(1).map(identity), 'Size changed trade timing');
  }
  return Object.fromEntries(Object.entries(policies).map(([key, p]) => [key, { ...tails(tapes, p), rotation: rotationCheck(tapes, p) }]));
}

function identity({ openedAt, time, direction, reason }) {
  return [openedAt, time, direction, reason];
}

function compare(row, events, stress, window) {
  const result = { symbol: row.symbol, rule: row.rule, window };
  result.fixed = evaluate(row, events, stress, policies.fixed, row[window]);
  for (const [key, policy] of Object.entries(policies)) {
    if (key === 'fixed') continue;
    const scenario = evaluate(row, events, stress, policy);
    scenario.matched = evaluate(row, events, stress, { ...policies.fixed, base: scenario.meanTarget });
    result[key] = scenario;
  }
  if (['test', 'stress'].includes(window) && (row.auto ||
      (row.symbol === 'ZEC' && ['channel-600-flip', 'channel-900-flip'].includes(row.rule)))) {
    result.tail = resample(row, events, stress);
    for (const key of Object.keys(policies)) assert.equal(result.tail[key].rotation.observed, result[key].net);
  }
  return result;
}

function compact(base, stress) {
  const usd = n => {
    if (!Number.isFinite(n)) throw new Error('Invalid sizing result');
    return Number(n.toFixed(2));
  };
  return { net: usd(base.net), dd: usd(base.dd), trim: usd(base.trim), mean: usd(base.meanTarget),
    matched: usd((base.matched ?? base).net), halted: base.halted, auto: usd(base.autoNet),
    stress: usd(stress.net), stressHalted: stress.halted, stressAuto: usd(stress.autoNet),
    stressMatched: usd((stress.matched ?? stress).net) };
}

// Publish only the two later evaluations. Keep the underlying captures private.
export function summaryModule(report) {
  assert.equal(report.original, STUDY.sha256);
  assert.match(report.next, /^[0-9a-f]{64}$/);
  const key = r => r.symbol + '/' + r.rule;
  const profiles = STUDY.rows.map(key).sort();
  const collect = window => {
    const rows = report.rows.filter(r => r.window === window);
    assert.deepEqual(rows.map(key).sort(), profiles, 'Incomplete ' + window + ' profiles');
    return new Map(rows.map(r => [key(r), r]));
  };
  const normal = collect('test'), delayed = collect('stress');
  const lines = profiles.map(id => {
    const values = Object.fromEntries(Object.keys(policies).map(k =>
      [k, compact(normal.get(id)[k], delayed.get(id)[k])]));
    return '  ' + JSON.stringify(id) + ': ' + JSON.stringify(values);
  });
  return [
    '// node research/scripts/perps/portfolio-sizing.mjs --capture portfolio.json --next dec20.json --output sizing.json --summary extension/src/perps/portfolio-sizing.js',
    '// SHA-256 portfolio ' + report.original,
    '// SHA-256 dec20 ' + report.next,
    '// Nov 19 through Dec 19 UTC only. Isolated 10x paper accounts, USD after modeled costs.',
    'export const SIZING = {', lines.join(',\n'), '};', '',
  ].join('\n');
}

async function load(file) {
  const bytes = await readFile(file);
  const capture = JSON.parse(bytes);
  validatePortfolio(capture);
  return { capture, sha256: createHash('sha256').update(bytes).digest('hex') };
}

async function main() {
  const { values } = parseArgs({ options: { capture: { type: 'string' }, next: { type: 'string' },
    output: { type: 'string' }, summary: { type: 'string' }, check: { type: 'boolean' } } });
  if (!values.capture || !values.next || !values.output) throw new Error('Use --capture FILE --next FILE --output FILE [--summary FILE] [--check].');
  const original = await load(values.capture);
  const next = await load(values.next);
  assert.equal(original.sha256, STUDY.sha256);
  assert.equal(next.capture.start, STUDY.end - 8 * 3600);
  assert.equal(next.capture.end, STUDY.end + 86400);
  const windows = [
    ['validation', 'validationStress', STUDY.start, STUDY.split],
    ['test', 'stress', STUDY.split, STUDY.end],
    ['dec20', 'dec20Stress', STUDY.end, next.capture.end],
  ];
  const report = { version: 2, original: original.sha256, next: next.sha256, windows, policies,
    capital: CAPITAL, base: NOTIONAL, leverage: 10, stress: STUDY.stressNote,
    method: 'Each window starts flat. Reset on a nonloss or when the next multiplier exceeds the cap. Stop on first refusal. Matched constant targets use the observed mean request in hindsight. Auto runs isolated with a 5% marked drawdown halt.',
    rotationMethod: 'Shift the realized size path by all nonzero circular offsets without halting. Count nets at or above the unshifted net. Diagnostic only.',
    tailMethod: 'Later window only. Seed 20261220, 100 trades in circular blocks of five. Closed-trade drawdown and breach counts without halting, stopping only for insufficient cash. Descriptive resamples of the same history.',
    rows: [] };
  const feeds = prepare(original.capture), extra = prepare(next.capture);
  for (const symbol of [...SYMBOLS].reverse()) {
    for (const [normal, delayed, start, end] of windows) {
      const feed = (start === STUDY.end ? extra : feeds)[symbol];
      for (const stress of [false, true]) {
        const events = [];
        for (let t = start; t < end; t += 60) events.push({ [symbol]: feed(t, stress, start) });
        for (const row of STUDY.rows.filter(r => r.symbol === symbol)) {
          report.rows.push(compare(row, events, stress, stress ? delayed : normal));
        }
      }
    }
    console.log(symbol, 'complete', report.rows.length);
  }
  assert.equal(report.rows.length, STUDY.rows.length * windows.length * 2);
  const files = [[values.output, JSON.stringify(report, null, 2) + '\n', 0o600]];
  if (values.summary) files.push([values.summary, summaryModule(report), 0o644]);
  for (const [file, bytes, mode] of files) {
    if (values.check) {
      if (bytes !== await readFile(file, 'utf8')) throw new Error('Sizing output differs from replay ' + file);
    } else await writeFile(file, bytes, { mode, flag: 'wx' });
  }
  console.log('Fixed profiles reproduced', STUDY.rows.length * 4);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
