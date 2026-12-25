import { columnView, stamp } from './monitor-columns.js';
import { liveChoice, observationWindow, routeIssue } from './monitor-live-controls.js';
import { entryStatus } from '../perps/live-strategy.js';
import { monitorMarket } from '../perps/market.js';

const $ = id => document.getElementById(id);
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const pct = n => Number.isFinite(n) ? n.toFixed(1) + '%' : '—';
const phases = ['Ready now', 'Waiting', 'Stale'];

// Rank observations independently of both the market leader and the user's
// filters on the trading page. These are historical statistics, never grants.
export function opportunityRows(state, now = Date.now()) {
  const rows = [];
  for (const market of state.markets) {
    for (const d of market.details) {
      if (!d.active || !(d.trades > 0 && d.net > 0)) continue;
      const plan = d.live;
      const { until, reason } = observationWindow(market.at, plan ?? {}, now);
      const stale = !state.online ? 'Monitor offline. Showing the last observation.'
        : !plan || plan.side !== d.side || !['long', 'short'].includes(d.side) ? 'Waiting for a matching entry plan.'
          : !Number.isFinite(market.price) || market.price <= 0 ? 'Waiting for a fresh monitor quote.'
            : plan.entryWait === 'bar' ? 'Waiting for the latest closed candle.' : reason;
      const ready = !stale && market.tradable && plan.eligible === true && !plan.entryWait;
      const wins = Number.isSafeInteger(d.wins) && d.wins >= 0 && d.wins <= d.trades ? d.wins : null;
      const score = Number.isFinite(d.score) && d.score >= 0 && d.score <= 1 ? d.score * 100 : null;
      rows.push({
        market: market.market, venue: market.venue, symbol: market.symbol, id: d.id, side: d.side,
        entry: d.entry, exit: d.exit, net: d.net, trades: d.trades, score,
        winRate: wins === null ? null : wins / d.trades * 100,
        phase: phases[stale ? 2 : ready ? 0 : 1], until: stale ? null : until,
        reason: stale || entryStatus({ ...plan, eligible: ready, tradable: market.tradable }),
        at: market.at, bar: plan?.bar, interval: plan?.interval, planId: plan?.planId,
      });
    }
  }
  return rows.sort((a, b) => phases.indexOf(a.phase) - phases.indexOf(b.phase)
    || (b.score ?? -1) - (a.score ?? -1) || b.net - a.net || a.market.localeCompare(b.market) || a.id.localeCompare(b.id));
}

function quoteTime(row) {
  const close = Number.isSafeInteger(row.bar) && Number.isSafeInteger(row.interval) ? row.bar + row.interval : null;
  return 'Quote ' + stamp(row.at) + ' · Candle close ' + stamp(close);
}

function inspect(row) {
  const tr = document.createElement('tr'), cell = tr.insertCell();
  cell.colSpan = 8;
  const time = document.createElement('span');
  time.id = 'opportunity-clock';
  time.textContent = quoteTime(row);
  for (const [name, value] of [['Status', row.reason], ['Entry', row.entry], ['Exit', row.exit], ['UTC', time]]) {
    const line = document.createElement('p'), label = document.createElement('b');
    label.textContent = name + ' ';
    line.append(label, value);
    cell.append(line);
  }
  return tr;
}

// Resolve against every plan, including those hidden by a different page's
// filters. A click carries the displayed choice, never a mutable row index.
export function openingFor(state, row) {
  if (row.phase !== 'Ready now') return null;
  const { market, id: rule, planId, bar, side, interval } = row;
  const opening = { bar, side, interval };
  return liveChoice(state, market, rule, planId, opening) ? { market, rule, planId, opening } : null;
}

export function tradeButton(row, target, issue, review) {
  const button = document.createElement('button');
  button.className = 'review';
  button.textContent = 'Start live trade';
  button.disabled = !target || Boolean(issue);
  button.setAttribute('aria-haspopup', 'dialog');
  button.setAttribute('aria-label', 'Start live trade · ' + row.market + ' · ' + row.id + ' · ' + row.side);
  button.title = issue || 'Review one real ' + row.side + ' on ' + row.market + ' · ' + row.id;
  button.addEventListener('click', event => {
    if (event.isTrusted && event.detail <= 1 && !button.disabled && button.isConnected && target) review(target);
  });
  return button;
}

export function mountOpportunities(snapshot, live, review) {
  const pane = $('opportunities'), body = $('opportunity-rows');
  const view = columnView('opportunity', draw);
  const query = $('opportunity-search'), phase = $('opportunity-phase');
  let timer, expanded, previous;

  function draw() {
    clearTimeout(timer);
    if (pane.hidden || document.hidden) return;
    const state = snapshot();
    if (!state) return;
    const all = opportunityRows(state);
    const text = query.value.trim().toLowerCase();
    const rows = view.apply(all.filter(r => (!phase.value || r.phase === phase.value) &&
      [r.market, r.id, r.side].join(' ').toLowerCase().includes(text)), all.length);
    const counts = phases.map(p => all.filter(r => r.phase === p).length + ' ' + p.toLowerCase());
    const summary = counts.join(' · ') + ' · ' + state.markets.length + ' markets tracked';
    if ($('opportunity-count').textContent !== summary) $('opportunity-count').textContent = summary;
    $('opportunity-empty').hidden = rows.length > 0;
    $('opportunity-empty').textContent = all.length ? 'No matches for these filters.'
      : !state.online ? 'Waiting for an online monitor.' : 'No active signals with positive backtest net right now.';
    // Expire while a status call is in flight, even on a quiet market.
    let next = Infinity;
    for (const r of all) if (r.until) next = Math.min(next, r.until);
    if (Number.isFinite(next)) timer = setTimeout(draw, Math.max(0, next - Date.now()));
    const key = r => JSON.stringify([r.market, r.id]);
    const selected = expanded && rows.find(r => key(r) === expanded);
    if (!selected) expanded = null;
    // Keep inspection buttons attached when only the quote timestamp changed.
    const targets = rows.map(r => openingFor(state, r)), issues = rows.map(r => live.sessionIssue(r.market));
    const signature = JSON.stringify([expanded, issues, targets, selected && [selected.entry, selected.exit],
      rows.map(r => [r.market, r.id, r.side, r.phase, r.reason, r.score, r.winRate, r.trades, r.net])]);
    if (previous === signature) {
      if (selected) $('opportunity-clock').textContent = quoteTime(selected);
      return;
    }
    previous = signature;
    const focus = document.activeElement?.dataset;
    const fragment = document.createDocumentFragment();
    let restore;
    for (const [i, r] of rows.entries()) {
      const tr = document.createElement('tr'), button = document.createElement('button');
      const open = r === selected;
      button.dataset.opportunity = key(r);
      button.setAttribute('aria-expanded', String(open));
      button.setAttribute('aria-label', 'Inspect ' + r.market + ' · ' + r.id);
      button.textContent = r.symbol + ' · ' + r.venue;
      if (focus?.opportunity === key(r)) restore = button;
      tr.insertCell().append(button);
      for (const value of [r.phase, r.id, r.side, pct(r.score), pct(r.winRate), r.trades, money.format(r.net)]) {
        tr.insertCell().textContent = value;
      }
      for (const [i, label] of ['Score', 'Wins', 'Trades', 'Net USD'].entries()) tr.cells[i + 4].dataset.label = label;
      tr.cells[1].dataset.tone = r.phase === 'Ready now' ? 'up' : r.phase === 'Waiting' ? 'warn' : '';
      const problem = r.phase !== 'Ready now' ? r.reason : issues[i] || (!targets[i] &&
        (routeIssue(r) || 'No unique live plan for this strategy.'));
      const launch = tradeButton(r, targets[i], problem, review);
      launch.dataset.opportunityLive = key(r);
      if (focus?.opportunityLive === key(r)) restore = launch;
      tr.cells[1].append(launch);
      // A state that lasts a moment must not move the rows under the pointer.
      if (problem && !problem.endsWith('…')) {
        const why = document.createElement('small');
        why.textContent = problem;
        tr.cells[1].append(why);
      }
      fragment.append(tr);
      if (open) fragment.append(inspect(r));
    }
    body.replaceChildren(fragment);
    restore?.focus({ preventScroll: true });
  }

  body.addEventListener('click', event => {
    const key = event.target.closest('button')?.dataset.opportunity;
    if (!key) return;
    expanded = expanded === key ? null : key;
    draw();
  });
  for (const input of [query, phase]) input.addEventListener('input', () => { view.top(); draw(); });
  function route() {
    const [page, params] = location.hash.split('?');
    const active = page === '#opportunities';
    const filter = new URLSearchParams(params), coin = filter.get('coin');
    if (active && /^[A-Z][A-Z0-9]{0,11}$/.test(coin ?? '')) {
      const venue = filter.get('venue') === '1000x' ? '1000x' : monitorMarket('JLP:' + coin) ? 'JLP' : 'GUM';
      query.value = venue + ':' + coin;
    }
    pane.hidden = !active;
    document.body.classList.toggle('opportunity-view', active);
    $('monitor-link').removeAttribute('aria-current');
    $('opportunities-link').removeAttribute('aria-current');
    $(active ? 'opportunities-link' : 'monitor-link').setAttribute('aria-current', 'page');
    draw();
    if (location.hash === '#activity') $('activity').scrollIntoView();
  }
  window.addEventListener('hashchange', route);
  document.addEventListener('visibilitychange', draw);
  window.addEventListener('pagehide', () => clearTimeout(timer));
  route();
  return draw;
}
