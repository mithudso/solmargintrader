import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { samePosition } from '../src/perps/live-strategy.js';

const sources = ['perps-bridge', 'perps-live-content'].map(name =>
  readFileSync(new URL('../src/1000x/' + name + '.js', import.meta.url), 'utf8'));
const token = 'this-is-a-test-session';
const wallet = '8HkS…4kPz';
const permit = 'c43ce2aa-af2e-439a-8343-a2e3c7896330';
const allowed = { ok: true, result: { permitted: true } };

// A dedicated tab, isolated content world, controlled inputs and an independent
// clock for each test. No Chrome, wallet, exchange or network is involved.
function venue(symbol = 'SOL') {
  const actions = [], sent = [], banners = [], listeners = {};
  const v = { now: 120000, actions, sent, runtime: { killSwitch: false }, limits: { killSwitch: false },
    focused: true, permit: () => allowed };
  const node = (textContent = '', attrs = {}) => ({
    textContent, attrs, type: 'button', style: {}, isConnected: true,
    getAttribute(name) { return this.attrs[name] ?? null; },
    setAttribute(name, value) { this.attrs[name] = value; },
    matches: () => false, checkVisibility() { return !this.hidden; },
    addEventListener(type, listener) { this['on' + type] = listener; },
    attachShadow() { return this; },
    append(...nodes) { this.children = nodes; },
    click() { this.onclick?.(); },
  });
  const tab = (label, selected) => node(label, { role: 'tab', 'aria-selected': String(selected) });
  const positions = tab('Positions (0)', true), orders = tab('Open Orders (0)', false);
  const market = tab('Market', true), limit = tab('Limit', false);
  const account = node(wallet), accounts = [account];
  account.closest = selector => selector === 'header' ? { textContent: account.textContent } : null;
  const submit = node('Long/Buy'), balance = node('255 USDC'), usdc = node('USDC'), extra = node();
  const root = { contains: el => el === input || el === range || el === submit };
  const location = { href: 'https://jup.ag/perps/long/USDC-' + symbol };
  const radios = ['Long', 'Short'].map(side =>
    node(side, { 'aria-label': side, role: 'radio', 'aria-checked': String(side === 'Long') }));
  for (const radio of radios) radio.onclick = () => {
    actions.push(radio.textContent);
    for (const other of radios) other.attrs['aria-checked'] = String(radio === other);
    submit.textContent = radio === radios[0] ? 'Long/Buy' : 'Short/Sell';
    location.href = location.href.replace(/perps\/\w+/, 'perps/' + radio.textContent.toLowerCase());
  };
  submit.disabled = true;
  submit.onclick = () => actions.push([submit.textContent, input.value, range.value]);
  class Field {
    constructor(label, value) {
      Object.assign(this, node('', { 'aria-label': label }), { parentElement: root, label, current: value });
    }
    get value() { return this.current; }
    set value(value) { this.current = String(value); }
    dispatchEvent(event) {
      if (this === range) this.attrs['aria-valuetext'] = this.value + 'x';
      if (this === input && event.type === 'input') {
        submit.disabled = !this.value;
        submit.innerText = submit.textContent + ' 1 ' + symbol + '\n≈ $100.00';
      }
    }
  }
  const input = new Field('Collateral amount', ''), range = new Field('Leverage', '25');
  const form = {
    'button[role="radio"]': radios, input: [input, range], 'input[type="range"]': [range],
    button: [...radios, usdc, balance, submit], '[role="tab"]': [market, limit],
    'input[type="checkbox"],[role="checkbox"],[role="switch"]': [extra],
  };
  root.querySelectorAll = selector => form[selector] ?? [];
  const rows = [], dialogs = [];
  const doc = {
    body: { textContent: 'No positions', append: banner => banners.push(banner) },
    hasFocus: () => v.focused,
    visibilityState: 'visible', defaultView: { HTMLInputElement: Field, Event },
    createElement: () => node(),
    querySelectorAll: selector => ({
      '[role="tab"]': [positions, orders, market, limit], '.perps-position-table-row': rows,
      'button, [role="button"]': accounts,
      '[role="dialog"], [role="alertdialog"], dialog[open]': dialogs,
      '[role="dialog"], [role="alertdialog"]': dialogs,
    }[selector] ?? root.querySelectorAll(selector)),
  };
  function addPosition(coin = symbol, side = 'Long', protection) {
    const cells = [coin + side + ' 10x', '$10', '$100 / $104', side === 'Long' ? '$90' : '$110',
      '$100.001 ' + coin, '$10.00', '--', 'Close'].map(t => node(t));
    cells[0].querySelectorAll = () => [node(coin)];
    cells[4].firstElementChild = node('$100.00');
    cells[4].children = [cells[4].firstElementChild, node('1 ' + coin)];
    if (protection !== undefined) {
      const cell = cells[6];
      cell.innerText = cell.textContent = protection ? 'View (' + protection + ')' : '';
      // Jupiter keeps the unlabeled add icon beside any existing View button.
      cell.children = (protection ? [cell.textContent, ''] : ['']).map(label => {
        const button = node(label);
        button.innerText = label;
        button.onclick = () => actions.push('TP/SL ' + coin);
        return button;
      });
      cell.querySelectorAll = selector => selector === 'button' ? cell.children : [];
    }
    const quick = node('', { 'aria-label': 'Quick close ' + coin });
    quick.onclick = () => {
      actions.push('quick');
      const yes = node('Confirm'), no = node('Dismiss');
      yes.onclick = () => {
        actions.push('confirm');
        dialogs.length = 0;
        const index = rows.findIndex(row => row.children === cells);
        assert.notEqual(index, -1);
        rows.splice(index, 1);
        positions.textContent = 'Positions (' + rows.length + ')';
      };
      const dialog = node('Close Entire Position? Close ' + coin + ' position.');
      dialog.querySelectorAll = () => [yes, no];
      dialogs.push(dialog);
    };
    cells[7].querySelectorAll = () => [quick];
    rows.push({ children: cells });
    positions.textContent = 'Positions (' + rows.length + ')';
    return cells;
  }
  const chrome = {
    runtime: {
      id: 'fixture', onMessage: { addListener: handler => { listeners.message = handler; } },
      async sendMessage(msg) {
        sent.push(structuredClone(msg));
        return msg.action === 'permit' ? v.permit(msg.stage) : v.reply?.();
      },
    },
    storage: {
      local: { async get(keys) {
        assert.deepEqual([...keys], ['runtime', 'limits']);
        return { runtime: v.runtime, limits: v.limits };
      } },
      onChanged: { addListener: handler => { listeners.storage = handler; } },
    },
  };
  const window = { addEventListener: (key, cb) => { listeners[key] = cb; } };
  window.top = window;
  const context = {
    document: doc, location, chrome, window, Date: { now: () => v.now },
    setInterval(fn, ms) {
      assert.equal(ms, 5000);
      assert.equal(v.timer, undefined);
      v.timer = fn;
      return 1;
    },
    clearInterval(id) { if (id === 1) v.timer = undefined; },
    setTimeout(fn, ms) { v.now += ms; v.wait?.(); queueMicrotask(fn); },
  };
  for (const source of sources) runInNewContext(source, context);
  const send = (action, args = {}, sender = { id: 'fixture' }) => new Promise(resolve => {
    const msg = { type: 'perpsLiveSession', action, symbol, token, expires: v.now + 12000, ...args };
    if (!listeners.message(msg, sender, result => resolve(structuredClone(result)))) resolve(null);
  });
  async function ready() {
    assert.deepEqual(await send('bind'), { ok: true, bound: true });
    assert.deepEqual(await send('read'), { ok: true, wallet, position: null, balance: 255, side: 'long' });
  }
  return Object.assign(v, { window, context, input, range, account, accounts, positions, orders, market, balance, extra, submit, dialogs,
    banners, location, listeners, doc, send, ready, addPosition, bridge: context.__smtPerpsBridge,
    open: args => send('open', { wallet, collateral: '10.00', reference: 100, side: 'long', permit, generation: 0, ...args }),
    close: (position, label = wallet) => send('close', { wallet: label, position, permit, generation: 0 }) });
}

test('only a fresh worker request can bind one visible dedicated USDC page without exposing a token', async () => {
  const v = venue();
  for (const sender of [{ id: 'other' }, { id: 'fixture', tab: { id: 9 } }]) {
    assert.equal(await v.send('bind', {}, sender), null);
  }
  for (const args of [{ symbol: 'ETH' }, { expires: v.now }, { expires: v.now + 15001 }, { token: '' }]) {
    assert.equal((await v.send('bind', args)).ok, false);
  }
  const saved = v.location.href;
  for (const href of [saved + '?x=1', saved.replace('USDC', 'JupUSD'), saved.replace('jup.ag', 'jup.ag.example')]) {
    v.location.href = href;
    assert.equal((await v.send('bind')).ok, false);
  }
  v.location.href = saved;
  v.focused = false;
  assert.deepEqual(await v.send('bind'), { ok: false, reason: 'focus_required' });
  v.focused = true;
  v.account.hidden = true;
  assert.equal((await v.send('bind')).bound, true);
  assert.equal((await v.send('read')).reason, 'wallet_unverified');
  assert.match(v.banners[0].children[0].children[0].textContent, /wallet button/i);
  v.account.hidden = false;
  v.focused = false;
  v.doc.visibilityState = 'hidden';
  const hidden = await v.send('read', { label: token });
  assert.deepEqual([hidden.wallet, hidden.hidden], [wallet, true]);
  assert.equal(JSON.stringify(v.banners).includes(token), false);
  assert.equal((await v.send('bind')).ok, false);
  assert.equal((await v.send('read', { token: 'different' })).ok, false);
  assert.equal((await v.send('stop', { expires: v.now - 1 })).stopped, true);
  assert.equal(v.timer, undefined);
  assert.equal((await v.send('bind')).ok, false);
  assert.equal((await v.open()).ok, false);
});

test('the bound tab sends only worker ticks and stops on lost context, missing, inactive or mismatched state', async () => {
  for (const reply of [
    () => { throw new Error('Extension context invalidated'); },
    () => ({ ok: false }), () => ({ ok: true }),
    () => ({ ok: true, result: { symbol: 'ETH', phase: 'waiting' } }),
    () => ({ ok: true, result: { symbol: 'SOL', phase: 'blocked' } }),
  ]) {
    const v = venue();
    await v.ready();
    v.focused = false;
    for (const phase of ['starting', 'waiting', 'opening', 'holding', 'closing']) {
      v.reply = () => ({ ok: true, result: { phase, symbol: 'SOL' } });
      await v.timer();
      assert.equal(typeof v.timer, 'function');
    }
    v.reply = reply;
    await v.timer();
    assert.equal(v.timer, undefined);
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.sent, Array(6).fill({ type: 'perpsLiveAuto', action: 'tick' }));
    assert.match(v.banners[0].children[0].children[0].textContent, /Check Jupiter/);
    assert.deepEqual(v.actions, []);
  }
});

test('only the latest verified read can update the banner, never over a pause or stop', async () => {
  const v = venue('BNB');
  await v.send('bind');
  const notice = v.banners[0].children[0].children[0];
  const report = (readAt, label = 'tv.pivot_points_standard · Waiting for an entry signal.') =>
    v.send('report', { readAt, label });
  assert.equal((await v.send('read', { readAt: 1 })).ok, true);
  v.dialogs.push({});
  assert.equal((await v.send('read', { readAt: 2 })).reason, 'dialog_open');
  assert.equal((await report(1)).ok, false);
  assert.equal((await report(2)).ok, false);
  assert.match(notice.textContent, /dialog is open.*Trading paused/);
  assert.equal((await v.open()).ok, false);
  v.dialogs.length = 0;
  assert.equal((await v.send('read', { readAt: 3 })).ok, true);
  assert.doesNotMatch(notice.textContent, /dialog/);
  assert.equal((await report(1)).ok, false);
  assert.equal((await report(3)).ok, true);
  assert.equal((await report(3, 'old')).ok, false);
  assert.match(notice.textContent, /BNB live auto · tv\.pivot_points_standard · Waiting/);
  for (const label of [token, permit, 'x'.repeat(161)]) {
    await v.send('read', { readAt: ++v.now });
    await report(v.now, label);
    assert.match(notice.textContent, /Check the strategy monitor/);
  }
  await v.send('read', { readAt: 4 });
  await v.send('stop');
  assert.equal((await report(4)).ok, false);
  assert.match(notice.textContent, /stopped/);
  assert.deepEqual(v.actions, []);
});

function compact(v, label = '8H…Pz') {
  const icon = { getAttribute: key => key === 'src' ? 'fixture-wallet.svg' : null };
  const address = { textContent: label };
  const button = v.account;
  button.contains = target => target === button || target === address;
  button.textContent = label;
  button.querySelectorAll = selector => ({
    'img[alt="Jupiter Wallet"]': [icon], 'span[translate="no"]': [address],
  }[selector] ?? []);
  return { icon, address, button };
}

test('the compact Jupiter HYPE header passes account and order checks without submitting a trade', async () => {
  const v = venue('HYPE');
  compact(v);
  await v.send('bind');
  v.doc.body.innerText = 'Loading positions';
  assert.equal((await v.send('read')).reason, 'positions_unverified');
  v.doc.body.innerText = 'No positions';
  v.accounts[0] = { ...v.account };
  const { clicks } = bareOrders(v);
  for (let i = 0; i < 2; i++) {
    const result = await v.send('read');
    assert.equal(result.wallet, '8H…Pz');
    assert.equal(result.ok, true);
    assert.equal(JSON.stringify(result).includes('fixture-wallet'), false);
  }
  assert.deepEqual(clicks, ['Open Orders', 'Positions (0)', 'Open Orders', 'Positions (0)']);
  v.listeners.click({ isTrusted: true, target: v.account });
  assert.equal((await v.send('read')).ok, false);
  assert.deepEqual(v.sent, [{ type: 'perpsLiveAuto', action: 'stop' }]);
  assert.deepEqual(v.actions, []);
});

function bnbWithProtection() {
  const v = venue('BNB');
  const eth = v.addPosition('ETH', 'Short', 1);
  const ant = v.addPosition('ANT', 'Long', 0);
  v.positions.textContent = 'Positions(2)';
  Object.defineProperty(v.positions, 'innerText', { get: () => v.positions.textContent.replace(/\s*\(/, '\n(') });
  v.orders.innerText = 'Open Orders\n(1)';
  v.orders.textContent = 'Open Orders(1)';
  return { v, eth, ant };
}

test('selected positions and orders that could belong to the selected coin block startup', async () => {
  for (const [side, orders, reason, expected] of [
    ['Long', 2, 'existing_positions_and_orders', '1 HYPE position and 2 open orders'],
    ['Long', 0, 'existing_positions', '1 HYPE position'],
    ['Short', 0, 'existing_positions', '1 HYPE position'],
    [null, 1, 'open_orders', '1 open order'],
  ]) {
    const v = venue('HYPE');
    compact(v);
    v.addPosition('BTC');
    if (side) v.addPosition('HYPE', side);
    v.orders.innerText = v.orders.textContent = 'Open Orders (' + orders + ')';
    await v.send('bind');
    assert.deepEqual(await v.send('read'), { ok: false, reason });
    const [notice, button] = v.banners[0].children[0].children;
    const warning = orders ? ' Could not rule out an order for HYPE.' : '';
    assert.equal(notice.textContent, 'HYPE live auto did not start. Jupiter showed ' + expected + '.' + warning + ' No order was submitted.');
    const before = notice.textContent;
    assert.equal((await v.send('stop', { stopCode: reason })).stopped, true);
    assert.equal(button.disabled, true);
    assert.equal(v.timer, undefined);
    assert.equal(notice.textContent, before);
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
  for (const invalidate of [
    v => { v.orders.innerText = v.orders.textContent = 'Open Orders (0)'; },
    v => { bareOrders(v); },
    v => { v.orders.innerText = v.orders.textContent = 'Open Orders (2)'; },
    v => { v.positions.textContent = 'Positions (3)'; },
    v => { v.positions.textContent = 'Positions'; },
    v => { v.orders.innerText = 'Open Orders (2)'; },
    v => { v.orders.attrs['aria-busy'] = 'true'; },
    (v, cell) => { cell.hidden = true; },
    (v, cell) => { cell.children[0].hidden = true; },
    (v, cell) => { cell.children[0].disabled = true; },
    (v, cell, eth) => { eth[4].children[1].textContent = '1 BNB'; },
    (v, cell) => { cell.innerText = cell.textContent = 'View (1) pending'; },
    (v, cell) => { cell.innerText = ''; },
    v => { v.orders.innerText = v.orders.textContent = 'Open Orders (2)'; v.addPosition('ETH', 'Short', 1); },
    v => v.addPosition('BTC', 'Long', 1),
    v => v.addPosition('BNB', 'Short', 1),
  ]) {
    const { v, eth } = bnbWithProtection();
    invalidate(v, eth[6], eth);
    await v.send('bind');
    assert.equal((await v.send('read')).ok, false);
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
});

test('counts alone never establish which coin is open, and a complete table can recover after hydration', async () => {
  const v = venue('HYPE');
  await v.send('bind');
  v.doc.body.innerText = 'Loading positions';
  v.positions.textContent = 'Positions (2)';
  v.orders.textContent = 'Open Orders (1)';
  assert.equal((await v.send('read')).reason, 'positions_unverified');
  v.addPosition('BTC');
  v.positions.textContent = 'Positions (2)';
  assert.equal((await v.send('read')).reason, 'positions_unverified');
  assert.equal((await v.open()).ok, false);
  v.addPosition('ETH', 'Short', 1);
  v.positions.innerText = 'Positions (3)';
  assert.equal((await v.send('read')).reason, 'positions_unverified');
  v.positions.innerText = v.positions.textContent;
  const read = await v.send('read');
  assert.equal(read.ok, true);
  assert.equal(read.position, null);
  assert.deepEqual(v.actions, []);
});

test('other positions and their verified TP/SL orders survive entry, reconciliation and exact close', async () => {
  for (const bare of [false, true]) {
    const v = venue('SOL');
    v.addPosition('BTC');
    v.addPosition('SOL2', 'Short');
    if (bare) bareOrders(v);
    else v.positions.textContent = 'Positions2';
    await v.ready();
    assert.equal((await v.open()).clicked, true);
    assert.equal((await v.send('read')).position, null);
    assert.equal((await v.open()).reason, 'position_pending');
    v.addPosition('SOL');
    const { position } = await v.send('read');
    assert.equal(position.coin, 'SOL');
    const all = () => Array.from(v.bridge.readPositions(v.doc).positions, row => row.coin);
    assert.deepEqual(all(), ['BTC', 'SOL2', 'SOL']);
    assert.equal((await v.close({ ...position, coin: 'BTC' })).ok, false);
    assert.equal((await v.close(position)).clicked, true);
    assert.deepEqual(all(), ['BTC', 'SOL2']);
    assert.equal((await v.send('read')).position, null);
    assert.equal((await v.open({ side: 'short' })).clicked, true);
    assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm', 'Short', ['Short/Sell', '10.00', '10']]);
  }
  for (const total of [1, 3]) {
    const { v } = bnbWithProtection();
    if (total === 3) {
      v.addPosition('BTC', 'Long', 2);
      v.orders.innerText = v.orders.textContent = 'Open Orders (3)';
    }
    const rows = v.doc.querySelectorAll('.perps-position-table-row');
    const before = [...rows];
    await v.ready();
    assert.equal((await v.open()).clicked, true);
    v.addPosition('BNB', 'Long', 0);
    const { position } = await v.send('read');
    assert.equal(position.coin, 'BNB');
    assert.equal((await v.close(position)).clicked, true);
    assert.equal((await v.send('read')).position, null);
    assert.deepEqual(rows, before);
    assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm']);
  }
});

test('the final submit grant rechecks the selected coin in both directions and all order evidence', async () => {
  for (const [coin, side] of [['SOL', 'Long'], ['SOL', 'Short'], ['ETH', 'Long']]) {
    const v = venue('SOL');
    v.addPosition('BTC');
    await v.ready();
    v.permit = () => { v.addPosition(coin, side); return allowed; };
    const result = await v.open();
    assert.equal(result.ok, coin === 'ETH');
    assert.deepEqual(v.actions, coin === 'ETH' ? [['Long/Buy', '10.00', '10']] : []);
    assert.deepEqual(v.sent.map(m => m.stage), ['submit']);
  }
  for (const move of [false, true]) {
    const { v, eth, ant } = bnbWithProtection();
    await v.ready();
    v.permit = () => {
      // Even another non-BNB order is different evidence for this press.
      if (move) [eth[6], ant[6]] = [ant[6], eth[6]];
      else eth[6].hidden = true;
      return allowed;
    };
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.sent.map(m => m.stage), ['submit']);
    assert.deepEqual(v.actions, []);
  }
});

test('the final banner uses only known reasons, never worker text or a stale wallet warning', async () => {
  for (const [stopCode, expected] of [
    ['dashboard_closed', /dashboard closed or reloaded/], ['disabled', /permission was revoked/],
    ['confirmation_timeout', /Confirmation timed out/], ['request_unconfirmed', /Order response unknown/],
    ['wallet_unverified', /wallet button/], [token, /See the Perps dashboard/],
  ]) {
    const v = venue();
    await v.send('bind');
    v.account.hidden = true;
    assert.equal((await v.send('read')).reason, 'wallet_unverified');
    await v.send('stop', { stopCode, message: token });
    const notice = v.banners[0].children[0].children[0].textContent;
    assert.match(notice, expected);
    assert.equal(notice.includes(token), false);
    assert.deepEqual(v.actions, []);
  }
});

test('a short label alone, lookalikes, conflicting, hidden or disconnected controls never authorize an entry', async () => {
  for (const change of [
    (v, { button }) => { button.querySelectorAll = () => []; },
    (v, { button }) => { button.closest = () => null; },
    (v, { button }) => { button.textContent = '0O…1l'; },
    (v, { address }) => { address.textContent = '8H…Jm'; },
    (v, { address }) => { address.checkVisibility = () => false; },
    (v, { icon }) => { icon.checkVisibility = () => false; },
    (v, { button }) => { v.accounts.push({ ...button }); },
    (v, { button }) => { v.accounts.push({ ...button, textContent: 'Connect Wallet' }); },
    (v, { button }) => { button.textContent = 'alias'; v.accounts.push({ textContent: wallet }); },
    (v, { button }) => { button.textContent = wallet; button.closest = () => null; },
    (v, { button }) => {
      button.textContent = wallet;
      button.querySelectorAll = () => [];
      button.closest = selector => selector === 'header' ? { textContent: 'Account name ' + wallet } : null;
    },
  ]) {
    const v = venue('HYPE');
    change(v, compact(v));
    await v.send('bind');
    assert.equal((await v.send('read')).ok, false);
    assert.equal((await v.open({ wallet: '8H…Pz' })).ok, false);
    assert.deepEqual(v.actions, []);
  }
});

test('a replaced compact wallet control or a changed label during authorization cannot press Buy', async () => {
  for (const change of [
    (v, { button }) => { v.accounts[0] = { ...button }; },
    (v, { button }) => { button.attrs['aria-expanded'] = 'true'; },
    v => { compact(v); },
    (v, { icon }) => { icon.getAttribute = () => 'other.svg'; },
    (v, { button, address }) => { button.textContent = address.textContent = '9A…Nv'; },
  ]) {
    const v = venue('HYPE');
    const controls = compact(v);
    await v.send('bind');
    const result = await v.send('read');
    assert.equal(result.ok, true);
    let checked = false;
    v.permit = () => { checked = true; change(v, controls); return allowed; };
    assert.equal((await v.open({ wallet: result.wallet })).ok, false);
    assert.equal(checked, true);
    assert.deepEqual(v.actions, []);
  }
});

test('a hidden table at phone width cannot imply a flat account, and a fresh wide read can recover', async () => {
  const v = venue('JUP');
  v.addPosition('ETH', 'Short');
  const row = v.doc.querySelectorAll('.perps-position-table-row')[0];
  row.checkVisibility = () => v.window.innerWidth >= 1440;
  v.window.innerWidth = 627;
  await v.send('bind');
  assert.deepEqual(await v.send('read'), { ok: false, reason: 'compact_layout', width: 627 });
  assert.equal((await v.open()).ok, false);
  assert.deepEqual(v.actions, []);
  v.window.innerWidth = 1680;
  const account = await v.send('read');
  assert.equal(account.ok, true);
  assert.equal(account.position, null);
});

test('account errors override cached positions and empty placeholders including errors while checking orders', async () => {
  for (const message of ['Trading account not found', 'Failed to fetch positions', 'Error loading open orders']) {
    const v = venue('JUP');
    await v.ready();
    v.doc.body.innerText = message + '. No positions';
    assert.equal((await v.send('read')).reason, 'account_read_failed');
    v.addPosition('ETH');
    assert.equal((await v.send('read')).reason, 'account_read_failed');
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
  const v = venue('JUP');
  bareOrders(v);
  await v.send('bind');
  v.wait = () => { v.doc.body.innerText = 'Unable to load orders. No orders'; };
  assert.equal((await v.send('read')).reason, 'account_read_failed');
  assert.deepEqual(v.actions, []);
});

test('live reads require an unambiguous wallet, complete venue state and available USDC controls', async () => {
  for (const change of [
    v => v.accounts.push({ ...v.account, textContent: 'F8z3...p1k5' }), v => { v.account.textContent = 'Connect Wallet'; },
    v => { v.account.textContent = '0O00…IIII'; }, v => { v.orders.textContent = 'Open Orders'; },
    v => { v.orders.textContent = 'Open Orders (1)'; }, v => { v.positions.textContent = 'Positions (1)'; },
    v => { v.market.attrs['aria-selected'] = 'false'; }, v => { v.doc.body.textContent = 'Loading positions'; },
    v => { v.doc.body.innerText = 'hydrating'; }, v => { v.addPosition()[4].firstElementChild = null; },
    v => { v.extra.checked = true; }, v => { v.balance.textContent = 'unknown'; }, v => v.dialogs.push({}),
    v => v.addPosition('???'), v => { v.addPosition(); v.addPosition(); }, v => { v.addPosition()[2].textContent = '???'; },
    v => { v.addPosition('BTC'); v.positions.textContent = 'Positions (2)'; },
    v => { v.addPosition('BTC'); v.positions.attrs['aria-busy'] = 'true'; },
    v => { v.addPosition('BTC')[0].querySelectorAll = () => [{ textContent: 'BTC', checkVisibility: () => false }]; },
    v => { v.addPosition('BTC')[0].querySelectorAll = () => [{ textContent: 'BTC' }, { textContent: 'SOL' }]; },
    v => { v.addPosition('BTC'); v.addPosition('SOL', 'Long'); v.addPosition('SOL', 'Short'); },
  ]) {
    const v = venue();
    await v.ready();
    change(v);
    assert.equal((await v.send('read')).ok, false);
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
});

function setSize(cells, usd, units) {
  cells[4].firstElementChild.textContent = usd;
  cells[4].children[1].textContent = units;
  cells[4].textContent = usd + units;
}

test('Perps tracks exact ZEC ownership through USD mark changes, including during order checks and close', async () => {
  const v = venue('ZEC');
  bareOrders(v);
  await v.ready();
  assert.equal((await v.open()).clicked, true);
  const cells = v.addPosition();
  cells[2].textContent = '$815.34 / $814.25';
  cells[3].textContent = '$745.60';
  cells[5].textContent = '$4.98';
  setSize(cells, '$48.86', '0.06 ZEC');
  const { position } = await v.send('read');
  cells[2].textContent = '$815.34 / $812.86';
  setSize(cells, '$48.77', '0.06 ZEC');
  const next = await v.send('read');
  assert.equal(samePosition(next.position, position), true);
  assert.equal(next.position.sizeBase, '0.06');
  assert.equal(next.position.sizeUsd, 48.77);
  assert.equal(next.position.collateralUsd, 4.98);
  for (const change of [{ sizeBase: '0.061' }, { sizeBase: undefined },
    { entryText: '$815.35' }, { entry: 815.35 }, { side: 'short' }, { coin: 'BTC' }]) {
    const changed = { ...position, ...change };
    assert.equal(samePosition(changed, position), false);
    assert.equal((await v.close(changed)).ok, false);
  }
  // GUM settles funding into the collateral, also between two reads of a close.
  v.wait = () => {
    setSize(cells, '$48.76', '0.0600 ZEC');
    cells[5].textContent = cells[5].textContent === '$4.97' ? '$4.96' : '$4.97';
  };
  v.permit = stage => {
    setSize(cells, stage === 'quick' ? '$48.72' : '$48.70', '0.06 ZEC');
    cells[5].textContent = stage === 'quick' ? '$4.95' : '$5.02';
    return allowed;
  };
  assert.equal((await v.close(position)).clicked, true);
  assert.deepEqual(v.actions.slice(1), ['quick', 'confirm']);
});

test('Perps cannot infer base quantity from USD or use ambiguous, hidden or malformed size labels', async () => {
  for (const invalid of [
    size => { size.children.pop(); }, size => { size.children.push(size.children[1]); },
    size => { size.children[1].hidden = true; }, size => { size.firstElementChild.hidden = true; },
    ...['0 SOL', '-1 SOL', '0.1 BTC', '1.3', '1.00 SOL 2 SOL', '1,23 SOL', '1e2 SOL', '$2 SOL'].map(value =>
      size => { size.children[1].textContent = value; }),
  ]) {
    const v = venue();
    await v.ready();
    const cells = v.addPosition();
    invalid(cells[4]);
    assert.equal((await v.send('read')).reason, 'positions_unverified');
    assert.deepEqual(v.actions, []);
  }
});

test('an order on another coin can change the free USDC during a close but not during an entry', async () => {
  for (const stage of ['quick', 'confirm']) {
    const v = venue();
    await v.ready();
    await v.open();
    v.addPosition();
    const { position } = await v.send('read');
    v.permit = current => {
      if (stage === current) v.balance.textContent = '244.5 USDC';
      return allowed;
    };
    assert.equal((await v.close(position)).clicked, true, stage);
    assert.deepEqual(v.actions.slice(1), ['quick', 'confirm']);
  }
  const v = venue();
  await v.ready();
  v.permit = () => { v.balance.textContent = '244.5 USDC'; return allowed; };
  assert.equal((await v.open()).ok, false);
  assert.deepEqual(v.actions, []);
});

test('a base quantity change at a constant USD size cancels Perps close authorization', async () => {
  for (const stage of ['quick', 'confirm']) {
    const v = venue();
    await v.ready();
    assert.equal((await v.open()).clicked, true);
    const cells = v.addPosition();
    const { position } = await v.send('read');
    v.permit = current => {
      if (stage === current) setSize(cells, '$100.00', '1.000000000000000001 SOL');
      return allowed;
    };
    assert.equal((await v.close(position)).ok, false);
    assert.deepEqual(v.actions.slice(1), stage === 'quick' ? [] : ['quick']);
  }
});

const exitOnly = { entry: 815.34, side: 'long', sizeBase: '0.06' };
function zecHolding(v) {
  const cells = v.addPosition('ZEC');
  cells[2].textContent = '$815.34 / $812.86';
  cells[3].textContent = '$745.60';
  cells[5].textContent = '$4.98';
  setSize(cells, '$48.77', '0.06 ZEC');
  return cells;
}

test('exit-only grant binds one matching existing position, never opens and cannot bind to a later replacement', async () => {
  const v = venue('ZEC');
  bareOrders(v);
  const cells = zecHolding(v);
  v.addPosition('ETH');
  assert.equal((await v.send('bind', { exitOnly })).bound, true);
  assert.equal((await v.open()).ok, false);
  const { position } = await v.send('read');
  assert.equal(position?.sizeBase, '0.06');
  assert.equal((await v.open()).ok, false);
  setSize(cells, '$48.66', '0.06 ZEC');
  cells[5].textContent = '$4.97';
  assert.equal((await v.close(position)).clicked, true);
  assert.equal((await v.send('read')).position, null);
  assert.equal((await v.open()).ok, false);
  zecHolding(v);
  await v.send('read');
  assert.equal((await v.close(position)).ok, false);
  assert.deepEqual(v.actions, ['quick', 'confirm']);
});

test('exit-only requires a complete exact match and keeps normal order, account and wallet checks', async () => {
  for (const change of [{ entry: 815.33 }, { side: 'short' }, { sizeBase: '0.061' }, null]) {
    const v = venue('ZEC');
    await v.send('bind', { exitOnly: { ...exitOnly, ...change } });
    if (change) zecHolding(v);
    assert.equal((await v.send('read')).reason, 'position_mismatch');
    assert.equal((await v.send('read')).ok, false);
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
  for (const bad of [false, null, {}, { ...exitOnly, entry: '815.34' },
    { ...exitOnly, sizeBase: '0' }, { ...exitOnly, side: 'buy' }]) {
    const v = venue('ZEC');
    assert.equal((await v.send('bind', { exitOnly: bad })).reason, 'bind_refused');
  }
  for (const change of [
    v => { v.orders.textContent = 'Open Orders (1)'; },
    v => { v.account.textContent = 'Connect Wallet'; },
    v => { v.input.value = '1'; },
    v => { v.doc.body.innerText = 'Failed to load positions'; },
    (v, cells) => { cells[5].textContent = '—'; },
  ]) {
    const v = venue('ZEC');
    const cells = zecHolding(v);
    await v.send('bind', { exitOnly });
    change(v, cells);
    assert.equal((await v.send('read')).ok, false);
    assert.deepEqual(v.actions, []);
  }
  const v = venue('ZEC');
  zecHolding(v);
  await v.send('bind', { exitOnly });
  const { position } = await v.send('read');
  v.account.textContent = '9XZZ…8QzY';
  assert.equal((await v.close(position)).ok, false);
  assert.deepEqual(v.actions, []);
});

test('a redrawn wallet button keeps a held position only while label, icon and the exact position match', async () => {
  const label = '8H…Pz';
  async function holding() {
    const v = venue('ZEC');
    const controls = compact(v), cells = zecHolding(v);
    await v.send('bind', { exitOnly });
    assert.equal((await v.send('read')).ok, true);
    return { v, cells, controls };
  }
  const redraw = v => {
    const button = v.accounts[0] = { ...v.account };
    v.account = button;
    return compact(v);
  };
  const { v } = await holding();
  for (let i = 0; i < 3; i++) {
    redraw(v);
    assert.equal((await v.send('read')).ok, true, 'React can remount the header after the computer sleeps');
  }
  // Disconnected for a moment after a wake, then back with the same account.
  const { textContent, querySelectorAll } = v.account;
  Object.assign(v.account, { textContent: 'Connect Wallet', querySelectorAll: () => [] });
  assert.equal((await v.send('read')).reason, 'wallet_disconnected');
  Object.assign(v.account, { textContent, querySelectorAll });
  redraw(v);
  const { position } = await v.send('read');
  assert.equal(position?.sizeBase, '0.06');
  // The new button can appear before the table has any rows again.
  redraw(v);
  const rows = v.doc.querySelectorAll('.perps-position-table-row'), listed = rows.splice(0);
  v.positions.textContent = 'Positions (0)';
  for (let i = 0; i < 2; i++) assert.deepEqual(await v.send('read'), { ok: false, reason: 'position_unlisted' });
  rows.push(...listed);
  v.positions.textContent = 'Positions (1)';
  assert.equal((await v.send('read')).ok, true);
  assert.equal((await v.close(position, label)).clicked, true);
  assert.deepEqual(v.actions, ['quick', 'confirm']);

  for (const change of [
    ({ cells }) => setSize(cells, '$48.77', '0.061 ZEC'),
    ({ cells }) => { cells[2].textContent = '$815.35 / $812.86'; },
    ({ v }) => { v.account.textContent = '9A…Nv'; v.account.querySelectorAll('span[translate="no"]')[0].textContent = '9A…Nv'; },
    ({ v }) => { v.account.querySelectorAll('img[alt="Jupiter Wallet"]')[0].getAttribute = () => 'other.svg'; },
  ]) {
    const held = await holding();
    redraw(held.v);
    change(held);
    assert.equal((await held.v.send('read')).reason, 'wallet_changed');
    assert.deepEqual(held.v.actions, []);
  }
  // Without a holding there is nothing that proves the account.
  const flat = venue('ZEC');
  compact(flat);
  await flat.send('bind');
  assert.equal((await flat.send('read')).ok, true);
  redraw(flat);
  assert.equal((await flat.send('read')).reason, 'wallet_changed');
});

test('every live market supports an exact entry, matched quick close and another entry after flat reconciliation', async () => {
  for (const symbol of ['SOL', 'BTC', 'ETH', 'ZEC', 'HYPE', 'NEAR', 'JUP', 'BNB', 'L2']) {
    const v = venue(symbol);
    await v.ready();
    assert.equal((await v.open({ wallet: 'wrong' })).ok, false);
    assert.deepEqual(await v.open(), { ok: true, clicked: true });
    assert.equal((await v.open()).ok, false);
    v.addPosition();
    const { position } = await v.send('read');
    assert.equal(position.sizeUsd, 100);
    assert.equal(position.collateralUsd, 10);
    assert.equal(position.size, '$100.001 ' + symbol);
    assert.equal((await v.close({ ...position, size: '$42.00' })).ok, false);
    assert.deepEqual(await v.close(position), { ok: true, clicked: true });
    assert.equal((await v.close(position)).ok, false);
    assert.equal((await v.open()).ok, false);
    assert.equal((await v.send('read')).position, null);
    assert.deepEqual(await v.open({ side: 'short' }), { ok: true, clicked: true });
    assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm', 'Short', ['Short/Sell', '10.00', '10']]);
    assert.deepEqual(v.sent, ['submit', 'quick', 'confirm', 'submit'].map(stage =>
      ({ type: 'perpsLiveAuto', action: 'permit', id: permit, stage })));
    assert.equal(JSON.stringify(v.banners).includes(permit), false);
  }
});

test('manual positions and amounts, changed route, disabled submit and unapproved sizes never submit', async () => {
  const old = venue();
  await old.ready();
  old.addPosition();
  assert.equal((await old.close((await old.send('read')).position)).ok, false);
  assert.equal((await old.open()).ok, false);
  for (const collateral of ['0', '1e1', 1, '-1', '100.01', '1.003', '5 ', 'NaN']) {
    const v = venue();
    await v.ready();
    assert.equal((await v.open({ collateral })).ok, false);
    assert.deepEqual(v.actions, []);
  }
  const entered = venue();
  await entered.ready();
  entered.input.value = '2';
  assert.equal((await entered.open()).ok, false);
  assert.equal(entered.input.value, '2');
  for (const change of [
    v => { v.location.href = v.location.href.replace('SOL', 'BTC'); },
    v => { v.submit.disabled = true; }, v => { v.input.value = '50'; }, v => { v.orders.textContent = 'Open Orders (1)'; },
    v => { v.account.textContent = '8HkS…6kaY'; }, v => { v.now += 12000; }, v => { v.runtime.killSwitch = true; },
  ]) {
    const v = venue();
    await v.ready();
    v.wait = () => { if (v.input.value) change(v); };
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
});

test('manual edits, kill or Stop cancel a pending submit and revoke this document immediately', async () => {
  for (const cancel of [
    v => v.listeners.input({ isTrusted: true, target: v.input }),
    v => v.listeners.storage({ runtime: { newValue: { killSwitch: true } } }, 'local'),
    v => v.listeners.storage({ limits: { newValue: { killSwitch: true } } }, 'local'),
    v => v.banners[0].children[0].children[1].click(),
    v => v.listeners.pagehide(),
  ]) {
    const v = venue();
    await v.ready();
    v.wait = () => cancel(v);
    assert.equal((await v.open()).ok, false);
    assert.equal((await v.send('read')).ok, false);
    assert.deepEqual(v.sent, [{ type: 'perpsLiveAuto', action: 'stop' }]);
    assert.deepEqual(v.actions, []);
  }
});

test('dialog confirmation requires the same wallet, position, consent and a non-expired command', async () => {
  for (const cancel of [
    v => v.send('stop'), v => { v.runtime.killSwitch = true; },
    v => { v.account.textContent = 'Jh4n…2kFD'; }, v => { v.now += 12000; },
    (v, row) => { row[2].textContent = '$101 / $104'; }, v => { v.dialogs[0].textContent = 'Close Entire Position? SOLO'; },
  ]) {
    const v = venue();
    await v.ready();
    await v.open();
    const row = v.addPosition();
    const { position } = await v.send('read');
    v.wait = () => cancel(v, row);
    assert.equal((await v.close(position)).ok, false);
    assert.equal((await v.close(position)).ok, false);
    assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick']);
  }
});

test('a session reserves its document against Scalp and manual drafts until navigation', async () => {
  const v = venue('ZEC');
  const request = { symbol: 'ZEC', collateral: '10', side: 'long' };
  const draft = tab => tab.bridge.stageTicket(tab.doc, request, { stillValid: () => true });
  const other = venue('ZEC');
  const pendingDraft = draft(other);
  assert.equal((await other.send('bind')).reason, 'page_busy');
  await pendingDraft;
  assert.equal((await other.send('bind')).reason, 'page_busy');
  await v.ready();
  assert.equal(v.bridge.liveReserved(v.doc), true);
  for (const afterStop of [false, true]) {
    if (afterStop) await v.send('stop');
    assert.equal((await draft(v)).reason, 'live_tab_reserved');
    assert.equal((await v.bridge.openPosition(v.doc, { side: 'long', fraction: 1 })).reason, 'live_tab_reserved');
    assert.equal((await v.bridge.closePosition(v.doc, { coin: 'ZEC', side: 'long', entryText: '$100' })).reason, 'live_tab_reserved');
    assert.deepEqual(v.actions, []);
    assert.equal(v.input.value, '');
  }
});

test('each submit rechecks the worker, both kill switches, runtime generation and exact form after approval', async () => {
  for (const override of [{ permit: '' }, { permit: null }, { generation: undefined }, { generation: -1 }, { generation: 1 }]) {
    const v = venue();
    await v.ready();
    assert.equal((await v.open(override)).ok, false);
    assert.equal(v.input.value, '');
    assert.deepEqual(v.actions, []);
  }
  for (const respond of [
    () => undefined, () => { throw new Error('worker lost'); }, () => ({ ok: false, result: { permitted: true } }),
    () => ({ ok: true, result: { permitted: false } }), () => ({ ok: true, result: { permitted: 1 } }),
    v => { v.runtime = undefined; return allowed; }, v => { v.runtime = {}; return allowed; },
    v => { v.limits = undefined; return allowed; }, v => { v.limits.killSwitch = true; return allowed; },
    v => { v.runtime.stopGeneration = 1; return allowed; }, v => { v.runtime.stopGeneration = null; return allowed; },
    v => { v.account.textContent = 'F8z3...p1k5'; return allowed; }, v => { v.input.value = '100'; return allowed; },
    v => { v.submit.innerText = 'Long/Buy 1 SOL\n≈ $104.00'; return allowed; },
    v => { v.range.attrs['aria-valuetext'] = '100x'; return allowed; },
    v => { v.now += 12000; return allowed; }, v => { v.range.value = '100'; return allowed; },
    v => { v.location.href += '#other'; return allowed; }, v => { v.send('stop'); return allowed; },
  ]) {
    const v = venue();
    await v.ready();
    v.permit = () => respond(v);
    assert.equal((await v.open()).ok, false);
    assert.equal(v.sent.filter(msg => msg.action === 'permit').length, 1);
    assert.deepEqual(v.actions, []);
  }
});

test('quick close and confirmation require separate grants and recheck the expected position', async () => {
  for (const required of ['quick', 'confirm']) {
    for (const invalidate of [
      () => ({ ok: true, result: { permitted: false } }), () => { throw new Error('worker lost'); },
      (v, row) => { setSize(row, '$100.00', '1.1 SOL'); return allowed; },
      (v, row) => { row[2].textContent = '$100.01 / $104'; return allowed; },
      v => { v.runtime.killSwitch = true; return allowed; },
      v => { v.orders.textContent = 'Open Orders (1)'; return allowed; },
      v => { v.account.textContent = '8HkS…5kPz'; return allowed; },
    ]) {
      const v = venue();
      await v.ready();
      await v.open();
      const row = v.addPosition();
      const { position } = await v.send('read');
      v.permit = stage => stage === required ? invalidate(v, row) : allowed;
      assert.equal((await v.close(position)).ok, false);
      assert.equal(v.sent.filter(msg => msg.stage === required).length, 1);
      assert.deepEqual(v.actions.slice(1), required === 'confirm' ? ['quick'] : []);
    }
    const { v, eth } = bnbWithProtection();
    await v.ready();
    assert.equal((await v.open()).clicked, true);
    const bnb = v.addPosition('BNB', 'Long', 0);
    const { position } = await v.send('read');
    v.permit = stage => {
      // Same total, but the only protective order now belongs to BNB.
      if (stage === required) [eth[6], bnb[6]] = [bnb[6], eth[6]];
      return allowed;
    };
    assert.equal((await v.close(position)).ok, false);
    assert.deepEqual(v.sent.map(m => m.stage), required === 'confirm' ? ['submit', 'quick', 'confirm'] : ['submit', 'quick']);
    assert.deepEqual(v.actions.slice(1), required === 'confirm' ? ['quick'] : []);
  }
});

test('a live grant needs two exact quantity, notional and leverage echoes on a non-submit button', async () => {
  for (const change of [
    v => { v.submit.type = 'submit'; }, v => { v.range.attrs['aria-valuetext'] = '20x'; },
    ...['Long/Buy', 'Long/Buy 0 SOL\n≈ $99.00', 'Short/Sell 1 SOL\n≈ $99.00', 'Long/Buy 1 BTC\n≈ $99.00',
      'Long/Buy 1 SOL\n≈ $100.02', 'Long/Buy 1 SOL\n≈ $89.99', 'Long/Buy 1 SOL≈ $99.00',
      'Long/Buy 10 SOL\n≈ $100.00', 'Long/Buy 1 SOL\n≈ $99.00 extra'].map(label => v => { v.submit.innerText = label; }),
  ]) {
    const v = venue();
    await v.ready();
    let reads = 0;
    v.wait = () => { if (v.input.value && ++reads > 1) change(v); };
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
    assert.deepEqual(v.sent, []);
  }
});

function bareOrders(v, message = 'No open orders') {
  const clicks = [], rows = [];
  const { orders, positions } = v;
  orders.innerText = orders.textContent = 'Open Orders';
  const box = orders.parentElement = {
    innerText: 'Open Orders\nPosition\nType\nTrigger Price\nOrder Size\nFilled Size\nCollateral\n' + message,
    querySelectorAll: () => rows, parentElement: v.doc.body,
  };
  for (const tab of [orders, positions]) tab.onclick = () => {
    clicks.push(tab.textContent);
    orders.attrs['aria-selected'] = String(tab === orders);
    positions.attrs['aria-selected'] = String(tab === positions);
  };
  return { clicks, box, rows };
}

test('a bare Open Orders tab requires a current scoped empty list and rechecks before each order', async () => {
  const v = venue();
  const { clicks } = bareOrders(v);
  await v.ready();
  assert.deepEqual(clicks, ['Open Orders', 'Positions (0)']);
  assert.equal((await v.open()).clicked, true);
  assert.equal(clicks.length, 6); // Decision, preparation and final order check.
  v.addPosition();
  const { position } = await v.send('read');
  assert.equal((await v.close(position)).clicked, true);
  assert.equal(clicks.length, 10);
  assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm']);
  const stale = venue();
  bareOrders(stale, 'No orders');
  await stale.ready();
  stale.permit = () => { stale.now += 4000; return allowed; };
  assert.equal((await stale.open()).ok, false);
  assert.deepEqual(stale.actions, []);
});

test('missing count never means zero on loading, wallet prompts, order rows or ownership changes', async () => {
  for (const modify of [
    (v, panel) => { panel.box.innerText = 'No orders'; },
    (v, panel) => { panel.box.innerText += ' Connect your wallet'; },
    (v, panel) => { panel.box.innerText = panel.box.innerText.replace('No open orders', 'Loading'); },
    (v, panel) => { panel.rows.push({}); },
    v => { v.orders.type = 'submit'; },
    v => { v.wait = () => { v.account.textContent = 'F8z3...p1k5'; }; },
    v => { v.wait = () => { v.balance.textContent = '254 USDC'; }; },
    v => { v.wait = () => { v.orders.innerText = v.orders.textContent = 'Open Orders (1)'; }; },
  ]) {
    const v = venue();
    await v.ready();
    const panel = bareOrders(v);
    modify(v, panel);
    assert.equal((await v.send('read')).ok, false);
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
});

// Inject the platform observer only in these cases. Each mutation can happen
// and disappear between reads. The real bridge still performs every check.
function notices(v) {
  const visible = [], active = new Set(), timers = new Set();
  const query = v.doc.querySelectorAll, timeout = v.context.setTimeout;
  v.doc.querySelectorAll = selector => selector.includes('data-sonner-toast') ? visible : query(selector);
  Object.assign(v.context, {
    MutationObserver: class {
      constructor(callback) { this.callback = callback; }
      observe() { active.add(this); }
      disconnect() { active.delete(this); }
    },
    setTimeout(fn, ms) { if (ms !== 90000) return timeout(fn, ms); timers.add(fn); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
  });
  function add(innerText, { dialog = false, hidden = false, own = false, fleeting = false } = {}) {
    const node = {
      innerText, isConnected: true, nodeType: 1, checkVisibility: () => !hidden,
      matches: selector => selector.includes('data-sonner-toast') || dialog,
      closest: selector => selector.includes('smt-') ? (own ? node : null) : node,
    };
    visible.push(node);
    for (const watcher of active) watcher.callback([{ target: v.doc.body, addedNodes: [node] }]);
    if (fleeting) { visible.pop(); node.isConnected = false; }
    return node;
  }
  return { add, active, timers };
}

test('only new order notices on the dedicated market reach diagnostics as bounded codes', async () => {
  const v = venue('ZEC'), page = notices(v);
  page.add('Transaction failed');
  await v.ready();
  assert.equal(page.active.size, 0);
  const submit = v.submit.onclick;
  v.submit.onclick = () => {
    submit();
    page.add('ETH order rejected');
    page.add('ETH Order rejected');
    page.add('Order rejected on ETH');
    page.add('ETH-USDC order rejected');
    page.add('Wallet connected');
    page.add('Order submitted', { hidden: true });
    page.add('Trade confirmed', { own: true });
    page.add('Newsletter subscription pending');
  };
  assert.deepEqual(await v.open(), { ok: true, clicked: true });
  assert.equal(page.active.size, 1);
  const cases = [
    ['Transaction submitted', 'submission_reported'],
    ['Approve this transaction in your wallet', 'wallet_prompt'],
    ['Please confirm order', 'confirmation_dialog', true],
    ['A dialog', 'dialog_open', true],
    ['User rejected the request', 'wallet_rejected'],
    ['ZEC-USDC order rejected', 'order_rejected'],
    ['Insufficient collateral', 'insufficient_funds'],
    ['Transaction failed', 'transaction_failed'],
    ['Position opened', 'success_reported'],
    ['Transaction pending', 'pending_reported'],
    ['Network error placing order', 'network_error'],
    ['Transaction simulation failed', 'simulation_failed'],
    ['Slippage tolerance exceeded', 'slippage'],
  ];
  const events = [];
  for (const [message, code, dialog] of cases) {
    events.push({ code, at: ++v.now });
    for (let repeat = 0; repeat < 3; repeat++) page.add(message + ' ' + wallet + ' private-text', { dialog, fleeting: true });
  }
  v.dialogs.push({});
  assert.equal((await v.send('read', { token: 'wrong' })).observations, undefined);
  assert.deepEqual(await v.send('read'), { ok: false, reason: 'dialog_open', observations: events });
  page.add('Transaction confirmed');
  v.dialogs.length = 0;
  assert.deepEqual(await v.send('read'), { ok: true, wallet, position: null, balance: 255, side: 'long' });
  assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10']]);
});

test('open and close collect distinct notices without treating success text as a position', async () => {
  const v = venue('SOL'), page = notices(v);
  await v.ready();
  const submit = v.submit.onclick;
  v.submit.onclick = () => { submit(); page.add('Transaction submitted'); };
  const submitted = () => ({ ok: true, clicked: true, observations: [{ at: v.now, code: 'submission_reported' }] });
  assert.deepEqual(await v.open(), submitted());
  page.add('Trade successful', { fleeting: true });
  const read = await v.send('read');
  assert.equal(read.position, null);
  assert.equal(read.observations[0].code, 'success_reported');
  assert.equal(page.active.size, 1);
  v.addPosition();
  const { position } = await v.send('read');
  assert.equal(page.active.size, 0);
  v.permit = stage => {
    if (stage === 'confirm') page.add('Transaction submitted', { fleeting: true });
    return allowed;
  };
  assert.deepEqual(await v.close(position), submitted());
  page.add('Position closed');
  const flat = await v.send('read');
  assert.deepEqual(flat.observations, [{ code: 'success_reported', at: v.now }]);
  assert.equal(flat.position, null);
  assert.equal(page.active.size, 1);
  v.now += 1000;
  assert.equal((await v.send('read')).position, null);
  assert.equal(page.active.size, 0);
  assert.equal(page.timers.size, 0);
  assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm']);
});

test('diagnostic collection expires, detaches on revocation and never starts before permission', async () => {
  for (const scenario of ['denied', 'expired', 'clock', 'revoked', 'unloaded', 'unavailable']) {
    const v = venue(), page = notices(v);
    await v.ready();
    if (scenario === 'denied') v.permit = () => ({ ok: false });
    if (scenario === 'unavailable') v.context.MutationObserver = class { constructor() { throw new Error(); } };
    const result = await v.open();
    assert.equal(result.clicked === true, scenario !== 'denied');
    if (scenario === 'expired') Array.from(page.timers)[0]();
    if (scenario === 'clock') v.now += 90001;
    if (scenario === 'revoked') await v.send('stop');
    if (scenario === 'unloaded') v.context.chrome.runtime.id = undefined;
    page.add('Order rejected');
    assert.equal(page.active.size, 0);
    assert.equal(page.timers.size, 0);
  }
});

test('close notices survive the first flat read and any reset of the confirmation window', async () => {
  for (const interruption of ['dialog', 'position']) {
    const v = venue(), page = notices(v);
    await v.ready();
    await v.open();
    v.addPosition();
    const { position } = await v.send('read');
    assert.equal((await v.close(position)).clicked, true);
    assert.equal((await v.send('read')).position, null);
    v.now += 999;
    assert.equal((await v.send('read')).position, null);
    if (interruption === 'dialog') {
      v.dialogs.push({});
      assert.equal((await v.send('read')).reason, 'dialog_open');
      v.dialogs.length = 0;
    } else {
      v.addPosition();
      assert.equal((await v.send('read')).position.coin, 'SOL');
      v.doc.querySelectorAll('.perps-position-table-row').pop();
      v.positions.textContent = 'Positions (0)';
    }
    v.now += 1000;
    assert.equal((await v.send('read')).position, null);
    assert.equal(page.active.size, 1);
    const at = ++v.now;
    page.add('User rejected the request', { fleeting: true });
    v.now += 999;
    const final = await v.send('read');
    assert.deepEqual(final.observations, [{ code: 'wallet_rejected', at }]);
    assert.equal(final.position, null);
    assert.equal(page.active.size, 0);
    assert.equal(page.timers.size, 0);
    assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm']);
  }
});

// Reproduces Jupiter's desktop grid. These rows have no order class or ARIA
// row role. The hidden mobile labels are not part of the displayed cell text.
function limitPanel(v) {
  const { box, clicks } = bareOrders(v);
  const { orders } = v;
  orders.innerText = 'Open Orders\n(1)';
  orders.textContent = 'Open Orders(1)';
  const cell = innerText => ({ tagName: 'DIV', innerText, children: [], checkVisibility() { return !this.hidden; } });
  const row = items => ({
    children: items.map(cell),
    checkVisibility() { return !this.hidden; },
    get innerText() { return this.children.map(c => c.innerText).join('\n'); },
  });
  const header = row(['Position', 'Type', 'Trigger Price', 'Order Size', 'Filled Size', 'Collateral', '']);
  const data = row(['ANT\nLong', 'Limit Close\nOpen', '$153.00', '$153.00\n1 ANT',
    '$0.00\n0 ANT', '0 USDC\n$0.00 at trigger price', 'Cancel']);
  const coin = { ...cell('ANT'), textContent: 'ANT', click: () => assert.fail('clicked coin') };
  const cancel = { ...cell('Cancel'), click: () => assert.fail('cancelled another order') };
  data.children[0].querySelectorAll = () => [coin];
  data.children[6].querySelectorAll = () => [cancel];
  const panel = { clicks, rows: [header, data], cells: data.children, coin, tail: '', busy: false };
  box.querySelectorAll = selector => selector === 'div' ? panel.rows : panel.busy ? [header] : [];
  Object.defineProperty(box, 'innerText', {
    get: () => 'Open Orders (1)\n' + panel.rows.map(r => r.innerText).join('\n') + panel.tail,
  });
  return panel;
}

test('BTC can start, enter and exit beside a verified ANT limit close without touching its controls', async () => {
  const v = venue('BTC');
  v.addPosition('ANT', 'Long', 0);
  const panel = limitPanel(v);
  await v.ready();
  assert.deepEqual(panel.clicks, ['Open Orders(1)', 'Positions (1)']);
  assert.equal((await v.open()).clicked, true);
  v.addPosition('BTC', 'Long', 0);
  const { position } = await v.send('read');
  assert.equal(position.coin, 'BTC');
  assert.equal((await v.close(position)).clicked, true);
  assert.equal((await v.send('read')).position, null);
  assert.equal(v.positions.getAttribute('aria-selected'), 'true');
  assert.equal(panel.clicks.length, 16);
  assert.deepEqual(v.actions, [['Long/Buy', '10.00', '10'], 'quick', 'confirm']);
});

test('incomplete, mixed, mislabelled and non-reducing lists never clear the BTC guard', async () => {
  for (const breakPanel of [
    p => { p.cells[0].innerText = 'BTC\nLong'; },
    p => { p.coin.textContent = 'BTC'; },
    p => { p.coin.hidden = true; },
    p => { p.cells[0].innerText = 'ANT\nShort'; },
    p => { p.cells[1].innerText = 'Limit Open\nOpen'; },
    p => { p.cells[1].innerText = 'Limit Close\nCancelled'; },
    p => { p.cells[2].innerText = '$0'; },
    p => { p.cells[3].innerText = '$153.00\n1 BTC'; },
    p => { p.cells[3].innerText = '$153.00\n2 ANT'; },
    p => { p.cells[4].innerText = '$0.00\n0 BTC'; },
    p => { p.cells[4].innerText = '$1.53\n0.01 ANT'; },
    p => { p.cells[5].innerText = '10 USDC\n$10 at trigger price'; },
    p => { p.rows[0].hidden = true; },
    p => { p.cells[1].hidden = true; },
    p => { p.rows.push(p.rows[1]); },
    p => { p.tail = '\nBTC Long'; },
    p => { p.busy = true; },
    (p, v) => { v.addPosition('ETH', 'Short', 1); v.orders.innerText = v.orders.textContent = 'Open Orders (2)'; },
    (p, v) => { v.positions.textContent = 'Positions'; },
    (p, v) => { v.orders.innerText = 'Open Orders (2)'; },
    (p, v) => { v.wait = () => { v.orders.innerText = v.orders.textContent = 'Open Orders (0)'; }; },
    (p, v) => { v.wait = () => { v.account.textContent = 'F8z3...p1k5'; }; },
  ]) {
    const v = venue('BTC');
    v.addPosition('ANT', 'Long', 0);
    const p = limitPanel(v);
    breakPanel(p, v);
    await v.send('bind');
    assert.equal((await v.send('read')).ok, false, String(breakPanel));
    if (v.orders.textContent === 'Open Orders (0)') assert.equal(v.positions.getAttribute('aria-selected'), 'true');
    assert.equal((await v.open()).ok, false);
    assert.deepEqual(v.actions, []);
  }
});

test('a same-count replacement or stale list during authorization stops both entry and quick close', async () => {
  for (const action of ['open', 'close']) {
    for (const replace of [
      p => { p.cells[2].innerText = '$152.00'; },
      p => { p.cells[0].innerText = 'BTC\nLong'; },
      (p, v) => { v.now += 4000; },
    ]) {
      const v = venue('BTC');
      v.addPosition('ANT', 'Long', 0);
      const p = limitPanel(v);
      await v.ready();
      let position;
      if (action === 'close') {
        assert.equal((await v.open()).clicked, true);
        v.addPosition('BTC', 'Long', 0);
        position = (await v.send('read')).position;
      }
      v.permit = () => { replace(p, v); return allowed; };
      const result = await (position ? v.close(position) : v.open());
      assert.equal(result.ok, false, String(replace));
      assert.deepEqual(v.actions, position ? [['Long/Buy', '10.00', '10']] : []);
    }
  }
});
