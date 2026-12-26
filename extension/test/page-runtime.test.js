import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { extensionConnected, versionLabel, readLocal, writeLocal, removeWatch } from '../src/core/page-runtime.js';

function bindings(t, chrome) {
  globalThis.chrome = chrome;
  t.after(() => { delete globalThis.chrome; });
}

test('detached runtime and invalidated getters are safe to inspect', t => {
  const invalidated = () => { throw new Error('Extension context invalidated.'); };
  bindings(t, {});
  for (const runtime of [undefined, {}, { get id() { return invalidated(); }, getManifest: invalidated }]) {
    chrome.runtime = runtime;
    assert.equal(extensionConnected(), false);
    assert.equal(versionLabel(), 'Extension unavailable');
  }
  chrome.runtime = { id: 'connected', getManifest: () => ({ version: '1.2.3' }) };
  assert.equal(extensionConnected(), true);
  assert.equal(versionLabel(), 'v1.2.3');
});

test('missing storage, synchronous throws and rejected writes share a catchable promise', async t => {
  bindings(t, { storage: {} });
  await assert.rejects(readLocal('missing'), TypeError);
  const error = new Error('Extension context invalidated.');
  const calls = [];
  chrome.storage.session = { remove(key) { calls.push(key); throw error; } };
  chrome.storage.local = {
    get: async key => ({ [key]: true }),
    set(values) { calls.push(values); return Promise.reject(error); },
  };
  const removal = removeWatch('heartbeat');
  const save = writeLocal({ setting: true });
  assert.deepEqual(calls, ['heartbeat', { setting: true }], 'start writes before returning from pagehide');
  await assert.rejects(removal, error);
  await assert.rejects(save, error);
  assert.deepEqual(await readLocal('setting'), { setting: true });
});

test('ordinary BNB Perps pages have activity and trade shortcuts until a live banner takes over', () => {
  const source = readFileSync(new URL('../src/1000x/content.js', import.meta.url), 'utf8');
  const listeners = {}, nodes = [], button = {};
  const location = { href: 'https://jup.ag/perps/short/USDC-BNB?view=chart' };
  let banner = null;
  const document = {
    documentElement: { append(node) { node.isConnected = true; nodes.push(node); } },
    getElementById: id => id === 'smt-perps-live' && banner,
    createElement: tag => {
      assert.equal(tag, 'aside');
      return { style: {}, attachShadow() { return { append: (...children) => { this.children = children; } }; },
        remove() { this.isConnected = false; nodes.splice(nodes.indexOf(this), 1); } };
    },
  };
  runInNewContext(source, {
    URL, location, document, __smtPerpsActivityButton: (action, coin) => action ? [action, coin] : button,
    window: { addEventListener(name, callback) { listeners[name] = callback; } },
    chrome: { runtime: { id: 'fixture', getManifest: () => ({ version: '1' }), onMessage: { addListener() {} } } },
    setInterval: callback => { listeners.route = callback; return 1; }, clearInterval() {},
  });
  listeners.resize();
  listeners.route();
  assert.equal(nodes.length, 1);
  assert.deepEqual(nodes[0].children, [button, ['opportunities', 'BNB']]);
  location.href = 'https://jup.ag/perps/long/USDC-NVDA';
  listeners.route();
  assert.deepEqual(nodes[0].children, [button, ['opportunities', 'NVDA']]);
  banner = {};
  listeners.route();
  assert.equal(nodes.length, 0);
  banner = null;
  location.href = 'https://jup.ag/perps';
  listeners.route();
  assert.equal(nodes.length, 1);
  assert.deepEqual(nodes[0].children, [button, ['opportunities', undefined]]);
  location.href = 'https://jup.ag/swap';
  listeners.route();
  assert.equal(nodes.length, 0);
});

test('a stale Jupiter content script stops routing and cannot remount on pageshow', () => {
  const source = readFileSync(new URL('../src/1000x/content.js', import.meta.url), 'utf8');
  const listeners = {}, cleared = [], timers = [];
  const chrome = { runtime: { id: 'fixture', getManifest: () => ({ version: '1' }), onMessage: { addListener() {} } } };
  const location = { href: 'https://jup.ag/' };
  const environment = {
    chrome, URL, location,
    window: { addEventListener(name, callback) { listeners[name] = callback; } },
    setInterval: callback => timers.push(callback),
    clearInterval: id => cleared.push(id),
  };
  runInNewContext(source, environment);
  assert.equal(timers.length, 1);
  location.href = 'https://jup.ag/perps/long/USDC-HYPE';
  chrome.runtime = undefined;
  timers[0]();
  listeners.pageshow();
  assert.deepEqual(cleared, [1]);
  assert.equal(timers.length, 1);
  runInNewContext(source, { chrome });
});
