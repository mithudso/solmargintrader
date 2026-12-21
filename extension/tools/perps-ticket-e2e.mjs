#!/usr/bin/env node
/**
 * Disposable Chrome for Testing. The real dashboard reviews a stub quote and
 * sends one ticket through the worker to the isolated content script. Chrome
 * serves only fixtures. No network, wallet, native host, order or user profile.
 */
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { findChromeForTesting, launch } from '../e2e/lib/cdp.mjs';
import { isolateTargets } from '../e2e/lib/isolation.mjs';

const venue = 'https://jup.ag/perps/short/USDC-SOL';
const pool = 'https://perps-api.jup.ag/v1/pool-info?mint=So11111111111111111111111111111111111111112';
const prices = 'https://perps-api.jup.ag/v1/pyth/fixed_rate%40200ms/prices?feedId=6&';
const fixture = `<!doctype html><html><body>
<button role="tab" aria-selected="true">Positions</button>
<button role="tab" aria-selected="false">Open Orders (0)</button>
<p>No positions</p>
<form>
  <button type="button" role="radio" aria-label="Long" aria-checked="false">Long/Buy</button>
  <button type="button" role="radio" aria-label="Short" aria-checked="true">Short/Sell</button>
  <button type="button" role="tab" aria-selected="true">Market</button>
  <button type="button" role="tab" aria-selected="false">Limit</button>
  <button type="button">USDC</button><button type="button">255 USDC</button>
  <input type="text" id="amount" aria-label="Collateral amount" inputmode="decimal">
  <input type="range" id="leverage" aria-label="Leverage" min="1.1" max="250" step="0.1" value="50">
  <label><input type="checkbox">Add TP/SL</label>
  <button type="submit" id="action" disabled>Short/Sell</button>
</form>
<script>
  const audit = window.audit = { inputs: [], clicks: 0, submits: 0 };
  document.addEventListener('click', event => { event.preventDefault(); audit.clicks++; }, true);
  document.addEventListener('submit', event => { event.preventDefault(); audit.submits++; }, true);
  document.addEventListener('input', event => {
    audit.inputs.push([event.target.id, event.target.value]);
    document.getElementById('action').disabled = !document.getElementById('amount').value;
  });
</script>
</body></html>`;

let isolation, served = 0;
const errors = [];
function intercept({ method, params, sessionId }, client) {
  if (method !== 'Fetch.requestPaused') return;
  const { requestId, request, resourceType } = params;
  const allowed = resourceType === 'Document' && request.method === 'GET' && request.url === venue;
  if (allowed) served++;
  let body = allowed ? fixture : null;
  if (request.method === 'GET' && request.url === pool) body = JSON.stringify({
    openFeePercent: 0.06, maxPriceImpactFeePercent: 0.5, longBorrowRatePercent: 0.002, shortBorrowRatePercent: 0.004,
  });
  if (request.method === 'GET' && request.url.startsWith(prices)) body = JSON.stringify({
    data: [{ price_feed_id: 6, feed_update_timestamp: (Date.now() - 1500) * 1000, price: 12345, exponent: -2 }],
  });
  const result = body ? client.call('Fetch.fulfillRequest', {
    requestId, responseCode: 200, body: Buffer.from(body).toString('base64'),
    responseHeaders: [
      { name: 'Content-Type', value: allowed ? 'text/html; charset=utf-8' : 'application/json' },
      { name: 'Access-Control-Allow-Origin', value: '*' },
    ],
  }, sessionId) : client.call('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }, sessionId);
  result.catch(error => errors.push(error.message));
}

const chrome = process.env.CHROME || findChromeForTesting();
if (!chrome) {
  console.error('No Chrome for Testing binary found.');
  process.exit(2);
}
const browser = await launch({
  chrome, extension: fileURLToPath(new URL('../', import.meta.url)),
  noSandbox: process.env.E2E_NO_SANDBOX === '1',
  beforeLoad: async client => {
    isolation = await isolateTargets(client, { onEvent: intercept });
    // Cover the very first navigation of a new tab even before target setup.
    await client.call('Fetch.enable', { patterns: [{ urlPattern: 'http*' }] });
  },
});
try {
  const url = 'chrome-extension://' + browser.extensionId + '/src/perps/portfolio.html';
  const { targetId } = await browser.call('Target.createTarget', { url });
  const dashboard = await browser.attach(targetId);
  const view = expression => browser.evaluate(dashboard, `(() => {
    const byId = id => document.getElementById(id);
    return ${expression};
  })()`);
  const edit = (id, value) => view(`(() => {
    const control = byId('${id}');
    control.value = '${value}';
    control.dispatchEvent(new Event(control.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
  })()`);
  // Physical clicks are restricted to known controls on the extension page.
  async function click(id) {
    assert.ok(['trade-top', 'ticket-preview', 'ticket-check', 'ticket-open'].includes(id));
    const point = await view(`(() => {
      const button = byId('${id}');
      if (location.href !== '${url}' || button.disabled || !document.hasFocus()) return null;
      button.scrollIntoView({ block:'center', behavior:'instant' });
      const rect = button.getBoundingClientRect();
      const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
      return document.elementFromPoint(x, y) === button ? { x, y } : null;
    })()`);
    assert.ok(point, id + ' unavailable on dashboard');
    for (const type of ['mousePressed', 'mouseReleased']) {
      await browser.call('Input.dispatchMouseEvent', { ...point, type, button:'left', clickCount:1 }, dashboard);
    }
  }
  assert.ok(await browser.waitFor(() => view(`document.readyState === 'complete' &&
    byId('trade-top')?.disabled === false && document.hasFocus()`)), 'dashboard unavailable');
  const stale = await view(`chrome.runtime.sendMessage({
    type:'reviewPerpsTrade', symbol:'SOL', side:'short', collateral:'25.25', observed:Date.now()-60000
  })`);
  assert.equal(stale.ok, false, 'expired ticket must be refused');
  assert.equal(served, 0);

  await edit('profile-market', 'BTC');
  const sizes = () => view(`byId('sizing-rows').textContent`);
  const btc = await sizes();
  assert.match(await view(`byId('sizing-profile').textContent`), /^BTC/);
  await edit('profile-market', 'SOL');
  assert.notEqual(await sizes(), btc);
  assert.equal(await view(`byId('sizing-rows').children.length`), 4);
  assert.match(await view(`byId('sizing-profile').textContent`), /^SOL/);
  assert.equal(await view(`byId('sizing-profile').textContent === byId('detail-name').textContent`), true);
  await edit('profile-role', 'auto'); // The frozen study selects only ZEC.
  assert.ok(await view(`byId('sizing-panel').hidden && byId('trade-top').disabled`));
  await edit('profile-role', '');
  assert.ok(await view(`!byId('sizing-panel').hidden && byId('trade-profile').textContent.includes('SOL')`));
  await click('trade-top');
  assert.ok(await view(`byId('ticket').open && byId('ticket-title').textContent.startsWith('SOL') &&
    !byId('ticket-side').value && !byId('ticket-amount').value && byId('ticket-open').disabled`));
  await edit('ticket-side', 'short');
  for (const amount of ['20', '25.25']) {
    await edit('ticket-amount', amount);
    assert.ok(await view(`byId('ticket-review').hidden && !byId('ticket-check').checked && byId('ticket-open').disabled`));
    await click('ticket-preview');
    await browser.waitFor(() => view(`!byId('ticket-preview').disabled`));
    assert.ok(await view(`!byId('ticket-review').hidden && byId('ticket-open').disabled`),
      await view(`byId('ticket-info').textContent`));
    assert.ok(await view(`byId('ticket-info').textContent.includes('Short/Sell · SOL · ${amount} USDC') &&
      byId('ticket-estimates').textContent.includes((123.45).toLocaleString())`));
    await click('ticket-check');
    assert.ok(await view(`!byId('ticket-open').disabled`));
  }
  assert.equal(served, 0);
  await click('ticket-open');
  const handoff = await browser.waitFor(() => view(`!byId('ticket-side').disabled && byId('ticket-info').textContent`), 16000);
  const pages = (await browser.targets()).filter(t => t.type === 'page' && t.url === venue);
  assert.equal(pages.length, 1, handoff || 'No response to handoff');
  const page = await browser.attach(pages[0].targetId);
  const status = await browser.waitFor(() => browser.evaluate(page,
    'document.querySelector(\'aside[role="status"]\')?.textContent'), 2000);
  assert.match(handoff, /Draft prepared/, status || 'ticket was not staged');
  assert.ok(await view(`byId('ticket-open').disabled && !byId('ticket-check').checked && !byId('ticket-amount').value`));
  assert.match(status, /10× draft.*Short\/Sell/);
  const observed = await browser.evaluate(page, `({
    ...window.audit, collateral:document.getElementById('amount').value,
    leverage:document.getElementById('leverage').value,
    enabled:!document.getElementById('action').disabled,
    focused:document.activeElement === document.getElementById('action'),
    side:document.querySelector('[role="radio"][aria-checked="true"]').getAttribute('aria-label')
  })`);
  assert.deepEqual(observed, {
    inputs: [['leverage', '10'], ['amount', '25.25']], clicks: 0, submits: 0,
    collateral:'25.25', leverage:'10', enabled:true, focused:false, side:'Short',
  });
  assert.equal(served, 1);
  isolation.assertHealthy();
  assert.deepEqual(errors, []);
  console.log(browser.version, '· profile refreshed · stale ticket refused · edit revoked confirmation',
    '· SOL short 25.25 USDC at 10× staged once · no venue clicks or submits');
} finally {
  await browser.close();
}
