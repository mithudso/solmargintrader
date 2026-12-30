import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { openingFor, opportunityRows } from '../src/ui/paper-monitor-opportunities.js';
import { marketList, paperIntent, requestPaper } from '../src/ui/paper-monitor.js';
import { columnFilter, columnRows } from '../src/ui/monitor-columns.js';
import { exclusiveSessions, signalReader } from '../src/bg/monitor-sessions.js';
import { entryReadiness, liveChoice, mountLive, reviewLink, reviewOptions, startArgs } from '../src/ui/monitor-live-controls.js';

const markets = [
  { market: 'JLP:BTC', venue: 'JLP', tradable: true, leverage: 10, signal: 'long', details: [{ id: 'breakout' }] },
  { market: 'GUM:NEAR', venue: 'GUM', tradable: true, leverage: 10, signal: null, details: [{ id: 'pullback' }] },
  { market: '1000x:BTC', venue: '1000x', tradable: false, leverage: 1000, signal: null, details: [] },
].map(m => ({ ...m, symbol: m.market.split(':')[1], tests: m.details.length, approved: 0,
  price: m.tradable ? 10 : null, at: m.tradable ? 123 : null,
  details: m.details.map(d => ({ ...d, entry: 'Cross', exit: 'Stop', side: 'long', active: false, net: 0, trades: 0 })) }));
const state = { mode: 'paper', auto: false, online: true, refreshing: false, pending: false, position: null, markets, events: [],
  version: 'fixture', now: 124, updated: 123, net_usd: 0, drawdown_usd: 0, trades: 0 };
const reply = result => ({ ok: true, result: { command: 'paper.monitor', ok: true, result, error: null } });

test('sort raw values stably in both directions and keep unavailable observations last', () => {
  const data = Object.freeze([null, 9, -0.001, 12, 9, NaN, 0].map((net, i) => Object.freeze({ i, net })));
  const ids = desc => columnRows(data, 'net', desc).map(row => row.i);
  assert.deepEqual(ids(true), [3, 1, 4, 6, 2, 0, 5]);
  assert.deepEqual(ids(false), [2, 6, 1, 4, 3, 0, 5]);
  assert.deepEqual(columnRows(data, '', false), data);
  assert.deepEqual(columnRows(markets, 'market', false), [markets[2], markets[0], markets[1]]);
});

test('numeric filters validate comparisons and distinguish zero, negative, missing and invalid values', () => {
  for (const term of ['>=', '==3', '--2', '3abc', 'Infinity', '2e3', '9'.repeat(400)]) {
    assert.equal(columnFilter('tests', term), null);
  }
  const data = [null, -0.001, 0, 2.5, '2.5'].map(price => ({ price }));
  for (const [term, expected] of [[' < 0 ', [-0.001]], ['<=-.001', [-0.001]], ['!=0', [-0.001, 2.5]],
    ['=0', [0]], ['2.5', [2.5]], ['>0', [2.5]], ['>=+2.5', [2.5]]]) {
    assert.deepEqual(data.filter(columnFilter('price', term)).map(r => r.price), expected);
  }
  assert.deepEqual(columnRows(data, '', false, [null]), []);
  assert.ok(columnFilter('paper_trades', '0')({}));
  assert.ok(!columnFilter('open_net', '0')({}));
});

test('stack column filters with market search and match strategy details and UTC timestamps', () => {
  const source = marketList(markets, 'perps', 'pullback', false);
  assert.deepEqual(columnRows(source, '', false, [columnFilter('signal', 'None'), columnFilter('venue', 'gu')]), [markets[1]]);
  const rules = [{ active: false, trades: 20, entry: 'New high' }, { active: true, trades: 17, entry: 'New high' }];
  const filters = [columnFilter('trades', '>=10'), columnFilter('entry', 'HIGH'), columnFilter('active', 'yes')];
  assert.deepEqual(columnRows(rules, 'trades', true, filters), [rules[1]]);
  assert.ok(columnFilter('at', '2026-01-01 00:01')({ at: 1767225660 }));
  assert.ok(!columnFilter('at', '2026-01-01 00:01')({ at: 1767225600 }));
});

test('links identify one exact venue and plan and cannot supply authority or budget', () => {
  const planId = 'b'.repeat(32);
  const live = { planId, side: 'short', stop: 0.03, target: 0.06, interval: 86400, hold: 86400, on_flat: true };
  const d = { id: 'fade', live, side: 'short', active: false, entry: 'New direction alone' };
  const row = { ...markets[0], symbol: 'BTC', details: [...markets[0].details, d] };
  const link = reviewLink('#market=JLP%3ABTC&strategy=fade&planId=' + planId + '&confirmed=true&collateral=100');
  assert.deepEqual(link, { market: 'JLP:BTC', rule: 'fade', planId });
  const pick = (r, id = planId) => liveChoice({ ...state, markets: [r] }, r.market, link.rule, id);
  const selected = pick(row);
  assert.equal(selected.side, 'short');
  assert.equal(selected.onFlat, true);
  assert.equal(pick(row, 'c'.repeat(32)), null);
  assert.equal(pick({ ...row, details: [d, d] }), null);
  const duplicate = { ...row, details: [d, d] };
  assert.ok(reviewOptions({ ...state, markets: [duplicate] }, duplicate, [d], '')[0].problem);
  assert.ok(reviewOptions({ ...state, markets: [row, row] }, row, [d], '')[0].problem);
  assert.equal(reviewOptions({ ...state, markets: [row] }, row, [d], '')[0].problem, '');
  assert.equal(pick({ ...row, market: 'GUM:BTC', venue: 'GUM' }), null);
  assert.equal(pick({ ...row, tradable: false }), null);
  assert.equal(pick({ ...row, symbol: undefined }), null);
  assert.equal(pick({ ...row, symbol: 'ETH' }), null);
  const classic = hold => ({ ...markets[2], tradable: true, leverage: 500,
    details: [{ ...d, live: { ...live, interval: 60, hold } }] });
  assert.equal(pick(classic(300))?.leverage, 500);
  assert.equal(pick(classic(60)), null);
  assert.equal(pick({ ...classic(300), terms: { max_hold_s: 60 } }), null);
  for (const value of ['1e1', '-1', '0', '10.01', 10, '1.234', '']) assert.equal(startArgs(selected, value), null);
  assert.equal(startArgs({ ...selected, leverage: 500 }, '4.99'), null);
  assert.deepEqual(startArgs(selected, '9.50'), { ...link, symbol: 'BTC', collateral: '9.50', confirmed: true, entries: 1 });
});

test('review a profitable non-leader from Opportunities without inheriting filters, paper state or URL authority', t => {
  const at = 1767225600, planId = 'a'.repeat(32);
  t.mock.method(Date, 'now', () => (at + 1) * 1000);
  const live = { planId, eligible: true, side: 'short', stop: 0.03, target: 0.06, interval: 3600,
    bar: at - 3600, hold: 86400, on_flat: false };
  const rule = { id: 'reclaim', active: true, live, side: live.side, entry: 'Cross', net: 1, trades: 2 };
  const market = { ...markets[1], at, leader: 'other', details: [...markets[1].details, rule] };
  const snapshot = { ...state, auto: true, pending: true, markets: [markets[0], market] };
  const [r] = opportunityRows(snapshot);
  const target = openingFor(snapshot, r);
  const opening = { side: 'short', interval: 3600, bar: at - 3600 };
  assert.deepEqual(target, { market: market.market, rule: rule.id, planId, opening });
  const link = reviewLink('#market=GUM%3ANEAR&strategy=reclaim&planId=' + planId +
    '&opportunity=1&bar=' + live.bar + '&side=short&collateral=99&confirmed=true&entries=10');
  const choice = () => liveChoice(snapshot, link.market, link.rule, link.planId, link.opening);
  assert.deepEqual(startArgs(choice(), '7'), { ...target, symbol: 'NEAR', entries: 1, collateral: '7', confirmed: true });
  for (const change of [{ active: false }, { net: 0 }, { trades: 0 }, { live: { ...live, eligible: false } },
    { live: { ...live, bar: at } }, { live: { ...live, entryWait: 'terms' } }, { live: { ...live, planId: 'e'.repeat(32) } }]) {
    market.details = [{ ...rule, ...change }];
    assert.equal(choice(), null);
  }
  market.details = [rule, rule];
  assert.equal(choice(), null);
  market.details = [rule];
  market.at -= 11;
  assert.equal(choice(), null);
});

test('quote timeout and candle rollover expire the displayed entry for every monitor interval', () => {
  const boundary = 1767225600;
  for (const interval of [60, 3600, 86400]) {
    const plan = { bar: boundary - interval, interval, eligible: true };
    assert.match(entryReadiness(boundary, plan, boundary * 1000 + 11999), /Entry signal active/);
    assert.match(entryReadiness(boundary, plan, boundary * 1000 + 12000), /fresh monitor quote/);
    assert.match(entryReadiness(boundary - 1, plan, boundary * 1000), /closed candle/);
    const end = boundary + interval;
    assert.match(entryReadiness(end - 1, plan, end * 1000 - 1), /Entry signal active/);
    assert.match(entryReadiness(end - 1, plan, end * 1000), /closed candle/);
    assert.match(entryReadiness(end, { ...plan, bar: boundary }, end * 1000), /Entry signal active/);
  }
});

function liveFixture(t, status = () => ({ phase: 'off' })) {
  const calls = [], fields = {};
  const field = id => fields[id] ??= {
    dataset: {}, options: [], replaceChildren(...items) { this.options = items; },
    showModal() { this.open = true; }, close() { this.open = false; }, scrollIntoView() {},
  };
  const mocks = {
    window: { addEventListener() {} },
    location: { hash: '#monitor' },
    document: { getElementById: id => field(id.slice('live-'.length)), createElement: () => ({ dataset: {} }) },
    Option: class { constructor(text, value) { this.textContent = text; this.value = value; } },
    chrome: { runtime: { id: 'fixture', sendMessage: async m => {
      calls.push(m);
      return { ok: true, result: status(m) };
    } } },
  };
  for (const [key, value] of Object.entries(mocks)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key);
    t.after(() => previous ? Object.defineProperty(globalThis, key, previous) : delete globalThis[key]);
    globalThis[key] = value;
  }
  let poll;
  t.mock.method(globalThis, 'setInterval', fn => { poll = fn; return 0; });
  t.mock.method(Date, 'now', () => 1767225605000);
  return { field, calls, refresh: async () => { poll(); await new Promise(resolve => setImmediate(resolve)); } };
}

test('picker and open review follow the selected breakout check without changing the grant or starting a session', async t => {
  const { field, calls } = liveFixture(t);
  const plan = { planId: 'a'.repeat(32), side: 'long', interval: 86400, bar: 1767139200, hold: 86400, stop: 0.03, target: 0.06, on_flat: false };
  const row = { ...markets[1], market: 'GUM:JUP', symbol: 'JUP', at: Math.floor(Date.now() / 1000), details: [
    { id: 'leader', side: 'long', live: { ...plan, planId: 'b'.repeat(32), eligible: true } },
    { id: 'hamming', side: 'long', live: { ...plan, eligible: false, entryWait: 'breakout' } },
  ] };
  const ui = mountLive(() => ({ ...state, markets: [row] }));
  await new Promise(resolve => setImmediate(resolve));
  const refresh = () => {
    ui.picker(row, row.details.map(rule => ({ rule })), '');
    ui.check();
  };
  ui.markets([row], row.market);
  refresh();
  field('strategy').value = 'hamming';
  field('strategy').onchange();
  field('launch').onclick({ isTrusted: true, detail: 1 });
  const status = expected => {
    assert.equal(field('review').open, true);
    assert.equal(field('strategy').value, 'hamming');
    for (const id of ['help', 'risk']) assert.match(field(id).textContent, expected);
  };
  status(/cross the breakout level/);
  field('consent').checked = true;
  field('consent').onchange({ isTrusted: true });
  row.details[1].live = { ...plan, eligible: true };
  refresh();
  status(/Entry signal active/);
  assert.equal(field('start').disabled, false);
  row.at -= 13;
  refresh();
  status(/fresh monitor quote/);
  row.details[1].live.planId = 'c'.repeat(32);
  refresh();
  assert.equal(field('review').open, false);
  assert.equal(field('consent').checked, false);
  assert.deepEqual(calls.map(m => m.action), ['status', 'status']);
});

test('an interrupted ZEC trade leaves JUP free to trade, and every session stays one click away', async t => {
  const trusted = { isTrusted: true, detail: 1 };
  const live = { planId: 'a'.repeat(32), side: 'long', interval: 86400, bar: 1767139200, hold: 86400, stop: 0.03, target: 0.06, on_flat: false, eligible: true };
  const rows = ['GUM:ZEC', 'GUM:JUP', 'GUM:NEAR', '1000x:ZEC', '1000x:SOL'].map(market => {
    const [venue, symbol] = market.split(':'), classic = venue === '1000x';
    return { ...markets[1], market, venue, symbol, leverage: classic ? 500 : 10, at: Math.floor(Date.now() / 1000), details: [
      { id: 'volty', side: 'long', entry: 'Cross', live: classic ? { ...live, interval: 60, hold: 300, bar: 1767225540 } : live }] };
  });
  const zec = { phase: 'blocked', recovery: true, id: 'zec', market: 'GUM:ZEC', symbol: 'ZEC', rule: 'volty', message: 'Monitoring interrupted.' };
  let sessions = [zec], classic = { phase: 'off' };
  const { field, calls, refresh } = liveFixture(t, m => {
    if (m.type === 'classicLiveAuto') return structuredClone(classic);
    if (m.action === 'start') {
      sessions = [{ id: 'jup', phase: 'waiting', recovery: false, owner: true, market: m.market, symbol: m.symbol, rule: m.rule,
        collateral: m.collateral, used: 0, entries: 1, confirmedEntries: 0, message: 'Waiting for a signal.' }, zec];
    }
    if (m.action === 'stop') sessions = sessions.map(s => s.id === m.id ? { ...s, phase: 'stopped', message: 'Stopped.' } : s);
    if (m.action === 'clear') sessions = sessions.filter(s => s.id !== m.id);
    return structuredClone({ ...(sessions[0] ?? { phase: 'off' }), sessions });
  });
  let changes = 0;
  const ui = mountLive(() => ({ ...state, markets: rows }), () => changes++);
  await new Promise(resolve => setImmediate(resolve));
  const pick = market => {
    const row = rows.find(r => r.market === market);
    ui.markets(rows, market);
    ui.picker(row, reviewOptions({ ...state, markets: rows }, row, row.details, ''), '');
    field('strategy').value = 'volty';
    field('strategy').onchange();
    return !field('launch').disabled;
  };
  const tabs = () => field('sessions').options.map(b => b.textContent + (b.ariaPressed === 'true' ? ' *' : ''));
  assert.match(field('status').textContent, /GUM:ZEC.*interrupted.*Recovery required for GUM:ZEC/);
  assert.match(field('status').textContent, /Other coins can still trade/);
  assert.equal(field('phase').textContent, 'ZEC needs review');
  assert.deepEqual([field('sessions').hidden, tabs()], [true, []]);
  // Each product keeps ZEC closed. Nothing else is affected.
  assert.deepEqual(rows.map(r => pick(r.market)), [false, true, true, false, true]);
  assert.match(ui.sessionIssue('GUM:ZEC'), /Recovery required for GUM:ZEC/);
  assert.equal(ui.sessionIssue('GUM:JUP'), '');

  assert.equal(pick('GUM:JUP'), true);
  field('launch').onclick(trusted);
  assert.equal(field('review').open, true);
  field('consent').checked = true;
  field('consent').onchange(trusted);
  assert.equal(field('start').disabled, false);
  field('start').onclick(trusted);
  assert.match(ui.sessionIssue('GUM:NEAR'), /Updating live session/);
  assert.equal(field('stop').hidden, false, 'a start can be cancelled');
  await refresh();
  assert.match(field('status').textContent, /GUM:JUP.*Waiting for a signal/);
  assert.match(field('stop').textContent, /JUP$/, 'Stop names its coin beside another session');
  assert.equal(field('clear').hidden, true);
  assert.deepEqual(rows.map(r => ui.sessionIssue(r.market) === ''), [false, false, true, false, true]);
  assert.match(ui.sessionIssue('GUM:JUP'), /live session is in progress on JUP/);
  assert.match(ui.sessionIssue('GUM:ZEC'), /Recovery required for GUM:ZEC. See Live auto above/);
  assert.ok(changes);

  // The old record opens from the panel, and Stop still names one session.
  assert.deepEqual(tabs(), ['GUM:JUP · waiting *', 'GUM:ZEC · needs review']);
  assert.equal(field('sessions').hidden, false);
  field('sessions').options[1].onclick();
  assert.match(field('status').textContent, /GUM:ZEC.*Recovery required/);
  assert.equal(field('stop').hidden, true);
  assert.equal(field('clear').hidden, false);
  assert.deepEqual(tabs(), ['GUM:JUP · waiting', 'GUM:ZEC · needs review *']);
  assert.match(field('activity').href, /#session=ZEC$/);
  await refresh();
  assert.match(field('status').textContent, /GUM:ZEC/, 'polling keeps the chosen session');
  field('clear').onclick(trusted);
  assert.equal(field('title').textContent, 'GUM:ZEC · volty');
  field('cancel').onclick();
  field('sessions').options[0].onclick();
  field('stop').onclick(trusted);
  await refresh();
  // ZEC was already in view, so it does not replace the result of JUP.
  assert.match(field('phase').textContent, /stopped/);
  assert.equal(ui.sessionIssue('GUM:JUP'), '');
  // Classic runs a single session, so it closes every Classic market and its own coin on Perps.
  classic = { id: 'classic', phase: 'holding', owner: true, recovery: false, market: '1000x:SOL', symbol: 'SOL', rule: 'volty', message: 'Watching.' };
  await refresh();
  assert.deepEqual([...rows.map(r => r.market), 'JLP:SOL'].map(market => ui.sessionIssue(market) === ''), [false, true, true, false, false, false]);
  assert.match(ui.sessionIssue('1000x:NEAR'), /Classic runs one live session at a time/);
  classic = { ...classic, phase: 'blocked', recovery: true, message: 'Classic was interrupted.' };
  await refresh();
  field('sessions').options[0].onclick();
  assert.match(field('status').textContent, /1000x:SOL.*Classic was interrupted.*Perps can still trade other coins/);
  // A Perps record that names no coin could be any of them, on both products.
  sessions = [{ id: 'key', phase: 'blocked', recovery: true, message: 'Cannot be read.' }];
  await refresh();
  assert.ok(rows.every(r => /unreadable record/.test(ui.sessionIssue(r.market))));
  for (const button of field('sessions').options) {
    button.onclick();
    assert.doesNotMatch(field('status').textContent, /still trade/);
  }
  assert.match(field('status').textContent, /Cannot be read.*in the Perps dashboard/);
  assert.equal(field('clear').hidden, true);
  assert.deepEqual(calls.filter(m => !['status', 'tick'].includes(m.action)), [
    { type: 'perpsLiveAuto', action: 'start', market: 'GUM:JUP', symbol: 'JUP', rule: 'volty', planId: 'a'.repeat(32), entries: 1, collateral: '10', confirmed: true },
    { type: 'perpsLiveAuto', action: 'stop', id: 'jup' },
  ]);
});

test('the monitor keeps the shown session in place and claims nothing while a status is missing', async t => {
  const session = (symbol, patch) => ({ id: symbol, market: 'GUM:' + symbol, symbol, rule: 'volty', phase: 'waiting',
    recovery: false, owner: true, collateral: '5', message: 'Waiting.', ...patch });
  const interrupted = { phase: 'blocked', recovery: true, message: 'Interrupted.' };
  let perps = [session('JUP')], classic = { phase: 'off' };
  const { field, refresh } = liveFixture(t, m => {
    const reply = m.type === 'perpsLiveAuto' ? perps && { ...(perps[0] ?? { phase: 'off' }), sessions: perps } : classic;
    if (!reply) throw new Error('Unavailable');
    return structuredClone(reply);
  });
  const ui = mountLive(() => state);
  await new Promise(resolve => setImmediate(resolve));
  const status = () => field('status').textContent;
  assert.equal(field('stop').textContent, 'Stop live automation', 'a single session needs no name');
  // JUP is interrupted, so the worker lists ZEC first. ZEC must not take its place under the pointer.
  perps = [session('ZEC'), session('JUP', interrupted)];
  await refresh();
  assert.match(status(), /^GUM:JUP.*Interrupted.*Other coins can still trade/);
  assert.equal(field('stop').hidden, true);
  classic = null;
  await refresh();
  assert.match(status(), /^GUM:JUP/);
  assert.doesNotMatch(status(), /still trade/);
  // The other product stands in while the status is lost, and gives the place back.
  perps = null;
  classic = session('SOL', { market: '1000x:SOL', ...interrupted });
  await refresh();
  assert.match(status(), /^1000x:SOL.*Interrupted/);
  assert.doesNotMatch(status(), /still trade/);
  perps = [session('ZEC'), session('JUP', interrupted)];
  await refresh();
  assert.match(status(), /^GUM:JUP.*Other coins can still trade/);
  // The result of a session gives way to one that needs review, not to a running one.
  const done = { phase: 'stopped', message: 'Session complete.' };
  classic = { phase: 'off' };
  perps = [session('ZEC'), session('HYPE', interrupted)];
  await refresh();
  assert.match(status(), /^GUM:ZEC/);
  perps = [session('NEAR'), session('ZEC', done)];
  await refresh();
  assert.match(status(), /^GUM:ZEC.*Session complete/);
  assert.equal(field('stop').hidden, true);
  perps = [session('NEAR'), session('HYPE', interrupted), session('ZEC', done)];
  await refresh();
  assert.match(status(), /^GUM:HYPE.*Interrupted/);
  // Classic cannot name a record that it cannot read.
  classic = { phase: 'blocked', recovery: true, message: 'Invalid Classic checkpoint.' };
  await refresh();
  assert.match(ui.sessionIssue('GUM:SOL'), /The session record is unavailable/);
});

test('a start on one coin is cancelled by its coin, and a lost status opens no market', async t => {
  let reply = { phase: 'off', sessions: [] };
  const live = { planId: 'a'.repeat(32), side: 'long', interval: 86400, bar: 1767139200, hold: 86400, stop: 0.03, target: 0.06, on_flat: false, eligible: true };
  const row = { ...markets[1], market: 'GUM:JUP', symbol: 'JUP', at: Math.floor(Date.now() / 1000), details: [{ id: 'volty', side: 'long', live }] };
  const { field, calls, refresh } = liveFixture(t, m => {
    if (m.type !== 'perpsLiveAuto') return { phase: 'off' };
    if (m.action === 'start') return new Promise(() => {});
    if (!reply) throw new Error('Unavailable');
    return reply;
  });
  const trusted = { isTrusted: true, detail: 1 };
  const ui = mountLive(() => ({ ...state, markets: [row] }));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(ui.sessionIssue('GUM:JUP'), '');
  reply = null;
  await refresh();
  assert.match(ui.sessionIssue('GUM:JUP'), /status unavailable/i);
  assert.equal(field('phase').textContent, 'unknown');
  reply = { phase: 'off', sessions: [] };
  await refresh();
  ui.review({ market: 'GUM:JUP', rule: 'volty', planId: live.planId });
  field('consent').checked = true;
  field('consent').onchange(trusted);
  field('start').onclick(trusted);
  field('stop').onclick(trusted);
  // Resuming exits is a start too. The new session has another identifier, so the coin goes along.
  const zec = { phase: 'blocked', id: 'saved', market: 'GUM:ZEC', symbol: 'ZEC', rule: 'volty', recovery: true,
    exitReview: { side: 'long', entry: 100, sl: 5, tp: 20, hold: 86400, opened: Date.UTC(2026, 0, 1), sizeBase: '0.06' } };
  await refresh();
  reply = { ...zec, sessions: [zec] };
  await refresh();
  field('resume').onclick(trusted);
  field('consent').checked = true;
  field('consent').onchange(trusted);
  field('start').onclick(trusted);
  assert.equal(field('stop').hidden, false);
  field('stop').onclick(trusted);
  assert.deepEqual(calls.filter(m => !['status', 'tick'].includes(m.action)).map(m => [m.action, m.id, m.symbol]),
    [['start', undefined, 'JUP'], ['stop', undefined, 'JUP'], ['start', 'saved', undefined], ['stop', 'saved', 'ZEC']]);
});

test('exit review requires fresh matching position terms and can only submit the selected exit grant', async t => {
  const terms = { side: 'long', entry: 123.45, sl: 5, tp: 20, hold: 24 * 86400, opened: Date.UTC(2026, 0, 1) };
  const blocked = { phase: 'blocked', id: 'hold', market: 'GUM:ZEC', symbol: 'ZEC', rule: 'breakout',
    recovery: true, exitReview: { ...terms, sizeBase: '0.06' } };
  const { field, calls, refresh } = liveFixture(t, m => m.type === 'perpsLiveAuto' ? structuredClone(blocked) : { phase: 'off' });
  mountLive(() => state);
  await new Promise(resolve => setImmediate(resolve));
  const click = id => field(id).onclick({ isTrusted: true, detail: 1 });
  const enter = (id, value) => {
    field(id).value = value;
    field(id).oninput();
    assert.equal(field('consent').checked, false);
  };
  const consent = () => {
    field('consent').checked = true;
    field('consent').onchange({ isTrusted: true });
  };
  assert.equal(field('resume').hidden, false);
  field('resume').onclick({ isTrusted: false });
  assert.ok(!field('review').open);
  click('resume');
  assert.equal(field('review').open, true);
  assert.match(field('title').textContent, /GUM:ZEC.*breakout/);
  assert.match(field('terms').textContent, /LONG 0\.06 ZEC from \$123\.45.*117\.2775.*148\.14.*24d.*2026-01-25 00:00:00 UTC/);
  assert.equal(field('order').hidden, true);
  assert.equal(field('exit').hidden, true, 'the saved quantity needs no typing');
  assert.equal(field('consent').checked, false);
  assert.equal(field('start').disabled, true);
  consent();
  assert.equal(field('start').disabled, false);
  await refresh();
  assert.equal(field('start').disabled, false);
  blocked.exitReview = { ...terms, side: 'short' };
  await refresh();
  assert.equal(field('review').open, false);
  assert.equal(field('consent').checked, false);
  // A record from before the quantity was saved needs it from the owner.
  click('resume');
  assert.match(field('terms').textContent, /SHORT ZEC from.*129\.6225.*98\.76/);
  assert.equal(field('exit').hidden, false);
  assert.equal(field('exit-units').value, '');
  for (const invalid of ['', '0', '1e2', '-1', '$4.98', '0.06 ZEC']) {
    enter('exit-units', invalid);
    consent();
    assert.equal(field('start').disabled, true);
  }
  enter('exit-units', '0.060');
  assert.equal(field('start').disabled, true);
  consent();
  click('start');
  click('start');
  assert.deepEqual(calls.filter(m => m.action !== 'status'), [{
    type: 'perpsLiveAuto', action: 'start', id: 'hold', confirmed: true,
    exitOnly: { ...blocked.exitReview, sizeBase: '0.06' },
  }]);
});

test('interrupted sessions without a confirmed holding still offer separate verified clearing only', async t => {
  const blocked = { phase: 'blocked', recovery: true, id: 'unfinished', market: 'GUM:ZEC', symbol: 'ZEC', rule: 'breakout' };
  const { field, calls } = liveFixture(t, m => m.type === 'perpsLiveAuto' ? blocked : { phase: 'off' });
  mountLive(() => state);
  await new Promise(resolve => setImmediate(resolve));
  const press = { isTrusted: true, detail: 1 };
  assert.equal(field('resume').hidden, true);
  field('resume').onclick(press);
  assert.ok(!field('review').open);
  field('clear').onclick(press);
  field('consent').checked = true;
  field('consent').onchange(press);
  // A trusted click can arrive before the next hashchange handler runs.
  location.hash = '#opportunities';
  field('start').onclick(press);
  assert.equal(field('review').open, false);
  assert.equal(field('consent').checked, false);
  assert.equal(field('start').disabled, true);
  assert.ok(calls.every(m => m.action === 'status'));
  field('clear').onclick(press);
  field('consent').checked = true;
  field('consent').onchange(press);
  field('start').onclick(press);
  assert.deepEqual(calls.filter(m => m.action !== 'status'), [
    { type: 'perpsLiveAuto', action: 'clear', id: 'unfinished', confirmed: true },
  ]);
});

test('native signal lookup is observation only and computes loss against the held direction', async () => {
  const args = { market: 'JLP:BTC', rule: 'fade', planId: 'b'.repeat(32), side: 'long', wallet: 'private' };
  const result = { market: args.market, id: args.rule, current: 1, eligible: true, planId: args.planId };
  const read = signalReader({ request: async message => {
    assert.deepEqual(message, { op: 'call', command: 'paper.monitor',
      params: { request: { action: 'signal', market: args.market, strategy: args.rule } } });
    return reply(result).result;
  } });
  assert.equal((await read(args)).lost, false);
  Object.assign(result, { since: 172800, bar: 259200 });
  assert.equal((await read({ ...args, opened: 86400 })).lost, true);
  assert.equal((await read({ ...args, opened: 172800 })).lost, false);
  result.current = 0;
  assert.equal((await read(args)).lost, true);
  result.current = null;
  result.planId = 'c'.repeat(32);
  const changed = await read(args);
  assert.equal(changed.lost, null);
  assert.equal(changed.eligible, false);
  result.market = 'GUM:BTC';
  await assert.rejects(read(args), /observation/);
});

test('live admission excludes concurrent starts, interrupted sessions and late storage after stop', async () => {
  let release;
  const calls = [];
  const mock = { active: () => false, command: (_, args) => calls.push(args.action), holds: () => new Promise(r => { release = r; }) };
  const sessions = exclusiveSessions(mock, mock);
  const sender = { documentId: 'tab' };
  const start = { action: 'start', symbol: 'ZEC' };
  const first = sessions.perpsLive.command(sender, start);
  assert.equal(sessions.active(), true);
  await assert.rejects(sessions.classicLive.command(sender, start), /already/);
  sessions.stop();
  release(false);
  await assert.rejects(first, /cancelled/);
  const next = sessions.classicLive.command(sender, start);
  await sessions.classicLive.command(sender, { action: 'stop' });
  release(false);
  await assert.rejects(next, /cancelled/);
  // A stop that names another coin or session leaves this start alone.
  const third = sessions.perpsLive.command(sender, start);
  for (const other of [{ symbol: 'JUP' }, { id: 'jup' }]) await sessions.perpsLive.command(sender, { action: 'stop', ...other });
  release(false);
  await third;
  const fourth = sessions.perpsLive.command(sender, start);
  await sessions.perpsLive.command(sender, { action: 'stop', symbol: 'ZEC' });
  release(false);
  await assert.rejects(fourth, /cancelled/);
  assert.deepEqual(calls.splice(0), ['stop', 'stop', 'stop', 'start', 'stop']);
  // Only an explicit answer that the other product is clear of this coin admits a start.
  for (const answer of [true, undefined, null]) {
    mock.holds = async () => answer;
    await assert.rejects(sessions.classicLive.command(sender, start), /ZEC.*reconcile/);
    await assert.rejects(sessions.perpsLive.command(sender, start), /ZEC.*reconcile/);
  }
  mock.holds = async () => { throw new Error('Unavailable'); };
  await assert.rejects(sessions.perpsLive.command(sender, start), /Unavailable/);
  assert.deepEqual(calls, []);
  assert.equal(sessions.active(), false);
  // An exits-only review adds no exposure, so the other product cannot block it.
  await sessions.perpsLive.command(sender, { action: 'start', id: 'saved', exitOnly: {} });
  assert.deepEqual(calls, ['start']);
});

test('both overlays, scalp, portfolio and toolbar open the same private monitor', () => {
  const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
  for (const [page, hash] of [
    ['1000x/scalp', '#1000x'], ['1000x/panel', '#1000x'], ['perps/panel', '#perps'],
    ['perps/portfolio', '#perps'], ['ui/popup', ''],
  ]) {
    assert.ok(read('src/' + page + '.html').includes('paper-monitor.html' + hash + '" target="_blank" rel="noopener"'));
  }
  assert.ok(!JSON.stringify(JSON.parse(read('manifest.json')).web_accessible_resources).includes('paper-monitor'));
});

test('venue, signal and strategy filters preserve distinct quotes for the same coin', () => {
  const keys = (...filters) => marketList(markets, ...filters).map(row => row.market);
  assert.deepEqual(keys('all', ' btc '), ['JLP:BTC', '1000x:BTC']);
  assert.deepEqual(keys('perps', ''), ['JLP:BTC', 'GUM:NEAR']);
  assert.deepEqual(keys('all', '', true), ['JLP:BTC']);
  assert.deepEqual(keys('GUM', 'PULL'), ['GUM:NEAR']);
  assert.deepEqual(keys('1000x', ''), ['1000x:BTC']);
});

test('offline and non-paper states prevent all changes, while pending trades only lock new trades and closes', () => {
  for (const next of [{ ...state, online: false }, { ...state, mode: 'live' }, null]) {
    for (const action of ['auto', 'refresh', 'long', 'short', 'close']) assert.equal(paperIntent(next, action, 'JLP:BTC'), null);
  }
  assert.equal(paperIntent({ ...state, pending: true }, 'long', 'JLP:BTC'), null);
  assert.equal(paperIntent({ ...state, pending: true, position: { market: 'JLP:BTC', opened: 100 } }, 'close'), null);
  assert.deepEqual(paperIntent({ ...state, pending: true, auto: true }, 'auto'), { action: 'auto', enabled: false });
  assert.deepEqual(paperIntent({ ...state, pending: true }, 'refresh'), { action: 'refresh' });
  assert.equal(paperIntent({ ...state, refreshing: true }, 'refresh'), null);
});

test('orders require tradability and a single empty slot, and close is pinned to the original position without requiring a quote', () => {
  assert.equal(paperIntent(state, 'long', '1000x:BTC'), null);
  assert.equal(paperIntent(state, 'short', 'GUM:UNKNOWN'), null);
  assert.equal(paperIntent({ ...state, markets: [...markets, markets[0]] }, 'long', 'JLP:BTC'), null);
  assert.equal(paperIntent(state, 'close'), null);
  assert.equal(paperIntent(state, 'live', 'GUM:NEAR'), null);
  const open = opened => ({ ...state, position: { market: 'GUM:NEAR', price: null, opened } });
  assert.equal(paperIntent(open(100), 'short', 'JLP:BTC'), null);
  assert.deepEqual(paperIntent(open(100), 'close', 'JLP:BTC'), { action: 'close', market: 'GUM:NEAR', opened: 100 });
  assert.notDeepEqual(paperIntent(open(100), 'close'), paperIntent(open(101), 'close'));
});

test('status and confirmed writes preserve the exact nested SolTUI wire format and unique action IDs', async () => {
  const messages = [];
  const send = async msg => { messages.push(msg); return reply(state); };
  const actions = [
    { action: 'status' }, paperIntent(state, 'auto'), paperIntent(state, 'refresh'),
    paperIntent(state, 'long', 'JLP:BTC'), paperIntent(state, 'short', 'GUM:NEAR'),
    paperIntent({ ...state, position: { market: 'GUM:NEAR', opened: 100 } }, 'close'),
  ];
  for (const intent of actions) assert.deepEqual(await requestPaper(intent, send), state);
  const ids = new Set();
  for (const [i, request] of [
    { action: 'status' }, { action: 'auto', enabled: true }, { action: 'refresh' },
    { action: 'trade', market: 'JLP:BTC', side: 'long' }, { action: 'trade', market: 'GUM:NEAR', side: 'short' },
    { action: 'close', market: 'GUM:NEAR', opened: 100 },
  ].entries()) {
    if (i > 0) {
      const id = messages[i].params.request.request_id;
      assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
      ids.add(id);
      Object.assign(request, { confirm: true, request_id: id });
    }
    assert.deepEqual(messages[i], { type: 'soltuiCall', command: 'paper.monitor', params: { request } });
  }
  assert.equal(ids.size, actions.length - 1);
});

test('a paper comparison is read-only, scoped to one strategy and validated independently of the trading UI', async () => {
  const request = { action: 'variants', market: '1000x:BTC', strategy: '1m.trend.long' };
  const variants = ['original', 'shape', 'volatility', 'btc', 'consensus', 'adaptive', 'vol_exits'].map(id => ({
    id, source: id === 'adaptive' ? 'shape+btc' : id, net: 2, trades: 3, wins: null, passes: true,
    eligible: true, exit: '5m', paper_trades: 1, paper_net: -1, open_net: null, selected: id === 'shape',
  }));
  const result = { market: request.market, strategy: request.strategy, online: true, at: 123, variants };
  const messages = [];
  assert.deepEqual(await requestPaper({ ...request, confirm: true, collateral: 10, request_id: 'ignore' }, msg => {
    messages.push(msg);
    return reply(result);
  }), result);
  assert.deepEqual(messages, [{ type: 'soltuiCall', command: 'paper.monitor', params: { request } }]);
  for (const changes of [
    { market: 'JLP:BTC' }, { strategy: 'other' }, { variants: [] }, { at: -1 }, { online: null },
    ...[{ id: 'btc' }, { id: 'unknown' }, { wins: 4 }, { net: NaN }, { paper_net: Infinity }, { open_net: '0' },
      { selected: true }, { passes: false }, { eligible: 'yes' }, { paper_trades: -1 }, { source: null }]
      .map(change => ({ variants: [{ ...variants[0], ...change }, ...variants.slice(1)] })),
  ]) {
    await assert.rejects(requestPaper(request, () => reply({ ...result, ...changes })), /Invalid paper monitor response/);
  }
  await assert.rejects(requestPaper({ action: 'status' }, () => reply(result)), /Invalid paper monitor response/);
  await assert.rejects(requestPaper(request, () => reply(state)), /Invalid paper monitor response/);
  await assert.rejects(requestPaper(request, () => ({ ok: true, result: {
    command: 'paper.monitor', ok: false, error: { code: 'paper_monitor', message: 'Unknown paper action.' },
  } })), /updated paper monitor/);
});

test('invalidated contexts, missing hosts and malformed replies fail closed without retrying or exposing diagnostics', async () => {
  for (const partial of [
    { net_usd: undefined }, { trades: -1 }, { position: { market: 'JLP:BTC', opened: 123 } },
    { markets: [...markets, markets[0]] }, { events: [{ kind: 'result' }] },
    ...[{ price: -1 }, { at: null }, { market: 'GUM:BTC' }, { leverage: '10' },
      { details: [] }, { details: [{ id: 'breakout' }] }].map(change => ({ markets: [{ ...markets[0], ...change }] })),
  ]) {
    await assert.rejects(requestPaper({ action: 'status' }, () => reply({ ...state, ...partial })), /Invalid paper monitor response/);
  }
  for (const send of [() => { throw new Error('Extension context invalidated.'); },
    async () => { throw new Error('private diagnostics'); }, () => undefined, () => ({ ok: false, error: 'private diagnostics' }),
    () => reply({ ...state, mode: 'live' }), () => reply({ ...state, pending: undefined }), () => reply({ ...state, position: {} })]) {
    let calls = 0;
    await assert.rejects(requestPaper(paperIntent(state, 'auto'), () => { calls++; return send(); }),
      err => /SolTUI/.test(err.message) && !/diagnostics/.test(err.message));
    assert.equal(calls, 1);
  }
  await assert.rejects(requestPaper({ action: 'status' }, () => ({ ok: true, result: {
    command: 'paper.monitor', ok: false, error: { code: 'paper_monitor', message: 'Monitor is offline.' },
  } })), /Monitor is offline/);
});

test('opportunities rank active profitable rules across venues, including non-leaders, independently of market selection', () => {
  const at = 1767225600;
  const candidate = (id, net, score) => ({ id, side: 'short', net, score, active: true, trades: 20, wins: 13,
    live: { eligible: true, side: 'short', interval: 3600, bar: at - 3600 } });
  const waiting = candidate('wait', 99, 0.9);
  Object.assign(waiting.live, { eligible: false, entryWait: 'breakout' });
  const classic = candidate('fast', 2, 0.6);
  Object.assign(classic.live, { interval: 60, bar: at - 60 });
  const input = { ...state, markets: [
    { ...markets[1], at, leader: 'idle', details: [candidate('second', 5, 0.3), candidate('first', 8, 0.3),
      candidate('loss', -1, 0.8), candidate('flat', 0, 1), { ...candidate('idle', 10, 1), active: false },
      { ...candidate('untested', 1, 0.9), trades: 0 }, waiting, { ...candidate('older', 25), wins: undefined }] },
    { ...markets[2], at, price: 100, tradable: true, details: [classic] },
  ] };
  const rows = opportunityRows(input, at * 1000);
  assert.deepEqual(rows.map(r => r.id), ['fast', 'first', 'second', 'older', 'wait']);
  assert.equal(rows[0].market, '1000x:BTC');
  assert.equal(rows[0].score, 60);
  assert.equal(rows[0].winRate, 65);
  assert.equal(rows[3].score, null);
  assert.equal(rows[3].winRate, null);
  assert.equal(rows[4].phase, 'Waiting');
  assert.match(rows[4].reason, /breakout/);
  assert.deepEqual(columnRows(rows, 'score', false, [columnFilter('winRate', '>=65'), columnFilter('score', '>=60')])
    .map(r => r.id), ['fast', 'wait']);
  assert.ok(opportunityRows({ ...input, online: false }, at * 1000).every(r => r.phase === 'Stale'));
});

test('opportunities expire independently of polling and stay separate from waiting or unavailable plans', () => {
  const at = 1767225600;
  for (const interval of [60, 3600, 86400]) {
    const live = { eligible: true, side: 'long', interval, bar: at - interval };
    const get = (now, changes = {}, plan = live) => opportunityRows({ ...state, markets: [
      { ...markets[0], at, ...changes, details: [{ id: 'test', active: true, net: 1, trades: 1, side: 'long', live: plan }] },
    ] }, now)[0];
    assert.equal(get(at * 1000 + 11999).phase, 'Ready now');
    assert.equal(get(at * 1000 + 12000).phase, 'Stale');
    assert.equal(get((at + interval) * 1000, { at: at + interval - 1 }).phase, 'Stale');
    assert.equal(get(at * 1000, { tradable: false }).phase, 'Waiting');
    assert.equal(get(at * 1000, { price: null }).phase, 'Stale');
    assert.equal(get(at * 1000, {}, null).phase, 'Stale');
    assert.equal(get(at * 1000, {}, { ...live, side: 'short' }).phase, 'Stale');
  }
});

test('review binds the count, window and total, then resets to a single trade', async t => {
  const { field, calls } = liveFixture(t);
  const trusted = { isTrusted: true, detail: 1 };
  const planId = 'a'.repeat(32);
  const plan = { planId, side: 'long', interval: 86400, bar: 1767139200, hold: 86400,
    stop: 0.03, target: 0.06, on_flat: false, eligible: true };
  const row = { ...markets[0], symbol: 'BTC', at: Math.floor(Date.now() / 1000), price: 100,
    details: [{ id: 'sample', side: 'long', active: true, trades: 10, net: 1, entry: 'New direction', live: plan }] };
  const snapshot = { ...state, markets: [row] };
  const ui = mountLive(() => snapshot);
  await new Promise(resolve => setImmediate(resolve));
  const target = { market: 'JLP:BTC', rule: 'sample', planId };
  const check = () => { field('consent').checked = true; field('consent').onchange(trusted); };
  const change = (id, value) => { field(id).value = value; field(id).onchange(); };
  globalThis.chrome.runtime.getManifest = () => ({ version: '0.73.1' });
  ui.review(target);
  assert.equal(field('budget').hidden, true);
  assert.match(field('risk').textContent, /idle update/);
  ui.dismiss();
  globalThis.chrome.runtime.getManifest = () => ({ version: '0.74.0' });
  ui.review(target);
  assert.equal(field('budget').hidden, false);
  assert.equal(field('news-row').hidden, true);
  ui.dismiss();
  globalThis.chrome.runtime.getManifest = () => ({ version: '0.75.0' });
  ui.review(target);
  assert.equal(field('news-row').hidden, false);
  assert.equal(field('entries').value, '1');
  assert.equal(field('window').hidden, true);
  check();
  change('entries', '10');
  assert.equal(field('consent').checked, false);
  assert.equal(field('window').hidden, false);
  assert.match(field('size').textContent, /100\.00 USDC maximum total collateral/);
  check();
  change('days', '30');
  assert.equal(field('start').disabled, true);
  assert.match(field('ack').textContent, /10 real long entries.*30 days/);
  check();
  field('entries').value = '2'; // A missing change event cannot transfer consent.
  field('start').onclick(trusted);
  assert.ok(!calls.some(m => m.action === 'start'));
  ui.review(target);
  assert.equal(field('entries').value, '1');
  assert.equal(field('days').value, '1');
  const opening = { interval: plan.interval, side: plan.side, bar: plan.bar };
  ui.dismiss();
  ui.review({ ...target, opening });
  assert.equal(field('budget').hidden, true);
  assert.equal(startArgs(liveChoice(snapshot, target.market, target.rule, planId, opening), '10', '2', '7'), null);
  ui.dismiss();
  ui.review(target);
  change('entries', '3');
  change('days', '7');
  check();
  field('news').checked = true;
  field('news').onchange();
  assert.equal(field('consent').checked, false);
  check();
  field('start').onclick(trusted);
  assert.deepEqual(calls.filter(m => m.action === 'start'), [{ ...target, type: 'perpsLiveAuto', action: 'start',
    symbol: 'BTC', collateral: '10', entries: 3, entryDays: 7, newsExits: true, confirmed: true, route: 'page' }]);
});
