import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { createClassicAuto } from '../src/1000x/monitor-live.js';

const scripts = ['page-bridge', 'perps-bridge', 'monitor-live-content'].map(name =>
  readFileSync(new URL('../src/1000x/' + name + '.js', import.meta.url), 'utf8'));
const selected = { action: 'start', market: '1000x:ETH', symbol: 'ETH', rule: '1m.trend.short',
  planId: 'a'.repeat(32), confirmed: true, entries: 1, collateral: '10' };
const monitor = { id: 'extension', url: 'chrome-extension://extension/src/ui/paper-monitor.html#markets',
  frameId: 0, documentId: 'monitor', tab: { id: 2, active: true } };
const venue = { id: 'extension', url: 'https://jup.ag/1000x?market=ETH&mode=classic',
  frameId: 0, documentId: 'venue', tab: { id: 3, active: true } };

// Exercise the real isolated content scripts, form, table parser, worker and
// permit round trip. No real browser, timers, credentials or network access.
function fixture() {
  const v = { now: 1_800_000_003_000, actions: [], permits: [], signals: [], rows: [], price: 100, feed: 2, present: true };
  const data = v.data = { runtime: { killSwitch: false, stopGeneration: 0 }, limits: { killSwitch: false } };
  const storage = {
    async get() {
      if (v.failRead) throw new Error('Unavailable');
      return structuredClone(data);
    },
    async set(update) { Object.assign(data, structuredClone(update)); },
    async remove(key) { delete data[key]; },
  };
  const node = (textContent = '', attrs = {}) => ({
    textContent, attrs, isConnected: true, children: [], style: {}, getClientRects: () => [{}],
    checkVisibility: () => true, getAttribute: k => attrs[k] ?? null, setAttribute(k, value) { attrs[k] = value; },
    querySelector: () => null, querySelectorAll: () => [], attachShadow() { return this; },
    append(...items) { this.children.push(...items); }, addEventListener(name, fn) { this['on' + name] = fn; },
    click() { this.onclick?.(); },
  });
  const wallet = v.wallet = node('8HkS…4kPz');
  wallet.closest = sel => sel === 'header' ? wallet : null;
  const tab = v.tab = node('Positions (0)');
  const preset = node('500×', { 'aria-pressed': 'false' }), other = node('1,000×', { 'aria-pressed': 'true' });
  preset.onclick = () => { preset.attrs['aria-pressed'] = 'true'; other.attrs['aria-pressed'] = 'false'; };
  const balance = v.balance = node('', { 'aria-label': 'Available balance: 15 USDC' });
  const hint = node();
  class Input {
    constructor() { Object.assign(this, node()); }
    get value() { return this.textContent; }
    set value(amount) { this.textContent = amount; }
    dispatchEvent() { hint.textContent = this.value + ' USDC'; }
  }
  const input = v.input = new Input();
  const buttons = [preset, other, balance];
  for (const side of ['long', 'short']) {
    const button = node(side, { 'data-side': side });
    button.onclick = () => v.actions.push([side, input.value, preset.attrs['aria-pressed']]);
    buttons.push(button);
  }
  const form = node('', { 'aria-label': 'Degen market order' });
  form.querySelector = key => ({ '#degen-amount': input, '#degen-amount-hint': hint })[key];
  form.querySelectorAll = key => key === 'button' ? buttons : [];
  const table = node(), headings = ['Position', 'Value / PnL', 'Entry / Mark price', 'Bust price', 'Size', 'Collateral', 'Held', 'Status'];
  table.querySelectorAll = key => key === 'thead th' ? headings.map(h => node(h)) : v.rows;
  const close = v.close = node('Close');
  close.onclick = () => v.actions.push('close');
  v.fill = (side = 'Short', margin = '$10.00 USDC', size = '$5,000.00', symbol = 'ETH') => {
    const row = node(), position = node(), status = node(), direction = node('500× ' + side);
    const coin = node(symbol + ' #1'), action = symbol === 'ETH' ? close : node('Close');
    if (action !== close) action.onclick = () => v.actions.push('wrong close ' + symbol);
    direction.nextElementSibling = node('Classic');
    position.querySelector = key => key === 'strong' ? coin : null;
    position.querySelectorAll = key => key === 'strong' ? [coin] : [direction];
    status.querySelectorAll = () => [action];
    row.children = [position, node(), node('$100.00 / $100.01'), node('$100.17'), node(size), node(margin), node('12s'), status];
    v.rows.push(row);
    tab.textContent = 'Positions (' + v.rows.length + ')';
    return row;
  };
  v.addCoin = (coin, side) => v.fill(side, undefined, undefined, coin);
  v.flat = () => { v.rows.length = 0; tab.textContent = 'Positions (0)'; };
  const document = {
    ...node(), visibilityState: 'visible', hasFocus: () => true, createElement: () => node(), body: node(),
    querySelector: () => node('Classic'),
    querySelectorAll: key => ({ table: v.rows.length ? [table] : [], form: [form], button: [tab], 'button, [role="button"]': [wallet] })[key] ?? [],
  };
  const runtime = {
    id: 'extension', getURL: path => 'chrome-extension://extension/' + path,
    getContexts: async () => v.present ? [{ documentId: 'monitor', tabId: 2, frameId: 0 }] : [],
    onMessage: { addListener(fn) { v.receive = fn; } },
    async sendMessage(msg) {
      if (msg.action === 'permit') v.beforePermit?.();
      const result = await v.worker.command(venue, msg);
      if (msg.action === 'permit') {
        v.permits.push([msg.stage, result.permitted]);
        v.replay = await v.worker.command(venue, msg);
        v.afterPermit?.();
      }
      return { ok: true, result };
    },
  };
  const chrome = { runtime, storage: { local: storage, onChanged: { addListener(fn) { v.changed = fn; } } } };
  const location = v.location = { href: venue.url };
  const window = node(); window.top = window;
  v.touch = target => window.onpointerdown({ isTrusted: true, target: { closest: sel => sel.includes(target) } });
  const context = { window, chrome, location, Date: { now: () => v.now }, document, Event, setTimeout: fn => fn(),
    setInterval(fn) { v.heartbeat = fn; }, clearInterval() {} };
  for (const script of scripts) runInNewContext(script, context);
  v.account = symbol => context.__smt1000xBridge.liveAccount(document, symbol);
  const tabs = {
    get: async id => id === 2 ? { url: monitor.url, active: true } : { url: venue.url, status: 'complete' },
    async create(args) { v.created = args; return { id: 3 }; },
    async sendMessage(id, message) {
      assert.equal(id, 3);
      if (message.action === 'open') v.open = message;
      return new Promise(resolve => v.receive(message, { id: 'extension' }, reply => {
        resolve(message.action === 'open' && v.lostReply ? undefined : reply);
      }));
    },
  };
  const address = 'X'.repeat(44);
  v.market = { symbol: 'ETH', address, feedId: 2, closed: false, closeOnly: false, closesAt: null,
    maxMarketOi: '400000000000', maxPositionOi: '100000000000', longOi: '0', shortOi: '0' };
  v.catalog = { paused: false, markets: [v.market], minMargin: '5000000', fees: { closeFeePpm: 20, winFeePpm: 30000 },
    winFeeTiers: [{ aboveBps: 30000, ppm: 40000 }], maxWinMultiple: 30, liquidationBufferBps: 2, maxHoldSecs: 86400 };
  v.signal = { ...selected, id: selected.rule, side: 'short', eligible: true, interval: 60, stop: 0.001, target: 0.002,
    hold: 300, on_flat: false, price: 100, address, feed: 2, tradable: true, min_margin: 5000000, room: { short: 5000000000, long: 5000000000 },
    terms: { close_fee_ppm: 20, buffer_bps: 2, max_win_multiple: 30, max_hold_s: 86400, fee_brackets: [[30000000, 30000], [null, 40000]] } };
  const deps = {
    runtime, tabs, storage, now: () => v.now,
    configStore: { getRuntime: async () => data.runtime, get: async key => data[key] },
    async monitorSignal(request) {
      v.signals.push(request);
      return { bar: Math.floor(v.now / 60000) * 60 - 60, at: Math.floor(v.now / 1000), ...v.signal };
    },
    async read(url) {
      if (url.endsWith('/markets')) return v.catalog;
      if (!url.includes('feedId=2&')) throw new Error('unexpected feed');
      const samples = v.samples ?? [[(v.markTime ?? v.now - 1000) * 1000, v.price]];
      return { data: samples.map(([time, price]) => ({ price_feed_id: v.feed, feed_update_timestamp: time,
        price: Math.round(price * 1e8), exponent: -8 })) };
    },
  };
  v.restart = () => { v.worker = createClassicAuto(deps); };
  v.restart();
  v.command = (action, extra) => v.worker.command(monitor, { action, ...extra });
  v.start = () => v.worker.command(monitor, selected);
  v.tick = (ms = 1500) => { v.now += ms; return v.command('tick'); };
  return v;
}

test('a Classic opportunity rechecks its exact opening at submit and never rolls to the next candle', async () => {
  const opening = { bar: 1_800_000_000 - 60, side: 'short', interval: 60 };
  const v = fixture();
  const s = await v.command('start', { ...selected, opening });
  assert.equal(s.entryDeadline, 1_800_000_060_000);
  assert.equal((await v.tick()).phase, 'opening');
  assert.equal(v.signals.length, 2);
  assert.deepEqual(v.actions, [['short', '10', 'true']]);
  const later = fixture();
  await later.command('start', { ...selected, opening });
  assert.match((await later.tick(57000)).message, /opening expired/);
  assert.deepEqual(later.actions, []);
  const invalid = fixture();
  await assert.rejects(invalid.command('start', { ...selected, opening: { ...opening, side: 'long' } }), /changed/);
  assert.equal(invalid.created, undefined);
});

test('a change during Classic form preparation cannot submit a stale or different opportunity', async () => {
  for (const patch of [{ eligible: false }, { side: 'long' }, { planId: 'b'.repeat(32) }, { feed: 9 }, { bar: 1800000000 }]) {
    const v = fixture();
    await v.command('start', { ...selected, opening: { bar: 1799999940, side: 'short', interval: 60 } });
    v.beforePermit = () => Object.assign(v.signal, patch);
    await v.tick();
    assert.deepEqual(v.permits, [['submit', false]]);
    assert.deepEqual(v.actions, []);
  }
});

test('Classic selects one exact strategy, verifies the fill, waits for unlock and closes once at target', async () => {
  const v = fixture();
  assert.equal((await v.start()).owner, true);
  assert.equal(v.created.url, venue.url);
  assert.equal((await v.tick()).phase, 'opening');
  assert.deepEqual(v.signals, [{ market: selected.market, rule: selected.rule, planId: selected.planId }]);
  assert.deepEqual(v.actions, [['short', '10', 'true']]);
  assert.deepEqual(v.replay, { permitted: false });
  for (const secret of [v.wallet.textContent, v.open.permit, v.open.token]) {
    assert.equal(JSON.stringify(v.data).includes(secret), false);
    assert.equal(JSON.stringify(await v.command('status')).includes(secret), false);
  }
  assert.equal((await v.tick()).phase, 'opening');
  v.fill();
  assert.equal((await v.tick()).phase, 'holding');
  v.price = 99.7;
  await v.tick(14000);
  v.close.textContent = 'Close in 1s';
  await v.tick(5000);
  assert.equal(v.actions.length, 1);
  v.close.textContent = 'Close';
  v.signal = null;
  assert.equal((await v.tick()).phase, 'closing');
  assert.deepEqual(v.actions.at(-1), 'close');
  assert.deepEqual(v.permits, [['submit', true], ['close', true]]);
  await v.tick();
  v.flat();
  assert.equal((await v.tick()).phase, 'closing');
  assert.equal((await v.tick()).phase, 'stopped');
  assert.equal(v.worker.active(), false);
  assert.equal(v.data.classicLiveCheckpoint, undefined);
  assert.equal(v.actions.length, 2);
  assert.equal(v.signals.length, 1);
});

test('Classic opens and closes ETH alone while other coins remain open or change during each permit', async () => {
  const v = fixture();
  v.addCoin('BTC'); // Same side, size, leverage, collateral and entry as ETH.
  v.addCoin('SOL', 'Long');
  await v.start();
  v.afterPermit = () => v.addCoin('NEAR');
  assert.equal((await v.tick()).phase, 'opening');
  assert.equal((await v.tick()).phase, 'opening');
  const eth = v.fill();
  assert.equal((await v.tick()).phase, 'holding');
  v.price = 99.7;
  v.afterPermit = () => v.rows.reverse();
  assert.equal((await v.tick(18000)).phase, 'closing');
  assert.deepEqual(v.actions, [['short', '10', 'true'], 'close']);
  assert.equal(v.rows.shift(), eth);
  v.tab.textContent = 'Positions (3)';
  assert.equal((await v.tick()).phase, 'closing');
  assert.equal((await v.tick()).phase, 'stopped');
  assert.deepEqual(v.permits, [['submit', true], ['close', true]]);
  assert.deepEqual(v.actions, [['short', '10', 'true'], 'close']);
});

test('Classic refuses the selected coin on either side, including a position arriving during submit', async () => {
  for (const side of ['Long', 'Short']) {
    const v = fixture();
    v.addCoin('BTC');
    v.fill(side);
    await v.start();
    const result = await v.tick();
    assert.equal(result.phase, 'stopped');
    assert.match(result.message, /already open for the selected coin/);
    assert.deepEqual(v.signals, []);
    assert.deepEqual(v.actions, []);

    const race = fixture();
    race.addCoin('BTC');
    await race.start();
    race.afterPermit = () => race.fill(side);
    assert.equal((await race.tick()).phase, 'blocked');
    assert.deepEqual(race.actions, []);
  }
});

test('Classic identifies GOLD and OIL by catalog symbol, and never infers absence from an incomplete list', async () => {
  const v = fixture();
  v.addCoin('GOLD');
  v.addCoin('OIL');
  assert.equal(v.account('XAU').position.coin, 'XAU');
  assert.equal(v.account('WTI').position.coin, 'WTI');
  assert.equal(v.account('ETH').position, null);
  assert.equal(v.account().reason, 'positions_unverified');
  for (const corrupt of [
    f => { f.tab.textContent = 'Positions (2)'; },
    f => { f.rows[0].attrs['aria-busy'] = 'true'; },
    f => { f.rows[0].children[0].querySelector('strong').textContent = '???'; },
    f => { f.rows[0].children[0].querySelector('strong').isConnected = false; },
    f => {
      const position = f.rows[0].children[0], find = position.querySelectorAll;
      position.querySelectorAll = key => key === 'strong' ? [...find(key), f.tab] : find(key);
    },
  ]) {
    const f = fixture();
    f.addCoin('BTC');
    corrupt(f);
    await f.start();
    assert.match((await f.tick()).message, /complete table/);
    assert.deepEqual(f.actions, []);
  }
});

test('Classic rejects untrusted callers, mirrors and malformed grants before opening a tab', async () => {
  const v = fixture();
  for (const change of [{ url: venue.url }, { frameId: 1 }, { documentId: null }, { id: 'other' }]) {
    await assert.rejects(v.worker.command({ ...monitor, ...change }, selected));
  }
  for (const change of [{ confirmed: false }, { entries: 2 }, { entryDays: 7 }, { market: 'JLP:ETH' }, { symbol: 'SOL' }, { rule: '60m.trend.short' },
    { collateral: '4.99' }, { collateral: '10.01' }, { collateral: '1e1' }, { collateral: 10 }, { planId: 'a' }]) {
    await assert.rejects(v.worker.command(monitor, { ...selected, ...change }));
  }
  assert.equal(v.created, undefined);
  await v.start();
  v.now += 2000;
  const status = await v.worker.command({ ...monitor, documentId: 'other' }, { action: 'tick' });
  assert.equal(status.owner, false);
  assert.equal(v.signals.length, 0);
});

test('Classic refuses incomplete positions, token changes, stale bars, changed feeds, terms or plan', async () => {
  for (const change of [
    v => v.fill(), v => v.tab.textContent = 'Loading', v => v.tab.textContent = 'Positions (1)',
    v => v.wallet.textContent = 'Connect Wallet', v => v.balance.attrs['aria-label'] = 'Available balance: 10 USDT',
    v => v.signal.eligible = false, v => v.signal.id = '1m.breakout.short', v => v.signal.side = 'long',
    v => v.signal.planId = 'b'.repeat(32), v => v.signal.bar = 60, v => v.signal.at = v.now / 1000 - 15,
    v => v.signal.terms.fee_brackets = [[2, 10]], v => v.signal.room.short--, v => v.market.feedId++,
    v => v.market.address = 'Y'.repeat(44), v => v.catalog.markets.push(v.market), v => v.market.closeOnly = true,
    v => v.market.shortOi = v.market.maxMarketOi, v => v.catalog.fees.closeFeePpm++, v => v.signal.stop = 0.01,
    v => v.signal.terms.max_hold_s = 100, v => v.data.runtime.killSwitch = true, v => v.present = false,
  ]) {
    const v = fixture();
    await v.start();
    change(v);
    await v.tick();
    assert.deepEqual(v.actions, [], String(change));
    assert.equal(v.open, undefined, String(change));
  }
});

test('Classic rechecks checkpoint, owner, controls, wallet and selected coin immediately before the press', async () => {
  for (const [when, change] of [
    ['beforePermit', v => v.data.classicLiveCheckpoint.used = 0], ['beforePermit', v => v.present = false],
    ['beforePermit', v => v.data.runtime.stopGeneration++], ['afterPermit', v => v.data.limits.killSwitch = true],
    ['afterPermit', v => v.location.href = venue.url.replace('ETH', 'SOL')], ['afterPermit', v => v.input.value = '11'],
    ['afterPermit', v => v.wallet.textContent = 'AbcD…9kPz'], ['afterPermit', v => v.fill()],
    ['afterPermit', v => v.balance.attrs['aria-label'] = 'Available balance: 20 USDT'],
  ]) {
    const v = fixture();
    await v.start();
    v[when] = () => change(v);
    assert.equal((await v.tick()).phase, 'blocked', String(change));
    assert.equal(v.permits.length, 1);
    assert.deepEqual(v.actions, [], String(change));
  }
});

test('Classic will not recover permissions, retry an ambiguous order or clear without confirmation', async () => {
  const v = fixture();
  v.lostReply = true;
  await v.start();
  const blocked = await v.tick();
  assert.equal(blocked.phase, 'blocked');
  v.restart();
  assert.equal((await v.start()).recovery, true);
  await v.tick();
  assert.equal(v.actions.length, 1);
  await assert.rejects(v.command('clear', { id: blocked.id }));
  await assert.rejects(v.command('clear', { id: 'other', confirmed: true }));
  assert.equal((await v.command('clear', { id: blocked.id, confirmed: true })).phase, 'off');
});

test('Classic reports the coin it holds, and every coin if its record cannot be read', async () => {
  const v = fixture(), holds = async () => [await v.worker.holds('ETH'), await v.worker.holds('SOL')];
  assert.deepEqual(await holds(), [false, false]);
  const starting = v.start();
  assert.deepEqual(await holds(), [true, false], 'while the start is still pending');
  await starting;
  assert.deepEqual(await holds(), [true, false]);
  v.restart();
  assert.deepEqual(await holds(), [true, false], 'an interrupted record keeps its coin');
  for (const bad of [null, {}, { id: 'x' }, { symbol: 'SOL' }, { id: 'x', symbol: '' }, { id: 7, symbol: 'SOL' }]) {
    v.data.classicLiveCheckpoint = bad;
    assert.deepEqual(await holds(), [true, true], JSON.stringify(bad));
  }
  v.failRead = true;
  await assert.rejects(v.worker.holds('SOL'));
});

test('Classic refuses wrong fills, duplicate positions and stale or unrelated exit prices', async () => {
  for (const change of [
    v => v.fill('Long'), v => v.fill('Short', '$9.99 USDC'), v => { v.fill(); v.fill(); },
    v => { v.fill(); v.feed++; }, v => { v.fill(); v.markTime = v.now; },
  ]) {
    const v = fixture();
    await v.start();
    await v.tick();
    change(v);
    await v.tick();
    v.price = 101;
    await v.tick(20000);
    assert.equal(v.actions.length, 1, String(change));
  }
});

test('Classic long stop and five-minute timeout both close confirmed positions', async () => {
  for (const timeout of [false, true]) {
    const v = fixture(), rule = '1m.reclaim.long';
    Object.assign(v.signal, { id: rule, side: 'long' });
    await v.worker.command(monitor, { ...selected, rule });
    await v.tick();
    v.fill('Long');
    await v.tick();
    if (timeout) {
      for (let i = 0; i < 4; i++) await v.tick(60000);
      assert.equal(v.actions.length, 1);
      await v.tick(60000);
    } else { v.price = 99.8; await v.tick(17000); }
    assert.deepEqual(v.actions, [['long', '10', 'true'], 'close']);
  }
});

test('Classic reconciles $8.03 at 500× as exactly $4,015 and refuses a one-cent discrepancy', async () => {
  for (const [size, phase] of [['$4,015.00', 'holding'], ['$4,015.01', 'blocked']]) {
    const v = fixture();
    await v.worker.command(monitor, { ...selected, collateral: '8.03' });
    v.signal.room.short = 4_015_000_000;
    v.market.maxPositionOi = '4015000000';
    await v.tick();
    assert.deepEqual(v.actions, [['short', '8.03', 'true']]);
    v.fill('Short', '$8.03 USDC', size);
    assert.equal((await v.tick()).phase, phase);
  }
});

test('Classic exits on the first brief breach even if the latest fresh price recovered', async () => {
  for (const [first, second, reason] of [[100.12, 99.7, /Stop loss/], [99.7, 100.12, /Take profit/]]) {
    const v = fixture();
    await v.start();
    await v.tick();
    v.fill();
    await v.tick();
    const ready = (v.now + 15000) * 1000;
    // Deliberately shuffled with a duplicate and a pre-unlock spike.
    v.samples = [[ready + 800000, 100.01], [ready + 400000, second], [ready - 1, second],
      [ready, first], [ready, first]];
    assert.equal((await v.tick(18000)).phase, 'closing');
    const saved = v.data.classicLiveCheckpoint;
    assert.match(saved.message, reason);
    assert.equal(saved.intent.price, 100.01);
    assert.deepEqual(v.actions, [['short', '10', 'true'], 'close']);
  }
});

test('Classic skips stale, pre-lock and already observed samples and preserves microsecond boundaries', async () => {
  const v = fixture();
  await v.start();
  await v.tick();
  v.fill();
  await v.tick();
  const ready = (v.now + 15000) * 1000;
  v.samples = [[ready - 1, 100.12], [ready + 500000, 100]];
  assert.equal((await v.tick(18000)).phase, 'holding');
  v.samples = [[ready + 100000, 99.7], [ready + 2000000, 100]];
  assert.equal((await v.tick()).phase, 'holding');
  v.samples = [[ready + 3000000, 100.12], [ready + 20000000, 100]];
  assert.equal((await v.tick(19000)).phase, 'holding');
  v.samples = [[ready + 20000001, 99.7], [ready + 22000000, 100]];
  assert.equal((await v.tick()).phase, 'closing');
  assert.match(v.data.classicLiveCheckpoint.message, /Take profit/);
});

test('Classic only accepts dashboard stop from its owner, including while startup is awaiting storage', async () => {
  const other = { ...monitor, documentId: 'other' };
  const v = fixture();
  const starting = v.start();
  await v.worker.command(other, { action: 'stop' });
  assert.equal((await starting).phase, 'starting');
  assert.equal((await v.worker.command(other, { action: 'stop' })).owner, false);
  assert.equal(v.worker.active(), true);
  assert.equal((await v.command('stop')).phase, 'stopped');
  assert.equal(v.worker.active(), false);
  const c = fixture();
  const interrupted = c.start();
  await c.command('stop');
  await interrupted;
  assert.equal(c.created, undefined);
  assert.equal(c.worker.active(), false);
});

test('Classic venue heartbeat may request reconciliation and an emergency stop revokes access', async () => {
  const v = fixture();
  v.signal.eligible = false;
  await v.start();
  await v.tick();
  v.now += 2000;
  v.signal.eligible = true;
  await v.heartbeat();
  assert.equal(v.actions.length, 1);
  v.changed({ limits: { newValue: { killSwitch: true } } }, 'local');
  assert.equal((await v.command('status')).recovery, true);
  assert.equal((await v.tick()).phase, 'blocked');
  assert.equal(v.actions.length, 1);
});

test('Classic rechecks the exact row after the exit permit and never retries if it changed', async () => {
  const v = fixture();
  await v.start();
  await v.tick();
  v.fill();
  await v.tick();
  v.price = 101;
  v.afterPermit = () => v.fill();
  assert.equal((await v.tick(20000)).phase, 'blocked');
  await v.tick();
  assert.equal(v.actions.length, 1);
});

test('Classic permits initial connection and USDC setup, then revokes on a trusted form edit', async () => {
  const v = fixture();
  v.wallet.textContent = 'Connect Wallet';
  await v.start();
  assert.match((await v.tick()).message, /Connect the wallet/);
  v.touch('header');
  v.wallet.textContent = '8HkS…4kPz';
  v.balance.attrs['aria-label'] = 'Available balance: 10 JupUSD';
  assert.match((await v.tick()).message, /Select USDC/);
  v.touch('form');
  v.balance.attrs['aria-label'] = 'Available balance: 10 USDC';
  v.signal.eligible = false;
  assert.equal((await v.tick()).phase, 'waiting');
  v.touch('form');
  assert.equal((await v.command('status')).phase, 'stopped');
  assert.deepEqual(v.actions, []);
});
