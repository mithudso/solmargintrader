import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readJson, readMinutes, readSnapshot } from '../src/perps/market.js';

const GUM = 'https://api.gum.ag/app/perps/';
const endpoints = ['markets', 'fundingRate/HYPE', 'fundingRate/ZEC', 'ohlcv/HYPE?from=60&to=120&interval=1m'];

function fixture(t) {
  const calls = [], grants = [];
  const chrome = {
    runtime: { id: 'fixture' },
    permissions: { async contains(request) { grants.push(request); return true; } },
  };
  const env = {
    chrome, location: { protocol: 'chrome-extension:' },
    fetch: async (url, options) => {
      calls.push({ url, options });
      return new Response('[]');
    },
  };
  for (const [name, value] of Object.entries(env)) {
    const prior = Object.getOwnPropertyDescriptor(globalThis, name);
    t.after(() => {
      if (prior) Object.defineProperty(globalThis, name, prior);
      else delete globalThis[name];
    });
    Object.defineProperty(globalThis, name, { configurable: true, writable: true, value });
  }
  return { chrome, calls, grants };
}

test('GUM market, funding and candle reads require the existing host grant and never follow redirects', async t => {
  const { calls, grants, chrome } = fixture(t);
  for (const endpoint of endpoints) await readJson(GUM + endpoint);
  assert.deepEqual(grants, endpoints.map(() => ({ origins: [GUM + '*'] })));
  assert.deepEqual(calls.map(call => call.url), endpoints.map(endpoint => GUM + endpoint));
  for (const { options } of calls) {
    assert.equal(options.credentials, 'omit');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.redirect, 'error');
    assert.ok(options.signal instanceof AbortSignal);
  }
  chrome.permissions.contains = async () => false;
  for (const read of [readSnapshot('HYPE'), readSnapshot('ZEC'), readMinutes('HYPE', 60, 120)]) {
    await assert.rejects(read, { code: 'market_permission_required', message: /api\.gum\.ag/ });
  }
  assert.equal(calls.length, endpoints.length);
  delete globalThis.location;
  delete globalThis.chrome;
  assert.deepEqual(await readJson(GUM + 'markets'), [], 'Node research reads do not need an extension');
});

test('a revoked extension cannot start a fetch or use results that arrived after invalidation', async t => {
  const { chrome, calls } = fixture(t);
  const read = () => readJson(GUM + 'markets');
  const invalid = { code: 'market_context_lost' };
  chrome.runtime = undefined;
  await assert.rejects(read(), invalid);
  chrome.runtime = { id: 'fixture' };
  chrome.permissions.contains = () => { throw new Error('Extension context invalidated.'); };
  await assert.rejects(read(), invalid);
  chrome.permissions.contains = async () => { chrome.runtime = undefined; return true; };
  await assert.rejects(read(), invalid);
  assert.equal(calls.length, 0);
  chrome.runtime = { id: 'fixture' };
  chrome.permissions.contains = async () => true;
  globalThis.fetch = async () => ({ ok: true, async json() { chrome.runtime = undefined; return []; } });
  await assert.rejects(read(), invalid);
});

test('a canceled permission check cannot leak a late request after panel teardown', async t => {
  const { chrome, calls } = fixture(t);
  const controller = new AbortController();
  let allow;
  chrome.permissions.contains = () => new Promise(resolve => { allow = resolve; });
  const result = readMinutes('HYPE', 60, 120, controller.signal);
  controller.abort();
  await assert.rejects(result, { name: 'AbortError' });
  allow(true);
  await Promise.resolve();
  assert.equal(calls.length, 0);
});

test('public market failures are classified without returning provider bodies or credentials', async t => {
  fixture(t);
  for (const [code, response] of [
    ['market_network_unavailable', () => { throw new TypeError('PRIVATE-DATA'); }],
    ['market_http_error', () => new Response('PRIVATE-DATA', { status: 403 })],
    ['market_response_invalid', () => new Response('PRIVATE-DATA')],
  ]) {
    globalThis.fetch = response;
    await assert.rejects(readJson(GUM + 'markets'), error => {
      assert.equal(error.code, code);
      assert.doesNotMatch(error.message, /PRIVATE-DATA/);
      return true;
    });
  }
});
