/**
 * Jupiter Perps page bridge for manual drafts and approved live profiles.
 * The older scalp order path remains limited to HYPE and ZEC.
 *
 * A classic content script like page-bridge.js, and with the same contract, so
 * the 1s scalp window drives both pages one way: it can read the listed
 * positions and the order form, ask for one Long or Short press, and ask for
 * one position to be closed. A separate portfolio ticket can stage two inputs
 * for manual review on a fresh Perps page. It never presses any button.
 * A separately armed live session uses a dedicated tab, amount and owner.
 *
 * The markup was read from the live order form and from the page's own code on
 * 2026-11-28 (docs/JUPITER-1000X-SCALP.md). No position was open then, so the
 * position row and the close steps come from the code alone. Every read is
 * strict: anything that does not look exactly as expected is refused.
 */
(() => {
  if (globalThis.__smtPerpsBridge) return;
  const RECLICK_MS = 10_000, REOPEN_MS = 5000, OPEN_DEADLINE_MS = 6000;
  // How long the page gets to ask its question after Quick close, and how long a question this bridge caused stays its own.
  const CONFIRM_WAIT_MS = 6000, ASKED_MS = 60_000;
  // The page's Max can sit a little under the balance (fees). Further off than this is not the size asked for.
  const SIZE_FLOOR = 0.85, SIZE_CEILING = 1.0001;
  const SIZE_BUTTON = { 0.5: 'HALF', 1: 'MAX' };
  const CLOSE_TITLE = 'Close Entire Position?';
  const reserved = new WeakSet();
  const liveAccess = Symbol('live');
  const clicks = new Map();
  let lastOpenMs = -Infinity, opening = false, closing = false, asked = null;
  const clean = value => String(value ?? '').replace(/\s+/g, ' ').trim();
  // Laid out and not hidden by CSS. A copy of the markup kept for another screen width must not count.
  const visible = node => Boolean(node) && (typeof node.checkVisibility === 'function' ? node.checkVisibility({ visibilityProperty: true })
    : typeof node.getClientRects !== 'function' || node.getClientRects().length > 0);
  const off = node => !node || node.disabled === true || node.getAttribute?.('aria-disabled') === 'true';
  const all = (root, selector) => [...(root?.querySelectorAll?.(selector) ?? [])];
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

  /** "$63.529" or "1,234.5" -> a positive number. Any other shape is refused. */
  function money(text) {
    const match = /^[$]?\s?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)$/.exec(clean(text));
    if (!match) return null;
    const value = Number(match[1].replaceAll(',', ''));
    return Number.isFinite(value) && value > 0 ? value : null;
  }
  /** "25x" or "21.9x" -> the number, within what the venue allows. */
  function leverageOf(text) {
    const match = /^(\d{1,3}(?:\.\d{1,2})?)x$/.exec(clean(text));
    const value = match ? Number(match[1]) : NaN;
    return value >= 1 && value <= 100 ? value : null;
  }

  /** One position row's visible text -> a position, or the reason it cannot be trusted. */
  function parseRow(cells) {
    const coin = /^[A-Z][A-Z0-9]{0,11}$/.test(clean(cells.coinText)) ? clean(cells.coinText) : null;
    if (!coin) return { ok: false, reason: 'coin_unreadable' };
    // The badge reads like "Long 25x". Exactly one side word and one leverage figure, or it is refused.
    const badge = clean(cells.badgeText), sides = badge.match(/\b(Long|Short)\b/g) ?? [], levers = badge.match(/\d{1,3}(?:\.\d{1,2})?x/g) ?? [];
    if (sides.length !== 1) return { ok: false, reason: 'side_unreadable' };
    const leverage = levers.length === 1 ? leverageOf(levers[0]) : null;
    if (leverage === null) return { ok: false, reason: 'leverage_unreadable' };
    const parts = clean(cells.entryMarkText).split('/').map(clean);
    if (parts.length !== 2) return { ok: false, reason: 'entry_unreadable' };
    const entry = money(parts[0]), mark = money(parts[1]);
    if (entry === null) return { ok: false, reason: 'entry_unreadable' };
    // Entry and mark of one market sit close together. Far apart means a misread, such as a decimal comma taken for thousands.
    if (mark !== null && (entry / mark > 1.5 || entry / mark < 1 / 1.5)) return { ok: false, reason: 'entry_unreadable' };
    return { ok: true, row: {
      coin, side: sides[0].toLowerCase(), leverage, entry, entryText: parts[0], mark,
      // The liquidation price plays the part the bust price plays on 1000x: a stop must sit inside it.
      bust: money(cells.liquidationText), size: clean(cells.sizeText), collateral: clean(cells.collateralText), value: clean(cells.valueText),
      mode: 'Perps', close: cells.close,
    } };
  }

  // The position's USD amount changes with the mark. The second visible
  // element carries the quantity. Keep its digits exact, even for small lots.
  function baseQuantity(cell, coin) {
    const parts = cell.children;
    if (parts?.length !== 2 || parts[0] !== cell.firstElementChild || !visible(parts[0]) || !visible(parts[1])) return null;
    const match = /^([\d,.]+) ([A-Z][A-Z0-9]{0,11})$/.exec(clean(parts[1].textContent));
    if (!match || match[2] !== coin || !money(match[1])) return null;
    const [whole, fraction = ''] = match[1].replaceAll(',', '').split('.');
    const digits = fraction.replace(/0+$/, '');
    return whole.replace(/^0+(?=\d)/, '') + (digits ? '.' + digits : '');
  }

  // One net position per market and side on this venue, so the leverage figure is not needed to tell rows apart.
  const sameRow = (row, expect) => row.coin === expect.coin && row.side === expect.side && row.entryText === expect.entryText;

  // The tab reads "Positions" when the list is empty; with positions it may carry a count, as it does on 1000x.
  const POSITIONS_TAB = /^Positions(?:\s*\((\d+)\)|\s*(\d+))?$/;
  const positionsTab = doc => { const found = all(doc, '[role="tab"]').filter(node => POSITIONS_TAB.test(clean(node.textContent)) && visible(node)); return found.length === 1 ? found[0] : null; };

  /** Rows with their quick-close buttons. Callers outside this file only ever see the plain rows. */
  function scan(doc, detailed = false) {
    const tab = positionsTab(doc);
    if (!tab || tab.getAttribute('aria-selected') !== 'true') return { recognized: false, reason: 'positions_tab_not_shown', entries: [] };
    const rows = all(doc, '.perps-position-table-row').filter(visible);
    if (!rows.length) {
      // An empty list is trusted only when the page says it is empty or still loading.
      const text = clean((detailed ? doc.body?.innerText : undefined) ?? doc.body?.textContent ?? '');
      if (/Loading positions/.test(text)) return { recognized: true, entries: [], pending: 1, problems: [] };
      if (/No positions/.test(text) || (detailed && /\bNo open positions\b/i.test(text))) {
        return { recognized: true, entries: [], pending: 0, problems: [] };
      }
      return { recognized: false, reason: 'positions_table_not_found', entries: [] };
    }
    const entries = [], problems = [];
    for (const row of rows) {
      const cells = [...(row.children ?? [])];
      if (cells.length !== 8) { problems.push('row_unreadable'); continue; }
      const buttons = all(cells[0], 'button').filter(node => clean(node.textContent)), symbol = buttons[0];
      if (detailed && (row.getAttribute?.('aria-busy') === 'true' || !visible(symbol) || buttons.length !== 1)) {
        problems.push('row_unreadable');
        continue;
      }
      const coinText = clean(symbol?.textContent);
      const quick = all(cells[7], 'button').filter(button => {
        const label = button.getAttribute('aria-label');
        return label === `Quick close ${coinText}` || label === `Quick close ${coinText} position`;
      });
      const parsed = parseRow({
        coinText, badgeText: clean(cells[0].textContent).slice(coinText.length), valueText: cells[1].textContent, entryMarkText: cells[2].textContent,
        liquidationText: cells[3].textContent, sizeText: cells[4].textContent, collateralText: cells[5].textContent,
        close: quick.length !== 1 ? { state: 'none', label: '' } : { state: off(quick[0]) ? 'disabled' : 'ready', label: 'Quick close' },
      });
      if (parsed.ok && detailed) {
        // The cell contains both "$100.00" and "1 SOL" on separate lines.
        const usd = cell => money(cell.firstElementChild?.textContent ?? cell.textContent);
        parsed.row.sizeUsd = usd(cells[4]);
        parsed.row.sizeBase = baseQuantity(cells[4], parsed.row.coin);
        parsed.row.collateralUsd = usd(cells[5]);
      }
      if (parsed.ok) entries.push({ row: parsed.row, protection: cells[6], button: quick.length === 1 ? quick[0] : null });
      else problems.push(parsed.reason);
    }
    return { recognized: true, entries, pending: 0, problems };
  }

  /** The listed positions as plain data. */
  function readPositions(doc, detailed = false) {
    const result = scan(doc, detailed);
    return result.recognized
      ? { recognized: true, positions: result.entries.map(entry => entry.row), pending: result.pending, unreadable: result.problems.length, problems: result.problems }
      : { recognized: false, reason: result.reason, positions: [] };
  }

  /** Every open "Close Entire Position?" question, each with its own Confirm (null when it has none) and its text. */
  function closeDialogs(doc) {
    return all(doc, '[role="dialog"], [role="alertdialog"]').filter(node => visible(node) && clean(node.textContent).includes(CLOSE_TITLE)).map(node => {
      const buttons = all(node, 'button'), named = label => buttons.filter(button => clean(button.textContent) === label);
      const confirm = named('Confirm'), dismiss = named('Dismiss');
      // Both of the dialog's own buttons must be there: that is what tells it from any other dialog.
      return { text: clean(node.textContent), confirm: confirm.length === 1 && dismiss.length === 1 ? confirm[0] : null };
    });
  }

  /**
   * Close exactly the expected position with the row's own Quick close button,
   * and answer the page's "Close Entire Position?" question if it asks. Never
   * "Close All", never a second Quick close within ten seconds, never a row
   * that is not a unique match, never a question about another market or one
   * this bridge did not cause. A market order follows; the wallet may still ask.
   */
  async function closePosition(doc, expect, { now = Date.now, wait = sleep, authorizeConfirm, access } = {}) {
    if (reserved.has(doc) && access !== liveAccess) return { clicked: false, reason: 'live_tab_reserved' };
    if (!expect || typeof expect.coin !== 'string' || !['long', 'short'].includes(expect.side)
        || typeof expect.entryText !== 'string' || !expect.entryText) return { clicked: false, reason: 'invalid_request' };
    // Another close is still being carried out: ask again shortly. Not a press.
    if (closing) return { clicked: false, retry: true, reason: 'page_busy' };
    const key = [expect.coin, expect.side, expect.entryText].join('|'), started = now();
    /** Wait for the page's question about this market and press its Confirm once. */
    const answer = async () => {
      // Bounded by the clock, not by a count of waits: timers crawl in a hidden tab.
      for (let i = 0; i < 1000 && now() - started < CONFIRM_WAIT_MS; i++) {
        await wait(50);
        const dialogs = closeDialogs(doc);
        if (!dialogs.length) continue;
        if (dialogs.length > 1 || !dialogs[0].confirm || !dialogs[0].text.includes(expect.coin)) return { clicked: false, reason: 'close_confirm_unavailable' };
        if (off(dialogs[0].confirm)) continue;
        if (authorizeConfirm) {
          if (!await authorizeConfirm()) return { clicked: false, reason: 'page_changed' };
          const current = closeDialogs(doc);
          if (current.length !== 1 || current[0].confirm !== dialogs[0].confirm || off(current[0].confirm) || !visible(current[0].confirm)
              || !new RegExp('\\b' + expect.coin + '\\b').test(current[0].text)) {
            return { clicked: false, reason: 'close_confirm_unavailable' };
          }
        }
        dialogs[0].confirm.click();
        asked = null;
        return { clicked: true, label: 'Quick close', confirmed: true };
      }
      // Still asking with its Confirm disabled: the next request picks the same question up again.
      if (closeDialogs(doc).length) return { clicked: false, retry: true, reason: 'close_confirm_unavailable' };
      asked = null;
      return { clicked: true, label: 'Quick close', confirmed: false };
    };
    const open = closeDialogs(doc);
    if (open.length) {
      // A question this bridge caused for this very position, moments ago, is still its own to answer.
      if (open.length !== 1 || !asked || asked.key !== key || started - asked.at > ASKED_MS) return { clicked: false, reason: 'close_dialog_already_open' };
      closing = true;
      try { return await answer(); } finally { closing = false; }
    }
    const result = scan(doc);
    if (!result.recognized) {
      // The list only exists on the Positions tab. Select it and let the caller ask again; a list caught mid-render is asked again too.
      const tab = positionsTab(doc);
      if (result.reason === 'positions_tab_not_shown' && tab) { tab.click(); return { clicked: false, retry: true, reason: 'opened_positions_tab' }; }
      return { clicked: false, retry: result.reason === 'positions_table_not_found', reason: result.reason };
    }
    const matches = result.entries.filter(entry => sameRow(entry.row, expect));
    if (matches.length === 0) return { clicked: false, reason: 'position_not_listed' };
    if (matches.length > 1) return { clicked: false, reason: 'ambiguous_position' };
    const [{ row, button }] = matches;
    if (clicks.has(key) && started - clicks.get(key) < RECLICK_MS) return { clicked: false, already: true, reason: 'recently_clicked', label: row.close.label };
    if (row.close.state === 'disabled') return { clicked: false, retry: true, reason: 'close_disabled', label: row.close.label };
    if (row.close.state !== 'ready' || !button || (authorizeConfirm && (!visible(button) || button.matches(':disabled'))))
      return { clicked: false, reason: 'close_unavailable' };
    closing = true;
    clicks.set(key, started);
    asked = { key, at: started };
    try {
      button.click();
      const outcome = await answer();
      // Nothing was sent: the next request must not be told that a press is already out.
      if (!outcome.clicked) clicks.delete(key);
      return outcome;
    } finally {
      // A dialog owned by an automatic session cannot transfer to Scalp.
      if (authorizeConfirm) asked = null;
      closing = false;
    }
  }

  /* ------------------------------------------------------------ order form -- */

  // The funded form echoes quantity and USD exposure in two rendered lines.
  // textContent joins these with no separator and may include hidden labels.
  function quotedValue(button, label, symbol) {
    if (button?.type !== 'button' || button.getAttribute('role') || !symbol) return null;
    const quote = /^(Long\/Buy|Short\/Sell) ((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?) ([A-Z][A-Z0-9]{0,11})\n≈ (\$(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})$/
      .exec(button.innerText?.trim() ?? '');
    if (!quote || quote[1] !== label || quote[3] !== symbol) return null;
    const units = money(quote[2]), notional = money(quote[4]);
    return units && notional ? { units, notional } : null;
  }

  function formParts(doc, symbol) {
    const one = (selector, test = () => true) => { const found = all(doc, selector).filter(node => visible(node) && test(node)); return found.length === 1 ? found[0] : null; };
    const long = one('button[role="radio"]', node => node.getAttribute('aria-label') === 'Long');
    const short = one('button[role="radio"]', node => node.getAttribute('aria-label') === 'Short');
    const input = one('input', node => node.getAttribute('aria-label') === 'Collateral amount');
    const range = one('input[type="range"]', node => node.getAttribute('aria-label') === 'Leverage');
    if (!long || !short || !input || !range) return null;
    // The order form is the smallest box that holds the amount, the slider and both side buttons; its buttons are looked up inside it.
    let root = input.parentElement ?? null;
    const holds = (box, node) => all(box, node === range ? 'input[type="range"]' : 'button[role="radio"]').includes(node);
    while (root && !(holds(root, range) && holds(root, long) && holds(root, short))) root = root.parentElement ?? null;
    const buttons = all(root ?? doc, 'button').filter(visible);
    const text = label => { const found = buttons.filter(button => clean(button.textContent) === label && !button.getAttribute('role')); return found.length === 1 ? found[0] : null; };
    const tabs = all(root ?? doc, '[role="tab"]').filter(node => visible(node) && ['Market', 'Limit'].includes(clean(node.textContent)));
    const selectedTab = tabs.filter(tab => tab.getAttribute('aria-selected') === 'true');
    const balances = buttons.map(button => /^((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?) USDC$/.exec(clean(button.textContent))).filter(Boolean);
    const checked = node => (node.hasAttribute?.('data-checked') && node.getAttribute('data-checked') !== 'false') || node.getAttribute('aria-checked') === 'true';
    const side = checked(long) === checked(short) ? null : checked(long) ? 'long' : 'short';
    const leverage = Number(range.value);
    const label = side === 'long' ? 'Long/Buy' : 'Short/Sell';
    const candidates = side ? buttons.filter(b => !b.getAttribute('role') &&
      (clean(b.textContent) === label || quotedValue(b, label, symbol))) : [];
    const submit = candidates.length === 1 ? candidates[0] : null;
    const quote = quotedValue(submit, label, symbol);
    return { root, long, short, input, range, side, half: text('HALF'), max: text('MAX'),
      // The page's own submit button carries the side in its text and has no role; the side switch above it does.
      submit, units: quote?.units, notional: quote?.notional,
      mode: tabs.length === 2 && selectedTab.length === 1 ? clean(selectedTab[0].textContent) : null,
      balance: balances.length === 1 ? Number(balances[0][1].replaceAll(',', '')) : null, balanceText: balances.length === 1 ? clean(balances[0][0]) : null,
      leverage: Number.isFinite(leverage) && leverage >= 1 && leverage <= 100 ? leverage : null,
      preset: value => { const found = buttons.filter(button => button.getAttribute('aria-label') === `Set leverage to ${value}x`); return found.length === 1 ? found[0] : null; } };
  }

  /** What the page's order form currently shows. Read only. */
  function readOrderForm(doc) {
    const parts = formParts(doc);
    if (!parts) return { recognized: false, reason: 'order_form_not_found' };
    return { recognized: true, mode: parts.mode, amountText: clean(parts.input.value), balanceText: parts.balanceText, leverage: parts.leverage, side: parts.side,
      longEnabled: !off(parts.long), shortEnabled: !off(parts.short), busy: false, error: '' };
  }

  /**
   * Choose the side, optionally a leverage preset, and half or all of the
   * available collateral with the page's own buttons, then press its Long/Buy
   * or Short/Sell button once. The amount the page then shows must match the
   * chosen share of the balance it shows. No amount is ever typed: this page
   * shows nothing that would prove it took a typed figure. One call at a time,
   * never within five seconds of the last, never late.
   */
  async function openPosition(doc, request, { now = Date.now, wait = sleep, stillValid = () => true } = {}) {
    if (reserved.has(doc)) return { clicked: false, reason: 'live_tab_reserved' };
    if (!request || !['long', 'short'].includes(request.side) || !Object.hasOwn(SIZE_BUTTON, request.fraction)
        || !(request.leverage === undefined || request.leverage === null || (Number.isInteger(request.leverage) && request.leverage >= 2 && request.leverage <= 100))) {
      return { clicked: false, reason: 'invalid_request' };
    }
    const started = now();
    if (opening) return { clicked: false, reason: 'page_busy' };
    if (started - lastOpenMs < REOPEN_MS) return { clicked: false, reason: 'recently_opened' };
    // Claimed before the first wait: a second call cannot slip in while this one is parked.
    opening = true;
    lastOpenMs = started;
    try {
      let parts = formParts(doc, request.coin);
      if (!parts) return { clicked: false, reason: 'order_form_not_found' };
      if (parts.mode !== 'Market') return { clicked: false, reason: 'mode_not_market' };
      if (parts.balance === null) return { clicked: false, reason: 'balance_unreadable' };
      if (!(parts.balance > 0)) return { clicked: false, reason: 'no_balance' };
      const balance = parts.balance;
      // With no preset asked for, the leverage the form shows now is the one the owner planned with: it must still be there at the press.
      const planned = request.leverage ?? parts.leverage;
      if (planned === null) return { clicked: false, reason: 'leverage_unreadable' };
      const near = text => { const value = money(text); return value !== null && value >= request.fraction * balance * SIZE_FLOOR && value <= request.fraction * balance * SIZE_CEILING; };
      /** Poll the form until `ready` holds, for at most a second and a half. */
      const settle = async ready => {
        for (let i = 0; i < 30; i++) {
          await wait(50);
          parts = formParts(doc, request.coin);
          if (!parts) return false;
          if (ready()) return true;
        }
        return false;
      };
      if (parts.side !== request.side) {
        const radio = parts[request.side];
        if (off(radio)) return { clicked: false, reason: 'side_disabled' };
        radio.click();
        if (!await settle(() => parts.side === request.side)) return { clicked: false, reason: parts ? 'side_not_set' : 'order_form_not_found' };
      }
      if (request.leverage && parts.leverage !== request.leverage) {
        const preset = parts.preset(request.leverage);
        if (off(preset)) return { clicked: false, reason: 'leverage_button_unavailable' };
        preset.click();
        if (!await settle(() => parts.leverage === request.leverage)) return { clicked: false, reason: parts ? 'leverage_not_set' : 'order_form_not_found' };
      }
      const quick = request.fraction === 1 ? parts.max : parts.half;
      if (off(quick)) return { clicked: false, reason: 'size_button_unavailable' };
      quick.click();
      // A value left in the field from before only passes if it is the size this button gives.
      if (!await settle(() => near(parts.input.value))) return { clicked: false, reason: parts ? 'amount_unexpected' : 'order_form_not_found' };
      await settle(() => parts.submit && !off(parts.submit));
      if (!parts) return { clicked: false, reason: 'order_form_not_found' };
      if (off(parts.submit)) return { clicked: false, reason: 'side_disabled' };
      // Timers crawl in a hidden tab. A press that comes late is one the owner has stopped expecting.
      if (now() - started > OPEN_DEADLINE_MS) return { clicked: false, reason: 'too_slow' };
      if (parts.mode !== 'Market' || parts.side !== request.side || !near(parts.input.value) || parts.balance !== balance || !stillValid()
          || parts.leverage !== planned) return { clicked: false, reason: 'page_changed' };
      parts.submit.click();
      // The row's own leverage figure is entry size over collateral and need not equal the form's, so the
      // window is told not to match on it: one net position per market and side is enough to find the new row.
      return { clicked: true, amountText: clean(parts.input.value), leverage: null, formLeverage: parts.leverage };
    } finally {
      opening = false;
    }
  }

  /* ------------------------------------------------------- manual 10× draft -- */

  const reviewed = new WeakSet();
  const ticketAmount = /^(?:0|[1-9]\d{0,2})(?:\.\d{1,2})?$/;
  const emptyAmount = /^(?:0(?:\.0+)?)?$/;

  // Validate the whole list before narrowing it. A count of other markets is
  // safe only when every row can be identified and the total is accounted for.
  function checkedPositions(doc, detailed) {
    const list = scan(doc, detailed);
    if (!list.recognized || list.pending || list.problems.length) return null;
    const tab = positionsTab(doc);
    if (!tab || tab.getAttribute('aria-busy') === 'true') return null;
    let counted = true;
    for (const text of new Set([tab.textContent, tab.innerText ?? tab.textContent])) {
      const match = POSITIONS_TAB.exec(clean(text));
      if (!match) return null;
      const count = match[1] ?? match[2];
      if (count === undefined) counted = false;
      else if (Number(count) !== list.entries.length) return null;
    }
    return { entries: list.entries, counted };
  }

  // The tab counts the whole account. Only a complete set of TP/SL badges
  // on identified positions can explain a nonzero total without guessing
  // which market owns a pending entry. Keep this evidence in the document.
  function otherProtection(positions, symbol, total) {
    if (!positions.counted) return null;
    let found = 0;
    const seen = new Set(), evidence = [];
    for (const { row, protection } of positions.entries) {
      const key = row.coin + ':' + row.side;
      if (seen.has(key) || !row.sizeBase || !visible(protection) || protection.getAttribute('aria-busy') === 'true') return null;
      seen.add(key);
      const label = clean(protection.innerText ?? protection.textContent);
      if (label !== clean(protection.textContent)) return null;
      if (/^(?:\+|--(?:\s*\/\s*--)?)?$/.test(label)) continue;
      const match = /^View\s*\(([1-9]\d{0,5})\)$/.exec(label);
      const named = all(protection, 'button').filter(button => clean(button.textContent));
      if (!match || row.coin === symbol || named.length !== 1 || !visible(named[0]) || off(named[0]) ||
          clean(named[0].textContent) !== label || clean(named[0].innerText) !== label) return null;
      found += Number(match[1]);
      evidence.push(key + ':' + match[1]);
    }
    return found === total ? evidence.sort().join('|') : null;
  }

  const openCount = /^Open Orders\s*\((0|[1-9]\d{0,5})\)$/;
  function orderState(doc, symbol, positions = null) {
    const tabs = all(doc, '[role="tab"]').filter(tab => visible(tab) && /^Open Orders/.test(clean(tab.textContent)));
    const tab = tabs[0], unknown = { reason: 'orders_unverified' };
    if (tabs.length !== 1 || tab.getAttribute('aria-selected') !== 'false' || tab.getAttribute('aria-busy') === 'true' || off(tab)) return unknown;
    // Jupiter puts the count in a separate span, with a visual line break.
    const label = clean(tab.textContent), shown = clean(tab.innerText ?? tab.textContent);
    // Never accept an empty list while a position still shows protection.
    const hasBadge = () => positions?.entries.some(({ protection }) => /\bView\b/.test(clean(protection?.textContent)));
    // A bare label needs the dedicated session's active-list check.
    if (positions && label === 'Open Orders' && clean(tab.innerText) === label && !hasBadge()) return { inspect: tab };
    const count = openCount.exec(label);
    if (!count || count[1] !== openCount.exec(shown)?.[1]) return unknown;
    const orders = Number(count[1]);
    if (!orders) return hasBadge() ? unknown : {};
    const evidence = positions && otherProtection(positions, symbol, orders);
    if (evidence) return { evidence };
    // A normal limit close has no TP/SL badge. Only the reserved live tab
    // can inspect the actual order list. An unrelated position alone never
    // proves the order's identity. Keep mixed and incomplete lists blocked.
    if (positions && otherProtection(positions, symbol, 0) === '') {
      const candidates = positions.entries.map(e => e.row).filter(row => row.coin !== symbol);
      if (candidates.length >= orders) {
        const keys = candidates.map(row => [row.coin, row.side, row.entryText, row.sizeBase].join(':'));
        return { inspect: tab, orders, candidates, evidence: 'limit:' + orders + ':' + keys.sort().join('|') };
      }
    }
    return { reason: 'open_orders', orders };
  }

  function draftBlock(doc, parts, symbol, side, amount, live = false) {
    if (!parts?.root) return 'order_form_not_found';
    if (parts.mode !== 'Market') return 'mode_not_market';
    if (parts.side !== side || off(parts[side])) return 'side_mismatch';
    if (!live) {
      const positions = checkedPositions(doc, false);
      if (!positions) return 'positions_unverified';
      if (positions.entries.some(({ row }) => row.coin === symbol)) return 'existing_position';
      const orders = orderState(doc, symbol);
      if (orders.reason) return orders.reason;
    }
    const currency = all(parts.root, 'button').filter(button => visible(button) && clean(button.textContent) === 'USDC');
    if (currency.length !== 1 || !Number.isFinite(parts.balance) || parts.balance < amount ||
        [parts.input, parts.range].some(field => off(field) || field.readOnly || field.matches(':disabled'))) return 'collateral_unavailable';
    const options = all(parts.root, 'input[type="checkbox"],[role="checkbox"],[role="switch"]');
    if (options.some(option => option.checked || option.indeterminate || ['true', 'mixed'].includes(option.getAttribute('aria-checked')) ||
        option.getAttribute('data-state') === 'checked' || ['', 'true'].includes(option.getAttribute('data-checked')))) return 'extra_options';
    return null;
  }

  // Use the native setter so React's input tracker sees the new value. Dispatch
  // only input events on the two fields. No keyboard or pointer synthesis.
  function setDraftField(doc, field, value) {
    const { HTMLInputElement, Event } = doc.defaultView;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, value);
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.dispatchEvent(new Event('change', { bubbles: true }));
  }

  async function stageTicket(doc, request, { stillValid = () => false, wait = sleep } = {}) {
    const refuse = reason => ({ staged: false, reason });
    if (reserved.has(doc)) return refuse('live_tab_reserved');
    const { symbol, side, collateral } = request ?? {};
    const amount = typeof collateral === 'string' && ticketAmount.test(collateral) ? Number(collateral) : 0;
    if (!['BTC', 'ETH', 'SOL', 'HYPE', 'ZEC'].includes(symbol) || !['long', 'short'].includes(side) ||
        !(amount > 0 && amount <= 100)) return refuse('invalid_request');
    if (!doc?.querySelectorAll) return refuse('form_unavailable');
    if (reviewed.has(doc)) return refuse('already_reviewed');
    reviewed.add(doc);
    try {
      let parts;
      const inspect = () => {
        if (stillValid() !== true || opening || closing) return 'page_changed';
        parts = formParts(doc, symbol);
        return draftBlock(doc, parts, symbol, side, amount);
      };
      // Wait for hydration and venue data. Only reads may be repeated.
      for (let i = 0; ; i++) {
        const block = inspect();
        if (!block) break;
        if (i >= 40 || !['order_form_not_found', 'positions_unverified', 'orders_unverified', 'collateral_unavailable'].includes(block))
          return refuse(block);
        await wait(100);
      }
      if (!emptyAmount.test(parts.input.value)) return refuse('amount_not_empty');
      const { input, range, balance } = parts;
      const recheck = () => inspect() || (parts.input !== input || parts.range !== range || parts.balance !== balance
        ? 'page_changed' : parts.leverage !== 10 ? 'leverage_not_set' : null);
      if (parts.leverage !== 10) {
        setDraftField(doc, range, '10');
        await wait(150);
        const block = recheck();
        if (block) return refuse(block);
        if (!emptyAmount.test(input.value)) return refuse('amount_not_empty');
      }
      setDraftField(doc, input, collateral);
      // The venue must display exactly the requested amount and leverage and
      // enable the correct action on consecutive reads before we point to it.
      let ready;
      for (let i = 0; i < 15; i++) {
        await wait(100);
        const block = recheck();
        if (block) return refuse(block);
        if (!ticketAmount.test(input.value) || Number(input.value) !== amount) return refuse('amount_unexpected');
        const enabled = !off(parts.submit) && !parts.submit.matches(':disabled');
        if (enabled && ready === parts.submit) {
          // Deliberately leave keyboard focus off a funded action.
          ready.scrollIntoView({ block: 'nearest' });
          ready.animate?.([{ outline: '3px solid #19cfad' }, { outline: '3px solid transparent' }], 3000);
          return { staged: true };
        }
        ready = enabled ? parts.submit : null;
      }
      return refuse('submit_unavailable');
    } catch {
      return refuse('form_unavailable');
    }
  }

  // The worker owns the session policy and journal. Keep the DOM checks here
  // alongside the existing form parser so failure never falls back to HALF/MAX.
  const compactControls = new WeakMap();
  const walletVisible = node => visible(node) && !node.closest?.('[aria-hidden="true"]') &&
    node.checkVisibility?.({ opacityProperty: true, checkOpacity: true }) !== false;
  const longLabel = /^(?:[1-9A-HJ-NP-Za-km-z]{32,44}|[1-9A-HJ-NP-Za-km-z]{4,8}(?:…|\.{3})[1-9A-HJ-NP-Za-km-z]{4,8})$/;
  const shortLabel = /^[1-9A-HJ-NP-Za-km-z]{2}…[1-9A-HJ-NP-Za-km-z]{2}$/;

  function walletState(doc) {
    const candidates = [];
    for (const node of all(doc, 'button, [role="button"]')) {
      if (!walletVisible(node)) continue;
      const text = clean(node.innerText ?? node.textContent);
      if (/^(?:Connect|Select)(?: a)? Wallet$/i.test(text)) return { reason: 'wallet_disconnected' };
      const header = node.closest?.('header');
      if (!header) continue;
      const icons = all(node, 'img[alt="Jupiter Wallet"]');
      if (icons.length || longLabel.test(text) || shortLabel.test(text)) candidates.push({ node, text, icons, header });
    }
    const unreadable = { reason: 'wallet_unverified' };
    if (candidates.length > 1) return { reason: 'wallet_ambiguous' };
    if (!candidates.length) return unreadable;
    const { node, text, icons, header } = candidates[0];
    const prior = compactControls.get(doc);
    if (off(node) || node.getAttribute('aria-expanded') === 'true') return unreadable;
    // Legacy headers sometimes display only an address. In a mixed header
    // an unrelated address button must not stand in for the account.
    if (!prior && longLabel.test(text)) {
      const standalone = clean(header.innerText ?? header.textContent) === text;
      return (icons.length ? icons.length === 1 && walletVisible(icons[0]) : standalone) ? { wallet: text } : unreadable;
    }

    // Jupiter's compact header displays only AB…yz. Require the actual wallet
    // control and its visible address span. Pin the control for this document
    // so a replacement with the same short label cannot inherit a session.
    const labels = all(node, 'span[translate="no"]');
    if (!shortLabel.test(text) || icons.length !== 1 || !walletVisible(icons[0]) ||
        labels.length !== 1 || !walletVisible(labels[0]) || clean(labels[0].textContent) !== text) return unreadable;
    const [icon] = icons, [label] = labels;
    const source = icon.getAttribute('src');
    if (!source) return unreadable;
    const control = { node, icon, label, text, source };
    if (prior && (prior.source !== source || prior.text !== text)) return { reason: 'wallet_changed' };
    if (prior && (prior.node !== node || prior.icon !== icon || prior.label !== label)) return { reason: 'wallet_changed', control };
    if (!prior) compactControls.set(doc, control);
    return { wallet: text };
  }

  // A page can still render its empty placeholder or a cached row while
  // reporting a failed account read. A failed read cannot establish absence.
  function accountReadFailed(doc) {
    const text = clean(doc.body?.innerText ?? doc.body?.textContent);
    return /\btrading account not found\b/i.test(text) ||
      /\b(?:failed to|unable to|could not|error) (?:load|loading|fetch|fetching|retrieve|retrieving) (?:your )?(?:open )?(?:orders|positions)\b/i.test(text);
  }

  const samePosition = (a, b) => ['coin', 'side', 'entryText', 'entry', 'sizeBase'].every(key => a?.[key] === b?.[key]);

  // Jupiter can redraw its header after a sleep or a reconnect. The same short
  // label and icon on a new control do not prove the account. The exact
  // position a session already holds does, so only a holding can adopt it.
  // Until the table lists it again the account is neither proven nor changed.
  function inspectLive(doc, symbol, confirming = false, starting = false, held = null) {
    const { wallet, reason, control } = walletState(doc);
    const redrawn = held && control;
    if (reason && !redrawn) return { reason };
    if (accountReadFailed(doc)) return { reason: 'account_read_failed' };
    const positions = checkedPositions(doc, true);
    if (!positions) return { reason: 'positions_unverified' };
    const matches = positions.entries.filter(({ row }) => row.coin === symbol);
    const orders = orderState(doc, symbol, positions);
    if (starting && matches.length) {
      return { reason: orders.orders ? 'existing_positions_and_orders' : 'existing_positions',
        positions: matches.length, orders: orders.orders };
    }
    if (orders.reason) return orders;
    if (matches.length > 1) return { reason: 'other_position' };
    const dialogs = all(doc, '[role="dialog"], [role="alertdialog"], dialog[open]').filter(visible);
    if (confirming ? dialogs.length !== 1 || !clean(dialogs[0].textContent).includes(CLOSE_TITLE) : dialogs.length) {
      return { reason: 'dialog_open' };
    }
    const parts = formParts(doc, symbol);
    if (!parts?.side) return { reason: 'order_form_not_found' };
    const problem = draftBlock(doc, parts, symbol, parts.side, 0, true);
    if (problem) return { reason: problem };
    if (parts.leverage === null || !visible(parts.input) || !visible(parts.range)) return { reason: 'invalid_form' };
    const position = matches[0]?.row ?? null;
    if (position && (!position.mark || !position.bust || !position.sizeUsd || !position.sizeBase || !position.collateralUsd)) {
      return { reason: 'positions_unverified' };
    }
    if (redrawn) {
      if (!position) return { reason: 'position_unlisted' };
      if (!samePosition(position, held)) return { reason };
      compactControls.set(doc, control);
    }
    return { parts, wallet: wallet ?? control.text, position, inspect: orders.inspect,
      orderCount: orders.orders, candidates: orders.candidates, orderEvidence: orders.evidence };
  }

  // The desktop Open Orders grid uses plain DIVs. Scope it to the selected
  // tab's smallest table, and account for every row and all visible text.
  // No row action (including Cancel) is ever pressed.
  function limitCloses(doc, view) {
    const headings = 'Position Type Trigger Price Order Size Filled Size Collateral';
    let box = view.inspect.parentElement;
    while (box && box !== doc.body && !clean(box.innerText).includes(headings)) box = box.parentElement;
    if (!box || box === doc.body || !visible(box) ||
        all(box, '[aria-busy="true"], [role="progressbar"]').some(visible)) return null;
    const sections = clean(box.innerText).split(headings);
    const [header, ...rows] = all(box, 'div').filter(node => node.children.length === 7);
    const labels = ['Position', 'Type', 'Trigger Price', 'Order Size', 'Filled Size', 'Collateral', ''];
    if (!visible(header) || clean(header.innerText) !== headings ||
        labels.some((name, i) => !visible(header.children[i]) || clean(header.children[i].innerText) !== name) ||
        sections.length !== 2 || rows.length !== view.orderCount ||
        rows.map(node => clean(node.innerText)).join(' ') !== clean(sections[1])) return null;
    const used = new Set(), keys = [];
    for (const node of rows) {
      const cells = [...node.children];
      if (!visible(node) || cells.some(c => c.tagName !== 'DIV' || !visible(c))) return null;
      const [position, type, trigger, size, filled, collateral, action] = cells.map(c => clean(c.innerText));
      const match = /^([A-Z][A-Z0-9]{0,11}) (Long|Short)$/.exec(position);
      if (!match || type !== 'Limit Close Open' || !trigger.startsWith('$') || !money(trigger) ||
          action !== 'Cancel' || !/^0(?:\.0+)? USDC \$0(?:\.0+)? at trigger price$/.test(collateral)) return null;
      const coin = match[1], side = match[2].toLowerCase(), id = coin + ':' + side;
      const owner = view.candidates.find(row => row.coin === coin && row.side === side);
      const buttons = all(cells[0], 'button');
      const units = /^\$([\d,.]+) ([\d,.]+) ([A-Z][A-Z0-9]{0,11})$/.exec(size);
      const zero = /^\$0(?:\.0+)? 0(?:\.0+)? ([A-Z][A-Z0-9]{0,11})$/.exec(filled);
      if (!owner || used.has(id) || buttons.length !== 1 || !visible(buttons[0]) || off(buttons[0]) ||
          clean(buttons[0].innerText) !== coin || clean(buttons[0].textContent) !== coin ||
          !units || !money(units[1]) || !money(units[2]) || units[3] !== coin ||
          money(units[2]) > Number(owner.sizeBase) || zero?.[1] !== coin) return null;
      used.add(id);
      keys.push([id, trigger, size, filled].join(':'));
    }
    return keys.sort().join('|');
  }

  // Jupiter sometimes omits the count. Search only the active tab's smallest
  // enclosing order list. A hidden empty panel elsewhere is not evidence.
  function emptyOrders(doc, orders) {
    for (let box = orders.parentElement; box && box !== doc.body; box = box.parentElement) {
      const text = clean(box.innerText);
      const headings = 'Type Trigger Price Order Size Filled Size';
      if (!text.includes(headings)) continue;
      if (!visible(box) || /\b(?:loading|connect|cancel)\b/i.test(text) ||
          all(box, '.perps-order-table-row, [role="row"], tbody tr, [aria-busy="true"], [role="progressbar"]').some(visible)) return false;
      const sections = text.split(headings);
      return sections.length === 2 && /^(?:Collateral )?No (?:open )?orders\.?$/i.test(clean(sections[1]));
    }
    return false;
  }

  // Funding can settle between two reads of one check, so the collateral of
  // an open position has to be readable but not constant. An order on another
  // coin moves the free USDC, which matters only to a new entry.
  function sameAccount(a, b) {
    return a?.parts && b?.parts && a.wallet === b.wallet && a.inspect === b.inspect && a.orderEvidence === b.orderEvidence
      && ['side', 'input', 'range', ...(a.position ? [] : ['balance'])].every(key => a.parts[key] === b.parts[key])
      && samePosition(a.position, b.position);
  }

  async function verifiedAccount(doc, symbol, valid, starting = false, held = null) {
    // Jupiter can replace the header while hydrating. Until the first
    // complete read, a failed attempt may retry with the remounted control.
    if (starting) compactControls.delete(doc);
    const before = inspectLive(doc, symbol, false, starting, held);
    const orders = before.inspect;
    if (!orders) return before;
    const positions = positionsTab(doc);
    const refused = before.orderCount ? { reason: 'open_orders', orders: before.orderCount } : { reason: 'orders_unverified' };
    const sameLabel = text => before.orderCount ? openCount.exec(clean(text))?.[1] === String(before.orderCount)
      : clean(text) === 'Open Orders';
    const usable = node => node?.type === 'button' && visible(node) && !off(node) && !node.matches(':disabled');
    const samePage = () => valid(before.parts.side) && before.wallet === walletState(doc).wallet &&
      usable(positions) && usable(orders) && positionsTab(doc) === positions && orders.isConnected && positions.isConnected;
    const sameCount = () => sameLabel(orders.innerText) && sameLabel(orders.textContent) &&
      orders.getAttribute('aria-busy') !== 'true';
    if (!samePage() || !sameCount()) return refused;
    orders.click();
    let consecutive = 0, failed = false, listKey = null;
    const selected = () => orders.getAttribute('aria-selected') === 'true' && positions.getAttribute('aria-selected') === 'false';
    for (let i = 0; i < 12 && consecutive < 2; i++) {
      await sleep(100);
      if (!samePage()) return refused;
      // A fill during the tab switch invalidates the read. Return to
      // Positions on this same page so a held position can be read again.
      if (!sameCount()) break;
      if (accountReadFailed(doc)) { failed = true; break; }
      const key = selected() && (before.orderCount ? limitCloses(doc, before) : emptyOrders(doc, orders));
      if (listKey && key !== listKey) break;
      if (key) { listKey = key; consecutive++; }
    }
    if (!selected()) return refused;
    const checkedAt = Date.now();
    positions.click();
    if (failed) return { reason: 'account_read_failed' };
    if (consecutive < 2) return refused;
    for (let i = 0; i < 12; i++) {
      await sleep(100);
      if (!samePage() || !sameCount()) return refused;
      const next = inspectLive(doc, symbol);
      if (next.reason === 'positions_unverified') continue;
      if (next.reason === 'account_read_failed') return next;
      if (!sameAccount(before, next)) return refused;
      return { ...next, checkedAt, listKey };
    }
    return refused;
  }

  function verifiedStill(checked, now) {
    if (!sameAccount(checked, now)) return false;
    if (!now.inspect) return true; // The explicit count and any TP/SL evidence were checked again.
    if (!checked.listKey) return false;
    // Confirmation dialogs prevent another tab switch. Only the exact list
    // just verified before Quick close is usable during that short interval.
    const age = Date.now() - checked.checkedAt;
    return Number.isSafeInteger(age) && age >= 0 && age < 4000;
  }

  function liveEdit(doc, target) {
    return Boolean(compactControls.get(doc)?.node.contains?.(target)
      || target?.closest?.('.perps-position-table-row, [aria-label="Collateral amount"], [aria-label="Leverage"]')
      || formParts(doc)?.root?.contains(target));
  }

  // One order at most. Only the isolated receiver holds the authorization
  // predicate and knows which prior amount it wrote on this same document.
  async function openLive(doc, request, { valid, permit, owns, wrote, wait = sleep }) {
    const { symbol, side, wallet, collateral, reference } = request;
    const amount = typeof collateral === 'string' && ticketAmount.test(collateral) ? Number(collateral) : 0;
    const refused = reason => ({ clicked: false, reason });
    if (!['long', 'short'].includes(side) || !(amount > 0 && amount <= 100) ||
        !Number.isFinite(reference) || reference <= 0) return refused('invalid_request');
    if (opening || closing) return refused('page_busy');
    opening = true;
    try {
      const first = await verifiedAccount(doc, symbol, valid);
      if (first.reason) return refused(first.reason);
      if (!valid() || first.wallet !== wallet || first.position || !owns(first.parts.input)) return refused('page_changed');
      const { balance } = first.parts;
      if (balance < amount) return refused('collateral_unavailable');
      if (first.parts.side !== side) {
        const radio = first.parts[side];
        if ((radio.type === 'submit' && radio.form) || off(radio) || radio.matches(':disabled')) return refused('side_disabled');
        radio.click();
        for (let i = 0; i < 30; i++) {
          await wait(50);
          if (!valid()) return refused('page_changed');
          if (formParts(doc)?.side === side && valid(side)) break;
        }
      }
      const fresh = () => {
        if (!valid(side)) return null;
        const view = inspectLive(doc, symbol);
        const { parts, position, wallet: current } = view;
        return parts && !position && current === wallet && parts.side === side && parts.balance === balance &&
          first.orderEvidence === view.orderEvidence && first.inspect === view.inspect ? parts : null;
      };
      const form = fresh();
      if (!form || !owns(form.input)) return refused('page_changed');
      const { input, range } = form;
      const same = parts => parts?.input === input && parts.range === range && parts.leverage === 10;
      if (form.leverage !== 10) {
        setDraftField(doc, range, '10');
        await wait(150);
        if (!same(fresh()) || !owns(input)) return refused('page_changed');
      }
      setDraftField(doc, input, collateral);
      wrote(input, amount);
      const check = parts => same(parts) && ticketAmount.test(input.value) && Number(input.value) === amount;
      const readyToPress = parts => range.getAttribute('aria-valuetext') === '10x' &&
        parts.notional >= amount * 9 && parts.notional <= amount * 10 + 0.01 &&
        Math.abs(parts.notional / parts.units / reference - 1) <= 0.02 &&
        !off(parts.submit) && !parts.submit.matches(':disabled');
      let ready;
      for (let i = 0; i < 15; i++) {
        await wait(100);
        const parts = fresh();
        if (!check(parts)) return refused('page_changed');
        if (readyToPress(parts) && parts.submit === ready) {
          const verified = await verifiedAccount(doc, symbol, valid);
          if (!valid(side) || verified.wallet !== wallet || verified.position || !check(verified.parts) ||
              first.orderEvidence !== verified.orderEvidence || first.listKey !== verified.listKey ||
              verified.parts.submit !== ready || !readyToPress(verified.parts)) return refused('page_changed');
          if (!await permit('submit')) return refused('session_stopped');
          // A same-count replacement can be invisible on the Positions tab.
          // Check the actual rows again after a worker round trip.
          const final = verified.orderCount ? await verifiedAccount(doc, symbol, valid) : inspectLive(doc, symbol);
          const last = final.parts;
          if (!valid(side) || !verifiedStill(verified, final) || (verified.orderCount && final.listKey !== verified.listKey) ||
              !check(last) || last.submit !== ready ||
              !readyToPress(last)) return refused('page_changed');
          ready.click();
          return { clicked: true };
        }
        ready = readyToPress(parts) ? parts.submit : null;
      }
      return refused('submit_unavailable');
    } finally {
      opening = false;
    }
  }

  // A dedicated page cannot have hosted another trade or an in-flight draft.
  // Stop never restores those capabilities. A new grant needs a new tab.
  function reserveLive(doc) {
    if (reserved.has(doc) || opening || closing || asked || lastOpenMs !== -Infinity || clicks.size || reviewed.has(doc)) return null;
    reserved.add(doc);
    return Object.freeze({
      read: (symbol, valid, starting, held) => verifiedAccount(doc, symbol, valid, starting, held),
      check: (symbol, verified, confirming) => {
        const next = inspectLive(doc, symbol, confirming);
        return verifiedStill(verified, next) ? next : null;
      },
      open: (request, options) => openLive(doc, request, options),
      close: (row, authorizeConfirm) => closePosition(doc, row, { authorizeConfirm, access: liveAccess }),
    });
  }

  globalThis.__smtPerpsBridge = Object.freeze({
    money, leverageOf, parseRow, readPositions, closePosition, readOrderForm, openPosition, stageTicket,
    liveEdit, walletState, reserveLive, liveReserved: doc => reserved.has(doc),
  });
})();
