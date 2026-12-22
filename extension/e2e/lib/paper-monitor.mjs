import assert from 'node:assert/strict';

// The dedicated Chrome for Testing tab gets a memory-only transport before
// any page code runs. No paper or live action can reach the native host.
function fixture() {
  const now = 1797778800;
  const common = { tradable: true, at: now, tested_at: now, leverage: 10, tests: 1, approved: 1,
    details: [{ id: 'trend', side: 'long', net: 2.45, trades: 3, entry: 'New high', exit: 'Trailing stop', active: true,
      paper_trades: 2, paper_net: -0.51, open_net: 0 }],
    price: 120, status: 'Ready', net: 2.45, leader: 'trend', signal: 'long' };
  const state = globalThis.paperState = {
    mode: 'paper', version: 'fixture', online: true, auto: false, refreshing: false, pending: false, now, updated: now,
    trades: 3, net_usd: -1.23, drawdown_usd: 2.3, position: null,
    markets: [
      { ...common, venue: 'JLP', symbol: 'BTC', market: 'JLP:BTC' },
      { ...common, venue: 'GUM', symbol: 'NEAR', market: 'GUM:NEAR' },
      { ...common, venue: '1000x', symbol: 'BTC', market: '1000x:BTC', leverage: 500 },
    ],
    events: [{ at: now, kind: 'test', message: '<b>Completed</b>' }],
  };
  const calls = globalThis.paperCalls = [];
  chrome.runtime.sendMessage = async message => {
    const request = message.params?.request;
    if (message.type !== 'soltuiCall' || message.command !== 'paper.monitor' || !request) throw new Error('Unexpected command');
    calls.push(request);
    if (globalThis.hostDown) throw new Error('Extension context invalidated.');
    if (request.action === 'auto') state.auto = request.enabled;
    if (request.action === 'refresh') state.refreshing = true;
    if (request.action === 'trade' || request.action === 'close') state.pending = true;
    return { ok: true, result: { command: message.command, ok: true, result: structuredClone(state), error: null } };
  };
}

export async function verifyPaperMonitor(browser) {
  const { targetId } = await browser.call('Target.createTarget', { url: 'about:blank' });
  const session = await browser.attach(targetId);
  const call = (method, params = {}) => browser.call(method, params, session);
  const ev = expr => browser.evaluate(session, expr);
  const wait = async expr => assert.ok(await browser.waitFor(() => ev(expr).catch(() => false), 9_000), expr);
  const click = async id => {
    await wait(`!document.getElementById('${id}').disabled`);
    const point = await ev(`(() => {
      const el = document.getElementById('${id}');
      el.scrollIntoView({ block: 'center' });
      const { x, y, width, height } = el.getBoundingClientRect();
      return { x: x + width / 2, y: y + height / 2 };
    })()`);
    for (const type of ['mousePressed', 'mouseReleased']) {
      await call('Input.dispatchMouseEvent', { type, button: 'left', clickCount: 1, ...point });
    }
  };
  try {
    await call('Runtime.enable');
    await call('Page.enable');
    await call('Page.addScriptToEvaluateOnNewDocument', { source: '(' + fixture.toString() + ')()' });
    await call('Page.navigate', { url: 'chrome-extension://' + browser.extensionId + '/src/ui/paper-monitor.html#perps' });
    await call('Page.bringToFront');
    await wait("globalThis.paperCalls?.length && document.querySelectorAll('#markets tr').length === 2");
    assert.deepEqual(await ev('paperCalls[0]'), { action: 'status' });
    assert.equal(await ev("document.querySelector('#events span').textContent"), '<b>Completed</b>');
    assert.match(await ev("document.querySelector('#results').textContent"), /New high.*Trailing stop/);
    assert.match(await ev("document.querySelector('#results').textContent"), /Backtest \$2\.45.*Forward paper · 2 closed · Realized -\$0\.51 · Open \$0\.00/);
    await ev("for (const id of ['auto','long','refresh']) document.getElementById(id).click()");
    assert.equal(await ev("paperCalls.some(r => r.action !== 'status')"), false);
    await click('auto');
    assert.match(await ev("document.getElementById('confirm-text').textContent"), /Perps at 10×.*1000x at 500×.*\$10/);
    await click('confirm');
    await wait("document.getElementById('auto-state').textContent === 'On'");
    await click('auto');
    await click('refresh');
    await wait("document.getElementById('refresh').disabled && !paperState.auto && paperState.refreshing");
    await ev("document.getElementById('venue').value = '1000x'; document.getElementById('venue').dispatchEvent(new Event('input'))");
    await wait("document.querySelector('#coin').textContent === '1000x:BTC'");
    await click('long');
    await click('cancel');
    await click('short');
    await click('confirm');
    await wait("!document.getElementById('pending').hidden && document.getElementById('long').disabled && document.getElementById('short').disabled");
    await ev("Object.assign(paperState, {pending:false, position:{market:'1000x:BTC', side:'short', opened:1797778800, leverage:500, entry:120, price:null, collateral_usd:10, size_usd:5000, strategy:'trend', exit:'stop'}})");
    await ev("paperState.events.unshift({at:paperState.now, kind:'result', message:'Opened paper position'})");
    await click('sync');
    await wait("document.getElementById('receipt').textContent.includes('Opened paper position')");
    await click('close');
    assert.match(await ev("document.getElementById('confirm-text').textContent"), /15 seconds/);
    await ev('paperState.position.opened++');
    // The periodic read must cancel the obsolete confirmation without a click.
    await wait("!document.querySelector('dialog').open && document.querySelector('#receipt').textContent.includes('changed')");
    await click('close');
    await click('confirm');
    await wait('paperState.pending');
    const requests = await ev("paperCalls.filter(r => r.action !== 'status')");
    assert.deepEqual(requests.map(({ confirm, request_id, ...r }) => r), [
      { action: 'auto', enabled: true }, { action: 'auto', enabled: false }, { action: 'refresh' },
      { action: 'trade', market: '1000x:BTC', side: 'short' }, { action: 'close', market: '1000x:BTC', opened: 1797778801 },
    ]);
    assert.ok(requests.every(r => r.confirm && r.request_id));
    assert.equal(new Set(requests.map(r => r.request_id)).size, requests.length);
    await ev('paperState.online = false');
    await click('sync');
    await wait("document.getElementById('auto').disabled && document.getElementById('error').textContent.includes('offline')");
    await ev('globalThis.hostDown = true');
    await click('sync');
    await wait("document.getElementById('connection').textContent === 'Disconnected'");
    await ev('globalThis.hostDown = false; paperState.online = true');
    await click('sync');
    await wait("!document.getElementById('auto').disabled && document.getElementById('error').hidden");
    for (const width of [1280, 360]) {
      await call('Emulation.setDeviceMetricsOverride', { width, height: 800, deviceScaleFactor: 1, mobile: false });
      assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow at ' + width);
    }
  } finally {
    await browser.call('Target.closeTarget', { targetId });
  }
}
