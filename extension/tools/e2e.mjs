#!/usr/bin/env node
/**
 * Real-browser end-to-end check.
 *
 * Loads the unpacked extension into Chrome for Testing, drives the real service
 * worker, popup and dashboard over the DevTools pipe, and asserts what a human
 * would otherwise have to click through at chrome://extensions.
 *
 *   node tools/e2e.mjs                       newest Chrome for Testing in ~/.cache/puppeteer
 *   node tools/e2e.mjs --zec-background       include two real alarms with the ZEC paper panel closed
 *   CHROME=/path/to/chrome node tools/e2e.mjs
 *   E2E_NO_SANDBOX=1 node tools/e2e.mjs      containers and CI runners without user namespaces
 *
 * The soltui bridge is exercised end to end: the real extension talks to the
 * soltui native messaging host (the production one when soltui is installed, a
 * protocol-identical fixture otherwise; the run says which) and its replies are
 * compared with what the extension's CLI and, with the real host, `soltui` print.
 * Only commands soltui lists as read_only are ever called (e2e/lib/guard.mjs).
 *
 * Scope, stated plainly: this verifies LOADING and DRY-RUN behaviour. It never
 * arms the extension, never signs, never sends a message that can change mode,
 * limits or keys (see e2e/lib/guard.mjs), and it blocks external requests
 * and serves fixtures for prices, candles and public market terms. It proves nothing about live orders.
 *
 * Exit codes: 0 all checks passed, 1 a check failed, 2 no usable browser.
 */

import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { findChromeForTesting, launch } from '../e2e/lib/cdp.mjs';
import { execFile } from 'node:child_process';
import { assertAllowedMessage, assertDisarmed, assertSoltuiCallAllowed } from '../e2e/lib/guard.mjs';
import { isolateTargets } from '../e2e/lib/isolation.mjs';
import { installHost } from '../e2e/lib/soltui-host.mjs';
import { voltyLearningFixture, voltyPerformanceFixture, voltyStatusFixture } from '../e2e/fixtures/fake-soltui-registry.js';
import { verifyDashboardWorkflows } from '../e2e/lib/dashboard-workspace.mjs';
import { verifySignalDesk } from '../e2e/lib/signal-desk.mjs';
import { verifyPaperMonitor } from '../e2e/lib/paper-monitor.mjs';

const EXT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SOL = 'So11111111111111111111111111111111111111112';
const USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v';
const STUB_PRICE = 75;
const CANARY = 'e2e-canary-api-key-7d1f0c9a52b84e63';

/* ----------------------------------------------------------------- reporting -- */

const results = [];
async function check(name, fn) {
  try {
    await fn();
    results.push({ name, ok: true });
    console.log(`ok   - ${name}`);
  } catch (err) {
    results.push({ name, ok: false, err });
    console.log(`FAIL - ${name}\n         ${String(err?.message ?? err).split('\n')[0]}`);
  }
}
function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}
function eq(actual, expected, msg) {
  assert(JSON.stringify(actual) === JSON.stringify(expected), `${msg}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
}

/* ----------------------------------------------------- network: stub and audit -- */

/** Every request any extension target made, so the checks can audit them. */
const requests = [];

/** The JSON-RPC method names in a POST body (one call or a batch); null when it is not JSON-RPC. */
function rpcMethodsOf(postData) {
  if (!postData) return null;
  try {
    const body = JSON.parse(postData);
    const calls = Array.isArray(body) ? body : [body];
    return calls.every((c) => typeof c?.method === 'string') ? calls.map((c) => c.method) : null;
  } catch {
    return null;
  }
}

// The read-only market reads the redesigned pages make (src/market). They are
// blocked like everything else; the audit proves they were reads.
const MARKET_GETS = [
  (u) => u === 'https://lite-api.jup.ag/price/v3',
  (u) => u === 'https://lite-api.jup.ag/swap/v1/quote',
  // Ultra's holdings READ only; /ultra/v1/order and /execute stay unexpected.
  (u) => /^https:\/\/lite-api\.jup\.ag\/ultra\/v1\/holdings\/[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(u),
  (u) => u.startsWith('https://coins.llama.fi/prices/current/'),
  (u) => u === 'https://yields.llama.fi/pools',
  // The shipped chart iframe attempts this keyless UI read. Interception still
  // blocks it; recognizing the exact path does not grant network access.
  (u) => u === 'https://www.tradingview-widget.com/embed-widget/advanced-chart/',
  (u) => /^https:\/\/api\.gum\.ag\/app\/perps\/(markets|(fundingRate|ohlcv)\/(ZEC|HYPE))$/.test(u),
];
const RPC_ORIGINS = ['https://base-rpc.publicnode.com', 'https://mainnet.base.org', 'https://api.mainnet-beta.solana.com'];
const READ_RPC = /^(eth_(call|chainId|getBalance|blockNumber)|get[A-Z][A-Za-z]*)$/;
const pageErrors = [];
const chartFixtureStart = Date.parse('2026-11-19T12:00:00Z') / 1000;
let chartFixtureEnabled = false;
const testBackground = process.argv.includes('--zec-background');
let zecAutoFixtureEnabled = false;
let zecFixtureMark = 100;

function gumChartFixture(url) {
  const start = Math.max(chartFixtureStart - 4 * 3600, Number(url.searchParams.get('from')));
  const end = Math.min(chartFixtureStart + 5 * 60, Number(url.searchParams.get('to')));
  return JSON.stringify(Array.from({ length: Math.max(0, (end - start) / 60) }, (_, i) => {
    const time = start + i * 60;
    const o = 100 + (time - chartFixtureStart) / 300;
    return { t: time * 1000, T: (time + 60) * 1000, i: '1m', s: 'ZEC', o, h: o + 1, l: o - 1, c: o + 0.5 };
  }));
}

// Use the panel's real clock. Hold the mark inside both channels until the
// optional background check moves it outside each level in turn.
function zecAutoFixture(url) {
  const timestamp = Math.floor(Date.now() / 1000);
  if (url.pathname === '/app/perps/markets') return JSON.stringify([{
    symbol: 'ZEC', maxLeverage: 50, markPrice: zecFixtureMark, timestamp,
    takerFeeBps: 3.5, makerFeeBps: 1.2, liquidationFeeBps: 75, stepSize: 0.001,
    riskTiers: [{ maintenanceMarginRatioBps: 100, notionalCap: 10000 }],
    orderLimitConfig: { market: { maxOpenOrderNotional: 20000, minOrderNotional: 5, maxOpenOrderQty: 25 } },
  }]);
  if (url.pathname === '/app/perps/fundingRate/ZEC') return JSON.stringify({
    symbol: 'ZEC', rateBps1h: 0.125, fundingUpdateTimestamp: timestamp,
  });
  if (url.pathname !== '/app/perps/ohlcv/ZEC' || url.searchParams.get('interval') !== '1m') return null;
  const from = Number(url.searchParams.get('from'));
  const count = (Number(url.searchParams.get('to')) - from) / 60;
  if (!Number.isSafeInteger(count) || count < 1 || count > 1440) return null;
  return JSON.stringify(Array.from({ length: count }, (_, i) => {
    const time = from + i * 60;
    const move = time % 120 ? 0.25 : -0.25;
    return { t: time * 1000, T: (time + 60) * 1000, i: '1m', s: 'ZEC',
      o: 100 - move, h: 101, l: 99, c: 100 + move };
  }));
}

const priceBody = JSON.stringify({
  [SOL]: { usdPrice: STUB_PRICE, decimals: 9 },
  [USDC]: { usdPrice: 1, decimals: 6 },
});

function handleBrowserEvent(m, browser) {
  if (m.method === 'Runtime.exceptionThrown') {
    const d = m.params.exceptionDetails;
    pageErrors.push(d.exception?.description || d.text);
  }
  if (m.method !== 'Fetch.requestPaused') return;
  const { requestId, request } = m.params;
  const url = new URL(request.url);
  requests.push({ method: request.method, url: `${url.origin}${url.pathname}`, rpcMethods: rpcMethodsOf(request.postData) });
  // Fixtures satisfy only allowlisted reads. External requests stay blocked.
  let body = null;
  if (request.method === 'GET') {
    if (url.origin === 'https://lite-api.jup.ag' && url.pathname === '/price/v3') body = priceBody;
    if (chartFixtureEnabled && url.origin === 'https://api.gum.ag' && url.pathname === '/app/perps/ohlcv/ZEC') {
      body = gumChartFixture(url);
    }
    if (zecAutoFixtureEnabled && url.origin === 'https://api.gum.ag') body = zecAutoFixture(url);
  }
  const reply = ['chrome-extension:', 'data:', 'about:', 'blob:'].includes(url.protocol)
    ? browser.call('Fetch.continueRequest', { requestId }, m.sessionId)
    : body !== null
    ? browser.call('Fetch.fulfillRequest', {
        requestId,
        responseCode: 200,
        responseHeaders: [
          { name: 'content-type', value: 'application/json' },
          { name: 'access-control-allow-origin', value: '*' },
        ],
        body: Buffer.from(body).toString('base64'),
      }, m.sessionId)
    : browser.call('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }, m.sessionId);
  reply.catch(() => {});
}


/* -------------------------------------------------------------------- launch -- */

const chromePath = process.env.CHROME || findChromeForTesting();
if (!chromePath || !fs.existsSync(chromePath)) {
  console.error(
    'e2e: no Chrome for Testing found. Install one with\n' +
      '  npx @puppeteer/browsers install chrome@stable\n' +
      'or set CHROME to a Chrome for Testing / Chromium 126+ binary. Branded Chrome cannot load\n' +
      'an unpacked extension from the command line, so it cannot be used here.',
  );
  process.exit(2);
}

let browser, isolation;
try {
  browser = await launch({
    chrome: chromePath,
    extension: EXT,
    noSandbox: process.env.E2E_NO_SANDBOX === '1',
    beforeLoad: async client => { isolation = await isolateTargets(client, { onEvent: handleBrowserEvent }); },
  });
} catch (err) {
  console.error(`e2e: could not launch ${chromePath}: ${err.message}`);
  process.exit(2);
}
console.log(`browser   ${browser.version}\nextension ${browser.extensionId}`);

let host;
try {
  host = await installHost({ profile: browser.profile, extensionId: browser.extensionId });
} catch (err) {
  console.error(`e2e: ${err.message}`);
  await browser.close();
  process.exit(2);
}
console.log(`soltui    ${host.kind} native host\n`);

const watchdog = setTimeout(async () => {
  console.error('e2e: global timeout');
  await browser.close().catch(() => {});
  process.exit(1);
}, testBackground ? 220_000 : 120_000);
watchdog.unref();

/* --------------------------------------------------------------- target helpers -- */

const origin = `chrome-extension://${browser.extensionId}`;

async function findTarget(pred) {
  return browser.waitFor(async () => (await browser.targets()).find(pred), 10_000);
}

async function openPage(file, existingTarget = null) {
  const url = `${origin}/${file}`;
  const { targetId } = existingTarget ?? await browser.call('Target.createTarget', { url });
  const sessionId = await browser.attach(targetId);
  await browser.call('Runtime.enable', {}, sessionId);
  await browser.call('Log.enable', {}, sessionId);
  // Chrome can attach to the initial blank document before navigation commits.
  const ready = await browser.waitFor(() => browser.evaluate(sessionId, `
    location.href === ${JSON.stringify(url)} && document.readyState !== 'loading' &&
    globalThis.chrome?.runtime?.id === ${JSON.stringify(browser.extensionId)} &&
    typeof globalThis.chrome.runtime.getURL === 'function'
  `).catch(() => false));
  assert(ready, `extension page did not become ready: ${file}`);
  return { targetId, sessionId, ev: (expr) => browser.evaluate(sessionId, expr) };
}

/** Send one allowlisted message to the real service worker from an extension page. */
function sender(page) {
  return async (type, args = {}) => {
    assertAllowedMessage(type);
    isolation.assertHealthy();
    if (type === 'tick') {
      const safety = await page.ev("chrome.storage.local.get(['config','runtime'])");
      assert(safety.config?.mode === 'dry-run' && safety.runtime?.armed === false, 'tick safety prerequisite failed');
    }
    return page.ev(`chrome.runtime.sendMessage(${JSON.stringify({ type, ...args })})`);
  };
}

let failed = false;
try {
  /* ----------------------------------------------------------- service worker -- */

  let sw;
  await check('service worker starts from the manifest entry point', async () => {
    const t = await findTarget((x) => x.type === 'service_worker' && x.url === `${origin}/src/bg/service-worker.js`);
    assert(t, 'no service_worker target for src/bg/service-worker.js');
    const sessionId = await browser.attach(t.targetId);
    await browser.call('Runtime.enable', {}, sessionId);
    // On Linux the target is listed before the worker's global scope exists, so an
    // immediate evaluate sees no `chrome`. Wait until the extension API is there.
    const ready = await browser.waitFor(() =>
      browser.evaluate(sessionId, `typeof chrome !== 'undefined' && typeof chrome.runtime?.id === 'string'`).catch(() => false),
    );
    assert(ready, 'worker never exposed chrome.runtime');
    // Intercept at the browser, below the extension's own code, so the audit
    // cannot be fooled by anything the worker does to `fetch`.
    await browser.call('Fetch.enable', { patterns: [{ urlPattern: '*' }] }, sessionId);
    sw = { sessionId, ev: (expr) => browser.evaluate(sessionId, expr) };
  });
  if (!sw) throw new Error('cannot continue without the service worker');
  await check('loaded worker version and source hashes match the reviewed checkout', async () => {
    const manifest = JSON.parse(fs.readFileSync(path.join(EXT, 'manifest.json'), 'utf8'));
    assert(await sw.ev('chrome.runtime.getManifest().version') === manifest.version, 'loaded extension version differs');
    const files = ['src/bg/service-worker.js', 'src/bg/paper-venue.js', 'src/core/engine.js',
      'src/core/commands.js', 'src/core/risk.js', 'src/core/pnl.js', 'src/core/csv.js',
      'src/ui/soltui-panel.js', 'src/ui/workspace-model.js', 'src/ui/signal-desk.js',
      'src/ui/desk-model.js', 'src/ui/signal-desk.css', 'src/perps/panel.html',
      'src/perps/panel.css', 'src/perps/panel.js', 'src/perps/chart-candles.js', 'src/perps/volty-status.js',
      'src/perps/strategies.js', 'src/perps/workbench.js', 'src/perps/replay.js',
      'src/perps/zec-comparison.js', 'src/perps/zec-study.js',
      'src/perps/zec-runner.js', 'src/perps/zec-auto-view.js', 'src/perps/hype-auto.js',
      'src/perps/portfolio-engine.js', 'src/perps/portfolio-core.js', 'src/perps/portfolio-runner.js',
      'src/perps/portfolio-signals.js', 'src/perps/portfolio-study.js', 'src/perps/portfolio-store.js',
      'src/perps/portfolio-sizing.js', 'src/perps/portfolio-ticket.js', 'src/perps/portfolio-factors.js',
      'src/perps/portfolio.html', 'src/perps/portfolio.css', 'src/perps/portfolio.js', 'src/ui/popup.html'];
    for (const file of files) {
      const loaded = await sw.ev(`fetch(chrome.runtime.getURL(${JSON.stringify(file)})).then(r => {if(!r.ok)throw new Error('source unavailable');return r.text()})`);
      const expected = createHash('sha256').update(fs.readFileSync(path.join(EXT, file))).digest('hex');
      assert(createHash('sha256').update(loaded).digest('hex') === expected, `loaded source differs: ${file}`);
    }
    console.log(`         loaded version ${manifest.version}; ${files.length} source hashes verified`);
  });


  // The popup page doubles as the place to import modules: dynamic import() is
  // not allowed inside a service worker, but it is inside an extension page.
  const popup = await openPage('src/ui/popup.html');
  const send = sender(popup);

  let installSafe = false;
  await check('installs disarmed, kill switch clear, mode equals DEFAULT_CONFIG.mode (dry-run)', async () => {
    const expected = await popup.ev(
      `import(chrome.runtime.getURL('src/storage/store.js')).then(m => m.DEFAULT_CONFIG.mode)`,
    );
    eq(expected, 'dry-run', 'DEFAULT_CONFIG.mode');
    // onInstalled writes the two keys asynchronously. Only absence can
    // wait. Any unsafe value, even in a partial snapshot, fails at once.
    const ready = await browser.waitFor(async () => {
      const stored = await sw.ev(`chrome.storage.local.get(['config','runtime'])`);
      if (Object.hasOwn(stored, 'config')) eq(stored.config?.mode, expected, 'installed mode');
      if (Object.hasOwn(stored, 'runtime')) {
        eq(stored.runtime?.armed, false, 'runtime.armed');
        eq(stored.runtime?.killSwitch, false, 'runtime.killSwitch');
      }
      return Object.hasOwn(stored, 'config') && Object.hasOwn(stored, 'runtime');
    });
    assert(ready, 'onInstalled did not finish writing config and runtime');
    installSafe = true;
  });
  if (!installSafe) throw new Error('installation safety prerequisite failed');

  await check('onInstalled logged an install event and scheduled the tick alarm', async () => {
    const installed = await browser.waitFor(async () => {
      const data = await send('data');
      assert(data.ok, 'data command failed');
      return data.events.find(e => e.type === 'installed');
    });
    assert(installed, 'onInstalled did not log the install event');
    const alarms = await sw.ev(`chrome.alarms.getAll()`);
    assert(alarms.some((a) => a.name === 'solmargintrader-tick'), `no tick alarm in ${JSON.stringify(alarms)}`);
    eq([installed.armed, installed.mode, installed.reason], [false, 'dry-run', 'install'], 'install event');
  });

  /* ------------------------------------------------------------------ popup UI -- */

  await check('popup loads and says dry-run / disarmed', async () => {
    const banner = await browser.waitFor(
      () => popup.ev(`document.getElementById('banner')?.textContent || ''`).then((t) => t || null),
    );
    assert(banner, 'banner never rendered');
    assert(/Disarmed/.test(banner), `unexpected banner: ${banner}`);
    eq(await popup.ev(`document.getElementById('mode').textContent`), 'dry-run', 'mode pill');
  });

  /* ------------------------------------------------------------ dashboard UI -- */

  const dash = await openPage('src/ui/dashboard.html');
  await check('dashboard loads with dry-run selected and the disclaimer shown', async () => {
    const mode = await browser.waitFor(() =>
      dash.ev(`document.querySelector('#configForm select[name=mode]')?.value`),
    );
    eq(mode, 'dry-run', 'dashboard mode select');
    assert(await dash.ev(`/not financial advice/i.test(document.body.innerText)`), 'disclaimer missing');
  });

  /* ------------------------------------------------- registry parity (real SW) -- */

  await check('worker routes only the shared command registry (unknown message rejected with the registry list)', async () => {
    const names = await popup.ev(
      `import(chrome.runtime.getURL('src/core/commands.js')).then(m => m.COMMAND_NAMES)`,
    );
    // Sent raw on purpose: this probes the worker's refusal, so it bypasses the
    // allowlist that guards every message that could act.
    const res = await popup.ev(`chrome.runtime.sendMessage({ type: 'e2eNoSuchCommand' })`);
    eq(res.ok, false, 'unknown message ok flag');
    eq(res.known, names, 'worker command list vs src/core/commands.js');
  });

  /* ------------------------------------------------------ dry-run plan and tick -- */

  await check('plan comes from the real registry, priced by the stubbed read, and places nothing', async () => {
    const before = requests.length;
    const res = await send('plan');
    assert(res.ok, `plan failed: ${res.error}`);
    eq(res.price, STUB_PRICE, 'plan price');
    assert(Array.isArray(res.intents) && res.intents.length > 0, 'plan produced no intents');
    assert(res.intents.every((i) => i.side && Number.isFinite(i.level)), 'malformed intent');
    const made = requests.slice(before);
    assert(made.length > 0, 'plan made no price request: the stub was never exercised');
  });

  await check('a tick while disarmed is skipped as not-armed and journals no order', async () => {
    const res = await send('tick');
    assert(res.ok, `tick failed: ${res.error}`);
    assert(res.skipped?.some((s) => s.reason === 'not-armed'), `expected not-armed, got ${JSON.stringify(res.skipped)}`);
    eq(res.placed ?? [], [], 'placed orders');
    const data = await send('data');
    eq(data.intents, [], 'intent journal');
  });

  await check('status still reports disarmed dry-run after the tick', async () => {
    const res = await send('status');
    assert(res.ok, 'status failed');
    assertDisarmed(res.runtime, 'after tick');
    eq(res.config.mode, 'dry-run', 'mode');
  });

  /* ------------------------------------------------------------- risk rails -- */

  await check('risk rails fail closed on missing, NaN or malformed state and limits', async () => {
    const out = await popup.ev(`(async () => {
      const { evaluate, admitBatch } = await import(chrome.runtime.getURL('src/core/risk.js'));
      const order = { notionalUsd: 12, slippageBps: 50 };
      const good = { openNotionalUsd: 0, openOrderCount: 0, realizedPnlUsdToday: 0, leverage: 1 };
      const intent = { notionalUsd: 12, side: 'buy', level: 70, intentKey: 'k' };
      return {
        control: evaluate({ order, state: good }).verdict,
        missing: evaluate({ order, state: {} }),
        undef: evaluate({ order, state: undefined }).verdict,
        nan: evaluate({ order, state: { ...good, openNotionalUsd: NaN } }).verdict,
        negative: evaluate({ order, state: { ...good, openOrderCount: -1 } }).verdict,
        killString: evaluate({ order, state: good, limits: { killSwitch: 'yes' } }),
        nanLimit: evaluate({ order: { notionalUsd: 1000, slippageBps: 50 }, state: good, limits: { maxNotionalPerOrderUsd: NaN } }),
        badOrder: evaluate({ order: { notionalUsd: NaN, slippageBps: 50 }, state: good }).verdict,
        batch: admitBatch({ intents: [intent], state: {}, slippageBps: 50 }),
      };
    })()`);
    eq(out.control, 'allow', 'control: a complete, in-limit state must be allowed (else the block checks prove nothing)');
    eq(out.missing.verdict, 'block', 'missing state');
    assert(out.missing.blockedBy.includes('unusable-state'), 'missing state not attributed to unusable-state');
    eq(out.undef, 'block', 'undefined state');
    eq(out.nan, 'block', 'NaN state field');
    eq(out.negative, 'block', 'negative order count');
    assert(out.killString.blockedBy.includes('kill-switch'), 'a non-boolean killSwitch must engage the kill switch');
    assert(out.nanLimit.blockedBy.includes('per-order-notional'), 'a NaN limit must fall back to the default, not disable the rail');
    eq(out.badOrder, 'block', 'NaN order notional');
    eq([out.batch.admitted.length, out.batch.rejected.length], [0, 1], 'batch with missing state');
  });

  /* --------------------------------------------------------- equity chart -- */

  // The vendored Lightweight Charts must load under the extension CSP and draw
  // in a real MV3 page; a node test cannot see either (no DOM, no CSP).
  await check('equity chart draws with the vendored Lightweight Charts under the extension CSP', async () => {
    const out = await dash.ev(`(async () => {
      const { renderEquityChart, disposeChart } = await import(chrome.runtime.getURL('src/ui/charts.js'));
      const el = document.createElement('div');
      el.style.width = '600px';
      document.body.append(el);
      const points = [
        { tsMs: Date.UTC(2026, 10, 1), equityUsd: 100 },
        { tsMs: Date.UTC(2026, 10, 2), equityUsd: 103.5 },
        { tsMs: Date.UTC(2026, 10, 3), equityUsd: 101.25 },
      ];
      const drawnBy = await renderEquityChart(el, points, { label: 'e2e equity', fallbackHtml: () => '<p>fallback</p>' });
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const res = {
        drawnBy,
        canvases: el.querySelectorAll('canvas').length,
        attribution: !!el.querySelector('a[href*="tradingview.com"]'),
        ariaLabel: el.getAttribute('aria-label'),
      };
      disposeChart(el);
      el.remove();
      return res;
    })()`);
    eq(out.drawnBy, 'lightweight-charts', 'chart renderer (fallback means the vendored library did not load)');
    assert(out.canvases > 0, 'no canvas drawn');
    assert(out.attribution, 'TradingView attribution link missing (licence requires it)');
    eq(out.ariaLabel, 'e2e equity', 'accessible label');
  });

  /* ------------------------------------------------------------------ secrets -- */

  await check('no secret material in the DOM, storage.sync or any command response', async () => {
    const stored = await send('setApiKey', { apiKey: CANARY });
    eq([stored.ok, stored.keyLength], [true, CANARY.length], 'setApiKey response');
    assert(!JSON.stringify(stored).includes(CANARY), 'setApiKey echoed the key');

    // Reload so every page re-renders after the secret exists.
    await popup.ev('location.reload()');
    await dash.ev('location.reload()');
    await browser.waitFor(() => popup.ev(`document.getElementById('banner')?.textContent`));
    await browser.waitFor(() => dash.ev(`document.querySelector('#configForm select[name=mode]')?.value`));

    const dom = async (p) =>
      p.ev(`document.documentElement.outerHTML + '\\n' +
        [...document.querySelectorAll('input,textarea,select')].map((e) => e.name + '=' + e.value).join('\\n')`);
    const surfaces = {
      popupDom: await dom(popup),
      dashboardDom: await dom(dash),
      sync: JSON.stringify(await sw.ev(`chrome.storage.sync.get(null)`)),
      local: JSON.stringify(await sw.ev(`chrome.storage.local.get(['config','runtime','limits','lastTick'])`)),
    };
    for (const cmd of ['status', 'getConfig', 'getLimits', 'data']) {
      surfaces[`response:${cmd}`] = JSON.stringify(await send(cmd));
    }
    for (const [where, text] of Object.entries(surfaces)) {
      assert(!text.includes(CANARY), `API key canary found in ${where}`);
      assert(!/-----BEGIN [A-Z ]*PRIVATE KEY/.test(text), `PEM private key marker in ${where}`);
      // A 64-byte Solana secret key is 86-88 base58 characters; pubkeys and mints are 32-44.
      assert(!/\b[1-9A-HJ-NP-Za-km-z]{85,90}\b/.test(text), `secret-key-shaped string in ${where}`);
    }
    eq(await sw.ev(`chrome.storage.sync.get(null)`), {}, 'chrome.storage.sync must stay empty');
    // The one allowed home for the key is chrome.storage.local under `secrets`.
    const secrets = await sw.ev(`chrome.storage.local.get('secrets')`);
    eq(secrets.secrets?.apiKey, CANARY, 'the key is stored locally, where the design says it lives');
    // The one-minute grid read must never pick up the synthetic canary.
    const cleared = await send('setApiKey', { apiKey: '' });
    eq([cleared.ok, cleared.stored, cleared.keyLength], [true, false, 0], 'return the fixture to keyless reads');
  });

  /* ------------------------------------------------------------ soltui bridge -- */

  const runCli = (args, env = host.env) =>
    new Promise((resolve) => {
      execFile(process.execPath, [path.join(EXT, 'tools', 'cli.js'), ...args, '--json', '--ephemeral'],
        { cwd: EXT, env, timeout: 60_000 },
        (err, stdout, stderr) => resolve({ code: err?.code ?? 0, stdout, stderr }));
    });
  const same = (a, b, msg) => assert(JSON.stringify(a) === JSON.stringify(b), `${msg}\n  extension: ${JSON.stringify(a).slice(0, 300)}\n  other:     ${JSON.stringify(b).slice(0, 300)}`);

  let listing;
  await check('soltuiCommands through the real extension returns the same envelope as the extension CLI', async () => {
    const res = await send('soltuiCommands');
    assert(res.ok, `message failed: ${res.error}`);
    assert(res.result.ok === true, `soltui list failed: ${JSON.stringify(res.result.error)}`);
    listing = res.result.result;
    assert(Array.isArray(listing) && listing.length > 0, 'soltui listed no commands');
    assert(listing.every((c) => c.name && 'read_only' in c && 'long_running' in c && 'requires_confirm' in c && Array.isArray(c.params)), 'list entry missing a contract field');
    const cli = await runCli(['soltuiCommands']);
    assert(cli.code === 0, `CLI failed: ${cli.stderr}`);
    same(res.result, JSON.parse(cli.stdout), 'extension and CLI list envelopes differ');
  });
  if (!listing) throw new Error('cannot continue without the soltui command list');

  await check('Both ZEC Perps routes show read-only Volty status and a paper-only strategy comparison', async () => {
    assertSoltuiCallAllowed('zec.volty.status', {}, listing);
    for (const side of ['long', 'short']) {
      const page = await openPage(`src/perps/panel.html#market=ZEC&side=${side}`);
      try {
        await browser.call('Page.enable', {}, page.sessionId);
        await browser.call('Page.addScriptToEvaluateOnNewDocument', {
          source: `globalThis.voltyClockOffset = 0; const realVoltyNow = Date.now; Date.now = () => realVoltyNow() + globalThis.voltyClockOffset;`,
        }, page.sessionId);
        fs.writeFileSync(path.join(host.env.SOLTUI_CONFIG_DIR, 'zec-volty', 'status.json'), JSON.stringify(voltyStatusFixture()));
        fs.writeFileSync(path.join(host.env.SOLTUI_CONFIG_DIR, 'zec-volty', 'learning-status.json'), JSON.stringify(voltyLearningFixture()), { mode: 0o600 });
        fs.writeFileSync(path.join(host.env.SOLTUI_CONFIG_DIR, 'zec-volty', 'performance.json'), JSON.stringify(voltyPerformanceFixture()), { mode: 0o600 });
        await browser.call('Page.reload', {}, page.sessionId);
        const rendered = await browser.waitFor(async () => {
          try {
            return await page.ev(`(() => {
              const section = document.getElementById('volty');
              if (globalThis.voltyClockOffset !== 0 || !section || section.hidden
                || section.querySelector('[data-volty-mark]').textContent !== '$548.00'
                || section.querySelector('[data-volty-gross]').textContent !== '+0.047516 USDC') return null;
              for (const details of section.querySelectorAll('details')) details.open = true;
              return { text: section.innerText, controls: section.querySelectorAll('button, input, select, form').length };
            })()`);
          } catch (error) {
            // Page.reload can return while Chrome is replacing the execution context.
            if (/Cannot find default execution context|Execution context was destroyed/.test(error.message)) return null;
            throw error;
          }
        });
        assert(rendered, `ZEC Volty observation did not render on the ${side} route`);
        for (const text of ['$560.00', '$541.00', 'Last signal Short · Skipped · prior order unresolved',
          'Waiting for collateral to settle', 'Close long · Filled · awaiting collateral settlement',
          '3 of 4 fresh ticks with an unresolved order', 'Last signal reset', 'Order outcomes require separate venue confirmation',
          'Open long · Confirmed fill', '0:e2e-fixture-transaction', 'client order 7654321',
          'Gross P&L', 'Net P&L', '-0.012115 USDC', 'Profitable trades', '3 of 8 (37.5%)',
          'Closed trades as of', 'Net includes fees and funding',
          'Tick learning · Online · 120 ticks', '1m · 30 trained · 45 pending', 'Brier 0.550 vs 0.660 baseline']) {
          assert(rendered.text.includes(text), `missing Volty evidence: ${text}`);
        }
        assert(rendered.text.indexOf('Gross P&L') < rendered.text.indexOf('GUM mark'), 'performance must precede market levels');
        eq(rendered.controls, 0, 'Volty verification section must be read-only');
        assert(await browser.waitFor(() => page.ev("!document.getElementById('study-copy').disabled")),
          'ZEC paper comparison ready');
        const comparison = await page.ev(`(() => {
          const get = id => document.getElementById(id);
          const change = (id, value) => {
            get(id).value = value;
            get(id).dispatchEvent(new Event('change'));
          };
          get('study-link').click();
          get('study-candidate').click();
          const sensitivity = get('study-body').textContent;
          const warning = get('study-caution').textContent;
          change('study-mode', 'stress');
          const stressBlocked = get('study-copy').disabled;
          change('study-leverage', '50');
          change('study-mode', 'maker');
          const blocked = get('study-copy').disabled;
          change('study-mode', 'taker');
          change('study-exits', '0.5/0.1');
          get('study-rows').querySelector('[value="zec-channel-15m"]').click();
          const draft = get('preset').value;
          get('study-copy').click();
          return { sensitivity, warning, stressBlocked, blocked, draft, count: get('study-rows').childElementCount, route: location.hash,
            caution: get('study-caution').textContent, action: get('auto').dataset.action,
            values: ['preset', 'step', 'direction', 'sizing', 'amount', 'leverage', 'tp', 'sl'].map(id => get(id).value) };
        })()`);
        assert(comparison.stressBlocked && comparison.sensitivity.includes('-1.68%')
          && comparison.sensitivity.includes('+14.33%') && comparison.warning.includes('delayed'),
        'hindsight case discloses delayed-fill risk and stress is comparison-only');
        assert(comparison.blocked && comparison.caution.includes('50×') && comparison.route.includes('side=' + side),
          'replay preserves route, warns at 50× and disables maker loading');
        eq(comparison.count, 5, 'five ZEC strategy variants');
        eq(comparison.draft, '', 'browsing replays must preserve the draft');
        same(comparison.values, ['zec-channel-15m', '900', '0', 'notional', '250', '50', '0.5', '0.1'], 'explicit taker settings copy');
        eq(comparison.action, 'start', 'settings copy must leave paper trading stopped');
        await browser.call('Emulation.setDeviceMetricsOverride', { width: 320, height: 690, deviceScaleFactor: 1, mobile: false }, page.sessionId);
        // Exercise the space taken by classic scrollbars even on macOS.
        await page.ev(`(() => {
          const style = document.createElement('style');
          style.id = 'e2e-volty-scrollbar';
          style.textContent = 'html { overflow-y: scroll } html::-webkit-scrollbar { width: 17px }';
          document.head.append(style);
        })()`);
        assert(await browser.waitFor(() => page.ev(`window.innerWidth === 320 && document.documentElement.clientWidth < window.innerWidth`)),
          '320px Volty viewport with a reserved scrollbar gutter');
        const layout = await page.ev(`(() => {
          const { clientWidth, scrollWidth } = document.documentElement;
          const amounts = ['[data-volty-net]', '[data-volty-gross]'].map(selector => {
            const card = document.querySelector(selector);
            const node = card.firstChild;
            const range = document.createRange();
            range.setStart(node, 0);
            range.setEnd(node, node.textContent.indexOf(' USDC'));
            const boxes = [...range.getClientRects()];
            const bounds = card.getBoundingClientRect();
            const sameLine = boxes.length > 0
              && Math.max(...boxes.map(box => box.top)) < Math.min(...boxes.map(box => box.bottom));
            return { digits: range.toString(), sameLine,
              contained: boxes.every(box => box.left >= bounds.left && box.right <= bounds.right) };
          });
          return { clientWidth, scrollWidth, amounts };
        })()`);
        assert(layout.scrollWidth <= layout.clientWidth, `GUM P&L causes horizontal overflow on the ${side} route: ${JSON.stringify(layout)}`);
        assert(layout.amounts.every(amount => amount.sameLine && amount.contained),
          `GUM P&L digits must stay together at 320px on the ${side} route: ${JSON.stringify(layout)}`);
        await page.ev(`document.getElementById('e2e-volty-scrollbar').remove()`);
        await browser.call('Emulation.clearDeviceMetricsOverride', {}, page.sessionId);
        if (side === 'short') {
          await page.ev('globalThis.voltyClockOffset = 21000');
          assert(await browser.waitFor(() => page.ev(`document.querySelector('[data-volty-mark]').textContent === '—' &&
            document.querySelector('[data-volty-status]').textContent.includes('Reconciling with GUM')`)),
          'the expired mark must disappear while the owner heartbeat remains fresh');
          await page.ev('globalThis.voltyClockOffset = 61000');
          assert(await browser.waitFor(() => page.ev(`document.querySelector('[data-volty-status]').textContent.includes('Status stale') &&
            document.querySelector('[data-volty-orders]').textContent.includes('0:e2e-fixture-transaction') &&
            document.querySelector('[data-volty-reconciliation]').textContent.includes('Historical signal reset') &&
            !document.querySelector('[data-volty-reconciliation]').textContent.includes('fresh ticks') &&
            !document.querySelector('[data-volty-performance-note]').hasAttribute('data-stale')`)),
          'stale owner status must keep historical receipts visible');
          await page.ev('globalThis.voltyClockOffset = 181000');
          assert(await browser.waitFor(() => page.ev(`document.querySelector('[data-volty-performance-note]').textContent.includes('Performance stale') &&
            document.querySelector('[data-volty-profitable]').textContent === '3 of 8 (37.5%)'`)),
          'expired performance must keep the last verified trade totals visibly stale');
        }
      } finally {
        await browser.call('Target.closeTarget', { targetId: page.targetId });
      }
    }
  });

  await check('ZEC Perps advances the forming candle on foreground refresh and labels stalled data', async () => {
    const page = await openPage('src/perps/panel.html#market=ZEC');
    try {
      assert(await browser.waitFor(() => page.ev("Boolean(document.getElementById('chart-status'))")), 'Perps panel did not load');
      await browser.call('Page.enable', {}, page.sessionId);
      await browser.call('Page.addScriptToEvaluateOnNewDocument', {
        source: `globalThis.chartClock = ${(chartFixtureStart + 62) * 1000}; Date.now = () => globalThis.chartClock;`,
      }, page.sessionId);
      chartFixtureEnabled = true;
      await browser.call('Page.reload', {}, page.sessionId);
      assert(await browser.waitFor(() => page.ev("document.getElementById('chart-status')?.textContent.includes('12:01 UTC')").catch(() => null)),
        'initial candle did not render using the fixture clock');
      await page.ev(`(() => {
        const step = document.getElementById('step');
        step.value = '300';
        step.dispatchEvent(new Event('change'));
      })()`);
      const chartStatus = () => page.ev("document.getElementById('chart-status').textContent");
      eq(await chartStatus(), 'Candles through 2026-11-19 12:01 UTC · Forming', 'opening minute');
      const before = await page.ev(`(() => {
        globalThis.initialChart = document.querySelector('#chart canvas').toDataURL();
        return document.getElementById('indicators').textContent;
      })()`);
      const resumeAt = seconds => page.ev(`(() => {
        chartClock = ${(chartFixtureStart + seconds) * 1000};
        document.dispatchEvent(new Event('visibilitychange'));
      })()`);
      await resumeAt(122);
      assert(await browser.waitFor(async () => (await chartStatus()).includes('12:02 UTC · Forming')), 'forming candle did not advance');
      assert(await browser.waitFor(() => page.ev("document.querySelector('#chart canvas').toDataURL() !== initialChart")), 'chart did not redraw');
      eq(await page.ev("document.getElementById('indicators').textContent"), before, 'indicators during a forming candle');

      await resumeAt(302);
      assert(await browser.waitFor(async () => (await chartStatus()).endsWith('12:05 UTC')), 'completed candle did not render');
      assert(await page.ev("document.getElementById('indicators').textContent") !== before, 'closed candle did not reach indicators');
      await resumeAt(482);
      assert(await browser.waitFor(async () => (await chartStatus()).endsWith('12:05 UTC · Stale')), 'stale candles were not labelled');
      eq(await page.ev("document.getElementById('chart-latest').disabled"), false, 'latest control for retained history');
    } finally {
      chartFixtureEnabled = false;
      await browser.call('Target.closeTarget', { targetId: page.targetId });
    }
  });

  // Keep control checks between alarms. Only the dedicated background tests
  // should wait for actual ticks in this network-isolated fixture.
  const waitForPortfolioSlot = async () => {
    const safe = await browser.waitFor(() => sw.ev(
      "chrome.alarms.get('perps-portfolio-paper-10x').then(a => a.scheduledTime - Date.now() > 5000)",
    ));
    assert(safe, 'portfolio timer did not advance');
  };

  await check('HYPE Auto opens from the HYPE panel and independently starts, pauses and restores a paper rule', async () => {
    const file = 'src/perps/portfolio.html#hype';
    assert(await popup.ev(`Array.from(document.links).some(a => a.href === '${origin}/${file}' && a.getClientRects().length)`),
      'HYPE Auto missing from popup');
    const panel = await openPage('src/perps/panel.html#market=HYPE&side=long');
    let page;
    const state = async (label, action) => {
      const ready = await browser.waitFor(() => page.ev(`(() => {
        const button = document.getElementById('hype-${action}');
        return document.getElementById('hype-status')?.textContent === '${label}' &&
          button?.getClientRects().length > 0 && !button.disabled &&
          document.getElementById('portfolio-status')?.textContent === 'Off';
      })()`));
      assert(ready, 'Expected independent HYPE ' + label + ' with ' + action + ' enabled and portfolio off');
    };
    const click = async action => {
      if (action !== 'pause') await waitForPortfolioSlot();
      await page.ev(`document.getElementById('hype-${action}').click()`);
    };
    const select = rule => page.ev(`(() => {
      const field = document.getElementById('hype-rule');
      field.value = '${rule}';
      field.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    try {
      assert(await browser.waitFor(() => panel.ev(`/HYPE Auto/.test(document.getElementById('portfolio-open')?.textContent)`)),
        'HYPE panel needs a named HYPE Auto launcher');
      await panel.ev("document.getElementById('portfolio-open').click()");
      const target = await findTarget(t => t.type === 'page' && t.url === origin + '/' + file);
      assert(target, 'HYPE panel did not open the HYPE Auto destination');
      page = await openPage(file, target);
      await state('Off', 'start');
      eq(await page.ev(`[
        document.getElementById('hype').getClientRects().length > 0,
        new Set(Array.from(document.getElementById('hype-rule').options, o => o.value)).size,
        document.getElementById('hype-rule').value, document.getElementById('profile-market').value,
        document.getElementById('detail-name').textContent.includes('HYPE')
      ]`), [true, 32, 'pullback-900-guard', 'HYPE', true], 'HYPE deep link and strategy selection');
      await click('start');
      await state('Running', 'pause');
      await select('volty-900-flip');
      await state('Off', 'start');
      await select('pullback-900-guard');
      await state('Running', 'pause');
      await click('pause');
      await state('Paused', 'resume');
      await browser.call('Target.closeTarget', { targetId: page.targetId });
      page = await openPage(file);
      await state('Paused', 'resume');
      await click('resume');
      await state('Running', 'pause');
      await click('pause');
      await state('Paused', 'resume');
      eq(await page.ev("document.querySelectorAll('#hype-trials tr').length"), 1, 'one durable independent HYPE trial');
      eq(await page.ev(`import(chrome.runtime.getURL('src/perps/portfolio-store.js')).then(async m => {
        const { trials, unavailable } = await m.readHypeStatus();
        return [await m.readPortfolio(), unavailable, trials.map(t => [t.running, t.bots.map(b => [b.symbol, b.rule])])];
      })`), [null, [], [[false, [['HYPE', 'pullback-900-guard']]]]], 'HYPE stays isolated from the 11-bot portfolio');
    } finally {
      if (page) await browser.call('Target.closeTarget', { targetId: page.targetId });
      await browser.call('Target.closeTarget', { targetId: panel.targetId });
    }
  });

  await check('Perps 10x portfolio sorts, filters, starts and restores its own paper state', async () => {
    eq(await sw.ev("chrome.alarms.get('perps-portfolio-paper-10x').then(a => a?.periodInMinutes)"), 0.5, 'portfolio clock');
    assert(await popup.ev("!!document.querySelector('a[href*=portfolio]')"), 'paper portfolio missing from popup');
    let page = await openPage('src/perps/portfolio.html');
    const state = async text => {
      assert(await browser.waitFor(() => page.ev(`document.getElementById('portfolio-status')?.textContent === '${text}'`)),
        'Missing portfolio state ' + text);
    };
    const click = async name => {
      if (name !== 'pause') await waitForPortfolioSlot();
      return page.ev(`document.getElementById('portfolio-${name}').click()`);
    };
    try {
      await state('Off');
      eq(await page.ev("document.querySelector('#profile-rows tr')?.dataset.rank"), '1', 'first ranked profile');
      eq(await page.ev("document.querySelectorAll('#sizing-rows tr').length"), 4, 'profile sizing comparisons');
      assert(await page.ev("document.getElementById('factors').textContent.includes('49/80')"), 'paired results missing');
      assert(await page.ev("!document.getElementById('ticket').open && document.getElementById('ticket-open').disabled"),
        'live draft must start closed and disarmed');
      eq(await page.ev(`(() => {
        const market = document.getElementById('profile-market');
        market.value = 'SOL';
        market.dispatchEvent(new Event('change'));
        return Array.from(document.querySelectorAll('#profile-rows tr')).map(r => r.textContent.includes('SOL'));
      })()`), [true,true,true,true,true], 'SOL filter');
      await click('start');
      await state('Running');
      eq(await page.ev("document.querySelectorAll('#bot-rows tr').length"), 11, 'Auto and ten paper comparisons');
      await click('pause');
      await state('Paused');
      await browser.call('Target.closeTarget', { targetId: page.targetId });
      page = await openPage('src/perps/portfolio.html');
      await state('Paused');
      await click('resume');
      await state('Running');
      await click('pause');
      await state('Paused');
      assert(await page.ev(`!document.getElementById('portfolio-export').disabled`), 'journal export disabled');
    } finally {
      await browser.call('Target.closeTarget', { targetId: page.targetId });
    }
  });

  await check('ZEC Auto starts a 10× paper channel, persists across panels, pauses and resumes', async () => {
    let page;
    const waitForState = async (state, control) => {
      const ready = await browser.waitFor(() => page.ev(`(() => {
        const button = document.getElementById('zec-auto-${control}');
        return document.getElementById('zec-auto-state')?.textContent === '${state}' &&
          button?.getClientRects().length > 0 && !button.disabled;
      })()`));
      if (!ready) throw new Error(`Expected ${state} with ${control} enabled. ${await page.ev("document.getElementById('zec-auto')?.innerText")}`);
    };
    const click = control => page.ev(`document.getElementById('zec-auto-${control}').click()`);
    const verifyActive = async () => {
      await waitForState('On · Watching', 'pause');
      const result = await page.ev(`(() => {
        const field = id => document.getElementById(id);
        const fields = ['preset','step','direction','sizing','amount','leverage','tp','sl',
          'slippageBps','networkUsd','additiveBps'].map(field);
        return {
          runId: field('auto').dataset.runId,
          values: fields.map(el => el.value),
          locked: fields.every(el => el.disabled) && field('zec-auto-preset').disabled &&
            field('zec-auto-start').disabled && field('open').disabled,
        };
      })()`);
      assert(result.locked && result.runId, 'active paper profile must lock edits and preserve its identity');
      eq(result.values, ['zec-channel-10m','600','0','notional','250','10','0','0','2','0.01','0'],
        'ZEC paper channel settings');
      return result.runId;
    };
    zecAutoFixtureEnabled = true;
    try {
      eq(await sw.ev("chrome.alarms.get('zec-paper-auto-10x').then(a => a?.periodInMinutes)"), 0.5, 'ZEC alarm period');
      page = await openPage('src/perps/panel.html#market=ZEC&side=long');
      await waitForState('Off', 'start');
      assert(await page.ev("!!document.getElementById('portfolio-open')"), 'portfolio link missing from panel');
      eq(await page.ev(`['lower','mark','upper'].map(id => document.getElementById('zec-auto-' + id).textContent)`),
        ['$99','$100','$101'], 'simulated closed channel and current mark');
      await click('start');
      const initial = await verifyActive();
      await browser.call('Target.closeTarget', { targetId: page.targetId });
      page = null;
      page = await openPage('src/perps/panel.html#market=ZEC&side=short');
      eq(await verifyActive(), initial, 'opposite side route must restore the original two-sided paper run');
      await click('pause');
      await waitForState('Paused', 'resume');
      await click('resume');
      assert(await verifyActive() !== initial, 'resume must rotate the run identity');
      await click('pause');
      await waitForState('Paused', 'resume');

      if (testBackground) {
        await click('resume');
        const runId = await verifyActive();
        await browser.call('Target.closeTarget', { targetId: page.targetId });
        page = null;
        // Observe from the popup, which has no paper poll loop. Only Chrome's
        // own alarms can process a breakout with the panel gone.
        const readLedger = () => popup.ev(`import(chrome.runtime.getURL('src/perps/workbench-store.js')).then(async m => {
          const db = await m.openWorkbenchStore();
          try {
            const { account: a } = await db.getAccount(m.paperMarketKey('GUM', 'ZEC'));
            return { last: a.lastPoint, heartbeat: a.autoHeartbeat, run: a.runId,
              direction: a.broker.position?.direction ?? 0, exits: a.exits, reason: a.recent.at(-1)?.reason };
          } finally { db.close(); }
        })`);
        let previous = await readLedger();
        eq(previous.direction, 0, 'background trial starts flat');
        for (const direction of [1, -1]) {
          zecFixtureMark = direction === 1 ? 102 : 98;
          const next = await browser.waitFor(async () => {
            const account = await readLedger();
            return account.direction === direction && account;
          }, 46_000, 1000);
          assert(next && next.last > previous.last && next.heartbeat > (previous.heartbeat ?? 0),
            'missing ZEC background fill or heartbeat');
          eq([next.run, next.exits], [runId, previous.exits + (direction === 1 ? 0 : 1)],
            'background run identity and settlement count');
          if (direction === -1) eq(next.reason, 'signal', 'opposite stop reverses once');
          previous = next;
        }
        console.log('         two background ZEC paper fills, one signal exit, both panels closed');
      }
    } finally {
      zecAutoFixtureEnabled = false;
      if (page) await browser.call('Target.closeTarget', { targetId: page.targetId });
    }
  });

  // A command that cannot change anything (read_only, no confirm, nothing required)
  // and whose answer is stable across two calls, so a comparison is not a race.
  let probe;
  const candidates = listing.filter((c) => c.read_only === true && c.requires_confirm !== true && c.long_running !== true
    && !(c.params ?? []).some((p) => p.required));
  const preferred = ['signals.get', 'roster.list', 'settings.get'];
  candidates.sort((a, b) => (preferred.includes(a.name) ? preferred.indexOf(a.name) : 99) - (preferred.includes(b.name) ? preferred.indexOf(b.name) : 99));
  for (const c of candidates.slice(0, 8)) {
    assertSoltuiCallAllowed(c.name, {}, listing);
    const a = await send('soltuiCall', { command: c.name, params: {} });
    const b = await send('soltuiCall', { command: c.name, params: {} });
    if (a.ok && JSON.stringify(a.result) === JSON.stringify(b.result)) { probe = c; break; }
  }

  await check('a read-only soltuiCall through the real extension returns the same envelope as the extension CLI', async () => {
    assert(probe, 'soltui lists no stable read-only command that needs no parameters');
    assertSoltuiCallAllowed(probe.name, {}, listing);
    const res = await send('soltuiCall', { command: probe.name, params: {} });
    assert(res.ok, `message failed: ${res.error}`);
    assert(res.result.command === probe.name, `envelope names ${res.result.command}`);
    const cli = await runCli(['soltuiCall', '--command', probe.name]);
    assert(cli.code === 0 || res.result.ok === false, `CLI failed: ${cli.stderr}`);
    same(res.result, JSON.parse(cli.stdout), `${probe.name} envelopes differ between the extension and its CLI`);
    console.log(`         compared ${probe.name}: ok=${res.result.ok}`);
  });

  if (host.cli) {
    await check('the real extension returns the same envelope as `soltui list` and `soltui call` (the soltui CLI)', async () => {
      const listed = await host.cli(['list']);
      same((await send('soltuiCommands')).result, JSON.parse(listed.stdout), 'extension vs `soltui list`');
      const called = await host.cli(['call', probe.name]);
      const res = await send('soltuiCall', { command: probe.name, params: {} });
      same(res.result, JSON.parse(called.stdout), `extension vs \`soltui call ${probe.name}\``);
      // Python preserves 25.0 while JavaScript serialises the same number as 25.
      // Compare JSON values; whitespace and numeric spelling are not wire semantics.
      eq(called.stdout.trim().split('\n').length, 1, 'CLI must emit one JSON envelope line');
      console.log(`         compared \`soltui call ${probe.name}\`: identical JSON values`);
    });
  }

  await check('an unknown soltui command is a clean refusal envelope, identical on the extension and its CLI', async () => {
    // Sent raw on purpose, like the unknown-message probe above: it is a name soltui
    // does not have, so it can only come back as unknown_command and runs nothing.
    const res = await popup.ev(`chrome.runtime.sendMessage({ type: 'soltuiCall', command: 'e2e.no_such_command', params: {} })`);
    assert(res.ok === true && res.result.ok === false, `unexpected: ${JSON.stringify(res)}`);
    eq(res.result.error.code, 'unknown_command', 'error code');
    const cli = await runCli(['soltuiCall', '--command', 'e2e.no_such_command']);
    same(res.result, JSON.parse(cli.stdout), 'unknown-command envelopes differ');
  });

  await check('the dashboard SolTUI panel lists the registry commands, renders the result with textContent, and gates confirm', async () => {
    const options = await browser.waitFor(() =>
      dash.ev(`[...document.querySelectorAll('#soltuiCommand option')].map((o) => o.value)`).then((v) => (v.length ? v : null)));
    assert(options, 'the panel never listed commands');
    eq(options, listing.map((c) => c.name), 'panel options vs soltuiCommands');
    // Run the read-only probe from the form and compare with the envelope.
    await dash.ev(`(() => { const s = document.querySelector('#soltuiCommand'); s.value = ${JSON.stringify(probe.name)}; s.dispatchEvent(new Event('change')); })()`);
    await dash.ev(`document.querySelector('#soltuiForm').requestSubmit()`);
    const shown = await browser.waitFor(() =>
      dash.ev(`document.querySelector('#soltuiResult').textContent`).then((t) => (t && t !== 'Running…' ? t : null)));
    assert(shown, 'the panel showed no result');
    const expected = (await send('soltuiCall', { command: probe.name, params: {} })).result;
    eq(JSON.parse(shown), expected, 'panel result vs envelope');
    assert(await dash.ev(`document.querySelector('#soltuiResult').children.length === 0`), 'result must be text, not markup');
    // A requires_confirm command: Run is disabled until the box is ticked (never clicked here).
    const gated = listing.find((c) => c.requires_confirm === true);
    if (gated) {
      await dash.ev(`(() => { const s = document.querySelector('#soltuiCommand'); s.value = ${JSON.stringify(gated.name)}; s.dispatchEvent(new Event('change')); })()`);
      eq(await dash.ev(`document.querySelector('#soltuiForm button[type=submit]').disabled`), true, 'Run disabled before confirm');
    }
  });

  await check('dashboard workspaces expose the registry, filter tools and render sortable exportable results', async () => {
    await dash.ev(`location.hash = '#soltui/research'`);
    const workspace = await browser.waitFor(() => dash.ev(`document.querySelector('#soltuiWorkspace').value`).then((v) => v === 'research' ? v : null));
    assert(workspace, 'Research navigation did not select its workspace');
    const spec = listing.find((c) => c.name === 'strategies.list') ?? probe;
    assertSoltuiCallAllowed(spec.name, {}, listing);
    await dash.ev(`(() => { const s = document.querySelector('#soltuiCommand'); s.value = ${JSON.stringify(spec.name)}; s.dispatchEvent(new Event('change')); document.querySelector('#soltuiForm').requestSubmit(); })()`);
    const response = await browser.waitFor(() => dash.ev(`document.querySelector('#soltuiResult').textContent`).then((t) => {
      try { return JSON.parse(t).command === spec.name ? JSON.parse(t) : null; } catch { return null; }
    }));
    assert(response?.ok, 'read-only result did not render');
    if (spec.name === 'strategies.list') {
      assert(await dash.ev(`document.querySelectorAll('#soltuiTables tbody tr').length > 0`), 'structured rows missing');
      assert(await dash.ev(`[...document.querySelectorAll('#soltuiTables button')].some((b) => b.textContent === 'Export CSV')`), 'CSV export missing');
      await dash.ev(`document.querySelector('#soltuiTables th button').click()`);
      assert(await dash.ev(`document.querySelector('#soltuiTables th').getAttribute('aria-sort') === 'ascending'`), 'column sort did not apply');
      await dash.ev(`(() => { const f = document.querySelector('#soltuiTables input'); f.value = 'no-match-9bd53a'; f.dispatchEvent(new Event('input')); })()`);
      eq(await dash.ev(`document.querySelectorAll('#soltuiTables tbody tr').length`), 0, 'filter rows');
    }
    await dash.ev(`(() => { const f = document.querySelector('#soltuiSearch'); f.value = 'no-match-9bd53a'; f.dispatchEvent(new Event('input')); })()`);
    eq(await dash.ev(`document.querySelectorAll('#soltuiTools button').length`), 0, 'filter tools');
    await dash.ev(`(() => { const f = document.querySelector('#soltuiSearch'); f.value = ''; f.dispatchEvent(new Event('input')); location.hash = '#soltui/signal'; })()`);
    assert(await browser.waitFor(() => dash.ev(`!document.querySelector('#soltuiLive').hidden`)), 'Signal live view missing');
    const falseCommand = listing.find((c) => c.params.some((p) => p.type === 'bool' && p.name !== 'confirm'));
    if (falseCommand) {
      await dash.ev(`(() => { const s = document.querySelector('#soltuiCommand'); s.value = ${JSON.stringify(falseCommand.name)}; s.dispatchEvent(new Event('change')); })()`);
      assert(await dash.ev(`[...document.querySelectorAll('#soltuiForm select option')].some((o) => o.value === 'false')`), 'false boolean value is not available');
    }
    // Inspect forms only: no write or live-money tool is run by this check.
  });

  await check('dashboard order handoff, confirmation, explicit clear and editor regression scenarios (mock writes)', async () => {
    await verifyDashboardWorkflows(dash, browser);
  });

  await check('Signal Desk source identity, workflows, pinned paper setup, search, archive policy and responsive layout (memory-only native fixture)', async () => {
    await verifySignalDesk(dash, browser);
  });

  await check('Paper monitor filters both venues, gates Auto and pending trades, and handles stale positions and outages (memory-only native fixture)', async () => {
    await verifyPaperMonitor(browser, isolation);
  });

  await check('the 1-minute soltui build probe alarm is scheduled', async () => {
    const alarms = await sw.ev(`chrome.alarms.getAll()`);
    const build = alarms.find((a) => a.name === 'solmargintrader-soltui-build');
    assert(build, `no build alarm in ${JSON.stringify(alarms)}`);
    eq(build.periodInMinutes, 1, 'build alarm period');
  });

  await check('with the native host missing, the extension returns a clean failed envelope, not an exception', async () => {
    // Close the dashboard lease first; a retained live host can outlast its manifest.
    await send('soltuiSession', { session: await dash.ev(`document.querySelector('#soltui').dataset.session`), active: false });
    await browser.call('Target.closeTarget', { targetId: dash.targetId });
    host.remove();
    try {
      const res = await send('soltuiCommands');
      assert(res.ok === true, `message failed: ${res.error}`);
      eq(res.result.ok, false, 'envelope ok');
      eq(res.result.error.code, 'failed', 'error code');
      assert(/not available|could not be started/.test(res.result.error.message), `unhelpful message: ${res.result.error.message}`);
      assert(/native_host_install/.test(res.result.error.message), 'message does not say how to install the host');
    } finally {
      host.restore();
    }
    const back = await send('soltuiCommands');
    assert(back.result.ok === true, 'host did not come back after the manifest was restored');
  });

  /* ------------------------------------------------------------ network audit -- */

  await check('network: only keyless reads and blocked chart embeds were attempted; no order endpoint was touched', async () => {
    assert(requests.length > 0, 'no requests observed: the interception never ran');
    const bad = requests.filter((r) => {
      if (r.method === 'GET') return !MARKET_GETS.some((ok) => ok(r.url));
      if (r.method === 'POST' && RPC_ORIGINS.some((o) => r.url === o || r.url === `${o}/`)) {
        return !(r.rpcMethods?.length && r.rpcMethods.every((name) => READ_RPC.test(name)));
      }
      return true;
    });
    eq(bad, [], 'unexpected requests');
  });

  await check('still disarmed at the end of the run', async () => {
    const res = await send('status');
    assertDisarmed(res.runtime, 'end of run');
    eq(res.runtime.killSwitch, false, 'kill switch');
  });

  await check('no uncaught exceptions in the worker or either page', async () => {
    eq(pageErrors, [], 'uncaught exceptions');
  });
} finally {
  clearTimeout(watchdog);
  await browser.close();
}

const passed = results.filter((r) => r.ok).length;
console.log(`\n${passed}/${results.length} checks passed`);
failed = passed !== results.length;
process.exit(failed ? 1 : 0);
