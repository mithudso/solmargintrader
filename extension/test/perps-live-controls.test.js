import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { validatePerpsSession } from '../src/core/risk.js';
import { coinFree, entryWindow, linkedProfile, liveLimits, liveSession, reviewTerms } from '../src/perps/live-controls.js';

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
