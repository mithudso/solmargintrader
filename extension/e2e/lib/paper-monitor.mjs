import assert from 'node:assert/strict';

// The dedicated Chrome for Testing tab gets a memory-only transport before
// any page code runs. No paper or live action can reach the native host.
function fixture() {
  if (location.protocol !== 'chrome-extension:') return;
  const now = Math.floor(Date.now() / 1000);
  const common = { tradable: true, at: now, tested_at: now, leverage: 10, tests: 1, approved: 1,
    details: [{ id: 'trend', side: 'long', net: 2.45, trades: 3, entry: 'New high', exit: 'Trailing stop', active: true,
      paper_trades: 2, paper_net: -0.51, open_net: 0 }],
    price: 120, status: 'Ready', net: 2.45, leader: 'trend', signal: 'long' };
  const state = globalThis.paperState = {
    mode: 'paper', version: 'fixture', online: true, auto: false, refreshing: false, pending: false, now, updated: now,
    trades: 3, net_usd: -1.23, drawdown_usd: 2.3, position: null,
    markets: [
      { ...common, venue: 'JLP', symbol: 'BTC', market: 'JLP:BTC', price: 9.25 },
      { ...common, venue: 'GUM', symbol: 'NEAR', market: 'GUM:NEAR' },
      { ...common, venue: '1000x', symbol: 'BTC', market: '1000x:BTC', leverage: 500 },
    ],
    events: [
      { at: now, kind: 'test', message: '<b>Completed</b>' },
      { at: now - 2, kind: 'quote', message: 'Quote recovered' },
      { at: now - 4, kind: 'warning', message: 'Waiting for quote' },
    ],
  };
  // Select a runner-up so substituting the leader would fail the test.
  for (const [i, market] of state.markets.entries()) {
    const classic = market.venue === '1000x', interval = classic ? 60 : 3600;
    const live = { side: 'long', stop: classic ? 0.001 : 0.03, target: classic ? 0.002 : 0.06,
      hold: classic ? 300 : 86400, on_flat: false, bar: now - now % interval - interval, interval, current: null, eligible: true };
    market.tests = market.approved = 2;
    market.details = [
      { ...common.details[0], live: { ...live, planId: String(i).repeat(32) } },
      { id: classic ? '1m.trend.long' : '60m.trend.long', side: 'long', net: 1, trades: 12, active: true, wins: 9, score: 0.468,
        entry: '5-bar mean above 20', exit: classic ? 'SL 0.1% / TP 0.2% / 5m' : 'SL 3% / TP 6% / 1d',
        live: { ...live, planId: 'abc'[i].repeat(32) } },
    ];
  }
  const calls = globalThis.paperCalls = [], liveCalls = globalThis.liveCalls = [], sessions = new Map();
  chrome.runtime.sendMessage = async message => {
    const { type, action } = message;
    if (type === 'perpsLiveAuto' || type === 'classicLiveAuto') {
      liveCalls.push(structuredClone(message));
      let result = sessions.get(type) ?? { phase: 'off' };
      if (action === 'start') {
        const { market, symbol, rule, planId, entries, collateral } = message;
        result = { market, symbol, rule, planId, entries, collateral, used: 0, owner: true, id: 'fixture-' + type,
          phase: 'waiting', message: 'Waiting for a signal.', entryDeadline: Date.now() + 60_000 };
      } else if (action === 'stop') {
        result = { ...result, phase: 'stopped', message: 'Stopped by owner.' };
      } else if (action !== 'tick' && action !== 'status') throw new Error('Unexpected live action');
      sessions.set(type, result);
      // Even unexpected transport fields must stay out of the DOM and URLs.
      return { ok: true, result: { ...structuredClone(result), token: 'fixture-private-field' } };
    }
    const request = message.params?.request;
    if (message.type !== 'soltuiCall' || message.command !== 'paper.monitor' || !request) throw new Error('Unexpected command');
    calls.push(request);
    if (globalThis.hostDown) throw new Error('Extension context invalidated.');
    if (request.action === 'status' && globalThis.delayStatus) {
      await new Promise(resolve => { globalThis.releaseStatus = resolve; });
    }
    if (request.action === 'auto') state.auto = request.enabled;
    if (request.action === 'refresh') state.refreshing = true;
    if (request.action === 'trade' || request.action === 'close') state.pending = true;
    return { ok: true, result: { command: message.command, ok: true, result: structuredClone(state), error: null } };
  };
}

export async function verifyPaperMonitor(browser, isolation) {
  const { targetId } = await browser.call('Target.createTarget', { url: 'about:blank' });
  let session;
  const call = (method, params = {}) => browser.call(method, params, session);
  const ev = expr => browser.evaluate(session, expr);
  const wait = async expr => assert.ok(await browser.waitFor(() => ev(expr).catch(() => false), 9_000), expr);
  const page = 'chrome-extension://' + browser.extensionId + '/src/ui/paper-monitor.html';
  const click = async id => {
    const selector = JSON.stringify(id.startsWith('[') || id.startsWith('#') ? id : '#' + id);
    await wait(`document.querySelector(${selector})?.matches(':enabled') && document.querySelector(${selector}).getClientRects().length`);
    const point = await ev(`(() => {
      const el = document.querySelector(${selector});
      el.scrollIntoView({ block: 'center' });
      const { x, y, width, height } = el.getBoundingClientRect();
      return { x: x + width / 2, y: y + height / 2 };
    })()`);
    for (const type of ['mousePressed', 'mouseReleased']) {
      await call('Input.dispatchMouseEvent', { type, button: 'left', clickCount: 1, ...point });
    }
  };
  const typeSearch = async (selector, value) => {
    const input = `document.querySelector('${selector}')`;
    await wait(`${input}?.getClientRects().length`);
    await ev(`${input}.focus(); ${input}.select()`);
    await call('Input.insertText', { text: value });
    assert.ok(await ev(`document.activeElement === ${input} && ${input}.value === ${JSON.stringify(value)}`));
  };
  const filter = (view, key, value) => typeSearch(`#${view}-table [data-filter="${key}"]`, value);
  const liveOptions = field => ev(`[...document.querySelector('#live-${field}').options].map(o => o.value).filter(Boolean)`);
  const liveSelection = () => ev(`[document.querySelector('#live-market').value,
    document.querySelector('#live-strategy').value, document.querySelector('#live-launch').disabled]`);
  const chooseLive = async (field, value) => {
    const select = `document.querySelector('#live-${field}')`;
    await wait(`!${select}.disabled && Boolean(${select}.querySelector('option[value="${value}"]:enabled'))`);
    await ev(`${select}.value = ${JSON.stringify(value)}; ${select}.dispatchEvent(new Event('change', { bubbles: true }))`);
  };
  async function checkLiveLaunch(market, rule) {
    await chooseLive('strategy', rule);
    assert.deepEqual(await liveSelection(), [market, rule, false]);
    await ev("document.querySelector('#live-launch').click()");
    assert.ok(await ev("!document.querySelector('#live-review').open"));
    await click('live-launch');
    await wait("document.querySelector('#live-review').open");
    assert.equal(await ev("document.querySelector('#live-title').textContent"), market + ' · ' + rule);
    assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    await click('live-cancel');
    await wait("!document.querySelector('#live-review').open");
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
  }
  async function checkOpportunities() {
    await ev("document.querySelector('#opportunities-link').click()");
    await wait("document.querySelectorAll('#opportunity-rows button').length === 6");
    assert.ok(await ev("location.hash === '#opportunities' && !document.querySelector('#live-launch').getClientRects().length"));
    assert.match(await ev("document.querySelector('#opportunity-rows tr').textContent"), /trend.long.*46.8%.*75.0%/);
    await typeSearch('#opportunity-search', '1000x');
    assert.equal(await ev("document.querySelectorAll('#opportunity-rows button').length"), 2);
    await click('opportunity-filters');
    await filter('opportunity', 'winRate', '>=70');
    await wait("document.querySelectorAll('#opportunity-rows button').length === 1");
    await click('#opportunity-rows button');
    assert.match(await ev("document.querySelector('#opportunity-rows').textContent"), /1m.trend.long.*5-bar mean.*SL 0.1%/);
    await ev("globalThis.inspected = document.querySelector('#opportunity-rows button'); paperState.markets[2].price = 120.1");
    await click('sync');
    await wait("!document.querySelector('#sync').disabled");
    assert.ok(await ev("document.querySelector('#opportunity-clock') && inspected.isConnected"));
    for (const width of [1280, 960, 600, 360, 320]) {
      await call('Emulation.setDeviceMetricsOverride', { width, height: 800, deviceScaleFactor: 1, mobile: false });
      assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth && document.querySelector("#opportunity-table .scroll").scrollWidth <= document.querySelector("#opportunity-table .scroll").clientWidth'), 'Opportunity overflow at ' + width);
    }
    await call('Emulation.clearDeviceMetricsOverride');
    await ev('globalThis.hostDown = true');
    await click('sync');
    await wait("document.querySelector('#opportunity-rows').textContent.includes('Stale')");
    assert.ok(await ev("paperCalls.every(r => r.action === 'status') && liveCalls.every(r => r.action === 'status')"));
    await ev("globalThis.hostDown = false; paperState.markets[2].price = 120; document.querySelector('#monitor-link').click()");
    await click('sync');
    await wait("document.querySelector('#error').hidden && document.querySelector('#markets button').getClientRects().length");
    assert.equal(await ev("document.querySelector('#venue').value"), 'perps');
  }
  async function checkColumns() {
    const markets = () => ev("[...document.querySelectorAll('#markets tr[data-market]')].map(r => r.dataset.market)");
    const rules = () => ev("[...document.querySelectorAll('#results tr[data-strategy]')].map(r => r.dataset.strategy)");
    const messages = () => ev("[...document.querySelectorAll('#events tr span')].map(s => s.textContent)");
    const price = '#market-table [data-sort="price"]';
    const direction = () => ev(`document.querySelector('${price}').closest('th').getAttribute('aria-sort')`);
    const selected = () => ev("document.querySelector('#markets [aria-pressed=true]')?.closest('tr').dataset.market");
    assert.equal(await selected(), 'JLP:BTC');
    assert.ok(await ev("['market','strategy','launch'].every(id => document.querySelector('#live-' + id).getClientRects().length)"));
    assert.match(await ev("document.querySelector('#live-launch').innerText"), /Start live auto/i);
    assert.deepEqual(await liveOptions('market'), ['JLP:BTC', 'GUM:NEAR']);
    assert.deepEqual(await liveSelection(), ['JLP:BTC', '', true]);
    // Distinguish 9.25 from 120 by value and verify keyboard activation.
    await ev(`document.querySelector('${price}').focus()`);
    for (const type of ['keyDown', 'keyUp']) {
      await call('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, text: type === 'keyDown' ? '\r' : '' });
    }
    assert.equal(await direction(), 'descending');
    assert.deepEqual(await markets(), ['GUM:NEAR', 'JLP:BTC']);
    assert.equal(await selected(), 'JLP:BTC');
    await ev(`globalThis.firstReview = document.querySelector('#results button');
      globalThis.firstEvent = document.querySelector('#events tr');
      paperState.markets[0].price = 153;
      paperState.markets[0].details[0].live.current = -1`);
    await click('sync');
    await wait("document.querySelector('#markets tr')?.dataset.market === 'JLP:BTC'");
    assert.equal(await selected(), 'JLP:BTC');
    assert.ok(await ev("firstReview.isConnected && firstEvent.isConnected"), 'Price-only refresh should keep rows connected');
    await ev("paperState.markets[0].details[0].open_net = 1.25");
    await click('sync');
    await wait("document.querySelector('#results').textContent.includes('Open $1.25')");
    assert.ok(await ev("firstEvent.isConnected"), 'Changing one result should preserve log rows');
    await click(price);
    assert.equal(await direction(), 'ascending');
    assert.deepEqual(await markets(), ['GUM:NEAR', 'JLP:BTC']);
    await click('market-filters');
    await filter('market', 'price', '>=');
    assert.ok(await ev("document.activeElement.getAttribute('aria-invalid') === 'true'"));
    assert.deepEqual(await markets(), []);
    await filter('market', 'price', '>=130');
    assert.deepEqual(await markets(), ['JLP:BTC']);
    assert.deepEqual(await liveOptions('market'), ['JLP:BTC']);
    await filter('market', 'market', 'near');
    assert.deepEqual(await markets(), []);
    assert.ok(await ev("document.querySelector('#long').disabled && document.querySelector('#short').disabled"));
    await filter('market', 'market', 'btc');
    assert.deepEqual(await markets(), ['JLP:BTC']);
    await typeSearch('#search', 'BTC');
    await click('market-reset');
    assert.equal(await ev("document.querySelector('#venue').value"), 'perps');
    assert.equal(await ev("document.querySelector('#search').value"), 'BTC');
    assert.deepEqual(await markets(), ['JLP:BTC']);
    await ev("document.querySelector('#search').value = ''; document.querySelector('#search').dispatchEvent(new Event('input'))");
    assert.deepEqual(await markets(), ['JLP:BTC', 'GUM:NEAR']);

    await chooseLive('strategy', '60m.trend.long');
    assert.deepEqual(await liveSelection(), ['JLP:BTC', '60m.trend.long', false]);
    await click('#test-table [data-sort="trades"]');
    assert.deepEqual(await rules(), ['60m.trend.long', 'trend']);
    assert.deepEqual(await liveSelection(), ['JLP:BTC', '60m.trend.long', false]);
    await click('test-filters');
    await filter('test', 'id', '60M');
    assert.deepEqual(await rules(), ['60m.trend.long']);
    await filter('test', 'trades', '<10');
    assert.deepEqual(await rules(), []);
    assert.deepEqual(await liveSelection(), ['JLP:BTC', '', true]);
    await filter('test', 'trades', '>=10');
    assert.deepEqual(await rules(), ['60m.trend.long']);
    assert.deepEqual(await liveOptions('strategy'), ['60m.trend.long']);
    assert.deepEqual(await liveSelection(), ['JLP:BTC', '', true]);
    await click('sync');
    await wait("!document.querySelector('#sync').disabled");
    assert.deepEqual(await rules(), ['60m.trend.long']);
    assert.equal(await ev("document.querySelector('#results [data-live-rule]')?.dataset.market"), 'JLP:BTC');
    await click('test-reset');
    assert.deepEqual(await rules(), ['trend', '60m.trend.long']);
    await ev("const order = document.querySelector('#test-table select'); order.value = 'paper_net'; order.dispatchEvent(new Event('change'))");
    assert.deepEqual(await rules(), ['60m.trend.long', 'trend']);
    await filter('test', 'paper_net', '<0');
    assert.deepEqual(await rules(), ['trend']);
    await click('test-reset');

    // Both Perps markets have this rule. Switching markets must still clear the choice.
    await chooseLive('strategy', '60m.trend.long');
    await chooseLive('market', 'GUM:NEAR');
    assert.deepEqual(await liveSelection(), ['GUM:NEAR', '', true]);
    await checkLiveLaunch('GUM:NEAR', '60m.trend.long');

    await click('#log-table [data-sort="kind"]');
    assert.deepEqual(await messages(), ['Quote recovered', '<b>Completed</b>', 'Waiting for quote']);
    await click('log-filters');
    await filter('log', 'message', 'QUOTE');
    assert.deepEqual(await messages(), ['Quote recovered', 'Waiting for quote']);
    await filter('log', 'kind', 'warn');
    assert.deepEqual(await messages(), ['Waiting for quote']);
    await click('log-reset');
    assert.deepEqual(await messages(), ['<b>Completed</b>', 'Quote recovered', 'Waiting for quote']);
    assert.ok(await ev("paperCalls.every(r => r.action === 'status') && liveCalls.every(r => r.action === 'status')"));
    assert.ok(await ev("!document.querySelector('dialog[open]')"));
  }
  const launchReview = async (market, strategy, planId) => {
    // A different fragment alone would keep the previous document alive.
    await call('Page.navigate', { url: 'about:blank' });
    await wait("location.href === 'about:blank'");
    await call('Page.navigate', { url: page + '#' + new URLSearchParams({ market, strategy, planId }) });
    await wait("globalThis.paperCalls?.length && document.querySelectorAll('#markets tr').length");
  };
  const editCollateral = value => ev(`(() => {
    const input = document.querySelector('#live-collateral');
    input.value = ${JSON.stringify(value)};
    input.dispatchEvent(new Event('input'));
  })()`);
  try {
    session = await browser.waitFor(() => isolation.pageSession(targetId));
    assert.ok(session, 'Paper monitor did not receive an isolated page session');
    await call('Runtime.enable');
    await call('Page.enable');
    await call('Page.addScriptToEvaluateOnNewDocument', { source: '(' + fixture.toString() + ')()' });
    await call('Page.navigate', { url: page + '#perps' });
    await call('Page.bringToFront');
    await wait("globalThis.paperCalls?.length && document.querySelectorAll('#markets tr').length === 2");
    assert.deepEqual(await ev('paperCalls[0]'), { action: 'status' });
    assert.equal(await ev("document.querySelector('#events span').textContent"), '<b>Completed</b>');
    assert.match(await ev("document.querySelector('#results').textContent"), /New high.*Trailing stop/);
    assert.match(await ev("document.querySelector('#results').textContent"), /Backtest \$2\.45.*Forward paper · 2 closed · Realized -\$0\.51 · Open \$0\.00/);
    await checkOpportunities();
    await checkColumns();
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
    assert.deepEqual(await liveOptions('market'), ['1000x:BTC']);
    assert.deepEqual(await liveSelection(), ['1000x:BTC', '', true]);
    await checkLiveLaunch('1000x:BTC', '1m.trend.long');
    await click('long');
    // Confirm with a replaced listing before the next background poll.
    await ev("paperState.markets[2].feed = 3");
    await click('confirm');
    await wait("!document.querySelector('dialog').open && document.querySelector('#receipt').textContent.includes('changed')");
    assert.ok(await ev("!paperCalls.some(r => r.action === 'trade')"));
    await click('long');
    await ev('globalThis.delayStatus = true');
    await click('confirm');
    await wait("!!globalThis.releaseStatus");
    await click('cancel');
    await ev('globalThis.delayStatus = false; releaseStatus()');
    await wait("!document.querySelector('#sync').disabled");
    assert.ok(await ev("!paperCalls.some(r => r.action === 'trade')"));
    await click('short');
    await click('confirm');
    await wait("!document.getElementById('pending').hidden && document.getElementById('long').disabled && document.getElementById('short').disabled");
    await ev("Object.assign(paperState, {pending:false, position:{market:'1000x:BTC', side:'short', opened:1797778800, leverage:500, entry:120, price:null, net_usd:null, collateral_usd:10, size_usd:5000, strategy:'trend', exit:'stop'}})");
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
    await ev('paperState.online = true');
    await click('sync');
    await wait("Boolean(document.querySelector('#results [data-live-rule]:enabled'))");
    await ev('delete paperState.trades');
    await click('sync');
    await wait("document.querySelector('#error').textContent.includes('Invalid paper monitor response')");
    assert.ok(await ev("document.querySelector('#trades').textContent === '3' && document.querySelector('#close').disabled && !document.querySelector('#results button:enabled')"));
    await ev('paperState.trades = 3');
    await ev('globalThis.hostDown = true');
    await click('sync');
    await wait("document.getElementById('connection').textContent === 'Disconnected'");
    assert.ok(await ev("!document.querySelector('#results button:enabled') && document.querySelector('#live-launch').disabled"));
    await ev('globalThis.hostDown = false; paperState.online = true');
    await click('sync');
    await wait("!document.getElementById('auto').disabled && document.getElementById('error').hidden");
    assert.ok(await ev("Boolean(document.querySelector('#results [data-live-rule]:enabled'))"));
    for (const view of ['market', 'test', 'log']) {
      if (!await ev(`document.querySelector('#${view}-table [data-filter]').getClientRects().length`)) await click(view + '-filters');
    }
    for (const width of [1280, 960, 360, 320]) {
      await call('Emulation.setDeviceMetricsOverride', { width, height: 800, deviceScaleFactor: 1, mobile: false });
      assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow at ' + width);
      assert.ok(await ev("[...document.querySelectorAll('.scroll')].every(el => el.scrollWidth <= el.clientWidth)"),
        'Hidden table columns at ' + width);
    }
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
    await call('Emulation.clearDeviceMetricsOverride');
    await launchReview('1000x:BTC', '1m.trend.long', 'f'.repeat(32));
    await wait("document.querySelector('#live-notice').getClientRects().length && /changed/i.test(document.querySelector('#live-notice').textContent)");
    assert.equal(await ev("document.querySelector('#live-review').open"), false);
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
    for (const [market, rule, planId, type] of [
      ['JLP:BTC', '60m.trend.long', 'a'.repeat(32), 'perpsLiveAuto'],
      ['GUM:NEAR', '60m.trend.long', 'b'.repeat(32), 'perpsLiveAuto'],
      ['1000x:BTC', '1m.trend.long', 'c'.repeat(32), 'classicLiveAuto'],
    ]) {
      await launchReview(market, rule, planId);
      await wait("document.querySelector('#live-review').open");
      const title = await ev("document.querySelector('#live-title').textContent");
      assert.ok(title.includes(market) && title.includes(rule), title);
      assert.equal(await ev("document.querySelector('#coin').textContent"), market);
      assert.equal(await ev("document.querySelector('#live-collateral').value"), '10');
      assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
      const button = `[data-live-rule="${rule}"]`;
      assert.deepEqual(await ev(`({ ...document.querySelector('${button}').dataset })`), { market, liveRule: rule, planId });
      assert.match(await ev(`document.querySelector('${button}').innerText`), /Start live auto/i);
      await click('live-consent');
      await wait("!document.querySelector('#live-start').disabled");
      await editCollateral('9');
      assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
      await click('live-consent');
      await wait("!document.querySelector('#live-start').disabled");
      await editCollateral('11');
      assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
      await click('live-consent');
      assert.ok(await ev("document.querySelector('#live-start').disabled"), 'Over-cap collateral cannot start');
      await click('live-cancel');
      await wait("!document.querySelector('#live-review').open");
      await ev(`document.querySelector('${button}').click()`);
      assert.equal(await ev("document.querySelector('#live-review').open"), false);
      await click(button);
      await wait("document.querySelector('#live-review').open");
      assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
      await click('live-consent');
      await wait("!document.querySelector('#live-start').disabled");
      await ev("document.querySelector('#live-start').click()");
      assert.ok(await ev("liveCalls.every(m => m.action === 'status')"), 'Review, cancel and synthetic clicks cannot start a session');
      await click('live-start');
      await wait("/waiting/i.test(document.querySelector('#live-status').textContent)");
      assert.ok(await ev("document.querySelector('#live-launch').disabled && !document.querySelector('#results button:enabled')"));
      assert.match(await ev("document.querySelector('#live-availability').textContent"), /live session/i);
      const id = 'fixture-' + type;
      await wait("liveCalls.some(m => m.action === 'tick')");
      assert.deepEqual(await ev("liveCalls.find(m => m.action === 'tick')"), { type, action: 'tick', id });
      assert.equal(await ev("(location.href + document.documentElement.outerHTML).includes('fixture-private-field')"), false);
      const hash = await ev('location.hash.slice(1)');
      if (hash) assert.deepEqual(Object.fromEntries(new URLSearchParams(hash)), { market, strategy: rule, planId });
      await click('live-stop');
      await wait("/stopped/i.test(document.querySelector('#live-status').textContent)");
      assert.match(await ev("document.querySelector('#live-status').textContent"),
        type === 'perpsLiveAuto' ? /0\/1 entry attempts/ : /0\/1 entries used/);
      assert.ok(await ev("!document.querySelector('#live-launch').disabled && !!document.querySelector('#results button:enabled')"));
      assert.deepEqual(await ev("liveCalls.filter(m => !['status', 'tick'].includes(m.action))"), [
        { type, action: 'start', symbol: market.split(':')[1], market, rule, planId, entries: 1, collateral: '10', confirmed: true },
        { type, action: 'stop', id },
      ]);
      assert.ok(await ev("paperCalls.every(r => r.action === 'status')"));
    }
    await launchReview('1000x:BTC', '1m.trend.long', 'c'.repeat(32));
    await wait("document.querySelector('#live-review').open");
    await click('live-consent');
    await wait("!document.querySelector('#live-start').disabled");
    // An updated plan under the same name must also clear the picker on the next poll.
    assert.equal(await ev("document.querySelector('#live-strategy').value"), '1m.trend.long');
    await ev("paperState.markets[2].details[1].live.planId = 'd'.repeat(32)");
    await wait("!document.querySelector('#live-review').open && /changed/i.test(document.querySelector('#live-notice').textContent)");
    assert.deepEqual(await liveSelection(), ['1000x:BTC', '', true]);
    assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
  } finally {
    isolation.assertHealthy();
    await browser.call('Target.closeTarget', { targetId });
  }
}
