// Dedicated live Perps tab. The worker sends a short-lived, single-document
// authorization over chrome.tabs. No page events carry commands or tokens.
(() => {
  if (window !== window.top || globalThis.__smtPerpsLive) return;
  globalThis.__smtPerpsLive = true;
  const bridge = globalThis.__smtPerpsBridge;
  const refuse = reason => ({ ok: false, reason });
  // The worker resolves the venue and verifies the catalog. Bind only to
  // that exact symbol, including for newly listed GUM contracts.
  const route = () => /^https:\/\/jup\.ag\/perps\/(long|short)\/USDC-([A-Z][A-Z0-9]{0,11})$/.exec(location.href);
  let token, symbol, wallet, reservation, stopped = false, busy = false;
  const permitId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
  let host, status, button, written, pending, owned, closing = false;
  let timer, ticking = false, verified = false;
  let reportAt = null;
  let startupBlock = '';
  const same = (a, b) => Boolean(a && b && ['coin', 'side', 'entryText', 'entry', 'size', 'collateral']
    .every(key => a[key] === b[key]));
  const owns = input => /^(?:0(?:\.0+)?)?$/.test(input.value) || (written?.input === input
    && /^(?:0|[1-9]\d{0,2})(?:\.\d{1,2})?$/.test(input.value) && Number(input.value) === written.amount);

  // Never print a raw worker error, checkpoint or wallet label on the venue page.
  const stopReasons = {
    disconnected: 'Lost contact with the extension.',
    dashboard_closed: 'The monitor or Perps dashboard closed or reloaded.',
    tab_closed: 'A live session tab closed.',
    account_unavailable: 'Could not verify the Jupiter account.',
    venue_stopped: 'The dedicated Jupiter tab stopped monitoring.',
    disabled: 'Trading permission was revoked.',
    edited: 'The wallet or order form was touched.',
    wallet_changed: 'The connected wallet changed.',
    interrupted: 'Monitoring was interrupted.',
    user: 'Stop was pressed.',
    request_unverified: 'Could not verify the trade request. No automatic retry.',
    complete: 'The session ended.',
  };

  function stop(notify, code) {
    if (stopped) return;
    stopped = true;
    clearInterval(timer);
    if (button) {
      button.disabled = true;
      const why = Object.hasOwn(stopReasons, code) ? stopReasons[code]
        : Object.hasOwn(accountHints, code) ? accountHints[code] : 'See the Perps dashboard or strategy monitor for details.';
      status.textContent = startupBlock || symbol + ' live auto stopped. ' + why + ' Check Jupiter for positions and orders.';
    }
    if (notify && token) {
      // Revocation is synchronous even if the worker or network is unavailable.
      try { chrome.runtime.sendMessage({ type: 'perpsLiveAuto', action: 'stop' }).catch(() => {}); }
      catch { /* The extension was unloaded. This tab remains stopped. */ }
    }
  }

  // The venue tab may be the only unthrottled tab. A tick asks the worker
  // to run its usual authorization and reconciliation, never a page press.
  async function heartbeat() {
    if (ticking || stopped) return;
    ticking = true;
    try {
      const reply = await chrome.runtime.sendMessage({ type: 'perpsLiveAuto', action: 'tick' });
      const session = reply?.result;
      if (reply?.ok !== true || session?.symbol !== symbol) stop(false, 'disconnected');
      else if (!['starting', 'waiting', 'opening', 'holding', 'closing'].includes(session.phase)) stop(false, session.stopCode);
    } catch {
      stop(false, 'disconnected');
    } finally {
      ticking = false;
    }
  }

  function activityButton() {
    const activity = document.createElement('button');
    activity.type = 'button';
    activity.textContent = 'Strategy activity ↗';
    activity.style.cssText = 'padding:10px;border:1px solid #ffcf79;border-radius:6px;background:transparent;color:inherit;font:inherit;cursor:pointer';
    activity.addEventListener('click', async event => {
      if (!event.isTrusted || activity.disabled) return;
      activity.disabled = true;
      try {
        const reply = await chrome.runtime.sendMessage({ type: 'perpsLiveAuto', action: 'activity' });
        if (!reply?.result?.opened) throw new Error();
        activity.textContent = 'Strategy activity ↗';
      } catch { activity.textContent = 'Retry activity ↗'; }
      finally { activity.disabled = false; }
    });
    return activity;
  }
  // Shared with the route host in this extension's isolated world.
  globalThis.__smtPerpsActivityButton = activityButton;

  function banner() {
    host = document.createElement('aside');
    host.id = 'smt-perps-live';
    host.style.cssText = 'all:initial;position:fixed;bottom:12px;left:12px;z-index:2147483647;max-width:calc(100vw - 24px)';
    const root = host.attachShadow({ mode: 'open' });
    const box = document.createElement('div');
    box.style.cssText = 'display:flex;align-items:center;gap:10px;max-width:440px;padding:10px;border:1px solid #e7a967;border-radius:10px;' +
      'font:600 14px/1.4 system-ui;color:#fff3d4;background:#412314;box-shadow:0 4px 18px #0006';
    status = document.createElement('span');
    status.setAttribute('role', 'status');
    status.textContent = symbol + ' live auto · Checking account';
    button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Stop live auto';
    button.style.cssText = 'flex:none;padding:10px;border:0;border-radius:6px;background:#fff3d4;color:#641818;font:inherit;cursor:pointer';
    button.addEventListener('click', () => stop(true, 'user'));
    const activity = activityButton();
    box.style.flexWrap = 'wrap';
    status.style.flex = '1 1 180px';
    status.style.overflowWrap = 'anywhere';
    box.append(status, button, activity);
    root.append(box);
    document.body.append(host);
  }

  // Only old, explicitly enabled runtime records may omit the generation.
  const generation = runtime => runtime && Object.hasOwn(runtime, 'stopGeneration') ? runtime.stopGeneration : 0;
  function blocked(runtime) {
    return !runtime || typeof runtime !== 'object' || Array.isArray(runtime) || runtime.killSwitch !== false
      || !Number.isSafeInteger(generation(runtime)) || generation(runtime) < 0;
  }

  // A trusted form edit gives management back to the owner. Wallet approvals
  // in a separate window never pass through this document.
  for (const name of ['input', 'change', 'pointerdown', 'keydown', 'click']) {
    window.addEventListener(name, event => {
      if (token && !stopped && event.isTrusted && event.target !== host && bridge.liveEdit(document, event.target)) stop(true, 'edited');
    }, true);
  }
  window.addEventListener('pagehide', () => { if (token) stop(true); });
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local' || !token || stopped) return;
    if (changes.limits && changes.limits.newValue?.killSwitch !== false) stop(true, 'disabled');
    if (!changes.runtime) return;
    const { oldValue, newValue } = changes.runtime;
    if (blocked(newValue) || generation(oldValue) !== generation(newValue)) stop(true, 'disabled');
  });

  const accountHints = {
    wallet_disconnected: 'Use Connect Wallet at the top of this Jupiter tab.',
    wallet_changed: 'The verified wallet control changed.',
    wallet_unverified: 'Cannot read the wallet button at the top of this Jupiter tab.',
    wallet_ambiguous: 'Multiple wallet controls are visible. Check the account in this tab.',
    existing_positions_and_orders: 'This coin has a position and the account has open orders.',
    existing_positions: 'This coin already has an open position.',
    positions_unverified: 'Jupiter has not shown a complete Positions table.',
    compact_layout: 'Jupiter hides the table in narrow views. Undock DevTools or widen this tab to 1440 pixels.',
    account_read_failed: 'Jupiter could not load positions or orders. Check the selected Perps account.',
    other_position: 'Multiple positions are listed for this coin.',
    open_orders: 'Open orders exist.',
    orders_unverified: 'Waiting for the open order count.',
    collateral_unavailable: 'Check available USDC.',
    amount_not_empty: 'The amount changed outside live auto.',
    dialog_open: 'A Jupiter dialog is open.',
    mode_not_market: 'The order form is not in Market mode.',
    side_mismatch: 'The order side does not match the tab.',
    submit_unavailable: 'Jupiter did not show a verified 10× quote and enabled trade button.',
    side_disabled: 'Jupiter disabled the selected side.',
    extra_options: 'Extra order options are selected.',
    invalid_form: 'The amount or leverage controls are unavailable.',
    order_form_not_found: 'The order form is unavailable.',
    page_changed: 'The dedicated Jupiter page changed.',
  };

  function accountIssue(reason, view) {
    // Keep this veto through the worker stop and any simultaneous heartbeat.
    // The counts are local to this document. Only the reason code leaves it.
    if (!wallet && view && ['existing_positions_and_orders', 'existing_positions', 'open_orders'].includes(reason)) {
      const count = (n, noun) => n ? n + ' ' + noun + (n === 1 ? '' : 's') : noun + 's';
      const items = [];
      if (reason !== 'open_orders') items.push(count(view.positions, symbol + ' position'));
      if (reason !== 'existing_positions') items.push(count(view.orders, 'open order'));
      startupBlock = symbol + ' live auto did not start. Jupiter showed ' + items.join(' and ') +
        '. No order was submitted.';
      status.textContent = startupBlock;
      return refuse(reason);
    }
    const message = Object.hasOwn(accountHints, reason) ? accountHints[reason] : 'Cannot verify the order form.';
    status.textContent = symbol + ' live auto · ' + message + ' Trading paused. Check open positions.';
    return refuse(reason);
  }

  async function read(message, valid) {
    const recovering = !verified;
    reportAt = null;
    verified = false;
    const view = await reservation.read(symbol, valid, !wallet);
    if (!valid()) return refuse('page_changed');
    if (view.reason) {
      // Below Jupiter's desktop breakpoint the same account uses cards,
      // hides order headings and can replace the whole form with "Trade".
      const width = window.innerWidth;
      const hiddenRows = view.reason === 'positions_unverified' &&
        ![...document.querySelectorAll('.perps-position-table-row')].some(row => row.checkVisibility?.({ visibilityProperty: true }));
      if (width > 0 && width < 1440 && (hiddenRows || ['orders_unverified', 'order_form_not_found'].includes(view.reason))) {
        return { ...accountIssue('compact_layout'), width };
      }
      return accountIssue(view.reason, view);
    }
    if (wallet && view.wallet !== wallet) {
      stop(true, 'wallet_changed');
      return refuse('wallet_changed');
    }
    const { parts, position } = view;
    if (route()?.[1] !== parts.side) return accountIssue('side_mismatch');
    if (!owns(parts.input)) return accountIssue('amount_not_empty');
    wallet = view.wallet;
    verified = true;
    if (pending && position && position.side === pending) {
      owned = position;
      pending = null;
    }
    if (closing && !position) {
      owned = null;
      closing = false;
    }
    if (Number.isSafeInteger(message.readAt) && message.readAt > 0) reportAt = message.readAt;
    if (recovering) status.textContent = symbol + ' live auto · Account verified. Checking strategy…';
    return { ok: true, wallet, position, balance: parts.balance, side: parts.side };
  }

  async function receive(message) {
    const { action, expires } = message;
    if (action === 'stop' && token && message.token === token && message.symbol === symbol) {
      stop(false, message.stopCode);
      return { ok: true, stopped: true };
    }
    const fresh = () => Number.isSafeInteger(expires) && Date.now() < expires && expires <= Date.now() + 15000;
    if (!bridge || stopped || startupBlock || !fresh()) return refuse('session_unavailable');
    if (action === 'bind') {
      if (token || typeof message.token !== 'string' || !/^[A-Za-z0-9_-]{16,160}$/.test(message.token)
          || !route() || message.symbol !== route()[2] || !document.body) return refuse('bind_refused');
      if (document.visibilityState !== 'visible' || !document.hasFocus()) return refuse('focus_required');
      reservation = bridge.reserveLive(document);
      if (!reservation) return refuse('page_busy');
      token = message.token;
      symbol = message.symbol;
      banner();
      timer = setInterval(heartbeat, 5000);
      return { ok: true, bound: true };
    }
    if (!token || message.token !== token || message.symbol !== symbol) return refuse('session_unavailable');
    const valid = side => {
      const current = route();
      return !stopped && chrome.runtime.id && message.token === token && message.symbol === symbol &&
        fresh() && current?.[2] === symbol && (!side || current[1] === side)
        && host.isConnected && button.isConnected && !button.disabled;
    };
    if (!valid()) return refuse('page_changed');
    if (busy) return refuse('page_busy');
    if (action === 'read') {
      busy = true;
      try { return await read(message, valid); }
      finally { busy = false; }
    }
    // Display only. Each successful read accepts one result, and starting
    // another read invalidates it even if the next check finds a dialog.
    if (action === 'report') {
      if (reportAt === null || message.readAt !== reportAt) return refuse('stale_report');
      reportAt = null;
      const label = message.label;
      const safe = typeof label === 'string' && label && label.length <= 160 && !label.includes(token)
        && !/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/i.test(label);
      status.textContent = symbol + ' live auto · ' + (safe ? label : 'Check the strategy monitor for details.');
      return { ok: true };
    }
    if (!verified || !wallet || message.wallet !== wallet) return refuse('wallet_unverified');
    if (typeof message.permit !== 'string' || !permitId.test(message.permit) ||
        !Number.isSafeInteger(message.generation) || message.generation < 0) return refuse('invalid_request');

    const runtimeReady = async () => {
      const stored = await chrome.storage.local.get(['runtime', 'limits']);
      if (blocked(stored?.runtime) || generation(stored.runtime) !== message.generation || stored.limits?.killSwitch !== false) stop(true, 'disabled');
      return valid();
    };
    // A fresh worker decision is required at each actual press. A reply
    // grants one stage only. The action also re-reads the form after the wait.
    const permit = async stage => {
      if (!valid() || !await runtimeReady()) return false;
      const reply = await chrome.runtime.sendMessage({ type: 'perpsLiveAuto', action: 'permit', id: message.permit, stage });
      return reply?.ok === true && reply.result?.permitted === true && valid() && await runtimeReady();
    };
    // A successful press is only an intent. Wait for the worker's next
    // reconciliation and never issue a second press while an outcome is unknown.
    busy = true;
    try {
      let result;
      if (action === 'open') {
        if (pending || owned || closing) return refuse('position_pending');
        if (!await runtimeReady()) return refuse('session_stopped');
        result = await reservation.open(message, {
          valid, permit, owns, wrote: (input, amount) => { written = { input, amount }; },
        });
        if (result.clicked) pending = message.side;
      } else if (action === 'close') {
        if (closing || !same(owned, message.position)) return refuse('position_mismatch');
        const initial = await reservation.read(symbol, valid);
        const check = confirming => {
          const view = reservation.check(symbol, initial, confirming);
          return view && valid(view.parts.side) && view.wallet === wallet && same(view.position, owned) && owns(view.parts.input)
            && (confirming || view.position.close.state === 'ready');
        };
        if (!check(false)) return refuse('page_changed');
        closing = true;
        if (!await permit('quick') || !check(false)) {
          stop(false, 'request_unverified');
          return refuse('session_stopped');
        }
        result = await reservation.close(owned, async () => check(true) && await permit('confirm') && check(true));
      } else return refuse('invalid_request');
      if (result.clicked) {
        verified = false;
        return { ok: true, clicked: true };
      }
      stop(false, Object.hasOwn(accountHints, result.reason) ? result.reason : 'request_unverified');
      return refuse(result.reason || 'press_unverified');
    } finally {
      busy = false;
    }
  }

  chrome.runtime.onMessage.addListener((message, sender, respond) => {
    if (message?.type !== 'perpsLiveSession' || sender?.id !== chrome.runtime.id || sender.tab) return undefined;
    receive(message).then(respond, () => {
      stop(false, 'interrupted');
      respond(refuse('page_unverified'));
    });
    return true;
  });
})();
