#!/usr/bin/env node
/**
 * The real worker and content script manage a synthetic SOL position
 * alongside an existing BTC position. Every HTTP request is intercepted, even
 * the first navigation of the new tab. No wallet, signer or venue service.
 */
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { findChromeForTesting, launch } from '../e2e/lib/cdp.mjs';
import { isolateTargets } from '../e2e/lib/isolation.mjs';

const venue = 'https://jup.ag/perps/long/USDC-SOL';
const occupiedVenue = 'https://jup.ag/perps/long/USDC-HYPE';
const api = 'https://perps-api.jup.ag/v1/';
const feed = api + 'pyth/fixed_rate%40200ms/';
// Deliberately match the side, price and size of the future SOL position.
// A first-row or price-only close would hit the existing position.
const position = (coin, side = 'Long', protection = 0) => `
  <div class="perps-position-table-row" id="row-${coin}">
    <div><button>${coin}</button><span>${side} 10x</span></div>
    <div>$10.00</div>
    <div>$100.00 / <span id="mark-${coin}">$100.00</span></div>
    <div>${side === 'Long' ? '$90.50' : '$109.50'}</div>
    <div><span>$100.00</span><span>1 ${coin}</span></div>
    <div>$10.00</div><div>${protection ? '<button type="button">View (' + protection + ')</button>' : ''}<button type="button" aria-label="Add TP/SL"></button></div>
    <div><button id="quick-${coin}" aria-label="Quick close ${coin} position">Quick close</button></div>
  </div>`;

function fixture({ rows = [position('BTC')], count = rows.length, orders = 0, responsive = false } = {}) {
  return `<!doctype html><html><body>
${responsive ? '<style>@media(max-width:1439px){.perps-position-table-row{display:none}}</style>' : ''}
<header><button type="button">
  <img alt="Jupiter Wallet" width="30" height="30" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'/%3E">
  <div><span><span translate="no">8H…Pz</span></span></div>
</button></header>
<button id="positions" role="tab" aria-selected="true">Positions (${count})</button>
<button role="tab" aria-selected="false">Open Orders<span style="display:block">(${orders})</span></button>
<button type="button" id="all">Close All</button>
<section id="list">${rows.join('') || 'Loading positions'}</section>
<form>
  <button type="button" role="radio" aria-label="Long" aria-checked="true">Long/Buy</button>
  <button type="button" role="radio" aria-label="Short" aria-checked="false">Short/Sell</button>
  <button type="button" role="tab" aria-selected="true">Market</button>
  <button type="button" role="tab" aria-selected="false">Limit</button>
  <button type="button">USDC</button><button type="button">255 USDC</button>
  <input type="text" id="amount" aria-label="Collateral amount" inputmode="decimal">
  <input type="range" id="leverage" aria-label="Leverage" min="1.1" max="250" step="0.1" value="50" aria-valuetext="50x">
  <input type="text" id="multiple" value="50x">
  <label><input type="checkbox">Add TP/SL</label>
  <button type="button" id="action" disabled>Long/Buy</button>
</form>
<template id="position">${position('SOL')}</template>
<dialog role="dialog" id="question">
  <h2>Close Entire Position?</h2><p>This will send an order to close your SOL position.</p>
  <button id="yes">Confirm</button><button>Dismiss</button>
</dialog>
<script>
  const byId = id => document.getElementById(id);
  window.audit = [];
  document.addEventListener('submit', event => event.preventDefault());
  // Simulate the venue rendering its own 10× notional at the $100 breakout.
  // Changing an input property without dispatching an event leaves it stale.
  byId('leverage').oninput = () => {
    const text = byId('leverage').value + 'x';
    byId('leverage').setAttribute('aria-valuetext', text);
    byId('multiple').value = text;
  };
  byId('amount').oninput = () => {
    const usd = Number(byId('amount').value) * Number(byId('leverage').value);
    byId('action').disabled = !(usd > 0);
    byId('action').replaceChildren('Long/Buy ' + usd / 100 + ' SOL', document.createElement('br'), '≈ $' + usd.toFixed(2));
  };
  document.addEventListener('click', event => {
    const id = event.target.id;
    if (id === 'action') {
      audit.push([id, Number(byId('amount').value), Number(byId('leverage').value)]);
      const toast = document.createElement('div');
      toast.setAttribute('role', 'alert');
      toast.textContent = 'Transaction submitted · fixture-private-ref';
      document.body.append(toast);
      setTimeout(() => toast.remove(), 300);
      byId('positions').textContent = 'Positions (2)';
      byId('list').append(byId('position').content.cloneNode(true));
    } else {
      audit.push(id);
      if (id === 'quick-SOL') byId('question').showModal();
      if (id === 'yes') {
        byId('question').close();
        byId('positions').textContent = 'Positions (1)';
        byId('row-SOL').remove();
      }
    }
  });
</script></body></html>`;
}

let mark = 99, pages = 0, histories = 0, prices = 0, poolReads = 0, isolation, occupiedPage, workbench = false;
const errors = [];
function response(url) {
  if (url === api + 'pool-info?mint=So11111111111111111111111111111111111111112') {
    poolReads++;
    return { openFeePercent: 0.06, maxPriceImpactFeePercent: 0.5, longBorrowRatePercent: 0.002, shortBorrowRatePercent: 0.004 };
  }
  if (url.startsWith(feed + 'prices?feedId=6&')) {
    prices++;
    if (mark === null) return null;
    return { data: [{ price_feed_id: 6, feed_update_timestamp: (Date.now() - 1000) * 1000, price: mark * 100, exponent: -2 }] };
  }
  if (url.startsWith(feed + 'history?')) {
    const params = new URL(url).searchParams;
    const from = Number(params.get('from')), to = Number(params.get('to'));
    const count = (to - from) / 60;
    if (params.get('symbol') !== 'SOLUSD' || params.get('resolution') !== '1' ||
        (workbench ? !Number.isInteger(count) || count <= 0 || count > 720 : count !== 32 * 10)) return null;
    histories++;
    const fill = n => Array(count).fill(n);
    return { s:'ok', t:Array.from({ length:count }, (_, i) => from + i * 60), o:fill(99), h:fill(99.5), l:fill(98.5), c:fill(99) };
  }
  return null;
}

function intercept({ method, params, sessionId }, client) {
  if (method === 'Runtime.exceptionThrown') errors.push(params.exceptionDetails.text);
  if (method !== 'Fetch.requestPaused') return;
  const { requestId, request, resourceType } = params;
  const document = request.method === 'GET' && [venue, occupiedVenue].includes(request.url) && resourceType === 'Document';
  const html = document && (request.url === occupiedVenue ? occupiedPage :
    fixture({ responsive: true, rows: [position('BTC', 'Long', 1)], orders: 1 }));
  if (document) pages++;
  if (request.method !== 'GET') errors.push('Unexpected HTTP method ' + request.method);
  const data = request.method === 'GET' && !document && response(request.url);
  const result = document || data ? client.call('Fetch.fulfillRequest', {
    requestId, responseCode:200, body:Buffer.from(document ? html : JSON.stringify(data)).toString('base64'),
    responseHeaders:[
      { name:'Content-Type', value:document ? 'text/html; charset=utf-8' : 'application/json' },
      { name:'Access-Control-Allow-Origin', value:'*' },
    ],
  }, sessionId) : client.call('Fetch.failRequest', { requestId, errorReason:'BlockedByClient' }, sessionId);
  result.catch(error => errors.push(error.message));
}

const chrome = process.env.CHROME || findChromeForTesting();
if (!chrome) {
  console.error('No Chrome for Testing binary found.');
  process.exit(2);
}
const browser = await launch({
  chrome, extension:fileURLToPath(new URL('../', import.meta.url)), noSandbox:process.env.E2E_NO_SANDBOX === '1',
  beforeLoad:async client => {
    isolation = await isolateTargets(client, { onEvent:intercept });
    await client.call('Fetch.enable', { patterns:[{ urlPattern:'http*' }] });
  },
});
try {
  const url = 'chrome-extension://' + browser.extensionId + '/src/perps/portfolio.html';
  const { targetId } = await browser.call('Target.createTarget', { url });
  const dashboard = await browser.attach(targetId);
  const view = expr => browser.evaluate(dashboard, `(() => {
    const byId = id => document.getElementById(id);
    return ${expr};
  })()`);
  const edit = (id, value) => view(`(() => {
    const input = byId('${id}');
    input.value = '${value}';
    input.dispatchEvent(new Event(input.tagName === 'SELECT' ? 'change' : 'input', { bubbles:true }));
  })()`);
  // CDP presses only extension controls. Every venue action has to come from the bot.
  async function click(id, tab = dashboard, path = url) {
    if (tab === dashboard) {
      assert.equal(path, url);
      assert.ok(['hype-live', 'live-cancel', 'live-profile', 'live-page', 'live-news', 'live-check', 'live-start', 'live-stop', 'row-live'].includes(id));
    } else {
      assert.equal(path.split('#')[0], url.replace('portfolio.html', 'activity.html'));
      assert.equal(id, 'activity-launch');
    }
    // Reactivating the dashboard and scrolling its review can move the
    // target between measurement and mouse-down. Only sample geometry
    // again. Never repeat the click if the decision was not observed.
    const point = await browser.evaluate(tab, `(async () => {
      const button = '${id}' === 'row-live'
        ? document.querySelector('#profile-rows .row-live[aria-label="Start live trade for SOL · Price Channel · 10m · 3% / 1.5%"]')
        : document.getElementById('${id}');
      const ready = () => location.href === ${JSON.stringify(path)} && document.hasFocus() && !document.hidden &&
        button?.isConnected && !button.disabled && !button.hidden;
      if (!ready()) return null;
      button.scrollIntoView({ block:'center', behavior:'instant' });
      let previous;
      for (let frame = 0; frame < 10; frame++) {
        await new Promise(resolve => requestAnimationFrame(resolve));
        if (!ready()) return null;
        const rect = button.getBoundingClientRect();
        const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
        if (previous?.x === x && previous.y === y && document.elementFromPoint(x, y) === button) return { x, y };
        previous = { x, y };
      }
      return null;
    })()`);
    assert.ok(point, 'Unavailable dashboard control ' + id);
    for (const type of ['mousePressed', 'mouseReleased']) {
      await browser.call('Input.dispatchMouseEvent', { ...point, type, button:'left', clickCount:1 }, tab);
    }
  }
  const phase = () => view(`byId('live-phase')?.dataset.phase`);
  async function inspectActivity(open, check, review = false) {
    const before = new Set((await browser.targets()).map(t => t.targetId));
    await open();
    const target = await browser.waitFor(async () => (await browser.targets()).find(t =>
      t.type === 'page' && !before.has(t.targetId) && t.url.split('#')[0] === url.replace('portfolio.html', 'activity.html')));
    assert.ok(target, 'Strategy activity opens in its own extension tab');
    const tab = await browser.attach(target.targetId);
    await browser.call('Emulation.setDeviceMetricsOverride', { width: 320, height: 740, deviceScaleFactor: 1, mobile: false }, tab);
    // Chrome can advertise the requested URL before replacing its complete
    // about:blank document. Check the renderer's URL before touching the DOM.
    const ready = `location.href === ${JSON.stringify(target.url)} && document.readyState === 'complete' &&
      document.body?.classList.contains('activity')`;
    assert.ok(await browser.waitFor(() => browser.evaluate(tab, ready + ' && (' + check + ')')),
      'Expected activity, saw ' + await browser.evaluate(tab, 'document.body?.innerText.slice(0, 600)'));
    assert.ok(await browser.evaluate(tab, `document.documentElement.scrollWidth <= innerWidth &&
      !document.querySelector('button:not(#activity-launch, [data-session]),input')`), 'Strategy activity only reads');
    if (review) {
      assert.ok(await browser.waitFor(() => browser.evaluate(tab, 'document.hasFocus()')));
      await click('activity-launch', tab, target.url);
      const reviewURL = url + '#review=SOL&rule=channel-600-guard';
      const child = await browser.waitFor(async () => (await browser.targets()).find(t =>
        t.type === 'page' && !before.has(t.targetId) && t.url === reviewURL));
      assert.ok(child, 'Activity opens the selected strategy in its own dashboard');
      const reviewTab = await browser.attach(child.targetId);
      assert.ok(await browser.waitFor(() => browser.evaluate(reviewTab, `document.querySelector('#live-dialog')?.open &&
        document.querySelector('#live-title').textContent === 'SOL · Price Channel · 10m · 3% / 1.5%' &&
        document.querySelector('#live-start').disabled && !document.querySelector('#live-check').checked &&
        !document.querySelector('#live-collateral').value && !document.querySelector('#ticket').open`)));
      assert.equal(pages, 0);
      await browser.call('Target.closeTarget', { targetId: child.targetId });
    }
    await browser.call('Target.closeTarget', { targetId: target.targetId });
  }
  const dryGrid = () => view(`chrome.storage.local.get(['config','runtime','limits'])
    .then(({ config, runtime, limits }) => config?.mode === 'dry-run' && runtime?.armed === false &&
      runtime.killSwitch === false && limits?.killSwitch === false)`);
  async function waitPhase(expected) {
    const ready = await browser.waitFor(async () => (await phase()) === expected, 30000);
    assert.ok(ready, 'Expected ' + expected + ', got ' + await phase() + ' · ' + await view(`byId('live-message').textContent`));
  }
  assert.ok(await browser.waitFor(() => view(`document.readyState === 'complete' &&
    byId('live-profile')?.disabled === false && byId('portfolio-status').textContent === 'Off' && document.hasFocus()`)),
    'dashboard unavailable');
  assert.ok(await browser.waitFor(dryGrid), 'install must initialize runtime, limits and the disarmed grid');
  const compact = { width: 367, height: 670, mobile: false, deviceScaleFactor: 1 };
  await browser.call('Emulation.setDeviceMetricsOverride', compact, dashboard);
  await view("location.hash = 'profiles-MISSING'");
  assert.ok(await browser.waitFor(() => view(`byId('live-top').disabled && byId('trade-top').disabled &&
    byId('profile-detail').hidden && byId('profile-rows').innerText.includes('no profiles')`)),
    'unsupported market must show the reason instead of a trade for another coin');
  await view("location.hash = 'profiles-SOL'");
  assert.ok(await browser.waitFor(() => view(`document.activeElement === byId('profile-market') &&
    document.activeElement.getBoundingClientRect().top >= 0 && byId('profile-market').value === 'SOL' &&
    byId('jump-profile').checkVisibility() && byId('live-selection').textContent.includes(byId('detail-name').textContent)`)),
    'the market selector and route to the selected profile must remain visible on narrow screens');
  await view("byId('jump-profile').click()");
  assert.ok(await browser.waitFor(() => view(`document.activeElement === byId('detail-name') &&
    byId('detail-name').getBoundingClientRect().top > 0 &&
    byId('live-profile').getBoundingClientRect().bottom <= innerHeight`)), 'profile link must reveal the selected controls');
  await view("history.replaceState(null, '', location.pathname)");
  await browser.call('Emulation.clearDeviceMetricsOverride', {}, dashboard);
  await edit('hype-rule', 'macd-900-flip');
  await click('hype-live');
  assert.equal(await view(`byId('live-title').textContent`), 'HYPE · MACD · 15m · Signal');
  await edit('live-collateral', '51');
  await edit('live-entries', '2');
  assert.ok(await view(`byId('live-check').disabled && byId('live-start').disabled`));
  await click('live-cancel');
  assert.equal(pages, 0);
  await edit('profile-market', 'SOL');
  await edit('profile-family', 'Price Channel');
  await view(`Array.from(byId('profile-rows').querySelectorAll('button'))
    .find(control => control.textContent.includes('Price Channel · 10m · 3% / 1.5%')).click()`);
  assert.equal(await view(`byId('detail-name').textContent`), 'SOL · Price Channel · 10m · 3% / 1.5%');
  await inspectActivity(() => view("byId('strategy-activity').click()"),
    `document.querySelector('#launch-note').textContent.includes('SOL · Price Channel · 10m · 3% / 1.5%') &&
      !document.querySelector('#activity-launch').disabled`, true);
  await browser.call('Target.activateTarget', { targetId });
  assert.ok(await browser.waitFor(() => view('document.hasFocus() && !document.hidden')));
  await click('live-profile');
  await click('live-cancel');
  await view(`Array.from(byId('profile-rows').querySelectorAll('button.link'))
    .find(control => !control.textContent.includes('10m · 3% / 1.5%')).click()`);
  assert.notEqual(await view("byId('detail-name').textContent"), 'SOL · Price Channel · 10m · 3% / 1.5%');
  await click('row-live');
  assert.equal(await view("byId('live-title').textContent"), 'SOL · Price Channel · 10m · 3% / 1.5%');
  assert.equal(await view(`byId('live-title').textContent`), await view(`byId('detail-name').textContent`));
  assert.ok(await view(`byId('live-dialog').open && !byId('ticket').open && byId('live-start').disabled && !byId('live-check').checked`));
  await edit('live-collateral', '9');
  await edit('live-entries', '2');
  await click('live-check');
  assert.ok(await view(`!byId('live-news').checked`));
  await click('live-news');
  assert.ok(await view(`byId('live-news').checked && !byId('live-check').checked && byId('live-start').disabled`));
  await click('live-news');
  await click('live-check');
  await edit('live-collateral', '10');
  assert.ok(await view(`!byId('live-check').checked && byId('live-start').disabled`));
  await click('live-check');
  await view(`byId('live-start').click()`);
  assert.ok(await view(`byId('live-dialog').open`), 'synthetic start must not launch a session');
  assert.equal(pages, 0);
  await click('live-start');
  // Simulate a laptop display where Jupiter shows only cards, even after
  // maximizing. The extension must reveal the real table in this tab alone.
  const dedicated = await browser.waitFor(async () => (await browser.targets()).find(t => t.type === 'page' && t.url === venue));
  assert.ok(dedicated);
  const sourceWindow = await browser.call('Browser.getWindowForTarget', { targetId });
  const destination = () => browser.call('Browser.getWindowForTarget', { targetId: dedicated.targetId });
  const moved = await browser.waitFor(async () => (await destination()).windowId !== sourceWindow.windowId, 15000);
  assert.ok(moved, 'the narrow venue tab should move to its own window');
  const { windowId } = await destination();
  await browser.call('Browser.setWindowBounds', { windowId, bounds: { windowState: 'normal' } });
  await browser.call('Browser.setWindowBounds', { windowId, bounds: { width: 1280, height: 900 } });
  await waitPhase('waiting');
  assert.ok(await browser.waitFor(() => histories > 0), 'no history read');
  const tabs = (await browser.targets()).filter(t => t.type === 'page' && t.url === venue);
  assert.equal(tabs.length, 1);
  const page = await browser.attach(tabs[0].targetId);
  assert.ok(await browser.evaluate(page, 'innerWidth >= 1440 && document.getElementById("row-BTC").checkVisibility()'));
  assert.equal(await view('chrome.tabs.getCurrent().then(tab => chrome.tabs.getZoom(tab.id))'), 1);
  const audit = () => browser.evaluate(page, 'window.audit');
  const notice = session => browser.evaluate(session,
    'document.querySelector("#smt-perps-live")?.shadowRoot?.querySelector("[role=status]")?.textContent');
  const positions = () => browser.evaluate(page, '[...document.querySelectorAll("#list .perps-position-table-row")].map(row => row.id)');
  const btc = await browser.evaluate(page, 'document.getElementById("row-BTC").outerHTML');
  assert.deepEqual(await positions(), ['row-BTC']);
  assert.deepEqual(await audit(), [], 'start must wait for a signal');
  assert.ok(await browser.evaluate(page, '!!document.querySelector("#smt-perps-live")?.shadowRoot?.querySelector("button")'));

  await browser.evaluate(page, `(() => {
    const modal = document.createElement('dialog');
    modal.id = 'announcement';
    modal.textContent = 'Market update';
    document.body.append(modal);
    modal.showModal();
  })()`);
  assert.ok(await browser.waitFor(async () => /dialog.*paused/i.test(await notice(page))), 'open modal must pause trading');
  assert.deepEqual(await audit(), []);
  // Every successful account read requests a mark. A second read must not
  // be allowed to hide a stale warning on the first successful one.
  const beforeRecovery = prices;
  // Observe the very first strategy message, including a flash shorter
  // than the browser test's polling interval.
  await browser.evaluate(page, `(() => {
    const status = document.querySelector('#smt-perps-live').shadowRoot.querySelector('[role=status]');
    const observer = new MutationObserver(() => {
      if (!status.textContent.startsWith('SOL live auto · Price Channel')) return;
      window.firstStrategyNotice = status.textContent;
      observer.disconnect();
    });
    observer.observe(status, { childList: true, characterData: true, subtree: true });
    document.getElementById('announcement').remove();
  })()`);
  const recovered = await browser.waitFor(() => browser.evaluate(page, 'window.firstStrategyNotice'));
  assert.equal(recovered, 'SOL live auto · Price Channel · 10m · 3% / 1.5% · Synchronized. Waiting for a new signal.');
  assert.equal(prices, beforeRecovery + 1, 'banner must recover on the first successful account read');
  assert.deepEqual(await audit(), []);

  mark = 100; // Break the closed channel high.
  await waitPhase('holding');
  const poolReadsAtFill = poolReads;
  assert.ok(await view(`byId('live-selection').hidden && !byId('live-stop').hidden`));
  assert.ok(await dryGrid(), 'a live Perps session cannot arm the grid');
  assert.ok(await view(`byId('live-current').textContent.includes('SOL · Price Channel · 10m · 3% / 1.5%') &&
    byId('live-current').textContent.includes('1/2') && byId('live-profile').disabled`));
  assert.deepEqual(await audit(), [['action', 10, 10]]);
  assert.deepEqual(await positions(), ['row-BTC', 'row-SOL']);
  assert.equal(await browser.evaluate(page, 'document.getElementById("action").innerText'), 'Long/Buy 1 SOL\n≈ $100.00');
  assert.equal(await browser.evaluate(page, 'document.getElementById("leverage").getAttribute("aria-valuetext")'), '10x');
  await edit('profile-market', 'BTC');
  assert.ok(await view(`byId('detail-name').textContent.startsWith('BTC') &&
    byId('live-current').textContent.startsWith('SOL') && !byId('live-profile').disabled`),
    'browsing another profile cannot retarget the session, and its own coin is free');
  await inspectActivity(() => view("byId('strategy-activity').click()"), `document.querySelector('#strategy').textContent.startsWith('SOL · Price Channel') &&
    document.querySelector('#selected').textContent.startsWith('BTC') &&
    document.querySelector('#phase').textContent === 'Holding' && document.querySelector('#sessions').hidden &&
    !document.querySelector('#activity-launch').disabled &&
    document.querySelector('#checks').textContent.includes('$103') &&
    document.querySelector('#checks').textContent.includes('Confirmed entries1') &&
    document.querySelector('#attempts').textContent.includes('submission_reported') &&
    document.querySelector('#attempts').textContent.includes('Matching open position confirmed') &&
    !document.body.innerText.includes('fixture-private-ref') &&
    document.querySelector('#events').textContent.includes('New long signal')`);
  // A second coin starts, fails its own account check and ends. The first
  // position stays held by its own session in its own tab.
  await checkVeto(await startHype({ rows: [position('HYPE', 'Short')] }), '1 HYPE position',
    /A position is already open for HYPE\..*Nothing was changed\./);
  assert.deepEqual(await view(`[...byId('live-sessions').children].map(b => [b.textContent, b.ariaPressed])`),
    [['HYPE · Stopped', 'true'], ['SOL · Position open', 'false']]);
  assert.ok(await view(`byId('live-stop').hidden && !byId('hype-live').disabled`));
  await view(`byId('live-sessions').children[1].click()`);
  await waitPhase('holding');
  assert.ok(await view(`byId('live-current').textContent.startsWith('SOL') && !byId('live-stop').hidden && byId('live-sessions').hidden`));
  assert.deepEqual(await audit(), [['action', 10, 10]]);
  await browser.call('Target.activateTarget', { targetId: dedicated.targetId });
  await browser.evaluate(page, `document.getElementById("mark-SOL").textContent = "$104.00";
    document.getElementById("row-SOL").children[4].firstElementChild.textContent = "$104.00"`);
  mark = 104; // Beyond the 3% target, still a long signal.
  assert.ok(await browser.waitFor(() => browser.evaluate(page, 'window.audit.includes("yes")'), 25000),
    'expected the exact position close and its confirmation');
  assert.equal(poolReads, poolReadsAtFill, 'a price exit must not depend on another pool fee request');
  // Move inside the channel before the next flat read, even when this test
  // straddles a ten-minute boundary and both directions become eligible again.
  mark = 99;
  await waitPhase('waiting');
  assert.deepEqual(await audit(), [['action', 10, 10], 'quick-SOL', 'yes']);
  assert.deepEqual(await positions(), ['row-BTC']);
  assert.equal(await browser.evaluate(page, 'document.getElementById("row-BTC").outerHTML'), btc);
  // Send a trusted Enter solely to the extension's shadow button. The
  // fixture records the retargeted click on the host alongside all trades.
  await inspectActivity(async () => {
    await browser.call('Target.activateTarget', { targetId: dedicated.targetId });
    assert.ok(await browser.waitFor(() => browser.evaluate(page, `(() => {
      if (!document.hasFocus()) return false;
      const root = document.querySelector('#smt-perps-live').shadowRoot;
      const button = [...root.querySelectorAll('button')].find(b => b.textContent === 'Strategy activity ↗');
      if (!button || button.disabled) return false;
      button.focus();
      return root.activeElement === button;
    })()`)));
    for (const type of ['keyDown', 'keyUp']) {
      await browser.call('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13,
        text: type === 'keyDown' ? '\r' : '' }, page);
    }
  }, `document.querySelector('#strategy').textContent.startsWith('SOL · Price Channel') &&
    document.querySelector('#phase').textContent === 'Waiting' &&
    document.querySelectorAll('#attempts details').length === 2 &&
    document.querySelector('#attempts details').textContent.includes('Position confirmed closed') &&
    document.querySelector('#events').textContent.includes('take profit')`);
  assert.deepEqual(await positions(), ['row-BTC']);
  await browser.call('Target.activateTarget', { targetId });
  assert.ok(await browser.waitFor(() => view('document.hasFocus()')));
  await click('live-stop');
  await waitPhase('stopped');
  assert.deepEqual(await audit(), [['action', 10, 10], 'quick-SOL', 'yes', 'smt-perps-live']);
  assert.equal(pages, 2);
  assert.ok(await view(`byId('portfolio-status').textContent === 'Off' && !byId('ticket').open`));
  async function startHype(options) {
    occupiedPage = fixture(options);
    const prior = new Set((await browser.targets()).map(t => t.targetId));
    await browser.call('Target.activateTarget', { targetId });
    assert.ok(await browser.waitFor(() => view(`chrome.tabs.getCurrent().then(tab =>
      tab.active && !tab.pendingUrl && document.hasFocus() && !document.hidden && !byId('hype-live').disabled)`)),
    'HYPE review requires the visible, active dashboard');
    await click('hype-live');
    assert.match(await view("byId('live-method').textContent"), /GUM API/);
    await click('live-page');
    assert.match(await view("byId('live-method').textContent"), /wallet execution/);
    await edit('live-collateral', '10');
    await click('live-check');
    await click('live-start');
    const review = await view(`byId('live-dialog').open ? {
      focused:document.hasFocus(), hidden:document.hidden, consent:byId('live-check').checked,
      disabled:byId('live-start').disabled, focusTarget:document.activeElement?.id
    } : null`);
    assert.equal(review, null, 'HYPE confirmation did not close the review ' + JSON.stringify(review));
    const next = await browser.waitFor(async () => (await browser.targets())
      .find(t => t.type === 'page' && t.url === occupiedVenue && !prior.has(t.targetId)));
    if (!next) {
      const status = await view(`[byId('live-phase').dataset.phase, byId('live-message').textContent,
        document.visibilityState, document.hasFocus()]`);
      const targets = (await browser.targets()).filter(t => !prior.has(t.targetId))
        .map(t => [t.type, t.url === occupiedVenue, t.url === 'about:blank']);
      assert.fail('Missing dedicated HYPE tab ' + JSON.stringify({ status, pages, targets }));
    }
    return browser.attach(next.targetId);
  }

  async function checkVeto(session, reason, dashboardReason) {
    await waitPhase('stopped');
    // The local explanation must survive the worker's final stop.
    const stopped = await browser.waitFor(() => browser.evaluate(session,
      'document.querySelector("#smt-perps-live")?.shadowRoot?.querySelector("button")?.disabled === true'));
    assert.ok(stopped, 'Expected venue stop. ' + await notice(session) + ' · ' + await view(`byId('live-message').textContent`) +
      ' · ' + await browser.evaluate(session, '[document.hasFocus(),document.visibilityState,innerWidth,document.readyState].join(" ")'));
    const warning = reason.includes('order') ? ' Could not rule out an order for HYPE.' : '';
    assert.equal(await notice(session), 'HYPE live auto did not start. Jupiter showed ' + reason + '.' + warning + ' No order was submitted.');
    assert.match(await view(`byId('live-message').textContent`), dashboardReason);
    assert.deepEqual(await browser.evaluate(session, 'window.audit'), []);
  }

  // A count of two and just one visible, unrelated row cannot prove HYPE is flat.
  // When the second position appears, its opposite side must also block entry.
  const incomplete = await startHype({ count: 2 });
  assert.ok(await browser.waitFor(async () => /complete Positions table/.test(await notice(incomplete)), 20000));
  assert.equal(await phase(), 'starting');
  assert.deepEqual(await browser.evaluate(incomplete, 'window.audit'), []);
  await browser.evaluate(incomplete,
    `document.getElementById('list').insertAdjacentHTML('beforeend', ${JSON.stringify(position('HYPE', 'Short'))})`);
  await checkVeto(incomplete, '1 HYPE position', /A position is already open for HYPE\..*Nothing was changed\./);

  // A complete table must explain every order. The ETH stop only accounts for one.
  for (const options of [{ orders: 1 }, { rows: [position('ETH', 'Short', 1), position('ANT')], orders: 2 }]) {
    const reason = options.orders === 1 ? '1 open order' : '2 open orders';
    await checkVeto(await startHype(options), reason, /Jupiter shows open orders\..*Nothing was changed\./);
  }
  assert.equal(pages, 5);
  assert.ok(await dryGrid());
  // The paper workbench must distinguish marked equity from realized balance.
  // Drop the SOL mark after a paper fill and then restore it on the same book.
  workbench = true;
  const paper = await browser.call('Target.createTarget', {
    url: 'chrome-extension://' + browser.extensionId + '/src/perps/panel.html#market=SOL',
  });
  const panel = await browser.attach(paper.targetId);
  const read = expr => browser.evaluate(panel, `(() => {
    const byId = id => document.getElementById(id);
    return ${expr};
  })()`);
  await browser.call('Emulation.setDeviceMetricsOverride', { ...compact, width: 320 }, panel);
  assert.ok(await browser.waitFor(() => read("byId('open')?.disabled === false")));
  await read("byId('open').click()");
  assert.ok(await browser.waitFor(() => read("!byId('close').disabled && byId('performance').innerText.includes('Open P&L $')")));
  await inspectActivity(() => read("byId('strategy-activity').click()"), `document.querySelector('#selected').textContent.includes('SOL') &&
    document.querySelector('#paper').textContent.includes('Long from') &&
    document.querySelector('#activity-launch').textContent.includes('Start live trade · SOL')`);
  await browser.call('Target.activateTarget', { targetId: paper.targetId });
  assert.ok(await browser.waitFor(() => read('document.hasFocus() && !document.hidden')));
  // A non-overlay vertical scrollbar takes space out of the layout viewport.
  // Chrome can return the previous viewport but the new content width on
  // the first style flush. Wait for the scrollbar layout to be painted.
  await read(`(async () => {
    const style = document.createElement('style');
    style.textContent = 'html { overflow-y: scroll } html::-webkit-scrollbar { width: 17px }';
    document.head.append(style);
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  })()`);
  const layout = await read(`({
    windowWidth: innerWidth,
    viewport: document.documentElement.clientWidth,
    content: Math.max(document.body.scrollWidth, document.documentElement.scrollWidth),
    controlsTop: byId('positions').querySelector('.actions').getBoundingClientRect().top,
    labelBottom: byId('positions').querySelector('strong').getBoundingClientRect().bottom,
  })`);
  assert.equal(layout.windowWidth, 320);
  assert.ok(layout.viewport > 0 && layout.viewport < layout.windowWidth, 'Missing scrollbar gutter ' + JSON.stringify(layout));
  assert.ok(layout.content <= layout.viewport, 'Paper panel overflow ' + JSON.stringify(layout));
  assert.ok(layout.controlsTop >= layout.labelBottom, 'Overlapping position actions ' + JSON.stringify(layout));
  mark = null;
  await read("document.dispatchEvent(new Event('visibilitychange'))");
  assert.ok(await browser.waitFor(() => read(`byId('close').disabled &&
    byId('performance').innerText.includes('Equity — · Open P&L —') && byId('fees').textContent.includes('fresh mark')`), 12000),
  'Missing mark must suspend paper exits, equity and fee estimates');
  mark = 99;
  await read("document.dispatchEvent(new Event('visibilitychange'))");
  assert.ok(await browser.waitFor(() => read(`!byId('close').disabled &&
    byId('performance').innerText.includes('Open P&L $') && byId('positions').children.length === 1`), 12000),
  'A restored mark must recover the same paper position');
  // Simulate another panel replacing the position. The next poll reads the
  // replacement before requesting prices, while the button still shows the old book.
  await read(`(async () => {
    const { openWorkbenchStore, paperMarketKey } = await import(chrome.runtime.getURL('src/perps/workbench-store.js'));
    const store = await openWorkbenchStore();
    try {
      await store.update(paperMarketKey('JLP', 'SOL'), account => {
        account.broker.position.id = 'replacement';
        return { account, trades: [] };
      });
    } finally { store.close(); }
    const originalFetch = window.fetch;
    window.fetch = (...args) => {
      window.fetch = originalFetch;
      byId('close').click();
      return originalFetch(...args);
    };
    document.dispatchEvent(new Event('visibilitychange'));
  })()`);
  assert.ok(await browser.waitFor(() => read(`byId('warning').textContent.includes('position has changed') &&
    byId('close').dataset.positionId === 'replacement' && !byId('close').disabled`)),
  'Closing the displayed position during a poll must preserve its unseen replacement');
  assert.ok(await read(`(() => {
    const clock = Date.now;
    Date.now = () => clock() + 30_000;
    try {
      document.dispatchEvent(new Event('visibilitychange'));
      return byId('close').disabled && byId('performance').textContent.includes('Equity — · Open P&L —');
    } finally { Date.now = clock; }
  })()`), 'Foregrounding must expire stale quotes before waiting for the poll');
  await browser.call('Target.closeTarget', { targetId: paper.targetId });
  assert.equal(pages, 5);
  isolation.assertHealthy();
  assert.deepEqual(errors, []);
  console.log(browser.version, '· selected SOL 10m channel · narrow table recovered · consent reset · no entry on launch',
    '· modal paused trading and first clean read restored the current strategy message',
    '· one 10 USDC × 10 long · HYPE started and refused while SOL stayed held · SOL target exit preserved BTC and its TP/SL · partial list, HYPE short and unverified orders blocked',
    '· strategy activity from dashboard, banner and paper panel · compact market focus · stale link blocked',
    '· missing paper mark and recovery · close race · foreground expiry · isolated fixtures only');
} finally {
  await browser.close();
}
