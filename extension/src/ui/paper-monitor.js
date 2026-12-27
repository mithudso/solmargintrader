import { extensionConnected, versionLabel } from '../core/page-runtime.js';
import { columnView, stamp } from './monitor-columns.js';
import { mountOpportunities, openingFor, opportunityRows, tradeButton } from './paper-monitor-opportunities.js';
import { mountLive, observationWindow, reviewLink, reviewOptions, routeIssue } from './monitor-live-controls.js';

const COMMAND = 'paper.monitor';
const POLL_MS = 4_000;
const UNAVAILABLE = 'SolTUI is unavailable. Check the local Jupiter paper monitor and the Chrome native host, then use Check now.';
const RELOAD = 'The extension was reloaded. Reopen Paper monitor from the extension toolbar.';
const STALE = 'The account or market changed. Review the current settings before confirming again.';
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const prices = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 8 });
const usd = n => Number.isFinite(n) ? money.format(n) : '—';
const price = n => Number.isFinite(n) && n > 0 ? '$' + prices.format(n) : '—';
const tone = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
const has = (s, query) => String(s).toLowerCase().includes(query.trim().toLowerCase());

export function marketList(markets, venue, query, signals) {
  return markets.filter(row =>
    (venue === 'all' || row.venue === venue || (venue === 'perps' && ['JLP', 'GUM'].includes(row.venue))) &&
    (!signals || row.signal) &&
    (has([row.market, row.leader, row.strategy].join(' '), query) || row.details.some(d => has(d.id, query))));
}

// Pin confirmations to the actual position or entry the user saw. No page,
// venue instructions, prices, quantities or arbitrary arguments cross this API.
export function paperIntent(state, action, market) {
  if (state?.mode !== 'paper' || state.online !== true) return null;
  if (action === 'auto') return { action, enabled: !state.auto };
  if (action === 'refresh') return state.refreshing ? null : { action };
  if (state.pending !== false) return null;
  const pos = state.position;
  if (action === 'close') {
    return pos?.market && Number.isSafeInteger(pos.opened) ? { action, market: pos.market, opened: pos.opened } : null;
  }
  if (pos !== null || !['long', 'short'].includes(action)) return null;
  const rows = state.markets.filter(m => m.market === market);
  return rows.length === 1 && rows[0].tradable === true && positive(rows[0].leverage)
    ? { action: 'trade', market, side: action } : null;
}

const count = n => Number.isSafeInteger(n) && n >= 0;
const positive = n => Number.isFinite(n) && n > 0;
const named = value => typeof value === 'string' && value.trim().length > 0;
const variantNames = {
  original: 'Original', shape: 'Shape', volatility: 'Volatility', btc: 'BTC lead',
  consensus: 'Consensus', adaptive: 'Adaptive', vol_exits: 'Volatility exits',
};

function validComparison(s, request) {
  return s?.market === request.market && s.strategy === request.strategy && count(s.at) && s.at > 0 &&
    typeof s.online === 'boolean' && Array.isArray(s.variants) &&
    s.variants.length === Object.keys(variantNames).length &&
    s.variants.every(v => named(v?.id) && Object.hasOwn(variantNames, v.id) && named(v.source) &&
      named(v.exit) && count(v.trades) && Number.isFinite(v.net) &&
      (v.wins === null || count(v.wins) && v.wins <= v.trades) &&
      count(v.paper_trades) && Number.isFinite(v.paper_net) && (v.open_net === null || Number.isFinite(v.open_net)) &&
      ['passes', 'eligible', 'selected'].every(k => typeof v[k] === 'boolean') &&
      (!v.eligible || v.passes) && (!v.selected || v.eligible)) &&
    new Set(s.variants.map(v => v.id)).size === s.variants.length &&
    s.variants.filter(v => v.selected).length <= 1;
}

function validMarket(m) {
  return named(m?.symbol) && named(m.venue) && m.market === m.venue + ':' + m.symbol &&
    typeof m.tradable === 'boolean' && (!m.tradable || positive(m.leverage)) &&
    (m.price === null && m.at === null && !m.tradable || positive(m.price) && count(m.at) && m.at > 0) &&
    count(m.approved) && Array.isArray(m.details) && m.tests === m.details.length && m.approved <= m.tests &&
    m.details.every(d => named(d?.id) && Number.isFinite(d.net) && count(d.trades) &&
      named(d.entry) && named(d.exit) && named(d.side) && typeof d.active === 'boolean');
}

function validPosition(p) {
  return p === null || (named(p?.market) && count(p.opened) && ['long', 'short'].includes(p.side) &&
    named(p.strategy) && named(p.exit) && [p.entry, p.leverage, p.collateral_usd, p.size_usd].every(positive) &&
    (p.price === null || positive(p.price)) && (p.net_usd === null || Number.isFinite(p.net_usd)));
}

function validSnapshot(s) {
  return s?.mode === 'paper' && ['auto', 'online', 'pending', 'refreshing'].every(key => typeof s[key] === 'boolean') &&
    named(s.version) && count(s.now) && count(s.updated) && count(s.trades) &&
    Number.isFinite(s.net_usd) && Number.isFinite(s.drawdown_usd) && validPosition(s.position) &&
    Array.isArray(s.markets) && s.markets.every(validMarket) &&
    new Set(s.markets.map(m => m.market)).size === s.markets.length &&
    Array.isArray(s.events) && s.events.every(e => named(e?.kind) && count(e.at) && typeof e.message === 'string');
}

export async function requestPaper(intent, send = msg => chrome.runtime.sendMessage(msg)) {
  // SolTUI consumes top-level confirm itself, so nest the monitor's full request.
  const request = intent.action === 'status' ? { action: 'status' }
    : intent.action === 'variants' ? { action: 'variants', market: intent.market, strategy: intent.strategy }
    : { ...intent, confirm: true, request_id: crypto.randomUUID() };
  let reply;
  try { reply = await send({ type: 'soltuiCall', command: COMMAND, params: { request } }); }
  catch { throw new Error(UNAVAILABLE); }
  const envelope = reply?.result;
  if (reply?.ok !== true || envelope?.command !== COMMAND) throw new Error(UNAVAILABLE);
  if (!envelope.ok) {
    // Never print a transport exception or raw native diagnostics in the page.
    if (request.action === 'variants' && /unknown paper action/i.test(envelope.error?.message)) {
      throw new Error('This host needs the updated paper monitor to compare variants.');
    }
    if (/unknown command|not found in registry/i.test(envelope.error?.message)) {
      throw new Error('The SolTUI host needs the paper monitor update. Reopen this page after updating SolTUI.');
    }
    if (envelope.error?.code === 'paper_monitor') throw new Error(envelope.error.message);
    throw new Error(UNAVAILABLE);
  }
  const valid = request.action === 'variants' ? validComparison(envelope.result, request) : validSnapshot(envelope.result);
  if (!valid) throw new Error('Invalid paper monitor response. Check the local SolTUI version.');
  return envelope.result;
}

const $ = id => document.getElementById(id);
function node(tag, text) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  return el;
}
function set(el, text, color = '') {
  if (el.textContent !== text) el.textContent = text;
  el.dataset.tone = color;
}
function pnl(id, n) { set($(id), usd(n), tone(n)); }

function showPosition(pos) {
  $('close').hidden = !pos;
  $('position-title').textContent = pos ? pos.market + ' · ' + pos.side + ' · ' + pos.leverage + '×' : 'No open paper position';
  $('position-prices').textContent = pos ? 'Entry ' + price(pos.entry) + ' → ' + price(pos.price) +
    ' · ' + usd(pos.collateral_usd) + ' collateral · ' + usd(pos.size_usd) + ' exposure' : '';
  $('position-rule').textContent = pos ? pos.strategy + ' · ' + pos.exit + ' · Opened ' + stamp(pos.opened) + ' UTC' : '';
  set($('position-net'), pos ? 'Open P&L ' + usd(pos.net_usd) : '', tone(pos?.net_usd));
}

function messageRow(message, columns) {
  const tr = node('tr'), cell = tr.insertCell();
  cell.colSpan = columns;
  cell.append(node('p', message));
  return tr;
}

function showComparison(result, fresh) {
  const { at, online, variants } = result;
  const headers = $('comparison-table').tHead.rows[0].cells;
  $('comparison-rows').replaceChildren(...variants.map(v => {
    const row = node('tr');
    function cell(text, color = '') {
      const td = row.insertCell();
      td.dataset.label = headers[td.cellIndex].textContent;
      set(td, text, color);
      return td;
    }
    const name = cell('');
    name.append(node('strong', variantNames[v.id]));
    if (v.id === 'adaptive') name.append(node('small', v.source.split('+').map(id =>
      Object.hasOwn(variantNames, id) ? variantNames[id] : id).join(' + ')));
    if (fresh && v.selected) {
      row.className = 'pick';
      name.append(node('b', 'Paper pick'));
    }
    cell(!fresh ? 'Stale' : result.btc_missing && v.id === 'btc' ? 'No BTC' : v.eligible ? 'Matched' : v.passes ? 'Waiting' : 'Filtered');
    cell(usd(v.net), tone(v.net)).append(node('small',
      v.trades + ' trades' + (v.wins === null ? '' : ' · ' + v.wins + ' wins')));
    cell(v.paper_trades ? usd(v.paper_net) : '—', tone(v.paper_net)).append(node('small', v.paper_trades + ' closed'));
    cell(fresh ? usd(v.open_net) : '—', fresh ? tone(v.open_net) : '');
    cell(v.exit);
    return row;
  }));
  const pick = variants.find(v => v.selected);
  const summary = !online ? 'Offline · Last results' : !fresh ? 'Stale · Waiting for an update'
    : pick ? 'Paper pick · ' + variantNames[pick.id] : 'No eligible profitable pick';
  const reading = fresh && named(result.context) ? ' · ' + result.context : '';
  set($('comparison-status'), summary + ' · Recorded ' + stamp(at) + ' UTC' + reading, fresh ? '' : 'warn');
  $('comparison-table').hidden = false;
}

// Read only the requested comparison, keeping the all-market native response bounded.
function mountComparison(snapshot) {
  const dialog = $('paper-comparison');
  let target, expiry;
  function clear(text) {
    clearTimeout(expiry);
    $('comparison-table').hidden = true;
    $('comparison-rows').replaceChildren();
    set($('comparison-status'), text);
  }
  async function refresh() {
    if (!dialog.open || !target || document.hidden) return;
    const request = target;
    const market = snapshot()?.markets.find(row => row.market === request.market);
    const matching = market?.details.filter(d => d.id === request.strategy);
    if (matching?.length !== 1 || matching[0].live?.planId !== request.planId) {
      target = null;
      return clear('The plan changed. Reopen the comparison for the latest settings.');
    }
    if (!snapshot().online) return clear('Monitor unavailable. Waiting for an update.');
    if (request.pending) return;
    request.pending = true;
    try {
      const result = await requestPaper({ action: 'variants', market: request.market, strategy: request.strategy });
      if (!dialog.open || request !== target || !snapshot().online) return;
      const now = Date.now(), plan = matching[0].live;
      const { until } = observationWindow(Math.min(market.at, result.at, result.quote_at ?? result.at), plan, now);
      const fresh = result.online && (result.bar ?? plan.bar) === plan.bar && result.at * 1000 <= now && Number.isFinite(until);
      clearTimeout(expiry);
      showComparison(result, fresh);
      if (fresh) expiry = setTimeout(() => {
        if (dialog.open && request === target) showComparison(result, false);
      }, until - now);
    } catch (error) {
      if (dialog.open && request === target) clear(error.message);
    } finally {
      request.pending = false;
    }
  }
  $('comparison-close').addEventListener('click', () => dialog.close());
  $('results').addEventListener('click', event => {
    const button = event.target.closest('button[data-compare]');
    if (!button || !event.isTrusted || event.detail > 1 || document.querySelector('dialog[open]')) return;
    const { market, compare: strategy, planId } = button.dataset;
    target = { market, strategy, planId };
    $('comparison-title').textContent = market + ' · ' + strategy;
    clear('Loading paper results…');
    dialog.showModal();
    void refresh();
  });
  return refresh;
}

function strategyRows(row, d, issue) {
  const summary = node('tr'), detail = node('tr'), el = detail.insertCell();
  summary.dataset.strategy = d.id;
  summary.insertCell().append(node('strong', d.id));
  const net = summary.insertCell(), label = node('span', 'Backtest ');
  label.className = 'visually-hidden';
  net.append(label, usd(d.net));
  net.dataset.tone = tone(d.net);
  summary.insertCell().textContent = d.trades ?? '—';
  summary.insertCell().textContent = d.side || '—';
  summary.insertCell().textContent = d.active == null ? '—' : d.active ? 'Yes' : 'No';
  el.colSpan = summary.cells.length;
  if (d.paper_trades > 0 || Number.isFinite(d.open_net)) {
    const forward = node('p');
    forward.className = 'forward';
    forward.append(node('b', 'Forward paper'), ' · ' + (d.paper_trades ?? 0) + ' closed');
    if (d.paper_trades > 0) forward.append(' · Realized ' + usd(d.paper_net));
    if (Number.isFinite(d.open_net)) forward.append(' · Open ' + usd(d.open_net));
    el.append(forward);
  }
  for (const [label, text] of [['Entry', d.entry], ['Exit', d.exit]]) {
    const line = node('p');
    line.append(node('b', label + ' '), text || '—');
    el.append(line);
  }
  const review = node('button', 'Start live trade');
  review.className = 'review';
  review.disabled = Boolean(issue);
  review.setAttribute('aria-label', 'Start live trade for ' + d.id + ' on ' + row.market);
  review.setAttribute('aria-haspopup', 'dialog');
  const controls = node('div');
  controls.className = 'row strategy-actions';
  controls.append(review);
  if (d.live?.planId) {
    const compare = node('button', 'Compare paper tests');
    compare.setAttribute('aria-label', 'Compare paper tests for ' + d.id + ' on ' + row.market);
    compare.setAttribute('aria-haspopup', 'dialog');
    Object.assign(compare.dataset, { compare: d.id, market: row.market, planId: d.live.planId });
    controls.append(compare);
  }
  el.append(controls);
  if (issue) {
    review.title = issue;
    if (!d.live) el.append(node('small', issue));
  } else {
    review.dataset.liveRule = d.id;
    review.dataset.market = row.market;
    review.dataset.planId = d.live.planId;
  }
  return [summary, detail];
}

// A quote refresh usually changes no displayed results. Keep the actual
// buttons connected through pointer-down, focus and open review dialogs.
function tableRenderer(id) {
  const body = $(id);
  let previous;
  return (data, build) => {
    const key = JSON.stringify(data);
    if (key === previous) return;
    body.replaceChildren(...build());
    previous = key;
  };
}

function showDetail(row, state, view, live, renderResults) {
  $('details').hidden = !row;
  if (!row) return live.picker(null, [], 'No matching markets. Check the market filters below.');
  $('coin').textContent = row.market;
  $('quote').textContent = price(row.price) + ' · ' + stamp(row.at) + ' UTC';
  set($('signal'), row.signal || 'No signal', row.signal === 'long' ? 'up' : row.signal === 'short' ? 'down' : '');
  $('status').textContent = [row.status, row.strategy].filter(Boolean).join(' · ');
  $('terms').textContent = state.pending ? 'Waiting for a pending paper request.'
    : state.position ? 'Close the current paper position before another entry.'
      : row.tradable && row.leverage > 0 ? '$10 maximum collateral · ' + row.leverage + '× · Monitor exit rules apply.'
        : 'This market is unavailable for manual paper entries.';
  $('leader').textContent = row.leader ? 'Best historical net · ' + row.leader + ' · ' + usd(row.net) : 'No leader yet';
  $('tested').textContent = row.approved + ' approved of ' + row.tests + ' tests · ' +
    (row.tested_at ? stamp(row.tested_at) + ' UTC' : 'Awaiting update');
  const issue = routeIssue(row) || (!state.online || !row.tradable ? 'Live auto requires an online monitor and a tradable market.'
    : !row.details.some(d => d.live) ? 'Waiting for tested live settings.' : '');
  const session = live.sessionIssue(row.market);
  set($('live-availability'), issue || session);
  const query = $('rule-search').value;
  const focused = document.activeElement?.dataset;
  const rules = view.apply(row.details.filter(d => has(d.id, query)), row.details.length);
  const options = reviewOptions(state, row, rules, issue);
  live.picker(row, options, issue);
  // The picker and open review need the current signal, but the row button
  // only needs the plan identity. Keep it attached across quote-only updates.
  const visible = options.map(({ rule: { live, ...fields }, problem }) => [fields, live?.planId, problem]);
  renderResults([row.market, row.details.length, visible, session], () => {
    if (options.length) return options.flatMap(({ rule, problem }) => strategyRows(row, rule, problem || session));
    return [messageRow(row.details.length ? 'No matching strategies.' : 'No completed strategy results for this market yet.', 5)];
  });
  if ((focused?.liveRule || focused?.compare) && focused.market === row.market && document.activeElement?.dataset !== focused) {
    [...$('results').querySelectorAll('button')].find(button =>
      button.dataset.liveRule === focused.liveRule && button.dataset.compare === focused.compare &&
      button.dataset.planId === focused.planId)?.focus({ preventScroll: true });
  }
}

function showLog(events, view, renderLog) {
  const query = $('log-search').value;
  const rows = view.apply(events.filter(e => has(e.kind + ' ' + e.message, query)), events.length);
  renderLog([events.length, rows], () => {
    if (!rows.length) return [messageRow(events.length ? 'No matching events.' : 'No events yet.', 3)];
    return rows.map(e => {
      const tr = node('tr');
      tr.insertCell().append(node('time', stamp(e.at)));
      tr.insertCell().append(node('strong', e.kind));
      tr.insertCell().append(node('span', e.message));
      return tr;
    });
  });
}

function mount() {
  let state, selected, proposal, timer, busy = false, failed = false, stopped = false;
  const dialog = document.querySelector('dialog');
  const initial = location.hash.slice(1);
  let link = reviewLink(location.hash);
  selected = link?.market;
  const snapshot = () => failed || stopped ? state && { ...state, online: false } : state;
  const refreshComparison = mountComparison(snapshot);
  const live = mountLive(() => failed || stopped ? null : state, () => {
    if (!state) return;
    markets();
    opportunities();
  });
  $('results').addEventListener('click', event => {
    const button = event.target.closest('button[data-live-rule]');
    if (!event.isTrusted || event.detail > 1 || !button || proposal) return;
    const { market, liveRule: rule, planId } = button.dataset;
    live.review({ market, rule, planId });
  });
  if (['perps', '1000x'].includes(initial)) $('venue').value = initial;

  const reviewOpening = target => {
    if (!proposal && !dialog.open) live.review(target);
  };
  // Discard even a pending terminal request before the next route renders.
  window.addEventListener('hashchange', () => {
    link = null;
    if (proposal) dismiss();
    if ($('live-review').open) live.dismiss();
  });
  const opportunities = mountOpportunities(snapshot, live, reviewOpening);
  const current = () => state?.markets.find(row => row.market === selected);
  const marketView = columnView('market', markets);
  const testView = columnView('test', detail);
  const renderResults = tableRenderer('results'), renderLog = tableRenderer('events');
  const logView = columnView('log', log);
  function log() {
    showLog(state?.events ?? [], logView, renderLog);
  }
  function detail() {
    if (state) showDetail(current(), failed || stopped ? { ...state, online: false } : state, testView, live, renderResults);
  }

  function selectMarket(market) {
    selected = market;
    $('rule-search').value = '';
    testView.top();
    markets();
  }
  $('live-market').addEventListener('change', event => selectMarket(event.target.value));
  const intent = action => failed || stopped ? null : paperIntent(state, action, selected);
  const plan = action => {
    const payload = intent(action);
    if (!payload) return null;
    if (payload.action === 'trade') {
      const { leverage, address, feed } = current();
      return { action, payload, leverage, address, feed };
    }
    return { action, payload, side: action === 'close' ? state.position.side : null };
  };

  function controls() {
    $('sync').disabled = busy || stopped;
    for (const action of ['auto', 'refresh', 'long', 'short', 'close']) {
      $(action).disabled = busy || !intent(action);
    }
    $('confirm').disabled = busy || !proposal;
  }

  // Use the first executable opportunity in the same ranking shown on the
  // Opportunities page. Its exact name and side stay beside its own action.
  let openingTimer;
  function bestOpenings() {
    clearTimeout(openingTimer);
    const current = snapshot(), best = new Map();
    let until = Infinity;
    for (const r of opportunityRows(current)) {
      if (best.has(r.market)) continue;
      const target = openingFor(current, r);
      if (!target) continue;
      best.set(r.market, { row: r, target });
      until = Math.min(until, r.until);
    }
    if (Number.isFinite(until)) openingTimer = setTimeout(() => {
      if (!stopped && !document.hidden) { markets(); live.check(); }
    }, Math.max(0, until - Date.now()));
    return best;
  }

  // Reuse buttons so background polling cannot lose keyboard focus or scroll.
  function markets() {
    if (!state) return;
    const list = marketView.apply(marketList(state.markets, $('venue').value, $('search').value, $('signals').checked));
    const rows = $('markets'), openings = bestOpenings();
    const focused = rows.contains(document.activeElement) ? document.activeElement : null;
    if (!list.some(row => row.market === selected)) {
      selected = list.find(row => row.market === state.position?.market)?.market ?? list[0]?.market;
      testView.top();
    }
    const existing = new Map([...rows.rows].map(tr => [tr.dataset.market, tr]));
    for (const [i, row] of list.entries()) {
      let tr = existing.get(row.market);
      if (!tr) {
        tr = node('tr');
        tr.dataset.market = row.market;
        const button = node('button', row.symbol);
        button.append(node('span', row.venue));
        button.addEventListener('click', () => selectMarket(row.market));
        tr.insertCell().append(button);
        for (let j = 0; j < 4; j++) tr.insertCell();
      }
      if (rows.rows[i] !== tr) rows.insertBefore(tr, rows.rows[i] ?? null);
      tr.querySelector('button').setAttribute('aria-pressed', String(row.market === selected));
      const match = openings.get(row.market), old = tr.querySelector('.opening');
      const issue = match && live.sessionIssue(row.market);
      const identity = match && JSON.stringify([match.target, issue]);
      if (identity !== old?.dataset.identity) {
        old?.remove();
        if (match) {
          const box = node('div'), launch = tradeButton(match.row, match.target, issue, reviewOpening);
          box.className = 'opening';
          box.dataset.identity = identity;
          launch.dataset.marketLive = row.market;
          box.append(node('span', match.row.side.toUpperCase() + ' · ' + match.row.id), launch);
          tr.cells[0].append(box);
        }
      }
      set(tr.cells[1], price(row.price));
      set(tr.cells[2], row.signal || '—', row.signal === 'long' ? 'up' : row.signal === 'short' ? 'down' : '');
      set(tr.cells[3], String(row.tests));
      set(tr.cells[4], usd(row.net), tone(row.net));
    }
    while (rows.rows.length > list.length) rows.lastElementChild.remove();
    if (focused?.isConnected && document.activeElement !== focused) focused.focus({ preventScroll: true });
    $('showing').textContent = list.length + ' of ' + state.markets.length + ' markets · Choose a coin to see entry and exit rules.';
    $('empty').hidden = list.length > 0;
    $('empty').textContent = state.markets.length ? 'No matches. Change the filters to see other coins.' : 'No markets have loaded yet.';
    live.markets(list, selected);
    detail();
    controls();
  }

  function display() {
    const s = state;
    set($('connection'), s.online ? 'Online' : 'Offline', s.online ? 'up' : 'warn');
    $('updated').textContent = 'Updated ' + stamp(s.updated) + ' UTC · Checks every ' + POLL_MS / 1000 + 's';
    $('version').textContent = 'Monitor ' + s.version + ' · Extension ' + versionLabel();
    $('error').hidden = s.online && !s.error;
    $('error').textContent = [!s.online && 'Monitor offline. Showing the last recorded state. Start the local paper monitor to resume.', s.error].filter(Boolean).join(' ');
    set($('auto-state'), s.auto ? 'On' : 'Paused', s.auto ? 'up' : 'warn');
    $('auto').textContent = s.auto ? 'Pause Paper Auto' : 'Start Paper Auto';
    $('refresh').textContent = s.refreshing ? 'Updating tests…' : 'Update all tests';
    $('progress').textContent = s.progress || (s.refreshing ? 'Running strategy tests…' : 'Historical results in USD');
    $('pending').hidden = !s.pending;
    if (s.message) $('receipt').textContent = s.message;
    pnl('net', s.net_usd);
    $('trades').textContent = s.trades;
    $('drawdown').textContent = usd(s.drawdown_usd);
    $('count').textContent = s.markets.length;
    $('total-tests').textContent = s.markets.reduce((sum, row) => sum + row.tests, 0);
    showPosition(s.position);
    opportunities();
    markets();
    log();
    live.check();
    if (link) {
      live.review(link);
      link = null;
    }
    if (proposal && JSON.stringify(plan(proposal.action)) !== JSON.stringify(proposal)) dismiss(STALE);
  }

  function accept(next) {
    if (!extensionConnected()) throw new Error(RELOAD);
    if (state?.pending && !next.pending) {
      const result = next.events.find(event => event.kind === 'result' && event.at >= state.now);
      $('receipt').textContent = result ? 'Latest paper result · ' + result.message
        : 'Paper request processed. Check the activity log for its outcome.';
    }
    state = next;
    failed = false;
    display();
    void refreshComparison();
  }

  async function update(payload = { action: 'status' }, approval = null) {
    if (stopped || busy) return;
    clearTimeout(timer);
    const focused = document.activeElement;
    busy = true;
    controls();
    let writing = false;
    try {
      if (!extensionConnected()) throw new Error(RELOAD);
      if (approval) {
        // Only a read begun after the click can revalidate the reviewed terms.
        // display() withdraws a changed proposal. Escape and hiding the tab
        // can also withdraw it while the native host is responding.
        const latest = await requestPaper({ action: 'status' });
        if (stopped) return;
        accept(latest);
        if (proposal !== approval || !dialog.open || document.hidden) return;
        dismiss();
      }
      writing = payload.action !== 'status';
      if (writing) $('receipt').textContent = 'Submitting paper request…';
      const next = await requestPaper(payload);
      if (!stopped) accept(next);
    } catch (err) {
      if (stopped) return;
      failed = true;
      void refreshComparison();
      opportunities();
      live.check();
      markets();
      if (!extensionConnected()) stopped = true;
      if (proposal) dismiss();
      if (writing) $('receipt').textContent = 'Request unconfirmed. Check the activity log before retrying.';
      set($('connection'), 'Disconnected', 'warn');
      $('error').hidden = false;
      $('error').textContent = (stopped ? RELOAD : err.message) + (state ? ' Displayed data may be stale.' : '');
    } finally {
      busy = false;
      controls();
      if (!stopped && payload.action === 'status' && document.activeElement === document.body &&
          focused?.matches('button:enabled')) focused.focus({ preventScroll: true });
      if (!stopped && !document.hidden) timer = setTimeout(update, POLL_MS);
    }
  }

  function dismiss(message) {
    proposal = null;
    dialog.close();
    if (message) $('receipt').textContent = message;
  }

  function ask(action) {
    const offer = plan(action);
    if (!offer || proposal || busy) return;
    const p = offer.payload;
    if (p.action === 'refresh' || (p.action === 'auto' && !p.enabled)) {
      void update(p);
      return;
    }
    proposal = offer;
    $('confirm-title').textContent = p.action === 'trade' ? 'Open paper ' + p.side + ' on ' + p.market + '?'
      : p.action === 'close' ? 'Close ' + p.market + ' paper ' + state.position.side + '?' : 'Start Paper Auto?';
    $('confirm-text').textContent = p.action === 'trade' ? 'Up to $10 simulated collateral at ' + offer.leverage +
      '× leverage. The monitor uses a fresh price and its own exit rules.'
      : p.action === 'close' ? 'Request a close for the position opened ' + stamp(p.opened) +
        ' UTC. A fresh price is required.' + (p.market.startsWith('1000x:') ? ' The first 15 seconds are locked.' : '') +
        ' Paper Auto keeps its current setting.'
        : 'Shared paper rotation can open one position total across Perps at 10× and 1000x at 500×. Maximum simulated collateral is $10. Filters only change this view. No live trades.';
    controls();
    dialog.showModal();
  }

  for (const action of ['auto', 'refresh', 'long', 'short', 'close']) {
    $(action).addEventListener('click', event => { if (event.isTrusted && event.detail <= 1) ask(action); });
  }
  $('confirm').addEventListener('click', event => {
    if (!event.isTrusted || busy || !proposal || !dialog.open) return;
    const next = plan(proposal.action);
    if (!next || JSON.stringify(next) !== JSON.stringify(proposal)) return dismiss(STALE);
    void update(next.payload, proposal);
  });
  $('cancel').addEventListener('click', () => dismiss());
  dialog.addEventListener('cancel', () => { proposal = null; });
  $('sync').addEventListener('click', () => void update());
  for (const id of ['venue', 'search', 'signals']) $(id).addEventListener('input', () => {
    marketView.top();
    markets();
  });
  $('log-search').addEventListener('input', () => {
    logView.top();
    log();
  });
  $('rule-search').addEventListener('input', () => {
    testView.top();
    detail();
  });
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (document.hidden && proposal) dismiss();
    if (document.hidden && $('live-review').open) live.dismiss();
    if (!document.hidden) void update();
  });
  window.addEventListener('pagehide', () => { stopped = true; clearTimeout(timer); clearTimeout(openingTimer); });
  window.addEventListener('pageshow', event => {
    if (event.persisted) { stopped = false; void update(); }
  });
  if (!document.hidden) void update();
}

if (typeof document !== 'undefined' && window.top === window) mount();
