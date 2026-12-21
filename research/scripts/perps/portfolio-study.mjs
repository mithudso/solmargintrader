/** Offline only. Freeze selection before scoring the later window. */
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { validatePortfolio } from './portfolio-capture.mjs';
import { aggregateMinutes } from '../../../extension/src/perps/strategies.js';
import { RULES, STEPS, SYMBOLS, indicators } from '../../../extension/src/perps/portfolio-signals.js';
import { advanceBook, makeBook, makeLeg, endBook, CAPITAL } from '../../../extension/src/perps/portfolio-core.js';

const START = Date.parse('2026-10-01T00:00:00Z') / 1000;
const SPLIT = Date.parse('2026-11-19T00:00:00Z') / 1000;
const END = Date.parse('2026-12-20T00:00:00Z') / 1000;
const round = n => Number(n.toFixed(6));
const hash = s => createHash('sha256').update(s).digest('hex');

export function metrics(trades, dd, net) {
  const sum = key => round(trades.reduce((n, t) => n + t[key], 0));
  const wins = trades.map(t => t.pnl).filter(n => n > 0).sort((a,b) => b-a);
  return { net: round(net), dd: round(dd), trim: round(net - (wins[0] ?? 0) - (wins[1] ?? 0)),
    trades: trades.length, wins: wins.length, liqs: trades.filter(t => t.reason === 'liquidation').length,
    fees: sum('fees'), carry: sum('carry') };
}

export function prepare(capture) {
  const bySymbol = {};
  for (const symbol of SYMBOLS) {
    const { minutes, long, short, funding } = capture.markets[symbol];
    const features = {};
    for (const step of STEPS) {
      const bars = aggregateMinutes(minutes, step);
      features[step] = new Map();
      for (let i = 32; i <= bars.length; i++) {
        const time = bars[i - 1].time + step;
        const values = indicators(bars.slice(i - 32, i), time, step);
        if (!values) throw new Error('Missing indicator history at ' + time);
        features[step].set(time, values);
      }
    }
    const rates = new Map(funding.map(f => [f.time, f.rateBps1h]));
    const terms = (base, t) => base.venue === 'JLP' ? base
      : { ...base, carryBps: rates.get(Math.floor(t / 3600) * 3600) };
    bySymbol[symbol] = (time, stress, first) => {
      const i = (time - capture.start) / 60;
      const bar = minutes[i], ref = minutes[i - Number(stress)];
      const at = ref.time;
      const values = {};
      for (const step of STEPS) values[step] = features[step].get(Math.floor(at / step) * step);
      return { bar, at, reference: ref.open, values: at < first || ref.trades === 0 ? null : values,
        executable: bar.trades !== 0, long: terms(long, time), short: terms(short, time) };
    };
  }
  return bySymbol;
}

function replay(feeds, start, end, stress, selected) {
  const legs = selected ? selected.map(r => makeLeg(r.symbol, r.rule, true))
    : SYMBOLS.flatMap(symbol => RULES.map(rule => makeLeg(symbol, rule.id, false)));
  const book = makeBook(legs);
  const events = {};
  for (let time = start; time < end; time += 60) {
    for (const symbol of SYMBOLS) events[symbol] = feeds[symbol](time, stress, start);
    advanceBook(book, events, { stress });
  }
  endBook(book, events);
  if (selected) return { ...metrics(book.recent, book.auto.dd, book.auto.equity - CAPITAL), halted: book.halted };
  return legs.map(bot => metrics(book.recent.filter(t => t.symbol === bot.symbol && t.rule === bot.rule), bot.dd, bot.pnl));
}

// Neither the later return nor the later ranking can affect this selection.
export function select(rows) {
  const counts = new Map();
  return rows.map(row => {
    const a = row.validation, b = row.validationStress;
    const floor = Math.min(a.trim, b.trim);
    const enough = Math.min(a.trades, b.trades) >= 10 && a.liqs + b.liqs === 0;
    // Keep larger losses from scoring better just because drawdown was larger.
    const score = round(floor / (floor < 0 ? 25 : Math.max(25, a.dd, b.dd)));
    return { ...row, score, eligible: enough && floor > 0 };
  }).sort((a,b) => Number(b.eligible) - Number(a.eligible) || b.score - a.score ||
    Math.max(a.validation.dd, a.validationStress.dd) - Math.max(b.validation.dd, b.validationStress.dd) ||
    b.validation.net - a.validation.net || a.index - b.index).map((r, i) => {
    const place = (counts.get(r.symbol) ?? 0) + 1;
    counts.set(r.symbol, place);
    return { ...r, rank: i + 1, auto: r.eligible && place === 1, bot: place <= 2 };
  });
}

export function profile(capture, digest) {
  validatePortfolio(capture);
  if (capture.start !== START - 10 * 86400 || capture.end !== END) throw new Error('Wrong frozen study dates');
  const feeds = prepare(capture);
  const controls = replay(feeds, START, SPLIT, false);
  const stress = replay(feeds, START, SPLIT, true);
  const rows = select(SYMBOLS.flatMap(symbol => RULES.map(rule => ({ symbol, rule: rule.id })))
    .map((row,index) => ({ ...row, index, validation: controls[index], validationStress: stress[index] })));
  const selected = rows.filter(r => r.auto);
  const later = replay(feeds, SPLIT, END, false);
  const delayed = replay(feeds, SPLIT, END, true);
  for (const row of rows) {
    row.test = later[row.index];
    row.stress = delayed[row.index];
    delete row.index;
  }
  return {
    start: START, split: SPLIT, end: END, sha256: digest,
    datesNote: 'UTC · Oct 1–Nov 18, 2026 for selection. Nov 19–Dec 19 for evaluation. Each window starts flat. Historical holdout, previously seen in related studies.',
    eligibility: 'Auto takes the highest ranked qualifying rule per coin. Both validation runs need 10+ trades, zero liquidations and a profit without the two largest wins. Rank by the weaker trimmed profit divided by the larger drawdown or $25, whichever is greater. Negative scores always divide by $25. The best two per coin also run independently.',
    stressNote: 'Stress delays signals one minute, raises slippage from 2 to 5 bps per fill and adds 1 bp JLP impact. Base includes taker fees, JLP impact, $0.01 per fill, observed JLP borrowing held constant and historical GUM funding. Historical minute samples can miss crossings. Forward marks can differ.',
    terms: Object.fromEntries(SYMBOLS.map(s => {
      const { long, short, capturedAt } = capture.markets[s];
      return [s, { venue: long.venue, baseBps: long.baseBps, capturedAt,
        ...(long.venue === 'JLP' ? { longBps: long.carryBps, shortBps: short.carryBps } : {}) }];
    })),
    portfolio: replay(feeds, SPLIT, END, false, selected),
    portfolioStress: replay(feeds, SPLIT, END, true, selected), rows,
  };
}

async function main() {
  const { values } = parseArgs({ options: { capture: { type: 'string' }, check: { type: 'boolean' }, write: { type: 'boolean' } } });
  if (!values.capture || Boolean(values.check) === Boolean(values.write)) throw new Error('Use --capture FILE with --check or --write.');
  const bytes = await readFile(values.capture);
  const data = profile(JSON.parse(bytes), hash(bytes));
  const body = '// Generated by the offline portfolio study. USD results after modeled costs.\nexport const STUDY = ' +
    JSON.stringify(data, null, 2) + ';\n';
  const file = new URL('../../../extension/src/perps/portfolio-study.js', import.meta.url);
  if (values.write) await writeFile(file, body);
  else if (await readFile(file, 'utf8') !== body) throw new Error('Stored 10x profile differs from replay.');
  console.log(JSON.stringify({ source: data.sha256, count: data.rows.length, portfolio: data.portfolio, stress: data.portfolioStress }));
  for (const r of data.rows.filter(r => r.bot)) {
    console.log(r.rank, r.symbol, r.rule, r.auto, r.validation.net, r.validationStress.trim, r.test.net, r.stress.net, r.test.dd, r.test.liqs);
  }
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main();
