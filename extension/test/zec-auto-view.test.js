import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { mountZecAuto } from '../src/perps/zec-auto-view.js';
import { freshQuote, zecAutoActive } from '../src/perps/workbench.js';

const markup = readFileSync(new URL('../src/perps/panel.html', import.meta.url), 'utf8');
const now = 1800000000;
const market = { venue: 'GUM', max: 50, carryBps: 0, baseBps: 3.5, maintenanceBps: 100, liquidationBps: 75 };
const feed = {
  history: Array.from({ length: 315 }, (_, i) => ({
    time: now - (315 - i) * 60, open: 100, close: 100, high: i === 15 ? 105 : 101, low: 99, closed: true,
  })),
  snapshot: { mark: { time: now, price: 100 }, long: market, short: market },
};
const saved = () => ({
  asset: 'ZEC', strategy: 'zec-channel-10m', step: 600, zecAuto: 1, runId: 'saved', running: true,
  lastDecision: now, lastPoint: now, autoHeartbeat: now - 12,
  broker: { settings: { sizing: 'collateral', amount: 250, leverage: 10, tp: 0, sl: 0 },
    signal: { lower: 98, upper: 103 }, entryDirection: 0, position: null },
});

function harness() {
  const fields = {};
  for (const [, name] of markup.matchAll(/id="zec-auto-([\w-]+)"/g)) {
    fields[name] = { addEventListener(event, fn) { this[event] = fn; } };
  }
  fields.preset.value = markup.match(/id="zec-auto-preset"[^>]*>\s*<option value="([^"]+)"/)[1];
  const section = { hidden: true, dataset: {}, querySelector: id => fields[id.slice('#zec-auto-'.length)] };
  const actions = [];
  const capture = action => value => actions.push([action, value]);
  let state;
  const view = mountZecAuto(section, {
    start: capture('start'), pause: capture('pause'), resume: capture('resume'), render: () => view.render(state),
    usd: v => Number.isFinite(v) ? '$' + v.toLocaleString('en-US') : '—', utc: time => String(time) + ' UTC',
  });
  function show(account, data = feed, overrides = {}) {
    state = { account, active: zecAutoActive(account), now, feed: data,
      quote: freshQuote(data, now), entryReady: true, unavailable: false, ...overrides };
    view.render(state);
  }
  return { fields, show, actions, section };
}

test('ZEC paper control previews complete candles and dispatches one explicit trial start', () => {
  const { fields: f, show, section, actions } = harness();
  show(null);
  assert.equal(section.hidden, false);
  assert.equal(f.preset.value, 'zec-channel-10m');
  assert.equal(f.start.disabled, false);
  assert.equal(f.state.textContent, 'Off');
  assert.equal(f.mark.textContent, '$100');
  assert.equal(f.upper.textContent, '$101');
  assert.equal(f.lower.textContent, '$99');
  assert.deepEqual(actions, []);
  f.preset.value = 'zec-channel-15m';
  f.preset.change();
  assert.equal(f.upper.textContent, '$105');
  f.start.click();
  f.start.click();
  assert.deepEqual(actions, [['start', 'zec-channel-15m']]);
});

test('existing collateral sizing, sides, worker cadence and consumed stops survive a refresh', () => {
  const { fields: f, show, actions } = harness();
  const account = saved();
  delete account.zecAuto;
  account.broker.entryDirection = -1;
  account.broker.signal.upper = null;
  show(account);
  assert.equal(f.setup.hidden, true);
  assert.equal(f.preset.disabled, true);
  assert.equal(f.start.disabled, true);
  assert.equal(f.pause.disabled, false);
  assert.equal(f.upper.textContent, '—');
  assert.equal(f.lower.textContent, '$98');
  assert.match(f.profile.textContent, /10m Price Channel · short only · \$250 fixed collateral · ≈\$2,500 notional/);
  assert.match(f.profile.textContent, /Replay used \$250 notional/);
  assert.match(f.background.textContent, /UTC · Background checked 12s ago/);
  f.start.click();
  f.pause.click();
  f.pause.click();
  assert.deepEqual(actions, [['pause', 'saved']]);
});

test('pause with a held position leaves only exits and allows a single run-specific resume', () => {
  const { fields: f, show, actions } = harness();
  const account = saved();
  account.broker.position = { direction: 1 };
  account.broker.settings.sizing = 'notional';
  show(account);
  assert.equal(f.state.textContent, 'On · Long');
  assert.match(f.profile.textContent, /long and short · \$250 fixed notional · ≈\$25 collateral/);
  account.running = false;
  show(account);
  assert.equal(f.state.textContent, 'Exit only · Long');
  assert.equal(f.start.disabled, true);
  assert.equal(f.pause.hidden, true);
  assert.equal(f.resume.disabled, false);
  f.start.click();
  f.resume.click();
  f.resume.click();
  assert.deepEqual(actions, [['resume', 'saved']]);
  account.broker.position = null;
  show(account);
  assert.equal(f.state.textContent, 'Paused');
  assert.equal(f.resume.disabled, false);
  assert.equal(f.start.disabled, false);
});

test('waiting for a quote or candles prevents trial starts while pause remains available', () => {
  const { fields: f, show, actions } = harness();
  show(null, { ...feed, history: feed.history.slice(-200) });
  assert.equal(f.start.disabled, true);
  show(null, { ...feed, historyIssue: 'missing chunks' });
  assert.equal(f.start.disabled, true);
  show({ ...saved(), running: false }, { ...feed, historyIssue: 'missing chunks' });
  assert.equal(f.resume.disabled, true);
  const stale = { ...feed, issue: 'stale' };
  show(null, stale);
  assert.equal(f.start.disabled, true);
  show({ ...saved(), autoHeartbeat: now - 80 }, stale);
  assert.equal(f.mark.textContent, '—');
  assert.equal(f.upper.textContent, '—');
  assert.match(f.background.textContent, /Background delayed/);
  assert.equal(f.pause.disabled, false);
  show({ ...saved(), lastDecision: now - 600, notice: 'Waiting on candles.' });
  assert.equal(f.upper.textContent, '—');
  assert.equal(f.lower.textContent, '—');
  assert.equal(f.note.textContent, 'Waiting on candles.');
  assert.deepEqual(actions, []);
});

test('storage failures and unrelated open positions lock all quick actions', () => {
  const { fields: f, show, actions } = harness();
  const account = saved();
  show(account, feed, { unavailable: true, issue: 'Ledger unavailable' });
  assert.equal(f.note.textContent, 'Ledger unavailable');
  assert.equal(f.pause.disabled, true);
  f.pause.click();
  delete account.zecAuto;
  account.running = false;
  account.strategy = null;
  account.broker.position = { direction: -1 };
  show(account);
  assert.equal(f.state.textContent, 'Account busy');
  assert.equal(f.profile.hidden, true);
  assert.equal(f.setup.hidden, true);
  assert.equal(f.upper.textContent, '—');
  f.pause.click();
  f.resume.click();
  f.start.click();
  assert.deepEqual(actions, []);
});
