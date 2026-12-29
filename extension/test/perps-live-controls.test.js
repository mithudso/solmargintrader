import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { validatePerpsSession } from '../src/core/risk.js';
import { coinFree, entryWindow, linkedProfile, liveLimits, liveSession, mountLiveControls, reviewTerms } from '../src/perps/live-controls.js';

test('live timing distinguishes a cutoff, exhausted entries and inactive or unknown states', () => {
  const entryDeadline = Date.UTC(2026, 11, 21, 17, 20);
  const session = { phase: 'holding', entryDeadline, used: 1, entries: 2 };
  assert.equal(entryWindow(session, entryDeadline - 1), 'Entry cutoff 2026-12-21 17:20:00 UTC');
  assert.equal(entryWindow(session, entryDeadline), 'Entry cutoff passed · No further entries');
  assert.match(entryWindow({ ...session, used: 2 }, entryDeadline - 500), /limit reached/);
  for (const phase of ['off', 'blocked', 'stopped', 'unknown'])
    assert.equal(entryWindow({ ...session, phase }, entryDeadline), '');
  for (const value of [undefined, NaN, -1, '123', Number.MAX_SAFE_INTEGER])
    assert.equal(entryWindow({ ...session, entryDeadline: value }, entryDeadline), '');
});

test('activity deep links resolve a single exact live profile and never import authorization', () => {
  const row = { symbol: 'SOL', rule: 'channel-600-guard' };
  const rows = [{ ...row, symbol: 'BTC' }, { ...row, rule: 'channel-600-flip' }, row];
  const link = '#review=SOL&rule=channel-600-guard';
  assert.equal(linkedProfile(rows, link), row);
  for (const hash of ['#review=SOL', '#review=BNB&rule=channel-600-guard', '#review=SOL&rule=other',
    link + '&review=BTC', link + '&rule=channel-600-flip', link + '&confirmed=true', link + '&collateral=20'])
    assert.equal(linkedProfile(rows, hash), null);
  assert.equal(linkedProfile([...rows, row], link), null);
});

test('consent restates the exact strategy and full collateral limit and clears on invalid edits', () => {
  const profile = { symbol: 'SOL', rule: 'channel-600-guard' };
  assert.equal(reviewTerms(profile, liveLimits('10.01', '3')),
    'SOL · Price Channel · 10m · 3% / 1.5% · 3 entries × 10.01 USDC · 30.03 USDC maximum collateral');
  assert.match(reviewTerms(profile, liveLimits('1', '1')), /1 entry × 1 USDC/);
  assert.equal(reviewTerms(profile, liveLimits('51', '2')), '');
});

test('live controls start locked, separate from the manual ticket and the paper accounts', () => {
  const page = readFileSync(new URL('../src/perps/portfolio.html', import.meta.url), 'utf8');
  const ids = [...page.matchAll(/ id="([^"]+)"/g)].map(match => match[1]);
  assert.equal(ids.length, new Set(ids).size);
  assert.match(page, /<div id="live-sessions"[^>]*hidden/);
  for (const id of ['live-top', 'live-profile', 'hype-live', 'live-start', 'live-stop', 'live-clear'])
    assert.match(page, new RegExp('<button id="' + id + '"[^>]*disabled'));
  const review = page.split('<dialog id="live-dialog"')[1].split('</dialog>')[0];
  assert.doesNotMatch(review, /id="ticket-|\bchecked\b|id="portfolio-start/);
  assert.match(review, /real 10× long and short/i);
  assert.match(review, /24 hours/);
});

test('collateral and exposure review matches the worker budget in exact cents', () => {
  for (const amount of ['0.01', '9.99', '10', '10.01', '25.25', '30.00', '100', '100.01',
    '01.00', '0.0005', '3e1', '.5', '0', '', ' 5', '+3', 'NaN', 'Infinity', 42, undefined]) {
    for (const count of ['0', '1', '2', '3', '4', '9', '10', '11']) {
      const ui = liveLimits(amount, count);
      const worker = () => validatePerpsSession({ collateral: amount, entries: Number(count), confirmed: true });
      if (ui.error) assert.throws(worker);
      else assert.doesNotThrow(worker);
    }
  }
  for (const value of ['1e1', '1.0', '01', ' 1', '-3', '', undefined]) assert.ok(liveLimits('3.50', value).error);
  assert.deepEqual(liveLimits('9.99', '10'), {
    collateral: '9.99', entries: 10, total: '99.90', exposure: '99.90',
  });
  assert.equal(liveLimits('0.01', '1').exposure, '0.10');
  assert.equal(liveLimits('100', '1').exposure, '1000.00');
  assert.ok(liveLimits('10.01', '10').error);
});

function fixture() {
  const renders = [], requests = [];
  const send = liveSession({
    request: args => new Promise((resolve, reject) => requests.push({ args, resolve, reject })),
    render: (state, pending) => renders.push({ state, pending }),
  });
  return { renders, requests, send };
}

test('slow status replies still render and never delay a heartbeat or Stop', async () => {
  const { renders, requests, send } = fixture();
  const first = send('status');
  for (let i = 0; i < 6; i++) await send('status');
  assert.equal(requests.length, 1);
  requests[0].resolve({ phase: 'off' });
  await first;
  assert.deepEqual(renders.at(-1), { pending: '', state: { phase: 'off' } });

  const late = send('status');
  const tick = send('tick');
  requests[1].resolve({ phase: 'off' });
  await late;
  await send('status');
  await send('tick');
  assert.equal(renders.length, 1);
  const stop = send('stop');
  assert.deepEqual(requests.map(r => r.args.action), ['status', 'status', 'tick', 'stop']);
  requests[3].resolve({ phase: 'stopped' });
  await stop;
  const refresh = send('tick');
  requests[2].resolve({ phase: 'holding' });
  await tick;
  assert.equal(renders.at(-1).state.phase, 'stopped');
  await send('tick');
  assert.equal(requests.length, 5);
  requests[4].reject(new Error('Unavailable'));
  await refresh;
  assert.equal(renders.at(-1).state, null);
  const recovered = send('status');
  requests[5].resolve({ phase: 'off' });
  await recovered;
  assert.equal(renders.at(-1).state.phase, 'off');
});

test('a session blocks only its own coin, and each record is reviewed and cleared by its own identifier', async () => {
  const zec = { id: 'zec', symbol: 'ZEC', phase: 'blocked', recovery: true, exitReview: { side: 'long' } };
  const sol = { id: 'sol', symbol: 'SOL', phase: 'waiting', recovery: false };
  const old = { id: 'eth', symbol: 'ETH', phase: 'stopped', recovery: false };
  const reply = sessions => ({ ...sessions[0], sessions });
  const { requests, send } = fixture();
  const answer = async (sent, sessions) => { requests.at(-1).resolve(reply(sessions)); await sent; };
  await answer(send('status'), [sol, zec, old]);
  for (const symbol of ['SOL', 'ZEC', undefined]) await send('start', { symbol });
  await send('clear', { id: 'sol', confirmed: true });
  await send('start', { id: 'sol', confirmed: true, exitOnly: { side: 'long' } });
  assert.equal(requests.length, 1);
  await answer(send('start', { symbol: 'ETH' }), [sol, zec, old]);
  await answer(send('start', { symbol: 'JUP' }), [sol, zec, old]);
  await answer(send('start', { id: 'zec', confirmed: true, exitOnly: { side: 'long' } }), [sol, zec, old]);
  await answer(send('clear', { id: 'zec', confirmed: true }), [sol, old]);
  assert.deepEqual(requests.slice(1).map(r => [r.args.action, r.args.symbol ?? r.args.id]),
    [['start', 'ETH'], ['start', 'JUP'], ['start', 'zec'], ['clear', 'zec']]);
  // A record that names no coin could belong to any of them.
  assert.equal(coinFree(reply([sol, { phase: 'blocked', recovery: true }]), 'JUP'), false);
  assert.equal(coinFree(reply([sol]), 'JUP'), true);
  assert.equal(coinFree({ phase: 'off', sessions: [] }, 'JUP'), true);
  // Classic answers with its single session and no list.
  assert.equal(coinFree(sol, 'JUP'), false);
  assert.equal(coinFree(null, 'JUP'), false);
});

test('Stop reaches a second session while the first Stop is still out, but goes out once for each', async () => {
  const { requests, send } = fixture();
  const first = send('status');
  requests[0].resolve({ phase: 'waiting', sessions: ['zec', 'sol'].map(id => ({ id, symbol: id.toUpperCase(), phase: 'waiting' })) });
  await first;
  for (const id of ['zec', 'zec', 'sol', 'sol']) void send('stop', { id });
  assert.deepEqual(requests.slice(1).map(r => r.args.id), ['zec', 'sol']);
});

// The dashboard panel on stand-ins for the elements that its page really has.
// The worker answers from `sessions`.
const markup = readFileSync(new URL('../src/perps/portfolio.html', import.meta.url), 'utf8');
async function panel(t, sessions) {
  const fields = {}, p = { sessions, calls: [] };
  const element = (symbol = '') => {
    const classes = new Set();
    return { dataset: symbol && { symbol }, items: [], replaceChildren(...items) { this.items = items; }, scrollIntoView() {},
      showModal() { this.open = true; }, close() { this.open = false; }, setAttribute() {}, addEventListener() {},
      classList: { contains: c => classes.has(c), toggle: (c, on) => on ? classes.add(c) : classes.delete(c) } };
  };
  p.field = id => {
    const tag = markup.match(new RegExp('<[^>]* id="' + id + '"[^>]*>'))?.[0];
    return tag ? fields[id] ??= element(tag.match(/data-symbol="([A-Z]+)"/)?.[1] ?? {}) : null;
  };
  p.rows = ['SOL', 'ZEC', 'ETH'].map(element);
  const mocks = {
    document: { getElementById: p.field, querySelectorAll: s => s === '.row-live' ? p.rows : [], createElement: () => element({}), addEventListener() {} },
    chrome: { runtime: { sendMessage: async ({ type, ...args }) => {
      p.calls.push(args);
      if (args.action === 'start') await p.gate;
      if (!p.sessions) return { ok: false, error: 'Unavailable' };
      if (args.action === 'stop') p.sessions = p.sessions.map(s => !args.id || s.id === args.id ? { ...s, phase: 'stopped' } : s);
      return { ok: true, result: { ...(p.sessions[0] ?? { phase: 'off' }), sessions: p.sessions } };
    } } },
  };
  for (const [key, value] of Object.entries(mocks)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key);
    t.after(() => previous ? Object.defineProperty(globalThis, key, previous) : delete globalThis[key]);
    globalThis[key] = value;
  }
  let poll;
  t.mock.method(globalThis, 'setInterval', fn => { poll = fn; return 0; });
  p.settle = () => new Promise(resolve => setImmediate(resolve));
  p.refresh = () => { poll(); return p.settle(); };
  p.text = id => p.field(id).textContent;
  p.tabs = () => p.field('live-sessions').items.map(b => b.textContent + (b.ariaPressed === 'true' ? ' *' : ''));
  p.live = mountLiveControls({ rows: ['SOL', 'ZEC', 'ETH'].map(profile), showProfile() {} });
  await p.settle();
  return p;
}
const trading = symbol => ({ id: symbol.toLowerCase(), symbol, rule: 'channel-600-guard', phase: 'waiting', recovery: false,
  collateral: '10', entries: 1, used: 0, confirmedEntries: 0, message: 'Waiting for a new signal.' });
const broken = symbol => ({ ...trading(symbol), phase: 'blocked', recovery: true, message: 'Monitoring interrupted.' });
const profile = symbol => ({ symbol, rule: 'channel-600-guard', rank: 1, eligible: true,
  test: { trades: 3, net: 1, dd: 2 }, stress: { net: 1 } });
const click = { isTrusted: true, detail: 1 };

test('Stop works without a status and then ends every session of the page', async t => {
  const p = await panel(t, null);
  assert.match(p.text('live-message'), /Cannot confirm live status/);
  const stop = p.field('live-stop');
  assert.ok(!stop.hidden && !stop.disabled);
  assert.equal(stop.textContent, 'Stop all live auto');
  p.sessions = [trading('SOL'), trading('ZEC')];
  stop.onclick();
  assert.match(p.text('live-phase'), /Stopping/);
  assert.equal(stop.disabled, true);
  await p.settle();
  assert.deepEqual(p.calls.at(-1), { action: 'stop' });
  assert.deepEqual(p.sessions.map(s => s.phase), ['stopped', 'stopped']);
});

test('Stop names and ends the shown session, and the panel stays in view for the other one', async t => {
  const p = await panel(t, [trading('SOL'), trading('ZEC')]);
  assert.deepEqual(p.tabs(), ['SOL · Waiting for a signal *', 'ZEC · Waiting for a signal']);
  p.field('live-sessions').items[1].onclick();
  assert.match(p.text('live-current'), /^ZEC/);
  assert.match(p.text('live-stop'), /ZEC$/);
  p.field('live-stop').onclick();
  assert.match(p.text('live-phase'), /Stopping/);
  await p.settle();
  assert.deepEqual(p.calls.at(-1), { action: 'stop', id: 'zec' });
  assert.match(p.text('live-current'), /^ZEC/, 'the result of the stopped session stays on screen');
  assert.equal(p.field('live-stop').hidden, true);
  assert.equal(p.field('live-state').classList.contains('active'), true, 'SOL is still running');
  p.sessions = [trading('SOL')];
  await p.refresh();
  assert.match(p.text('live-current'), /^SOL/);
  assert.doesNotMatch(p.text('live-stop'), /SOL/, 'a single session needs no name');
});

test('a poll never puts another running session under the pointer', async t => {
  const p = await panel(t, [trading('SOL'), trading('ZEC')]);
  assert.match(p.text('live-stop'), /SOL$/);
  // SOL is interrupted, so the worker lists ZEC first.
  p.sessions = [trading('ZEC'), broken('SOL')];
  await p.refresh();
  assert.match(p.text('live-current'), /^SOL/);
  assert.equal(p.field('live-stop').hidden, true);
  p.sessions = null;
  await p.refresh();
  p.sessions = [trading('ZEC'), broken('SOL')];
  await p.refresh();
  assert.match(p.text('live-current'), /^SOL/, 'also after a lost status');
});

test('a finished session gives way to one that needs review, never to a running one', async t => {
  const done = symbol => ({ ...trading(symbol), phase: 'stopped', message: 'Position closed. Session complete.' });
  const p = await panel(t, [trading('SOL'), trading('ZEC')]);
  p.sessions = [trading('ZEC'), done('SOL')];
  await p.refresh();
  assert.match(p.text('live-current'), /^SOL/);
  assert.deepEqual(p.tabs(), ['SOL · Stopped *', 'ZEC · Waiting for a signal']);
  // ZEC loses its exits. That must not hide behind the result of SOL.
  p.sessions = [trading('HYPE'), broken('ZEC'), done('SOL')];
  await p.refresh();
  assert.match(p.text('live-current'), /^ZEC/);
  assert.ok(!p.field('live-recovery').hidden);
  p.sessions = [trading('HYPE'), done('SOL'), { id: 'key', phase: 'blocked', recovery: true, message: 'Cannot be read.' }];
  await p.refresh();
  p.sessions[0] = done('HYPE');
  await p.refresh();
  assert.match(p.text('live-message'), /Cannot be read/);
  // A result stays when the owner already had the other record in view.
  p.sessions = [trading('SOL'), broken('ZEC')];
  await p.refresh();
  p.field('live-sessions').items[0].onclick();
  p.field('live-stop').onclick();
  await p.settle();
  await p.refresh();
  assert.match(p.text('live-current'), /^SOL/);
  assert.deepEqual(p.tabs(), ['SOL · Stopped *', 'ZEC · Check Jupiter']);
  // The next interruption is new to them.
  p.sessions = [broken('HYPE'), broken('ZEC'), done('SOL')];
  await p.refresh();
  assert.match(p.text('live-current'), /^HYPE/);
});

test('Stop cancels exactly the start that is still out', async t => {
  const p = await panel(t, [trading('SOL'), trading('ZEC')]);
  p.gate = new Promise(() => {});
  p.live.select(profile('ETH'));
  p.field('live-top').onclick();
  p.field('live-collateral').value = '10';
  p.field('live-collateral').oninput();
  p.field('live-check').checked = true;
  p.field('live-check').onchange(click);
  p.field('live-start').onclick(click);
  assert.match(p.text('live-phase'), /Starting/);
  assert.match(p.text('live-stop'), /ETH$/);
  p.field('live-stop').onclick();
  assert.deepEqual(p.calls.slice(-2), [
    { action: 'start', route: 'page', symbol: 'ETH', rule: 'channel-600-guard', collateral: '10', entries: 1, confirmed: true },
    { action: 'stop', symbol: 'ETH' }]);
});

test('an interrupted session is cleared by its own identifier after a trusted confirmation', async t => {
  const p = await panel(t, [broken('ZEC')]);
  const resolved = p.field('live-resolved'), clear = p.field('live-clear');
  resolved.checked = true;
  resolved.onchange({ isTrusted: false });
  assert.equal(clear.disabled, true);
  clear.onclick(click);
  assert.equal(p.calls.at(-1).action, 'tick');
  resolved.checked = true;
  resolved.onchange(click);
  clear.onclick(click);
  assert.deepEqual(p.calls.at(-1), { action: 'clear', id: 'zec', confirmed: true });
});

test('every start button is closed with its reason for a coin in use and open for the others', async t => {
  const hype = { ...broken('HYPE'), market: 'GUM:HYPE' };
  const p = await panel(t, [trading('SOL'), broken('ZEC'), hype]);
  p.live.select(profile('ETH'));
  const [sol, zec, eth] = p.rows, top = p.field('live-top'), side = p.field('live-profile');
  assert.deepEqual([sol, zec, eth, top, side, p.field('hype-live')].map(b => b.disabled), [true, true, false, false, false, true]);
  assert.match(sol.title, /SOL already has a live session/);
  assert.match(zec.title, /ZEC has an interrupted session.*in Live auto/);
  assert.match(eth.title, /Review real/);
  // A record of the monitor is reviewed there.
  assert.match(p.field('hype-live').title, /HYPE has an interrupted session.*in the strategy monitor/);
  assert.deepEqual([top.title, side.title].map(title => /Review real trades for ETH/.test(title)), [true, true]);
  for (const id of ['live-top', 'live-profile'])
    assert.match(markup, new RegExp('<button id="' + id + '"[^>]*aria-describedby="[^"]*live-reason'));
  p.sessions = [];
  await p.refresh();
  assert.ok(![...p.rows, top, side, p.field('hype-live')].some(b => b.disabled));
});

test('a coin that cannot start says why, also while the panel shows another session', async t => {
  const p = await panel(t, [trading('SOL'), broken('ZEC')]);
  const start = p.field('live-top');
  const closed = symbol => {
    p.live.select(profile(symbol));
    return [start.disabled, start.title, p.text('live-reason')];
  };
  const [disabled, title, reason] = closed('ZEC');
  assert.equal(disabled, true);
  assert.match(title, /ZEC has an interrupted session/);
  assert.equal(reason, title);
  assert.match(closed('SOL')[1], /SOL already has a live session/);
  assert.equal(closed('SOL')[2], '', 'the panel shows it');
  assert.deepEqual([closed('NEAR')[0], closed('NEAR')[2]], [false, '']);
  p.live.select(profile('ZEC'));
  p.field('live-sessions').items[1].onclick();
  assert.equal(p.text('live-reason'), '');
  assert.match(p.text('live-message'), /Other coins can still trade/);
  // A record that names no coin could belong to any of them.
  p.sessions = [broken('ZEC'), { id: 'key', phase: 'blocked', recovery: true, message: 'Unreadable.' }];
  await p.refresh();
  assert.doesNotMatch(p.text('live-message'), /Other coins/);
  assert.equal(closed('NEAR')[0], true);
  assert.match(closed('NEAR')[2], /cannot be read/);
});

test('one click starts once, Stop preempts a pending start and late replies cannot unlock controls', async () => {
  const { renders, requests, send } = fixture();
  await send('start');
  assert.equal(requests.length, 0);
  const first = send('tick');
  requests[0].resolve({ phase: 'off' });
  await first;
  const poll = send('tick');
  const draft = { symbol: 'SOL', rule: 'channel-600-guard', collateral: '10', entries: 2, confirmed: true };
  const start = send('start', draft);
  await send('start', draft);
  assert.equal(renders.at(-1).pending, 'start');
  const stop = send('stop');
  await send('stop');
  assert.equal(renders.at(-1).pending, 'stop');
  assert.deepEqual(requests.map(r => r.args), [
    { action: 'tick' }, { action: 'tick' }, { action: 'start', ...draft }, { action: 'stop' },
  ]);
  requests[3].resolve({ phase: 'stopped' });
  await stop;
  requests[2].resolve({ phase: 'waiting' });
  requests[1].resolve({ phase: 'off' });
  await Promise.all([start, poll]);
  assert.deepEqual(renders.at(-1), { pending: '', state: { phase: 'stopped' } });
});

test('status reads never start trades and manual recovery can clear only the current unresolved record', async () => {
  const { renders, requests, send } = fixture();
  const first = send('tick');
  await send('tick');
  assert.equal(requests.length, 1);
  requests[0].reject(new Error('private reply'));
  await first;
  await send('start');
  assert.equal(renders.at(-1).state, null);
  assert.equal(requests.length, 1);
  const status = send('status');
  requests[1].resolve({ phase: 'blocked', recovery: true, id: 'current' });
  await status;
  await send('start');
  await send('clear', { id: 'old', confirmed: true });
  assert.equal(requests.length, 2);
  const clear = send('clear', { id: 'current', confirmed: true });
  assert.deepEqual(requests[2].args, { action: 'clear', id: 'current', confirmed: true });
  requests[2].resolve({ phase: 'off' });
  await clear;
  assert.equal(renders.at(-1).state.phase, 'off');
});

test('GUM defaults to the API on each review and a route change clears consent', async t => {
  const p = await panel(t, []);
  p.live.select(profile('ZEC'));
  p.field('live-top').onclick();
  assert.match(p.text('live-method'), /GUM API.*0.5%/);
  p.field('live-collateral').value = '10';
  p.field('live-collateral').oninput();
  const check = p.field('live-check'), page = p.field('live-page');
  check.checked = true;
  check.onchange(click);
  page.checked = true;
  page.onchange(click);
  assert.match(p.text('live-method'), /wallet execution/);
  assert.equal(check.checked, false);
  assert.equal(p.field('live-start').disabled, true);
  p.field('live-cancel').onclick();
  p.field('live-top').onclick();
  assert.equal(page.checked, false);
  p.field('live-collateral').value = '10';
  p.field('live-collateral').oninput();
  check.checked = true;
  check.onchange(click);
  p.field('live-start').onclick(click);
  assert.equal(p.calls.at(-1).route, 'api');
});
