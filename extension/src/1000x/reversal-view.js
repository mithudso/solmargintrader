/** Independent Classic paper comparators. No page controls, account or Auto reference. */
import { ReversalClock } from './reversal-clock.js';
import { readLocal } from '../core/page-runtime.js';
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
  const choice = el('span', keep.joint ? 'Paper ' + (sign > 0 ? 'short' : 'long') : 'Stay in cash');
  choice.dataset.sign = keep.joint ? 'up' : '';
  const elapsed = Math.max(0, age / 1000);
  const wait = retracedBefore ? 'Already retraced halfway' :
    'Mean wait at decision ' + fmt(p.remaining_sec, ' s', 1);
  const wrap = el('div');
  wrap.className = 'jump-card';
  const heading = el('div');
  heading.className = 'jump-top';
  heading.append(head, choice);
  wrap.append(heading,
    el('p', time(at) + ' · ' + (sign > 0 ? 'Rise ' : 'Drop ') + fmt(bp, ' bp') + ' · ' + wait),
    el('p', 'Combined net ' + fmt(joint) + ' · Direct net ' + fmt(p.net) + ' · Without best neighbor ' + fmt(row.withoutBest)),
    el('p', 'Early bust ' + chance(p.early_bust) + ' · Clears costs ' + chance(p.touch_even) + ' · Best move ' + fmt(p.mfe_bp, ' bp')),
    el('small', 'Decision ' + fmt(elapsed, ' s', 0) + ' ago · A gain during the lock can disappear before exit.'));
  return wrap;
}

function performance(data, sec, pairedOnly) {
  const { policies, n, touches, survived, capped, waitError, bustBrier, late, paired, available,
    active, openWaitError } = summarize(data, sec, pairedOnly);
  const block = el('div');
  const primary = policies.find(p => p.name === 'joint');
  const stats = el('dl');
  stats.className = 'jump-stats';
  for (const [label, value] of [['Scored at ' + sec + ' s', String(n)], ['Paired / available', paired + ' / ' + available],
    ['Positive net entries', primary.kept + ' / ' + n], ['Net per signal', fmt(primary.perSignal)]]) {
    const entry = el('div');
    entry.append(el('dt', label), el('dd', value));
    stats.append(entry);
  }
  block.append(stats);
  if (n) {
    const diagnostic = el('details');
    diagnostic.className = 'jump-diagnostic';
    diagnostic.append(el('summary', 'Forecast accuracy and liquidation timing'),
      el('p', 'Profitable after clearing costs ' + survived + ' / ' + touches + ' · Liquidations during exit ' + late +
        ' · No half retracement by 30 s ' + capped + ' / ' + n),
      el('p', 'Mean absolute wait error ' + fmt(waitError, ' s') + ' overall · ' + fmt(openWaitError, ' s') +
        ' on ' + active + ' jumps still unresolved at the decision. Early liquidation Brier score ' +
        fmt(bustBrier, '', 4) + '. Lower is better for both measures.'));
    block.append(diagnostic);
  } else block.append(el('p', pairedOnly && available ? 'No matched jumps yet. Clear the paired filter to see all available decisions.'
    : 'No completed jumps in this view. Each score needs a full minute of marks after the trigger.'));
  const table = el('table');
  table.setAttribute('aria-label', 'Reversal paper results at ' + sec + ' seconds');
  const labels = ['Paper rule', 'Taken', 'Per trade', 'Per signal', 'Ex best', 'With slip'];
  const header = table.createTHead().insertRow();
  for (const label of labels) {
    const th = el('th', label);
    th.scope = 'col';
    header.append(th);
  }
  const body = table.createTBody();
  for (const policy of policies) {
    const tr = body.insertRow();
    tr.dataset.rule = policy.name;
    const [title, definition] = RULES[policy.name];
    const details = el('details');
    details.dataset.rule = policy.name;
    details.append(el('summary', title), el('p', definition),
      el('p', 'Best ' + fmt(policy.best) + ' · 1 s fills ' + fmt(policy.fast) + ' · 5 s fills ' + fmt(policy.slow) +
        ' · Liquidated ' + (policy.bust === null ? '—' : chance(policy.bust))),
      el('p', 'Mean without two best trades ' + fmt(policy.withoutTwo)));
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
  const power = $('reversal-power'), horizon = $('reversal-clock'), pairs = $('reversal-pairs');
  const results = $('reversal-results'), info = $('reversal-info');
  let engine, enabled = false, error = '', warning = '', lastDraw = -1, lastReceipt = 0;
  let history = [], session = [], cancellations = 0, lastReason = '';
  const refresh = () => {
    const sec = Number(horizon.value);
    const focused = results.contains(document.activeElement) ? document.activeElement.closest('details') : null;
    const open = new Set([...results.querySelectorAll('details[open]')].map(d => d.dataset.rule));
    results.replaceChildren(performance(scope.value === 'session' ? session : history, sec, pairs.checked));
    for (const d of results.querySelectorAll('details')) {
      d.open = open.has(d.dataset.rule);
      if (focused && focused.dataset.rule === d.dataset.rule) d.querySelector('summary').focus({ preventScroll: true });
    }
  };
  const draw = (now = Date.now()) => {
    const stamp = Math.floor(now / 1000);
    if (stamp === lastDraw) return;
    lastDraw = stamp;
    power.disabled = Boolean(error);
    power.textContent = error ? 'Unavailable' : enabled ? 'Pause comparisons' : 'Start comparisons';
    power.setAttribute('aria-pressed', String(enabled && !error));
    const live = lastReceipt && now >= lastReceipt && now - lastReceipt <= 2000;
    const { warmup, cooldown, observing } = clock.status();
    const state = error || (!enabled ? 'Paused' : !engine ? 'Loading verified model' :
      !live ? 'Waiting for continuous oracle marks' : observing ? 'Scoring a jump' :
      cooldown > warmup ? 'Next trigger in ' + cooldown + ' s' :
      warmup ? 'Warming up · ' + warmup + ' s of marks needed' : 'Watching for a fresh jump');
    const reason = lastReason ? ' · Last exclusion — ' + lastReason : '';
    const label = asset + ' · ' + state + reason;
    const detail = state + ' · Exclusions in this window ' + cancellations + reason + (warning ? ' · ' + warning : '');
    if (status.textContent !== label) status.textContent = label;
    if (info.textContent !== detail) info.textContent = detail;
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
        history = mergeHistory(next, history);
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
  pairs.addEventListener('change', refresh);
  scope.addEventListener('change', refresh);
  refresh();
  void readLocal(key).then(saved => {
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
