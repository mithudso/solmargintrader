/** Live authorization is separate from paper accounts and the manual draft.
 * Nothing in this page stores consent or resumes a previous session. */
import { newsAvailable } from './position-news.js';
import { call, el, usd } from '../ui/ui-kit.js';
import { RULE_BY_ID } from './portfolio-signals.js';
import { MARKETS } from './model.js';

const phases = {
  off: 'Off', starting: 'Starting', waiting: 'Waiting for a signal', opening: 'Opening',
  holding: 'Position open', closing: 'Closing', blocked: 'Check Jupiter', stopped: 'Stopped',
};
const REVIEW = 'Review real 10× orders and automatic exits', MONITOR = 'the strategy monitor';
const canStart = state => !state?.recovery && ['off', 'stopped'].includes(state?.phase);

// Perps answers with one session per coin. Classic answers with its only one.
export const sessionsOf = state => state?.sessions ?? (state ? [state] : []);

// A session occupies its own coin. A record that names none could be any coin.
const occupying = (state, symbol) => sessionsOf(state).find(s => !canStart(s) && (!s.symbol || s.symbol === symbol));
export function coinFree(state, symbol) {
  if (!state?.sessions) return canStart(state);
  return Boolean(symbol) && !occupying(state, symbol);
}

/** One button per session on a page that has several. A status poll replaces
 * them only when their text changes, and then keeps the keyboard focus. */
export function sessionButtons(box, items, choose) {
  const key = JSON.stringify(items);
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.hidden = items.length < 2;
  const focused = document.activeElement?.dataset?.session;
  const buttons = box.hidden ? [] : items.map(({ id, text, current }) => {
    const button = document.createElement('button');
    Object.assign(button, { type: 'button', textContent: text, ariaPressed: String(current), onclick: () => choose(id) });
    button.dataset.session = id;
    return button;
  });
  box.replaceChildren(...buttons);
  if (focused) buttons.find(b => b.dataset.session === focused)?.focus();
}
const describe = row => row.market ? row.market + ' · ' + row.rule + ' · Strategy monitor'
  : row.symbol + ' · ' + (RULE_BY_ID.get(row.rule)?.name ?? 'Unknown strategy');

// An ambiguous request consumes a slot even when no matching position is
// observed. Older checkpoints don't carry a count of confirmed positions.
export function entryCounts(state) {
  const { used, entries, confirmedEntries } = state;
  if (!Number.isInteger(used) || !Number.isInteger(entries)) return '';
  const confirmed = Number.isInteger(confirmedEntries)
    ? confirmedEntries + (confirmedEntries === 1 ? ' confirmed entry' : ' confirmed entries')
    : 'Confirmation count unavailable';
  return used + '/' + entries + ' entry attempts · ' + confirmed;
}

export function orderNotice(state) {
  return [state?.diagnostic !== state?.message && state?.diagnostic,
    state?.logWarning && 'Order log may be incomplete. Check Jupiter.'].filter(Boolean).join(' ');
}

// Only the worker decides whether an entry is allowed. Missing clocks and
// blocked or ended sessions must never imply that monitoring is still active.
export function entryWindow(state, now) {
  if (!['starting', 'waiting', 'opening', 'holding', 'closing'].includes(state?.phase)) return '';
  if (state.exitsOnly && state.entries > 1) return 'Exits only · No further entries';
  const { entryDeadline, entries, used } = state;
  if (Number.isInteger(entries) && entries > 0 && Number.isInteger(used) && used >= entries)
    return 'Entry limit reached · No further entries';
  if (!Number.isSafeInteger(entryDeadline) || entryDeadline <= 0 || entryDeadline > 8.64e15) return '';
  if (now >= entryDeadline) return 'Entry cutoff passed · No further entries';
  return 'Entry cutoff ' + new Date(entryDeadline).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
}

export function reviewTerms(row, plan) {
  if (!row || plan.error) return '';
  return describe(row) + ' · ' + plan.entries + (plan.entries === 1 ? ' entry' : ' entries') +
    ' × ' + plan.collateral + ' USDC · ' + plan.total + ' USDC maximum collateral';
}

export function liveLimits(collateral, entries) {
  if (typeof collateral !== 'string' || !/^(?:0|[1-9]\d{0,2})(?:\.\d{1,2})?$/.test(collateral) ||
      Number(collateral) <= 0 || Number(collateral) > 100)
    return { error: 'Enter 0.01–100 USDC per entry, with at most two decimal places.' };
  if (typeof entries !== 'string' || !/^(?:[1-9]|10)$/.test(entries))
    return { error: 'Choose a whole number from 1 to 10.' };
  const cents = Math.round(Number(collateral) * 100);
  const total = cents * Number(entries);
  if (total > 10000) return { error: 'Combined collateral exceeds 100 USDC. Lower the amount or entry count.' };
  return { collateral, entries: Number(entries), total: (total / 100).toFixed(2), exposure: (cents / 10).toFixed(2) };
}

// Stop must always preempt a slow start or tick. An older response cannot
// unlock the page or replace the newer state after a control action.
export function liveSession({ request, render }) {
  let revision = 0, pending = '', reading = '', target, state;
  async function send(action, args = {}) {
    const tick = action === 'tick';
    const write = !tick && action !== 'status';
    // A status poll slower than the timer must still get to render. A heartbeat
    // can replace a passive read, while a control action always takes priority.
    if (!write && reading && (!tick || reading === 'tick')) return;
    const named = args.id ?? args.symbol;
    if (pending && !(action === 'stop' && (pending !== 'stop' || named !== target))) return;
    const saved = args.id && sessionsOf(state).find(s => s.id === args.id && s.recovery);
    if (action === 'start') {
      if (args.exitOnly !== undefined) {
        if (saved?.phase !== 'blocked' || !saved.exitReview || !args.exitOnly || args.confirmed !== true) return;
      } else if (!coinFree(state, args.symbol)) return;
    }
    if (action === 'clear' && !saved) return;
    const current = ++revision;
    reading = write ? '' : action;
    if (write) {
      pending = action;
      target = named;
      render(state, pending);
    }
    try {
      const result = await request({ ...args, action });
      if (current === revision) state = Object.hasOwn(phases, result?.phase) ? result : null;
    } catch {
      // Requests may have reached Jupiter. Do not guess about a failed reply.
      if (current === revision) state = null;
    } finally {
      if (current === revision) {
        reading = '';
        pending = '';
        render(state, pending);
      }
    }
  }
  return send;
}

// Activity links identify one immutable dashboard row. Ignore neither a
// duplicate rule nor extra terms supplied by a stale or modified link.
export function linkedProfile(rows, hash) {
  const params = new URLSearchParams(hash.slice(1));
  if (params.size !== 2 || !params.has('review') || !params.has('rule')) return null;
  const matches = rows.filter(r => r.symbol === params.get('review') && r.rule === params.get('rule'));
  return matches.length === 1 ? matches[0] : null;
}

export function mountLiveControls({ rows, showProfile }) {
  const field = id => document.getElementById('live-' + id);
  const top = field('top'), profile = field('profile'), hype = document.getElementById('hype-live');
  const dialog = field('dialog'), amount = field('collateral'), entries = field('entries');
  const page = field('page'), news = field('news');
  const route = () => MARKETS[review.symbol]?.venue === 'GUM' && !page.checked ? 'api' : 'page';
  const check = field('check'), start = field('start'), stop = field('stop');
  const resolved = field('resolved'), clear = field('clear');
  let selection, review, consent, recoveryId, state, pending = 'status', focus, acting;
  // The records that had a button here when the owner last chose a session.
  const known = new Set();
  const free = symbol => !pending && coinFree(state, symbol);
  // The panel follows the session started or chosen here. Otherwise it shows
  // the first one that the worker lists and stays there. A status poll must not
  // put the Stop button of another session under the pointer.
  const current = () => sessionsOf(state).find(s => String(s.symbol) === focus) ??
    (pending === 'start' ? { symbol: focus, phase: 'starting' } : state);
  function update(id, text) {
    const target = field(id);
    if (target.textContent !== text) target.textContent = text;
  }
  // Why a coin is closed. The panel may be showing another session.
  function closed(symbol) {
    const s = occupying(state, symbol);
    if (!s) return '';
    if (!s.recovery) return symbol + ' already has a live session. See Live auto.';
    return (s.symbol ? symbol + ' has an interrupted session.' : 'A session record cannot be read.') +
      ' Review it in ' + (s.market ? MONITOR : 'Live auto') + ' before a new trade.';
  }
  function gate(button, symbol, title) {
    button.disabled = !free(symbol);
    button.title = closed(symbol) || title;
  }
  function buttons() {
    const symbol = selection?.symbol;
    for (const button of [top, profile])
      gate(button, symbol, selection ? 'Review real trades for ' + describe(selection) : 'Choose a profile first');
    for (const button of [hype, ...document.querySelectorAll('.row-live')]) gate(button, button.dataset.symbol, REVIEW);
    field('selection').hidden = selection ? !free(symbol) : !state || Boolean(pending);
    update('reason', selection && occupying(state, symbol)?.symbol !== current()?.symbol ? closed(symbol) : '');
  }
  function show() {
    const all = sessionsOf(state), broken = all.find(x => x.recovery && !known.has(x.id));
    // The result of a session must not hide one that has lost its exits since.
    if (broken && canStart(current())) focus = String(broken.symbol);
    const s = current(), recovery = s?.recovery === true, idle = canStart(s);
    if (s && !idle) focus = String(s.symbol);
    buttons();
    if (dialog.open && !free(review.symbol)) dialog.close();
    const busy = acting === focus && ['start', 'stop'].includes(pending) ? pending : '';
    const running = Boolean(busy) || !idle && !recovery;
    const active = running || all.some(x => !canStart(x) && !x.recovery);
    const wasActive = field('state').classList.contains('active');
    field('state').classList.toggle('active', active);
    const phase = busy === 'start' ? 'starting' : busy === 'stop' ? 'stopping' : s?.phase ?? 'unknown';
    field('phase').dataset.phase = phase;
    update('phase', 'Live auto · ' + (busy === 'start' ? 'Starting…' : busy === 'stop' ? 'Stopping…'
      : phases[phase] ?? 'Status unknown'));
    const name = s?.symbol && s.rule ? describe(s) : '';
    const budget = s?.collateral && s.entries ? ' · ' + s.collateral + ' USDC each · ' + entryCounts(s) : '';
    update('current', busy === 'start' ? '' : name + budget);
    update('window', busy ? '' : entryWindow(s, Date.now()));
    const elsewhere = s?.owner === false || (s?.market && recovery);
    const where = s?.market ? MONITOR : 'the original Perps tab';
    update('message', busy ? '' : !s
      ? 'Cannot confirm live status. Check Jupiter before taking further action.'
      : [elsewhere && 'Manage this session in ' + where + '.',
        s.message || (idle && 'Starting live auto opens a review before you authorize trades.'), s.newsStatus,
        recovery && all.every(x => x.symbol) && 'Other coins can still trade.', orderNotice(s)].filter(Boolean).join(' '));
    stop.hidden = !running || elsewhere;
    stop.disabled = !running || elsewhere || busy === 'stop';
    const nextId = recovery && !pending && !elsewhere ? s.id : null;
    if (nextId !== recoveryId) resolved.checked = false;
    recoveryId = nextId;
    field('recovery').hidden = !recovery || elsewhere;
    resolved.disabled = !recoveryId;
    clear.disabled = !recoveryId || !resolved.checked;
    const others = all.filter(x => x.symbol !== s?.symbol && !canStart(x));
    sessionButtons(field('sessions'), [s, ...others].filter(Boolean).map(x => ({ id: String(x.symbol), current: x === s,
      text: (x.market ?? x.symbol ?? 'Unknown record') + ' · ' + phases[x === s && busy === 'start' ? 'starting' : x.phase] }))
      .sort((a, b) => a.id < b.id ? -1 : 1), symbol => { choose(symbol); show(); });
    // Without a status there is no name to send. That stops every session here.
    update('stop', s ? 'Stop live auto' + (others.length ? ' · ' + s.symbol : '') : 'Stop all live auto');
    if (wasActive && !active) field('state').scrollIntoView({ block: 'nearest' });
  }
  function render(next, action) {
    state = next;
    pending = action;
    show();
  }
  function choose(coin) {
    focus = coin;
    for (const x of sessionsOf(state)) if (x.recovery) known.add(x.id);
  }
  function act(coin, action, args) {
    choose(coin);
    acting = coin;
    void send(action, args);
  }
  const send = liveSession({ request: args => call({ type: 'perpsLiveAuto', ...args }), render });

  function edit() {
    const plan = liveLimits(amount.value, entries.value);
    field('method').textContent = route() === 'api'
      ? 'GUM API · Isolated USDC · Local signing · Fill or kill with 0.5% maximum slippage from the best quote. Lot rounding can reduce exposure.'
      : (field('route').hidden ? 'JLP has no supported order API. ' : '') +
        'This review authorizes Jupiter website and wallet execution. Verify the connected account and keep both tabs open.';
    field('total').textContent = plan.error || plan.total + ' USDC total collateral limit · ' +
      plan.exposure + ' USDC target exposure per entry at 10×';
    field('total').classList.toggle('invalid', Boolean(plan.error && amount.value));
    field('terms').textContent = reviewTerms(review, plan);
    consent = null;
    check.checked = false;
    check.disabled = Boolean(plan.error);
    start.disabled = true;
  }
  function open() {
    if (!selection || !free(selection.symbol) || dialog.open) return;
    review = selection;
    field('route').hidden = MARKETS[review.symbol]?.venue !== 'GUM';
    page.checked = news.checked = false;
    field('news-row').hidden = !newsAvailable();
    field('title').textContent = describe(review);
    field('record').textContent = '#' + review.rank + (review.eligible
      ? ' passed historical validation. Future results can differ.'
      : ' failed historical validation. This profile did not qualify for the paper Auto portfolio.');
    field('record').className = review.eligible ? '' : 'warning';
    // Keep each sign with its value as the review wraps on small screens.
    const money = n => usd(n, { sign: true }).replace(/^([+−])/, '$1\u2060');
    field('results').textContent = 'Later replay at $250 exposure · ' + review.test.trades +
      ' closes · Net ' + money(review.test.net) + ' · Stress net ' + money(review.stress.net) +
      ' · Max drawdown ' + usd(review.test.dd) + '.';
    field('rule').textContent = RULE_BY_ID.get(review.rule).description;
    start.textContent = 'Confirm live trade · ' + review.symbol;
    amount.value = '';
    entries.value = '1';
    edit();
    dialog.showModal();
  }
  top.onclick = profile.onclick = open;
  hype.onclick = () => {
    const rule = document.getElementById('hype-rule').value;
    const row = rows.find(r => r.symbol === 'HYPE' && r.rule === rule);
    if (!row || !free('HYPE')) return;
    showProfile(row, { focus: false, marketOnly: true });
    open();
  };
  field('cancel').onclick = () => dialog.close();
  amount.oninput = entries.oninput = edit;
  page.onchange = news.onchange = edit;
  check.onchange = event => {
    const plan = liveLimits(amount.value, entries.value);
    consent = event.isTrusted && check.checked && !plan.error ? { ...plan, route: route(), news: news.checked } : null;
    start.disabled = !consent;
  };
  start.onclick = event => {
    if (!event.isTrusted || !dialog.open || !free(review.symbol) || !check.checked || start.disabled || !consent) return;
    if (selection !== review || amount.value !== consent.collateral || entries.value !== String(consent.entries) || route() !== consent.route ||
        news.checked !== consent.news || (consent.news && !newsAvailable()))
      return edit();
    const { symbol, rule } = review;
    const { collateral, entries: count } = consent;
    dialog.close();
    act(symbol, 'start', { symbol, rule, collateral, entries: count, confirmed: true, route: consent.route,
      ...(consent.news && { newsExits: true }) });
  };
  stop.onclick = () => {
    if (stop.disabled) return;
    const s = current();
    if (!s) act(focus, 'stop');
    else act(s.symbol, 'stop', pending === 'start' ? { symbol: s.symbol } : { id: s.id });
  };
  resolved.onchange = event => {
    if (!event.isTrusted) resolved.checked = false;
    clear.disabled = !recoveryId || !resolved.checked;
  };
  clear.onclick = event => {
    if (event.isTrusted && !clear.disabled && resolved.checked && recoveryId)
      act(String(current().symbol), 'clear', { id: recoveryId, confirmed: true });
  };
  const ready = send('tick');
  setInterval(() => void send('tick'), 5000);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && dialog.open) edit();
    void send('status');
  });
  return {
    rowButton(item, select) {
      const row = rows.find(r => r.symbol === item.symbol && r.rule === item.rule);
      if (!row) return null;
      return el('button', {
        class: 'real row-live', type: 'button', text: 'Start live trade', disabled: !free(row.symbol), dataset: { symbol: row.symbol },
        'aria-label': 'Start live trade for ' + describe(row), 'aria-haspopup': 'dialog',
        title: closed(row.symbol) || REVIEW,
        onclick(event) {
          event.stopPropagation();
          if (!event.isTrusted || event.detail > 1 || !free(row.symbol) || dialog.open) return;
          if (select) select();
          else showProfile(row, { focus: false, marketOnly: true });
          if (selection === row) open();
        },
      });
    },
    async reviewLink(row) {
      // Consume this once, after the first status read. No queued start when
      // another owner later stops, or after a different profile is selected.
      await ready;
      if (selection === row && !document.hidden) open();
    },
    select(row) {
      if (dialog.open) dialog.close();
      selection = row;
      update('selection', row ? 'Change profile · ' + describe(row) : 'Choose a profile');
      top.textContent = profile.textContent = row ? 'Start live trade · ' + row.symbol : 'Start live trade';
      buttons();
    },
  };
}
