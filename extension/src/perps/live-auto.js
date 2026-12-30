/** A live session is a temporary grant from one dashboard or monitor document.
 * It and its bound venue tab drive the loop. On worker loss the on-disk record
 * blocks new grants, but can never authorize a press or resume a session.
 * While the same worker lives, a confirmed position with no request in flight
 * keeps its approved exits through sleep or an outage. Entries never do. */
import { readPositionNews } from './position-news.js';
import { positionNews, matchesOpening, monitorEntryDeadline, newMonitorSignal, perpsEntryBlock, perpsRoute, perpsRuntimeReady, validatePerpsSession } from '../core/risk.js';
import { apiCode, apiIssue, apiReasons, apiRequest, canRecheck } from './gum-api.js';
import { monitorMarket, readExitPrices, readSnapshot, readMinutes } from './market.js';
import { MARKETS } from './model.js';
import { closedIndicators, RULE_BY_ID, SYMBOLS } from './portfolio-signals.js';
import { liveSignal, exitReason, matchesEntry, samePosition, validPosition, monitorDeadline, monitorPlan, entryStatus } from './live-strategy.js';
import { createOrderLog } from './order-log.js';

// Releases before 0.72 kept one record for all coins under this exact key.
export const CHECKPOINT = 'perpsLiveCheckpoint';
const CONFIRM_MS = 90000;
const DASHBOARD = 'src/perps/portfolio.html';
const ACTIVITY = 'src/perps/activity.html';
const MONITOR = 'src/ui/paper-monitor.html';
const entryUrl = s => 'https://jup.ag/perps/' + (s.exitOnly?.side ?? s.opening?.side ?? 'long') + '/USDC-' + s.symbol;
const PAGE_TIMEOUT = 12000;
// A price and an account read must describe the same moment. Each request
// allows 12 s, so a larger difference means sleep or a suspended worker.
const READ_MAX_AGE = 20000;
// After a wake or a reconnect Jupiter can show an empty table for a while.
const GONE_MS = 30000;
// An open tab with nothing in it to answer has crashed or left Jupiter. The
// document that held the session does not come back.
const AWAY_MS = 60000;
// A page that keeps refusing an exit may not take the focus more often.
const REFOCUS_MS = 30000;
// A press needs its tab in front. One that takes longer than this is stuck, and
// an exit on another coin takes over.
const TURN_MS = 5000;
// The page answers these before any press and keeps running the session.
const RECHECK = new Set(['page_changed', 'page_busy', 'wallet_unverified']);
const CHECK = 'Inspect Jupiter positions, orders and wallet requests before continuing.';
const OFF = { phase: 'off', message: '' };
const safeTime = n => Number.isSafeInteger(n) && n > 0;
const state = (s, phase, message) => Object.assign(s, { phase, message });
const entryLabel = signal => signal?.replace(/^(Long|Short) · expired$/, '$1 entry window ended');
function summary(s) {
  const { id, phase, symbol, rule, entries, used, collateral, entryDeadline, message } = s;
  const selection = s.market ? { market: s.market, planId: s.planId } : {};
  return { id, phase, symbol, rule, ...selection, entries, used, collateral, entryDeadline,
    ...(s.newsExits ? { newsExits: true } : {}),
    ...(s.entryDays && { entryDays: s.entryDays }),
    ...(s.exitOnly && { exitsOnly: true }),
    ...(s.apiSession ? { route: 'api' } : {}),
    confirmedEntries: s.confirmedEntries, diagnostic: s.diagnostic,
    message: s.accountWarning || message, recovery: phase === 'blocked' };
}

function validProfile(s, monitor) {
  if (!monitor) return s.market === undefined && s.planId === undefined &&
    SYMBOLS.includes(s.symbol) && RULE_BY_ID.has(s.rule);
  return typeof s.symbol === 'string' && monitorMarket(s.market)?.symbol === s.symbol &&
    typeof s.rule === 'string' && /^[a-zA-Z0-9_.:-]{1,96}$/.test(s.rule) &&
    typeof s.planId === 'string' && /^[0-9a-f]{32}$/.test(s.planId);
}

function priceExit(s, quote, rule, nowMs) {
  if (!s.position) return null;
  // JLP supplies ordered Pyth samples, so a recovery before the latest
  // observation cannot erase a stop or target. The venue row has no fill
  // timestamp. Only replay samples since first confirmation of ownership.
  const since = Math.max(s.confirmedAt, nowMs - 20000);
  for (const point of quote.points ?? []) {
    if (point.time <= s.cursor.time || point.time * 1000 < since || point.time >= quote.mark.time) continue;
    const reason = exitReason(s.position, rule, point.price, 0);
    if (reason) return { reason, point };
  }
  const reason = exitReason(s.position, rule, quote.mark.price, 0);
  if (reason) return { reason, point: quote.mark };
  if (s.market && nowMs >= s.opened + rule.hold * 1000) return { reason: 'holding time reached' };
  return null;
}

function checkpoint(s) {
  // Never persist page capabilities, wallet labels, DOM contents or balances.
  const record = summary(s);
  if (s.apiSession) record.apiSession = s.apiSession;
  if (s.intent) record.intent = { ...s.intent };
  if (s.position) record.holding = { side: s.position.side, entry: s.position.entry, opened: s.opened,
    sizeBase: s.position.sizeBase };
  else if (s.exitOnly) record.holding = s.exitOnly;
  return record;
}

function matchesCheckpoint(s, saved) {
  const expected = checkpoint(s);
  return ['id', 'symbol', 'rule', 'market', 'planId', 'apiSession', 'phase', 'entries', 'used', 'collateral',
    'confirmedEntries', 'entryDays', 'entryDeadline', 'exitsOnly', 'newsExits']
    .every(key => saved?.[key] === expected[key]) &&
    Object.entries(expected.intent).every(([key, value]) => saved.intent?.[key] === value) &&
    (expected.holding ? saved.holding?.side === expected.holding.side && saved.holding?.entry === expected.holding.entry
      : !Object.hasOwn(saved, 'holding'));
}

export const hints = {
  position_mismatch: 'The position no longer matches the reviewed holding. Exit monitoring is off.',
  wallet_disconnected: 'Use Connect Wallet at the top of the new Jupiter tab.',
  wallet_unverified: 'Cannot read the wallet button in the new Jupiter tab. If connected, keep the account label visible.',
  wallet_ambiguous: 'Multiple wallet controls are visible in the new Jupiter tab. Check the selected account.',
  wallet_changed: 'The connected Jupiter wallet changed.',
  existing_positions_and_orders: 'This coin has a position and the account has open orders.',
  existing_positions: 'This coin already has an open position.',
  open_orders: 'Jupiter shows open orders. An order may belong to this coin.',
  positions_unverified: 'Jupiter has not shown a complete Positions table.',
  position_unlisted: 'Jupiter redrew its wallet button and lists no position for this coin.',
  compact_layout: 'Jupiter hides the table in narrow views. Undock DevTools or widen the Jupiter tab to 1440 pixels.',
  account_read_failed: 'Jupiter could not load positions or orders. Check the selected Perps account.',
  orders_unverified: 'Waiting to verify open orders on Jupiter.',
  collateral_unavailable: 'Check available USDC on Jupiter.',
  page_changed: 'The Jupiter page changed.',
  order_form_not_found: 'The Jupiter order form is unavailable.',
  invalid_form: 'Cannot verify the amount or leverage controls.',
  extra_options: 'Extra order options are selected.',
  amount_not_empty: 'The Jupiter amount changed outside live auto.',
  dialog_open: 'A Jupiter dialog is open.',
  mode_not_market: 'The Jupiter form must be in Market mode.',
  side_mismatch: 'The order side does not match the dedicated tab.',
  submit_unavailable: 'Jupiter did not show a verified 10× order quote and enabled trade button.',
  side_disabled: 'Jupiter disabled the selected side.',
  other_position: 'Multiple positions are listed for the selected coin.',
  page_busy: 'The Jupiter tab is still working on an earlier check.',
};

// The only descriptions of a failure that reach storage or a page. The raw
// exception can hold a tab, token or URL, so it never leaves the catch.
const failures = {
  gap: 'The computer slept or Chrome suspended the extension.',
  late: 'The computer slept or Chrome suspended the Jupiter tab during a check.',
  silent: 'The Jupiter tab did not answer. Keep it visible so Chrome does not suspend it.',
  unreachable: 'Chrome could not reach the Jupiter tab.',
  permission: 'Chrome could not check the trading permission.',
  storage: 'Chrome could not save the session record.',
  startup: 'Chrome could not open the dedicated Jupiter tab.',
  unknown: 'A check failed unexpectedly.',
};
const failed = cause => Object.assign(new Error(failures[cause]), { cause });
const WAIT = 'Waiting for an order on another coin to finish before a new entry.';
const PAUSED = ' Exit monitoring is paused until the same wallet and position are verified again.';
// Only a confirmed position with no request in flight can outlast a gap.
const held = s => Boolean(s.position && !s.intent);

export function createPerpsAuto({ runtime, tabs, windows, storage, configStore, monitorSignal, gumApi, news = readPositionNews,
  now = Date.now, uuid = () => crypto.randomUUID(), snapshot = readSnapshot, exitPrices = readExitPrices, minutes = readMinutes,
  key = CHECKPOINT, log = createOrderLog(storage, now, hints), others = () => [], uptime = () => performance.now() }) {
  let current, pending, stopping, last = OFF;
  // Until then the order of an ended session may still confirm. Uptime cannot
  // jump, unlike the clock.
  let confirmBy = 0;
  const keyCoin = key.slice(CHECKPOINT.length + 1);
  // Only display fields survive a stopped session in this worker. Never
  // retain the tab binding, grant, account, feed or order in the journal.
  let history;
  function record(s) {
    const { id, phase, message } = summary(s);
    if (history?.id !== id) history = { id, events: [] };
    const previous = history.events.at(-1);
    if (previous?.phase !== phase || previous.message !== message) {
      history.events.push({ at: now(), phase, message });
      if (history.events.length > 40) history.events.shift();
    }
    const rule = s.market ? s.observed : RULE_BY_ID.get(s.rule);
    const levels = s.frame?.[rule?.kind];
    history.detail = {
      lastTick: s.lastTick, lastAccount: s.lastAccount, mark: s.lastMark,
      interval: rule?.step ?? rule?.interval, boundary: s.frame?.boundary ?? rule?.boundary, signalAt: rule?.at,
      upper: levels?.upper, lower: levels?.lower, signal: s.market ? rule?.signal : entryLabel(s.cursor.signal),
      ...(rule?.kind === 'pullback' && s.frame && { pullback: s.frame.pullbackDetails }),
      entry: rule?.entry, side: rule?.side, sl: rule?.sl, tp: rule?.tp,
      hold: rule?.hold, onFlat: rule?.onFlat,
      position: s.position && { side: s.position.side, entry: s.position.entry, opened: s.opened },
      events: history.events,
    };
  }

  async function activity() {
    const attempts = await log.read();
    const { id, phase, symbol, market, rule, entries, used, confirmedEntries, diagnostic, entryDeadline, exitsOnly, message } = await status();
    const detail = id && history?.id === id ? history.detail : {};
    return { phase, symbol, market, rule, entries, used, entryDeadline, ...(exitsOnly && { exitsOnly }), message, ...detail,
      confirmedEntries, diagnostic, attempts, logWarning: log.warning };
  }
  const active = s => current === s && !s.cancelled;
  const fromMonitor = sender => sender.url?.split('#')[0] === runtime.getURL(MONITOR);
  // A pending exits-only request names a saved record and no market yet.
  const owner = (s, sender) => sender.tab.id === s.source && sender.documentId === s.document &&
    (s === pending || Boolean(s.market) === fromMonitor(sender));
  const dashboard = sender => sender?.id === runtime.id && sender.frameId === 0 &&
    Number.isInteger(sender.tab?.id) && Boolean(sender.documentId) &&
    (sender.url?.split('#')[0] === runtime.getURL(DASHBOARD) || fromMonitor(sender));

  async function status(sender) {
    const value = await sessionStatus(sender);
    return log.warning ? { ...value, logWarning: true } : value;
  }

  const readable = saved => Boolean(saved && typeof saved.id === 'string' && saved.id &&
    validProfile(saved, Boolean(saved.market)) && (!keyCoin || saved.symbol === keyCoin));

  // The coin this session or its unresolved record belongs to. Null means none.
  // An empty string means a record that names no coin, so any coin may be affected.
  async function coin() {
    const running = current?.symbol ?? pending?.symbol;
    if (running) return running;
    const data = await storage.get(key);
    if (current) return current.symbol;
    if (!Object.hasOwn(data, key)) return null;
    return keyCoin || (readable(data[key]) ? data[key].symbol : '');
  }

  async function sessionStatus(sender) {
    const running = () => ({ ...summary(current),
      ...(current.newsStatus ? { newsStatus: current.newsStatus } : {}), ...(sender ? { owner: owner(current, sender) } : {}) });
    if (current) return running();
    const data = await storage.get(key);
    if (current) return running();
    if (!Object.hasOwn(data, key)) return last;
    const saved = data[key];
    if (!readable(saved)) {
      // Its key lets the owner clear a record that has no usable identifier.
      return { id: key, phase: 'blocked', recovery: true, message: 'Invalid live checkpoint. ' + CHECK, ...(keyCoin && { symbol: keyCoin }) };
    }
    const blocked = summary({ ...saved, phase: 'blocked',
      message: saved.phase === 'blocked' ? saved.message : 'Interrupted live session. ' + CHECK });
    // Review is read-only and never creates a grant. Recheck all evidence at start.
    if (sender && fromMonitor(sender)) {
      const recovery = await exitEvidence(saved);
      if (current) return running();
      if (recovery) blocked.exitReview = recovery.review;
    }
    return blocked;
  }

  async function page(s, action, extra = {}, expires = now() + PAGE_TIMEOUT) {
    // A frozen renderer may never answer. The content script and each
    // worker permit also enforce the deadline if a late request arrives.
    const remaining = expires - now();
    if (!(remaining > 0 && remaining <= PAGE_TIMEOUT)) throw failed('late');
    let timer;
    try {
      const result = await Promise.race([
        tabs.sendMessage(s.tab, { type: 'perpsLiveSession', action, token: s.token,
          symbol: s.symbol, expires, ...extra }, { frameId: 0 }).catch(() => { throw failed('unreachable'); }),
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(failed('silent')), remaining);
        }),
      ]);
      if (now() >= expires) throw failed('late');
      return result;
    } finally {
      clearTimeout(timer);
    }
  }

  async function save(s) {
    record(s);
    try { await storage.set({ [key]: checkpoint(s) }); }
    catch { throw failed('storage'); }
  }

  // Keep the approved exits of a held position, but act on nothing until a
  // later check has read the page again. The grant stays in this worker only.
  function pause(s, why) {
    s.newsAnchor = null;
    s.gap = Math.min(s.lastTick, now());
    s.reverse = null;
    s.flatAt = null;
    s.cursor.missing = true;
    s.accountWarning = why + PAUSED;
    record(s);
  }

  async function interrupted(s, cause) {
    if (!active(s)) return stopping;
    if (!held(s)) return finish(s, 'Monitoring interrupted. ' + failures[cause] + ' Live auto stopped.');
    if (cause === 'unreachable') {
      const tab = await tabs.get(s.tab).catch(() => null);
      if (!active(s)) return stopping;
      if (!tab || tab.discarded) {
        return finish(s, tab ? 'Chrome unloaded the dedicated Jupiter tab.' : 'The dedicated Jupiter tab closed.', { stopCode: 'tab_closed' });
      }
      s.awayAt ??= now();
      if (now() - s.awayAt >= AWAY_MS) return finish(s, 'The dedicated Jupiter tab crashed or left Jupiter.', { stopCode: 'tab_closed' });
    } else s.awayAt = null;
    pause(s, failures[cause]);
  }

  // Discarding either tab destroys the document that holds the session.
  // This is a request to Chrome, never a condition for monitoring. Sessions on
  // several coins can share one monitor tab.
  function keepLoaded(s, keep = true) {
    for (const id of [s.tab, s.source]) {
      if (!Number.isInteger(id) || (!keep && others().some(o => o.uses(id)))) continue;
      try { void tabs.update(id, { autoDiscardable: !keep })?.catch(() => {}); }
      catch { /* Not supported here. */ }
    }
  }

  // Chrome runs the timers of a long hidden tab once a minute. The page needs
  // several short waits to verify and press, and the wallet may prompt there.
  function toFront(s) {
    s.frontAt = now();
    try {
      void tabs.update(s.tab, { active: true })?.then(tab => windows?.update?.(tab.windowId, { focused: true })).catch(() => {});
    } catch { /* The page still enforces the deadline of this request. */ }
  }

  // Two unconfirmed orders could spend the same collateral.
  const mustWait = () => others().some(o => o.ordering());

  function finish(s, message, { uncertain = Boolean(s.intent || s.position || s.exitOnly), stopCode = 'interrupted' } = {}) {
    if (!active(s)) return stopping;
    s.cancelled = true;
    if (s.intent) {
      if (s.askedAt) confirmBy = s.askedAt + CONFIRM_MS;
      const end = { user: 'stopped', venue_stopped: 'stopped', disabled: 'disabled',
        dashboard_closed: 'tab_closed', tab_closed: 'tab_closed', confirmation_timeout: 'timeout',
        request_unconfirmed: 'unconfirmed' };
      log.finish(s, end[stopCode] ?? 'interrupted');
    }
    s.accountWarning = '';
    state(s, uncertain ? 'blocked' : 'stopped', message + (uncertain ? ' ' + CHECK : ''));
    record(s);
    // Revoke in the venue document immediately, including during UI hydration.
    // Only a fixed reason code goes to the site. Checkpoint text stays in the extension.
    if (Number.isInteger(s.tab)) void page(s, 'stop', { stopCode }).catch(() => {});
    keepLoaded(s, false);
    stopping = (async () => {
      try {
        if (uncertain) await save(s);
        else await storage.remove(key);
        last = { ...summary(s), stopCode };
      } catch {
        last = { phase: 'blocked', recovery: true, message: 'Could not save stop status. ' + CHECK };
      } finally {
        current = null;
      }
      return last;
    })();
    return stopping;
  }

  async function authorized(s) {
    const [settings, contexts, limits] = await Promise.all([
      configStore.getRuntime(), runtime.getContexts({ documentIds: [s.document] }), configStore.get('limits', null),
    ]).catch(() => { throw failed('permission'); });
    if (!active(s)) return false;
    const valid = contexts.some(c => c.documentId === s.document && c.tabId === s.source && c.frameId === 0);
    if (valid && perpsRuntimeReady(settings, s.generation, limits)) return true;
    if (!valid) await finish(s, 'The owning tab closed or reloaded.', { stopCode: 'dashboard_closed' });
    else await finish(s, 'Trading permission was revoked.', { stopCode: 'disabled' });
    return false;
  }

  // A single confirmed monitor entry, never an ambiguous press or a position
  // found by scanning the account. Older checkpoints need the owner's exact
  // base quantity. The original clock comes from the order log.
  async function exitEvidence(saved) {
    const h = saved?.holding;
    if (!h || saved.intent || !['holding', 'blocked', 'starting'].includes(saved.phase) ||
        !validProfile(saved, true) || !Number.isSafeInteger(saved.used) || saved.used < 1 ||
        saved.used > saved.entries || saved.confirmedEntries !== saved.used ||
        !['long', 'short'].includes(h.side) || !Number.isFinite(h.entry) || h.entry <= 0 ||
        !safeTime(saved.entryDeadline) || !monitorSignal) return null;
    try { validatePerpsSession({ ...saved, confirmed: true }); } catch { return null; }
    // The last attempt on this coin decides. A close refused before permission
    // pressed nothing, and an order on another coin cannot change this one.
    const latest = (await log.read()).find(row => row.symbol === saved.symbol &&
      (row.action !== 'close' || row.events.at(-1)?.code !== 'refused'));
    if (latest?.action !== 'open' || latest.events.at(-1)?.code !== 'opened' || latest.side !== h.side ||
        latest.rule !== saved.rule || latest.at > now() || latest.at >= saved.entryDeadline ||
        latest.at < saved.entryDeadline - (saved.entryDays ?? 1) * 86400000 ||
        (h.opened !== undefined && h.opened !== latest.at)) return null;
    const s = await observation(saved);
    const contract = monitorMarket(saved.market);
    if (!monitorDeadline(saved, s, now()) || s.planId !== saved.planId || s.on_flat !== false ||
        ![s.stop, s.target].every(n => Number.isFinite(n) && n > 0 && n < 1) ||
        !Number.isSafeInteger(s.hold) || s.hold <= 0 || !safeTime(latest.at + s.hold * 1000) ||
        (contract.venue === 'GUM' && !/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(s.address ?? ''))) return null;
    const plan = { sl: s.stop * 100, tp: s.target * 100, hold: s.hold, onFlat: false, bar: s.bar,
      interval: s.interval, address: s.address, feed: contract.feed };
    return { plan, review: { side: h.side, entry: h.entry, opened: latest.at, sl: plan.sl, tp: plan.tp,
      hold: plan.hold, sizeBase: h.sizeBase } };
  }

  async function reviewExit(args) {
    const saved = (await storage.get(key))[key], x = args.exitOnly;
    const proof = saved && saved.id === args.id && await exitEvidence(saved);
    const base = x?.sizeBase;
    if (!proof || args.confirmed !== true || !x || typeof base !== 'string' || base.length > 24 ||
        !/^(?:0|[1-9]\d*)(?:\.\d+)?$/.test(base) || !(Number(base) > 0) ||
        !['entry','side','opened','sl','tp','hold'].every(k => x[k] === proof.review[k])) return null;
    const sizeBase = base.includes('.') ? base.replace(/0+$/, '').replace(/\.$/, '') : base;
    const amount = Number(saved.collateral), exposure = Number(sizeBase) * x.entry;
    if ((!saved.apiSession && exposure < amount * 9) || exposure > amount * 10 + 0.01 ||
        (proof.review.sizeBase !== undefined && proof.review.sizeBase !== sizeBase)) return null;
    const exitOnly = { entry: x.entry, side: x.side, opened: x.opened, sizeBase };
    return { saved, exitOnly, plan: proof.plan };
  }

  async function start(sender, args, request) {
    const resume = args.exitOnly !== undefined;
    const recovery = resume && !current && fromMonitor(sender) && await reviewExit(args);
    if (resume && !recovery) throw new Error('Cannot verify the interrupted holding. Check Jupiter.');
    if (resume) args = { ...recovery.saved, confirmed: true };
    const { symbol, rule, entries, collateral, confirmed } = args;
    const monitor = fromMonitor(sender);
    validatePerpsSession(args);
    if (!validProfile(args, monitor)) throw new Error('Choose a Perps profile on this page.');
    const venue = monitor ? monitorMarket(args.market).venue : MARKETS[symbol].venue;
    // Old exit-only records stay on their original account and transport.
    const route = perpsRoute(resume ? (args.apiSession ? 'api' : 'page') :
      (args.route ?? 'api'), venue);
    if (route === 'api' && !gumApi) throw new Error('The local GUM API host is unavailable.');
    if (monitor && typeof monitorSignal !== 'function') throw new Error('The live strategy monitor is unavailable.');
    if (current || (!resume && (await status()).recovery)) return;
    const [source, settings, limits] = await Promise.all([
      tabs.get(sender.tab.id), configStore.getRuntime(), configStore.get('limits', null),
    ]);
    if (!sender.tab.active || !source.active || source.pendingUrl || request.cancelled ||
        source.url?.split('#')[0] !== runtime.getURL(monitor ? MONITOR : DASHBOARD)) {
      last = { phase: 'stopped', message: 'Start from the active dashboard or monitor tab.' };
      return;
    }
    if (!perpsRuntimeReady(settings, settings?.stopGeneration, limits)) {
      last = { phase: 'stopped', message: 'Trading disabled. Check the emergency stop.' };
      return;
    }
    const started = now();
    if (!safeTime(started)) throw new Error('Invalid clock.');
    if (resume && JSON.stringify((await storage.get(key))[key]) !== JSON.stringify(recovery.saved)) return;
    if (request.cancelled || current) return;
    const entryDeadline = resume ? args.entryDeadline : monitorEntryDeadline(args, started);
    const s = current = {
      id: uuid(), token: uuid(), symbol, rule, entries, collateral, confirmed, used: 0, confirmedEntries: 0, started, entryDeadline,
      opening: args.opening,
      // Recovery never inherits an additional authorization from disk.
      newsExits: !resume && args.newsExits === true,
      ...(args.entryDays && { entryDays: args.entryDays }),
      ...(resume ? { exitOnly: recovery.exitOnly, plan: recovery.plan, used: args.used, confirmedEntries: args.confirmedEntries,
        opened: recovery.exitOnly.opened, observed: { ...recovery.plan, side: recovery.exitOnly.side } } : {}),
      ...(monitor ? { market: args.market, planId: args.planId } : {}),
      source: sender.tab.id, document: sender.documentId, generation: settings.stopGeneration,
      phase: 'starting', message: 'Opening the dedicated Jupiter tab. Keep both tabs open.',
      cursor: { time: 0, boundary: 0, spent: 0 }, lastTick: started,
    };
    if (route === 'api') {
      s.apiSession = resume ? args.apiSession : s.id;
      s.bound = true;
      s.message = 'Checking the GUM API account and market.';
      await save(s);
      if (active(s)) keepLoaded(s);
      return;
    }
    await save(s);
    if (!active(s)) return;
    const url = entryUrl(s);
    const tab = await tabs.create({ active: true, windowId: source.windowId, url });
    if (!Number.isInteger(tab?.id) || tab.id === s.source) throw new Error('Invalid Jupiter tab.');
    s.tab = tab.id;
  }

  // The next tick verifies the page again after each layout change. Nothing
  // here touches the monitor window or changes zoom for the Jupiter site.
  async function fitTable(s, width) {
    if (s.fitTried || !Number.isInteger(width) || width <= 0 || width >= 1440) return false;
    const dedicated = tab => active(s) && tab.id === s.tab && tab.status === 'complete' && !tab.pendingUrl &&
      (!tab.url || tab.url === entryUrl(s));
    try {
      const zoom = await tabs.getZoom(s.tab);
      const fit = Math.floor(zoom * width / 1460 * 100) / 100;
      // Chrome can omit tab.url. The token-bound reader just verified
      // the route and must verify it again after any layout change.
      if (!Number.isFinite(fit) || fit >= zoom || !dedicated(await tabs.get(s.tab))) return false;
      // Move the existing bound tab at most once if fitting it in place
      // would make the wallet and order details too small to review.
      if (fit < 0.75) {
        if (s.moved || !windows?.create) return false;
        s.moved = true;
        await windows.create({ tabId: s.tab, focused: true, state: 'maximized' });
        return true;
      }
      s.fitTried = true;
      await tabs.setZoomSettings(s.tab, { mode: 'automatic', scope: 'per-tab' });
      const settings = await tabs.getZoomSettings(s.tab);
      if (settings.scope !== 'per-tab' || !dedicated(await tabs.get(s.tab))) return false;
      await tabs.setZoom(s.tab, fit);
      return true;
    } catch {
      // The layout hint stays visible if Chrome or its zoom policy refuses.
      return false;
    }
  }

  async function press(s, action, reason, price, side, until, retry, newsEvidence) {
    if (!active(s)) return;
    if (s.exitOnly && action !== 'close') return finish(s, 'Exit-only session cannot open a position.');
    // An exit gives another coin's press its turn, but never waits for an order
    // to confirm.
    if (action === 'open' && mustWait()) {
      s.message = WAIT;
      return;
    }
    if (action === 'close' && others().some(o => now() - o.live()?.sentAt < TURN_MS)) {
      // A news exit must qualify again at the next fresh mark.
      if (!newsEvidence) s.due = { ...s.due, reason, at: now() };
      s.message = 'Exit due: ' + reason + '. Another coin is sending an order. Trying again.';
      return;
    }
    const expires = Math.min(now() + PAGE_TIMEOUT, until);
    if (expires - now() < 1000) return;
    s.intent = { action, price, side, reason, at: now(), expires };
    if (newsEvidence) s.intent.news = JSON.stringify(newsEvidence);
    s.sentAt = s.intent.at;
    s.due = null;
    log.begin(s, newsEvidence);
    if (newsEvidence) log.add(s, 'news_exit');
    if (action === 'open') s.used++;
    state(s, action === 'open' ? 'opening' : 'closing', reason +
      (s.apiSession ? ' · Checking the GUM API order.' : ' · Check Jupiter for a wallet prompt.'));
    try { await save(s); }
    catch (error) { log.finish(s, 'checkpoint_failed'); throw error; }
    if (!await authorized(s)) return;
    if (now() >= expires || now() < s.intent.at) {
      log.finish(s, 'expired');
      return finish(s, 'Order deadline passed.');
    }
    if (s.apiSession) return submitApi(s);
    const fields = action === 'open' ? { side, collateral: s.collateral, reference: price } : { position: s.position };
    if (!retry || s.hidden) toFront(s);
    // Round-trip back to this worker immediately before each funded press.
    // A service worker replacement cannot inherit the ephemeral grant.
    s.grant = { id: uuid(), stage: action === 'open' ? 'submit' : 'quick' };
    // From here on the order may exist, whatever the reply says.
    s.askedAt = uptime();
    let result, authorizedClick;
    try {
      result = await page(s, action, { wallet: s.wallet, ...fields, permit: s.grant.id, generation: s.generation }, expires);
      authorizedClick = s.grant.stage === null || (action === 'close' && s.grant.stage === 'confirm');
    } catch {
      log.add(s, 'no_reply');
      return finish(s, 'The Jupiter tab did not acknowledge the ' + action + ' request. No retry.', { stopCode: 'request_unconfirmed' });
    } finally {
      s.grant = s.sentAt = null;
    }
    if (!active(s)) return;
    if (authorizedClick && result?.ok === true && result.clicked === true) log.add(s, 'clicked');
    log.observe(s, result);
    if (result?.ok === false && typeof result.reason === 'string' && Object.hasOwn(hints, result.reason)) {
      log.add(s, 'page_' + result.reason);
    }
    // A definite refusal before this worker released the one-use permit
    // cannot have clicked. Lost replies and all post-permit failures stay locked.
    if (action === 'open' && !authorizedClick && result?.ok === false && result.clicked === undefined &&
        typeof result.reason === 'string' && Object.hasOwn(hints, result.reason)) {
      log.finish(s, 'refused');
      s.intent = null;
      s.used--;
      return finish(s, hints[result.reason] + ' No order was submitted.', { stopCode: result.reason });
    }
    // The same refusal of an exit must not cost the position its exits. It
    // stays due and goes out on the next check that reads the account.
    if (action === 'close' && !authorizedClick && result?.ok === false && result.clicked === undefined && RECHECK.has(result.reason)) {
      log.finish(s, 'refused');
      s.intent = null;
      if (!newsEvidence) s.due = { reason, at: now(), refused: true };
      state(s, 'holding', 'Exit due: ' + reason + '. Nothing was sent. ' + hints[result.reason] +
        ' Trying again. Close it on Jupiter if this message stays.');
      return save(s);
    }
    if (!authorizedClick || result?.ok !== true || result.clicked !== true) {
      if (!authorizedClick) log.add(s, 'denied');
      return finish(s, 'No confirmed response to the ' + action + ' request. No retry.', { stopCode: 'request_unconfirmed' });
    }
    // A click is not a fill. Only fresh reads can advance the session.
    s.message = 'Waiting for Jupiter to confirm the ' + action + '. No automatic retry.';
  }

  async function submitApi(s) {
    const intent = s.intent;
    const valid = () => active(s) && s.intent === intent && now() >= intent.at && now() < intent.expires;
    let stage = 0, declined, finished = false;
    const refuse = code => { declined = code; return false; };
    const approve = async step => {
      if (finished || step !== stage + 1 || step > 2) return false;
      if (!valid()) return refuse('gum_intent_expired');
      if (s.market && intent.action === 'open') {
        const reason = await signalIssue(s, intent);
        if (reason) return refuse(reason);
      }
      if (finished || !await authorized(s)) return false;
      if (!matchesCheckpoint(s, (await storage.get(key))[key])) return refuse('gum_checkpoint_changed');
      if (finished || !valid()) return refuse('gum_intent_expired');
      stage = step;
      log.add(s, step === 1 ? 'api_signed' : 'api_send');
      if (step === 2) s.askedAt = uptime();
      return true;
    };
    const result = await gumApi(apiRequest(s, intent.action), approve).catch(() => null);
    finished = true;
    s.sentAt = null;
    if (!active(s)) return;
    if (stage !== 2) {
      let code = declined ?? apiCode(result);
      if (canRecheck(code)) {
        const saved = (await storage.get(key))[key];
        if (!active(s)) return;
        if (!matchesCheckpoint(s, saved)) code = 'gum_checkpoint_changed';
      }
      log.add(s, code);
      log.finish(s, 'refused');
      s.intent = null;
      if (intent.action === 'open') s.used--;
      const why = apiReasons[code] + ' No order sent.';
      if (canRecheck(code) && (s.position || now() < s.entryDeadline) && now() >= intent.at &&
          await authorized(s) && active(s)) {
        // Re-evaluate on a later observation. Never replay the order or
        // recycle a spent crossover. A touched protective exit stays due.
        if (s.position && !intent.news) s.due = { reason: intent.reason, at: now() };
        state(s, s.position ? 'holding' : 'waiting', why + ' Checking again with fresh data.');
        return save(s);
      }
      return finish(s, why);
    }
    // A lost reply can still have created an order. Reconcile the same
    // persisted intent on later ticks. There is no second publish path.
    if (result?.ok && result.pending) log.add(s, 'api_pending');
    else log.add(s, result?.error ? apiCode(result) : 'gum_permission_only');
    s.message = 'Checking GUM order history and the position. No automatic retry.';
  }

  async function signalIssue(s, intent) {
    const signal = await observation(s);
    if (!monitorDeadline(s, signal, now())) return 'gum_signal_unavailable';
    const plan = monitorPlan(s, signal);
    return matchesOpening(s, signal) && newMonitorSignal(s.closedAt, signal) &&
      plan && signal.side === intent.side &&
      signal.address === s.plan.address && Object.keys(plan).every(key => plan[key] === s.plan[key])
      ? null : 'gum_signal_changed';
  }

  async function permit(s, sender, { id, stage }) {
    const g = s.grant, intent = s.intent;
    const matches = () => active(s) && pending && g && s.grant === g && intent && g.id === id &&
      g.stage === stage && Boolean(stage) && sender.documentId &&
      (!s.pageDocument || s.pageDocument === sender.documentId) &&
      now() >= intent.at && now() < intent.expires;
    if (!matches()) return { permitted: false };
    if (s.market && intent.action === 'open') {
      // Rendering the final order can outlast a study refresh. Read the
      // exact row again before releasing the one-use click permission.
      if (sender.url !== 'https://jup.ag/perps/' + intent.side + '/USDC-' + s.symbol) return { permitted: false };
      if (await signalIssue(s, intent) || !matches()) return { permitted: false };
    }
    if (!await authorized(s)) return { permitted: false };
    const saved = (await storage.get(key))[key];
    if (!matches() || !matchesCheckpoint(s, saved)) return { permitted: false };
    s.pageDocument = sender.documentId;
    g.stage = stage === 'quick' ? 'confirm' : null;
    log.add(s, stage);
    return { permitted: true };
  }

  async function reconcile(s, account) {
    const row = account.position;
    if (s.exitOnly && !s.position && !s.intent) {
      const h = s.exitOnly;
      if (!validPosition(row, s.symbol) || row.entry !== h.entry || row.side !== h.side || row.sizeBase !== h.sizeBase) {
        await finish(s, hints.position_mismatch);
        return false;
      }
      s.position = row;
      s.confirmedAt = now();
      state(s, 'holding', 'Exit-only monitoring active.');
      await save(s);
      return active(s);
    }
    if (s.intent) {
      // Only the native journal can attest a settled close. A late match
      // can finish reconciliation but can never enable another entry.
      const expired = now() - s.intent.at > CONFIRM_MS;
      if (expired && s.apiSession && s.intent.action === 'close' && account.verified === 'close' && row === null) {
        s.endAfterClose = true;
      } else if (expired) {
        // Surface a late match without restarting automation past its deadline.
        if (s.intent.action === 'open' && row && matchesEntry(row, s)) {
          log.finish(s, 'late_match');
          await finish(s, 'Matching position seen at timeout. Automated exits are off. No retry.', { stopCode: 'confirmation_timeout' });
          return false;
        }
        if (s.intent.action === 'open') log.add(s, row ? 'changed' : 'no_position');
        else log.add(s, !row ? 'late_flat' : samePosition(row, s.position) ? 'still_open' : 'changed');
        await finish(s, 'Jupiter has not confirmed the request. No retry.', { stopCode: 'confirmation_timeout' });
        return false;
      }
      if (s.intent.action === 'open') {
        if (row === null) { log.add(s, 'no_position'); return false; }
        if (!matchesEntry(row, s)) {
          log.add(s, 'changed');
          await finish(s, 'The listed position does not match the requested trade.');
          return false;
        }
        log.finish(s, 'opened');
        s.confirmedEntries++;
        s.position = row;
        s.opened = s.intent.at;
        s.resumed = null;
        s.confirmedAt = now();
        s.intent = null;
        state(s, 'holding', 'Watching ' + row.side + ' from ' + row.entryText + '.');
      } else {
        if (row !== null) {
          s.flatAt = null;
          if (!samePosition(row, s.position)) {
            log.add(s, 'changed');
            await finish(s, 'Position changed during close.');
          } else log.add(s, 'still_open');
          return false;
        }
        // One empty frame can be a re-render. Require two independent reads.
        if (!s.flatAt) { s.flatAt = now(); log.add(s, 'first_flat'); }
        if (now() - s.flatAt < 1000) return false;
        s.flatAt = null;
        log.finish(s, 'closed');
        const newsClosed = Boolean(s.intent.news);
        s.newsAnchor = null;
        s.newsStatus = null;
        s.intent = null;
        s.position = null;
        if (s.endAfterClose || newsClosed || s.exitOnly || s.used >= s.entries || now() >= s.entryDeadline) {
          await finish(s, 'Position closed. Session complete.', { uncertain: false, stopCode: 'complete' });
          return false;
        }
        if (s.market) s.closedAt = now();
        state(s, 'waiting', 'Position closed. Waiting for a fresh signal.');
      }
      await save(s);
    } else if (s.position && row === null) {
      // The owner can close by hand. Nothing here asked for a close, so this
      // needs a longer absence than the two reads after a requested one.
      s.flatAt ??= now();
      if (now() - s.flatAt >= GONE_MS) {
        await finish(s, 'Jupiter no longer lists the position. Session complete. Automated exits are off.', { uncertain: false, stopCode: 'complete' });
      } else s.message = 'Position not listed on Jupiter. Checking again.';
      return false;
    } else if (s.position ? !samePosition(row, s.position) : row !== null) {
      await finish(s, 'Position changed. Exit monitoring stopped. No close attempted.', { uncertain: true });
      return false;
    } else s.flatAt = null;
    return active(s);
  }

  async function observation(s) {
    const { market, rule, planId, position } = s;
    let timer;
    try {
      return await Promise.race([
        monitorSignal({ market, rule, planId, ...(position ? { side: position.side, opened: s.plan.bar } : {}) }),
        new Promise(resolve => { timer = setTimeout(resolve, 5000); }),
      ]);
    } catch {
      // The next heartbeat can check again. No guessed signal on disconnect.
      return null;
    } finally {
      clearTimeout(timer);
    }
  }

  async function monitorStep(s, account, quote, fresh, close) {
    const { market, planId, position } = s;
    const { mark } = quote;
    const watching = position && 'Watching ' + position.side + ' from ' + position.entryText + '.';
    s.cursor.time = mark.time;
    // A missing native host cannot disable the approved price and time exits.
    if (position && !s.plan.on_flat) {
      if (s.observed) s.observed.signal = 'Watching price and time exits only.';
      s.message = watching;
      return;
    }
    const signal = await observation(s);
    if (!active(s)) return;
    const deadline = monitorDeadline(s, signal, now());
    const contract = monitorMarket(market);
    const matching = contract.venue === 'JLP' ||
      (typeof signal?.address === 'string' && /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(signal.address) &&
       (position ? signal.address === s.plan.address :
         signal.address === quote.long?.address && signal.address === quote.short?.address));
    if (!fresh() || !deadline || mark.time < signal.bar + signal.interval || !matching) {
      if (s.observed) s.observed.signal = 'Signal unavailable.';
      s.message = position ? 'Watching price and time exits. Signal unavailable.' : 'Waiting for a current monitor signal and matching market.';
      return;
    }
    if (position) {
      // A new ranking cannot change the approved strategy, side or exits.
      if (s.observed) {
        s.observed.boundary = signal.bar + signal.interval;
        s.observed.at = signal.at;
        s.observed.signal = signal.lost === true ? 'Signal lost' : signal.lost === false ? 'Signal retained' : 'Unavailable';
      }
      if (signal.lost === true && signal.bar > s.plan.bar) return close('signal lost');
      s.message = signal.lost === false ? watching : 'Watching price and time exits. Signal unavailable.';
      return;
    }
    if (signal.planId !== planId) return finish(s, 'The selected plan changed. Review it again before trading.');
    if (!matchesOpening(s, signal)) return finish(s, 'The selected opening is no longer active. No trade sent.');
    if (!newMonitorSignal(s.closedAt, signal)) {
      s.message = 'Position closed. Waiting for a new signal after the confirmed exit.';
      return;
    }
    s.observed = {
      entry: typeof signal.entry === 'string' ? signal.entry.slice(0, 300) : undefined,
      side: signal.side, signal: entryStatus(signal), at: signal.at, interval: signal.interval, boundary: signal.bar + signal.interval,
      sl: signal.stop * 100, tp: signal.target * 100, hold: signal.hold, onFlat: signal.on_flat,
    };
    const plan = monitorPlan(s, signal);
    if (!plan) {
      s.message = signal.eligible === true && signal.tradable !== false
        ? 'Waiting for verified entry and exit settings.' : entryStatus(signal);
      return;
    }
    const reason = perpsEntryBlock(s, account, quote, contract, signal.side, now());
    if (reason) {
      s.message = reason;
      return;
    }
    const until = Math.min(deadline, s.entryDeadline, Math.floor(mark.time * 1000) + 20000);
    if (until - now() < 1000) {
      s.message = 'Waiting for a fresh signal before placing the order.';
      return;
    }
    s.plan = { ...plan, address: signal.address, feed: contract.feed };
    return press(s, 'open', 'Selected ' + signal.side + ' signal', mark.price, signal.side, until);
  }

  async function tick(s) {
    const at = now();
    const gap = !safeTime(at) || at < s.lastTick || at - s.lastTick > 75000;
    if (gap && safeTime(at) && at > s.lastTick && s.apiSession && s.intent?.action === 'close' && s.position) {
      // Keep only the read path for this close. No restart, no new grant.
      s.endAfterClose = true;
      log.add(s, 'gum_gap');
    } else if (gap) {
      if (!safeTime(at) || !held(s)) return finish(s, 'Clock or monitoring interrupted.');
      pause(s, failures.gap);
      s.awayAt = null;
    }
    if ((!gap && at - s.lastTick < 3000) || !await authorized(s)) return;
    s.lastTick = at;
    if (!s.bound) {
      if (at - s.started > 60000) return finish(s, s.needsFocus
        ? 'The Jupiter tab did not receive focus. Keep it in front during startup.' : 'Jupiter did not finish loading.');
      const tab = await tabs.get(s.tab);
      if (!active(s) || tab.status !== 'complete' || tab.pendingUrl) return;
      const result = await page(s, 'bind', s.exitOnly ? { exitOnly: s.exitOnly } : {});
      if (!active(s)) return;
      if (result?.reason === 'focus_required' && result.ok === false) {
        s.needsFocus = true;
        s.message = 'Bring the dedicated Jupiter tab to the front to finish startup. No new entries.';
        return;
      }
      if (result?.ok !== true || result.bound !== true) return finish(s, 'Cannot bind the dedicated Jupiter tab.');
      s.bound = true;
      keepLoaded(s);
    }
    let account;
    try {
      account = s.apiSession ? await gumApi(apiRequest(s, 'read')) : await page(s, 'read', { readAt: at });
    }
    catch (error) { log.add(s, 'read_failed'); throw error; }
    if (!active(s)) return;
    if (s.apiSession) {
      if (!account?.ok || !/^[a-f0-9]{64}$/.test(account.wallet ?? '') ||
          (s.plan && s.plan.address !== account.address) || (s.intent && account.verified !== s.intent.action)) {
        if (s.intent) {
          s.flatAt = null;
          log.add(s, apiCode(account));
        }
        if (s.intent && now() - s.intent.at <= CONFIRM_MS && account?.error !== 'gum_order_cancelled') {
          s.message = apiIssue(account) + ' Awaiting fill and position verification. No retry.';
          return;
        }
        if (!s.intent && !s.position && !s.exitOnly && canRecheck(apiCode(account)) &&
            now() < s.entryDeadline && now() - (s.lastAccount ?? s.started) < 60000) {
          s.message = apiIssue(account) + ' No order sent. Checking the account again.';
          return;
        }
        if (held(s) && !['gum_account_changed', 'gum_position_changed'].includes(account?.error)) {
          pause(s, apiIssue(account));
          return;
        }
        return finish(s, apiIssue(account) + (s.intent ? ' Check GUM history. No retry.' : ' No order sent.'));
      }
      if (!s.position && !s.intent && !s.exitOnly) {
        if (account.position !== null) return finish(s, 'An existing ' + s.symbol + ' position blocks API entry.');
        if (!Number.isFinite(account.balance) || account.balance < Number(s.collateral))
          return finish(s, 'Insufficient free USDC in the GUM API account. No order sent.');
      }
    }
    s.awayAt = null;
    s.hidden = account?.hidden === true;
    const readAt = now();
    log.observe(s, account);
    if (account?.ok !== true || typeof account.wallet !== 'string' || !account.wallet) {
      s.cursor.missing = true;
      s.reverse = null;
      const stopCode = Object.hasOwn(hints, account?.reason) ? account.reason : 'account_unavailable';
      const unlisted = held(s) && stopCode === 'position_unlisted';
      s.flatAt = unlisted ? s.flatAt ?? at : null;
      log.add(s, stopCode === 'account_unavailable' ? 'no_account' : 'page_' + stopCode);
      if (s.intent && now() - s.intent.at > CONFIRM_MS) {
        return finish(s, 'Order outcome is unknown. No retry.', { stopCode: 'confirmation_timeout' });
      }
      const why = hints[stopCode] ?? 'Jupiter account unavailable.';
      if (s.exitOnly && stopCode === 'position_mismatch') return finish(s, why, { stopCode });
      if (s.phase === 'starting' && stopCode === 'compact_layout' && await fitTable(s, account.width)) {
        s.accountWarning = 'Fitting the Positions table in the dedicated Jupiter tab. Checking the account again.';
        return;
      }
      if (s.phase === 'starting' && ['existing_positions_and_orders', 'existing_positions', 'open_orders'].includes(account?.reason)) {
        const problems = [];
        if (stopCode !== 'open_orders') problems.push('A position is already open for ' + s.symbol + '.');
        if (stopCode !== 'existing_positions') problems.push(hints.open_orders);
        return finish(s, problems.join(' ') + ' Nothing was changed.', { stopCode });
      }
      if (held(s)) {
        // An empty table next to an unproven account never completes a session.
        if (['wallet_changed', 'page_changed'].includes(stopCode) || (unlisted && at - s.flatAt >= GONE_MS)) {
          return finish(s, why, { stopCode });
        }
        // A document without this session's token answers every read this way.
        // Ask twice, because a clock correction can also expire one request.
        const lost = account?.reason === 'session_unavailable';
        if (lost && s.lost) return finish(s, 'The dedicated Jupiter tab reloaded or stopped monitoring.', { stopCode: 'venue_stopped' });
        s.lost = lost;
        s.accountWarning = why + PAUSED;
        return;
      }
      if (s.wallet && ['wallet_unverified', 'wallet_disconnected', 'wallet_ambiguous', 'wallet_changed', 'page_changed'].includes(account?.reason) ||
          at - (s.lastAccount ?? s.started) > 60000) return finish(s, why, { stopCode });
      // Preserve any pending order's confirmation message across a temporary pause.
      s.accountWarning = why + (s.position ? ' Exit monitoring is interrupted.' : ' No new entries.');
      return;
    }
    if (s.wallet && account.wallet !== s.wallet) {
      log.add(s, 'wallet_changed');
      return finish(s, 'The connected wallet changed.', { stopCode: 'wallet_changed' });
    }
    s.wallet = account.wallet;
    s.lastAccount = at;
    s.lost = false;
    if (s.intent && s.accountWarning) log.add(s, 'account_restored');
    s.accountWarning = '';
    const rule = s.market ? s.plan : RULE_BY_ID.get(s.rule);
    await decide(s, account, at, rule, readAt);
    if (!active(s) || s.apiSession) return;
    // Only the completed check knows what to show. A slow banner must never
    // delay reconciliation, authorize a press or cause an order retry.
    const label = (s.market ? s.rule : rule.name) + ' · ' + (s.accountWarning || s.message);
    void page(s, 'report', { readAt: at, label }).catch(() => {});
  }

  async function decide(s, account, at, rule, readAt) {
    if (!await reconcile(s, account) || !active(s)) return;
    if (!s.position && at >= s.entryDeadline) return finish(s, s.opening
      ? 'The selected opening expired. No trade sent.' : s.entryDays ? 'The entry window ended.' : 'The 24-hour session ended.',
    { stopCode: 'complete' });
    if (s.phase === 'starting') state(s, 'waiting', 'Checking closed candles.');
    if (s.gap && held(s)) {
      // The same wallet and position are verified again. Bring the record up
      // to date, then ignore every price from before the gap. After a clock
      // correction the original fill time can be in the future.
      await save(s);
      if (!active(s)) return;
      s.confirmedAt = Math.max(Math.min(s.confirmedAt, now()), s.gap);
      s.resumed = s.gap;
      s.gap = null;
    }

    const abort = AbortSignal.timeout(12000);
    // Opening terms can be unavailable while a held position still has
    // a usable price. Reversals must get full terms after confirmed flat.
    const read = s.position ? exitPrices : snapshot;
    const quote = await read(s.symbol, abort, s.market, s.plan).catch(() => null);
    if (!active(s)) return;
    if (now() < readAt || now() - readAt > READ_MAX_AGE) return interrupted(s, 'gap');
    const mark = quote?.mark;
    const fresh = () => Number.isFinite(mark?.time) && mark.time > 0 && Number.isFinite(mark.price) && mark.price > 0 &&
      mark.time * 1000 >= now() - 20000 && mark.time * 1000 <= now() + 5000;
    if (!fresh()) {
      s.cursor.missing = true;
      s.reverse = null;
      s.message = s.position ? 'No fresh price. Check the position on Jupiter now.' : 'Waiting for a current market price.';
      return;
    }
    // Even within the freshness window an old tick can arrive after a
    // newer tick. Never let it trigger a stop or target on a held position.
    if (mark.time <= s.cursor.time || (s.position && mark.time * 1000 < (s.resumed ?? s.opened))) {
      s.message = s.position ? 'Waiting for a newer price. Check the position on Jupiter.' : 'Waiting for a newer price.';
      return;
    }
    // An exit from an observed price does not depend on indicator history.
    s.lastMark = { price: mark.price, time: mark.time };
    const close = (reason, retry) => press(s, 'close', reason, mark.price, s.position.side, Math.floor(mark.time * 1000) + 20000, retry);
    // A touched stop, a spent signal or an ended hold stays due while the
    // page cannot take the close. After an outage the current price decides.
    if (s.position && s.due && now() - s.due.at <= 75000) {
      if (s.due.refused && s.hidden && now() - s.frontAt < REFOCUS_MS) return;
      s.cursor.time = mark.time;
      return close(s.due.reason, s.due.refused);
    }
    const protection = s.position && priceExit(s, quote, rule, now());
    if (protection) {
      // Do not convert a protective close into a reversal on the same
      // breakout when the venue eventually reports the position flat.
      s.reverse = null;
      s.cursor.time = mark.time;
      if (!s.market) s.cursor.protectiveMarks = protection.point === mark ? [mark] : [protection.point, mark];
      s.cursor.missing = true;
      return close(protection.reason);
    }
    if (s.position && !s.exitOnly) {
      // News never waits on I/O and cannot preempt an existing stop or target.
      const decision = positionNews(news(), { symbol: s.symbol, side: s.position.side,
        opened: s.confirmedAt / 1000, mark, now: now() / 1000, enabled: s.newsExits, anchor: s.newsAnchor });
      s.newsAnchor = decision.anchor;
      s.newsStatus = (s.newsExits ? 'News exits on · ' : 'News watch only · ') + decision.message;
      if (decision.close && decision.evidence.expires * 1000 - now() >= 1000) {
        s.reverse = null;
        s.cursor.missing = true;
        s.cursor.time = mark.time;
        return press(s, 'close', 'News exit · ' + decision.evidence.title, mark.price,
          s.position.side, Math.floor(decision.evidence.expires * 1000), false, decision.evidence);
      }
    }
    if (s.market) return monitorStep(s, account, quote, fresh, close);
    const end = Math.floor(mark.time / rule.step) * rule.step;
    if (s.frame?.boundary !== end) {
      const from = end - rule.step * 32;
      const bars = await minutes(s.symbol, from, end, abort).catch(() => null);
      if (!active(s)) return;
      // All studies use closed bars. Only the breakout comparison varies
      // between ticks in the same interval. Retry incomplete frames.
      s.frame = closedIndicators(bars, mark.time, rule.step);
    }
    if (!fresh()) {
      s.cursor.missing = true;
      s.reverse = null;
      s.message = 'Stale quote after loading candles. Waiting for a new price.';
      return;
    }
    // Reading a signal spends it. Leave it unread until an entry can go out. The
    // first reading after a start or a gap only synchronizes and cannot trade.
    if (!s.position && s.cursor.time && !s.cursor.missing && mustWait()) {
      s.message = WAIT;
      return;
    }
    const signal = liveSignal(s.cursor, rule, mark, s.frame, now());
    if (s.cursor.missing) s.reverse = null;
    if (s.position) {
      const reason = exitReason(s.position, rule, mark.price, signal.direction);
      if (reason) {
        if (signal.eligible) s.reverse = signal;
        return close(reason);
      }
      s.message = 'Watching ' + s.position.side + ' from ' + s.position.entryText + ' · ' + entryLabel(signal.message);
      return;
    }
    const candidate = s.reverse && signal.eligible && now() < s.reverse.until &&
      signal.currentSide === s.reverse.direction ? s.reverse : signal;
    s.reverse = null;
    s.message = entryLabel(signal.message);
    if (!candidate.eligible || !candidate.direction) return;
    const side = candidate.direction === 1 ? 'long' : 'short';
    const reason = perpsEntryBlock(s, account, quote, MARKETS[s.symbol], side, now());
    if (reason) {
      s.message = reason;
      return;
    }
    const until = Math.min(candidate.until, s.entryDeadline, Math.floor(mark.time * 1000) + 20000);
    const { address, feed } = quote[side];
    s.plan = { address, feed };
    return press(s, 'open', 'New ' + side + ' signal', mark.price, side, until);
  }

  // This is intentionally not a queue. Discard concurrent heartbeat requests
  // and let a stop invalidate a pending read or press without waiting for it.
  function stop(message = 'Live auto stopped. No position was closed by Stop.', stopCode = 'disabled') {
    if (pending) pending.cancelled = true;
    return current ? finish(current, message, { stopCode }) : status();
  }

  async function command(sender, args) {
    const { action } = args;
    if (action === 'status' && sender?.id === runtime.id && sender.frameId === 0 &&
        Number.isInteger(sender.tab?.id) && sender.documentId && sender.url?.split('#')[0] === runtime.getURL(ACTIVITY)) {
      return activity();
    }
    // The venue can only open fixed extension pages. Derive the contract from
    // the actual tab, without accepting a strategy or authority from the site.
    if (['activity', 'opportunities'].includes(action) && sender?.id === runtime.id && sender.frameId === 0 &&
        Number.isInteger(sender.tab?.id) && /^https:\/\/jup\.ag\/perps(?:[/?#]|$)/.test(sender.url)) {
      const symbol = /^\/perps\/(?:long|short)\/(?:USDC|JupUSD)-([A-Z][A-Z0-9]{0,11})\/?$/.exec(new URL(sender.url).pathname)?.[1];
      const page = action === 'activity' ? ACTIVITY + (symbol ? '#session=' + symbol : '')
        : MONITOR + (symbol ? '#trade?coin=' + symbol : '#opportunities');
      await tabs.create({ url: runtime.getURL(page), windowId: sender.tab.windowId });
      return { opened: true };
    }
    const venue = current && sender?.id === runtime.id && sender.frameId === 0 &&
      Number.isInteger(current.tab) && sender.tab?.id === current.tab && sender.url?.startsWith('https://jup.ag/perps/');
    if (action === 'permit') return venue && current.bound ? permit(current, sender, args) : { permitted: false };
    const pulse = venue && current.bound && action === 'tick';
    if (!(pulse || (venue && action === 'stop')) && !dashboard(sender)) throw new Error('Open the Perps dashboard in its own tab.');
    if (action === 'stop') {
      if (!venue && (current || pending) && !owner(current || pending, sender)) return status(sender);
      return stop(undefined, venue ? 'venue_stopped' : 'user');
    }
    if (action === 'status' || pending || current?.cancelled) return status(sender);
    if (action === 'tick' && (!current || (!pulse && !owner(current, sender)))) return status(sender);
    if (!['start', 'tick', 'clear'].includes(action)) throw new Error('Unknown Perps live action.');
    if (action === 'start' && current) return status(sender);
    const request = { cancelled: false, source: sender.tab.id, document: sender.documentId, market: args.market, symbol: args.symbol, id: args.id };
    await run(action, request, async () => {
      if (action === 'start') await start(sender, args, request);
      else if (action === 'tick') await tick(current);
      else {
        const old = await status();
        if (current || !sender.tab.active || fromMonitor(sender) !== Boolean(old.market) ||
            !old.recovery || !args.id || args.id !== old.id || args.confirmed !== true) {
          throw new Error('Confirm reconciliation of the current session first.');
        }
        await storage.remove(key);
        last = OFF;
        confirmBy = 0;
        history = undefined;
      }
    });
    return status(sender);
  }

  async function run(action, request, work) {
    pending = request;
    try { await work(); }
    catch (error) {
      if (current && action !== 'clear') {
        await interrupted(current, Object.hasOwn(failures, error?.cause) ? error.cause : action === 'start' ? 'startup' : 'unknown');
      } else if (action !== 'tick') throw error;
    } finally {
      if (current && !current.cancelled) record(current);
      pending = null;
    }
  }

  // Chrome slows hidden tabs, so any live tab keeps every session checked. This
  // grants nothing. The check still needs the owning document and page.
  async function beat(backup = false) {
    if (!current || pending || current.cancelled) return;
    if (backup && now() - current.lastTick < 10000) return;
    const { source, document, market, symbol } = current;
    await run('tick', { cancelled: false, source, document, market, symbol }, () => tick(current));
  }

  function removed(id) {
    if (current && (current.tab === id || current.source === id)) void stop('A live session tab closed.', 'tab_closed');
  }
  tabs.onRemoved?.addListener(removed);
  const live = () => current && { id: current.id, symbol: current.symbol, tab: current.tab, sentAt: current.sentAt };
  return { command, stop, beat, coin, live, serves: dashboard,
    // An earlier worker may have sent an order that this one never saw.
    recall(saved) {
      if (saved?.intent) confirmBy = uptime() + CONFIRM_MS - Math.max(0, now() - saved.intent.at);
    },
    ordering: () => Boolean(current?.intent) || uptime() < confirmBy,
    uses: tab => Boolean(current) && !current.cancelled && current.source === tab,
    starting: () => pending, active: () => Boolean(current || pending) };
}
