// Isolated world of the dedicated Classic tab. No page messages, wallet APIs
// or saved permissions. The only funded actions are two one-use page presses.
(() => {
  if (window !== window.top || globalThis.__smtClassicLive) return;
  globalThis.__smtClassicLive = true;
  const page = globalThis.__smt1000xBridge, accounts = globalThis.__smtPerpsBridge;
  const refuse = reason => ({ ok: false, reason });
  const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
  const same = (a, b) => a && b && ['coin', 'side', 'mode', 'leverage', 'size', 'collateral', 'entry', 'entryText']
    .every(k => a[k] === b[k]);
  const call = (action, extra) => chrome.runtime.sendMessage({ type: 'classicLiveAuto', action, ...extra });
  let token, symbol, side, wallet, collateral, host, label, button, interval, owned;
  let busy = false, ticking = false, stopped = false, submitted = false, closing = false;
  const route = () => location.href === 'https://jup.ag/1000x?market=' + symbol + '&mode=classic';

  function stop(notify) {
    if (!token || stopped) return;
    stopped = true;
    clearInterval(interval);
    if (button) {
      button.disabled = true;
      label.textContent = symbol + ' live monitoring ended. Check Jupiter and the monitor for order status.';
    }
    if (notify) {
      try { void call('stop').catch(() => {}); }
      catch { /* The extension unloaded. All outstanding permissions are revoked locally. */ }
    }
  }

  async function heartbeat() {
    if (stopped || ticking) return;
    ticking = true;
    try {
      const reply = await call('tick'), session = reply?.result;
      if (!reply?.ok || session?.market !== '1000x:' + symbol ||
          !['starting', 'waiting', 'opening', 'holding', 'closing'].includes(session.phase)) stop(false);
    } catch { stop(false); }
    finally { ticking = false; }
  }

  function banner() {
    host = document.createElement('aside');
    host.style.cssText = 'all:initial;position:fixed;bottom:12px;left:12px;z-index:2147483647;max-width:calc(100vw - 24px)';
    const root = host.attachShadow({ mode: 'closed' }), box = document.createElement('div');
    box.style.cssText = 'display:flex;align-items:center;gap:10px;max-width:450px;padding:12px;border:1px solid #e7a967;' +
      'border-radius:10px;font:600 14px/1.4 system-ui;color:#fff3d4;background:#412314';
    label = document.createElement('span');
    label.setAttribute('role', 'status');
    label.textContent = symbol + ' · 500× Classic · Verifying wallet and positions';
    button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Stop live';
    button.style.cssText = 'flex:none;padding:10px;border:0;border-radius:6px;background:#fff3d4;color:#641818;font:inherit;cursor:pointer';
    button.addEventListener('click', () => stop(true));
    box.append(label, button);
    root.append(box);
    document.body.append(host);
  }

  function inspect() {
    const identity = accounts.walletState(document);
    if (!identity.wallet) return refuse(identity.reason);
    if (wallet && wallet !== identity.wallet) return refuse('wallet_changed');
    const view = page.liveAccount(document, symbol);
    if (view.reason) return refuse(view.reason);
    if (!submitted && view.position !== null) return refuse('existing_positions');
    if (view.position && (view.position.coin !== symbol || view.position.side !== side ||
        view.position.leverage !== 500 || view.position.mode !== 'Classic' || (owned && !same(owned, view.position)))) {
      return refuse('other_position');
    }
    return { ...view, wallet: identity.wallet, ok: true };
  }

  const hints = {
    existing_positions: 'A position is already open for this coin.',
    other_position: 'Check for multiple or changed positions on this coin.',
    wallet_disconnected: 'Connect your wallet in this tab.',
    wallet_unverified: 'Keep your wallet button visible in the Jupiter header.',
    wallet_ambiguous: 'Check the connected account.',
    collateral_unavailable: 'Choose USDC and check the available balance.',
    positions_unverified: 'Show the Positions tab.',
    invalid_form: 'Show the Classic market order form.',
    amount_not_empty: 'Clear the amount field.',
    dialog_open: 'A Jupiter dialog is open.',
  };

  function read() {
    const view = inspect();
    const reason = !view.ok ? view.reason || 'page_unverified' : !submitted && !/^(?:0(?:\.0+)?)?$/.test(view.amount) ? 'amount_not_empty' : null;
    if (reason) {
      label.textContent = symbol + ' · Classic paused. ' + (Object.hasOwn(hints, reason) ? hints[reason] : 'Check the monitor.');
      return refuse(reason);
    }
    wallet = view.wallet;
    if (view.position && !owned) owned = view.position;
    const phase = closing ? 'Confirming close' : owned ? 'Watching exit' : submitted ? 'Confirming entry' : 'Waiting for signal';
    label.textContent = symbol + ' · 500× ' + side + ' · ' + collateral + ' USDC · ' + phase;
    return { ok: true, wallet, balance: view.balance, position: view.position };
  }

  // Match ConfigStore's generation zero for older explicitly enabled records.
  const generation = runtime => runtime && Object.hasOwn(runtime, 'stopGeneration') ? runtime.stopGeneration : 0;
  const enabled = runtime => runtime?.killSwitch === false &&
    Number.isSafeInteger(generation(runtime)) && generation(runtime) >= 0;

  async function receive(msg) {
    if (token && msg.token === token && msg.action === 'stop') {
      stop(false);
      return { ok: true };
    }
    const fresh = () => Number.isSafeInteger(msg.expires) && msg.expires > Date.now() && msg.expires <= Date.now() + 12000;
    if (stopped || !page || !accounts || !fresh()) return refuse('session_unavailable');
    if (msg.action === 'bind') {
      if (token || typeof msg.token !== 'string' || !uuid.test(msg.token) || !/^[A-Z][A-Z0-9]{0,11}$/.test(msg.symbol) ||
          !['long', 'short'].includes(msg.side) || typeof msg.collateral !== 'string' ||
          !/^(?:[5-9]|10)(?:\.\d{1,2})?$/.test(msg.collateral) || Number(msg.collateral) > 10 ||
          !document.body || document.visibilityState !== 'visible' || !document.hasFocus()) return refuse('bind_refused');
      symbol = msg.symbol;
      if (!route() || !page.liveAvailable() || !accounts.reserveLive(document)) return refuse('page_busy');
      ({ token, side, collateral } = msg);
      banner();
      interval = setInterval(heartbeat, 1500);
      return { ok: true, bound: true };
    }
    const valid = () => token && msg.token === token && msg.symbol === symbol && !stopped && chrome.runtime.id &&
      fresh() && route() && host.isConnected && button.isConnected && !button.disabled;
    if (busy || !valid()) return refuse('page_changed');
    if (msg.action === 'read') return read();
    if (!wallet || msg.wallet !== wallet || typeof msg.permit !== 'string' || !uuid.test(msg.permit) ||
        !Number.isSafeInteger(msg.generation) || msg.generation < 0) return refuse('session_unavailable');

    const ready = async () => {
      const stored = await chrome.storage.local.get(['runtime', 'limits']);
      return valid() && enabled(stored.runtime) && generation(stored.runtime) === msg.generation && stored.limits?.killSwitch === false;
    };
    const permit = async stage => {
      if (!await ready()) return false;
      const reply = await call('permit', { id: msg.permit, stage });
      return reply?.ok === true && reply.result?.permitted === true && await ready();
    };
    busy = true;
    try {
      let result;
      if (msg.action === 'open') {
        if (submitted || msg.side !== side || msg.collateral !== collateral || !await ready()) return refuse('session_unavailable');
        const initial = read();
        if (!initial.ok || initial.balance < Number(collateral)) return refuse('account_changed');
        const stillValid = () => {
          if (!valid()) return false;
          const view = inspect();
          return view.ok && view.position === null && view.leverage === 500 && view.balance >= Number(collateral) &&
            Number(page.amount(view.amount)) === Number(collateral);
        };
        result = await page.openPosition(document, { coin: symbol, side, usd: collateral, leverage: 500 },
          { stillValid, beforeSubmit: () => permit('submit') });
        submitted = true;
      } else if (msg.action === 'close') {
        const matches = () => {
          if (!valid()) return false;
          const view = inspect();
          return view.ok && same(owned, view.position) && view.position.close.state === 'ready';
        };
        if (closing || !same(owned, msg.position) || !matches()) return refuse('position_mismatch');
        closing = true;
        if (!await permit('close') || !matches()) return refuse('session_unavailable');
        result = page.closePosition(document, owned);
      } else return refuse('unknown_action');
      if (result.clicked === true) return { ok: true, clicked: true };
      stop(false);
      return refuse('press_unverified');
    } finally { busy = false; }
  }

  for (const name of ['pointerdown', 'keydown', 'input', 'change', 'click']) {
    window.addEventListener(name, event => {
      if (!token || stopped || !event.isTrusted || event.target === host) return;
      // Allow first-run wallet and pay-token setup before the first verified
      // read. Manual order presses always hand control back to the owner.
      const controls = wallet ? 'header, form, table, nav, [role="dialog"]' : 'button[data-side], table';
      if (event.target?.closest?.(controls)) stop(true);
    }, true);
  }
  window.addEventListener('pagehide', () => stop(true));
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local' || !token || stopped) return;
    if (changes.limits && changes.limits.newValue?.killSwitch !== false) stop(true);
    const change = changes.runtime;
    if (change && (!enabled(change.newValue) || generation(change.newValue) !== generation(change.oldValue))) stop(true);
  });
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (msg?.type !== 'classicLiveSession' || sender?.id !== chrome.runtime.id || sender.tab) return undefined;
    receive(msg).then(reply, () => { stop(false); reply(refuse('page_unverified')); });
    return true;
  });
})();
