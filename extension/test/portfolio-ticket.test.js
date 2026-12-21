import test from 'node:test';
import assert from 'node:assert/strict';
import { runCommand } from '../src/core/commands.js';
import { createTicketRelay, estimateTicket } from '../src/perps/portfolio-ticket.js';
import { profitFactors } from '../src/perps/portfolio-factors.js';
import { STUDY } from '../src/perps/portfolio-study.js';
import { MARKETS } from '../src/perps/model.js';
import { SIZING } from '../src/perps/portfolio-sizing.js';

const now = 1800000000000;
const args = { symbol: 'SOL', side: 'short', collateral: '12.75', observed: now - 1000 };
const draft = { ...args, rule: 'pullback-900-guard' };
const terms = { ...MARKETS.SOL, baseBps: 6, maxImpactBps: 94, carryBps: 0.3, maintenanceBps: 20 };
const snapshot = { mark: { price: 100, time: args.observed / 1000 }, short: terms };
const runtime = { id: 'id', getURL: path => 'chrome-extension://id/' + path };
const sender = { id: 'id', frameId: 0, tab: { id: 5, active: true }, url: runtime.getURL('src/perps/portfolio.html#bots') };

function fixture(overrides = {}) {
  const created = [], sent = [], data = {};
  const storage = { async get() { return data; }, async set(update) { Object.assign(data, update); } };
  const tabs = {
    async create(tab) { created.push(tab); return { id: 44 }; },
    async get(id) { return { id, active: true, status: 'complete', windowId: 123 }; },
    async sendMessage(...argv) {
      sent.push(argv);
      return { staged: true, unused: 'discard' };
    },
    ...overrides,
  };
  const relay = () => createTicketRelay({ runtime, storage, tabs, now: () => now, wait: async () => {} });
  return { relay, created, sent, data };
}

test('all five USDC routes are restricted to the exact reviewed direction and quantity', async () => {
  for (const symbol of Object.keys(MARKETS)) for (const side of ['long', 'short']) {
    const f = fixture();
    const result = await runCommand({ name: 'reviewPerpsTrade', args: { ...args, symbol, side },
      deps: { store: {}, sender, ticketRelay: f.relay() } });
    assert.deepEqual(f.created, [{ windowId: 123, active: true, url: 'https://jup.ag/perps/' + side + '/USDC-' + symbol }]);
    assert.deepEqual(f.sent, [[44, { type: 'perpsManualDraft', symbol, side, collateral: '12.75',
      expires: args.observed + 30000 }, { frameId: 0 }]]);
    assert.deepEqual(result, { staged: true });
    assert.deepEqual(Object.values(f.data), [args.observed]);
  }
});

test('CLI, API, framed, background and lookalike pages have no manual ticket capability', async () => {
  await assert.rejects(runCommand({ name: 'reviewPerpsTrade', args, deps: { store: {} } }), /extension/);
  const f = fixture();
  for (const bad of [{ id: 'external' }, { frameId: 1 }, { tab: { id: 5, active: false } }, { tab: undefined },
    { url: 'https://jup.ag/' }, { url: sender.url.split('#')[0] + '.fake' }]) {
    await assert.rejects(f.relay()({ ...sender, ...bad }, args));
  }
  assert.equal(f.created.length, 0);
});

test('unsupported coins, leverage overrides, stale marks and invalid amounts never open a tab', async () => {
  const f = fixture();
  for (const bad of [{ symbol: 'USD' }, { side: 'Long' }, { observed: now - 30000 }, { observed: now + 1 },
    ...['', '0', '-1', '1e1', '25.001', 25, '100.01', '01', '11 '].map(collateral => ({ collateral }))]) {
    await assert.rejects(f.relay()(sender, { ...args, ...bad }));
  }
  await assert.rejects(runCommand({ name: 'reviewPerpsTrade', args: { ...args, leverage: 100 },
    deps: { store: {}, sender, ticketRelay: f.relay() } }), /unknown/);
  assert.equal(f.created.length, 0);
});

test('double click, ambiguous reply and worker restart never replay a single review', async () => {
  let attempts = 0;
  const f = fixture({ async sendMessage() { attempts++; throw new Error('tab closed'); } });
  const relay = f.relay();
  const first = relay(sender, args);
  await assert.rejects(relay(sender, args));
  await assert.rejects(first, /tab closed/);
  await assert.rejects(f.relay()(sender, args));
  assert.equal(attempts, 1);
});

test('background, redirected or loading page is never filled', async () => {
  for (const patch of [{ active: false }, { url: 'https://jup.ag/perps/long/USDC-SOL' }, { status: 'loading' }]) {
    const f = fixture({ async get(id) { return { active: true, status: 'complete', ...(id === 44 ? patch : {}) }; } });
    assert.deepEqual(await f.relay()(sender, args), { staged: false });
    assert.equal(f.sent.length, 0);
  }
});

test('preview computes public 10× estimates only and fails on unavailable inputs', () => {
  const quote = estimateTicket(draft, snapshot, now);
  assert.deepEqual(quote.request, args);
  assert.equal(quote.expires, now + 29000);
  assert.ok(Math.abs(quote.position.size - 127.5) < 1e-8);
  assert.ok(quote.position.liquidation > 100 && quote.position.stop > 100 && quote.position.take < 100);
  assert.ok(quote.position.openCost > 0 && quote.carry > 0);
  assert.throws(() => estimateTicket(draft, snapshot, now + 20000));
  assert.throws(() => estimateTicket(draft, { ...snapshot, short: { ...terms, baseBps: undefined } }, now));
  assert.throws(() => estimateTicket({ ...draft, side: 'long' }, snapshot, now));
});

test('manual estimates bind to the requested asset and require usable leverage and maintenance terms', () => {
  for (const change of [
    MARKETS.ETH, { mint: MARKETS.BTC.mint }, { feed: MARKETS.BTC.feed }, { impactStep: MARKETS.ETH.impactStep },
    { max: undefined }, { max: NaN }, { max: 9 }, { max: '250' }, { maintenanceBps: 0 }, { maxImpactBps: 0 },
  ]) assert.throws(() => estimateTicket(draft,{ ...snapshot, short: { ...terms, ...change } },now), /venue terms/);
  assert.throws(() => estimateTicket(draft,null,now), /venue terms/);
  assert.equal(estimateTicket(draft,snapshot,now).position.market.feed,MARKETS.SOL.feed);
});

test('unreadable one-use fences and source tab navigation stop a draft before opening the venue', async () => {
  for (const last of [null, '0', -1, NaN, Infinity, 5.5]) {
    const f = fixture();
    f.data.perpsLastDraftTime = last;
    await assert.rejects(f.relay()(sender,args), /fresh ticket/);
    assert.equal(f.created.length,0);
  }
  for (const changes of [{ pendingUrl: 'https://jup.ag/' }, { url: runtime.getURL('src/ui/popup.html') }]) {
    const f = fixture({ async get() { return { active: true, ...changes }; } });
    await assert.rejects(f.relay()(sender,args), /changed or expired/);
    assert.equal(f.created.length,0);
    assert.equal(f.sent.length,0);
  }
});

test('paired settings are rank independent and incomplete or duplicate cohorts fail', () => {
  const stats = profitFactors(STUDY.rows);
  assert.deepEqual(stats, profitFactors([...STUDY.rows].reverse()));
  assert.equal(stats.guard.test.higher, 41);
  assert.equal(stats.slower.test.higher, 49);
  assert.equal(stats.slower.test.n, 80);
  assert.equal(stats.positive, 37);
  assert.equal(stats.resilient, 5);
  assert.throws(() => profitFactors(STUDY.rows.slice(1)));
  assert.throws(() => profitFactors([...STUDY.rows, STUDY.rows[0]]));
});

test('fixed exposure reproduces all published nets, with loss scaling confined to replay', () => {
  assert.equal(Object.keys(SIZING).length, STUDY.rows.length);
  for (const row of STUDY.rows) {
    const { fixed } = SIZING[row.symbol + '/' + row.rule];
    assert.equal(fixed.net, Number(row.test.net.toFixed(2)));
    assert.equal(fixed.stress, Number(row.stress.net.toFixed(2)));
  }
  const { double2, double8 } = SIZING['ZEC/pullback-900-guard'];
  assert.deepEqual([double2.net, double2.matched, double8.net, double8.auto], [39.02, 27.69, 113.68, -41.71]);
});
