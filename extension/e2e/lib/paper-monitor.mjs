import assert from 'node:assert/strict';

// The dedicated Chrome for Testing tab gets a memory-only transport before
// any page code runs. No paper or live action can reach the native host.
function fixture() {
  if (location.protocol !== 'chrome-extension:') return;
  // Begin away from the Classic minute boundary. Keep the clock running so
  // age and candle checks still apply during review.
  if (location.search === '?delay-status') globalThis.delayStatus = true;
  const clock = Date.now, offset = clock() - Date.UTC(2026, 11, 24, 12, 0, 20);
  Date.now = () => clock() - offset;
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
    if (classic) market.leader = '1m.breakout.long';
    market.details = [
      { ...common.details[0], id: market.leader, live: { ...live, planId: String(i).repeat(32) } },
      { id: classic ? '1m.trend.long' : '60m.trend.long', side: 'long', net: 1, trades: 12, active: true, wins: 9, score: 0.468,
        entry: '5-bar mean above 20', exit: classic ? 'SL 0.1% / TP 0.2% / 5m' : 'SL 3% / TP 6% / 1d',
        live: { ...live, planId: 'abc'[i].repeat(32) } },
    ];
  }
  if (location.hash.startsWith('#trade?')) {
    // A symbol can be open on Perps and closed on Classic at the same time.
    const [, gum, classic] = state.markets;
    Object.assign(gum, { symbol: 'NVDA', market: 'GUM:NVDA' });
    Object.assign(classic, { symbol: 'NVDA', market: '1000x:NVDA', tradable: false, status: 'closed',
      details: [], price: null, at: null, tests: 0, approved: 0 });
    // A single eligible rule skips the chooser. The other coin still has two.
    state.markets[0].details[0].active = false;
  }
  // Perps keeps one session per coin and lists the newest first. Classic keeps one.
  const calls = globalThis.paperCalls = [], liveCalls = globalThis.liveCalls = [], sessions = globalThis.liveSessions = new Map();
  chrome.runtime.sendMessage = async message => {
    const { type, action } = message;
    if (type === 'perpsLiveAuto' || type === 'classicLiveAuto') {
      liveCalls.push(structuredClone(message));
      const list = sessions.get(type) ?? [], perps = type === 'perpsLiveAuto';
      if (action === 'start') {
        const { market, symbol, rule, planId, entries, collateral } = message;
        const others = perps ? list.filter(s => s.symbol !== symbol) : [];
        sessions.set(type, [{ market, symbol, rule, planId, entries, collateral, used: 0, owner: true,
          id: 'fixture-' + type + (others.length ? '-' + symbol : ''),
          phase: 'waiting', message: 'Waiting for a signal.', entryDeadline: Date.now() + 60_000 }, ...others]);
      } else if (action === 'stop') {
        Object.assign(list.find(s => s.id === message.id), { phase: 'stopped', message: 'Stopped by owner.' });
      } else if (action !== 'tick' && action !== 'status') throw new Error('Unexpected live action');
      const known = structuredClone(sessions.get(type) ?? []);
      // Even unexpected transport fields must stay out of the DOM and URLs.
      for (const s of known) s.token = 'fixture-private-field';
      return { ok: true, result: { phase: 'off', ...known[0], ...(perps && { sessions: known }) } };
    }
    const request = message.params?.request;
    if (message.type !== 'soltuiCall' || message.command !== 'paper.monitor' || !request) throw new Error('Unexpected command');
    calls.push(request);
    if (globalThis.hostDown) throw new Error('Extension context invalidated.');
    if (request.action === 'variants') {
      const { market, strategy } = request;
      const result = { market, strategy, at: now, online: true,
        variants: ['original', 'shape', 'volatility', 'btc', 'consensus', 'adaptive', 'vol_exits'].map(id => ({
          id, source: id === 'adaptive' ? 'shape+btc' : id, passes: id !== 'shape', eligible: id !== 'shape',
          exit: id === 'vol_exits' ? 'SL 2% / TP 4% / 1d' : 'SL 3% / TP 6% / 1d',
          trades: 24, wins: 13, net: 12.5, selected: id === 'consensus',
          paper_trades: 2, paper_net: -0.51, open_net: id === 'adaptive' ? 0 : null,
        })) };
      if (globalThis.delayComparison) {
        result.variants[0].net = 9876;
        await new Promise(resolve => { globalThis.releaseComparison = resolve; });
      }
      return { ok: true, result: { command: message.command, ok: true, result, error: null } };
    }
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
    // Sort, refresh and viewport changes can move a target after scrolling.
    // Check two painted positions and the actual hit target before sending
    // a single trusted click. Never repeat a submitted interaction.
    const point = await ev(`(async () => {
      const el = document.querySelector(${selector});
      el.scrollIntoView({ block: 'center', behavior: 'instant' });
      let previous;
      for (let i = 0; i < 10; i++) {
        await new Promise(resolve => requestAnimationFrame(resolve));
        if (!el.isConnected || !el.matches(':enabled') || document.querySelector(${selector}) !== el) return null;
        const rect = el.getBoundingClientRect();
        const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
        if (x === previous?.x && y === previous.y && el.contains(document.elementFromPoint(x, y))) return { x, y };
        previous = { x, y };
      }
      return null;
    })()`);
    assert.ok(point, 'Missing or moving monitor control ' + id);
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
    if (market.startsWith('1000x:')) {
      assert.ok(await ev("document.querySelector('#live-budget').hidden"));
    } else {
      assert.ok(await ev("document.querySelector('#live-entries').getClientRects().length && document.querySelector('#live-window').hidden"));
      assert.equal(await ev("document.querySelector('#live-entries').value"), '1');
      await chooseLive('entries', '10');
      assert.match(await ev("document.querySelector('#live-size').textContent"), /100\.00 USDC maximum total collateral/);
      await click('live-consent');
      assert.ok(await ev("!document.querySelector('#live-start').disabled"));
      await chooseLive('days', '30');
      assert.match(await ev("document.querySelector('#live-ack').textContent"), /up to 10 real long entries.*within 30 days/);
      assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
      await chooseLive('entries', '1');
      assert.ok(await ev("document.querySelector('#live-window').hidden"));
    }
    await click('live-cancel');
    await wait("!document.querySelector('#live-review').open");
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
  }
  async function checkOpportunities() {
    await ev("document.querySelector('#opportunities-link').click()");
    await wait("document.querySelectorAll('#opportunity-rows button[data-opportunity-live]:enabled').length === 6");
    assert.ok(await ev("location.hash === '#opportunities' && document.querySelector('#live-panel').getClientRects().length"));
    assert.ok(await ev("[...document.querySelectorAll('#opportunity-rows button[data-opportunity-live]')].every(b => /Start live trade/i.test(b.innerText) && b.checkVisibility())"));
    assert.match(await ev("document.querySelector('#opportunity-rows tr').textContent"), /trend.long.*46.8%.*75.0%/);
    await typeSearch('#opportunity-search', '1000x');
    assert.equal(await ev("document.querySelectorAll('#opportunity-rows button[data-opportunity-live]').length"), 2);
    await click('opportunity-filters');
    await filter('opportunity', 'winRate', '>=70');
    await wait("document.querySelectorAll('#opportunity-rows button[data-opportunity-live]').length === 1");
    await click('#opportunity-rows button[data-opportunity]');
    assert.match(await ev("document.querySelector('#opportunity-rows').textContent"), /1m.trend.long.*5-bar mean.*SL 0.1%/);
    await ev("globalThis.inspected = document.querySelector('#opportunity-rows button[data-opportunity]'); paperState.markets[2].price = 120.1");
    await click('sync');
    await wait("!document.querySelector('#sync').disabled");
    assert.ok(await ev("document.querySelector('#opportunity-clock') && inspected.isConnected"));
    for (const width of [1280, 960, 600, 360, 320]) {
      await call('Emulation.setDeviceMetricsOverride', { width, height: 800, deviceScaleFactor: 1, mobile: false });
      assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth && document.querySelector("#opportunity-table .scroll").scrollWidth <= document.querySelector("#opportunity-table .scroll").clientWidth'), 'Opportunity overflow at ' + width);
      assert.ok(await ev("document.querySelector('#opportunity-rows button[data-opportunity-live]').checkVisibility()"), 'Live action hidden at ' + width);
    }
    await call('Emulation.clearDeviceMetricsOverride');
    await ev("Object.assign(paperState.markets[2].details[1].live, { eligible:false, entryWait:'breakout' })");
    await click('sync');
    await wait("document.querySelector('#opportunity-rows').textContent.includes('Waiting')");
    assert.ok(await ev("document.querySelector('#opportunity-rows button[data-opportunity-live]').disabled"));
    await ev('globalThis.hostDown = true');
    await click('sync');
    await wait("document.querySelector('#opportunity-rows').textContent.includes('Stale')");
    assert.ok(await ev("document.querySelector('#opportunity-rows button[data-opportunity-live]').disabled"));
    assert.ok(await ev("paperCalls.every(r => r.action === 'status') && liveCalls.every(r => r.action === 'status')"));
    await ev(`globalThis.hostDown = false;
      paperState.markets[2].price = 120;
      Object.assign(paperState.markets[2].details[1].live, { eligible:true, entryWait:null });
      document.querySelector('#monitor-link').click()`);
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
    assert.match(await ev("document.querySelector('#live-launch').innerText"), /Start live trade/i);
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
    assert.equal(await ev("document.querySelector('#market-filters').getAttribute('aria-expanded')"), 'true');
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
  const visit = async hash => {
    // A different fragment alone would keep the previous document alive.
    await call('Page.navigate', { url: 'about:blank' });
    await wait("location.href === 'about:blank'");
    await call('Page.navigate', { url: page + '#' + hash });
    await wait("globalThis.paperCalls?.length && document.querySelectorAll('#markets tr').length");
  };
  const launchReview = (market, strategy, planId) => visit(new URLSearchParams({ market, strategy, planId }));
  async function checkComparisons() {
    await visit('perps');
    await ev('globalThis.delayComparison = true');
    await click('#results [data-compare="trend"]');
    await wait('!!globalThis.releaseComparison');
    await click('comparison-close');
    await ev('globalThis.delayComparison = false');
    await chooseLive('market', 'GUM:NEAR');
    await click('#results [data-compare="60m.trend.long"]');
    await wait("document.querySelectorAll('#comparison-rows tr').length === 7");
    await ev('releaseComparison()');
    assert.equal(await ev("document.querySelector('#comparison-title').textContent"), 'GUM:NEAR · 60m.trend.long');
    assert.ok(await ev("!document.querySelector('#comparison-rows').textContent.includes('9,876')"));
    assert.equal(await ev("document.querySelector('#comparison-rows .pick strong').textContent"), 'Consensus');
    assert.match(await ev("document.querySelector('#comparison-rows').textContent"),
      /ShapeFiltered.*AdaptiveShape \+ BTC leadMatched\$12.5024 trades · 13 wins-\$0.512 closed\$0.00.*SL 2%/);
    assert.ok(await ev("!document.querySelector('#live-review').open && !document.querySelector('#paper-comparison .review')"));
    for (const width of [1280, 800, 320]) {
      await call('Emulation.setDeviceMetricsOverride', { width, height: 800, deviceScaleFactor: 1, mobile: false });
      assert.ok(await ev("document.querySelector('#paper-comparison').scrollWidth <= document.querySelector('#paper-comparison').clientWidth"),
        'Comparison overflow at ' + width);
    }
    await call('Emulation.clearDeviceMetricsOverride');
    await click('comparison-close');
    const reads = await ev("paperCalls.filter(r => r.action !== 'status')");
    assert.deepEqual(reads[0], { action: 'variants', market: 'JLP:BTC', strategy: 'trend' });
    assert.ok(reads.length > 1);
    for (const request of reads.slice(1)) assert.deepEqual(request, { action: 'variants', market: 'GUM:NEAR', strategy: '60m.trend.long' });
    assert.ok(await ev("liveCalls.every(m => m.action === 'status') && !paperState.auto"));
    await visit('1000x');
    await click('#results [data-compare="1m.trend.long"]');
    await wait("document.querySelectorAll('#comparison-rows tr').length === 7");
    assert.deepEqual(await ev("paperCalls.find(r => r.action !== 'status')"),
      { action: 'variants', market: '1000x:BTC', strategy: '1m.trend.long' });
    await ev("paperState.markets[2].at -= 12");
    await wait("document.querySelector('#comparison-status').textContent.includes('Stale') && !document.querySelector('#comparison-rows .pick')");
    await ev("paperState.markets[2].details[1].live.planId = 'd'.repeat(32)");
    await wait("document.querySelector('#comparison-table').hidden && /plan changed/i.test(document.querySelector('#comparison-status').textContent)");
    await click('comparison-close');
    assert.ok(await ev("liveCalls.every(m => m.action === 'status') && !paperState.auto"));
  }
  const editCollateral = value => ev(`(() => {
    const input = document.querySelector('#live-collateral');
    input.value = ${JSON.stringify(value)};
    input.dispatchEvent(new Event('input'));
  })()`);
  async function checkOpeningLaunch(market, rule, planId, type, interval, side) {
    // The main picker is deliberately on a different venue. Neither its
    // selection nor this market's leader may replace the inspected opening.
    await visit(type === 'perpsLiveAuto' ? '1000x' : 'perps');
    if (side === 'short') {
      await ev(`(() => {
        const row = paperState.markets.find(m => m.market === '${market}').details[1];
        row.id = '${rule}';
        row.side = row.live.side = 'short';
        row.entry = '5-bar mean below 20';
      })()`);
      await click('sync');
      await wait("!document.querySelector('#sync').disabled");
    }
    await ev("document.querySelector('#opportunities-link').click()");
    await typeSearch('#opportunity-search', market + ' ' + rule);
    const button = '#opportunity-rows button[data-opportunity-live]';
    await wait(`document.querySelectorAll('${button}:enabled').length === 1`);
    await ev(`document.querySelector('${button}').click()`);
    assert.ok(await ev("!document.querySelector('#live-review').open"));
    await click(button);
    await wait("document.querySelector('#live-review').open");
    assert.equal(await ev("document.querySelector('#live-title').textContent"), market + ' · ' + rule);
    const terms = await ev("document.querySelector('#live-terms').textContent");
    assert.match(terms, interval === 60 ? /LONG.*1m.*Stop 0\.1%.*Target 0\.2%.*5m/ : /SHORT.*1h.*Stop 3%.*Target 6%.*1d/);
    assert.match(await ev("document.querySelector('#live-start').innerText"), /Confirm live trade/i);
    assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    await editCollateral('9');
    assert.ok(await ev("!document.querySelector('#live-news').checked"));
    if (type === 'perpsLiveAuto') {
      await click('live-consent');
      await click('live-news');
      assert.ok(await ev("document.querySelector('#live-news').checked && !document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    } else assert.ok(await ev("document.querySelector('#live-news-row').hidden"));
    await click('live-consent');
    await wait("!document.querySelector('#live-start').disabled");
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
    await click('live-start');
    await wait("document.querySelector('#live-stop').getClientRects().length && document.querySelector('#live-phase').textContent === 'waiting'");
    assert.ok(await ev(`document.querySelector('${button}').disabled`));
    assert.ok((await ev("document.querySelector('#live-status').textContent")).includes(market + ' · ' + rule));
    const now = await ev('paperState.now');
    const opening = { bar: now - now % interval - interval, interval, side };
    await click('live-stop');
    await wait(`document.querySelector('${button}:enabled') && document.querySelector('#live-phase').textContent === 'stopped'`);
    assert.deepEqual(await ev("liveCalls.filter(m => !['status','tick'].includes(m.action))"), [
      { type, action: 'start', symbol: market.split(':')[1], market, rule, planId, entries: 1, collateral: '9', confirmed: true, opening,
        ...(type === 'perpsLiveAuto' && { newsExits: true }) },
      { type, action: 'stop', id: 'fixture-' + type },
    ]);
    assert.ok(await ev("paperCalls.every(r => r.action === 'status') && !paperState.auto"));
  }
  async function checkVenueReview() {
    await visit('trade?coin=NVDA');
    const options = '#trade-choices button';
    await wait(`document.querySelector('#trade-picker').open && document.querySelectorAll('${options}').length === 2`);
    assert.equal(await ev("document.title"), 'Live trade · GUM:NVDA · v' + await ev("chrome.runtime.getManifest().version"));
    assert.equal(await ev("document.querySelector('#trade-title').textContent"), 'GUM:NVDA · Live trade');
    const trend = options + '[aria-label="LONG · 60m.trend.long · Review on GUM:NVDA"]';
    await ev(`document.querySelector('${trend}').click()`);
    assert.ok(await ev("!document.querySelector('#live-review').open"));
    await click(trend);
    await wait("document.querySelector('#live-review').open");
    assert.equal(await ev("document.querySelector('#live-title').textContent"), 'GUM:NVDA · 60m.trend.long');
    assert.equal(await ev("document.querySelector('#live-start').innerText"), 'Confirm live trade');
    assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    await editCollateral('8');
    await click('live-consent');
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
    await click('live-start');
    await wait("document.querySelector('#live-status').innerText.includes('GUM:NVDA · 60m.trend.long')");
    const bar = await ev('paperState.markets[1].details[1].live.bar');
    assert.deepEqual(await ev("liveCalls.filter(m => m.action === 'start')"), [{
      type: 'perpsLiveAuto', action: 'start', symbol: 'NVDA', market: 'GUM:NVDA', rule: '60m.trend.long',
      planId: 'b'.repeat(32), entries: 1, collateral: '8', confirmed: true, opening: { side: 'long', bar, interval: 3600 },
    }]);
    await click('live-stop');
    await wait("document.querySelector('#live-phase').textContent === 'stopped'");

    await visit('trade?venue=1000x&coin=NVDA');
    await wait("document.querySelector('#trade-picker').open && /closed/.test(document.querySelector('#trade-reason').textContent)");
    assert.equal(await ev("document.querySelector('#trade-title').textContent"), '1000x:NVDA · Live trade');
    assert.ok(await ev("!document.querySelector('#trade-choices button, #opportunity-rows tr, #live-review[open]')"));
    await click('trade-cancel');
    await ev("location.hash = 'trade?coin=BTC'");
    await wait("document.querySelector('#live-review').open");
    assert.equal(await ev("document.querySelector('#live-title').textContent"), 'JLP:BTC · 60m.trend.long');
    await click('live-cancel');
    await click('sync');
    await wait("!document.querySelector('#sync').disabled");
    assert.ok(await ev("!document.querySelector('dialog[open]') && liveCalls.every(m => m.action === 'status')"));
    await ev("location.hash = 'trade?coin=NVDA'");
    await wait("document.querySelector('#trade-picker').open");
    await ev("paperState.markets[1].details[0].active = false; document.querySelector('#sync').click()");
    await wait(`document.querySelectorAll('${options}').length === 1`);
    assert.ok(await ev("!document.querySelector('#live-review').open"));
    await ev("paperState.markets[1].at -= 12; document.querySelector('#sync').click()");
    await wait("document.querySelector('#trade-reason').textContent.includes('fresh monitor quote')");
    assert.ok(await ev("!document.querySelector('#trade-choices button, #live-review[open]') && liveCalls.every(m => m.action === 'status')"));
    await click('trade-cancel');
    await ev("location.hash = 'trade?coin=NVDA&coin=BTC&market=JLP:BTC&strategy=trend&confirmed=true'");
    await wait("document.querySelector('h1').textContent === 'Opportunities'");
    assert.ok(await ev("!document.querySelector('dialog[open]') && liveCalls.every(m => m.action === 'status')"));

    // The target can be a second interrupted session. Its recovery controls
    // must not be hidden by a dialog that just refers to the panel behind it.
    await ev(`liveSessions.set('perpsLiveAuto', [
      { market: 'JLP:BTC', symbol: 'BTC', rule: 'trend', id: 'other', phase: 'waiting' },
      { market: 'GUM:NVDA', symbol: 'NVDA', rule: '60m.trend.long', id: 'prior', phase: 'blocked',
        recovery: true, collateral: '5', entries: 1, used: 1, confirmedEntries: 0,
        message: 'Monitoring interrupted.', diagnostic: 'Outcome unknown. Jupiter requested a wallet confirmation.' }
    ])`);
    await wait("!document.querySelector('#live-sessions').hidden");
    await click('#live-sessions button:last-child');
    await wait("document.querySelector('#live-status').textContent.includes('JLP:BTC')");
    await ev("location.hash = 'trade?coin=NVDA&venue=GUM'");
    await wait("document.querySelector('#live-phase').textContent === 'NVDA needs review'");
    assert.ok(await ev("!document.querySelector('dialog[open]') && document.querySelector('#live-clear').checkVisibility()"));
    assert.match(await ev("document.querySelector('#live-status').innerText"), /1\/1 entry attempts.*0 confirmed entries.*wallet requests.*Outcome unknown/);
    await click('live-clear');
    assert.match(await ev("document.querySelector('#live-title').innerText"), /^GUM:NVDA/);
    assert.match(await ev("document.querySelector('#live-terms').innerText"), /Outcome unknown/);
    assert.ok(await ev("document.querySelector('#live-start').disabled && !document.querySelector('#live-consent').checked"));
    await click('live-cancel');
    assert.ok(await ev("liveCalls.every(m => m.action === 'status') && document.querySelector('#live-clear').checkVisibility()"));
  }
  async function checkReviewNavigation() {
    await visit('trade?coin=NVDA&venue=GUM');
    await wait("document.querySelector('#trade-picker').open");
    await call('Emulation.setDeviceMetricsOverride', { width: 320, height: 630, deviceScaleFactor: 1, mobile: false });
    try {
      await click('#trade-choices button');
      await wait("document.querySelector('#live-review').open");
      assert.ok(await ev("document.querySelector('#live-title').innerText.startsWith('GUM:NVDA')"));
      assert.ok(await ev("document.querySelector('#live-review').scrollTop === 0"), 'Show the contract and terms first');
      await click('live-consent');
      await wait("!document.querySelector('#live-start').disabled");
      // Back, Forward and in-tab shortcuts can change the market without a reload.
      await ev("location.hash = 'trade?coin=BTC&venue=JLP'");
      await wait("document.title.includes('JLP:BTC')");
      assert.ok(await ev("document.querySelector('#live-review').open && document.querySelector('#live-title').innerText.startsWith('JLP:BTC')"));
      assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
      await click('live-cancel');
      assert.ok(await ev("!document.querySelector('dialog[open]') && liveCalls.every(m => m.action === 'status')"));
    } finally {
      await call('Emulation.clearDeviceMetricsOverride');
    }

    // A pending terminal link must not reappear after leaving its route.
    const params = new URLSearchParams({ market: 'JLP:BTC', strategy: '60m.trend.long', planId: 'a'.repeat(32) });
    await call('Page.navigate', { url: page + '?delay-status#' + params });
    await wait("!!globalThis.releaseStatus");
    await ev("location.hash = 'opportunities'");
    await wait("document.querySelector('h1').textContent === 'Opportunities'");
    await ev("globalThis.delayStatus = false; releaseStatus()");
    await wait("document.querySelector('#opportunity-rows tr') !== null && !document.querySelector('#sync').disabled");
    assert.ok(await ev("!document.querySelector('dialog[open]') && liveCalls.every(m => m.action === 'status')"));
  }
  async function checkChangedOpening() {
    await visit('perps');
    const marketButton = '#markets [data-market="GUM:NEAR"] button[data-market-live]';
    await click(marketButton);
    await wait("document.querySelector('#live-review').open");
    assert.equal(await ev("document.querySelector('#live-title').textContent"), 'GUM:NEAR · 60m.trend.long');
    await click('live-consent');
    await wait("!document.querySelector('#live-start').disabled");
    // Different economics under the same public identifier withdraw consent.
    await ev("paperState.markets[1].details[1].live.planId = 'd'.repeat(32); document.querySelector('#sync').click()");
    await wait("!document.querySelector('#live-review').open");
    assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    await ev("document.querySelector('#opportunities-link').click()");
    await typeSearch('#opportunity-search', 'GUM:NEAR 60m.trend.long');
    await click('#opportunity-rows button[data-opportunity-live]');
    await wait("document.querySelector('#live-review').open");
    await click('live-consent');
    await wait("!document.querySelector('#live-start').disabled");
    // Same plan, but a quote exactly at its expiry cannot start a session.
    await ev("paperState.markets[1].at = Math.floor(Date.now() / 1000) - 12; document.querySelector('#sync').click()");
    await wait("document.querySelector('#opportunity-rows').textContent.includes('Stale')");
    assert.ok(await ev("document.querySelector('#opportunity-rows button[data-opportunity-live]').disabled && document.querySelector('#live-start').disabled"));
    assert.ok(await ev("liveCalls.every(m => m.action === 'status') && paperCalls.every(m => m.action === 'status')"));
    // The terminal's link can only request a review of that exact candle.
    const link = { market: 'GUM:NEAR', strategy: '60m.trend.long', planId: 'b'.repeat(32), opportunity: '1',
      bar: await ev('paperState.markets[1].details[1].live.bar'), side: 'long' };
    await visit(new URLSearchParams(link));
    await wait("document.querySelector('#live-review').open");
    assert.equal(await ev("document.querySelector('#live-start').innerText"), 'Confirm live trade');
    assert.ok(await ev("!document.querySelector('#live-consent').checked && document.querySelector('#live-start').disabled"));
    assert.ok(await ev("liveCalls.every(m => m.action === 'status')"));
    await visit(new URLSearchParams({ ...link, bar: link.bar - 3600 }));
    await wait("/expired/i.test(document.querySelector('#live-notice').textContent)");
    assert.ok(await ev("!document.querySelector('#live-review').open && liveCalls.every(m => m.action === 'status')"));
  }
  // The owner's report: an interrupted trade on one coin locked every other coin.
  async function checkSecondCoin() {
    await visit('opportunities');
    await ev(`(() => {
      const [btc] = paperState.markets;
      liveSessions.set('perpsLiveAuto', [{ market: btc.market, symbol: 'BTC', rule: btc.details[1].id,
        id: 'interrupted', phase: 'blocked', recovery: true, collateral: '5', used: 1, entries: 1, confirmedEntries: 1,
        message: 'Monitoring interrupted. Live auto stopped. Inspect Jupiter positions, orders and wallet requests before continuing.' }]);
    })()`);
    await wait("document.querySelector('#live-phase').textContent === 'BTC needs review'");
    assert.match(await ev("document.querySelector('#live-status').textContent"), /JLP:BTC.*interrupted.*Review interrupted session\. Other coins can still trade\./);
    assert.ok(await ev("document.querySelector('#live-sessions').hidden && document.querySelector('#live-clear').checkVisibility()"));
    const rows = () => ev(`Object.fromEntries([...document.querySelectorAll('#opportunity-rows button[data-opportunity-live]')]
      .map(b => [JSON.parse(b.dataset.opportunityLive)[0], !b.disabled]))`);
    // The same coin stays closed on both products. The other coin is open.
    assert.deepEqual(await rows(), { 'JLP:BTC': false, 'GUM:NEAR': true, '1000x:BTC': false });
    assert.match(await ev("document.querySelector('#opportunity-rows').innerText"), /Recovery required for JLP:BTC/);
    await typeSearch('#opportunity-search', 'GUM:NEAR 60m.trend.long');
    await click('#opportunity-rows button[data-opportunity-live]');
    await wait("document.querySelector('#live-review').open");
    await click('live-consent');
    await click('live-start');
    await wait("document.querySelector('#live-stop').checkVisibility() && document.querySelector('#live-phase').textContent === 'waiting'");
    const tabs = () => ev("[...document.querySelectorAll('#live-sessions button')].map(b => [b.textContent, b.ariaPressed])");
    assert.deepEqual(await tabs(), [['GUM:NEAR · waiting', 'true'], ['JLP:BTC · needs review', 'false']]);
    for (const width of [1280, 600, 360, 320]) {
      await call('Emulation.setDeviceMetricsOverride', { width, height: 800, deviceScaleFactor: 1, mobile: false });
      assert.ok(await ev("document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('#live-sessions button')].every(b => b.checkVisibility())"),
        'Session buttons overflow at ' + width);
    }
    await call('Emulation.clearDeviceMetricsOverride');
    // Choosing a session changes only what the panel shows.
    await click('#live-sessions button:last-child');
    assert.ok(await ev(`document.activeElement.ariaPressed === 'true' && document.querySelector('#live-stop').hidden &&
      document.querySelector('#live-clear').checkVisibility() && document.querySelector('#live-activity').href.endsWith('#session=BTC')`));
    await click('live-clear');
    await wait("document.querySelector('#live-review').open");
    assert.match(await ev("document.querySelector('#live-title').textContent"), /^JLP:BTC/);
    await click('live-cancel');
    await click('#live-sessions button:first-child');
    await click('live-stop');
    await wait("document.querySelector('#live-phase').textContent === 'stopped'");
    assert.deepEqual(await ev("liveCalls.filter(m => !['status', 'tick'].includes(m.action)).map(m => [m.action, m.market, m.id])"),
      [['start', 'GUM:NEAR', null], ['stop', null, 'fixture-perpsLiveAuto-NEAR']]);
  }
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
    assert.ok(await ev("document.querySelector('#trades').textContent === '3' && document.querySelector('#close').disabled && !document.querySelector('#results button.review:enabled')"));
    await ev('paperState.trades = 3');
    await ev('globalThis.hostDown = true');
    await click('sync');
    await wait("document.getElementById('connection').textContent === 'Disconnected'");
    assert.ok(await ev("!document.querySelector('#results button.review:enabled') && document.querySelector('#live-launch').disabled"));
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
    await checkComparisons();
    await checkVenueReview();
    await checkReviewNavigation();
    await checkChangedOpening();
    await checkSecondCoin();
    await checkOpeningLaunch('GUM:NEAR', '60m.trend.short', 'b'.repeat(32), 'perpsLiveAuto', 3600, 'short');
    await checkOpeningLaunch('1000x:BTC', '1m.trend.long', 'c'.repeat(32), 'classicLiveAuto', 60, 'long');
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
      assert.match(await ev(`document.querySelector('${button}').innerText`), /Start live trade/i);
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
      assert.ok(await ev("document.querySelector('#live-launch').disabled && !document.querySelector('#results button.review:enabled')"));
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
      assert.ok(await ev("!document.querySelector('#live-launch').disabled && !!document.querySelector('#results button.review:enabled')"));
      assert.deepEqual(await ev("liveCalls.filter(m => !['status', 'tick'].includes(m.action))"), [
        { type, action: 'start', symbol: market.split(':')[1], market, rule, planId, entries: 1, collateral: '10', confirmed: true,
          ...(market === 'JLP:BTC' ? { route: 'page' } : {}) },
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
