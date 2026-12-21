import test from 'node:test';
import assert from 'node:assert/strict';
import '../src/1000x/perps-bridge.js';

const { stageTicket } = globalThis.__smtPerpsBridge;
const request = { symbol: 'ZEC', side: 'long', collateral: '25.75' };
const instant = { stillValid: () => true, wait: async () => {} };
const refuse = reason => ({ staged: false, reason });

// A controlled input with the native value setter on its prototype. The
// application enables the order button only in response to the amount event.
function venue(side = 'long') {
  const writes = [], events = [], actions = [];
  const node = (textContent, attrs = {}) => ({
    textContent, attrs, getAttribute: key => attrs[key] ?? null, matches: () => false,
    click: () => actions.push('click'), focus: () => actions.push('focus'),
    scrollIntoView: () => actions.push('scroll'), animate: () => actions.push('highlight'),
  });
  const tab = (name, selected) => node(name, { role: 'tab', 'aria-selected': String(selected) });
  const positions = tab('Positions', true), orders = tab('Open Orders(0)', false);
  const market = tab('Market', true), limit = tab('Limit', false);
  const usdc = node('USDC'), balance = node('255 USDC'), option = node('Add TP/SL');
  const radio = name => node(name, { role: 'radio', 'aria-label': name, 'aria-checked': String(side === name.toLowerCase()) });
  const radios = [radio('Long'), radio('Short')];
  const submit = Object.assign(node(side === 'long' ? 'Long/Buy' : 'Short/Sell'), { disabled: true });
  const root = {};
  class Field {
    constructor(label, value) {
      Object.assign(this, node('', { 'aria-label': label }), { parentElement: root, label, current: value });
    }
    get value() { return this.current; }
    set value(value) { this.current = value; writes.push([this.label, value]); }
    dispatchEvent(event) {
      events.push(event.type);
      if (this === input && event.type === 'input') submit.disabled = false;
    }
  }
  const input = new Field('Collateral amount', ''), range = new Field('Leverage', '25');
  const rows = [];
  const elements = {
    'button[role="radio"]': radios,
    input: [input, range],
    'input[type="range"]': [range],
    '[role="tab"]': [market, limit],
    button: [...radios, market, limit, usdc, balance, submit],
    'input[type="checkbox"],[role="checkbox"],[role="switch"]': [option],
  };
  root.querySelectorAll = selector => elements[selector] ?? [];
  const doc = {
    body: { textContent: 'No positions' },
    defaultView: { HTMLInputElement: Field, Event },
    querySelectorAll: selector => ({
      '[role="tab"]': [positions, orders, market, limit], '.perps-position-table-row': rows,
    }[selector] ?? root.querySelectorAll(selector)),
  };
  function addPosition(symbol) {
    const cells = [symbol + 'Long 10x', '$10', '$20 / $21', '$18', '$100', '$10', '--', 'Close'].map(t => node(t));
    cells[0].querySelectorAll = () => [node(symbol)];
    cells[7].querySelectorAll = () => [node('Close', { 'aria-label': 'Quick close ' + symbol })];
    rows.push({ children: cells });
    positions.textContent = 'Positions(' + rows.length + ')';
  }
  return { doc, positions, orders, market, limit, balance, usdc, option, submit, input, range, rows, addPosition, writes, events, actions };
}

test('manual 10× draft sets just two fields and highlights the matching action without focus or activation', async () => {
  for (const symbol of ['ZEC', 'HYPE', 'SOL', 'BTC', 'ETH']) {
    for (const side of ['long', 'short']) {
      const view = venue(side);
      view.addPosition(symbol === 'BTC' ? 'ETH' : 'BTC');
      assert.deepEqual(await stageTicket(view.doc, { ...request, symbol, side }, instant), { staged: true });
      assert.deepEqual(view.writes, [['Leverage', '10'], ['Collateral amount', '25.75']]);
      assert.deepEqual(view.events, ['input', 'change', 'input', 'change']);
      assert.deepEqual(view.actions, ['scroll', 'highlight']);
    }
  }
});

test('manual ticket rejects unknown markets, side, noncanonical collateral, over-cap and missing validity', async () => {
  const view = venue();
  for (const collateral of [25, null, {}, '', '0', '0.00', '.1', '01', '-1', '1e2', ' 25', '1.001', '100.01', 'Infinity']) {
    assert.deepEqual(await stageTicket(view.doc, { ...request, collateral }, instant), refuse('invalid_request'));
  }
  for (const invalid of [{ symbol: 'OTHER' }, { side: 'LONG' }]) {
    assert.deepEqual(await stageTicket(view.doc, { ...request, ...invalid }, instant), refuse('invalid_request'));
  }
  assert.deepEqual(await stageTicket(view.doc, request), refuse('page_changed'));
  assert.deepEqual(view.writes, []);
});

test('missing venue evidence, conflicts and changed controls prevent both draft writes', async () => {
  for (const [reason, change] of [
    ['orders_unverified', v => { v.orders.textContent = 'Open Orders'; }],
    ['open_orders', v => { v.orders.textContent = 'Open Orders (1)'; }],
    ['positions_unverified', v => { v.doc.body.textContent = 'Loading positions'; }],
    ['positions_unverified', v => { v.positions.textContent = 'Positions(2)'; }],
    ['positions_unverified', v => { v.rows.push({ children: [] }); }],
    ['existing_position', v => v.addPosition('ZEC')],
    ['collateral_unavailable', v => { v.usdc.textContent = 'SOL'; }],
    ['collateral_unavailable', v => { v.balance.textContent = '1 USDC'; }],
    ['collateral_unavailable', v => { v.range.disabled = true; }],
    ['collateral_unavailable', v => { v.input.readOnly = true; }],
    ['mode_not_market', v => { v.market.attrs['aria-selected'] = 'false'; v.limit.attrs['aria-selected'] = 'true'; }],
    ['extra_options', v => { v.option.checked = true; }],
    ['extra_options', v => { v.option.attrs['aria-checked'] = 'true'; }],
    ['extra_options', v => { v.option.attrs['data-checked'] = ''; }],
    ['amount_not_empty', v => { v.input.current = '0.01'; }],
  ]) {
    const view = venue();
    change(view);
    assert.deepEqual(await stageTicket(view.doc, request, instant), refuse(reason));
    assert.deepEqual([view.writes, view.actions], [[], []]);
  }
  const view = venue('short');
  assert.deepEqual(await stageTicket(view.doc, request, instant), refuse('side_mismatch'));
  assert.deepEqual(view.writes, []);
});

test('late data can settle once but duplicate requests cannot repeat any field write', async () => {
  const view = venue();
  view.input.current = '0.00';
  view.range.current = '10';
  view.doc.body.textContent = 'Loading positions';
  const options = { ...instant, wait: async () => { view.doc.body.textContent = 'No positions'; } };
  const first = stageTicket(view.doc, { ...request, collateral: '100.00' }, options);
  assert.deepEqual(await stageTicket(view.doc, request, instant), refuse('already_reviewed'));
  assert.deepEqual(await first, { staged: true });
  assert.deepEqual(await stageTicket(view.doc, request, instant), refuse('already_reviewed'));
  assert.deepEqual(view.writes, [['Collateral amount', '100.00']]);
});

test('lost ownership, changed form values and disabled actions never produce a ready indication or retry', async () => {
  for (const [step, reason, change] of [
    [1, 'page_changed', v => { v.valid = false; }],
    [1, 'leverage_not_set', v => { v.range.current = '50'; }],
    [1, 'amount_not_empty', v => { v.input.current = '2'; }],
    [1, 'page_changed', v => { v.balance.textContent = '500 USDC'; }],
    [2, 'submit_unavailable', v => { v.submit.disabled = true; }],
    [2, 'submit_unavailable', v => { v.submit.matches = () => true; }],
    [2, 'submit_unavailable', v => { v.submit.textContent = 'Short/Sell'; }],
    [3, 'amount_unexpected', v => { v.input.current = '25.74'; }],
    [3, 'existing_position', v => v.addPosition('ZEC')],
    [3, 'open_orders', v => { v.orders.textContent = 'Open Orders(1)'; }],
  ]) {
    const view = venue();
    let tick = 0;
    const result = await stageTicket(view.doc, request, {
      stillValid: () => view.valid !== false,
      wait: async () => { if (++tick === step) change(view); },
    });
    assert.deepEqual(result, refuse(reason));
    assert.equal(view.writes.length, Math.min(step, 2));
    assert.deepEqual(view.actions, []);
  }
});
