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
  let token, symbol, wallet, reservation, exitOnly, stopped = false, busy = false;
  const permitId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
  let host, status, button, written, pending, owned, closing = false;
  let timer, ticking = false, verified = false;
  let reportAt = null;
  let startupBlock = '';
  // Collateral is not identity. Funding changes it while the trade stays the same.
  const same = (a, b) => Boolean(a?.sizeBase && b && ['coin', 'side', 'entryText', 'entry', 'sizeBase']
    .every(key => a[key] === b[key]) && typeof b.size === 'string' && b.size.endsWith(' ' + b.coin));
  const validExit = row => row && ['long', 'short'].includes(row.side) && Number.isFinite(row.entry) && row.entry > 0 &&
    typeof row.sizeBase === 'string' && /^(?:0|[1-9]\d*)(?:\.\d*[1-9])?$/.test(row.sizeBase) &&
    Number.isFinite(Number(row.sizeBase)) && Number(row.sizeBase) > 0;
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
    confirmation_timeout: 'Confirmation timed out. Check Strategy activity for the last order and wallet messages. No retry.',
    request_unconfirmed: 'Order response unknown. Check Strategy activity. No retry.',
    complete: 'The session ended.',
  };

  // A page notice is a hint, never proof of a signature, rejection or fill.
  // Match only notice surfaces in this tab. No text, identifiers or DOM nodes
  // are sent or persisted. Wallet popups in other windows are inaccessible.
  const dialogs = '[role="dialog"], [role="alertdialog"], dialog[open]';
  const notices = dialogs + ', [role="alert"], [role="status"], [data-sonner-toast], [data-toast], .Toastify__toast';
  function noticeCode(node) {
    if (!node.isConnected || node.closest('[aria-hidden="true"], [id^="smt-"]')
        || !node.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return;
    const text = (node.innerText ?? '').slice(0, 512).replace(/\s+/g, ' ').trim();
    // Jupiter varies the case of the surrounding words. Only an uppercase
    // ticker names a market. For a USDC pair compare the non-quote asset.
    const named = [
      /\b([a-z][a-z0-9]{0,11})(?:[-/]USDC)? (?:long|short|position|order)\b/i.exec(text),
      /\b(?:long|short|buy|sell|on) (?:[\d.]+ )?(?:USDC[-/])?([a-z][a-z0-9]{0,11})\b/i.exec(text),
    ];
    if (named.some(m => m && /^[A-Z][A-Z0-9]{0,11}$/.test(m[1]) && m[1] !== symbol)) return;
    const trade = /\b(?:order|position|transaction|trade|margin|collateral)\b/i.test(text);
    if (/\b(?:user|wallet) (?:has )?(?:rejected|denied|cancelled|canceled|declined) (?:the )?(?:transaction|request|signature|signing)\b/i.test(text)
        || /\b(?:request|signature|transaction) (?:was )?(?:rejected|cancelled|canceled|denied) by (?:the )?(?:user|wallet)\b/i.test(text)) return 'wallet_rejected';
    if (/\b(?:insufficient|not enough) (?:funds|collateral|balance|margin|USDC|SOL)\b/i.test(text)) return 'insufficient_funds';
    if (/\b(?:simulation failed|failed to simulate|simulation error)\b/i.test(text)) return 'simulation_failed';
    if (/\bslippage (?:tolerance (?:exceeded|too low)|exceeded|too high|limit exceeded)\b/i.test(text)) return 'slippage';
    if (trade && /\b(?:network error|network request failed|failed to fetch|connection lost|gateway timeout)\b/i.test(text)) return 'network_error';
    if (/\b(?:order|trade) (?:was )?(?:rejected|failed|declined|cancelled|canceled)\b/i.test(text)
        || /\bfailed to (?:place|submit|execute|open|close) (?:the )?(?:order|trade|position)\b/i.test(text)) return 'order_rejected';
    if (/\btransaction (?:has |was )?(?:failed|error|cancelled|canceled|rejected)\b/i.test(text)
        || /\bfailed to (?:send|submit|confirm) (?:the )?transaction\b/i.test(text)) return 'transaction_failed';
    if (/\b(?:waiting for (?:your )?wallet|wallet approval required|(?:approve|confirm|sign)\b.{0,48}\bin (?:your )?wallet)\b/i.test(text)
        || /\bcheck (?:your )?wallet\b.{0,40}\b(?:sign|approve|confirm)\b/i.test(text)) return 'wallet_prompt';
    if (/\b(?:(?:transaction|order|trade) (?:was )?(?:confirmed|successful|filled|executed)|position (?:opened|closed))\b/i.test(text)) return 'success_reported';
    if (/\b(?:transaction|order|trade) (?:was )?(?:submitted|sent|placed|received)\b/i.test(text)) return 'submission_reported';
    if (trade && /\b(?:pending|processing|confirming|awaiting confirmation)\b/i.test(text)) return 'pending_reported';
    if (node.matches(dialogs)) return trade && /\b(?:confirm|review|close entire)\b/i.test(text) ? 'confirmation_dialog' : 'dialog_open';
  }

  let watch, observations = [];
  function endWatch() {
    if (!watch) return;
    const { observer, deadline } = watch;
    watch = null;
    try { observer.disconnect(); clearTimeout(deadline); } catch { /* an invalidated document */ }
  }

  function watchSubmission(action) {
    endWatch();
    observations = [];
    if (typeof MutationObserver !== 'function') return;
    // Keep one code per kind per attempt. Ignore already visible notices
    // unless their classification changes, including during initial hydration.
    const baseline = new WeakMap(), seen = new Set(), until = Date.now() + 90000;
    function sample(node, initial = false) {
      if (!node) return;
      const code = noticeCode(node);
      if (!code) return;
      if (initial) baseline.set(node, code);
      else if (baseline.get(node) !== code && !seen.has(code)) {
        observations.push({ code, at: Date.now() });
        seen.add(code);
      }
    }
    function snapshot(initial = false) {
      const nodes = document.querySelectorAll(notices);
      for (let i = 0; i < Math.min(nodes.length, 64); i++) sample(nodes[i], initial);
    }
    function inspect(changes) {
      try {
        if (watch?.inspect !== inspect) return;
        if (stopped || !chrome.runtime.id || route()?.[2] !== symbol || Date.now() >= until) return endWatch();
        if (!changes) return snapshot();
        // Catch a toast that appears and disappears between account reads.
        // Never collect mutation text or rescan the document on price ticks.
        const changed = new Set();
        for (const change of changes.slice(0, 64)) {
          if (changed.size >= 64) break;
          const target = change.target.nodeType === 1 ? change.target : change.target.parentElement;
          changed.add(target?.closest(notices));
          for (let i = 0; i < Math.min(change.addedNodes.length, 16); i++) {
            const node = change.addedNodes[i];
            if (node.nodeType !== 1) continue;
            if (node.matches(notices)) changed.add(node);
            else if (node.childElementCount) {
              for (const child of node.querySelectorAll(notices)) {
                changed.add(child);
                if (changed.size >= 64) break;
              }
            }
            if (changed.size >= 64) break;
          }
        }
        for (const node of changed) sample(node);
      } catch { endWatch(); } // Observation cannot interfere with venue actions.
    }
    try {
      snapshot(true);
      const observer = new MutationObserver(inspect);
      watch = { action, flatAt: null, observer, inspect, deadline: setTimeout(() => { if (watch?.inspect === inspect) endWatch(); }, 90000) };
      observer.observe(document.body, { childList: true, subtree: true, characterData: true,
        attributeFilter: ['role', 'open', 'hidden', 'aria-hidden', 'data-state'] });
    } catch { endWatch(); }
  }

  function stop(notify, code) {
    if (stopped) return;
    stopped = true;
    endWatch();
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

  function activityButton(action = 'activity', coin) {
    const activity = document.createElement('button');
    const label = action === 'activity' ? 'Strategy activity ↗'
      : coin ? 'Start live trade · ' + coin + ' ↗' : 'View opportunities ↗';
    activity.type = 'button';
    activity.textContent = label;
    activity.style.cssText = 'padding:10px;border:1px solid #ffcf79;border-radius:6px;background:transparent;color:inherit;font:inherit;cursor:pointer';
    activity.addEventListener('click', async event => {
      if (!event.isTrusted || event.detail > 1 || activity.disabled) return;
      activity.disabled = true;
      try {
        const reply = await chrome.runtime.sendMessage({ type: 'perpsLiveAuto', action });
        if (!reply?.result?.opened) throw new Error();
        activity.textContent = label;
      } catch { activity.textContent = 'Retry ' + label; }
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
    position_unlisted: 'Jupiter redrew its wallet button and lists no position for this coin.',
    position_mismatch: 'The position does not match the approved exit.',
    compact_layout: 'Jupiter hides the table in narrow views. Undock DevTools or widen this tab to 1440 pixels.',
    account_read_failed: 'Jupiter could not load positions or orders. Check the selected Perps account.',
    other_position: 'Multiple positions are listed for this coin.',
    open_orders: 'An open order may belong to this coin.',
    orders_unverified: 'Waiting to verify open orders.',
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
      const warning = reason === 'existing_positions' ? '' : ' Could not rule out an order for ' + symbol + '.';
      startupBlock = symbol + ' live auto did not start. Jupiter showed ' + items.join(' and ') +
        '.' + warning + ' No order was submitted.';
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
    const view = await reservation.read(symbol, valid, !wallet && !exitOnly, pending || closing ? null : owned);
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
    // A fresh exit-only review can claim only the first complete, matching
    // position. Once flat it cannot adopt a new position, even at the same price.
    if (exitOnly && !wallet) {
      if (position?.coin !== symbol || position.side !== exitOnly.side || position.entry !== exitOnly.entry ||
          position.sizeBase !== exitOnly.sizeBase) {
        stop(false, 'position_mismatch');
        return refuse('position_mismatch');
      }
      owned = position;
    }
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
    return { ok: true, wallet, position, balance: parts.balance, side: parts.side,
      ...(document.visibilityState === 'hidden' && { hidden: true }) };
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
          || (message.exitOnly !== undefined && !validExit(message.exitOnly))
          || !route() || message.symbol !== route()[2] || !document.body) return refuse('bind_refused');
      if (document.visibilityState !== 'visible' || !document.hasFocus()) return refuse('focus_required');
      reservation = bridge.reserveLive(document);
      if (!reservation) return refuse('page_busy');
      token = message.token;
      symbol = message.symbol;
      exitOnly = message.exitOnly;
      banner();
      timer = setInterval(heartbeat, 5000);
      return { ok: true, bound: true };
    }
    if (!token || message.token !== token || message.symbol !== symbol) return refuse('session_unavailable');
    if (exitOnly && action === 'open') return refuse('exit_only');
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
      const allowed = reply?.ok === true && reply.result?.permitted === true && valid() && await runtimeReady();
      if (allowed && stage !== 'confirm') watchSubmission(action);
      return allowed;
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
        const allowed = await permit('quick') && check(false);
        if (!allowed || (initial.orderCount &&
            ((await reservation.read(symbol, valid)).listKey !== initial.listKey || !check(false)))) {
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
    const reply = result => {
      if (token && message.token === token && message.symbol === symbol && ['read', 'open', 'close'].includes(message.action)) {
        watch?.inspect();
        // Mirror the worker's two-read close window for observation only.
        // Neither this timer nor a notice grants permission to press or retry.
        if (watch && message.action === 'read') {
          if (watch.action === 'open') {
            if (result.ok && !pending) endWatch();
          } else if (!result.ok || result.position !== null) watch.flatAt = null;
          else if (watch.flatAt === null) watch.flatAt = Date.now();
          else if (Date.now() - watch.flatAt >= 1000) endWatch();
        }
        if (observations.length) return respond({ ...result, observations: observations.splice(0) });
      }
      respond(result);
    };
    receive(message).then(reply, () => {
      stop(false, 'interrupted');
      reply(refuse('page_unverified'));
    });
    return true;
  });
})();
