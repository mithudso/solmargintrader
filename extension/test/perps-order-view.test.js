import test from 'node:test';
import assert from 'node:assert/strict';
import { entryCounts, orderNotice } from '../src/perps/live-controls.js';
import { mountLive } from '../src/ui/monitor-live-controls.js';

const wait = () => new Promise(resolve => setImmediate(resolve));
const entry = { market: 'GUM:ZEC', symbol: 'ZEC', rule: 'volty', collateral: '10', used: 1, entries: 1 };

test('spent entry slots do not establish a confirmed open, including after an older checkpoint', () => {
  assert.equal(entryCounts(entry), '1/1 entry attempts · Confirmation count unavailable');
  assert.equal(entryCounts({ ...entry, confirmedEntries: 0 }), '1/1 entry attempts · 0 confirmed entries');
  assert.equal(entryCounts({ ...entry, confirmedEntries: 1 }), '1/1 entry attempts · 1 confirmed entry');
  assert.equal(orderNotice({ message: 'Waiting', diagnostic: 'Waiting' }), '');
  assert.match(orderNotice({ diagnostic: 'No matching position.', logWarning: true }), /No matching position.*incomplete/);
});

function display(t, state) {
  class Element {
    constructor() { this.children = []; this.dataset = {}; this.textContent = ''; this.open = false; }
    close() { this.open = false; }
    append(item) { this.children.push(item); }
    insertBefore(item, before) { this.children.splice(before ? this.children.indexOf(before) : this.children.length, 0, item); }
    replaceChildren(...items) { this.children = items; }
  }
  const calls = [], nodes = new Map();
  const field = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  const mocks = {
    Node: Element, location: { hash: '' }, window: { addEventListener() {} },
    document: { getElementById: field, createElement: () => new Element() },
    chrome: { runtime: { id: 'fixture', sendMessage: async m => {
      calls.push(m.action);
      display.asked = m.symbol;
      return { ok: true, result: m.type === 'perpsLiveAuto' ? typeof state === 'function' ? state(m) : state : { phase: 'off' } };
    } } },
  };
  for (const [key, value] of Object.entries(mocks)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, key);
    t.after(() => previous ? Object.defineProperty(globalThis, key, previous) : delete globalThis[key]);
    globalThis[key] = value;
  }
  t.after(() => assert.ok(calls.length && calls.every(c => c === 'status')));
  return field;
}

test('monitor drops session conflict notices on remote recovery or clear and preserves other notices', async t => {
  let poll;
  const state = { ...entry, id: 'session', phase: 'opening', confirmedEntries: 0, owner: false, message: 'Waiting' };
  const field = display(t, state);
  t.mock.method(globalThis, 'setInterval', callback => { poll = callback; return 1; });
  const monitor = mountLive(() => ({ markets: [] }));
  await wait();
  monitor.review(entry);
  const notice = field('live-notice');
  assert.match(notice.textContent, /live session is in progress/);
  Object.assign(state, { phase: 'blocked', recovery: true, diagnostic: 'Jupiter dialog observed.' });
  poll(); await wait();
  assert.equal(notice.textContent, '');
  assert.match(field('live-status').textContent, /1\/1 entry attempts · 0 confirmed entries.*Recovery required.*Jupiter dialog/);
  assert.equal(field('live-clear').hidden, false);
  monitor.review(entry);
  assert.match(notice.textContent, /Recovery required/);
  Object.assign(state, { phase: 'off', recovery: false });
  poll(); await wait();
  assert.equal(notice.textContent, '');
  assert.equal(monitor.sessionIssue(), '');
  notice.textContent = 'The selected plan changed.';
  state.phase = 'waiting';
  poll(); await wait();
  state.phase = 'off';
  poll(); await wait();
  assert.equal(notice.textContent, 'The selected plan changed.');
});

test('activity keeps the last observed attempt visible after clear and preserves disclosure on polling', async t => {
  let refresh;
  const at = Date.UTC(2026, 11, 24, 19);
  const attempt = { ...entry, at, action: 'open', side: 'long', outcome: 'Unknown', events: [
    { at, code: 'dialog_open', message: 'Jupiter showed a dialog.' },
  ] };
  const state = { phase: 'off', attempts: [attempt] };
  const field = display(t, state);
  t.mock.method(globalThis, 'setTimeout', callback => { refresh = callback; return 1; });
  await import('../src/perps/activity.js');
  await wait();
  assert.equal(field('strategy').textContent, 'No live Perps session');
  const [first] = field('attempts').children;
  assert.equal(first.open, true);
  const [summary, rule, list] = first.children;
  assert.match(summary.children[1].textContent, /2026-12-24 19:00:00 UTC/);
  assert.equal(rule.textContent, 'volty');
  assert.equal(list.children[0].children[1].children[0], 'Jupiter showed a dialog.');
  first.open = false;
  state.logWarning = true;
  attempt.events.push({ at: at + 1000, code: 'wallet_prompt', message: 'Check wallet.' });
  await refresh();
  assert.equal(field('attempts').children[0], first);
  assert.equal(first.open, false);
  assert.equal(list.children.length, 2);
  assert.match(field('log-warning').textContent, /incomplete/);
});

test('running EMA activity explains closed candles without offering another start or hiding warning states', async t => {
  let refresh;
  const now = Date.UTC(2026, 11, 14, 12, 3);
  t.mock.method(Date, 'now', () => now);
  const state = { symbol: 'ZEC', rule: 'pullback-900-guard', phase: 'waiting', message: 'No cross',
    lastTick: now, lastAccount: now, mark: { time: now / 1000, price: 103 }, entryDeadline: now + 86400000,
    boundary: now / 1000 - 180, attempts: [], signal: 'No cross',
    pullback: { previous: 97, previousEma: 99, close: 98, fast: 98.8, slow: 97.9 } };
  const field = display(t, () => ({ ...state, sessions: [state] }));
  location.hash = '#market=ZEC&rule=pullback-900-guard';
  t.mock.method(globalThis, 'setTimeout', fn => { refresh = fn; return 1; });
  await import('../src/perps/activity.js?ema');
  await wait();
  assert.equal(field('activity-launch').hidden, true);
  assert.match(field('phase').textContent, /Running/);
  assert.match(field('decision').textContent, /below EMA 9.*closed 15-minute/);
  const checks = Object.fromEntries(field('checks').children.map(p => p.children.map(el => el.textContent)));
  assert.equal(checks['Next candle close'], '2026-12-14 12:15:00 UTC');
  assert.equal(checks['Candle close / EMA 9'], '$98 / $98.8');
  state.pullback = { previous: 99, previousEma: 98, close: 97, fast: 98, slow: 96 };
  await refresh();
  assert.match(field('decision').textContent, /crossed down.*EMA 21/);
  state.message = 'An account check failed.';
  await refresh();
  assert.equal(field('decision').textContent, state.message);
  state.phase = 'stopped';
  await refresh();
  assert.equal(field('activity-launch').hidden, false);
  assert.equal(field('activity-launch').disabled, false);
});

test('activity switches between the sessions of several coins and leaves another coin free to start', async t => {
  let refresh;
  const zec = { symbol: 'ZEC', market: 'GUM:ZEC', rule: 'volty', phase: 'blocked' };
  const jup = { symbol: 'JUP', market: 'GUM:JUP', rule: 'volty', phase: 'waiting' };
  const field = display(t, ({ symbol }) => {
    const sessions = [jup, zec], shown = sessions.find(s => s.symbol === symbol) ?? jup;
    return { ...shown, message: 'Shown ' + shown.symbol, attempts: [], sessions };
  });
  location.hash = '#session=ZEC';
  t.mock.method(globalThis, 'setTimeout', callback => { refresh = callback; return 1; });
  await import('../src/perps/activity.js?sessions');
  await wait();
  assert.equal(display.asked, 'ZEC', 'a Jupiter tab opens the activity of its own coin');
  assert.match(field('strategy').textContent, /GUM:ZEC/);
  assert.equal(field('sessions').hidden, false);
  assert.deepEqual(field('sessions').children.map(b => [b.textContent, b.ariaPressed]), [['GUM:JUP · Waiting', 'false'], ['GUM:ZEC · Check Jupiter', 'true']]);
  assert.equal(field('activity-launch').disabled, false, 'Opportunities can start on a third coin');
  field('sessions').children[0].onclick();
  await wait();
  assert.equal(display.asked, 'JUP');
  assert.equal(field('decision').textContent, 'Shown JUP');
  await refresh();
  assert.equal(display.asked, 'JUP');

  // The worker can show JUP when NVDA has no session or dashboard profile.
  // The review still belongs to the coin requested by the Jupiter tab.
  location.hash = '#session=NVDA';
  const pages = [];
  chrome.tabs = { create: async tab => pages.push(tab.url) };
  chrome.runtime.getURL = path => 'chrome-extension://example/' + path;
  await import('../src/perps/activity.js?venue');
  await wait();
  assert.equal(display.asked, 'NVDA');
  assert.equal(field('activity-launch').textContent, 'Start live trade · NVDA ↗');
  await field('activity-launch').onclick({ isTrusted: false });
  await field('activity-launch').onclick({ isTrusted: true, detail: 1 });
  assert.deepEqual(pages, ['chrome-extension://example/src/ui/paper-monitor.html#trade?coin=NVDA']);
});
