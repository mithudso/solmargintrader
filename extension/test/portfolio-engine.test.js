import test from 'node:test';
import assert from 'node:assert/strict';
import { MARKETS } from '../src/perps/model.js';
import { STUDY } from '../src/perps/portfolio-study.js';
import { SYMBOLS, RULES, closedIndicators } from '../src/perps/portfolio-signals.js';
import { makeBook, makeLeg, advanceBook, endBook } from '../src/perps/portfolio-core.js';
import { advancePortfolio, createPortfolio, HYPE_RULES, portfolioActive, setPortfolioRunning } from '../src/perps/portfolio-engine.js';

const t = 1800000000;
const rows = Array.from({ length: 480 }, (_, i) => {
  const j = Math.floor(i / 15);
  const close = j === 30 ? 94 : j === 31 ? 100 : 70 + j;
  return { time: t + (i - 480) * 60, open: close, close, high: close + 1, low: close - 1 };
});
const terms = { ...MARKETS.ZEC, baseBps: 3.5, carryBps: 0.1, maintenanceBps: 100,
  liquidationBps: 75, firstTierCap: 10000, maxQty: 25, minOrder: 5, maxOrder: 10000, stepSize: 0.001 };
const feed = (time,price = 100,market = terms,history = rows) => ({
  ZEC: { snapshot: { mark: { time, price }, long: market, short: market }, history },
});
const first = () => advancePortfolio(createPortfolio(t - 36), feed(t - 30,100,terms,[
  ...rows.slice(0,15).map(row => ({ ...row, time: row.time - 900 })), ...rows,
]), t - 30);
const active = () => advancePortfolio(first(), feed(t), t);

test('profile roster is unique, ranked, and includes two comparisons per supported market', () => {
  assert.equal(STUDY.rows.length, SYMBOLS.length * RULES.length);
  assert.equal(new Set(STUDY.rows.map(r => r.symbol + r.rule)).size, 160);
  for (const symbol of SYMBOLS) {
    const group = STUDY.rows.filter(r => r.symbol === symbol);
    assert.equal(group.filter(r => r.bot).length, 2);
    assert.ok(group.filter(r => r.auto).length <= 1);
  }
  for (const [i,r] of STUDY.rows.entries()) {
    assert.equal(r.rank, i+1);
    assert.equal(r.eligible, [r.validation,r.validationStress].every(m => m.trades >= 10 && !m.liqs && m.trim > 0));
    assert.ok(!r.auto || (r.bot && r.eligible));
  }
  assert.equal(STUDY.rows[0].rule,'pullback-900-guard');
  assert.equal(STUDY.portfolio.net, STUDY.rows[0].test.net);
});

test('only contiguous closed bars drive the EMA pullback and trend filter', () => {
  const signal = closedIndicators(rows, t, 900);
  assert.equal(signal.pullback,1);
  const future = { ...rows.at(-1), time: t, high: 10000 };
  assert.deepEqual(closedIndicators([...rows,future],t+15,900),signal);
  const gap = rows.slice();
  gap[3] = { ...gap[3], closed: false };
  assert.equal(closedIndicators(gap,t,900),null);
  assert.equal(closedIndicators(rows.slice(1),t,900),null);
  assert.equal(closedIndicators([...rows,rows[0]],t,900),null);
  const mirror = rows.map(b => ({ ...b, open: 200-b.open, close: 200-b.close, high: 200-b.low, low: 200-b.high }));
  assert.equal(closedIndicators(mirror,t,900).pullback,-1);
});

test('first quote, stale observations and long gaps cannot open a position', () => {
  const initial = createPortfolio(t-1);
  assert.equal(advancePortfolio(initial,feed(t),t).bots[0].position,null);
  assert.equal(advancePortfolio(first(),feed(t),t+31).bots[0].position,null);
  assert.equal(advancePortfolio(first(),feed(t+49),t+49).bots[0].position,null);
  assert.equal(advancePortfolio(first(),feed(t,100,terms,[]),t).bots[0].position,null);
  assert.equal(advancePortfolio(first(),feed(t,100,{ ...terms, max: 5 }),t).bots[0].position,null);
  assert.equal(advancePortfolio(first(),feed(t,100,{ ...terms, carryBps: NaN }),t).bots[0].position,null);
  assert.equal(initial.lastTick,0);
});

test('a fresh cross opens both books independently, applies protection and never spends a signal twice', () => {
  const a = active();
  assert.ok(a.bots[0].position);
  const p = a.bots[0].position;
  assert.ok(p.deposit <= 25 && p.deposit > 24);
  assert.equal(p.stop,p.entry * 0.985);
  assert.equal(p.take,p.entry * 1.03);
  assert.ok(a.auto.marked < 2500);
  assert.equal(a.bots.filter(b => b.position && b.rule === a.bots[0].rule).length,2);
  const same = advancePortfolio(a,feed(t,40),t+5);
  assert.deepEqual(same.bots,a.bots);
  const b = advancePortfolio(same,feed(t+15,98),t+15);
  assert.equal(b.auto.trades,1);
  assert.equal(b.recent.length,2);
  assert.equal(b.recent[0].reason,'stop');
  assert.equal(b.auto.equity,2500 + b.recent[0].pnl);
  assert.ok(b.recent[0].fees > 0);
  assert.equal(advancePortfolio(b,feed(t+45),t+45).bots[0].position,null);
  assert.equal(a.auto.trades,0);
});

test('pause keeps held exits with new-size rejection, missing candles and liquidation precedence', () => {
  const a = setPortfolioRunning(active(),false,t+1);
  assert.ok(portfolioActive(a));
  const b = advancePortfolio(a,feed(t+30,70,{ ...terms,minOrder: 300 },[]),t+30);
  assert.equal(b.recent[0].reason,'liquidation');
  assert.equal(b.bots[0].position,null);
  assert.equal(b.running,false);
  assert.equal(portfolioActive(b),false);
  const c = setPortfolioRunning(b,true,t+36);
  assert.equal(c.epoch,3);
  assert.equal(c.auto.equity,b.auto.equity);
  assert.equal(advancePortfolio(c,feed(t+40),t+40).bots[0].position,null);
});

test('two missed funding boundaries label estimates and valid price exits remain active', () => {
  const far = t+7205;
  const b = advancePortfolio(active(),feed(far,104),far);
  assert.equal(b.bots[0].fundingEstimated,true);
  assert.equal(b.bots[0].position,null);
  assert.equal(b.recent[0].reason,'take');
  assert.ok(b.auto.carry > 0);
});

test('damaged checkpoint, leverage drift, missing protection and changed profile fail closed', () => {
  for (const corrupt of [
    a => { a.id += 'bad'; }, a => { a.bots.reverse(); },
    a => { a.bots[0].position.stop = null; }, a => { a.bots[0].position.deposit = 1; },
    a => { a.auto.equity = NaN; }, a => { a.auto.equity += 500; },
  ]) {
    const a = active();
    corrupt(a);
    assert.throws(() => advancePortfolio(a,feed(t+25),t+25),/checkpoint/);
  }
});

const event = (time, market = terms) => ({
  bar: { open: 100, high: 100, low: 100, close: 100, time }, at: time, reference: 100, executable: true,
  values: { 900: { boundary: time, pullback: 1 } }, long: market, short: market,
});
test('Auto enforces two slots, while comparisons and Auto have separate capital and halt decisions', () => {
  const f = { ZEC:event(t), HYPE:event(t), BTC:event(t) };
  const legs = () => ['ZEC','HYPE','BTC'].map(symbol => makeLeg(symbol,'pullback-900-guard',true));
  const a = makeBook(legs());
  advanceBook(a,f);
  assert.deepEqual(a.bots.map(b => !!b.position),[true,true,false]);
  const b = makeBook([...legs(),makeLeg('ZEC','pullback-900-guard',false)]);
  b.auto.peak = 2700;
  advanceBook(b,f);
  assert.ok(b.halted);
  assert.deepEqual(b.bots.map(x => !!x.position),[false,false,false,true]);
});

test('JLP terminal exposure pays the final minute of borrow and a no-trade GUM minute cannot fill', () => {
  const a = makeBook([makeLeg('BTC','pullback-900-guard',true)]);
  const btc = { ...MARKETS.BTC, baseBps: 6, carryBps: 1, maintenanceBps: 20, maxImpactBps: 94 };
  const inputs = {BTC:event(t,btc)};
  advanceBook(a,inputs);
  endBook(a,inputs);
  assert.ok(Math.abs(a.auto.carry - 250/10000/60) < 1e-10);
  const b = makeBook([makeLeg('ZEC','pullback-900-guard',true)]);
  advanceBook(b,{ZEC:{...event(t),executable:false}});
  assert.equal(b.bots[0].position,null);
});

const hypeRule = 'pullback-900-guard';
function hypeFeed(time, price = 100) {
  const history = time < t ? [
    ...rows.slice(0,15).map(row => ({ ...row, time: row.time - 900 })), ...rows,
  ] : rows;
  return { HYPE: feed(time, price, { ...terms, ...MARKETS.HYPE }, history).ZEC };
}

test('each ranked HYPE rule is a separately identified single-leg Auto book', () => {
  assert.deepEqual(HYPE_RULES, STUDY.rows.filter(row => row.symbol === 'HYPE').map(row => row.rule));
  const main = createPortfolio(t);
  const ids = new Set([main.id]);
  for (const rule of HYPE_RULES) {
    const state = createPortfolio(t,rule);
    assert.deepEqual(state.bots, [makeLeg('HYPE', rule, true)]);
    assert.equal(state.auto.equity,2500);
    assert.ok(portfolioActive(state,rule));
    assert.throws(() => portfolioActive(state), /checkpoint/);
    assert.throws(() => portfolioActive(main,rule), /checkpoint/);
    ids.add(state.id);
  }
  assert.equal(ids.size,33);
  assert.equal(main.bots.length,11);
  assert.throws(() => createPortfolio(t,'unranked'), /Unknown HYPE/);
});

test('HYPE only trades a fresh cross at fixed 10×, manages paused exits and never reuses a signal', () => {
  const tick = (state,time,price) => advancePortfolio(state,hypeFeed(time,price),time,hypeRule);
  const book = createPortfolio(t-36,hypeRule);
  const cold = tick(book,t);
  assert.equal(cold.bots[0].position,null);
  assert.equal(tick(cold,t+20).bots[0].position,null);
  const position = tick(tick(book,t-30),t);
  const { size, deposit, take, stop, entry } = position.bots[0].position;
  assert.ok(size > 249 && size <= 250);
  assert.ok(Math.abs(size - 10 * deposit) < 1e-6);
  assert.equal(take,entry * 1.03);
  assert.equal(stop,entry * 0.985);
  const paused = setPortfolioRunning(position,false,t+5,hypeRule);
  assert.ok(portfolioActive(paused,hypeRule));
  const closed = tick(paused,t+20,98);
  assert.equal(closed.auto.trades,1);
  assert.equal(closed.recent[0].reason,'stop');
  assert.equal(closed.recent[0].symbol,'HYPE');
  assert.equal(portfolioActive(closed,hypeRule),false);
  const resumed = setPortfolioRunning(closed,true,t+21,hypeRule);
  const duplicate = tick(tick(resumed,t+25),t+50);
  assert.equal(duplicate.bots[0].position,null);
  assert.equal(duplicate.auto.equity,closed.auto.equity);
  assert.equal(duplicate.bots[0].spent,1);
});

test('a HYPE drawdown halt stops reads once flat and cannot be undone with pause or resume', () => {
  const initial = createPortfolio(t-36,hypeRule);
  initial.auto.peak = 2700;
  const stopped = advancePortfolio(initial,hypeFeed(t-30),t-30,hypeRule);
  assert.equal(stopped.halted,true);
  assert.equal(portfolioActive(stopped,hypeRule),false);
  assert.equal(advancePortfolio(stopped,hypeFeed(t),t,hypeRule),stopped);
  const paused = setPortfolioRunning(stopped,false,t,hypeRule);
  assert.throws(() => setPortfolioRunning(paused,true,t+5,hypeRule), /drawdown halt/);
  const main = createPortfolio(t);
  main.halted = true;
  assert.equal(portfolioActive(main),true, 'the original comparisons are still active');
});
