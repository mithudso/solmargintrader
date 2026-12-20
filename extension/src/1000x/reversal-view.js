/** Independent Classic paper comparators. No page controls, account or Auto reference. */
import { ReversalClock } from './reversal-clock.js';
import { ASSETS, LIMIT, RULES, ReversalStudy, readBundle, historyKey, mergeHistory, summarize } from './reversal-study.js';

const $ = id => document.getElementById(id);
const el = (tag, text = '') => {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
};
const fmt = (v, unit = '%', digits = 2) => Number.isFinite(v) ? v.toFixed(digits) + unit : '—';
const chance = x => fmt(x * 100, '%', 1);
const time = at => new Date(at).toLocaleTimeString();

function describe(row, now) {
  const { predicted: p, observation, at, decision, sign, bp, joint, keep, retracedBefore } = row;
  const age = now - decision;
  const last = age < 0 || age > 5000;
  const head = el('strong', observation + ' s · ' + (last ? 'Earlier at ' + time(decision) : 'Observed at ' + time(decision)));
  const choice = el('span', keep.joint ? 'Paper ' + (sign > 0 ? 'short' : 'long') : 'Cash');
  choice.dataset.sign = keep.joint ? 'up' : '';
  const elapsed = Math.max(0, age / 1000);
  const wait = retracedBefore ? 'Already retraced halfway' :
    'Mean wait at decision ' + fmt(p.remaining_sec, ' s', 1);
  const wrap = el('div');
  wrap.className = 'jump-card';
  wrap.append(head, choice,
    el('p', time(at) + ' · ' + (sign > 0 ? 'Rise ' : 'Drop ') + fmt(bp, ' bp') + ' · ' + wait),
    el('p', 'Combined net ' + fmt(joint) + ' · Direct net ' + fmt(p.net) + ' · Without best neighbor ' + fmt(row.withoutBest)),
    el('p', 'Early bust ' + chance(p.early_bust) + ' · Clears costs ' + chance(p.touch_even) + ' · Best move ' + fmt(p.mfe_bp, ' bp')),
    el('small', 'After ' + fmt(elapsed, ' s', 0) + ' · Timing is an estimate. Price may cross the hurdle during the lock.'));
  return wrap;
}

function performance(data, sec) {
  const { policies, n, touches, survived, capped, waitError, bustBrier, late } = summarize(data, sec);
  const block = el('div');
  block.append(el('p', n ? n + ' scored · ' + survived + ' of ' + touches + ' cost-clearing paths closed profitable · ' +
    late + ' late busts · ' + capped + ' waits capped' : 'No complete scored paths yet. A trigger needs a full minute of subsequent marks.'));
  if (n) block.append(el('p', 'Mean absolute wait error ' + fmt(waitError, ' s') + ' · Early bust Brier score ' +
    fmt(bustBrier, '', 4) + ' · Lower scores are better.'));
  const table = el('table');
  table.setAttribute('aria-label', 'Reversal paper results at ' + sec + ' seconds');
  const labels = ['Filter', 'Taken', 'Trade', 'Signal', 'Ex best', 'Slip'];
  const header = table.createTHead().insertRow();
  for (const label of labels) header.append(el('th', label));
  const body = table.createTBody();
  for (const policy of policies) {
    const tr = body.insertRow();
    tr.dataset.rule = policy.name;
    const [title, definition] = RULES[policy.name];
    const details = el('details');
    details.append(el('summary', title), el('p', definition),
      el('p', 'Best ' + fmt(policy.best) + ' · 1 s fills ' + fmt(policy.fast) + ' · 5 s fills ' + fmt(policy.slow) +
        ' · Liquidated ' + (policy.bust === null ? '—' : chance(policy.bust))));
    tr.insertCell().append(details);
    tr.insertCell().textContent = policy.kept + '/' + policy.n;
    for (const value of [policy.net, policy.perSignal, policy.withoutBest, policy.slip]) {
      const cell = tr.insertCell();
      cell.textContent = fmt(value);
      cell.dataset.sign = value > 0 ? 'up' : value < 0 ? 'down' : '';
    }
    [...tr.cells].forEach((cell, i) => { cell.dataset.label = labels[i]; });
  }
  block.append(table);
  return block;
}

async function load(asset) {
  const url = chrome.runtime.getURL('src/1000x/reversal-models.local.json');
  const response = await fetch(url, { cache: 'no-store' });
  if (!response.ok) throw new Error('No local model');
  return readBundle(await response.arrayBuffer(), asset);
}

export function mountReversals(asset, saveSettings) {
  if (!ASSETS.includes(asset)) return null;
  const clock = new ReversalClock(), key = historyKey(asset);
  const panel = $('reversal-bots'), sniper = $('reversal-sniper'), scope = $('bots-scope');
  panel.hidden = sniper.hidden = false;
  const status = $('reversal-status'), timeline = $('reversal-calls');
  const power = $('reversal-power'), horizon = $('reversal-clock');
  const results = $('reversal-results'), info = $('reversal-info');
  let engine, enabled = false, error = '', warning = '', lastDraw = -1, lastReceipt = 0;
  let history = [], session = [], cancellations = 0, lastReason = '';
  const refresh = () => {
    const sec = Number(horizon.value);
    const open = [...results.querySelectorAll('details[open]')].map(d => d.closest('tr').dataset.rule);
    results.replaceChildren(performance(scope.value === 'session' ? session : history, sec));
    for (const d of results.querySelectorAll('details')) d.open = open.includes(d.closest('tr').dataset.rule);
  };
  const draw = (now = Date.now()) => {
    const stamp = Math.floor(now / 1000);
    if (stamp === lastDraw) return;
    lastDraw = stamp;
    power.textContent = enabled ? 'Pause comparisons' : 'Start comparisons';
    power.setAttribute('aria-pressed', String(enabled));
    const live = lastReceipt && now >= lastReceipt && now - lastReceipt <= 2000;
    const state = error || (!enabled ? 'Paused' : !engine ? 'Loading verified model' :
      !live ? 'Waiting for continuous oracle marks' : engine.pending.size ? 'Scoring a jump' : 'Watching for a fresh jump');
    status.textContent = asset + ' · ' + state + (lastReason ? ' · Last exclusion — ' + lastReason : '');
    info.textContent = state + ' · ' + cancellations + ' interrupted or unscorable events this window. ' + warning;
    const calls = engine && live && enabled && !error ? [...engine.pending.values()] : [];
    // Never redisplay an old prediction as a current entry.
    timeline.replaceChildren(...calls.map(p => describe(p, now)));
  };
  const reset = () => {
    lastReceipt = 0;
    handle(clock.interrupt());
    engine?.pending.clear();
    lastDraw = -1;
  };
  const publish = async rows => {
    session = mergeHistory(session, rows);
    history = mergeHistory(history, rows);
    refresh();
    try {
      // Serialize one read/merge/write per completed jump across same-asset windows.
      await navigator.locks.request(key, async () => {
        const saved = (await chrome.storage.local.get(key))[key];
        const next = mergeHistory(saved, history);
        await chrome.storage.local.set({ [key]: next });
        history = next;
        warning = '';
      });
    } catch { warning = 'Saving unavailable. This window still tracks results.'; }
    refresh();
  };
  function handle(events) {
    if (!engine || !events.length) return;
    const settled = [];
    for (const event of events) {
      if (event.type === 'cancel') {
        cancellations++;
        lastReason = event.reason;
      } else if (event.type === 'decision') lastReason = '';
      const row = engine.consume(event);
      if (row) settled.push(row);
    }
    lastDraw = -1;
    if (settled.length) void publish(settled);
  }
  const run = on => {
    if (!on) reset();
    enabled = on;
    lastDraw = -1;
    draw();
  };
  power.addEventListener('click', () => { run(!enabled); saveSettings(); });
  horizon.addEventListener('change', refresh);
  scope.addEventListener('change', refresh);
  refresh();
  void chrome.storage.local.get(key).then(saved => {
    history = mergeHistory(saved[key], history);
    refresh();
  }).catch(() => { warning = 'History unavailable. Tracking this window.'; });
  void load(asset).then(bundle => {
    engine = new ReversalStudy(asset, bundle);
    lastDraw = -1;
  }).catch(() => {
    error = 'No verified local fit. Comparisons unavailable.';
    lastDraw = -1;
  });
  $('reversal-limit').textContent = String(LIMIT);
  draw();
  return {
    run, draw, reset, get running() { return enabled; },
    update(quote, live, now) {
      if (!engine || !enabled || error) return;
      try {
        if (!live || !quote || now < quote.receivedMs || now - quote.receivedMs > 1000) return reset();
        lastReceipt = quote.receivedMs;
        handle(clock.observe({ at: Math.floor(quote.exchangeMs), received: quote.receivedMs, price: quote.price }));
      } catch {
        error = 'Paper comparison interrupted. Reopen to reset.';
        reset();
      }
    },
  };
}
