/** Offline Sniper paper evaluation. All returns are percentages of one stake.
 * Only the booked series suppresses overlapping positions. Forecasts and
 * matched controls deliberately use all fully observed opportunities.
 */
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { writeFile } from 'node:fs/promises';
import { pipeline } from 'node:stream/promises';
import { pathToFileURL } from 'node:url';
import { createGunzip } from 'node:zlib';
import { CLEARANCE as RESERVE, KEYS as ARMS, LEVELS as LEVERAGES, MARKETS as SYMBOLS }
  from '../../extension/src/1000x/profit-policy.js';

const SIDES = ['follow', 'fade'];
const EXPERIMENTS = ['policy', 'edge', 'distance', 'choice', 'adaptive', 'exhaustion',
  'cross', 'regime', 'retention', 'noCross', 'noRegime', 'noExhaustion', 'noRetention'];
const FIXED = [...ARMS, 'cash'];
const POLICIES = [...EXPERIMENTS, ...FIXED];
const HOUR = 3_600_000, WINNER = 100;
const ratio = (x, n) => n ? x / n : null;
const series = (names, make) => Object.fromEntries(names.map(k => [k, make(k)]));
const inside = (x, min, max) => Number.isFinite(x) && x >= min && x <= max;

function validForecast(p) {
  return inside(p?.win, 0, 1) && inside(p.bust, 0, 1)
    && p.win + p.bust <= 1.00001 && inside(p.net, -100, 3000) && inside(p.stress, -100, 3000);
}

function validate({ receivedAt: at, forecast: f, baseline, trigger, decisions, actual }, previous) {
  if (!Number.isSafeInteger(at) || at <= previous || at > 8.64e15 || f?.at !== at ||
      !['turn', 'refresh'].includes(trigger)) throw new Error('Invalid or unordered decision time');
  if (!['up', 'down'].includes(f.direction) || typeof f.exhausted !== 'boolean'
      || !['quiet', 'range', 'trend', 'volatile'].includes(f.regime)
      || !['agree', 'oppose', 'mixed', 'reference', 'unavailable'].includes(f.cross)
      || !SIDES.every(side => LEVERAGES.includes(f[side]?.leverage) && validForecast(f[side]))
      || !ARMS.every(k => validForecast(baseline?.byKey?.[k]))) throw new Error('Invalid forecast or baseline');
  if (f.action === 'cash' ? f.leverage !== null : !SIDES.includes(f.action) || f[f.action].leverage !== f.leverage)
    throw new Error('Inconsistent policy leverage');
  const choice = f.action === 'cash' ? 'cash' : f.action + f.leverage;
  if (decisions?.policy !== choice || Object.keys(decisions).length !== EXPERIMENTS.length
      || !EXPERIMENTS.every(key => FIXED.includes(decisions[key])))
    throw new Error('Invalid policy decision');
  for (const p of actual === null ? [f, baseline] : [f, baseline, actual]) {
    if (!inside(p?.remainingBp, 0, Number.MAX_SAFE_INTEGER) || !inside(p.remainingSec, 0, 30))
      throw new Error('Invalid remaining movement');
  }
  if (actual === null) return;
  for (const key of ARMS) {
    const a = actual[key];
    if (!validResult(a?.net, a?.bust, a?.endMs, at)
        || !validResult(a.stress, a.stressBust, a.stressEndMs, at)) throw new Error('Invalid or partial outcome');
  }
}

function validResult(net, bust, end, at) {
  return inside(net, -100, 3000) && (bust === 0 || bust === 1) && (net === -100) === (bust === 1)
    && Number.isSafeInteger(end) && end >= at + 2000 && end <= at + RESERVE;
}

// Each scenario has its own release time. An incomplete eligible trade still
// consumes its entire reservation, regardless of its hypothetical payoff.
class Book {
  blocked = -1;
  actions = {};
  returns = [];
  cash = 0;
  busy = 0;
  missing = 0;
  winners = 0;
  kept = 0;
  captured = 0;
  sum = 0;
  wins = 0;
  busts = 0;

  add(at, key, actual, stress, lock) {
    const ref = actual?.follow1000, potential = (stress ? ref?.stress : ref?.net) >= WINNER;
    if (potential) this.winners++;
    if (key === 'cash') { this.cash++; return; }
    if (at <= this.blocked) { this.busy++; return; }
    const path = actual?.[key];
    if (lock) this.blocked = !path ? at + RESERVE : stress ? path.stressEndMs : path.endMs;
    if (!path) { this.missing++; return; }
    const net = stress ? path.stress : path.net;
    this.returns.push(net);
    this.actions[key] = (this.actions[key] ?? 0) + 1;
    this.sum += net;
    if (net > 0) this.wins++;
    if (net === -100) this.busts++;
    if (potential && key.startsWith('follow')) {
      this.kept++;
      if (net >= WINNER) this.captured++;
    }
  }
}

// Pool after applying each independent per-symbol lock. The denominators for
// missed opportunities include busy signals and intentional cash decisions.
function summarize(books, signals, matched) {
  const all = [], actions = {};
  let cash = 0, missedPaths = 0, busy = 0, winners = 0, captured = 0, kept = 0, wins = 0, busts = 0, sum = 0;
  for (const b of books) {
    for (const [k, n] of Object.entries(b.actions)) actions[k] = (actions[k] ?? 0) + n;
    for (const v of b.returns) all.push(v);
    cash += b.cash; busy += b.busy; missedPaths += b.missing;
    winners += b.winners; captured += b.captured; kept += b.kept;
    wins += b.wins; busts += b.busts; sum += b.sum;
  }
  all.sort((a, b) => a - b);
  const n = all.length, tail = Math.ceil(n * 0.05);
  return {
    n, cash, busy, sum, actions, missing: missedPaths, mean: ratio(sum, n),
    perSignal: missedPaths ? null : ratio(sum, signals), perMatched: ratio(sum, matched),
    winRate: ratio(wins, n), bustRate: ratio(busts, n),
    worst: all[0] ?? null, worst5: ratio(all.slice(0, tail).reduce((a, x) => a + x, 0), tail),
    withoutTwo: n > 2 ? (sum - all[n - 1] - all[n - 2]) / (n - 2) : null,
    winners, captured, missed: winners - captured, retained: ratio(captured, winners),
    participated: ratio(kept, winners),
  };
}

class ErrorScore {
  n = 0;
  actual = 0;
  predicted = 0;
  absolute = 0;
  baseAbsolute = 0;
  squared = 0;
  baseSquared = 0;
  add(y, p, ref) {
    this.n++;
    this.actual += y;
    this.predicted += p;
    this.absolute += Math.abs(p - y);
    this.baseAbsolute += Math.abs(ref - y);
    this.squared += (p - y) ** 2;
    this.baseSquared += (ref - y) ** 2;
  }
  read(probability) {
    const n = this.n;
    const scores = probability
      ? { brier: ratio(this.squared, n), baselineBrier: ratio(this.baseSquared, n) }
      : { mae: ratio(this.absolute, n), baselineMae: ratio(this.baseAbsolute, n),
          rmse: n ? Math.sqrt(this.squared / n) : null, baselineRmse: n ? Math.sqrt(this.baseSquared / n) : null };
    return { n, observed: ratio(this.actual, n), predicted: ratio(this.predicted, n), ...scores };
  }
}

const DISTANCE = ['remainingSec', 'remainingBp'], TARGETS = ['win', 'bust', 'net', 'stress'];
class ForecastScores {
  path = series(DISTANCE, () => new ErrorScore());
  sides = series(SIDES, () => series(TARGETS, () => new ErrorScore()));
  add({ forecast, baseline, actual }) {
    for (const k of DISTANCE) this.path[k].add(actual[k], forecast[k], baseline[k]);
    for (const side of SIDES) {
      // Hold action and leverage fixed for the comparison with the training prior.
      const p = forecast[side], key = side + p.leverage, y = actual[key], prior = baseline.byKey[key];
      for (const k of TARGETS) this.sides[side][k].add(k === 'win' ? Number(y.net > 0) : y[k], p[k], prior[k]);
    }
  }
  read() {
    return {
      ...series(DISTANCE, k => this.path[k].read(false)),
      ...series(SIDES, side => series(TARGETS, k => this.sides[side][k].read(k === 'win' || k === 'bust'))),
    };
  }
}

const CATEGORIES = ['trigger', 'direction', 'exhausted', 'cross', 'regime'];
const CONTRASTS = ['policy', 'noCross', 'noRegime', 'noExhaustion', 'noRetention', 'follow1000'];
function cell() {
  return { signals: 0, matched: 0, sums: series(CONTRASTS, () => 0), counts: series(CONTRASTS, () => 0) };
}
function cellSummary(c) {
  return {
    signals: c.signals, matched: c.matched,
    ...series(CONTRASTS, k => ({
      n: c.counts[k], mean: ratio(c.sums[k], c.counts[k]), perMatched: ratio(c.sums[k], c.matched),
    })),
  };
}

function observeCell(c, decisions, actual) {
  c.signals++;
  if (!actual) return;
  c.matched++;
  for (const name of CONTRASTS) {
    const key = name === 'follow1000' ? name : decisions[name];
    if (key === 'cash') continue;
    c.sums[name] += actual[key].net;
    c.counts[name]++;
  }
}

// The analytical expectation of a random assignment of the SAME action and
// leverage counts to complete events in each symbol-hour, without replacement.
// This preserves how many passes each hour had. It cannot select live entries.
function paired(strata, name, events, follow, matched) {
  let random = 0, randomFollow = 0;
  const hours = new Map();
  for (const s of strata) {
    // Match within symbol first, then count a shared UTC hour once across assets.
    if (!hours.has(s.hour)) hours.set(s.hour, { actual: 0, follow: 0, random: 0, trades: 0 });
    const block = hours.get(s.hour);
    block.actual += s.policySums[name];
    block.follow += s.sums.follow1000;
    for (const key of ARMS) {
      const n = s.picks[name][key];
      if (!n) continue;
      const expected = n / s.matched * s.sums[key];
      random += expected;
      randomFollow += n / s.matched * s.sums.follow1000;
      block.trades += n;
      block.random += expected;
    }
  }
  const blocks = [...hours.values()];
  const count = predicate => blocks.filter(predicate).length;
  return {
    n: matched,
    hours: {
      n: hours.size, traded: count(b => b.trades), beatCash: count(b => b.actual > 1e-8),
      beatRandom: count(b => b.actual - b.random > 1e-8), beatFollow: count(b => b.actual - b.follow > 1e-8),
    },
    vsFollow1000: ratio(events.sum - follow.sum, matched),
    vsCash: ratio(events.sum, matched),
    randomPerEntry: ratio(random, events.n), randomFollowPerEntry: ratio(randomFollow, events.n),
    vsRandomPerEntry: ratio(events.sum - random, events.n),
    vsRandomPerMatched: ratio(events.sum - random, matched),
  };
}

class Sample {
  signals = 0;
  matched = 0;
  forecast = new ForecastScores();
  cohorts = series(CATEGORIES, () => ({}));
  hours = new Map();
  add(row) {
    this.signals++;
    if (row.actual) { this.matched++; this.forecast.add(row); }
    for (const name of CATEGORIES) {
      const key = name === 'trigger' ? row.trigger : row.forecast[name];
      observeCell(this.cohorts[name][key] ??= cell(), row.decisions, row.actual);
    }
    const hour = Math.floor(row.receivedAt / HOUR);
    if (!this.hours.has(hour)) this.hours.set(hour, cell());
    observeCell(this.hours.get(hour), row.decisions, row.actual);
  }

  read(markets) {
    const { signals, matched } = this;
    const strata = markets.flatMap(m => [...m.strata.values()]);
    const policies = series(POLICIES, name => series(SCENARIOS, k =>
      summarize(markets.map(m => m.books[name][k]), signals, matched)));
    for (const name of POLICIES) {
      policies[name].paired = paired(strata, name, policies[name].events, policies.follow1000.events, matched);
    }
    const hours = [...this.hours].sort(([a], [b]) => a - b).map(([hour, c]) => ({
      start: new Date(hour * HOUR).toISOString(), ...cellSummary(c),
    }));
    return {
      signals, matched, incomplete: signals - matched, forecast: this.forecast.read(), policies,
      cohorts: series(CATEGORIES, k => series(Object.keys(this.cohorts[k]), v => cellSummary(this.cohorts[k][v]))),
      hours,
    };
  }
}

const SCENARIOS = ['book', 'stressBook', 'events', 'stressEvents'];
class Market {
  last = -1;
  sample = new Sample();
  books = series(POLICIES, () => series(SCENARIOS, () => new Book()));
  strata = new Map();

  add(row) {
    validate(row, this.last);
    const { receivedAt: at, decisions, actual } = row;
    this.last = at;
    this.sample.add(row);
    let stratum;
    if (actual) {
      const hour = Math.floor(at / HOUR);
      if (!this.strata.has(hour)) this.strata.set(hour, {
        hour, matched: 0, sums: series(ARMS, () => 0), policySums: series(POLICIES, () => 0),
        picks: series(POLICIES, () => series(ARMS, () => 0)),
      });
      stratum = this.strata.get(hour);
      stratum.matched++;
      for (const key of ARMS) stratum.sums[key] += actual[key].net;
    }
    for (const name of POLICIES) {
      const key = FIXED.includes(name) ? name : decisions[name], b = this.books[name];
      if (stratum && key !== 'cash') {
        stratum.picks[name][key]++;
        stratum.policySums[name] += actual[key].net;
      }
      b.book.add(at, key, actual, false, true);
      b.stressBook.add(at, key, actual, true, true);
      b.events.add(at, key, actual, false, false);
      b.stressEvents.add(at, key, actual, true, false);
    }
  }
}

export class ProfitScores {
  #pool = new Sample();
  #markets = series(SYMBOLS, () => new Market());

  add(row) {
    if (!SYMBOLS.includes(row?.symbol)) throw new Error('Unsupported symbol');
    this.#markets[row.symbol].add(row);
    this.#pool.add(row);
  }

  report() {
    const byAsset = series(SYMBOLS, k => this.#markets[k].sample.read([this.#markets[k]]));
    return {
      schema: 'sniper-profit-scores/v1',
      units: 'net percent of one stake, win and bust fractions, seconds and basis points',
      notes: [
        'Each policy and fill scenario may have one open trade per symbol. Entry must follow the preceding close receipt.',
        'A censored entry blocks 45 seconds. Its perSignal is unknown. PerMatched divides by all complete signals, including skips.',
        'Events, pairs, forecasts, cohorts and UTC hours include overlaps. They do not describe a trading account.',
        'Paired differences use complete events. Random preserves each action and leverage count per asset and UTC hour.',
        'RandomFollow preserves counts but always follows at 1000x. Both are descriptive expectations.',
        'Worst5 averages the bottom 5% rounded up. WithoutTwo omits the largest two observed returns.',
        'Winners earned at least 100% following at 1000x. Participated follows them. Retained also earned at least 100%.',
        'The baseline uses the frozen prior for the same side and leverage as the forecast.',
      ],
      groups: { ALL: this.#pool.read(Object.values(this.#markets)), ...byAsset },
    };
  }
}

export async function run(input, output) {
  const scores = new ProfitScores(), digest = createHash('sha256');
  await pipeline(createReadStream(input), createGunzip(), async chunks => {
    const decoder = new TextDecoder('utf8', { fatal: true });
    let pending = '';
    for await (const chunk of chunks) {
      digest.update(chunk);
      const lines = (pending + decoder.decode(chunk, { stream: true })).split('\n');
      pending = lines.pop();
      for (const line of lines) scores.add(JSON.parse(line));
    }
    if (pending + decoder.decode()) throw new Error('Unterminated event');
  });
  const report = scores.report();
  report.rowsSha256 = digest.digest('hex');
  await writeFile(output, JSON.stringify(report) + '\n', { mode: 0o600, flag: 'wx' });
  return report;
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  if (process.argv.length !== 4) throw new Error('Expected INPUT.jsonl.gz OUTPUT.json');
  const { groups, rowsSha256 } = await run(process.argv[2], process.argv[3]);
  console.log(JSON.stringify({ signals: groups.ALL.signals, matched: groups.ALL.matched, rowsSha256 }));
}
