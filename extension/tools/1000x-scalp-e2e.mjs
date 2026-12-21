#!/usr/bin/env node
/**
 * Real-browser gate for the 1s scalp window and its take-profit / stop-loss guard.
 *
 * Loads the unpacked extension into Chrome for Testing and serves a local
 * stand-in for https://jup.ag/1000x whose positions table copies the markup of
 * the public bundle. Oracle quotes come from a loopback WebSocket that the test
 * steers. It proves, in a real browser: the window opens from the overlay, reads
 * the listed position, arms only on a trusted click, alerts without pressing in
 * alert mode, presses the row's own Close exactly once in close mode (after the
 * minimum-hold lock clears), never presses "Close all", and reports an armed
 * guard as unprotected when the price goes stale. For entries it proves that
 * one trusted press of Long or Short is enough (no unlock, no second press),
 * also while the page keeps its own side buttons disabled for want of an
 * amount, that a scripted press does nothing, and that a press sets the page's
 * own size, presses its side button once and arms the levels from the new
 * position's real entry.
 *
 * It never visits the real site, connects no wallet and can place no order.
 * --full also waits out the 78 second warm-up and checks the call and the cone.
 * Exit: 0 pass, 1 failed check, 2 no usable browser.
 */
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import { createHash } from 'node:crypto';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const option = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const EXT = path.resolve(option('--extension', path.resolve(here, '..')));
const FULL = args.includes('--full');
const OUT = option('--evidence', null);
if (OUT) fs.mkdirSync(OUT, { recursive: true });
const { launch, findChromeForTesting, sleep } = await import(pathToFileURL(path.join(EXT, 'e2e/lib/cdp.mjs')));
const CATALOG = 'https://yolo-api.jup.ag/markets';
// The public open-positions list the Crowd watch reads (src/1000x/crowd.js): a stand-in with 7 longs and 3 shorts on top.
const POSITIONS = 'https://yolo-api.jup.ag/positions';
// The trade the $5 check opens on the stand-in, as Jupiter's lists would show it: open, then closed in the history.
const TEST_WALLET = 'EMTK62aecgScjEuZqbqeGquk8cBoQF9Z4DnxQZxn8myV';
const WALLET_HISTORY = `https://yolo-api.jup.ag/history/${TEST_WALLET}/positions?limit=25`;
const mine = { openedAt: null, closed: false };
const minePosition = () => ({ address: 'mine', owner: TEST_WALLET, positionId: 'e2e-1', market: 'SOL', side: 'long', leverage: 500, margin: '5000000', notional: '2500000000',
  entryPrice: '100010000000000', openedAt: String(mine.openedAt), markPrice: '100010000000000', unrealizedPnl: '0', liquidatable: false });
const historyPayload = () => mine.closed ? [{ positionId: 'e2e-1', market: 'SOL', side: 'long', margin: '5000000', leverage: 500, entryPrice: '100010000000000', openedAt: String(mine.openedAt),
  exitPrice: '100030000000000', closedAt: String(Math.floor(Date.now() / 1000)), closeReason: 'close', realizedPnl: '1520000', paid: '6520000' }] : [];
const positionsPayload = () => {
  const row = (side, leverage, upnl, i) => ({ address: `p${i}`, owner: `o${i}`, positionId: String(i), market: 'SOL', side, leverage, margin: '10000000', notional: String(10_000_000 * leverage),
    entryPrice: '100000000000000', openedAt: String(Math.floor(Date.now() / 1000) - 60), markPrice: '100000000000000', unrealizedPnl: String(upnl * 1e6), liquidatable: false });
  const rows = [...Array.from({ length: 7 }, (_, i) => row('long', i < 4 ? 1000 : 500, 20 - i, i)), ...Array.from({ length: 3 }, (_, i) => row('short', 1000, 10 - i, 10 + i)), row('short', 1000, -5, 20)];
  if (mine.openedAt && !mine.closed) rows.push(minePosition());
  return { updatedAt: String(Math.floor(Date.now() / 1000)), markets: [{ market: 'SOL', positions: rows.length, longNotional: '70000000000', shortNotional: '40000000000' }], positions: rows };
};
const HISTORY = 'https://perps-api.jup.ag/v1/pyth/fixed_rate%40200ms/history';
const STREAM = 'wss://perps-api.jup.ag/v1/pyth/stream';
const PORTAL = 'https://jup.ag/1000x?market=SOL&mode=classic';
const manifest = JSON.parse(fs.readFileSync(path.join(EXT, 'manifest.json'), 'utf8'));
const checks = [];
const assert = (value, message) => { if (!value) throw new Error(message); };
async function check(name, fn) {
  try { const detail = await fn(); checks.push({ name, ok: true, detail }); console.log(`ok - ${name}`); }
  catch (error) { checks.push({ name, ok: false, error: error.message }); console.log(`FAIL - ${name}: ${error.message}`); }
}

/** The positions table and order form as the public bundle renders them; buttons count their own clicks. */
const portalHtml = `<!doctype html><html><head><meta charset="utf-8"><title>1000x fixture</title><style>body{margin:0;background:#080c14;color:#fff;font:14px system-ui}table{margin:20px;border-collapse:collapse}td,th{padding:8px 12px;border-bottom:1px solid #333}form{margin:90px 20px 0;display:flex;gap:8px;align-items:center}</style></head><body>
<nav aria-label="Trading mode"><a id="mode" aria-current="page">Classic</a><a>Double or Nothing</a></nav>
<form aria-label="Degen market order" onsubmit="return false">
  <label for="degen-amount">You're paying</label>
  <button type="button" id="quick-25">25%</button><button type="button" id="quick-half">Half</button><button type="button" id="quick-max">Max</button>
  <button type="button" aria-label="Available balance: 15.80352 JupUSD" title="Available balance: 15.80352 JupUSD"><span>15.80352</span></button>
  <input id="degen-amount" name="amount" placeholder="0.00" aria-label="Collateral amount"><span id="degen-amount-hint"></span>
  <button type="button" class="lev" aria-pressed="false">500×</button><button type="button" class="lev" aria-pressed="true">1,000×</button>
  <button type="button" data-side="long" disabled>Long</button><button type="button" data-side="short" disabled>Short</button>
</form>
<button id="close-all" type="button" onclick="window.__clicks.all++">Close all</button>
<button id="positions-tab" type="button">Positions (1)</button>
<table><thead><tr><th>Position</th><th>Value / PnL</th><th>Entry / Mark price</th><th>Bust price</th><th>Size</th><th>Collateral</th><th>Held</th><th>Status</th></tr></thead><tbody id="rows"></tbody></table>
<script>
window.__clicks = { close: 0, all: 0, share: 0, long: 0, short: 0, quick: [], amounts: [], leverage: [] };
// Like the real page (2026-11-30): with no position open there is no table, only "Your Degen positions will appear
// here", and the tab counts the rows. The row body is kept in a hidden holder meanwhile, so #rows stays addressable.
{
  const listTable = document.querySelector('table'), rowsBody = document.getElementById('rows'), tab = document.getElementById('positions-tab');
  const holder = Object.assign(document.createElement('div'), { hidden: true });
  const emptyNote = Object.assign(document.createElement('p'), { id: 'no-positions', textContent: 'Your Degen positions will appear here' });
  const syncList = () => {
    const count = rowsBody.querySelectorAll('tr').length;
    tab.textContent = 'Positions (' + count + ')';
    if (count && !listTable.isConnected) { listTable.append(rowsBody); emptyNote.replaceWith(listTable); holder.remove(); }
    else if (!count && listTable.isConnected) { listTable.replaceWith(emptyNote); document.body.append(holder); holder.append(rowsBody); }
  };
  new MutationObserver(syncList).observe(rowsBody, { childList: true });
  syncList();
}
const pressedLeverage = () => document.querySelector('.lev[aria-pressed="true"]').textContent;
for (const preset of document.querySelectorAll('.lev')) preset.addEventListener('click', () => {
  window.__clicks.leverage.push(preset.textContent);
  setTimeout(() => { for (const other of document.querySelectorAll('.lev')) other.setAttribute('aria-pressed', String(other === preset)); }, 40);
});
const rowHtml = (side, entry, bust) => '<tr><td><button type="button" data-row-action aria-label="Focus SOL position on chart"><span><strong>SOL<span> #1</span></strong><span class="text-success">' + pressedLeverage() + ' ' + side + '</span> <span>Classic</span></span></button></td>'
    + '<td><span>$10.00</span><span>+$0.00</span></td><td>' + entry + ' / <span>' + entry + '</span></td><td>' + bust + '</td><td>$10,000.00</td><td><span>$10.00</span><span>JupUSD</span></td><td>12s</td>'
    + '<td><div><button type="button" class="share" onclick="window.__clicks.share++"></button><button type="button" class="row-close"></button></div></td></tr>';
const wire = (label, disabled) => {
  const button = document.querySelector('#rows .row-close');
  button.textContent = label; button.disabled = disabled;
  button.addEventListener('click', () => { window.__clicks.close++; button.textContent = 'Closing…'; button.disabled = true; setTimeout(() => { document.getElementById('rows').innerHTML = ''; }, 1200); });
};
window.__addRow = (label = 'Close in 3s', disabled = true) => { document.getElementById('rows').innerHTML = rowHtml('Long', '$100.0000', '$99.9020'); wire(label, disabled); };
window.__unlock = () => { const button = document.querySelector('#rows .row-close'); if (!button) return; button.textContent = 'Close'; button.disabled = false; };
// The order form: quick sizes fill the amount a moment later, and a side press lists the position after an "opening" row.
const amount = document.getElementById('degen-amount'), hint = document.getElementById('degen-amount-hint');
// The line under the amount is drawn from the page's own state, as on the real page.
// As on the real page, Long and Short are disabled until an amount is in the field.
const sides = () => { for (const side of document.querySelectorAll('[data-side]')) side.disabled = !(Number(amount.value) > 0); };
amount.addEventListener('input', () => { hint.textContent = amount.value ? '≈ $' + amount.value : ''; sides(); });
for (const [id, value] of [['quick-25', '3.95088'], ['quick-half', '7.90176'], ['quick-max', '15.80352']]) {
  document.getElementById(id).addEventListener('click', () => { window.__clicks.quick.push(id); setTimeout(() => { amount.value = value; hint.textContent = '≈ $' + value; sides(); }, 40); });
}
// window.__multi: each press is its own row, entered at window.__px (the price of the press), and a Close removes only its
// own row, so a hand position and Auto's can be open at once.
const wireRow = (row, label, disabled) => {
  const button = row.querySelector('.row-close');
  button.textContent = label; button.disabled = disabled;
  button.addEventListener('click', () => { window.__clicks.close++; button.textContent = 'Closing…'; button.disabled = true; setTimeout(() => row.remove(), 1200); });
};
const pressMulti = side => {
  const entry = Number(window.__px ?? 100.01), opening = document.createElement('tr');
  opening.setAttribute('aria-busy', 'true');
  opening.innerHTML = '<td>SOL opening</td><td></td><td>Pending / $' + entry.toFixed(2) + '</td><td></td><td></td><td></td><td></td><td><button type="button" disabled>Opening</button></td>';
  document.getElementById('rows').append(opening);
  setTimeout(() => {
    const holder = document.createElement('tbody');
    holder.innerHTML = rowHtml(side === 'long' ? 'Long' : 'Short', '$' + entry.toFixed(4), '$' + (entry * (side === 'long' ? 1 - 0.00098 : 1 + 0.00098)).toFixed(4));
    const row = holder.firstElementChild;
    opening.replaceWith(row); wireRow(row, 'Close in 2s', true);
    setTimeout(() => { const close = row.querySelector('.row-close'); close.textContent = 'Close'; close.disabled = false; }, 1500);
  }, 800);
};
for (const button of document.querySelectorAll('[data-side]')) button.addEventListener('click', () => {
  const side = button.dataset.side;
  window.__clicks[side]++; window.__clicks.amounts.push(amount.value);
  if (window.__multi) { pressMulti(side); return; }
  document.getElementById('rows').innerHTML = '<tr aria-busy="true"><td>SOL opening</td><td></td><td>Pending / $100.01</td><td></td><td></td><td></td><td></td><td><button type="button" disabled>Opening</button></td></tr>';
  setTimeout(() => {
    document.getElementById('rows').innerHTML = rowHtml(side === 'long' ? 'Long' : 'Short', '$100.0100', side === 'long' ? '$99.9120' : '$100.1080');
    wire('Close in 2s', true);
    setTimeout(window.__unlock, 1500);
  }, 800);
});
window.__addRow();
</script></body></html>`;

async function oracleFixture() {
  const sockets = new Set(), state = { quotes: true, price: 100, subscriptions: [] };
  const frame = text => { const data = Buffer.from(text); if (data.length < 126) return Buffer.concat([Buffer.from([0x81, data.length]), data]); const head = Buffer.alloc(4); head[0] = 0x81; head[1] = 126; head.writeUInt16BE(data.length, 2); return Buffer.concat([head, data]); };
  const server = http.createServer((request, response) => { response.writeHead(404); response.end(); });
  server.on('upgrade', (request, socket) => {
    const accept = createHash('sha1').update(request.headers['sec-websocket-key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest('base64');
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
    sockets.add(socket);
    let buffer = Buffer.alloc(0), feedId;
    const timer = setInterval(() => {
      if (!state.quotes || !feedId || socket.destroyed) return;
      const now = Date.now() - 25;
      // A small wobble keeps the bars from being flat without reaching any test level.
      const price = state.price + Math.sin(now / 900) * 0.004;
      socket.write(frame(JSON.stringify({ type: 'streamUpdated', subscriptionId: 1, parsed: { priceFeeds: [{ priceFeedId: feedId, price: String(Math.round(price * 1e8)), exponent: -8, feedUpdateTimestamp: now * 1000 }] } })));
    }, 200);
    socket.on('data', chunk => {
      buffer = Buffer.concat([buffer, chunk]);
      while (buffer.length >= 2) {
        const opcode = buffer[0] & 15; let length = buffer[1] & 127, offset = 2;
        if (length === 126) { if (buffer.length < 4) return; length = buffer.readUInt16BE(2); offset = 4; }
        if (length === 127 || !(buffer[1] & 128)) { socket.destroy(); return; }
        if (buffer.length < offset + 4 + length) return;
        const mask = buffer.subarray(offset, offset + 4); offset += 4;
        const body = Buffer.from(buffer.subarray(offset, offset + length));
        for (let i = 0; i < length; i++) body[i] ^= mask[i % 4];
        buffer = buffer.subarray(offset + length);
        if (opcode === 8) { socket.end(Buffer.from([0x88, 0])); return; }
        if (opcode === 1) try { const payload = JSON.parse(body); state.subscriptions.push(payload); feedId = payload.priceFeedIds?.[0]; } catch { socket.destroy(); }
      }
    });
    socket.once('close', () => { clearInterval(timer); sockets.delete(socket); });
    socket.on('error', () => {});
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const history = url => {
    const u = new URL(url), step = Number(u.searchParams.get('resolution')) * 60, first = Number(u.searchParams.get('from'));
    const current = Math.floor(Date.now() / 1000 / step) * step;
    const t = Array.from({ length: Math.floor((current - first) / step) + 1 }, (_, i) => first + i * step);
    return { s: 'ok', t, o: t.map(() => 100), h: t.map(() => 100.01), l: t.map(() => 99.99), c: t.map(() => 100) };
  };
  return { state, history, url: `ws://127.0.0.1:${server.address().port}/oracle`,
    catalog: { markets: [{ symbol: 'SOL', address: 'Ew8sRjpuBttpmhSUeaAn4dLAegWnz55AuafVcGuojCPS', feedId: 6, closed: false },
      { symbol: 'BTC', address: 'Ew8sRjpuBttpmhSUeaAn4dLAegWnz55AuafVcGuojCPS', feedId: 1, closed: false },
      { symbol: 'ZEC', address: 'Ew8sRjpuBttpmhSUeaAn4dLAegWnz55AuafVcGuojCPS', feedId: 66, closed: false }] },
    close: async () => { for (const socket of sockets) socket.destroy(); await new Promise(resolve => server.close(resolve)); } };
}

/**
 * A Perps beta market as the live order form (read 2026-11-28) and the page's own code render it: side radios,
 * Market and Limit tabs, a balance button, HALF and MAX, a labelled amount input, a leverage slider with presets
 * and a submit button; a position row of eight cells with a "Quick close" button; and the close question.
 */
const perpsHtml = `<!doctype html><html><head><meta charset="utf-8"><title>Perps fixture</title><style>body{margin:0;background:#080c14;color:#fff;font:14px system-ui}.perps-position-table-row{display:grid;grid-template-columns:repeat(8,1fr);gap:8px;padding:8px 12px}#form{margin:20px;display:flex;flex-wrap:wrap;gap:8px;max-width:520px}[role=dialog]{position:fixed;top:120px;left:120px;padding:20px;background:#223;border:1px solid #889}</style></head><body>
<div><button role="tab" aria-selected="true" id="positions-tab">Positions</button><button role="tab" aria-selected="false">Open Orders</button><button type="button" id="close-all">Close All</button></div>
<div id="list"><p id="empty">No positions</p></div>
<div id="form">
  <button type="button" role="radio" aria-label="Long" data-checked="">Long/Buy</button><input type="radio" value="long" hidden>
  <button type="button" role="radio" aria-label="Short">Short/Sell</button><input type="radio" value="short" hidden>
  <button type="button" role="tab" aria-selected="true">Market</button><button type="button" role="tab" aria-selected="false">Limit</button>
  <button type="button" id="balance">40 USDC</button><button type="button" id="half">HALF</button><button type="button" id="max">MAX</button>
  <input type="text" aria-label="Collateral amount" inputmode="decimal" placeholder="0.00" id="amount">
  <input type="range" aria-label="Leverage" min="1.1" max="50" step="0.1" value="10" id="leverage">
  <button type="button" aria-label="Set leverage to 10x" class="preset">10x</button><button type="button" aria-label="Set leverage to 25x" class="preset">25x</button><button type="button" aria-label="Set leverage to 50x" class="preset">50x</button>
  <button type="button" id="submit" disabled>Long/Buy</button>
</div>
<script>
window.__perps = { submit: 0, quick: 0, confirm: 0, dismiss: 0, all: 0, typed: 0, side: null, leverage: null, amount: null };
const $ = id => document.getElementById(id), amount = $('amount'), submit = $('submit'), lever = $('leverage');
const radios = [...document.querySelectorAll('[role=radio]')];
for (const radio of radios) radio.addEventListener('click', () => setTimeout(() => {
  for (const other of radios) other.toggleAttribute('data-checked', other === radio);
  submit.textContent = radio.getAttribute('aria-label') === 'Long' ? 'Long/Buy' : 'Short/Sell';
}, 40));
for (const preset of document.querySelectorAll('.preset')) preset.addEventListener('click', () => setTimeout(() => { lever.value = preset.textContent.replace('x', ''); }, 40));
$('half').addEventListener('click', () => setTimeout(() => { amount.value = '20.0000'; submit.disabled = false; }, 40));
$('max').addEventListener('click', () => setTimeout(() => { amount.value = '39.9200'; submit.disabled = false; }, 40));
amount.addEventListener('input', () => { window.__perps.typed += 1; });
$('close-all').addEventListener('click', () => { window.__perps.all += 1; });
submit.addEventListener('click', () => {
  const side = radios.find(radio => radio.hasAttribute('data-checked')).getAttribute('aria-label');
  Object.assign(window.__perps, { submit: window.__perps.submit + 1, side, leverage: lever.value, amount: amount.value });
  submit.disabled = true;
  setTimeout(() => {
    $('empty').remove();
    const row = document.createElement('div');
    row.className = 'grid perps-position-table-row h-[62px]';
    row.innerHTML = '<div><button type="button">ZEC</button><span>' + side + ' ' + lever.value + 'x</span></div><div><span>$20.10</span><span>(+$0.10)</span></div>'
      + '<div><span>$100.0100<span>/</span></span><span>$100.0200</span></div><div><span>' + (side === 'Long' ? '$97.10' : '$102.90') + '</span></div>'
      + '<div><span>$500.00</span><span>5 ZEC</span></div><div><span>$20.00</span></div><div><span>-- / --</span></div>'
      + '<div><button type="button" aria-label="Share ZEC">s</button><button type="button" aria-label="Quick close ZEC">x</button><button type="button">Close</button></div>';
    row.querySelector('[aria-label="Quick close ZEC"]').addEventListener('click', () => {
      window.__perps.quick += 1;
      setTimeout(() => {
        const dialog = document.createElement('div');
        dialog.setAttribute('role', 'dialog');
        dialog.innerHTML = '<h2>Close Entire Position?</h2><p>This will send an order to close your ZEC position.</p><button type="button">Confirm</button><button type="button">Dismiss</button>';
        const [confirm, dismiss] = dialog.querySelectorAll('button');
        confirm.addEventListener('click', () => { window.__perps.confirm += 1; dialog.remove(); setTimeout(() => { row.remove(); $('positions-tab').textContent = 'Positions'; const empty = document.createElement('p'); empty.id = 'empty'; empty.textContent = 'No positions'; $('list').append(empty); }, 300); });
        dismiss.addEventListener('click', () => { window.__perps.dismiss += 1; dialog.remove(); });
        document.body.append(dialog);
      }, 150);
    });
    $('list').append(row);
    // With a position listed the tab carries a count.
    $('positions-tab').textContent = 'Positions (1)';
  }, 400);
});
</script></body></html>`;

let browser, fixture, fatal;
const targets = new Map(), ready = new Map(), requests = [], errors = [];
try {
  const chrome = process.env.CHROME || findChromeForTesting();
  assert(chrome, 'no Chrome for Testing binary');
  fixture = await oracleFixture();
  browser = await launch({ chrome, extension: EXT, noSandbox: process.env.E2E_NO_SANDBOX === '1' });
  const remap = `(() => { if (globalThis.__smtFixture) return; const Native = globalThis.WebSocket; globalThis.WebSocket = class extends Native { constructor(url, ...rest) { super(String(url) === ${JSON.stringify(STREAM)} ? ${JSON.stringify(fixture.url)} : url, ...rest); } }; globalThis.__smtFixture = true; })()`;
  async function setup(sessionId, info) {
    targets.set(info.targetId, { ...info, sessionId });
    await browser.call('Fetch.enable', { patterns: [{ urlPattern: 'http*', requestStage: 'Request' }] }, sessionId);
    if (info.type !== 'service_worker') {
      await browser.call('Runtime.enable', {}, sessionId);
      if (info.type === 'page' || info.type === 'iframe') {
        await browser.call('Page.enable', {}, sessionId);
        await browser.call('Page.addScriptToEvaluateOnNewDocument', { source: remap }, sessionId);
        await browser.evaluate(sessionId, remap).catch(() => {});
      }
      await browser.call('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: true, flatten: true,
        filter: [{ type: 'service_worker', exclude: true }, {}] }, sessionId).catch(() => {});
    }
    await browser.call('Runtime.runIfWaitingForDebugger', {}, sessionId);
  }
  async function intercept(m) {
    const { requestId, request } = m.params;
    const record = { method: request.method, url: request.url, action: 'blocked' };
    requests.push(record);
    const fulfill = (body, type = 'application/json') => { record.action = 'fixture'; return browser.call('Fetch.fulfillRequest', { requestId, responseCode: 200,
      responseHeaders: [{ name: 'content-type', value: type }, { name: 'access-control-allow-origin', value: '*' }],
      body: Buffer.from(typeof body === 'string' ? body : JSON.stringify(body)).toString('base64') }, m.sessionId); };
    if (request.method === 'GET') {
      if (new URL(request.url).origin === 'https://jup.ag' && m.params.resourceType === 'Document') return fulfill(new URL(request.url).pathname.startsWith('/perps/') ? perpsHtml : portalHtml, 'text/html');
      if (request.url === CATALOG) return fulfill(fixture.catalog);
      if (request.url === POSITIONS) return fulfill(positionsPayload());
      if (request.url === WALLET_HISTORY) return fulfill(historyPayload());
      if (request.url.startsWith(HISTORY + '?')) return fulfill(fixture.history(request.url));
    }
    return browser.call('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' }, m.sessionId);
  }
  browser.on(m => {
    if (m.method === 'Target.targetInfoChanged' && targets.has(m.params.targetInfo.targetId)) Object.assign(targets.get(m.params.targetInfo.targetId), m.params.targetInfo);
    if (m.method === 'Target.attachedToTarget') ready.set(m.params.sessionId, setup(m.params.sessionId, m.params.targetInfo).catch(error => errors.push(error.message)));
    if (m.method === 'Fetch.requestPaused') void intercept(m).catch(() => {});
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  });
  await browser.call('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: true, flatten: true });
  const ev = (page, expression) => browser.evaluate(page.sessionId, expression);
  const until = async (fn, what, ms = 15_000) => {
    let last; const result = await browser.waitFor(async () => { try { return await fn(); } catch (error) { last = error; return null; } }, ms, 100);
    assert(result, `timed out: ${what}${last ? ` (${last.message})` : ''}`); return result;
  };
  async function trustedClick(page, expression, { stable = false } = {}) {
    const locate = () => ev(page, `(() => {
      const el = ${expression};
      if (!el) return null;
      el.scrollIntoView?.({ block: 'center' });
      const box = el.getBoundingClientRect();
      if (!box.width || !box.height) return null;
      const x = box.left + box.width / 2, y = box.top + box.height / 2;
      if (${stable} && !el.contains(document.elementFromPoint(x, y))) return null;
      return { x, y };
    })()`);
    // A tab change can move the order panel on the next redraw. Only poll
    // the coordinates, never dispatch a second click to compensate for a miss.
    let previous;
    const point = stable ? await until(async () => {
      const next = await locate();
      const settled = next && next.x === previous?.x && next.y === previous?.y;
      previous = next;
      return settled && next;
    }, `stable click target: ${expression}`) : await locate();
    assert(point, `no visible element: ${expression}`);
    await browser.call('Input.dispatchMouseEvent', { type: 'mousePressed', ...point, button: 'left', clickCount: 1 }, page.sessionId);
    await browser.call('Input.dispatchMouseEvent', { type: 'mouseReleased', ...point, button: 'left', clickCount: 1 }, page.sessionId);
  }
  const setInput = (page, id, value) => ev(page, `(() => { const el = document.getElementById(${JSON.stringify(id)}); el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  const text = (page, id) => ev(page, `document.getElementById(${JSON.stringify(id)}).textContent`);
  const guardState = page => ev(page, `document.getElementById('guard').dataset.state`);
  const autoWatchState = page => ev(page, `document.getElementById('auto-watch').dataset.state`);

  const { targetId } = await browser.call('Target.createTarget', { url: 'about:blank' });
  const portal = await until(() => targets.get(targetId), 'portal target'); await ready.get(portal.sessionId);
  await browser.call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false }, portal.sessionId);
  await browser.call('Page.navigate', { url: PORTAL }, portal.sessionId);
  const clicks = () => ev(portal, 'window.__clicks');
  const scalpUrl = `chrome-extension://${browser.extensionId}/src/1000x/scalp.html#market=SOL`;
  let scalp;

  await check('the overlay offers a 1s scalp button and a trusted click opens one window', async () => {
    const button = `document.querySelector('#smt-1000x-indicators')?.shadowRoot.querySelector('#smt-1000x-scalp')`;
    await until(() => ev(portal, `Boolean(${button}) && !${button}.hidden`), 'scalp button');
    await ev(portal, `${button}.click()`);
    await sleep(600);
    assert(!(await browser.targets()).some(target => target.url === scalpUrl), 'a scripted click opened the window');
    await trustedClick(portal, button);
    scalp = await until(async () => { const target = (await browser.targets()).find(item => item.type === 'page' && item.url === scalpUrl); return target && targets.get(target.targetId); }, 'scalp window');
    await ready.get(scalp.sessionId);
    await until(() => ev(scalp, `document.getElementById('version')?.textContent === ${JSON.stringify('v' + manifest.version)}`), 'version tag');
    await trustedClick(portal, button);
    await sleep(500);
    return { windows: (await browser.targets()).filter(target => target.url === scalpUrl).length };
  });
  assert(scalp, 'the scalp window did not open');

  await check('the window builds one-second bars from the live stream and fills readings as they warm up', async () => {
    await until(() => ev(scalp, `document.getElementById('feed').dataset.state === 'live'`), 'live feed', 20_000);
    await until(() => ev(scalp, `document.querySelector('.tile[data-vote]:not([data-vote=warming])') !== null && document.querySelector('#slopes tbody tr').dataset.state !== 'warming'`), 'first readings', 20_000);
    const state = await ev(scalp, `({ tiles: document.querySelectorAll('.tile').length, slopes: [...document.querySelectorAll('#slopes tbody tr')].map(tr => tr.dataset.state), call: document.getElementById('call-text').textContent, tier: document.getElementById('call').dataset.tier, canvas: document.querySelectorAll('#chart canvas').length, overflow: document.documentElement.scrollWidth > innerWidth })`);
    const rows = await ev(scalp, `[...document.querySelectorAll('.ribbon-row:not([hidden])')].map(row => {
      const canvas = row.querySelector('canvas');
      return canvas.clientWidth > 100 && canvas.getAttribute('aria-label')?.includes('settled') && row.textContent;
    })`);
    assert(rows.join(' ') === '5s 15s 30s 1m 5m 10m', 'missing or undrawn forecast rows: ' + rows);
    assert(state.tiles === 16 && state.slopes.length === 6, 'grid or ladder is incomplete');
    assert(state.slopes.at(-1) === 'warming' && /Warming up/.test(state.call) && state.tier === 'warming', 'a reading appeared before its warm-up');
    assert(state.canvas > 0 && !state.overflow, 'chart missing or page overflows sideways');
    return state;
  });

  const state = expression => ev(scalp, expression);
  const setSelect = (id, value) => ev(scalp, `(() => { const el = document.getElementById(${JSON.stringify(id)}); el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('change', { bubbles: true })); })()`);

  await check('the order form sits to the right of the chart, and help lives in hover text, not in paragraphs', async () => {
    if (await state('innerWidth') < 900) await browser.call('Emulation.setDeviceMetricsOverride', { width: 980, height: 940, deviceScaleFactor: 1, mobile: false }, scalp.sessionId);
    const layout = await until(() => state(`(() => { const chart = document.getElementById('chart').getBoundingClientRect(), order = document.getElementById('guard').getBoundingClientRect();
      return order.left >= chart.right - 1 && Math.abs(order.top - document.getElementById('tab-live').getBoundingClientRect().top) < 40 && (() => { const plate = document.getElementById('crowd-meter').getBoundingClientRect(), call = document.getElementById('call').getBoundingClientRect(); return call.left >= plate.right - 1 && call.top < plate.bottom; })() ? { chartRight: Math.round(chart.right), orderLeft: Math.round(order.left), overflow: document.documentElement.scrollWidth > innerWidth } : null; })()`), 'two-column layout');
    assert(!layout.overflow, 'the page overflows sideways');
    const help = await state(`({ tiles: [...document.querySelectorAll('.tile')].map(tile => tile.title.length), heads: [...document.querySelectorAll('#slopes thead th')].map(th => th.title.length),
      rows: [...document.querySelectorAll('#slopes tbody th')].map(th => th.title.length), prose: document.querySelectorAll('.legend, #slopes-note, #guard-help, #call-detail').length,
      labelled: [...document.querySelectorAll('#guard legend, #guard label[title], #guard button[title], #guard fieldset[title]')].length, tile: document.querySelector('.tile').title })`);
    assert(help.tiles.length === 16 && help.tiles.every(length => length > 120), 'a tile lacks a detailed description');
    assert(help.heads.length === 8 && help.heads.every(length => length > 60), 'a ladder column title lacks a description');
    assert(help.rows.length === 6 && help.rows.every(length => length > 60), 'a ladder row lacks its baseline');
    assert(help.prose === 0, 'explanatory paragraphs are still in the window');
    assert(/On the recording, following it over the next 30 seconds was right \d+\.\d% of the time/.test(help.tile), 'a tile does not state its own record');
    return { layout, labelled: help.labelled };
  });

  await check('it reads the listed position and the order form, installs disarmed and alert-only, and Long and Short are ready at once', async () => {
    try { await until(() => state(`document.getElementById('guard-position').options.length === 1`), 'position option'); }
    catch (error) { throw new Error(`${error.message}: ${await text(scalp, 'guard-page')}`); }
    const seen = await state(`({ option: document.getElementById('guard-position').selectedOptions[0].textContent, page: document.getElementById('guard-page').textContent, detail: document.getElementById('guard-position-detail').textContent,
      mode: document.querySelector('input[name="guard-mode"]:checked').value, guard: document.getElementById('guard').dataset.state, unit: document.getElementById('guard-unit').value,
      stages: document.querySelectorAll('#entry-unlock, #entry-confirm').length, long: document.getElementById('entry-long').disabled, short: document.getElementById('entry-short').disabled,
      why: document.getElementById('entry-status').textContent, badge: document.getElementById('guard-badge').textContent, watch: document.getElementById('guard-status').textContent })`);
    assert(/SOL · 1,000× long · entry \$100\.0000/.test(seen.option), `position not read: ${seen.option}`);
    assert(/bust 99\.902/.test(seen.detail) && /Close button: locked \(Close in 3s\)/.test(seen.detail), `detail: ${seen.detail}`);
    assert(/Available 15\.80352 JupUSD · page leverage 1,000× · Classic/.test(seen.page), `order form not read: ${seen.page}`);
    assert(seen.mode === 'alert' && seen.guard === 'idle' && seen.unit === 'bp', 'the guard did not start disarmed, alert-only, in bp');
    assert(seen.stages === 0, 'an unlock or confirm control is still in the window');
    // The page's own Long and Short are disabled, because no amount is in its field yet. The window's are not: the amount is set by the press.
    assert(await ev(portal, `[...document.querySelectorAll('[data-side]')].every(button => button.disabled)`), 'the stand-in page should start with its side buttons disabled');
    assert(!seen.long && !seen.short, `Long or Short is disabled although nothing stands in the way: ${seen.why}`);
    assert(/^Ready: one press of Live long or Live short opens .*, a real position on the Jupiter tab\./.test(seen.why), `the window does not say it is ready: ${seen.why}`);
    assert(seen.badge === 'TP/SL off' && /does not block Long or Short/.test(seen.watch), `guard wording: ${seen.badge} | ${seen.watch}`);
    return seen;
  });

  await check('the window’s one sound has a mute button, and the choice is kept', async () => {
    const before = await state(`({ text: document.getElementById('mute').textContent, pressed: document.getElementById('mute').getAttribute('aria-pressed'), title: document.getElementById('mute').title.length })`);
    assert(before.text === 'Sound on' && before.pressed === 'false' && before.title > 120, JSON.stringify(before));
    await trustedClick(scalp, `document.getElementById('mute')`);
    await until(() => state(`document.getElementById('mute').getAttribute('aria-pressed') === 'true' && document.getElementById('mute').textContent === 'Muted'`), 'muted');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.muted === true)`)) === true, 'mute saved');
    await trustedClick(scalp, `document.getElementById('mute')`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.muted === false && document.getElementById('mute').textContent === 'Sound on')`)) === true, 'unmuted and saved');
    return before;
  });

  const botStorageKey = 'jupiter1000xScalp.paperBots.1000x.SOL';
  const savedPaper = () => state(`chrome.storage.local.get('${botStorageKey}').then(s => s['${botStorageKey}'])`);
  const botRow = id => `document.querySelector('#bots-table tr[data-bot-id="${id}"]')`;
  const toggleBot = id => trustedClick(scalp, `${botRow(id)}.querySelector('td:nth-child(2) button')`);
  const removeBot = id => trustedClick(scalp, `${botRow(id)}.querySelector('button[title="Remove this bot."]')`);
  const openTab = async name => {
    await trustedClick(scalp, `document.getElementById('tab-${name}')`);
    await until(() => state(`document.querySelector('#tab-${name}[aria-selected="true"][aria-controls="panel-${name}"]')?.tabIndex === 0
      && document.querySelectorAll('[role="tabpanel"]:not([hidden])').length === 1
      && document.getElementById('panel-${name}').getClientRects().length > 0`), `${name} tab visible`);
  };
  await check('all six built-in paper bots start On while Auto and the guard stay off', async () => {
    await until(() => state(`document.getElementById('bots-count').textContent === '6 of 6 running'
      && document.querySelectorAll('#bots-table tr[data-bot-id^="suite-"][data-running="true"]').length === 6`), 'fresh paper suite running');
    assert(await state(`document.querySelector('input[name="auto-mode"]:checked').value === 'off'`)
      && await guardState(scalp) === 'idle', 'paper startup activated Auto or the guard');
    assert(Object.values(await clicks()).every(value => Array.isArray(value) ? !value.length : value === 0), 'paper startup pressed a Jupiter button');
    await openTab('bots');
    assert(await state(`document.getElementById('tab-bots').textContent.includes('Paper bots')
      && document.querySelector('#panel-bots #paper-bots #bots-table').getClientRects().length > 0
      && !document.querySelector('#guard #paper-bots')
      && document.getElementById('guard').getBoundingClientRect().top >= document.getElementById('panel-bots').getBoundingClientRect().bottom - 1`),
      'the dedicated Paper bots tab still shares the order sidebar');
    const fitInstalled = fs.existsSync(path.join(EXT, 'src/1000x/reversal-models.local.json'));
    await until(() => state(`!document.getElementById('reversal-bots').hidden &&
      document.querySelectorAll('#reversal-results tr[data-rule]').length === 10 &&
      ${fitInstalled ? "/Warming up|Next trigger|Watching for a fresh jump|Scoring a jump/.test(document.getElementById('reversal-info').textContent)"
        : "document.getElementById('reversal-power').disabled && document.getElementById('reversal-info').textContent.includes('No verified local fit')"}`),
    'reversal status reflects the installed model');
    assert(await state(`document.getElementById('reversal-power').getAttribute('aria-pressed') === '${fitInstalled}'`),
      'missing model advertised an active comparison');
    await trustedClick(scalp, `document.getElementById('reversal-pairs')`);
    assert(await state(`document.getElementById('reversal-pairs').checked && document.querySelector('#reversal-results .jump-stats') !== null`),
      'matched comparison selection');
    // Keep the trades table empty for the Auto and export checks below.
    await trustedClick(scalp, `document.getElementById('bots-stop')`);
    await until(async () => (await savedPaper())?.off.length === 6 && await text(scalp, 'bots-count') === '0 of 6 running', 'all six stops saved');
    assert((await savedPaper()).reversalOff && await state(`document.getElementById('reversal-power').getAttribute('aria-pressed') === 'false'`),
      'Stop all did not persist the reversal pause');
    await openTab('live');
    await state(`document.getElementById('tab-live').focus()`);
    for (const [key, name] of [['End', 'bots'], ['Home', 'live']]) {
      for (const type of ['keyDown', 'keyUp']) await browser.call('Input.dispatchKeyEvent', { type, key, code: key }, scalp.sessionId);
      assert(await state(`document.activeElement.id === 'tab-${name}' && !document.getElementById('panel-${name}').hidden`), `${key} failed to select ${name}`);
    }
    return { runningOnLoad: 6, stopped: 6 };
  });

  await check('Auto starts off, needs a real click and a way out, and the big-move timer is on the page', async () => {
    const mode = () => state(`document.querySelector('input[name="auto-mode"]:checked').value`);
    const status = () => text(scalp, 'auto-status');
    const start = await state(`({ mode: document.querySelector('input[name="auto-mode"]:checked').value, status: document.getElementById('auto-status').textContent, move: document.getElementById('move-text').textContent, k: document.getElementById('move-k').value })`);
    assert(start.mode === 'off' && /Auto is off/.test(start.status) && /Big move timer/.test(start.move) && start.k === '4', JSON.stringify(start));
    // The timeframe selector offers 15, 20 and 30 seconds, starts on 30 and moves the timer with it.
    assert(await state(`[...document.getElementById('timeframe').options].map(o => o.value).join()`) === '5,10,15,20,30,60' && await state(`document.getElementById('timeframe').value`) === '30', 'timeframe options');
    // Crowd watch: the stand-in's top ten are 7 long and 3 short, so the meter leans long at 70%.
    await until(() => state(`/Crowd · top 10 by uPnL: 7 long · 3 short · leans LONG/.test(document.getElementById('crowd-text').textContent) && document.getElementById('crowd-meter').getAttribute('aria-valuenow') === '70' && /1000× 7 · 500× 3 · other 0 · all open 11/.test(document.getElementById('crowd-detail').textContent)`), 'crowd meter');
    // The crowd is the background of the oracle price, in a fixed frame; the lines that change every second keep their height,
    // so nothing under them moves (the owner, 2026-11-29).
    assert(await state(`(() => { const plate = document.getElementById('crowd-meter'); return plate.contains(document.getElementById('price')) && document.getElementById('crowd-tag').textContent === '7L 3S' && plate.dataset.lean === 'up' && Math.abs(parseFloat(getComputedStyle(document.getElementById('crowd-long')).width) / plate.clientWidth - 0.7) < 0.05 && /Now: Crowd · top 10/.test(plate.title); })()`), 'price on the crowd');
    assert(await state(`/^\\$[0-9,]+\\.[0-9]{3,4}$/.test(document.getElementById('price').textContent)`), `price decimals fixed (4 under $100, 3 to $999): ${await state(`document.getElementById('price').textContent`)}`);
    assert(await state(`(() => {
      const below = () => document.getElementById('tab-live').getBoundingClientRect().top, plate = () => document.getElementById('crowd-meter').getBoundingClientRect().width;
      const top = below(), width = plate(), kept = Object.fromEntries(['very-strong', 'turn', 'price'].map(id => [id, document.getElementById(id).textContent]));
      for (const id of ['very-strong', 'turn']) document.getElementById(id).textContent = 'A much longer line than usual, '.repeat(12);
      document.getElementById('price').textContent = '$1,234,567.8901';
      const longTop = below(), longWidth = plate();
      for (const id of ['very-strong', 'turn']) document.getElementById(id).textContent = 'Short.';
      document.getElementById('price').textContent = '—';
      const steady = top === longTop && top === below() && width === longWidth && width === plate();
      // Put the window's own text back: the checks after this read it.
      for (const [id, text] of Object.entries(kept)) document.getElementById(id).textContent = text;
      return steady;
    })()`), 'the content under the read-out moved when its lines changed length');
    if (OUT) {
      const shot = await browser.call('Page.captureScreenshot', { format: 'png', clip: { x: 0, y: 0, width: 1200, height: 420, scale: 1 } }, scalp.sessionId);
      fs.writeFileSync(path.join(OUT, 'price-on-crowd.png'), Buffer.from(shot.data, 'base64'));
    }
    // The shapes table has a row for each window, and Very strong says what it is waiting for.
    assert(await state(`[...document.querySelectorAll('#shapes tbody tr')].map(row => row.cells[0].textContent).join()`) === '5 s,10 s,15 s,20 s,30 s,60 s', 'shapes rows');
    assert(await state(`/^(VERY STRONG|Very strong: )/.test(document.getElementById('very-strong').textContent)`), 'very strong line');
    assert(await state(`/^(TURN (UP|DOWN)|Turn: )/.test(document.getElementById('turn').textContent)`), 'turn line');
    await setSelect('timeframe', '15');
    await until(() => state(`/over 15 s/.test(document.getElementById('move-text').textContent) && /Typical 15 s move|warming|Warming/i.test(document.getElementById('call').title + document.getElementById('call-text').textContent)`), 'timeframe 15 applied');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.timeframe)`)) === 15, 'timeframe saved');
    await setSelect('timeframe', '30');
    await until(() => state(`/over 30 s/.test(document.getElementById('move-text').textContent)`), 'timeframe back to 30');
    // The window starts on the backtest's least bad strategy that 1000x can trade: the next strong opposite call and take what
    // you can get On, a swing only into a Very strong call, a new signal after the hold, 60 s, the 1000x payout at 500x.
    assert(await state(`['auto-reversal', 'auto-opposite', 'auto-second', 'auto-take', 'auto-swing', 'auto-swing-very', 'auto-swing-slope'].map(n => document.querySelector('input[name="' + n + '"]:checked').value).join() + ',' + document.querySelector('input[name="auto-entry"]:checked').value + ',' + document.querySelector('input[name="auto-afterhold"]:checked').value + ',' + document.getElementById('auto-cooldown').value + ',' + document.getElementById('paper-leverage').value`) === 'off,on,off,on,on,on,off,strong,fresh,60,500', 'least bad defaults');
    assert(await state(`/least bad strategy of the backtest that 1000x can trade/.test(document.querySelector('[aria-label="Enter on"]').title)`), 'the defaults say where they come from');
    // The checks below start from the plain baseline: no closing rule, no swing, the call showing, 60 s and 1,000x.
    for (const name of ['auto-opposite', 'auto-take', 'auto-swing-very', 'auto-swing']) await trustedClick(scalp, `document.querySelector('input[name="${name}"][value="off"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-afterhold"][value="showing"]')`);
    await setInput(scalp, 'paper-leverage', '1000');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => [stored.jupiter1000xScalp?.afterHold, stored.jupiter1000xScalp?.payouts?.SOL?.leverage, stored.jupiter1000xScalp?.defaults].join())`)) === 'showing,1000,4', 'baseline saved, and the defaults marked as moved');
    // After the hold, two ways to read a closing signal are offered for comparison: the call showing (default) and a new signal only.
    assert(await state(`document.querySelector('input[name="auto-afterhold"]:checked').value`) === 'showing', 'after-hold default');
    await trustedClick(scalp, `document.querySelector('input[name="auto-afterhold"][value="fresh"]')`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.afterHold)`)) === 'fresh', 'after-hold choice saved');
    await trustedClick(scalp, `document.querySelector('input[name="auto-afterhold"][value="showing"]')`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.afterHold)`)) === 'showing', 'after-hold choice restored');
    // Paper timing starts on the owner's figures, is saved when changed, and a bad one keeps Paper from starting.
    assert(await state(`['paper-open', 'paper-hold', 'paper-close-min', 'paper-close-max'].map(id => document.getElementById(id).value).join()`) === '2,15,5,10', 'paper timing defaults');
    assert(await state(`/starts 2 s after the call, no close for 15 s, the close lands 5 to 10 s after it is pressed: at least 22 s/.test(document.getElementById('paper-timing-text').textContent)`), 'paper timing read-out');
    await setInput(scalp, 'paper-hold', '12');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.paperTiming?.holdS)`)) === 12, 'paper timing saved');
    await setInput(scalp, 'paper-close-min', '11');
    await until(() => state(`/longer than the longest/.test(document.getElementById('paper-timing-text').textContent)`), 'bad paper timing shown');
    await setInput(scalp, 'paper-close-min', '5');
    await setInput(scalp, 'paper-hold', '15');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.paperTiming?.holdS)`)) === 15, 'paper timing restored');
    // The new closing rules start Off; the cooldown starts on 60 s and is saved; the payout starts on the 1000x page at 1,000x.
    assert(await state(`['auto-second', 'auto-take', 'auto-swing', 'auto-swing-very', 'auto-swing-slope'].map(n => document.querySelector('input[name="' + n + '"]:checked').value).join()`) === 'off,off,off,off,off', 'new rules not off');
    // The swing filters are named in the line of exits when Swing is On.
    await trustedClick(scalp, `document.querySelector('input[name="auto-opposite"][value="on"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-swing"][value="on"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-swing-very"][value="on"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-swing-slope"][value="on"]')`);
    await until(() => state(`/except a swing into the call that closed it \\(only if Very strong, only with the 5 s slope its way\\)/.test(document.getElementById('auto-exits').textContent) && document.getElementById('auto').dataset.swing === 'on'`), 'swing filters in the exits line');
    for (const name of ['auto-swing-slope', 'auto-swing-very', 'auto-swing', 'auto-opposite']) await trustedClick(scalp, `document.querySelector('input[name="${name}"][value="off"]')`);
    assert(await state(`document.getElementById('auto-take-slope').value`) === '5', 'take slope default');
    assert(await state(`document.getElementById('auto-cooldown').value`) === '60', 'cooldown baseline');
    assert(await state(`document.getElementById('auto-max').max + ',' + document.querySelector('input[name="auto-forever"]:checked').value`) === '10000,off', 'paper max and run forever defaults');
    // Paper Blitz: a 15 s timer at 1,000x on the call by default; only the leverages 1000x offers; it starts, waits and stops.
    assert(await state(`document.getElementById('blitz-timer').value + ',' + document.getElementById('blitz-leverage').value + ',' + document.querySelector('input[name="blitz-what"]:checked').value + ',' + [...document.getElementById('blitz-leverage').options].map(o => o.value).join('/')`) === '15,1000,call,500/600/700/800/900/1000', 'paper blitz defaults');
    assert(await state(`document.querySelector('[aria-label="Blitz busy"]').hidden && !document.querySelector('[aria-label="Blitz call"]').hidden`), 'call row shown, busy row hidden');
    await trustedClick(scalp, `document.getElementById('blitz-start')`);
    await until(() => state(`/Blitz 15 s at 1000×: waiting for the next strong call/.test(document.getElementById('blitz-status').textContent) && document.getElementById('blitz-timer').disabled`), 'paper blitz waiting');
    await trustedClick(scalp, `document.getElementById('blitz-stop')`);
    await until(() => state(`!document.getElementById('blitz-timer').disabled && document.getElementById('blitz-state').textContent === 'off'`), 'paper blitz stopped');
    await trustedClick(scalp, `document.querySelector('input[name="blitz-what"][value="pair"]')`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.blitz?.what)`)) === 'pair' && await state(`!document.querySelector('[aria-label="Blitz busy"]').hidden`), 'pair chosen and saved');
    await trustedClick(scalp, `document.getElementById('blitz-start')`);
    await until(() => state(`/pair at 1000×: learning how busy this coin gets/.test(document.getElementById('blitz-status').textContent)`), 'pair warming up');
    await trustedClick(scalp, `document.getElementById('blitz-stop')`);
    await trustedClick(scalp, `document.querySelector('input[name="blitz-what"][value="call"]')`);
    // Short only or long only? runs through SolTUI; this browser has no native host, so the window says so plainly.
    await trustedClick(scalp, `document.getElementById('bots-link')`);
    await until(() => state(`!document.getElementById('panel-bots').hidden && document.getElementById('tab-bots').getAttribute('aria-selected') === 'true'`), 'sidebar link opened Paper bots');
    await trustedClick(scalp, `document.getElementById('sides-run')`);
    await until(() => state(`document.getElementById('sides-note').dataset.state === 'error' && /Could not run the side backtest/.test(document.getElementById('sides-note').textContent) && !document.getElementById('sides-run').disabled && document.getElementById('sides-table').hidden`), 'the side backtest reports an unreachable SolTUI', 20_000);
    // Paper bots: the backtest suite is listed, starts and stops as one, and a bot is added from the Auto settings.
    await until(() => state(`document.querySelectorAll('#bots-table tr[data-bot-id]').length === 6 && ${botRow('suite-1')}.querySelector('.bot-name').textContent === 'A · Reversal'
      && ${botRow('suite-1')}.textContent.includes('Strong entry')`), 'the bot suite is listed');
    assert(await state(`[...document.querySelectorAll('#bots-table tr[data-bot-id^="suite-"]')].every(row =>
      [...row.querySelectorAll('[title]')].some(el => /none of the 936 strategies won the backtest/i.test(el.title)))`), 'each suite bot says it is unproven');
    // A bot opens to its settings in words (the owner could not see Bot B's), and closes again.
    await trustedClick(scalp, `${botRow('suite-2')}.querySelector('.bot-expand')`);
    await until(() => state(`(() => { const d = document.querySelector('#bots-table tr.bot-detail'); return !!d && /the second strong opposite call/.test(d.textContent) && /1000x payout at 1,000×, liquidated 9\\.8 bp/.test(d.textContent) && /only with the 5 s slope pointing the new way/.test(d.textContent) && /Backtest/.test(d.textContent); })()`), 'Bot B shows its settings');
    assert(await state(`document.querySelector('#bots-table .bot-expand[aria-expanded="true"]') !== null`), 'the open bot is marked expanded');
    await trustedClick(scalp, `document.querySelector('#bots-table .bot-expand[aria-expanded="true"]')`);
    await until(() => state(`document.querySelector('#bots-table tr.bot-detail') === null`), 'Bot B closes again');
    // To Auto copies a bot's settings into the Auto box: Bot B closes at the second opposite call, with a new signal
    // after the hold, no cooldown, a swing only with the 5 s slope, and the 1000x payout at 1,000x. The box is put back after.
    const radios = ['auto-reversal', 'auto-opposite', 'auto-second', 'auto-take', 'auto-swing', 'auto-swing-very', 'auto-swing-slope', 'auto-entry', 'auto-afterhold', 'paper-payout'];
    const inputs = ['auto-cooldown', 'auto-swing-slope-s', 'auto-take-slope', 'paper-leverage', 'paper-open', 'paper-hold', 'paper-close-min', 'paper-close-max'];
    const autoBox = () => state(`(${JSON.stringify(radios)}).map(n => document.querySelector('input[name="' + n + '"]:checked').value).concat((${JSON.stringify(inputs)}).map(id => document.getElementById(id).value))`);
    const before = await autoBox();
    await trustedClick(scalp, `${botRow('suite-2')}.querySelector('.bot-to-auto')`);
    await until(() => state(`/^Copied B into Auto/.test(document.getElementById('bots-note').textContent)`), 'Bot B copied into Auto');
    const copied = await autoBox();
    assert(copied.slice(0, 9).join() === 'off,off,on,off,on,off,on,strong,fresh' && copied[10] === '0' && copied[11] === '5' && copied[13] === '1000', `Bot B's settings not in the Auto box: ${copied.join()}`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.afterHold + ',' + stored.jupiter1000xScalp?.cooldownS)`)) === 'fresh,0', 'the copied after-hold and cooldown are saved');
    for (const [k, name] of radios.entries()) if (copied[k] !== before[k]) await trustedClick(scalp, `document.querySelector('input[name="${name}"][value="${before[k]}"]')`);
    for (const [k, id] of inputs.entries()) if (copied[radios.length + k] !== before[radios.length + k]) await setInput(scalp, id, before[radios.length + k]);
    assert((await autoBox()).join() === before.join(), 'the Auto box was not put back');
    await trustedClick(scalp, `document.getElementById('bots-start')`);
    await until(async () => (await savedPaper())?.off.length === 0 && await text(scalp, 'bots-count') === '6 of 6 running', 'start all bots');
    await trustedClick(scalp, `document.getElementById('bots-stop')`);
    await until(() => state(`document.getElementById('bots-count').textContent === '0 of 6 running'`), 'stop all bots');
    await trustedClick(scalp, `document.querySelector('input[name="auto-reversal"][value="on"]')`);
    await trustedClick(scalp, `document.getElementById('bots-add')`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.bots?.length)`)) === 1 && await state(`document.getElementById('bots-count').textContent === '1 of 7 running'
      && document.querySelector('#bots-table tr[data-bot-id^="custom-"]').dataset.running === 'true'`), 'a bot added from Auto starts immediately and is saved');
    await removeBot(await state(`document.querySelector('#bots-table tr[data-bot-id^="custom-"]').dataset.botId`));
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.bots?.length)`)) === 0, 'a custom bot is removed');
    await openTab('live');
    await trustedClick(scalp, `document.querySelector('input[name="auto-reversal"][value="off"]')`);
    await setInput(scalp, 'auto-cooldown', '0');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.cooldownS)`)) === 0, 'cooldown saved');
    await setInput(scalp, 'auto-cooldown', '60');
    assert(await state(`document.querySelector('input[name="paper-payout"]:checked').value + ',' + document.getElementById('paper-leverage').value`) === '1000x,1000', 'payout baseline');
    assert(await state(`/At 1,000× the 1000x payout busts 9\\.8 bp against the trade\\. Its close fee is 2\\.0% of the collateral/.test(document.getElementById('paper-payout-text').textContent)`), 'payout read-out');
    await setInput(scalp, 'paper-leverage', '500');
    await until(() => state(`/At 500× the 1000x payout busts 19\\.8 bp/.test(document.getElementById('paper-payout-text').textContent)`), 'lower leverage, further bust');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.payouts?.SOL?.leverage)`)) === 500, 'leverage saved per coin');
    // 1000x offers only 500x to 1,000x: a lower leverage on the 1000x payout is refused and not saved.
    await setInput(scalp, 'paper-leverage', '100');
    await until(() => state(`/1000x trades only at 500×/.test(document.getElementById('paper-payout-text').textContent) && document.getElementById('paper-payout-text').dataset.state === 'error'`), 'untradeable 1000x leverage refused');
    assert(await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.payouts?.SOL?.leverage)`) === 500, 'an untradeable leverage was saved');
    await trustedClick(scalp, `document.querySelector('input[name="paper-payout"][value="perps"]')`);
    await until(() => state(`/At 100× a Perps trade is liquidated 66\\.0 bp against it/.test(document.getElementById('paper-payout-text').textContent) && !document.getElementById('paper-fee').disabled`), 'perps payout read-out');
    await setInput(scalp, 'paper-leverage', '300');
    await until(() => state(`/at most 250× on this market/.test(document.getElementById('paper-payout-text').textContent) && document.getElementById('paper-payout-text').dataset.state === 'error'`), 'perps cap refused');
    await trustedClick(scalp, `document.querySelector('input[name="paper-payout"][value="1000x"]')`);
    await setInput(scalp, 'paper-leverage', '1000');
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.payouts?.SOL?.model + stored.jupiter1000xScalp?.payouts?.SOL?.leverage)`)) === '1000x1000', 'payout restored');
    assert(await state(`document.getElementById('paper-fee').disabled`) === true, 'perps fee open under the 1000x payout');
    // The trades table is there and empty, with its export buttons waiting for a trade.
    assert(await state(`/No finished Auto trades on SOL yet/.test(document.getElementById('trades-totals').textContent) && document.getElementById('trades-csv').disabled && document.getElementById('trades-table').tHead.rows[0].cells.length === 13`), 'trades table');
    // A scripted change cannot switch it on.
    await ev(scalp, `(() => { const r = document.querySelector('input[name="auto-mode"][value="paper"]'); r.checked = true; r.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(300);
    assert(await mode() === 'off', 'a scripted change switched Auto on');
    // With no stop loss and no close rule there is no way out, so neither live nor paper will start.
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="live"]')`);
    await until(() => state(`/needs a way out/.test(document.getElementById('auto-status').textContent)`), 'live refused without a way out');
    assert(await mode() === 'off', 'live started with no way out');
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="paper"]')`);
    await until(() => state(`/needs a way out: Auto’s stop loss, or a closing rule/.test(document.getElementById('auto-status').textContent)`), 'paper refused without a way out');
    assert(await mode() === 'off', 'paper started with no close rule');
    // Take what you can get never closes a losing trade, so on its own it is no way out.
    await trustedClick(scalp, `document.querySelector('input[name="auto-take"][value="on"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="paper"]')`);
    await until(() => state(`/not a way out on its own/.test(document.getElementById('auto-status').textContent)`), 'take alone refused');
    assert(await mode() === 'off', 'paper started with take alone');
    // With a close rule, paper starts and waits; the only rule cannot then be unticked.
    await trustedClick(scalp, `document.querySelector('input[name="auto-opposite"][value="on"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="paper"]')`);
    await until(() => state(`/Paper: waiting for the next strong call/.test(document.getElementById('auto-status').textContent) && document.getElementById('auto').dataset.state === 'paper'`), 'paper waiting');
    await trustedClick(scalp, `document.querySelector('input[name="auto-opposite"][value="off"]')`);
    // Take what you can get is still On, and it is not a way out: the refusal says so.
    await until(() => state(`/not a way out on its own/.test(document.getElementById('auto-status').textContent)`), 'turning off the only rule refused');
    assert(await state(`document.querySelector('input[name="auto-opposite"]:checked').value`) === 'on', 'the rule was turned off');
    assert(await state(`document.getElementById('timeframe').disabled`) === true, 'the timeframe can change under a running auto');
    assert(await state(`['paper-open', 'paper-hold', 'paper-close-min', 'paper-close-max'].every(id => document.getElementById(id).disabled)`) === true, 'the paper timing can change under a running auto');
    assert(await state(`['paper-leverage', 'auto-cooldown', 'auto-max'].every(id => document.getElementById(id).disabled)`) === true, 'the payout or cooldown can change under a running auto');
    assert(await state(`/The trade closes at the first of: the next strong opposite call · in profit after fees with the 5 s slope no longer going its way/.test(document.getElementById('auto-exits').textContent)`), 'exits text with take');
    assert(await state(`document.getElementById('guard').dataset.state`) === 'idle', 'paper auto touched the guard');
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="off"]')`);
    await until(async () => /Auto stopped: you switched it off/.test(await status()), 'switched off');
    assert(await mode() === 'off', 'did not switch off');
    await trustedClick(scalp, `document.querySelector('input[name="auto-opposite"][value="off"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-take"][value="off"]')`);
    return start;
  });

  // The test profile has no native host. Substitute only the read-only scan and leave all ordinary messages intact.
  const sniperFixture = `(() => {
    const send = chrome.runtime.sendMessage;
    window.__sniper = { expired: false, restore: () => { chrome.runtime.sendMessage = send; delete window.__sniper; } };
    chrome.runtime.sendMessage = function (request, ...args) {
      if (request?.type !== 'soltuiCall' || request.command !== 'scalp.sniper') return send.call(this, request, ...args);
      const { asset, step } = request.params;
      if (window.__sniper.gap) return Promise.resolve({ result: { ok: false,
        error: { code: 'insufficient_history', message: 'provider diagnostic' } } });
      const close = Math.floor(Date.now() / (step * 1000)) * step - (window.__sniper.expired ? step : 0);
      const rows = Array.from({ length: 25 }, (_, i) => i === 0
        ? { id: 1, name: 'Market regime switching', status: 'long', weight: 1, reason: '', net_pct: 1, trades: 1 }
        : { id: i + 1, name: 'Rule ' + (i + 1), status: 'unavailable', weight: null, reason: 'Missing feed', net_pct: null, trades: null });
      window.__sniper.request = { asset, step, expired: window.__sniper.expired, background: document.getElementById('panel-sniper').hidden };
      const v2 = { version: 2, asset, step, as_of: close, day: close - close % 86400,
        status: 'long', reason: 'Trend confirmed', weight: 0.5, regime: 'Strong uptrend', btc: 1, breadth: 4,
        trend: true, switch: false, breakout: false, pulse: true,
        metrics: { rsi: 64, atr: 3, volume: 1.4, volatility: 60, gap: 5, stress: 4, price: 155 },
        leaders: ['ETH', 'SOL', 'BTC', 'LINK', 'LTC'].map((asset, i) => ({ asset, day: 1, week: 3 - i, month: 6, above: i < 4 })) };
      return Promise.resolve({ result: { ok: true, result: { version: 1, asset, step, source: 'Coinbase spot',
        as_of: close, expires_at: close + step, bars: 300, regime: 'Uncertain', rows, v2 } } });
    };
  })()`;
  await check('Sniper shows running paper bots on every Add button and discards an expired scan', async () => {
    const before = JSON.stringify(await clicks());
    const autoSettings = () => state(`JSON.stringify([...document.querySelectorAll('#auto input, #auto select')].map(el => [el.value, el.checked]))`);
    const original = await autoSettings();
    await state(sniperFixture);
    try {
      await trustedClick(scalp, `document.getElementById('tab-sniper')`);
      const scan = await until(() => state(`!document.getElementById('panel-sniper').hidden
        && document.querySelectorAll('#sniper-rows li').length === 25 && window.__sniper.request`), 'all 25 Sniper rules');
      assert(scan.asset === 'SOL' && scan.step === 3600, 'wrong asset or default interval');
      assert(await state(`document.querySelectorAll('#sniper-rows [data-add-rule]:enabled').length === 1`), 'missing inputs enabled a bot');
      assert(await state(`document.querySelectorAll('#sniper-v2 tbody tr').length === 5 &&
        document.querySelector('#sniper-v2 tbody th').textContent === 'ETH'`), 'wrong leading coin');
      assert(await state(`document.querySelector('#sniper-v2 .market-body').textContent.includes('Calendar paper preview')`),
        'missing calendar preview for the current hourly scan');
      for (const [rule, selector, name] of [
        [1, '#sniper-rows [data-add-rule="1"]', 'Sniper 1'],
        ['v2', '#sniper-v2 button:not([data-btc])', 'v2'],
        ['btc200', '#sniper-v2 button[data-btc]', 'BTC 200'],
      ]) {
        const id = `sniper-3600-${rule}`, row = botRow(id), add = `document.querySelector('${selector}')`;
        await trustedClick(scalp, add);
        await until(() => state(`${row}?.dataset.running === 'true' && ${row}.textContent.includes('${name}')
          && ${add}?.getClientRects().length > 0 && ${add}.textContent.includes('On · View')
          && document.getElementById('bots-count').textContent === '1 of 7 running'`), `${name} running with inline feedback`);
        assert(await state(`!${row}.querySelector('.bot-to-auto')`), `${name} can be copied to Auto`);
        assert(await state(`chrome.storage.local.get('jupiter1000xScalp').then(s => s.jupiter1000xScalp?.bots?.length === 0)`), `${name} saved as a custom Auto bot`);
        await until(async () => {
          const saved = await savedPaper();
          return saved?.snipers.length === 1 && saved.snipers[0].step === 3600 && saved.snipers[0].id === rule;
        }, `${name} saved separately`);
        await trustedClick(scalp, add);
        assert(await state(`document.activeElement === ${row} && ${row}.getClientRects().length > 0
          && !document.getElementById('panel-bots').hidden && document.getElementById('panel-sniper').hidden
          && document.querySelectorAll('#bots-table tr[data-bot-id]').length === 7`), `${name} View did not focus the existing row in Paper bots`);
        if (rule === 1) {
          await toggleBot(id);
          await openTab('sniper');
          await until(async () => (await savedPaper())?.off.includes(id) && await state(`${add}.textContent === 'Off · Start'
            && ${row}.dataset.running === 'false'`), 'stopped rule offers Start');
          await trustedClick(scalp, add);
          await until(async () => {
            const saved = await savedPaper();
            return !saved.off.includes(id) && saved.snipers.length === 1 && await state(`${row}.dataset.running === 'true'
              && ${add}.textContent === 'On · View' && document.getElementById('bots-count').textContent === '1 of 7 running'`);
          }, 'Start resumed the same rule without adding a duplicate');
          await openTab('bots');
        }
        await removeBot(id);
        await openTab('sniper');
        await until(async () => (await savedPaper())?.snipers.length === 0 && await state(`!${row}
          && ${add}?.matches(':enabled') && !${add}.textContent.includes('On')
          && document.querySelectorAll('#bots-table tr[data-bot-id]').length === 6`), `${name} removed`);
      }
      const status = await text(scalp, 'sniper-status');
      await state(`window.__sniper.expired = true`);
      await trustedClick(scalp, `document.getElementById('sniper-refresh')`);
      await until(() => state(`window.__sniper.request.expired && !document.getElementById('sniper-refresh').disabled
        && document.getElementById('sniper-status').textContent !== ${JSON.stringify(status)}
        && !document.querySelector('#sniper-v2 button:enabled')
        && !document.querySelector('#sniper-v2 .market-body').textContent.includes('Calendar paper preview')
        && !document.querySelector('#sniper-rows [data-add-rule]:enabled')`), 'expired scan removed all actions');
      await state('window.__sniper.gap = true');
      await trustedClick(scalp, `document.getElementById('sniper-refresh')`);
      await until(() => state(`document.getElementById('sniper-status').textContent.includes('100 consecutive closed 1h bars')
        && !document.getElementById('sniper-status').textContent.includes('provider diagnostic')
        && !document.querySelector('#sniper-v2 button:enabled, #sniper-rows [data-add-rule]')`),
      'gap blocks entries and has a private-safe explanation');
      await state('window.__sniper.gap = false; window.__sniper.expired = false');
      await trustedClick(scalp, `document.getElementById('sniper-refresh')`);
      await until(() => state(`document.querySelector('#sniper-v2 button:enabled') !== null
        && !document.getElementById('sniper-status').textContent.includes('100 consecutive')`), 'recovered Sniper after gap');
      assert(await autoSettings() === original && await guardState(scalp) === 'idle', 'Sniper changed Auto or the guard');
      assert(JSON.stringify(await clicks()) === before, 'Sniper pressed a Jupiter button');
      return scan;
    } finally {
      await state('window.__sniper.restore()');
      await trustedClick(scalp, `document.getElementById('tab-live')`);
      assert(await state(`document.getElementById('panel-sniper').hidden && !document.getElementById('panel-live').hidden`), 'Sniper remained visible on Live');
    }
  });

  await check('Sniper tracks live oracle swings, isolates its paper forecast and accepts optional peer quotes', async () => {
    const before = JSON.stringify(await clicks());
    const original = fixture.state.price;
    const swing = async direction => until(() => state(`(() => {
      const root = document.querySelector('#panel-sniper #price-swings');
      if (!root?.getClientRects().length || root.dataset.state !== '${direction}') return null;
      return { last: document.getElementById('swing-last').textContent,
        forming: document.getElementById('swing-forming').textContent,
        newest: document.querySelector('#swing-history tr')?.textContent };
    })()`), `Sniper swing ${direction}`);
    const paper = async () => state(`(() => {
      const panel = document.getElementById('sniper-profit');
      return { state: panel.dataset.state, visible: !!document.getElementById('profit-forecast').getClientRects().length,
        reason: document.getElementById('profit-reason').textContent, action: document.getElementById('profit-action').textContent,
        leg: document.getElementById('profit-leg').textContent, peers: document.getElementById('profit-peers').textContent };
    })()`);
    await state(sniperFixture);
    try {
      await openTab('sniper');
      assert(await state("document.getElementById('swing-threshold').value === '3'"), 'unexpected Sniper swing threshold');
      await swing('tracking');
      assert(await state(`document.querySelector('#panel-sniper #sniper-profit[data-state]')?.getClientRects().length
        && document.getElementById('profit-calendar').getClientRects().length
        && document.getElementById('profit-clock').textContent.endsWith(' ET')
        && /Follow 1000×|Quiet Saturday/.test(document.getElementById('profit-stake').textContent)
        && document.getElementById('profit-calendar-result').textContent.includes('Follow 1000×')
        && document.getElementById('profit-share').checked
        && !document.querySelector('#sniper-profit button, #sniper-profit form')`), 'paper forecast missing or interactive order controls found');
      const warmup = await paper();
      assert(!warmup.visible && warmup.state === 'waiting' && /3 bp/.test(warmup.reason), 'forecast before a confirmed turn');
      await state(`(() => {
        const peer = new BroadcastChannel('sniper-public-marks-v1'), at = Date.now() - 50;
        peer.postMessage({ symbol: 'BTC', streamStatus: 'live',
          quote: { price: 90000, exchangeMs: at, receivedMs: at + 20 },
          sourceIdentity: { symbol: 'BTC', feedId: 1, marketAddress: 'A'.repeat(32), stream: 'fixed_rate@200ms', kind: 'oracle-ohlc' } });
        peer.close();
      })()`);
      await until(() => state(`document.getElementById('profit-peers').textContent.includes('s old')`), 'extension-local BTC mark');
      const toggle = `document.getElementById('profit-share')`;
      await trustedClick(scalp, toggle, { stable: true });
      assert(await text(scalp, 'profit-peers') === 'Sharing off', 'switch did not drop peer data');
      await trustedClick(scalp, toggle, { stable: true });
      assert(await state(`${toggle}.checked`), 'could not resume cross-asset comparison');
      // At $100 the fixture wobbles by at most 0.4 bp, far below the 8 bp move.
      fixture.state.price = 100.08;
      const up = await swing('up');
      assert(/Low/i.test(up.last) && /High.*100\.0[78]/i.test(up.forming), 'missing live high or confirmed low');
      fixture.state.price = 100;
      const down = await swing('down');
      assert(/High.*100\.0[78]/i.test(down.last) && /100\.0[78]/.test(down.newest) && /Low/i.test(down.forming),
        'Sniper did not retain the confirmed high');
      // This estimator needs 30 s of contiguous live ticks, independent of the spot scan.
      await until(() => state(`document.getElementById('sniper-profit').dataset.state === 'ready'
        && document.getElementById('profit-leg').textContent === 'Down'
        && document.getElementById('profit-follow-risk').textContent.includes('% bust')
        && document.getElementById('profit-fade-net').textContent.includes('% expected net')`), 'paper estimates on the down leg', 35_000);
      const estimate = await paper();
      assert(estimate.visible, 'paper estimates were hidden after the down leg');
      if (OUT) {
        const clip = await state(`(() => {
          const box = document.getElementById('sniper-profit').getBoundingClientRect();
          return { x: box.left + scrollX, y: box.top + scrollY, width: box.width, height: box.height, scale: 1 };
        })()`);
        const shot = await browser.call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip }, scalp.sessionId);
        fs.writeFileSync(path.join(OUT, 'sniper-paper.png'), Buffer.from(shot.data, 'base64'));
      }
      await setSelect('swing-threshold', '20');
      const reset = await swing('tracking');
      assert(!/100\.0[78]/.test(reset.last + reset.newest), 'threshold change mixed swing histories');
      const afterReset = await paper();
      assert(afterReset.visible && afterReset.leg === 'Down', 'changing the chart threshold reset the independent 3 bp model');
      assert(await guardState(scalp) === 'idle' && JSON.stringify(await clicks()) === before, 'swing display affected trading controls');
      return { up, down, reset, warmup, estimate, afterReset };
    } finally {
      fixture.state.price = original;
      await state('window.__sniper.restore()');
      await setSelect('swing-threshold', '3');
      await openTab('live');
    }
  });

  await check('arming needs a trusted click and valid levels, in price or in basis points', async () => {
    await setInput(scalp, 'guard-tp', '5');
    await ev(scalp, `document.getElementById('guard-arm').click()`);
    await sleep(300);
    assert(await guardState(scalp) === 'idle', 'a scripted click armed the guard');
    assert(/at 100\.0500/.test(await text(scalp, 'guard-tp-note')), `bp level not priced: ${await text(scalp, 'guard-tp-note')}`);
    await setInput(scalp, 'guard-tp', '');
    await setInput(scalp, 'guard-sl', '12');
    await trustedClick(scalp, `document.getElementById('guard-arm')`);
    await until(() => state(`/beyond the bust price/.test(document.getElementById('guard-errors').textContent)`), 'beyond-bust error');
    // A price typed while the fields are read as distances is refused, not read as 100.05 bp.
    await setInput(scalp, 'guard-sl', '');
    await setInput(scalp, 'guard-tp', '100.05');
    await trustedClick(scalp, `document.getElementById('guard-arm')`);
    await until(() => state(`/looks like a price/.test(document.getElementById('guard-errors').textContent) && /Looks like a price/.test(document.getElementById('guard-tp-note').textContent)`), 'price typed as a distance is flagged');
    assert(await guardState(scalp) === 'idle' && await text(scalp, 'guard-tp-unit') === '(bp from entry)', 'a price-like distance armed the guard');
    await setSelect('guard-unit', 'price');
    assert(await text(scalp, 'guard-tp-unit') === '(price)', 'the field does not show its unit');
    await setInput(scalp, 'guard-sl', '');
    await setInput(scalp, 'guard-tp', '99.5');
    await trustedClick(scalp, `document.getElementById('guard-arm')`);
    await until(() => state(`/above the current price/.test(document.getElementById('guard-errors').textContent)`), 'wrong-side error');
    assert(await guardState(scalp) === 'idle', 'an invalid level armed the guard');
    await setSelect('guard-unit', 'bp');
    await setInput(scalp, 'guard-tp', '7');
    await trustedClick(scalp, `document.querySelector('.chips [data-clear="both"]')`);
    assert(await state(`document.getElementById('guard-tp').value === '' && document.getElementById('guard-sl').value === ''`), 'No TP/SL did not clear both fields');
    await trustedClick(scalp, `document.querySelector('.chips [data-sl="0.5"]')`);
    assert(await state(`document.getElementById('guard-sl').value`) === '4.90', 'half way to bust is not 4.90 bp at 1,000×');
    return { note: await text(scalp, 'guard-sl-note') };
  });

  await check('alert-only mode reports the level and presses nothing', async () => {
    await setInput(scalp, 'guard-sl', '');
    await setInput(scalp, 'guard-tp', '5');
    await trustedClick(scalp, `document.getElementById('guard-arm')`);
    await until(async () => await guardState(scalp) === 'armed', 'armed');
    // A watched live position holds the auto-reload back: the window renews a heartbeat while the guard is armed.
    const beats = () => state(`chrome.storage.session.get(null).then(items => Object.entries(items).filter(([key]) => key.startsWith('liveWatch:')).map(([, value]) => value))`);
    await until(async () => (await beats()).some(beat => beat.symbol === 'SOL' && /take profit or stop loss/.test(beat.what) && Math.abs(Date.now() - beat.atMs) < 20_000), 'the armed watch writes a live-watch heartbeat');
    fixture.state.price = 100.07;
    await until(async () => await guardState(scalp) === 'alerted', 'alerted');
    // Alerted, nothing is watched any more: the heartbeat goes, so an update can load.
    await until(async () => (await beats()).length === 0, 'the heartbeat is removed once nothing live is watched');
    await sleep(1500);
    const counted = await clicks();
    assert(counted.close === 0 && counted.all === 0, `alert mode pressed a button: ${JSON.stringify(counted)}`);
    assert(/Alert only: nothing was pressed/.test(await text(scalp, 'guard-status')), 'status does not say nothing was pressed');
    fixture.state.price = 100;
    return counted;
  });

  await check('close mode waits out the minimum-hold lock, presses the row’s own Close once, and confirms when the row leaves', async () => {
    await sleep(1200);
    await trustedClick(scalp, `document.querySelector('input[name="guard-mode"][value="close"]')`);
    await setInput(scalp, 'guard-tp', '5');
    await setInput(scalp, 'guard-sl', '5');
    await trustedClick(scalp, `document.getElementById('guard-arm')`);
    await until(async () => await guardState(scalp) === 'armed', 'armed in close mode');
    assert(/will press Close/.test(await text(scalp, 'guard-badge')), 'badge does not show close mode');
    fixture.state.price = 100.07;
    await until(async () => await guardState(scalp) === 'triggered', 'triggered');
    await sleep(1500);
    assert((await clicks()).close === 0, 'pressed while the page still showed the hold countdown');
    await ev(portal, 'window.__unlock()');
    await until(async () => (await clicks()).close === 1, 'one press');
    await until(async () => await guardState(scalp) === 'closed', 'closed', 20_000);
    await sleep(2500);
    const counted = await clicks();
    assert(counted.close === 1 && counted.all === 0 && counted.share === 0, `unexpected presses: ${JSON.stringify(counted)}`);
    fixture.state.price = 100;
    return { counted, status: await text(scalp, 'guard-status') };
  });

  await check('an armed guard with a stale price says it is not protected and presses nothing', async () => {
    await ev(portal, `window.__addRow('Close', false)`);
    await sleep(1500);
    await until(() => state(`document.getElementById('guard-position').options.length === 1 && !document.getElementById('guard-arm').hidden && !document.getElementById('guard-arm').disabled`), 'position listed again');
    await setInput(scalp, 'guard-tp', '');
    await setInput(scalp, 'guard-sl', '5');
    await trustedClick(scalp, `document.getElementById('guard-arm')`);
    await until(async () => await guardState(scalp) === 'armed', 'armed');
    fixture.state.quotes = false;
    fixture.state.price = 99.9;
    await until(() => state(`document.getElementById('guard').hasAttribute('data-unprotected') && /NOT PROTECTED/.test(document.getElementById('guard-status').textContent)`), 'unprotected warning', 12_000);
    assert((await clicks()).close === 1, 'a stale price pressed Close');
    fixture.state.price = 100;
    fixture.state.quotes = true;
    await until(() => state(`!document.getElementById('guard').hasAttribute('data-unprotected')`), 'protection restored', 30_000);
    await trustedClick(scalp, `document.getElementById('guard-disarm')`);
    await until(async () => await guardState(scalp) === 'idle', 'disarmed');
    return { clicks: await clicks() };
  });

  await check('a scripted press does nothing; one real press of Long sets three quarters from the page’s Max, presses Long once, and arms the levels from the real entry', async () => {
    await ev(portal, `document.getElementById('rows').innerHTML = ''`);
    await until(() => state(`document.getElementById('guard-position').options.length === 0`), 'no position listed');
    await trustedClick(scalp, `document.querySelector('input[name="entry-size"][value="0.75"]')`);
    await setInput(scalp, 'guard-tp', '5');
    await setInput(scalp, 'guard-sl', '5');
    await ev(scalp, `document.getElementById('entry-long').click()`);
    await sleep(400);
    const scripted = await clicks();
    assert(scripted.long === 0 && scripted.quick.length === 0 && await state(`document.getElementById('entry-status').dataset.state`) === 'idle', `a scripted press started an entry: ${JSON.stringify(scripted)}`);
    assert(await ev(portal, `document.querySelector('[data-side="long"]').disabled`), 'the page’s own Long should still be disabled: nothing has set an amount');
    await trustedClick(scalp, `document.getElementById('entry-long')`);
    await until(async () => (await clicks()).long === 1, 'one Long press on the page');
    await until(async () => await guardState(scalp) === 'armed', 'levels armed from the new position', 20_000);
    const counted = await clicks();
    assert(JSON.stringify(counted.quick) === '["quick-max"]' && JSON.stringify(counted.amounts) === '["11.85264"]', `size not three quarters of Max: ${JSON.stringify(counted)}`);
    assert(counted.long === 1 && counted.short === 0, 'more than one side press');
    const seen = await state(`({ status: document.getElementById('entry-status').textContent, guard: document.getElementById('guard-status').textContent, option: document.getElementById('guard-position').selectedOptions[0]?.textContent, badge: document.getElementById('guard-badge').textContent })`);
    assert(/entry \$100\.0100/.test(seen.option) && /TP 100\.06\d* · SL 99\.95\d*/.test(seen.guard), `levels not taken from the real entry: ${JSON.stringify(seen)}`);
    assert(/will press Close/.test(seen.badge) && /Opened long\. Levels armed/.test(seen.status), JSON.stringify(seen));
    // A live take profit or stop loss does not lock the buttons; the window says the next position would open without levels.
    assert(!(await state(`document.getElementById('entry-long').disabled || document.getElementById('entry-short').disabled`)), 'Long or Short is disabled while a guard is live');
    assert(/opens without levels/.test(await text(scalp, 'entry-status')) || /Opened long/.test(seen.status), 'the window does not say what a live guard means for a new entry');
    fixture.state.price = 100.08;
    await until(async () => (await clicks()).close === 2, 'the take profit closed the new position', 20_000);
    await until(async () => await guardState(scalp) === 'closed', 'closed', 20_000);
    fixture.state.price = 100;
    return { counted, seen };
  });

  await check('with “No TP/SL”, Short opens in one press with nothing armed; other modes are refused', async () => {
    await until(() => state(`document.getElementById('guard-position').options.length === 0`), 'position gone', 10_000);
    await sleep(5200); // the bridge refuses a second entry within five seconds of the last
    await trustedClick(scalp, `document.querySelector('.chips [data-clear="both"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="entry-size"][value="0.5"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="entry-leverage"][value="500"]')`);
    await trustedClick(scalp, `document.getElementById('entry-short')`);
    await until(async () => (await clicks()).short === 1, 'one Short press');
    await until(() => state(`/Opened short\. No take profit or stop loss is armed/.test(document.getElementById('entry-status').textContent)`), 'opened without levels', 20_000);
    const counted = await clicks();
    assert(counted.quick.at(-1) === 'quick-half' && counted.amounts.at(-1) === '7.90176' && counted.long === 1, `unexpected presses: ${JSON.stringify(counted)}`);
    assert(JSON.stringify(counted.leverage) === '["500×"]', `the 500× preset was not pressed exactly once: ${JSON.stringify(counted.leverage)}`);
    assert(/500× short/.test(await state(`document.getElementById('guard-position').selectedOptions[0]?.textContent ?? ''`)), 'the position opened at 500× was not adopted');
    assert(await guardState(scalp) === 'closed' || await guardState(scalp) === 'idle', 'a guard was armed with no levels');
    await ev(portal, `document.getElementById('mode').textContent = 'Blitz'`);
    // Outside Classic the buttons stay pressable; the button's hint says a press would not go through, and a press reaches nothing.
    await until(() => state(`!document.getElementById('entry-long').disabled && /^Switch the Jupiter page to Classic mode/.test(document.getElementById('entry-long').title)`), 'refusal outside Classic shown on the button');
    await sleep(5200); // clear of the bridge's own five seconds between entries, so only the mode stands in the way
    await trustedClick(scalp, `document.getElementById('entry-long')`);
    await sleep(600);
    const after = await clicks();
    assert(after.long === counted.long && after.short === counted.short && after.quick.length === counted.quick.length, `an entry reached the page outside Classic: ${JSON.stringify(after)}`);
    assert(/Switch the Jupiter page to Classic mode/.test(await text(scalp, 'guard-errors')), 'the refusal outside Classic is not explained after the press');
    await ev(portal, `document.getElementById('mode').textContent = 'Classic'`);
    return counted;
  });

  await check('an exact dollar amount: $4 is refused before anything is pressed; $5 is typed into the page and Long is pressed once', async () => {
    await ev(portal, `document.getElementById('rows').innerHTML = ''`);
    await until(() => state(`document.getElementById('guard-position').options.length === 0`), 'no position listed', 10_000);
    await sleep(5200); // the bridge refuses a second entry within five seconds of the last
    const before = await clicks();
    // Typing a figure chooses $.
    await setInput(scalp, 'entry-usd', '4');
    assert(await state(`document.querySelector('input[name="entry-size"]:checked').value`) === 'usd', 'typing a dollar figure did not choose $');
    await trustedClick(scalp, `document.getElementById('entry-long')`);
    await until(() => state(`/from \\$5 to \\$100,000/.test(document.getElementById('guard-errors').textContent)`), '$4 refused');
    await sleep(400);
    const refused = await clicks();
    assert(refused.long === before.long && refused.amounts.length === before.amounts.length, `$4 reached the page: ${JSON.stringify(refused)}`);
    await setInput(scalp, 'entry-usd', '5');
    await until(() => state(`/opens \\$5 at/.test(document.getElementById('entry-status').textContent)`), 'ready line names $5');
    await trustedClick(scalp, `document.getElementById('entry-long')`);
    // Jupiter's public list now shows the new $5 position, under the owner's wallet.
    mine.openedAt = Math.floor(Date.now() / 1000);
    try { await until(async () => (await clicks()).long === before.long + 1, 'one Long press on the page'); }
    catch (error) { throw new Error(`${error.message}: ${JSON.stringify(await state(`({ status: document.getElementById('entry-status').textContent, errors: document.getElementById('guard-errors').textContent, log: [...document.querySelectorAll('#guard-log li')].slice(-4).map(li => li.textContent) })`))}`); }
    const counted = await clicks();
    assert(counted.amounts.at(-1) === '5' && counted.quick.length === before.quick.length, `not $5, or a size button was pressed: ${JSON.stringify(counted)}`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.entryUsd + '|' + stored.jupiter1000xScalp?.entrySize)`)) === '5|usd', 'the dollar figure and the choice of $ are remembered');
    await until(() => state(`document.getElementById('guard-position').options.length === 1`), 'the $5 position listed', 20_000);
    // The stand-in unlocks the row's Close 1.5 s after listing it; take the row away only after that, or its timer finds no row.
    await until(() => ev(portal, `document.querySelector('#rows .row-close')?.textContent === 'Close'`), 'the $5 position unlocked', 10_000);
    // The window matched it in the positions list and learned the wallet.
    await until(() => state(`/for wallet EMTK…8myV, learned/.test(document.getElementById('trades-wallet').textContent)`), 'wallet learned from the $5 position', 15_000);
    await ev(portal, `document.getElementById('rows').innerHTML = ''`);
    mine.closed = true;
    // Closed by hand: a 'hand' row, then its real result from the history (+$1.52 on $5, 30.4%), marked ✓.
    await until(() => state(`(() => { const row = document.querySelector('#trades-table tbody tr'); return row && row.cells[2].textContent === 'hand' && row.cells[10].textContent === '+30.40 ✓' && row.cells[5].textContent === '100.03 ✓'; })()`), 'the hand trade got its real result', 30_000);
    assert(await state(`document.getElementById('trades-totals').textContent.includes('Live and hand, real: 1 of 1 made money, +$1.52 on $5.00 put up (+30.4%)')`), 'real totals');
    // The press was timed against the block it landed in, kept, and offered as the paper open delay.
    await until(() => state(`/Your live presses landed -?[0-9.]+ s after the press \\(median of 1;/.test(document.getElementById('fill-delay-text').textContent) && !document.getElementById('fill-delay-use').hidden`), 'fill delay measured', 15_000);
    assert(await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => stored.jupiter1000xScalp?.fills?.length === 1 && Number.isFinite(stored.jupiter1000xScalp.fills[0].blockS))`), 'fill delay kept');
    // A press made on the Jupiter page itself (a trusted click on its own Long) reaches the window to be timed too.
    await ev(portal, `(() => { const a = document.getElementById('degen-amount'); if (!(Number(a.value) > 0)) { a.value = '5'; a.dispatchEvent(new Event('input', { bubbles: true })); } })()`);
    await trustedClick(portal, `document.querySelector('[data-side="long"]')`);
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalpLog').then(stored => (stored.jupiter1000xScalpLog ?? []).some(row => row.event === 'page-press' && row.side === 'long'))`)) === true, 'a press on the page reaches the window', 15_000);
    await trustedClick(scalp, `document.querySelector('input[name="entry-size"][value="0.25"]')`);
    // A share is not remembered: back on a quarter, the choice of $ is forgotten.
    await until(async () => (await state(`chrome.storage.local.get('jupiter1000xScalp').then(stored => String(stored.jupiter1000xScalp?.entrySize))`)) === 'null', 'a share is not remembered');
    return { amount: counted.amounts.at(-1) };
  });

  await check('the slope ladder shows a running accuracy gauge once calls settle', async () => {
    const cell = await until(() => state(`(() => { const td = document.querySelector('#slopes tbody tr td.hit'); return /[0-9]+% · [0-9]+/.test(td.textContent) ? { text: td.textContent, width: td.querySelector('.gauge i').style.width, title: td.title } : null; })()`), 'a settled 5s slope call', 60_000);
    assert(/matched the move over the next 30 seconds/.test(cell.title), 'the gauge does not explain itself');
    return cell;
  });

  await check('every tile shows its own running hit rate at each interval', async () => {
    const seen = await until(() => state(`(() => { const tiles = [...document.querySelectorAll('.tile')]; const cells = tiles.map(tile => [...tile.querySelectorAll('.hits i')].map(cell => cell.textContent));
      return cells.length === 16 && cells.every(row => row.length === 6) && /^[0-9]+$/.test(cells[0][0]) && /^[0-9]+$/.test(cells[0][2])
        ? { impulse: cells[0], name: tiles[0].querySelector('.name').textContent, title: tiles[0].querySelector('.hits i').title, late: cells[0][5] } : null; })()`), 'settled hit rates on the first tile', 60_000);
    // The first tile is a momentum reading; which window it uses is the switch rule's choice (a ★ marks a switched one).
    assert(/^Momentum [0-9]+s( ★)?$/.test(seen.name) && new RegExp(`^5s: following ${seen.name.replace(' ★', '')} was right [0-9]+% of the time over the next 5s`).test(seen.title), `a hit-rate cell does not explain itself: ${seen.name}: ${seen.title}`);
    assert(seen.late === '·', 'the 5 minute interval showed a rate before five minutes had passed');
    return seen;
  });

  if (FULL) await check('after the warm-up the grid makes a call and draws the 30 second range', async () => {
    await until(() => ev(scalp, `document.getElementById('call').dataset.tier !== 'warming'`), 'call ready', 120_000);
    const state = await ev(scalp, `({ tier: document.getElementById('call').dataset.tier, direction: document.getElementById('call').dataset.direction, text: document.getElementById('call-text').textContent, detail: document.getElementById('call').title, meta: document.getElementById('call-meta').textContent, warm: document.querySelectorAll('.tile[data-vote=warming]').length, count: document.getElementById('tiles-count').textContent, title: document.title })`);
    assert(state.warm === 0 && ['strong', 'lean', 'mixed'].includes(state.tier), JSON.stringify(state));
    assert(/replayed without looking ahead/.test(state.detail) && /separate short live check/.test(state.detail) && /weighs each of the sixteen readings/.test(state.detail), 'the hover text does not state the measured hit rate, the untouched check and the weighting');
    assert(/weighted [+−]?[0-9]+% · recorded [0-9.]+% · live check [0-9.]+% ± [0-9.]+/.test(state.meta), `the line under the call lacks its numbers: ${state.meta}`);
    return state;
  });

  // Slow: it waits for the grid to warm up, then steers the price into a strong call and out of it.
  if (FULL) await check('Live auto opens on the next strong call and closes at the first reversal, pressing only the page’s own buttons', async () => {
    const ramp = async (step, done, ms) => {
      for (const end = Date.now() + ms; Date.now() < end;) { fixture.state.price += step; if (await done()) return true; await sleep(1000); }
      return false;
    };
    await ev(portal, `document.getElementById('rows').innerHTML = ''`);
    await until(() => state(`document.getElementById('guard-position').options.length === 0`), 'no position listed');
    await trustedClick(scalp, `document.querySelector('.chips [data-clear="both"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="entry-size"][value="0.5"]')`);
    // No stop loss and no take profit: the closing signal is the only exit, so a Close can only come from it.
    // A 20 second timeframe, so the live path is exercised off the default.
    await setSelect('timeframe', '20');
    await until(() => state(`/over 20 s/.test(document.getElementById('move-text').textContent)`), 'timeframe 20');
    await trustedClick(scalp, `document.querySelector('input[name="auto-reversal"][value="on"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="live"]')`);
    await until(() => state(`document.getElementById('auto').dataset.state === 'live'`), 'live started');
    const before = await clicks();
    assert(await ramp(0.03, async () => (await clicks()).long > before.long, 150_000), 'auto never pressed Long on a rising price');
    await until(async () => await autoWatchState(scalp) === 'armed', 'the new trade is watched', 20_000);
    assert(!['armed', 'triggered', 'clicked'].includes(await guardState(scalp)), 'Auto’s trade took the Order box’s watch');
    await until(() => state(`/LIVE: long open/.test(document.getElementById('auto-status').textContent)`), 'auto shows the trade open');
    const opened = await state(`({ auto: document.getElementById('auto-status').textContent, entry: document.getElementById('entry-status').textContent, guard: document.getElementById('guard-status').textContent })`);
    assert(/LIVE: long open/.test(opened.auto) && /Opened long/.test(opened.entry), JSON.stringify(opened));
    const mid = await clicks();
    assert(mid.long === before.long + 1 && mid.short === before.short && mid.close === before.close, `more than one press: ${JSON.stringify(mid)}`);
    assert(await ramp(-0.03, async () => (await clicks()).close > before.close, 150_000), 'auto never pressed Close on a falling price');
    await until(async () => await autoWatchState(scalp) === 'closed', 'closed', 30_000);
    const after = await clicks();
    assert(after.close === before.close + 1 && after.all === before.all && after.long === mid.long, `presses: ${JSON.stringify(after)}`);
    await until(() => state(`/Results: [01] of 1 up/.test(document.getElementById('auto-status').textContent) && /Trades 1\\/3/.test(document.getElementById('auto-status').textContent)`), 'the result is recorded');
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="off"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="auto-reversal"][value="off"]')`);
    await setSelect('timeframe', '30');
    fixture.state.price = 100;
    return { opened, after };
  });

  await check('while a live Auto trade is open, a hand Short opens with its own take profit and stop loss, and each level closes only its own position', async () => {
    const watch = () => state(`({ hand: document.getElementById('guard').dataset.state, handText: document.getElementById('guard-status').textContent, auto: document.getElementById('auto-watch').dataset.state,
      autoText: document.getElementById('auto-watch').textContent, status: document.getElementById('auto-status').textContent, entry: document.getElementById('entry-status').textContent,
      options: [...document.getElementById('guard-position').options].map(option => option.textContent) })`);
    const push = () => ev(portal, `window.__px = ${fixture.state.price.toFixed(4)}`);
    await ev(portal, `document.getElementById('rows').innerHTML = ''; window.__multi = true`);
    try {
    await until(() => state(`document.getElementById('guard-position').options.length === 0`), 'no position listed');
    await sleep(5200); // the bridge refuses a second entry within five seconds of the last
    // Auto has no closing rule, only its own levels. The hand trade has the Order box's, which press Close.
    for (const name of ['reversal', 'opposite', 'second', 'take']) await trustedClick(scalp, `document.querySelector('input[name="auto-${name}"][value="off"]')`);
    await setInput(scalp, 'auto-tp', '8'); await setInput(scalp, 'auto-sl', '8');
    await setInput(scalp, 'guard-tp', '5'); await setInput(scalp, 'guard-sl', '5');
    await trustedClick(scalp, `document.querySelector('input[name="guard-mode"][value="close"]')`);
    assert(/Auto’s stop loss 8 bp/.test(await text(scalp, 'auto-exits')) && !/live only/.test(await text(scalp, 'auto-exits')), `exits do not name Auto’s own stop loss: ${await text(scalp, 'auto-exits')}`);
    // The results line counts the whole session (an earlier live run may be in it); the trade count restarts with each run.
    const [, winsBefore = '0', doneBefore = '0'] = /Results: ([0-9]+) of ([0-9]+) up/.exec(await text(scalp, 'auto-status')) ?? [];
    await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="live"]')`);
    await until(() => state(`document.getElementById('auto').dataset.state === 'live'`), 'live started on Auto’s stop loss alone');
    assert(await state(`document.getElementById('auto-tp').disabled && document.getElementById('auto-sl').disabled`), 'Auto’s levels can change under a running auto');
    const before = await clicks();
    await push();
    for (const end = Date.now() + 150_000; (await clicks()).long === before.long && Date.now() < end;) { fixture.state.price += 0.03; await push(); await sleep(1000); }
    assert((await clicks()).long === before.long + 1, 'auto never pressed Long on a rising price');
    await until(async () => await autoWatchState(scalp) === 'armed', 'Auto’s trade watched with its own levels', 20_000);
    const autoOpen = await watch();
    const [, autoTp, autoSl] = /TP ([0-9.]+) · SL ([0-9.]+) · will press Close/.exec(autoOpen.autoText) ?? [];
    assert(autoTp && autoSl && !['armed', 'triggered', 'clicked'].includes(autoOpen.hand) && /LIVE: long open/.test(autoOpen.status), `Auto’s trade not on its own watch: ${JSON.stringify(autoOpen)}`);
    // The hand call, made while Auto's trade runs.
    await sleep(5200);
    const p = fixture.state.price;
    await push();
    await trustedClick(scalp, `document.getElementById('entry-short')`);
    await until(async () => (await clicks()).short === before.short + 1, 'one Short press');
    await until(async () => await guardState(scalp) === 'armed', 'the hand Short armed with the Order box’s levels', 20_000);
    const both = await watch();
    const [, handTp, handSl] = /TP ([0-9.]+) · SL ([0-9.]+)/.exec(both.handText) ?? [];
    const near = (a, b) => Math.abs(Number(a) - b) < 1e-6 * b;
    assert(near(handTp, p * (1 - 5e-4)) && near(handSl, p * (1 + 5e-4)), `hand levels not from its own entry ${p}: ${JSON.stringify(both)}`);
    assert(both.auto === 'armed' && /LIVE: long open/.test(both.status) && /Opened short\. Levels armed/.test(both.entry), `both not watched: ${JSON.stringify(both)}`);
    assert(both.options.length === 2 && both.options.some(option => /long .*Auto’s trade/.test(option)) && both.options.some(option => /short/.test(option) && !/Auto/.test(option)), JSON.stringify(both.options));
    // The hand take profit: price falls 6 bp. Auto's long is still inside its own 8 bp stop.
    fixture.state.price = p * (1 - 6e-4);
    await until(async () => (await clicks()).close === before.close + 1, 'the hand take profit pressed Close', 20_000);
    await until(async () => await guardState(scalp) === 'closed', 'the hand Short closed', 20_000);
    const handDone = await watch();
    assert(handDone.auto === 'armed' && handDone.options.length === 1 && /long/.test(handDone.options[0]) && /LIVE: long open/.test(handDone.status), `Auto’s trade was touched: ${JSON.stringify(handDone)}`);
    // Auto's own take profit then closes Auto's trade.
    fixture.state.price = Number(autoTp) + 0.02;
    await until(async () => (await clicks()).close === before.close + 2, 'Auto’s take profit pressed Close', 20_000);
    await until(async () => await autoWatchState(scalp) === 'closed', 'Auto’s trade closed', 30_000);
    const recorded = `Results: ${Number(winsBefore) + 1} of ${Number(doneBefore) + 1} up`;
    await until(() => state(`/Trades 1\\/3/.test(document.getElementById('auto-status').textContent) && document.getElementById('auto-status').textContent.includes(${JSON.stringify(recorded)})`), 'Auto’s result is recorded');
    const after = await clicks();
    assert(after.close === before.close + 2 && after.all === before.all && after.long === before.long + 1 && after.short === before.short + 1, `presses: ${JSON.stringify(after)}`);
    return { autoOpen: autoOpen.autoText, hand: both.handText, after };
    } finally {
      // Whatever happened, leave nothing running for the checks after this one.
      if (await state(`document.querySelector('input[name="auto-mode"]:checked').value`) !== 'off') await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="off"]')`);
      await setInput(scalp, 'auto-tp', ''); await setInput(scalp, 'auto-sl', '');
      await trustedClick(scalp, `document.querySelector('.chips [data-clear="both"]')`);
      await ev(portal, `window.__multi = false; document.getElementById('rows').innerHTML = ''`);
      fixture.state.price = 100;
      await until(() => state(`!['armed', 'triggered', 'clicked'].includes(document.getElementById('guard').dataset.state)`), 'the hand watch let go', 15_000).catch(() => {});
      if (await state(`!document.getElementById('auto-watch-stop').hidden`)) await trustedClick(scalp, `document.getElementById('auto-watch-stop')`);
    }
  });

  const hasBotTrade = () => state(`chrome.storage.local.get('jupiter1000xScalpTrades.SOL').then(s =>
    s['jupiter1000xScalpTrades.SOL']?.some(r => r.bot?.startsWith('A · ') && r.mode === 'paper' && r.closeAt && Number.isFinite(r.netPct)))`);
  await check('Paper closes at Auto’s own stop loss and bot A independently records a paper trade without touching the page', async () => {
    try {
      const before = await clicks();
      await openTab('bots');
      await toggleBot('suite-1');
      await until(async () => await state(`${botRow('suite-1')}.dataset.running === 'true'`)
        && (await savedPaper())?.off.includes('suite-1') === false, 'bot A running and saved');
      await openTab('live');
      assert(await state(`document.getElementById('auto').dataset.state === 'off'`), 'bot A changed Auto mode');
      for (const name of ['reversal', 'opposite', 'second', 'take']) await trustedClick(scalp, `document.querySelector('input[name="auto-${name}"][value="off"]')`);
      await setInput(scalp, 'auto-tp', '10'); await setInput(scalp, 'auto-sl', '4.95');
      const exitsLine = await text(scalp, 'auto-exits');
      assert(/Auto’s stop loss 4\.95 bp · Auto’s take profit 10 bp/.test(exitsLine) && !/live only/.test(exitsLine), `exits: ${exitsLine}`);
      await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="paper"]')`, { stable: true });
      assert(await state(`document.getElementById('auto').dataset.state === 'paper'`),
        `Paper did not start on Auto’s stop loss: ${await text(scalp, 'auto-status')}`);
      assert(await state(`document.getElementById('auto-tp').disabled && document.getElementById('auto-sl').disabled`), 'Auto’s levels can change under a paper run');
      for (const end = Date.now() + 150_000; !/Paper: long (pressed|open)/.test(await text(scalp, 'auto-status')) && Date.now() < end;) { fixture.state.price += 0.03; await sleep(1000); }
      await until(async () => /Paper: long open from/.test(await text(scalp, 'auto-status')), 'the paper long started', 20_000);
      const open = await text(scalp, 'auto-status'), entryPx = Number(/open from ([0-9.]+)/.exec(open)?.[1]);
      assert(entryPx > 0 && /take profit 10 bp, stop loss 4\.95 bp/.test(open), `paper trade without Auto’s levels: ${open}`);
      await until(() => state(`/Paper trade watched: TP [0-9.]+ · SL [0-9.]+ · will press Close, as live\./.test(document.getElementById('auto-watch').textContent)`), 'the paper trade watched with Auto’s levels');
      // 6 bp against: past the 4.95 bp stop, inside the 9.8 bp bust at 1,000x.
      fixture.state.price = entryPx * (1 - 6e-4);
      await until(() => state(`/closing \\(stop loss\\)/.test(document.getElementById('auto-status').textContent) && /Paper trade: Stop loss at/.test(document.getElementById('auto-watch').textContent)`), 'the stop pressed Close', 20_000);
      const store = JSON.stringify(`jupiter1000xScalpTrades.${'SOL'}`);
      await until(() => state(`chrome.storage.local.get(${store}).then(stored => { const r = (stored[${store}] ?? []).findLast(r => !r.bot); return r?.mode === 'paper' && r.reason === 'stopLoss' && r.stopLossBps === 4.95 && r.takeProfitBps === 10 && r.closeSignalAt !== null && r.closePressAt >= r.holdEndsAt; })`),
        'the paper trade closed at its stop, pressed no sooner than the hold ended, and was recorded', 40_000);
      // Bot A has no stop loss. Cross its simulated liquidation price if
      // it has not already closed at a reversal, then check the saved row.
      fixture.state.price = entryPx * 0.997;
      await until(hasBotTrade, 'an independently saved paper trade tagged with bot A', 15_000);
      const after = await clicks();
      assert(JSON.stringify(after) === JSON.stringify(before), `paper pressed the page: ${JSON.stringify({ before, after })}`);
      return { open, entryPx };
    } finally {
      await openTab('bots');
      await trustedClick(scalp, `document.getElementById('bots-stop')`);
      await openTab('live');
      if (await state(`document.querySelector('input[name="auto-mode"]:checked').value`) !== 'off') await trustedClick(scalp, `document.querySelector('input[name="auto-mode"][value="off"]')`);
      await setInput(scalp, 'auto-tp', ''); await setInput(scalp, 'auto-sl', '');
      fixture.state.price = 100;
    }
  });

  // Inspect the actual rendered names, numeric results and controls. A table
  // can fit inside its container while individual cells still clip each other.
  function measureBotLayout() {
    const panel = document.getElementById('panel-bots'), bounds = panel.getBoundingClientRect();
    const rows = panel.querySelectorAll('#bots-table tr[data-bot-id]'), issues = [];
    const clipped = el => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1;
    for (const el of [panel, ...panel.querySelectorAll('#bots-table, #bot-trades, #bots-start, #bots-stop, #bots-add')]) {
      if (!el.getClientRects().length || clipped(el)) issues.push(el.id);
    }
    for (const row of rows) {
      const seen = [];
      if (!row.querySelector('[data-metric="trades"]') || !row.querySelector('[data-metric="net"]')) issues.push(row.dataset.botId + ' missing results');
      for (const el of row.querySelectorAll('.bot-name, [data-metric], button:not([hidden])')) {
        const r = el.getBoundingClientRect(), name = row.dataset.botId + ' ' + (el.dataset.metric || el.textContent);
        if (!el.getClientRects().length || !r.width || !r.height || clipped(el)
          || r.left < bounds.left - 1 || r.right > bounds.right + 1) issues.push(name);
        for (const prev of seen) {
          if (!prev.el.contains(el) && r.left < prev.r.right - 1 && prev.r.left < r.right - 1
            && r.top < prev.r.bottom - 1 && prev.r.top < r.bottom - 1) issues.push(name + ' overlaps ' + prev.name);
        }
        seen.push({ el, r, name });
      }
    }
    const top = document.querySelector('.tabs').getBoundingClientRect().top;
    return { viewport: innerWidth, names: panel.querySelectorAll('#bots-table tr[data-bot-id] .bot-name').length,
      rows: rows.length, issues, clip: { x: bounds.left + scrollX, y: top + scrollY, width: bounds.width, height: bounds.bottom - top, scale: 1 } };
  }
  await check('Paper bots shows outcomes and controls without clipping or overlaps at normal and narrow widths', async () => {
    const before = JSON.stringify(await clicks()), layouts = [];
    const original = await state('({ width: innerWidth, height: innerHeight })');
    const resize = size => browser.call('Emulation.setDeviceMetricsOverride', { ...size, deviceScaleFactor: 1, mobile: false }, scalp.sessionId);
    try {
      await openTab('bots');
      await until(() => state(`document.querySelector('#bot-trades tbody tr[data-bot-id="suite-1"][data-trade-id]')?.getClientRects().length > 0`), 'visible A history');
      for (const [label, size] of [['wide', original], ['narrow', { width: 390, height: 844 }]]) {
        if (label === 'narrow') await resize(size);
        await until(() => state(`innerWidth === ${size.width}`), label + ' viewport');
        const layout = await state(`(${measureBotLayout})()`);
        layouts.push(layout);
        if (OUT) {
          const shot = await browser.call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: layout.clip }, scalp.sessionId);
          fs.writeFileSync(path.join(OUT, `paper-bots-${label}.png`), Buffer.from(shot.data, 'base64'));
        }
      }
      for (const layout of layouts) {
        assert(layout.rows === 6 && layout.names === 6 && layout.clip.width >= layout.viewport * 0.9 && !layout.issues.length,
          `paper bot layout: ${JSON.stringify(layout)}`);
      }
      assert(JSON.stringify(await clicks()) === before, 'viewing bot outcomes pressed a Jupiter button');
      return layouts;
    } finally {
      await resize(original);
      await openTab('live');
    }
  });

  await check('the Experiments tab tests every setting at every interval, shows what each tile uses, and stays out of the order panel', async () => {
    await trustedClick(scalp, `document.getElementById('tab-experiments')`);
    const seen = await until(() => state(`(() => { const board = document.getElementById('exp-board'), rows = [...board.tBodies[0].rows];
      return !document.getElementById('panel-experiments').hidden && rows.length > 70 ? { hidden: document.getElementById('panel-live').hidden, rows: rows.length,
        columns: board.tHead.rows[0].cells.length, intervals: [...board.tHead.rows[0].cells].slice(1, -1).map(th => th.textContent),
        slots: document.querySelectorAll('#exp-slots tbody tr').length, inUse: document.querySelectorAll('#exp-board tr[data-in-use]').length,
        status: document.getElementById('exp-status').textContent, rule: document.getElementById('exp-rule').value, inverse: document.getElementById('exp-inverse').value,
        kinds: document.getElementById('exp-kind').options.length, macd: rows.filter(row => /^(● )?MACD [0-9]+[/][0-9]+[/][0-9]+$/.test(row.cells[0].textContent)).length,
        inverseRows: [...document.querySelectorAll('#exp-inverse-table tbody tr')].map(tr => [tr.cells[0].textContent, tr.hasAttribute('data-in-use'), tr.cells[3].textContent]),
        inverseNote: document.getElementById('exp-inverse-note').textContent, cell: rows[0].cells[6].textContent, cellTitle: rows[0].cells[6].title,
        liveCells: document.querySelectorAll('#exp-board td[data-vote]:not(.rec):not([data-vote=warming])').length,
        says: [...document.querySelectorAll('#exp-slots tbody tr')].map(tr => tr.cells[2].textContent), rival: document.querySelector('#exp-slots tbody tr').cells[5].title, rivalText: document.querySelector('#exp-slots tbody tr').cells[5].textContent,
        switched: document.querySelectorAll('#exp-slots tr[data-tuned]').length,
        guard: getComputedStyle(document.getElementById('guard')).display, call: getComputedStyle(document.getElementById('call')).display } : null; })()`), 'the Experiments tab');
    assert(seen.hidden && seen.rows === 380 && seen.slots === 16 && seen.inUse === 16, `tab contents: ${JSON.stringify(seen)}`);
    assert(seen.macd === 123 && seen.kinds === 15, `MACD settings ${seen.macd}, kinds ${seen.kinds}`);
    assert(seen.columns === 14 && seen.intervals.join(' ') === '3s 5s 10s 15s 20s 30s 45s 1m 90s 2m 3m 5m', `intervals: ${seen.intervals}`);
    assert(/Testing 380 settings at 12 intervals/.test(seen.status) && seen.rule === 'best' && seen.inverse === 'off', `${seen.status} ${seen.rule} ${seen.inverse}`);
    // The inverse-vote experiment: both aggregates listed, the one in use marked, each with its recorded figure.
    assert(seen.inverseRows.length === 2 && seen.inverseRows[0][0] === '● Sit out' && seen.inverseRows[0][1] && seen.inverseRows[1][0] === 'Vote the other way' && !seen.inverseRows[1][1]
      && seen.inverseRows.every(row => /^[0-9.]+% · [0-9]+% of seconds$/.test(row[2])) && /betting against those afterwards was right/.test(seen.inverseNote), `inverse experiment: ${JSON.stringify(seen.inverseRows)} ${seen.inverseNote}`);
    assert(/^[0-9]+$/.test(seen.cell) && /next 30s/.test(seen.cellTitle), `a cell does not explain itself: ${seen.cellTitle}`);
    assert(seen.liveCells > 0, 'no live result replaced a recorded figure');
    assert(/highest estimate when that is at least 1 point above its own, once both have 40 independent calls’ worth \(at least 20 minutes of ticks\), and then keeps it for 30 minutes/.test(seen.rival), `the switch rule is not explained: ${seen.rival}`);
    // A new window has no settled calls, so the default rule has switched nothing yet and says what it is waiting for.
    assert(seen.rivalText.endsWith('needs more calls') && seen.switched === 0, `rule state: ${seen.rivalText}, ${seen.switched} switched`);
    // The kind filter shows one reading's settings and brings the rest back.
    await state(`(() => { const select = document.getElementById('exp-kind'); select.value = 'macd'; select.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    const shown = await until(() => state(`(() => { const rows = [...document.querySelectorAll('#exp-board tbody tr')].filter(tr => !tr.hidden); return rows.length < 380 ? { rows: rows.length, macd: rows.every(tr => /MACD/.test(tr.cells[0].textContent)), height: rows[0].getBoundingClientRect().height } : null; })()`), 'the kind filter');
    assert(shown.rows === 123 && shown.macd && shown.height > 0, `kind filter: ${JSON.stringify(shown)}`);
    // Turning inverse votes on moves the mark, and off again restores the default.
    await state(`(() => { const select = document.getElementById('exp-inverse'); select.value = 'on'; select.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await until(() => state(`document.querySelector('#exp-inverse-table tbody tr:nth-child(2)').hasAttribute('data-in-use') && !document.querySelector('#exp-inverse-table tbody tr').hasAttribute('data-in-use')`), 'inverse votes in use');
    await state(`(() => { for (const [id, value] of [['exp-inverse', 'off'], ['exp-kind', '']]) { const select = document.getElementById(id); select.value = value; select.dispatchEvent(new Event('change', { bubbles: true })); } })()`);
    await until(() => state(`document.querySelector('#exp-inverse-table tbody tr').hasAttribute('data-in-use') && [...document.querySelectorAll('#exp-board tbody tr')].every(tr => !tr.hidden)`), 'defaults restored');
    assert(seen.guard !== 'none' && seen.call !== 'none', 'the order panel or the call left the screen');
    if (FULL) assert(seen.says.every(text => /^[0-9]+%$/.test(text)) && Math.abs(seen.says.reduce((sum, text) => sum + Number.parseInt(text, 10), 0) - 100) <= 8, `says: ${seen.says}`);
    if (OUT) {
      const shot = await browser.call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, scalp.sessionId);
      fs.writeFileSync(path.join(OUT, 'experiments.png'), Buffer.from(shot.data, 'base64'));
    }
    await trustedClick(scalp, `document.getElementById('tab-live')`);
    await until(() => state(`!document.getElementById('panel-live').hidden && document.getElementById('panel-experiments').hidden && document.querySelector('.tile .weight i') !== null`), 'back on the Live tab');
    return { rows: seen.rows, intervals: seen.intervals.length, liveCells: seen.liveCells, status: seen.status };
  });

  // Compare the visible result with the actual closed rows saved earlier.
  // The Auto paper stop loss and the fixture's live and hand rows don't count.
  async function checkSavedOutcomes() {
    const closed = await state(`chrome.storage.local.get('jupiter1000xScalpTrades.SOL').then(s =>
      s['jupiter1000xScalpTrades.SOL'].filter(r => r.botId === 'suite-1' && r.mode === 'paper'))`);
    assert(closed.length > 0, 'bot A trade has no stable ID');
    const sum = closed.reduce((n, r) => n + r.netPct, 0);
    const a = botRow('suite-1');
    const metric = key => state(`${a}.querySelector('[data-metric="${key}"]').textContent.trim()`);
    const history = () => state(`[...document.querySelectorAll('#bot-trades tbody tr[data-trade-id]')].map(row => Number(row.dataset.tradeId))`);
    assert(await state(`document.getElementById('bots-scope').value === 'saved' && document.getElementById('bots-history').value === 'all'`), 'saved bot outcomes should be visible on return');
    assert(Number(await metric('trades')) === closed.length && Number(await text(scalp, 'bots-closed')) === closed.length, 'wrong saved bot trade count');
    const net = await metric('net');
    assert(net.includes('%') && Math.abs(Number(net.replace('−', '-').replace('%', '')) - sum) <= 0.051, `wrong bot A net ${net} for ${sum}`);
    assert((await history()).join() === closed.toReversed().map(r => r.id).join(), 'saved bot history includes other trades or lost a result');
    await trustedClick(scalp, `${a}.querySelector('.bot-history')`);
    assert(await state(`document.getElementById('bots-history').value === 'suite-1'`) && (await history()).length === closed.length, 'bot A history link failed');
    await setSelect('bots-history', 'suite-2');
    assert(await state(`document.getElementById('bots-history').value === 'suite-2'`) && !(await history()).length, 'bot B shows another bot’s trades');
    await setSelect('bots-history', 'all');
    await setSelect('bots-scope', 'session');
    assert(await metric('trades') === '0' && !(await history()).length, 'the new session inherited old results');
    await setSelect('bots-scope', 'saved');
    assert(Number(await metric('trades')) === closed.length && (await history()).length === closed.length, 'switching scope lost the saved results');
  }

  // Reload after the checks that need the warmed-up market history.
  await check('paper On and Off choices, Sniper identity and removal survive reloads without page presses', async () => {
    const before = JSON.stringify(await clicks()), id = 'sniper-3600-1';
    const reload = async count => {
      await state('window.__leaving = true');
      await browser.call('Page.reload', {}, scalp.sessionId);
      await until(() => state(`!window.__leaving && document.getElementById('feed')?.dataset.state === 'live'
        && document.getElementById('bots-count')?.textContent === '${count} running'`), `reloaded with ${count} bots running`, 30_000);
      await openTab('bots');
      assert(await state(`document.querySelector('input[name="auto-mode"]:checked').value === 'off'`)
        && await guardState(scalp) === 'idle', 'paper restore activated Auto or the guard');
    };
    // The scan can be requested in the background before the Sniper tab opens.
    const { identifier } = await browser.call('Page.addScriptToEvaluateOnNewDocument', { source: sniperFixture }, scalp.sessionId);
    try {
      await reload('0 of 6');
      assert(await hasBotTrade(), 'bot A lost its closed paper trade across reload');
      await checkSavedOutcomes();
      await toggleBot('suite-1');
      await trustedClick(scalp, `document.getElementById('tab-sniper')`);
      const add = `document.querySelector('#sniper-rows [data-add-rule="1"]')`;
      await until(() => state(`${add}?.matches(':enabled')`), 'fresh Sniper scan');
      await trustedClick(scalp, add);
      await until(async () => {
        const saved = await savedPaper();
        return saved?.version === 1 && saved.off.length === 5 && !saved.off.includes('suite-1')
          && saved.snipers.length === 1 && saved.snipers[0].id === 1 && saved.snipers[0].step === 3600;
      }, 'mixed paper choices saved');
      await reload('2 of 7');
      await until(() => state(`document.getElementById('panel-sniper').hidden && window.__sniper.request?.background
        && window.__sniper.request.asset === 'SOL' && window.__sniper.request.step === 3600`), 'restored Sniper requested a background scan before the tab was opened');
      assert(await state(`${botRow('suite-1')}?.dataset.running === 'true'
        && ${botRow(id)}?.dataset.running === 'true' && !${botRow(id)}.querySelector('.bot-to-auto')
        && document.querySelectorAll('#bots-table tr[data-bot-id^="suite-"][data-running="false"]').length === 5`), 'wrong bots restored');
      await removeBot(id);
      await until(async () => (await savedPaper())?.snipers.length === 0, 'Sniper removal saved');
      await reload('1 of 6');
      assert(await state(`!${botRow(id)} && ${botRow('suite-1')}?.dataset.running === 'true'`), 'removed bot returned or suite setting lost');
      // A full suite plus six custom bots used to leave no room for a Sniper.
      const reversal = await state(`document.querySelector('input[name="auto-reversal"]:checked').value`);
      const customIds = () => state(`chrome.storage.local.get('jupiter1000xScalp').then(s => s.jupiter1000xScalp.bots.map(bot => bot.id))`);
      await trustedClick(scalp, `document.getElementById('bots-start')`);
      await trustedClick(scalp, `document.querySelector('input[name="auto-reversal"][value="on"]')`);
      for (let i = 1; i <= 6; i++) {
        await trustedClick(scalp, `document.getElementById('bots-add')`);
        await until(async () => (await customIds()).length === i && await text(scalp, 'bots-count') === `${6 + i} of ${6 + i} running`, `custom bot ${i} running`);
      }
      const custom = await customIds();
      await trustedClick(scalp, `document.querySelector('input[name="auto-reversal"][value="${reversal}"]')`);
      await trustedClick(scalp, `document.getElementById('tab-sniper')`);
      await until(() => state(`${add}?.matches(':enabled')`), 'Sniper available with twelve bots');
      await trustedClick(scalp, add);
      await until(async () => (await savedPaper())?.snipers.length === 1 && await text(scalp, 'bots-count') === '13 of 13 running', 'Sniper added beyond the custom limit');
      await reload('13 of 13');
      const restored = await state(`[...document.querySelectorAll('#bots-table tr[data-bot-id^="custom-"][data-running="true"]')].map(row => row.dataset.botId)`);
      assert(restored.length === 6 && custom.every(bot => restored.includes(bot))
        && await state(`${botRow(id)}?.dataset.running === 'true'`), 'full roster did not restore the same running custom bots and Sniper');
      await removeBot(id);
      for (const bot of custom) await removeBot(bot);
      await trustedClick(scalp, `document.getElementById('bots-stop')`);
      await until(async () => {
        const saved = await savedPaper();
        return saved.off.length === 6 && saved.snipers.length === 0 && (await customIds()).length === 0;
      }, 'only the stopped SOL suite remains before switching to BTC');
      assert(JSON.stringify(await clicks()) === before, 'paper changes or reload pressed a Jupiter button');
      return { runningAfterReload: ['suite-1', id], afterRemoval: ['suite-1'], restoredCustom: restored.length, fullRoster: 13 };
    } finally {
      await browser.call('Page.removeScriptToEvaluateOnNewDocument', { identifier }, scalp.sessionId);
      await state('window.__sniper?.restore()');
    }
  });

  await check('the coin dropdown switches the watched coin and blocks entries while the Jupiter tab shows another', async () => {
    const options = await until(() => state(`(() => { const select = document.getElementById('coin'); return select.options.length === 3 ? [...select.options].map(option => option.value) : null; })()`), 'coin list');
    assert(options.join() === 'SOL,BTC,ZEC', `coins: ${options}`);
    await ev(scalp, `(() => { const select = document.getElementById('coin'); select.value = 'BTC'; select.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await until(() => state(`location.hash === '#market=BTC' && document.getElementById('coin')?.value === 'BTC' && document.getElementById('feed')?.dataset.state === 'live'`), 'window reloaded on BTC', 30_000);
    await until(() => state(`/The Jupiter tab is on SOL/.test(document.getElementById('guard-page').textContent)`), 'market mismatch shown');
    assert(await text(scalp, 'bots-count') === '6 of 6 running', 'SOL paper choices leaked into BTC');
    await openTab('bots');
    assert(await state(`!document.querySelector('#bot-trades tr[data-trade-id]')`), 'SOL paper history leaked into BTC');
    await openTab('live');
    // The buttons are not greyed out. A press on the wrong market reaches nothing on the page and says why.
    const pressedBefore = await clicks();
    await trustedClick(scalp, `document.getElementById('entry-long')`);
    await sleep(600);
    const pressedAfter = await clicks();
    const seen = await state(`({ long: document.getElementById('entry-long').disabled, why: document.getElementById('entry-status').textContent, refused: document.getElementById('guard-errors').textContent, positions: document.getElementById('guard-position').options.length })`);
    assert(!seen.long && /The Jupiter tab is on SOL, not BTC/.test(seen.why) && /The Jupiter tab is on SOL, not BTC/.test(seen.refused), `the wrong market is not explained: ${JSON.stringify(seen)}`);
    assert(pressedAfter.long === pressedBefore.long && pressedAfter.quick.length === pressedBefore.quick.length, `an entry reached the page on the wrong market: ${JSON.stringify(pressedAfter)}`);
    assert(seen.positions === 0, 'a SOL position was offered in the BTC window');
    return { options, seen };
  });

  await check('from the Perps page the same window opens for read-outs only, with no order controls', async () => {
    const perpsUrl = scalpUrl.replace(/#market=.*$/, '#market=BTC&venue=perps');
    await browser.call('Page.navigate', { url: 'https://jup.ag/perps/long/JupUSD-BTC' }, portal.sessionId);
    const button = `document.querySelector('#smt-perps-panel')?.shadowRoot.querySelector('#smt-1000x-scalp')`;
    await until(() => ev(portal, `Boolean(${button}) && !${button}.hidden`), 'scalp button on the Perps overlay', 20_000);
    await trustedClick(portal, button);
    const view = await until(async () => { const target = (await browser.targets()).find(item => item.type === 'page' && item.url === perpsUrl); return target && targets.get(target.targetId); }, 'Perps scalp window');
    await ready.get(view.sessionId);
    await until(() => ev(view, `document.getElementById('feed')?.dataset.state === 'live' && document.getElementById('guard')?.dataset.venue === 'perps'`), 'Perps view live', 30_000);
    await sleep(1500);
    const seen = await ev(view, `(() => { const shown = id => { const node = document.getElementById(id); return Boolean(node && node.offsetParent !== null); };
      return { market: document.getElementById('market').textContent, note: shown('perps-note'), noteText: document.getElementById('perps-note').textContent,
        page: document.getElementById('guard-page').textContent, long: shown('entry-long'), short: shown('entry-short'), arm: shown('guard-arm'),
        levels: shown('guard-tp'), size: shown('entry-size'), show: shown('guard-show'), tiles: document.querySelectorAll('.tile').length, tabs: shown('tab-experiments'),
        coin: document.getElementById('coin').value, title: document.getElementById('call').title }; })()`);
    assert(seen.market === '1s scalp · Perps view' && seen.note && /^Read-outs only/.test(seen.noteText) && /Opened from the Jupiter Perps page for BTC/.test(seen.page), JSON.stringify(seen));
    assert(!seen.long && !seen.short && !seen.arm && !seen.levels && !seen.size, `an order control is visible on the Perps view: ${JSON.stringify(seen)}`);
    assert(await ev(view, `document.getElementById('tab-bots').hidden && document.getElementById('panel-bots').hidden`), 'read-only Perps showed the Paper bots tab');
    assert(seen.show && seen.tiles === 16 && seen.tabs && seen.coin === 'BTC', JSON.stringify(seen));
    // BTC is a JLP market: the note points at the page's own Add TP / SL, and makes no such claim for the beta markets.
    assert(/On BTC the page’s positions list has its own Add TP \/ SL/.test(seen.noteText) && !/NOT offered/.test(seen.noteText), `Perps note: ${seen.noteText}`);
    assert((await browser.targets()).filter(target => target.url.startsWith(scalpUrl.replace(/#market=.*$/, ''))).length === 1, 'the 1000x window was left open beside the Perps one');
    if (OUT) {
      const shot = await browser.call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, view.sessionId);
      fs.writeFileSync(path.join(OUT, 'perps.png'), Buffer.from(shot.data, 'base64'));
    }
    // The 1000x window was replaced; later steps look at the window that is open now.
    scalp = view;
    return seen;
  });

  await check('on a Perps beta market the window opens with the page’s own buttons, arms from the real entry, and closes with Quick close and its question', async () => {
    const betaUrl = scalpUrl.replace(/#market=.*$/, '#market=ZEC&venue=perps');
    await browser.call('Page.navigate', { url: 'https://jup.ag/perps/long/USDC-ZEC' }, portal.sessionId);
    const button = `document.querySelector('#smt-perps-panel')?.shadowRoot.querySelector('#smt-1000x-scalp')`;
    await until(() => ev(portal, `Boolean(${button}) && !${button}.hidden && Boolean(window.__perps)`), 'scalp button on the ZEC Perps overlay', 20_000);
    await trustedClick(portal, button);
    const beta = await until(async () => { const target = (await browser.targets()).find(item => item.type === 'page' && item.url === betaUrl); return target && targets.get(target.targetId); }, 'ZEC Perps scalp window');
    await ready.get(beta.sessionId);
    scalp = beta;
    await until(() => state(`document.getElementById('feed')?.dataset.state === 'live' && /Available 40 USDC/.test(document.getElementById('guard-page').textContent)`), 'order form read', 30_000);
    const panel = await state(`({ market: document.getElementById('market').textContent, page: document.getElementById('guard-page').textContent, note: document.getElementById('perps-note').textContent,
      sizes: [...document.querySelectorAll('input[name="entry-size"]')].map(input => [input.value, input.disabled, input.checked]),
      leverage: [...document.querySelectorAll('input[name="entry-leverage"]')].map(input => input.value), long: document.getElementById('entry-long').disabled,
      why: document.getElementById('entry-status').textContent, chips: [...document.querySelectorAll('.chips button[data-sl]')].map(chip => chip.textContent) })`);
    assert(panel.market === '1s scalp · Perps' && /Market/.test(panel.page) && /runs them itself/.test(panel.note) && /only while this window/.test(panel.note), JSON.stringify(panel));
    assert(JSON.stringify(panel.sizes) === JSON.stringify([['0.25', true, false], ['0.5', false, true], ['0.75', true, false], ['1', false, false], ['usd', true, false]]) && await state(`document.getElementById('entry-usd').disabled`) === true, `sizes: ${JSON.stringify(panel.sizes)}`);
    assert(panel.leverage.join() === ',25,50' && !panel.long && /^Ready: one press of Live long/.test(panel.why) && panel.chips.every(text => /liq\./.test(text)), JSON.stringify(panel));
    await trustedClick(scalp, `document.querySelector('input[name="entry-leverage"][value="25"]')`);
    await trustedClick(scalp, `document.querySelector('.chips [data-tp="50"]')`);
    await trustedClick(scalp, `document.querySelector('.chips [data-sl="0.5"]')`);
    await trustedClick(scalp, `document.querySelector('input[name="guard-mode"][value="close"]')`);
    // Half of the estimated liquidation distance at 25x on ZEC: the collateral, less the open's 3.5 bp taker fee, must still
    // cover the 100 bp maintenance, the close's 3.5 bp and the 75 bp liquidation fee, so (10000 / 25 - 7 - 175) / 2 = 109 bp.
    assert(await state(`document.getElementById('guard-sl').value`) === '109.00', 'the stop chip did not use the Perps liquidation estimate');
    await trustedClick(scalp, `document.getElementById('entry-long')`);
    try { await until(() => ev(portal, 'window.__perps.submit === 1'), 'one submit press', 15_000); }
    catch (error) { throw new Error(`${error.message}: ${await text(scalp, 'entry-status')} | ${await text(scalp, 'guard-errors')} | ${JSON.stringify(await ev(portal, 'window.__perps'))}`); }
    const sent = await ev(portal, 'window.__perps');
    assert(sent.side === 'Long' && sent.leverage === '25' && sent.amount === '20.0000' && sent.typed === 0, `order sent: ${JSON.stringify(sent)}`);
    await until(async () => await guardState(scalp) === 'armed', 'levels armed from the listed entry', 20_000);
    const armed = await text(scalp, 'guard-status');
    // The page's mark sits 2 bp from the oracle here; the window shows that distance beside the mark.
    assert(/oracle [+−]?[0-9.]+ bp from it/.test(await text(scalp, 'guard-position-detail')), 'the distance between oracle and mark is not shown');
    // With a position open, a second entry from the window is refused, with the reason on screen: this venue keeps one
    // net position per market. The buttons themselves are not greyed out.
    await trustedClick(scalp, `document.getElementById('entry-short')`);
    await sleep(900);
    assert((await ev(portal, 'window.__perps.submit')) === 1, 'a second entry reached the page on an open position');
    assert(/already open on the Jupiter page/.test(await text(scalp, 'guard-errors')) && !(await state(`document.getElementById('entry-short').disabled`)), `the refusal is not explained: ${await text(scalp, 'guard-errors')}`);
    assert(/TP 100\.51/.test(armed) && /SL 98\.91/.test(armed) && /will press Close/.test(armed), `armed levels: ${armed}`);
    // Through the stop: one Quick close, one Confirm, and the row leaves.
    fixture.state.price = 98.3;
    await until(() => ev(portal, 'window.__perps.quick === 1 && window.__perps.confirm === 1'), 'quick close and its confirmation', 20_000);
    await until(async () => await guardState(scalp) === 'closed', 'closed', 20_000);
    await sleep(2500);
    const counted = await ev(portal, 'window.__perps');
    assert(counted.submit === 1 && counted.quick === 1 && counted.confirm === 1 && counted.dismiss === 0 && counted.all === 0 && counted.typed === 0, `unexpected presses: ${JSON.stringify(counted)}`);
    fixture.state.price = 100;
    if (OUT) {
      const shot = await browser.call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, scalp.sessionId);
      fs.writeFileSync(path.join(OUT, 'perps-beta.png'), Buffer.from(shot.data, 'base64'));
    }
    return { panel: panel.page, sent, armed, counted };
  });

  if (OUT) {
    fs.mkdirSync(OUT, { recursive: true });
    const shot = await browser.call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, scalp.sessionId);
    fs.writeFileSync(path.join(OUT, 'scalp.png'), Buffer.from(shot.data, 'base64'));
  }

  await check('pagehide stops the scalp once even if Chrome invalidates storage', async () => {
    const seen = await state(`(() => {
      const steps = [];
      const clear = window.clearInterval, close = WebSocket.prototype.close;
      window.clearInterval = id => { steps.push('timer'); clear(id); };
      WebSocket.prototype.close = function (...args) { steps.push('socket'); return close.apply(this, args); };
      chrome.storage.session.remove = () => { steps.push('remove'); throw new Error('Extension context invalidated.'); };
      chrome.storage.local.set = () => { steps.push('save'); return Promise.reject(new Error('Extension context invalidated.')); };
      window.dispatchEvent(new Event('pagehide'));
      window.dispatchEvent(new Event('pagehide'));
      return { steps, canvases: document.querySelectorAll('#chart canvas').length };
    })()`);
    const { steps } = seen;
    assert(steps.includes('timer') && steps.includes('socket') && !seen.canvases, 'incomplete cleanup: ' + JSON.stringify(seen));
    assert(steps.indexOf('socket') < steps.indexOf('remove') && steps.filter(s => s === 'remove').length === 1 &&
      steps.filter(s => s === 'save').length === 1, 'unload order: ' + steps);
    await sleep(300); // Allow unhandled rejections to reach the error collector.
    return seen;
  });

  await check('only public GET reads left the browser and no page error occurred', async () => {
    const sent = requests.filter(request => request.action !== 'blocked');
    assert(requests.every(request => request.method === 'GET'), 'a non-GET request was attempted');
    assert(sent.every(request => request.url === CATALOG || request.url === POSITIONS || request.url === WALLET_HISTORY || request.url.startsWith(HISTORY + '?') || request.url.startsWith('https://jup.ag/')), 'an unexpected host was read');
    assert(sent.some(request => request.url === POSITIONS), 'the crowd was never read');
    assert(fixture.state.subscriptions.every(payload => payload.type === 'subscribe' && ['6', '1', '66'].includes(String(payload.priceFeedIds))), 'unexpected stream message');
    assert(errors.length === 0, `page errors: ${errors.join(' | ')}`);
    return { requests: requests.length, blocked: requests.filter(request => request.action === 'blocked').map(request => request.url) };
  });

  if (OUT) {
    fs.writeFileSync(path.join(OUT, 'receipt.json'), JSON.stringify({ runner: '1000x-scalp-browser-gate', observed_at: new Date().toISOString(),
      browser: browser.version, version: manifest.version, full: FULL, checks }, null, 2));
  }
} catch (error) {
  fatal = error;
  console.error(`e2e: ${error.message}`);
} finally {
  if (browser) await browser.close();
  if (fixture) await fixture.close();
}
process.exitCode = fatal ? 2 : checks.some(item => !item.ok) ? 1 : 0;
