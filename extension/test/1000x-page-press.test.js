import test from 'node:test';
import assert from 'node:assert/strict';

import '../src/1000x/page-bridge.js';
import { newRowFor } from '../src/1000x/fill-delay.js';

const bridge = globalThis.__smt1000xBridge;

/** The page's order form with its Long and Short buttons, as much as the bridge reads of it. */
function fakePage() {
  const element = (textContent, attrs = {}) => ({ textContent, disabled: false, getAttribute: name => attrs[name] ?? null });
  const long = element('Long', { 'data-side': 'long' }), short = element('Short', { 'data-side': 'short' }), other = element('Half');
  const lev = { textContent: '500×', disabled: false, getAttribute: name => name === 'aria-pressed' ? 'true' : null };
  const buttons = [other, long, short, lev];
  for (const button of buttons) button.contains = target => target === button;
  const form = { getAttribute: name => name === 'aria-label' ? 'Degen market order' : null, getClientRects: () => [{}],
    querySelector: selector => selector === '#degen-amount' ? { value: '5' } : null, querySelectorAll: selector => selector === 'button' ? buttons : [] };
  const doc = { querySelectorAll: selector => selector === 'form' ? [form] : [], querySelector: selector => selector.startsWith('nav') ? { textContent: ' Classic ' } : null };
  for (const button of buttons) button.ownerDocument = doc;
  return { long, short, other };
}

test('the owner\'s own presses on the page are timed; the extension\'s and other clicks are not', () => {
  const page = fakePage(), before = bridge.pagePresses().length;
  bridge.onPagePress({ isTrusted: false, target: page.long });
  bridge.onPagePress({ isTrusted: true, target: page.other });
  assert.equal(bridge.pagePresses().length, before, 'a scripted click or another button is not a press');
  const t0 = Date.now();
  bridge.onPagePress({ isTrusted: true, target: page.short });
  const press = bridge.pagePresses().at(-1);
  assert.equal(press.side, 'short');
  assert.equal(press.leverage, 500);
  assert.equal(press.mode, 'Classic');
  assert.ok(press.ms >= t0 && press.ms <= Date.now());
  bridge.onPagePress({ isTrusted: true, target: null });
  assert.doesNotThrow(() => bridge.onPagePress({}), 'a read that fails never throws into the page');
  for (let i = 0; i < 30; i++) bridge.onPagePress({ isTrusted: true, target: page.long });
  assert.equal(bridge.pagePresses().length, 20, 'the last twenty are kept');
});

test('a press on the page is matched to the one new row of its side on the coin', () => {
  const key = row => `${row.coin}|${row.side}|${row.entryText}`;
  const old = { coin: 'SOL', side: 'long', entryText: '$70.10' };
  const press = { side: 'long', beforeKeys: new Set([key(old)]) };
  const fresh = { coin: 'SOL', side: 'long', entryText: '$70.20' };
  assert.equal(newRowFor([old, fresh, { coin: 'SOL', side: 'short', entryText: '$70.30' }, { coin: 'BTC', side: 'long', entryText: '$1' }], press, 'SOL', key), fresh);
  assert.equal(newRowFor([old], press, 'SOL', key), null, 'nothing new yet');
  assert.equal(newRowFor([old, fresh, { coin: 'SOL', side: 'long', entryText: '$70.40' }], press, 'SOL', key), null, 'two new rows: which is unknown');
  assert.equal(newRowFor([old, fresh], press, 'SOL', key, k => k === key(fresh)), null, 'already tracked (a press from the window)');
});
