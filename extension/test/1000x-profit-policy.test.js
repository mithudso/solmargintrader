import test from 'node:test';
import assert from 'node:assert/strict';
import { ProfitEngine } from '../src/1000x/profit-engine.js';
import { calendarRisk } from '../src/1000x/sniper-calendar.js';
import { ProfitSignals, predict, leg, KEYS, LEVELS, cells } from '../src/1000x/profit-policy.js';
import { PROFIT_DATA } from '../src/1000x/profit-data.js';

const base = Date.UTC(2026, 11, 19);
function tick(at, price, symbol = 'SOL') {
  return { symbol, streamStatus: 'live', sourceIdentity: { symbol, feedId: 1,
    marketAddress: 'A'.repeat(32), stream: 'fixed_rate@200ms', kind: 'oracle-ohlc' },
  quote: { exchangeMs: at, receivedMs: at, price } };
}
const signal = { symbol: 'SOL', at: base, direction: 'up', trigger: 'turn', regime: 'range',
  cross: 'unavailable', speed: 0, acceleration: 0, age: 0, previousSize: 8, retrace: 0, extended: false };
function model(pick, { risk = 0.1, large = 0.02, stress = 1, n = 500 } = {}) {
  const row = [n, 4, 7, ...KEYS.flatMap(k => [0.51, risk, k === pick ? 2 : -2,
    k === pick ? stress : -4, large])];
  return { schema: 1, endMs: base - 1, cells: { SOL: row } };
}
function feed(stream, from, until, price = n => n < 145 ? 100 : 100.08) {
  let row;
  for (let n = from; n <= until; n++) {
    const at = base + 200 * n;
    row = stream.observe(tick(at, price(n)), at);
  }
  return row;
}

test('calendar caps use New York wall time across both clock changes and never boost size', () => {
  const risk = (date, symbol = 'SOL') => calendarRisk(symbol, Date.parse(date));
  for (const date of ['2026-03-06T15:00Z', '2026-03-09T14:00Z', '2026-10-30T14:00Z', '2026-11-02T15:00Z']) {
    assert.equal(risk(date).stake, 0.6261 / 1.0022);
    assert.equal(risk(date, 'BTC').stake, 0.3391 / 0.6594);
    assert.equal(risk(date, 'ETH').stake, 0.4319 / 0.7798);
  }
  for (const [time, stake] of [['12:59', 1], ['13:00', 0.6261 / 0.8475],
    ['15:59', 0.6261 / 0.8354], ['16:00', 1]])
    assert.equal(risk('2026-03-09T' + time + 'Z').stake, stake);
  assert.equal(risk('2026-12-19T04:59Z').stake, 1);
  assert.equal(risk('2026-12-19T05:00Z').stake, 0);
  assert.equal(risk('2026-12-20T04:59Z').stake, 0);
  assert.equal(risk('2026-12-20T05:00Z').stake, 1);
  assert.equal(risk('2026-12-20T15:00Z').stake, 1);
});

test('directional notes follow local dates and UTC months without changing risk', () => {
  const wed = calendarRisk('SOL', Date.parse('2026-05-13T15:00Z'));
  assert.deepEqual(wed.notes, ['Wednesday stronger', 'SOL 11 am weaker', '13th stronger']);
  const thu = calendarRisk('SOL', Date.parse('2026-05-14T15:00Z'));
  assert.deepEqual(thu.notes, ['Thursday weaker', 'SOL 11 am weaker']);
  assert.equal(wed.stake, thu.stake);
  const btc = calendarRisk('BTC', Date.parse('2026-02-01T00:00Z'));
  assert.equal(btc.time, 'Sat 19:00 ET');
  assert.deepEqual(btc.notes, ['February stronger (UTC)']);
  assert.equal(btc.stake, 0);
  for (const asset of ['ZEC', 'toString', 'sol', null]) assert.equal(calendarRisk(asset, base), null);
  for (const at of [NaN, null, -1, '0', 0, Infinity, Number.MAX_SAFE_INTEGER])
    assert.equal(calendarRisk('SOL', at), null);
});

function calendarTrade(engine, iso, until = 260) {
  const start = Date.parse(iso);
  let pending;
  for (let n = 0; n <= until; n++) {
    const at = start + (n - 150) * 200;
    engine.observe(tick(at, n < 145 ? 100 : 100.08), at);
    if (n === 150) pending = engine.read(at).stats.calendar.pending;
  }
  return { pending, ...engine.read(start + (until - 150) * 200).stats };
}

test('calendar freezes stake at decision time and matches net outcomes including skipped trades', () => {
  const e = new ProfitEngine('SOL', model('follow500'));
  const sat = calendarTrade(e, '2026-12-19T15:00:00Z');
  assert.equal(sat.pending, 0);
  assert.equal(sat.net, -5);
  assert.deepEqual(sat.calendar, { paired: 1, skipped: 1, scaled: 0, pending: null,
    net: 0, baseline: -10, avgStake: 0, uniform: 0 });
  const sun = calendarTrade(e, '2026-12-20T15:00:00Z');
  assert.equal(sun.pending, 1);
  assert.equal(sun.calendar.net, -5);
  const mon = calendarTrade(e, '2026-12-21T15:59:50Z');
  const fraction = 0.6261 / 1.0022;
  assert.equal(mon.pending, fraction);
  assert.deepEqual(mon.calendar, { paired: 3, skipped: 1, scaled: 1, pending: null,
    net: (-10 - 10 * fraction) / 3, baseline: -10, avgStake: (1 + fraction) / 3,
    uniform: (1 + fraction) / 3 * -10 });
  assert.equal(mon.calendar.baseline, mon.comparisons.find(c => c.name === 'follow1000').net);
});

test('calendar separates smaller exposure from timing, including a missed winning Saturday trade', () => {
  const e = new ProfitEngine('SOL', model(null));
  const first = Date.parse('2026-12-19T15:00:00Z');
  for (let n = 0; n <= 260; n++) {
    const at = first + n * 200;
    e.observe(tick(at, n < 145 ? 100 : n < 170 ? 100.08 : 100.38), at);
  }
  const sat = e.read(first + 52000).stats.calendar;
  assert.ok(sat.baseline > 100);
  assert.equal(sat.net, 0);
  assert.equal(sat.uniform, 0);
  const { calendar } = calendarTrade(e, '2026-12-20T15:00:00Z');
  assert.equal(calendar.avgStake, 0.5);
  assert.equal(calendar.net, -5);
  assert.equal(calendar.uniform, (sat.baseline - 10) / 4);
  assert.ok(calendar.net < calendar.uniform);
});

test('calendar discards interruptions and still collects real-model comparisons during cash calls', () => {
  const e = new ProfitEngine('SOL', model('follow500'));
  const date = '2026-12-21T15:59:50Z';
  assert.ok(calendarTrade(e, date, 150).pending > 0);
  const empty = { paired: 0, skipped: 0, scaled: 0, pending: null,
    net: null, baseline: null, avgStake: null, uniform: null };
  assert.deepEqual(e.read(Date.parse(date) + 3000).stats.calendar, empty);
  const actual = calendarTrade(new ProfitEngine('SOL'), date);
  assert.equal(actual.trades, 0);
  assert.equal(actual.comparisons.find(c => c.name === 'adaptive').trades, 0);
  assert.equal(actual.calendar.paired, 1);
  assert.equal(actual.calendar.net, -10 * actual.pending);
});

test('direction and leverage are selected together, including all twelve combinations', () => {
  for (const side of ['follow', 'fade']) for (const leverage of LEVELS) {
    const { forecast: f, decisions } = predict(signal, model(side + leverage), true);
    assert.equal(f.action, side);
    assert.equal(f.leverage, leverage);
    assert.equal(decisions.policy, side + leverage);
    assert.equal(decisions.adaptive, decisions.policy);
    assert.equal(f[side].net, 2);
  }
});

test('veto exception keeps large winners only inside both net and bust limits', () => {
  for (const extra of [{ cross: 'oppose' }, { exhausted: true }]) {
    const s = { ...signal, ...extra };
    assert.equal(predict(s, model('follow800')).action, 'cash');
    const { decisions } = predict(s, model('follow800', { risk: 0.12, large: 0.05 }), true);
    assert.equal(decisions.policy, 'follow800');
    assert.equal(decisions.noRetention, 'cash');
    for (const limit of [{ risk: 0.121 }, { stress: 0 }])
      assert.equal(predict(s, model('follow800', { large: 0.1, ...limit })).action, 'cash');
    assert.equal(predict(s, model('fade600')).action, 'fade');
  }
});

test('rejects incomplete clocks, training overlap, insufficient support and corrupt cohorts', () => {
  const m = model('follow500');
  for (const at of [undefined, NaN, base - 2]) assert.throws(() => predict({ ...signal, at }, m));
  for (const bad of [{}, model(null, { risk: -1 }), model(null, { n: 59 }), model(null, { large: NaN })])
    assert.throws(() => predict(signal, bad));
  m.cells[cells(signal)[1]] = [80];
  assert.throws(() => predict(signal, m));
  assert.throws(() => new ProfitSignals('UNKNOWN'));
});

test('sparse matches shrink toward the parent and unsupported cells drop out', () => {
  const m = model(null), k = cells(signal);
  m.cells[k[1]] = [100, 8, 3, ...m.cells.SOL.slice(3)];
  m.cells[k[2]] = [59, 99, 99];
  const forecast = predict(signal, m);
  assert.equal(forecast.samples, 100);
  assert.equal(forecast.remainingSec, 5);
  assert.equal(forecast.remainingBp, 6);
  assert.equal(forecast.action, 'cash');
});

test('only strictly earlier receipts count toward both peer directions', () => {
  for (const [shift, cross] of [[-1, 'agree'], [0, 'unavailable'], [1, 'unavailable']]) {
    const s = new ProfitSignals('SOL');
    feed(s, 0, 149);
    const at = base + 30000;
    for (const symbol of ['BTC', 'ETH']) for (let n = -3; n <= 0; n++) {
      const q = tick(at + n * 1000 - 5, 100 + n, symbol);
      q.quote.receivedMs = at + 1000 * n + shift;
      s.peer(q, q.quote.receivedMs);
    }
    const row = feed(s, 150, 150);
    assert.equal(row.signal.cross, cross);
    assert.equal(row.signal.direction, 'up');
    assert.equal(feed(s, 150, 150).state, 'repeat');
  }
});

test('bad source and feed outages reset the swing and discard stale opportunities', () => {
  const s = new ProfitSignals('SOL');
  assert.equal(feed(s, 0, 149).signal, undefined);
  assert.ok(feed(s, 150, 150).signal);
  const q = tick(base + 30200, 100);
  q.sourceIdentity.symbol = 'BTC';
  assert.equal(s.observe(q, q.quote.receivedMs).state, 'reset');
  assert.equal(s.fresh(base + 30200), false);
  assert.equal(feed(s, 152, 152).signal, undefined);
  assert.equal(feed(s, 180, 180).state, 'reset');
});

test('an invalid receipt clock interrupts pending trades before a closing mark is counted', () => {
  for (const now of [NaN, Infinity, undefined, Number.MAX_SAFE_INTEGER]) {
    const e = new ProfitEngine('SOL', model('follow500'));
    feed(e, 0, 259);
    e.observe(tick(base + 52000, 102), now);
    const stats = e.read(base + 52000).stats;
    assert.equal(stats.trades, 0);
    assert.equal(stats.invalid, 1);
    assert.equal(stats.calendar.paired, 0);
  }
});

test('a bust during the mandatory lock survives recovery and applies to both directions', () => {
  for (const [direction, key] of [['up', 'follow1000'], ['down', 'fade1000']]) {
    const advance = leg(0, direction, key);
    const point = (at, price) => advance({ at, received: at + 10, price });
    assert.equal(point(1999, 101), undefined);
    assert.equal(point(2000, 100), undefined);
    const bust = point(2400, 99.93);
    assert.deepEqual(bust, { net: -100, bust: 1, endMs: 2410 });
    assert.equal(point(22000, 104), bust);
  }
  assert.throws(() => leg(0, 'up', 'follow400'));
});

test('same marks give independent stress and ordinary fill clocks with costs', () => {
  const normal = leg(0, 'up', 'fade500'), stress = leg(0, 'up', 'fade500', true);
  const q = at => ({ at, price: 100, received: at });
  normal(q(2000));
  stress(q(2000));
  assert.equal(normal(q(21999)), undefined);
  assert.equal(normal(q(22000)).net, -5);
  assert.equal(stress(q(22000)), undefined);
  assert.ok(stress(q(27000)).net < -9.99);
});

test('the live session keeps independent clocks, including comparisons when the policy holds cash', () => {
  const engine = new ProfitEngine('SOL', model('follow1000', { risk: 0.15 }));
  feed(engine, 0, 150);
  const at = base + 30000;
  const a = engine.read(at);
  assert.equal(a.forecast.action, 'cash');
  assert.equal(a.stats.open, false);
  assert.ok(a.stats.comparisons.every(c => c.open));
  feed(engine, 151, 260, n => n < 170 ? 100.08 : 100.38);
  const b = engine.read(base + 52000).stats;
  assert.equal(b.trades, 0);
  assert.equal(b.net, null);
  assert.ok(b.comparisons.every(c => c.trades === 1 && c.net >= 100));
  assert.ok(b.missed >= 1);
  assert.equal(b.retained, 0);
});

test('session books count interruptions without recording a fabricated win or loss', () => {
  const engine = new ProfitEngine('SOL', model('fade600'));
  feed(engine, 0, 150);
  assert.equal(engine.read(base + 30000).stats.open, true);
  const state = engine.read(base + 32001);
  assert.equal(state.forecast, null);
  assert.equal(state.stats.invalid, 1);
  assert.equal(state.stats.net, null);
  assert.equal(engine.read(base + 34000).stats.invalid, 1);
});

test('trained views and offline policy match on the same prefix', () => {
  const engine = new ProfitEngine('SOL'), stream = new ProfitSignals('SOL');
  const s = feed(stream, 0, 150).signal;
  feed(engine, 0, 150);
  assert.deepEqual(engine.read(s.at).forecast, predict(s, PROFIT_DATA, true).forecast);
  assert.equal(feed(stream, 151, 174).signal, undefined);
  assert.equal(feed(stream, 175, 175).signal.trigger, 'refresh');
});
