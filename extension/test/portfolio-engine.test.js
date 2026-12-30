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

test('a restored paper leg cannot reuse an open or closed entry during its signal interval', () => {
  const held = active();
  const closed = advancePortfolio(held,feed(t+15,98),t+15);
  for (const state of [held,closed]) {
    for (const edit of [{ spent: 0 }, { spent: 2 }, { boundary: 1 }, { boundary: t-900 }]) {
      const corrupted = structuredClone(state);
      Object.assign(corrupted.bots[0],edit);
      assert.throws(() => portfolioActive(corrupted), /checkpoint/);
      assert.throws(() => advancePortfolio(corrupted,feed(t+35),t+35), /checkpoint/);
    }
  }
  const gap = advancePortfolio(held,feed(t+915,100,terms,[]),t+915);
  assert.equal(gap.bots[0].boundary,t);
  assert.ok(gap.bots[0].missing && portfolioActive(gap));
  const stopped = advancePortfolio(gap,feed(t+930,98,terms,[]),t+930);
  assert.equal(stopped.recent[0].reason,'stop');
  assert.ok(portfolioActive(stopped));
  stopped.bots[0].boundary = t-900;
  assert.throws(() => portfolioActive(stopped), /checkpoint/);
});

test('a fresh quote cannot extend the first-minute crossover window at decision time', () => {
  const history = [...rows.slice(0,15).map(row => ({ ...row, time: row.time - 900 })), ...rows];
  const seed = advancePortfolio(createPortfolio(t-36),feed(t-10,100,terms,history),t-10);
  const quote = feed(t+59);
  assert.ok(advancePortfolio(seed,quote,t+59).bots[0].position);
  for (const decision of [t+60,t+77]) {
    const [leg] = advancePortfolio(seed,quote,decision).bots;
    assert.equal(leg.position,null);
    assert.equal(leg.spent,1);
    assert.equal(leg.status,'Signal expired');
  }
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

test('paper checkpoints reconcile held exposure, marked balances, clocks and fee basis before processing', () => {
  const held = active();
  for (const corrupt of [
    b => { b.auto.marked += 10; }, b => { b.auto.trades = 2; }, b => { b.auto.fees += 1; },
    b => { b.bots[0].unrealized += 5; b.auto.marked += 5; },
    b => { b.bots[0].position.units *= 10; }, b => { b.bots[0].position.collateral -= 1; },
    b => { b.bots[0].position.feeBps = 42; }, b => { b.bots[0].position.liquidation = 0; },
    b => { b.bots[0].lastPoint = b.bots[0].position.time = (t + 1) * 1000; },
    b => { b.bots[1].wins = 1; }, b => { b.bots[1].fees = -1; },
  ]) {
    const copy = structuredClone(held);
    corrupt(copy);
    assert.throws(() => portfolioActive(copy), /checkpoint/);
  }
  assert.ok(portfolioActive(held));
});

test('saved trades reconcile to the right account with nonzero fees, carry and slippage', () => {
  const held = active();
  const position = held.bots[0].position;
  const closed = advancePortfolio(held,feed(t + 3610,98),t + 3610);
  const trade = closed.recent[0];
  const gross = position.units * (trade.price - position.entry);
  assert.ok(trade.price < 98 && position.entry > 100 && trade.carry > 0 && trade.fees > 0);
  const fees = (position.size + trade.price * position.units) * terms.baseBps / 10000 + 0.02;
  const carry = 98 * position.units * terms.carryBps / 10000;
  assert.ok(Math.abs(trade.fees - fees) < 1e-12);
  assert.ok(Math.abs(trade.carry - carry) < 1e-12);
  assert.ok(Math.abs(trade.pnl - (gross - fees - carry)) < 1e-12);
  assert.equal(closed.auto.equity, 2500 + trade.pnl);
  assert.ok(portfolioActive(closed));
  for (const corrupt of [
    b => { b.recent[0] = null; }, b => { b.recent.pop(); }, b => { b.recent[0].auto = false; },
    b => { b.recent[0].time = t - 1; }, b => { b.recent[0].pnl += 10; },
    b => { b.recent[1].fees = 0; }, b => { b.recent[1].carry *= -1; },
    b => { b.recent[0].rule = 'other'; }, b => { b.recent[1].reason = 'something'; },
  ]) {
    const copy = structuredClone(closed);
    corrupt(copy);
    assert.throws(() => portfolioActive(copy), /checkpoint/);
  }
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

test('a delayed HYPE channel reversal still closes but cannot enter after the interval rolls', () => {
  const rule = 'channel-900-flip';
  function tick(state, time, price, decision = time) {
    const data = hypeFeed(time,price);
    data.HYPE.history = rows.map(({ time }) => ({ time, open: 100, high: 101, low: 99, close: 100 }));
    return advancePortfolio(state,data,decision,rule);
  }
  const seed = tick(createPortfolio(t+849,rule),t+850,100);
  const held = tick(seed,t+860,101.2);
  assert.equal(held.bots[0].position.direction,1);
  const timely = tick(held,t+899,98.9);
  assert.equal(timely.bots[0].position.direction,-1);
  const delayed = tick(held,t+899,98.9,t+900);
  assert.deepEqual(delayed.recent,timely.recent);
  assert.equal(delayed.recent[0].reason,'signal');
  assert.equal(delayed.bots[0].position,null);
  assert.equal(delayed.bots[0].spent,3);
  assert.equal(delayed.bots[0].status,'Signal expired');
});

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

test('a truncated HYPE journal preserves lifetime totals and rejects fabricated wins', () => {
  const run = createPortfolio(t - 36,hypeRule);
  const opened = advancePortfolio(advancePortfolio(run,hypeFeed(t-30),t-30,hypeRule),hypeFeed(t),t,hypeRule);
  const account = advancePortfolio(opened,hypeFeed(t+15,104),t+15,hypeRule);
  const [leg] = account.bots, [winner] = account.recent;
  assert.ok(winner.pnl > 0);
  // Repeat the same economic outcome. Each pair of timestamps is distinct.
  account.recent = Array.from({ length: 250 }, (_,i) => ({ ...winner,
    openedAt: winner.openedAt + i * 900, time: winner.time + i * 900 }));
  account.lastTick = leg.lastPoint = account.recent.at(-1).time;
  leg.boundary = account.recent.at(-1).openedAt;
  leg.trades = leg.wins = account.auto.trades = account.auto.wins = 251;
  leg.fees = account.auto.fees = winner.fees * 251;
  leg.peak = leg.pnl = 251 * winner.pnl;
  account.auto.peak = account.auto.marked = account.auto.equity = 2500 + leg.pnl;
  assert.ok(portfolioActive(account,hypeRule));
  assert.equal(setPortfolioRunning(account,false,account.lastTick,hypeRule).bots[0].trades,251);
  account.auto.wins = leg.wins = 240;
  assert.throws(() => portfolioActive(account,hypeRule), /checkpoint/);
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

test('news closes only enabled paper Auto after a later adverse mark and charges both legs', () => {
  const sources = ['coindesk', 'decrypt'];
  const reports = sources.map((source, i) => ({
    source, asset: 'ZEC', kind: 'breach', published: t + 2, seen: t + 5, id: String(i).repeat(24),
  }));
  const advance = (state, at, price) => {
    const feeds = feed(t + at, price);
    feeds.ZEC.news = { version: '1.0.0', at: t + 6, sources, reports };
    return advancePortfolio(state, feeds, t + at);
  };
  for (const newsExits of [false, true]) {
    const baseline = advance({ ...active(), newsExits }, 15, 100);
    assert.equal(baseline.recent.length, 0);
    const result = advance(baseline, 30, 99.4);
    assert.equal(result.recent.length, Number(newsExits));
    if (newsExits) {
      assert.equal(result.recent[0].reason, 'news');
      assert.equal(result.recent[0].news.reference, 100);
      assert.ok(result.recent[0].fees > 0);
      assert.equal(result.auto.equity, 2500 + result.recent[0].pnl);
      assert.ok(result.bots.some(b => !b.auto && b.position));
      assert.equal(advance(result, 45, 99.4).recent.length, 1);
    }
    assert.equal(advance(baseline, 30, 97).recent[0].reason, 'stop');
  }
});
