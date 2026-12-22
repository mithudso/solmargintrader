import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { marketList, paperIntent, requestPaper } from '../src/ui/paper-monitor.js';

const markets = [
  { market: 'JLP:BTC', venue: 'JLP', tradable: true, leverage: 10, signal: 'long', details: [{ id: 'breakout' }] },
  { market: 'GUM:NEAR', venue: 'GUM', tradable: true, leverage: 10, signal: null, details: [{ id: 'pullback' }] },
  { market: '1000x:BTC', venue: '1000x', tradable: false, leverage: 1000, signal: null, details: [] },
];
const state = { mode: 'paper', auto: false, online: true, refreshing: false, pending: false, position: null, markets, events: [] };
const reply = result => ({ ok: true, result: { command: 'paper.monitor', ok: true, result, error: null } });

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

test('invalidated contexts, missing hosts and malformed replies fail closed without retrying or exposing diagnostics', async () => {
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
