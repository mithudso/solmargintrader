import { newsAvailable } from '../perps/position-news.js';
import { entryCounts, entryWindow, liveSession, orderNotice, sessionButtons, sessionsOf } from '../perps/live-controls.js';
import { entryStatus } from '../perps/live-strategy.js';
import { monitorMarket } from '../perps/market.js';
import { call } from './ui-kit.js';
import { extensionConnected } from '../core/page-runtime.js';

const types = ['perpsLiveAuto', 'classicLiveAuto'];
const idle = s => s && ['off', 'stopped'].includes(s.phase) && !s.recovery;
const stale = 'This strategy or market changed. Choose the current test and review again.';
const perpsOrders = 'Open orders block entry unless all are verified TP/SL orders or all are verified limit closes on other coins.';
const $ = id => document.getElementById('live-' + id);

export function routeIssue(row) {
  if (row?.venue === '1000x' && /^1000x:[A-Z][A-Z0-9]{0,11}$/.test(row.market)) return '';
  if (monitorMarket(row?.market)) return '';
  return 'Live unavailable. Jupiter cannot route this contract separately by ticker.';
}

export function liveChoice(state, market, rule, planId, opening) {
  if (state?.mode !== 'paper' || state.online !== true) return null;
  const rows = state.markets.filter(m => m.market === market);
  if (rows.length !== 1) return null;
  const row = rows[0], matches = row.details.filter(d => d.id === rule);
  if (matches.length !== 1 || matches[0].live?.planId !== planId) return null;
  const d = matches[0], choice = choiceFor(row, d);
  if (!choice || opening === undefined) return choice;
  // The visible opening may have disappeared while the review was open.
  // Never turn a lapsed opportunity into a grant for a future candle.
  const plan = d.live;
  if (opening?.side !== d.side || opening.bar !== plan.bar ||
      (opening.interval !== undefined && opening.interval !== plan.interval) ||
      d.active !== true || !(d.trades > 0 && d.net > 0) || !Number.isFinite(row.price) || row.price <= 0 ||
      plan.eligible !== true || plan.entryWait || observationWindow(row.at, plan, Date.now()).reason) return null;
  return { ...choice, opening: { bar: plan.bar, side: plan.side, interval: plan.interval } };
}

function choiceFor(row, d) {
  const { market } = row, classic = row.venue === '1000x';
  if (routeIssue(row) || row.market !== row.venue + ':' + row.symbol ||
      row.tradable !== true || row.leverage !== (classic ? 500 : 10)) return null;
  const plan = d.live;
  if (!plan || typeof plan.planId !== 'string' || !/^[a-f0-9]{32}$/.test(plan.planId) ||
      !['long', 'short'].includes(d.side) || plan.side !== d.side ||
      !(classic ? plan.interval === 60 && plan.hold === 300 && (row.terms?.max_hold_s ?? 300) >= 300
        : [3600, 86400].includes(plan.interval)) ||
      !Number.isSafeInteger(plan.hold) || plan.hold <= 0 || typeof plan.on_flat !== 'boolean' ||
      ![plan.stop, plan.target].every(n => n > 0 && n < 1 && Number.isFinite(n))) return null;
  return { type: classic ? types[1] : types[0], market, symbol: row.symbol, leverage: row.leverage,
    rule: d.id, planId: plan.planId, entry: d.entry, side: d.side, stop: plan.stop, target: plan.target,
    hold: plan.hold, onFlat: plan.on_flat, interval: plan.interval };
}

// Check duplicates against the full snapshot even when a filter hides one.
// Click and confirmation still resolve the exact plan independently.
export function reviewOptions(state, row, rules, issue) {
  const unique = state.markets.filter(m => m.market === row.market).length === 1;
  const counts = new Map();
  for (const d of row.details) counts.set(d.id, (counts.get(d.id) || 0) + 1);
  return rules.map(rule => ({
    rule, problem: issue || (state.mode === 'paper' && state.online === true && unique &&
      counts.get(rule.id) === 1 && choiceFor(row, rule)
      ? '' : 'This strategy has no usable live plan. Choose another strategy.'),
  }));
}

// Both venues expire the observation at the first of the quote deadline
// and the end of the candle following the signal. This is display only.
export function observationWindow(at, plan, now) {
  if (!Number.isSafeInteger(at) || at <= 0 || at * 1000 > now || now >= (at + 12) * 1000)
    return { reason: 'Waiting for a fresh monitor quote.' };
  const { interval, bar } = plan;
  if (![60, 3600, 86400].includes(interval) || !Number.isSafeInteger(bar) || bar <= 0 ||
      bar % interval || at < bar + interval || now >= (bar + 2 * interval) * 1000)
    return { reason: 'Waiting for the latest closed candle.' };
  return { until: Math.min(at + 12, bar + 2 * interval) * 1000 };
}

export function entryReadiness(at, plan, now = Date.now()) {
  return observationWindow(at, plan, now).reason || entryStatus(plan);
}

export function reviewLink(hash) {
  // Only terminal links have a plan. Venue links select from current signals.
  if (hash.startsWith('#trade?') || hash.startsWith('#opportunities?')) return null;
  const params = new URLSearchParams(hash.slice(1));
  if (!params.has('market')) return null;
  const target = { market: params.get('market'), rule: params.get('strategy'), planId: params.get('planId') };
  if (params.has('opportunity') || params.has('bar') || params.has('side')) {
    target.opening = { side: params.get('side'), bar: Number(params.get('bar')) };
  }
  return target;
}

const repeatable = choice => choice?.type === types[0] && choice.leverage === 10 && !choice.opening;

// An unpacked monitor can load newer markup while the old worker is
// protecting a position. Keep the review within that worker's capabilities.
function repeatAvailable() {
  const version = globalThis.chrome?.runtime?.getManifest?.()?.version;
  if (!version) return false;
  const [major, minor] = version.split('.').map(Number);
  return major > 0 || (major === 0 && minor >= 74);
}

export function startArgs(choice, collateral, count = '1', days = '1') {
  if (!choice || typeof collateral !== 'string' || !/^(?:[0-9]|10)(?:\.\d{1,2})?$/.test(collateral) ||
      Number(collateral) > 10 || Number(collateral) < (choice.leverage === 500 ? 5 : 0.01)) return null;
  const { market, symbol, rule, planId } = choice;
  if (typeof count !== 'string' || !/^(?:[1-9]|10)$/.test(count)) return null;
  const entries = Number(count);
  if (entries > 1 && (!repeatable(choice) || !['1', '7', '30'].includes(days))) return null;
  return { market, symbol, rule, planId, entries, collateral, confirmed: true,
    ...(entries > 1 && { entryDays: Number(days) }),
    ...(choice.opening && { opening: choice.opening }) };
}

const duration = s => s % 86400 === 0 ? s / 86400 + 'd' : s % 3600 === 0 ? s / 3600 + 'h' : s / 60 + 'm';
const percent = fraction => Number((100 * fraction).toFixed(4)) + '%';

// Bind the exit grant to the original fill and deadline. A fresh quote or a
// different strategy selection must never start a new holding period.
function exitReview(session) {
  const s = session?.state, info = s?.exitReview;
  if (session?.type !== 'perpsLiveAuto' || session.busy || !s?.recovery || s.phase !== 'blocked' ||
      !s.id || !s.market || !s.symbol || !s.rule || !info) return null;
  const { entry, side, opened, sl, tp, hold, sizeBase } = info;
  if (!['long', 'short'].includes(side) || ![entry, sl, tp].every(n => Number.isFinite(n) && n > 0) ||
      !Number.isSafeInteger(opened) || opened <= 0 || !Number.isSafeInteger(hold) || hold <= 0 ||
      opened + hold * 1000 > 8.64e15) return null;
  const terms = { entry, side, opened, sl, tp, hold };
  const key = JSON.stringify([s.id, s.market, s.symbol, s.rule, s.planId, terms, sizeBase]);
  return { terms, sizeBase, key };
}

// The Jupiter tab compares the quantity with the open position before any
// exit can run. Only records that predate it need the owner to supply one.
function exitRequest(review, typed) {
  const units = review.sizeBase ?? typed;
  if (typeof units !== 'string' || units.length > 24 || !/^(?:0|[1-9]\d*)(?:\.\d+)?$/.test(units) || !(Number(units) > 0)) return null;
  return { ...review.terms, sizeBase: units.includes('.') ? units.replace(/0+$/, '').replace(/\.$/, '') : units };
}

const usdPrice = n => '$' + Number(n.toPrecision(12));
const holding = (s, { terms, sizeBase }) => [terms.side, sizeBase, s.symbol, 'from', usdPrice(terms.entry)].filter(Boolean).join(' ');

// Don't replace focused selectors on every status poll. The public strategy
// name alone must never transfer a choice to a new plan or another contract.
function choices(select, items, selected) {
  const options = select.options;
  if (options.length !== items.length || items.some(([value, text, disabled], i) =>
    options[i].value !== value || options[i].textContent !== text || options[i].disabled !== Boolean(disabled))) {
    select.replaceChildren(...items.map(([value, text, disabled]) => {
      const option = new Option(text, value);
      option.disabled = Boolean(disabled);
      return option;
    }));
  }
  if (select.value !== selected) select.value = selected;
}

export function mountLive(snapshot, onSessionChange = () => {}) {
  const dialog = $('review'), consent = $('consent'), amount = $('collateral');
  const count = $('entries'), days = $('days');
  const news = $('news');
  const reviewed = () => {
    if (count.value !== '1' && !repeatAvailable()) return null;
    const args = startArgs(choice, amount.value, count.value, days.value);
    if (args && news.checked) {
      if (choice.type !== 'perpsLiveAuto' || !newsAvailable()) return null;
      args.newsExits = true;
    }
    return args;
  };
  const units = $('exit-units');
  const channels = new Map();
  let choice, recovery, focus, posted, seen, agreed, reviewHash, timer;
  // The records that had a button here when the owner last chose a session.
  const known = new Set();
  const settled = e => !e.pending && idle(e.state);
  const states = () => [...channels.values()].map(c => c.state);

  // The sessions of both products, in the order each worker lists them. One
  // that is only just being started has no state yet.
  function sessions() {
    return [...channels.values()].flatMap(({ type, state, pending, target }) => {
      const list = sessionsOf(state).filter(s => s.phase !== 'off')
        .map(s => ({ type, key: type + ':' + s.symbol, name: s.market ?? s.symbol ?? 'Unknown record', state: s }));
      if (pending === 'start' && !list.some(e => e.key === target.key)) list.unshift({ type, ...target });
      return list.map(e => ({ ...e, busy: Boolean(pending), pending: e.key === target?.key ? pending : '' }));
    });
  }

  // The panel follows the session started or chosen here. Otherwise it shows
  // the first one that is not finished and stays there. A status poll must not
  // put the Stop button of another session under the pointer.
  function shown() {
    const all = sessions();
    return all.find(e => e.key === focus) ?? all.find(e => !settled(e)) ?? {};
  }

  const lost = 'Recovery required. Check Jupiter. The session record is unavailable.';
  function recoveryText(session) {
    const s = session.state, exit = exitReview(session);
    if (!s.id) return lost;
    if (exit) return 'Automated exits are off for the ' + s.market + ' trade. If the ' + holding(s, exit) +
      ' is still open on Jupiter, choose Review exits only. If it is closed, choose Review interrupted session.';
    return s.market
      ? 'Recovery required for ' + s.market + '. No new entry. Check positions, open orders and wallet requests before choosing Review interrupted session.'
      : 'Recovery required. Check Jupiter, then review the interrupted session in the Perps dashboard.';
  }

  // One coin runs in one product at a time, and Classic runs a single session.
  // Without a market this is the first session that rules out any trade.
  function conflict(market) {
    if ([...channels.values()].some(c => c.pending)) return 'Updating live session…';
    const open = sessions().filter(e => !settled(e)), symbol = market?.split(':')[1];
    const taken = open.find(({ state }) => !market || !state.symbol || state.symbol === symbol);
    if (taken) return !taken.state.recovery ? 'A live session is in progress on ' + taken.state.symbol + '. See Live auto above.'
      : !taken.state.id ? lost
      : 'Recovery required for ' + (taken.state.symbol ? taken.name : 'an unreadable record') + '. See Live auto above.';
    return market?.startsWith('1000x:') && open.some(e => e.type === types[1])
      ? 'Classic runs one live session at a time. See Live auto above.' : '';
  }
  function sessionIssue(market) {
    return conflict(market) || (states().includes(null)
      ? 'Live status unavailable. Check Jupiter while the monitor reconnects.'
      : states().every(Boolean) ? '' : 'Checking live session status…');
  }
  const notice = text => { $('notice').textContent = text; };
  const resolve = c => liveChoice(snapshot(), c.market, c.rule, c.planId, c.opening);
  const changed = c => c.opening ? 'This opening changed or expired. Choose a Ready now opportunity.' : stale;
  const coin = $('market'), strategy = $('strategy'), launch = $('launch');
  let picked = null, blocked = '', plans = new Map();

  function markets(list, market) {
    choices(coin, list.length ? list.map(m => [m.market, m.market]) : [['', 'No markets']], market || '');
    coin.disabled = !list.length;
  }

  function picker(row, options, issue) {
    plans = new Map();
    const items = [['', 'Choose a strategy']];
    for (const { rule: d, problem } of options) {
      if (!problem) plans.set(d.id, { market: row.market, rule: d.id, planId: d.live.planId });
      items.push([d.id, d.id + ' · ' + (d.side || '—') + (problem ? ' · unavailable' : ''), !!problem]);
    }
    const previous = picked && plans.get(picked.rule);
    if (!previous || previous.market !== picked.market || previous.planId !== picked.planId) picked = null;
    blocked = issue || (!options.length ? 'No matching strategies. Check the filters under Strategy results.'
      : !plans.size ? 'No live plans in these results. Check the strategy filters or update tests.' : '');
    choices(strategy, items, picked?.rule || '');
    strategy.disabled = !plans.size;
    showLaunch();
  }

  // Eligibility changes with the mark. Keep it out of the plan identity and
  // the start request, and read the exact strategy again on every refresh.
  function readiness(target) {
    const row = snapshot()?.markets.find(m => m.market === target.market);
    const d = row?.details.find(d => d.id === target.rule && d.live?.planId === target.planId);
    if (!d) return stale;
    return entryReadiness(row.at, d.live);
  }

  function showLaunch() {
    const problem = !snapshot() ? 'Waiting for current monitor data.' : blocked || sessionIssue(coin.value);
    launch.disabled = Boolean(problem) || !picked;
    const text = problem || (picked ? picked.market + ' · ' + picked.rule + ' · ' + readiness(picked)
      : 'Choose a strategy to review. The lists follow the filters below.');
    const help = 'Real funds · ' + text;
    if ($('help').textContent !== help) $('help').textContent = help;
    if (dialog.open && choice) reviewRisk();
  }

  strategy.onchange = () => {
    picked = plans.get(strategy.value) || null;
    showLaunch();
  };
  launch.onclick = event => {
    if (!event.isTrusted || event.detail > 1 || launch.disabled || !picked ||
        picked.market !== coin.value || picked.rule !== strategy.value) return;
    review(picked);
  };

  // This notice goes away with the session that caused it.
  function refuse(market) {
    posted = { market, text: sessionIssue(market) };
    dismiss(posted.text);
  }

  function showReview() {
    reviewHash = location.hash;
    dialog.showModal();
    // A previous review may have been scrolled down to the consent controls.
    dialog.scrollTop = 0;
  }

  function dismiss(message) {
    choice = recovery = agreed = reviewHash = null;
    $('exit').hidden = true;
    units.value = '';
    consent.checked = false;
    $('start').disabled = true;
    dialog.close();
    if (message) notice(message);
  }

  function validate() {
    if (recovery?.exit) {
      const valid = exitRequest(recovery.exit, units.value);
      $('exit-help').textContent = valid ? '' : 'Enter the quantity as a number, without the coin name.';
      $('start').disabled = !valid || !consent.checked || agreed !== JSON.stringify(valid);
      return;
    }
    const args = reviewed();
    if (choice) {
      const multiple = count.value !== '1';
      $('window').hidden = !multiple;
      const perEntry = Number(amount.value);
      $('size').textContent = args ? choice.leverage + '× · ' +
        (perEntry * choice.leverage).toFixed(2) + ' USDC exposure before fees' +
        (multiple ? ' per trade · ' + (perEntry * args.entries).toFixed(2) + ' USDC maximum total collateral' : '')
        : 'Check the entry limit and enter ' + (choice.leverage === 500 ? '5' : '0.01') + '–10 USDC per entry.';
      const method = choice.market.startsWith('GUM:') ? ' via the GUM API' :
        choice.market.startsWith('JLP:') ? ' via the Jupiter wallet' : '';
      const trades = multiple ? 'up to ' + count.value + ' real ' + choice.side + ' entries' : 'one real ' + choice.side;
      const ack = 'I authorize ' + trades + ' on ' + choice.market + method +
        (multiple ? ' within ' + (days.value === '1' ? '24 hours' : days.value + ' days') + ' and their automated exits.'
          : ' with these settings and its automated exit.');
      if ($('ack').textContent !== ack) $('ack').textContent = ack;
    }
    $('start').disabled = !consent.checked || !(recovery ||
      (args && !sessionIssue(choice.market) && agreed === JSON.stringify(args)));
  }

  const label = ({ state: s, pending }) => pending === 'start' ? 'starting' : pending === 'stop' ? 'stopping'
    : s?.phase === 'blocked' ? 'needs review' : s?.phase;

  function render() {
    const all = sessions(), broken = all.find(e => e.state?.recovery && !known.has(e.state.id));
    // The result of a session must not hide one that has lost its exits since.
    if (broken && settled(shown())) focus = broken.key;
    const session = shown(), { type, state: s, pending, busy } = session;
    if (session.key && !settled(session) && states().every(Boolean)) focus = session.key;
    const phase = label(session) ?? (states().every(Boolean) ? 'off' : 'unknown');
    $('phase').textContent = (s?.phase === 'blocked' && s.symbol ? s.symbol + ' ' : '') + phase;
    $('panel').dataset.active = String(all.some(e => !settled(e)));
    $('stop').hidden = pending === 'stop' || !(pending === 'start' || (s?.owner === true && !s.recovery && !idle(s)));
    $('clear').hidden = !(s?.recovery && s.market && s.id && !busy);
    const exit = exitReview(session);
    $('resume').hidden = !exit;
    $('activity').href = '../perps/activity.html' + (type === types[0] && s?.symbol ? '#session=' + s.symbol : '');
    sessionButtons($('sessions'), all.filter(e => e.key === session.key || !settled(e))
      .map(e => ({ id: e.key, text: e.name + ' · ' + label(e), current: e.key === session.key }))
      .sort((a, b) => a.text < b.text ? -1 : 1), key => { choose(key); render(); });
    const title = 'Stop live automation' + ($('sessions').hidden || !session.key ? '' : ' · ' + session.key.split(':')[1]);
    if ($('stop').textContent !== title) $('stop').textContent = title;
    const budget = s && type === 'perpsLiveAuto' ? entryCounts(s)
      : Number.isInteger(s?.used) && Number.isInteger(s?.entries) ? s.used + '/' + s.entries + ' entries used' : '';
    const description = s?.rule ? [s.market || s.symbol, s.rule, s.collateral + ' USDC', budget, entryWindow(s, Date.now())] : [];
    const message = pending ? 'Updating live session…'
      : phase === 'unknown' ? 'Status unavailable. Check Jupiter before trading.'
      : s?.recovery ? [s.message, recoveryText(session), !sessionIssue('GUM:') &&
        (type === types[1] ? 'Perps can still trade other coins.' : 'Other coins can still trade.')].filter(Boolean).join(' ')
      : s?.owner === false && !idle(s) ? 'Managed in another tab. ' + s.message
      : s?.message || 'Paper Auto runs separately.';
    const text = [...description, message, s?.newsStatus, !pending && orderNotice(s)].filter(Boolean).join(' · ');
    if ($('status').textContent !== text) $('status').textContent = text;
    if (posted && sessionIssue(posted.market) !== posted.text) {
      if ($('notice').textContent === posted.text) notice('');
      posted = null;
    }
    // Keep row actions synchronized even when the paper snapshot has not
    // changed since the last heartbeat.
    const now = JSON.stringify([[...channels.values()].map(c => [c.pending, c.state === null, !c.state]),
      all.filter(e => !settled(e)).map(e => [e.key, e.name, e.state?.recovery, e.state?.id])]);
    if (now !== seen) {
      seen = now;
      onSessionChange();
    }
    showLaunch();
    if (dialog.open && choice && conflict(choice.market)) refuse(choice.market);
    if (dialog.open && recovery) {
      const saved = find(recovery.id);
      if (!saved?.state.recovery || (recovery.exit && recovery.exit.key !== exitReview(saved)?.key)) refuse(recovery.market);
    }
    validate();
  }

  function reviewRisk() {
    const { leverage, symbol } = choice;
    const text = readiness(choice) + (choice.opening
      ? ' One entry on this signal only. It can trade immediately after confirmation. ' +
        (leverage === 10 ? 'For multiple entries, select the strategy in the monitor instead. ' : '')
      : count.value === '1' ? ' One entry within 24 hours. A current signal can trade immediately. '
        : ' The first signal can trade immediately. Later entries require a confirmed exit and a fresh closed candle. ' +
          (choice.interval === 86400 ? 'Daily trades also require a new direction signal. ' : '') +
          'Exits stay active past the cutoff. ') +
      (repeatable(choice) && !repeatAvailable() ? 'Multiple entries become available after the next idle update. ' : '') +
      (leverage === 500 ? 'Classic locks exits for 15 seconds. A small move can liquidate the full stake. ' : '') +
      'An existing long or short on ' + symbol + ' blocks entry. Positions in other coins can stay open. ' +
      (choice.market.startsWith('GUM:')
        ? 'GUM API · Isolated USDC with local signing. Fill or kill with 0.5% maximum slippage from the best quote. Lot rounding can reduce exposure. Keep this monitor open. '
        : (leverage === 500 ? '' : 'JLP uses the Jupiter website and wallet. ' + perpsOrders + ' ') +
          'Check the connected wallet in Jupiter. Keep both tabs open through exit. The wallet may prompt. ') +
      'Stops can slip or fail. Stopping automation leaves positions open.';
    if ($('risk').textContent !== text) $('risk').textContent = text;
  }

  function review(target) {
    if (dialog.open) return;
    if (conflict(target.market)) return refuse(target.market);
    choice = resolve(target);
    if (!choice) {
      const row = snapshot()?.markets.find(m => m.market === target.market);
      return notice((row && routeIssue(row)) || changed(target));
    }
    const { market, rule, entry, side, interval, hold, stop, target: take, onFlat } = choice;
    const visible = plans.get(rule);
    if (visible?.market === market && visible.planId === choice.planId) {
      picked = visible;
      strategy.value = rule;
      showLaunch();
    }
    notice('');
    $('title').textContent = market + ' · ' + rule;
    $('terms').textContent = [side.toUpperCase(), duration(interval) + ' bars', entry,
      'Stop ' + percent(stop), 'Target ' + percent(take), 'Exit after ' + duration(hold),
      onFlat && 'Exit on lost direction'].filter(Boolean).join(' · ');
    count.value = '1';
    days.value = '1';
    news.checked = false;
    $('news-row').hidden = choice.type !== 'perpsLiveAuto' || !newsAvailable();
    $('budget').hidden = !repeatable(choice) || !repeatAvailable();
    reviewRisk();
    $('order').hidden = false;
    $('start').textContent = choice.opening ? 'Confirm live trade' : 'Confirm and start live auto';
    amount.value = '10';
    consent.checked = false;
    agreed = null;
    validate();
    showReview();
  }

  const find = id => sessions().find(e => e.state?.id === id);
  function choose(key) {
    focus = key;
    for (const { state: s } of sessions()) if (s?.recovery) known.add(s.id);
  }

  // A market shortcut can arrive while a different session is selected.
  // Surface the existing session without acknowledging or changing any record.
  function revealSession(market) {
    const match = sessions().find(e => e.state?.market === market && !settled(e));
    if (!match) return false;
    focus = match.key;
    render();
    $('panel').scrollIntoView({ block: 'nearest' });
    return true;
  }
  function act({ type, key, name }, symbol, action, args) {
    const channel = channels.get(type);
    choose(key);
    // What stops this action while it is still pending.
    channel.target = { key, name, args: { symbol, ...(args.id && { id: args.id }) } };
    void channel.send(action, args);
  }

  for (const type of types) {
    const channel = { type };
    channel.send = liveSession({
      request: args => call({ type, ...args }),
      render(state, pending) {
        Object.assign(channel, { state, pending });
        render();
      },
    });
    channels.set(type, channel);
  }

  news.onchange = amount.oninput = units.oninput = count.onchange = days.onchange = () => {
    agreed = null;
    consent.checked = false;
    if (choice) reviewRisk();
    validate();
  };
  consent.onchange = event => {
    if (!event.isTrusted) return;
    agreed = !consent.checked ? null : recovery?.exit
      ? JSON.stringify(exitRequest(recovery.exit, units.value)) : JSON.stringify(reviewed());
    validate();
  };
  $('cancel').onclick = () => dismiss();
  dialog.oncancel = () => dismiss();
  $('start').onclick = event => {
    if (!event.isTrusted || event.detail > 1 || !dialog.open || !consent.checked || $('start').disabled) return;
    // The URL can change before the browser dispatches hashchange.
    if (location.hash !== reviewHash) return dismiss();
    if (recovery) {
      const { id, exit } = recovery, session = find(id);
      const exitOnly = exit && exitRequest(exit, units.value);
      if (!session || (exit && (!exitOnly || agreed !== JSON.stringify(exitOnly) || exit.key !== exitReview(session)?.key))) {
        return dismiss('The position or terms changed. Check Jupiter and review the exits again.');
      }
      dismiss();
      act(session, session.state.symbol, exit ? 'start' : 'clear', { id, confirmed: true, ...(exit && { exitOnly }) });
    } else {
      const args = reviewed();
      if (!args || agreed !== JSON.stringify(args) || sessionIssue(choice.market) ||
          JSON.stringify(resolve(choice)) !== JSON.stringify(choice)) return dismiss(changed(choice));
      const { type, symbol, market } = choice;
      if (market.startsWith('JLP:')) args.route = 'page';
      dismiss();
      act({ type, key: type + ':' + symbol, name: market }, symbol, 'start', args);
    }
    $('panel').scrollIntoView({ block: 'center' });
  };
  $('stop').onclick = event => {
    const session = shown();
    if (!event.isTrusted || $('stop').hidden) return;
    act(session, session.state?.symbol, 'stop', session.pending === 'start' ? channels.get(session.type).target.args : { id: session.state.id });
  };
  $('resume').onclick = event => {
    const { state: s } = shown(), exit = exitReview(shown());
    if (!event.isTrusted || event.detail > 1 || !exit || dialog.open) return;
    const { entry, side, opened, sl, tp, hold } = exit.terms;
    const sign = side === 'long' ? 1 : -1;
    const price = pct => usdPrice(entry * (1 + sign * pct / 100));
    const deadline = new Date(opened + hold * 1000).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
    recovery = { id: s.id, market: s.market, exit };
    notice('');
    $('title').textContent = 'Exits only · ' + s.market + ' · ' + s.rule;
    $('terms').textContent = [holding(s, exit).replace(side, side.toUpperCase()), 'Stop ' + price(-sl) + ' (' + sl + '%)',
      'Target ' + price(tp) + ' (' + tp + '%)', 'Original hold ' + duration(hold), 'Exit by ' + deadline].join(' · ');
    $('order').hidden = true;
    $('exit').hidden = exit.sizeBase !== undefined;
    $('exit-label').textContent = s.symbol + ' quantity';
    units.value = '';
    $('risk').textContent = 'No new entries. This can close the entire matching position immediately if an exit is due. ' +
      (s.route === 'api' ? 'Keep the monitor open for GUM API exits. ' : 'Keep both tabs open. Watch for wallet prompts. ') +
      'Exits can slip or fail.';
    $('ack').textContent = 'I verified this wallet, position and orders on Jupiter. Authorize exits only.';
    $('start').textContent = 'Confirm exits only';
    consent.checked = false;
    agreed = null;
    validate();
    showReview();
  };
  $('clear').onclick = event => {
    const s = shown().state;
    if (!event.isTrusted || !s?.recovery || !s.id || !s.market || dialog.open) return;
    recovery = { id: s.id, market: s.market };
    $('title').textContent = s.market + ' · ' + s.rule;
    $('terms').textContent = [s.message, orderNotice(s)].filter(Boolean).join(' · ');
    $('order').hidden = true;
    $('risk').textContent = 'Clearing this record cannot cancel an order, close a position or restart trading.' +
      (s.market.startsWith('1000x:') ? '' : ' ' + perpsOrders);
    $('ack').textContent = 'I checked Jupiter and resolved all positions, orders and wallet requests for this session.';
    $('start').textContent = 'Clear session record';
    consent.checked = false;
    validate();
    showReview();
  };

  // The dedicated venue tab takes focus on launch. Keep the heartbeat
  // independent of the paper view's visibility and native polling schedule.
  function poll() {
    if (!extensionConnected()) return clearInterval(timer);
    for (const c of channels.values()) {
      if (c.pending) continue;
      // One heartbeat keeps every session of this page checked.
      const own = sessionsOf(c.state).find(s => s.owner && !idle(s) && !s.recovery);
      if (own) void c.send('tick', { id: own.id });
      else void c.send('status');
    }
  }
  function connect() {
    clearInterval(timer);
    poll();
    timer = setInterval(poll, 1500);
  }
  window.addEventListener('pagehide', () => { clearInterval(timer); dismiss(); });
  window.addEventListener('pageshow', event => { if (event.persisted) connect(); });
  connect();
  return { review, dismiss, markets, picker, sessionIssue, revealSession, checking: () => states().includes(undefined), check() {
    showLaunch();
    if (dialog.open && choice && JSON.stringify(resolve(choice)) !== JSON.stringify(choice)) dismiss(changed(choice));
  } };
}
