/** Live authorization is separate from paper accounts and the manual draft.
 * Nothing in this page stores consent or resumes a previous session. */
import { call, el, usd } from '../ui/ui-kit.js';
import { RULE_BY_ID } from './portfolio-signals.js';

const phases = {
  off: 'Off', starting: 'Starting', waiting: 'Waiting for a signal', opening: 'Opening',
  holding: 'Position open', closing: 'Closing', blocked: 'Check Jupiter', stopped: 'Stopped',
};
const canStart = state => !state?.recovery && ['off', 'stopped'].includes(state?.phase);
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
  let revision = 0, pending = '', reading = '', state;
  async function send(action, args = {}) {
    const tick = action === 'tick';
    const write = !tick && action !== 'status';
    // A status poll slower than the timer must still get to render. A heartbeat
    // can replace a passive read, while a control action always takes priority.
    if (!write && reading && (!tick || reading === 'tick')) return;
    if (pending && !(pending === 'start' && action === 'stop')) return;
    if (action === 'start') {
      if (args.exitOnly !== undefined) {
        if (!state?.recovery || state.phase !== 'blocked' || !state.exitReview || !state.id ||
            state.id !== args.id || !args.exitOnly || args.confirmed !== true) return;
      } else if (!canStart(state)) return;
    }
    if (action === 'clear' && (!state?.recovery || !state.id || state.id !== args.id)) return;
    const current = ++revision;
    reading = write ? '' : action;
    if (write) {
      pending = action;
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
  const check = field('check'), start = field('start'), stop = field('stop');
  const resolved = field('resolved'), clear = field('clear');
  let selection, review, consent, available = false, recoveryId;
  function update(id, text) {
    const target = field(id);
    if (target.textContent !== text) target.textContent = text;
  }
  function buttons() {
    top.disabled = profile.disabled = !available || !selection;
    hype.disabled = !available;
    for (const button of document.querySelectorAll('.row-live')) button.disabled = !available;
    field('selection').hidden = !available;
  }
  function render(state, pending) {
    const recovery = state?.recovery === true;
    const idle = canStart(state);
    available = idle && !pending;
    buttons();
    if (!available && dialog.open) dialog.close();
    const busy = pending === 'start' || pending === 'stop';
    const active = busy || !idle && !recovery;
    const wasActive = field('state').classList.contains('active');
    field('state').classList.toggle('active', active);
    const phase = pending === 'start' ? 'starting' : pending === 'stop' ? 'stopping' : state?.phase ?? 'unknown';
    field('phase').dataset.phase = phase;
    update('phase', 'Live auto · ' + (busy ? pending === 'start' ? 'Starting…' : 'Stopping…'
      : phases[phase] ?? 'Status unknown'));
    const running = state?.symbol && state.rule ? describe(state) : '';
    const budget = state?.collateral && state.entries ? ' · ' + state.collateral + ' USDC each · ' + entryCounts(state) : '';
    update('current', pending === 'start' ? '' : running + budget);
    update('window', busy ? '' : entryWindow(state, Date.now()));
    const elsewhere = state?.owner === false || (state?.market && recovery);
    const where = state?.market ? 'the strategy monitor' : 'the original Perps tab';
    update('message', busy ? '' : !state
      ? 'Cannot confirm live status. Check Jupiter before taking further action.'
      : [elsewhere && 'Manage this session in ' + where + '.',
        state.message || (idle && 'Starting live auto opens a review before you authorize trades.'),
        orderNotice(state)].filter(Boolean).join(' '));
    stop.hidden = !active || elsewhere;
    stop.disabled = !active || elsewhere || pending === 'stop';
    const nextId = recovery && !pending && !elsewhere ? state.id : null;
    if (nextId !== recoveryId) resolved.checked = false;
    recoveryId = nextId;
    field('recovery').hidden = !recovery || elsewhere;
    resolved.disabled = !recoveryId;
    clear.disabled = !recoveryId || !resolved.checked;
    if (wasActive && !active) field('state').scrollIntoView({ block: 'nearest' });
  }
  const send = liveSession({ request: args => call({ type: 'perpsLiveAuto', ...args }), render });

  function edit() {
    const plan = liveLimits(amount.value, entries.value);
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
    if (!available || !selection || dialog.open) return;
    review = selection;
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
    if (!row || !available) return;
    showProfile(row, { focus: false, marketOnly: true });
    open();
  };
  field('cancel').onclick = () => dialog.close();
  amount.oninput = entries.oninput = edit;
  check.onchange = event => {
    const plan = liveLimits(amount.value, entries.value);
    consent = event.isTrusted && check.checked && !plan.error ? plan : null;
    start.disabled = !consent;
  };
  start.onclick = event => {
    if (!event.isTrusted || !available || !dialog.open || !check.checked || start.disabled || !consent) return;
    if (selection !== review || amount.value !== consent.collateral || entries.value !== String(consent.entries))
      return edit();
    const { symbol, rule } = review;
    const { collateral, entries: count } = consent;
    dialog.close();
    void send('start', { symbol, rule, collateral, entries: count, confirmed: true });
  };
  stop.onclick = () => { if (!stop.disabled) void send('stop'); };
  resolved.onchange = event => {
    if (!event.isTrusted) resolved.checked = false;
    clear.disabled = !recoveryId || !resolved.checked;
  };
  clear.onclick = event => {
    if (event.isTrusted && !clear.disabled && resolved.checked && recoveryId)
      void send('clear', { id: recoveryId, confirmed: true });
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
        class: 'real row-live', type: 'button', text: 'Start live trade', disabled: !available,
        'aria-label': 'Start live trade for ' + describe(row), 'aria-haspopup': 'dialog',
        title: 'Review real 10× orders and automatic exits for ' + describe(row),
        onclick(event) {
          event.stopPropagation();
          if (!event.isTrusted || event.detail > 1 || !available || dialog.open) return;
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
      if (selection === row && available && !document.hidden) open();
    },
    select(row) {
      if (dialog.open) dialog.close();
      selection = row;
      update('selection', row ? 'Change profile · ' + describe(row) : 'Choose a profile');
      top.textContent = profile.textContent = row ? 'Start live trade · ' + row.symbol : 'Start live trade';
      top.title = profile.title = row ? 'Review real trades for ' + describe(row) : 'Choose a profile first';
      buttons();
    },
  };
}
