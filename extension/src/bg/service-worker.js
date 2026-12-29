/**
 * MV3 service worker — the extension surface of the command registry.
 *
 * There is no long-lived process here. The worker is woken by an alarm, runs one
 * tick, and is free to die. Nothing may be held in module scope that the next
 * tick depends on: everything durable lives in IndexedDB or
 * chrome.storage.local, and the tick rebuilds its world from those plus the
 * venue's live state.
 *
 * `setInterval` would be the obvious way to schedule this and would be wrong —
 * the worker is terminated after ~30s idle and the timer dies with it.
 *
 * All message handling delegates to src/core/commands.js, the same registry the
 * CLI and HTTP API use. This file owns only what is genuinely Chrome-specific:
 * alarm scheduling, the badge, and message plumbing.
 */

import { Store, ConfigStore } from '../storage/store.js';
import { buildVenue, MODE, leverageFeasibility } from '../venues/index.js';
import { runCommand, COMMANDS, CommandError } from '../core/commands.js';
import { withStoreLock, enginePending } from '../core/engine.js';
import { checkForUpdate } from '../core/autoreload.js';
import { freshLiveWatches, UPDATE_WAITING_KEY } from '../core/live-watch.js';
import { isEnvelope, SoltuiTransportError, SOLTUI_ERROR } from '../core/soltui.js';
import { createNativeTransport } from './soltui-transport.js';
import { createZecAdvisory } from './zec-advisory.js';
import { createTicketRelay } from '../perps/portfolio-ticket.js';
import { createPerpsSessions } from '../perps/live-sessions.js';
import { createGumApi } from '../perps/gum-api.js';
import { createClassicAuto } from '../1000x/monitor-live.js';
import { exclusiveSessions, signalReader } from './monitor-sessions.js';
import { runPortfolio } from '../perps/portfolio-runner.js';
import { runZecAuto, ZEC_AUTO_ALARM } from '../perps/zec-runner.js';
import { DEFAULT_LIMITS } from '../core/risk.js';
import { RequestBudget } from '../jupiter/http.js';
import { makeSigner } from '../wallet/signer.js';
import { restorePaperVenue } from './paper-venue.js';
import { createLiveWindows } from './live-windows.js';
import { createJupiterIndicatorWindows } from './jupiter-indicator-window.js';
import { createJupiterScalpWindows } from './jupiter-scalp-window.js';
import { digest } from '../core/bot-manager.js';
import { OWNER_SOURCE_SCHEMA, OWNER_SOURCE_FILES } from '../core/owner-source.js';
import { controlRoomTransitions } from '../core/control-room.js';

const ALARM = 'solmargintrader-tick';
const MANAGER_ALARM = 'solmargintrader-manager';
const CONTROL_ROOM_ALARM = 'solmargintrader-control-room';
// Capture the resource baseline at worker startup, never lazily after a start.
// Fetch attests packaged resources, not the browser's internal ESM cache. Any
// subsequent resource change requires an actual extension reload before grants.
async function resourceSourceHash() {
  // A file that is being replaced on disk (an update, a git pull) makes the fetch throw, not just answer not-ok. Both
  // are the same condition and heal the same way, so both are reported with the one fixed message.
  try {
    const parts = await Promise.all(OWNER_SOURCE_FILES.map(async path => {
      const response = await platformFetch(chrome.runtime.getURL(path), { cache: 'no-store' });
      if (!response.ok) throw new Error('loaded browser source unavailable');
      return `${path}\0${await response.text()}`;
    }));
    return digest(`${OWNER_SOURCE_SCHEMA}\0${parts.join('\0')}`);
  } catch { throw new Error('loaded browser source unavailable'); }
}
let startupSource;
let sourceChanged = false;
async function loadedSourceHash({ revoke = true } = {}) {
  const baseline = await startupSource;
  if (sourceChanged || await resourceSourceHash() !== baseline) {
    sourceChanged = true;
    const state = revoke ? await configStore.get('browserManager', null) : null;
    if (state?.running) await configStore.set('browserManager', { ...state, running: false, generation: state.generation + 1 });
    throw new Error('browser source changed; extension reload required');
  }
  return baseline;
}

// Asks the soltui host once a minute whether the code on disk changed.
const BUILD_ALARM = 'solmargintrader-soltui-build';

// Re-reads holdings, the Aero scout, Top 5 and pool leads, and notifies on a
// better pool or strategy (src/core/alerts.js). Separate from the grid tick: it
// places nothing and runs whether or not the grid is armed.
const ALERT_ALARM = 'solmargintrader-alerts';

// Chrome clamps alarm periods; 30s is the floor on current versions. The engine
// records the ACTUAL wake delta so a clamp shows up in the UI instead of
// silently changing strategy behaviour.
const MIN_PERIOD_MINUTES = 0.5;

const configStore = new ConfigStore();

// One wrapper for the worker's lifetime: a bare `fetch` called off its global
// throws "Illegal invocation", and a fresh closure per message would defeat the
// pool cache, which keys on this function (src/market/pools.js).
const platformFetch = (...a) => fetch(...a);
startupSource = resourceSourceHash();
// Avoid unhandled rejection on environments without packaged-resource fetch.
startupSource.catch(() => {});
const budget = new RequestBudget({ maxPerWindow: 30, windowMs: 60_000 });
const nativeTransport = createNativeTransport();
const liveWindows = chrome.runtime.onConnect && chrome.windows && chrome.runtime.getURL
  ? createLiveWindows({ runtime: chrome.runtime, windows: chrome.windows,
    getURL: path => chrome.runtime.getURL(path) }) : null;
const jupiterIndicatorWindows = chrome.storage?.session && chrome.windows?.onRemoved && chrome.tabs?.onUpdated
  ? createJupiterIndicatorWindows({ runtime: chrome.runtime, storage: chrome.storage.session,
    windows: chrome.windows, tabs: chrome.tabs }) : null;
const jupiterScalpWindows = chrome.storage?.session && chrome.windows?.onRemoved && chrome.tabs?.onRemoved
  ? createJupiterScalpWindows({ runtime: chrome.runtime, storage: chrome.storage.session,
    windows: chrome.windows, tabs: chrome.tabs }) : null;
const ticketRelay = chrome.storage?.session && chrome.tabs?.create
  ? createTicketRelay({ runtime: chrome.runtime, storage: chrome.storage.session, tabs: chrome.tabs }) : null;
const liveDeps = chrome.storage?.local && chrome.tabs?.create && chrome.runtime?.getContexts
  ? { runtime: chrome.runtime, storage: chrome.storage.local, tabs: chrome.tabs, windows: chrome.windows, configStore,
    monitorSignal: signalReader(nativeTransport), gumApi: createGumApi(chrome.runtime) } : null;
const sessions = exclusiveSessions(liveDeps && createPerpsSessions(liveDeps), liveDeps && createClassicAuto(liveDeps));
const { perpsLive, classicLive } = sessions;
const browserUiStore = {};
const zecBrowser = createZecAdvisory({ configStore, runtime: chrome.runtime });
const zecDeps = { store: {}, zecBrowser };
const zecNativeRequest = async (name, args) => {
  try {
    const result = await runCommand({ name, args, deps: zecDeps });
    return { ok: true, result };
  } catch (error) {
    return error instanceof CommandError
      ? { ok: false, error: error.message, status: error.status }
      : { ok: false, error: 'Chrome Zec command failed.', status: 503 };
  }
};
const reconnectZec = () => zecBrowser.reconnect(zecNativeRequest);
const setZecEnabled = async enabled => ({ bridge: await zecBrowser.setEnabled(enabled, zecNativeRequest) });
reconnectZec().catch(() => {});


/**
 * Dependencies for the command registry, Chrome flavour.
 *
 * `passphrase` is never persisted: a full-auto session key can only be unsealed
 * while the user is present to supply it, which is the point.
 */
export async function chromeDeps({ passphrase, openStore = () => Store.open(), soltui = nativeTransport } = {}) {
  const store = await openStore();
  // Never construct command dependencies from a worker retired during the await.
  if (workerRetired()) throw new Error('Extension context invalidated.');
  return {
    store,
    configStore,
    budget,
    soltui,
    openControlRoom: (url) => chrome.tabs.create({ url }),
    extensionVersion: chrome.runtime.getManifest?.().version,
    loadedSourceHash,
    fetch: platformFetch,
    async buildVenue() {
      const config = await configStore.getConfig();
      const secrets = await configStore.get('secrets', {});
      const signer = await makeSigner({ mode: config.mode, passphrase });
      const venue = buildVenue({ config, signer, apiKey: secrets.apiKey, budget });
      return config.mode === MODE.DRY_RUN ? restorePaperVenue(venue, config, configStore) : venue;
    },
    clock: () => Date.now(),
    log: (e) => console[e.level === 'error' ? 'error' : 'warn']('[smt]', e.msg, e),
  };
}

/* ------------------------------------------------------------------- ticking -- */

async function runTick(reason) {
  const deps = await chromeDeps();
  const config = await configStore.getConfig();
  const manager = await configStore.get('browserManager', null);
  if (manager?.last_sequence > 0 && !manager.running && config.mode === MODE.DRY_RUN && !(await configStore.getRuntime()).armed) {
    return { errors: [], skipped: [{ reason: 'browser-paper-owner-stopped' }] };
  }

  // Refuse a config that claims leverage the venue cannot deliver, rather than
  // quietly trading unleveraged while the UI says 3x.
  const venue = await deps.buildVenue();
  const feasible = leverageFeasibility({
    venue,
    leverage: config.leverage,
    marginSource: config.marginSource,
  });
  if (!feasible.ok) {
    await deps.store.logEvent({ type: 'blocked', reason: feasible.reason });
    await setBadge('!', '#b91c1c');
    return { errors: [{ error: feasible.reason }] };
  }

  const result = await runCommand({ name: 'tick', args: {}, deps });
  await configStore.set('lastTick', { ...result, reason });
  await paintBadge(result);
  return result;
}

/** Alerts not yet acknowledged that are worth a look (modelled or backtest, not quoted leads). */
async function openAlertCount() {
  const [scan, acks] = await Promise.all([configStore.get('scan', null), configStore.get('alertAcks', [])]);
  const acked = new Set(Array.isArray(acks) ? acks : []);
  return (scan?.alerts ?? []).filter((a) => !acked.has(a.id) && a.severity !== 'info').length;
}

async function paintBadge(result) {
  if (result.errors?.length) return setBadge('!', '#b91c1c');
  // Called after lifecycle commands and scans with no tick in hand: an armed
  // grid's badge keeps showing the last tick's P&L, not a placeholder.
  if (result.pnl === undefined) result = { ...result, pnl: (await configStore.get('lastTick', null))?.pnl };
  const runtime = await configStore.getRuntime();
  if (runtime.killSwitch) return setBadge('OFF', '#b91c1c');
  if (!runtime.armed) {
    // The grid is not the point of the extension any more; with it idle, the
    // badge shows what needs the owner's attention instead.
    const open = await openAlertCount().catch(() => 0);
    return open ? setBadge(String(open), '#b45309') : setBadge('', '#6b7280');
  }
  const net = result.pnl?.totalNetUsd;
  if (net == null) return setBadge('•', '#2563eb');
  return setBadge(net >= 0 ? `+${net.toFixed(0)}` : net.toFixed(0), net >= 0 ? '#15803d' : '#b91c1c');
}

async function setBadge(text, color) {
  try {
    await chrome.action.setBadgeText({ text: String(text).slice(0, 4) });
    await chrome.action.setBadgeBackgroundColor({ color });
  } catch {
    /* the action API is unavailable in some contexts; the badge is cosmetic */
  }
}

async function rescheduleAlarm() {
  const config = await configStore.getConfig();
  const periodInMinutes = Math.max(MIN_PERIOD_MINUTES, (config.tickSeconds ?? 60) / 60);
  await chrome.alarms.clear(ALARM);
  await chrome.alarms.create(ALARM, { periodInMinutes });
  return periodInMinutes;
}

/** The alert scan follows prefs: its own interval, and no alarm at all when disabled. */
async function scheduleAlertAlarm({ soon = false } = {}) {
  const prefs = { alertsEnabled: true, alertIntervalMinutes: 60, ...(await configStore.get('prefs', {})) };
  await chrome.alarms.clear(ALERT_ALARM);
  if (prefs.alertsEnabled !== true) return null;
  const periodInMinutes = Math.min(1440, Math.max(15, Number(prefs.alertIntervalMinutes) || 60));
  await chrome.alarms.create(ALERT_ALARM, { periodInMinutes, delayInMinutes: soon ? 1 : periodInMinutes });
  return periodInMinutes;
}

/**
 * One alert scan. Notifies only for alerts that are new and unacknowledged, and
 * only for modelled or backtest alerts unless the owner asked for quoted leads.
 * The message is the alert's own title: it holds no address or balance detail
 * beyond what the dashboard shows.
 */
export async function runAlertScan({ notify = (alert) => showNotification(alert) } = {}) {
  const deps = await chromeDeps();
  const out = await runCommand({ name: 'scanAlerts', args: {}, deps });
  for (const alert of out.notify ?? []) {
    try { await notify(alert); } catch (err) { console.warn('[smt] notification failed', String(err?.message ?? err)); }
  }
  await paintBadge({ errors: [] });
  return out;
}

async function showNotification(alert) {
  if (!chrome.notifications?.create) return;
  await chrome.notifications.create(`smt-alert:${alert.id}`.slice(0, 500), {
    type: 'basic',
    iconUrl: chrome.runtime.getURL('icons/icon-128.png'),
    title: alert.kind === 'availability' ? 'Sol · Component health' : alert.severity === 'action' ? 'Better pool found' : alert.kind === 'strategy' ? 'Strategy alert' : 'Pool lead',
    message: String(alert.title).slice(0, 250),
    contextMessage: alert.kind === 'availability' ? 'Local managed-suite monitor' : alert.source === 'modelled' ? 'Modelled by the Aero scout' : alert.source === 'backtest' ? 'Backtest evidence' : 'Quoted by DefiLlama',
    priority: alert.severity === 'action' ? 2 : 0,
  });
}

/** Creating an alarm with an existing name replaces it, so this is idempotent. */
async function scheduleBuildAlarm() {
  await chrome.alarms.create(BUILD_ALARM, { periodInMinutes: 1, delayInMinutes: 1 });
}

/**
 * One pass of the auto-reload gate. See src/core/autoreload.js for the rules;
 * this only wires them to Chrome: the engine lock, the event log and
 * chrome.runtime.reload. Nothing in the log or the state is a secret: a hash
 * prefix, the mode and the armed flag.
 */
export async function runBuildCheck({
  soltui = nativeTransport, store, reload = () => chrome.runtime.reload(), hold, session = globalThis.chrome?.storage?.session, now = Date.now,
} = {}) {
  const target = store ?? (await Store.open());
  const log = async (event) => {
    try { await target.logEvent(event); } catch (err) {
      console.warn('[smt] could not log', event.type, String(err?.message ?? err));
    }
  };
  // Scalp windows watching a live position write heartbeats here (src/core/live-watch.js); a reload would close them.
  const live = session ? {
    liveWatches: async () => freshLiveWatches(await session.get(null), now()).length,
    markWaiting: async (info) => {
      const current = (await session.get(UPDATE_WAITING_KEY))?.[UPDATE_WAITING_KEY] ?? null;
      if (info === null) { if (current) await session.remove(UPDATE_WAITING_KEY); return; }
      const t = now(), same = current?.to === info.to;
      await session.set({ [UPDATE_WAITING_KEY]: { to: info.to, watches: info.watches, sinceMs: same ? current.sinceMs : t, lastMs: t } });
      // One event per waiting update, not one a minute.
      if (!same) await log({ type: 'auto-reload-waiting', to: info.to, watches: info.watches });
    },
  } : {};
  return checkForUpdate({
    ...live,
    deps: { soltui },
    state: configStore,
    // A dashboard holds replay/job state and unsaved forms. Reload only after it closes.
    pending: () => enginePending(target) + (soltui.busy?.() ? 2 : 0) + (sessions.active() ? 1 : 0),
    withLock: (operation) => withStoreLock(target, operation),
    reload,
    ...(hold ? { hold } : {}),
    logEvent: log,
    describe: async () => {
      const runtime = await configStore.getRuntime();
      return { armed: runtime.armed === true, killSwitch: runtime.killSwitch === true };
    },
  });
}

async function scheduleManagerAlarm() {
  if (!(await chrome.alarms.get?.(MANAGER_ALARM))) {
    await chrome.alarms.create(MANAGER_ALARM, { periodInMinutes: 0.5, delayInMinutes: 0.5 });
  }
}

const PORTFOLIO_ALARM = 'perps-portfolio-paper-10x';
async function schedulePaperAlarms() {
  for (const name of [ZEC_AUTO_ALARM, PORTFOLIO_ALARM]) {
    if ((await chrome.alarms.get?.(name))?.periodInMinutes !== MIN_PERIOD_MINUTES) {
      await chrome.alarms.create(name, { periodInMinutes: MIN_PERIOD_MINUTES, delayInMinutes: MIN_PERIOD_MINUTES });
    }
  }
}

function checkPortfolio() {
  return runPortfolio().catch(error => reportBackgroundFailure('perps-portfolio', error));
}

const workerId = chrome.runtime.id;
function workerRetired() {
  try { return !globalThis.chrome?.runtime || chrome.runtime.id !== workerId; }
  catch { return true; } // Chrome can invalidate bindings during a reload.
}

// Only known transport failures are deferrals. Never copy host messages, URLs
// or response bodies into the events log, or reinterpret arbitrary TypeErrors.
function pollIssue(operation, error) {
  if (operation === 'manager-poll' && error instanceof SoltuiTransportError) {
    if (error.code === SOLTUI_ERROR.TIMEOUT) return 'SolTUI native host timed out. Check the manager status.';
    if (error.code === SOLTUI_ERROR.FAILED) return 'SolTUI native host unavailable. Check the host installation and browser permissions.';
  }
  if (operation !== 'zec-paper') return null;
  switch (error?.code) {
    case 'market_context_lost': return 'Chrome could not verify GUM access. Check the extension status.';
    case 'market_permission_required': return 'Allow site access to api.gum.ag in Chrome extension settings.';
    case 'market_network_unavailable': return 'GUM market data unreachable. Check the network connection.';
    case 'market_http_error': return 'The GUM market request returned an HTTP error.';
    case 'market_response_invalid': return 'GUM returned unreadable market data.';
  }
  if (error?.message === 'GUM mark, funding or maintenance fields are unavailable.') return 'GUM terms are missing or stale. Waiting for a fresh snapshot.';
  return null;
}

// Startup and an alarm may arrive together. Share only scheduled work, never
// retry a control, and report each outage once until success or a new cause.
function scheduledPoll(operation, poll) {
  let pending, lastIssue;
  async function run() {
    if (workerRetired()) return;
    try {
      const result = await poll();
      lastIssue = null;
      return result;
    } catch (error) {
      if (workerRetired() || error?.message === 'Extension context invalidated.') return;
      const reason = pollIssue(operation, error);
      if (!reason) {
        lastIssue = null;
        return reportBackgroundFailure(operation, error);
      }
      if (reason === lastIssue) return;
      console.info('[smt] background operation deferred', operation, reason);
      try {
        await (await Store.open()).logEvent({ type: 'background-deferred', operation, reason });
        lastIssue = reason;
      } catch { /* Report again next time if persistence failed. */ }
    }
  }
  return () => pending ??= run().finally(() => { pending = null; });
}
const checkZecPaper = scheduledPoll('zec-paper', runZecAuto);
const checkManager = scheduledPoll('manager-poll', runManagerPoll);

async function scheduleControlRoomAlarm() {
  if (!(await chrome.alarms.get?.(CONTROL_ROOM_ALARM))) {
    await chrome.alarms.create(CONTROL_ROOM_ALARM, { periodInMinutes: 1, delayInMinutes: 1 });
  }
}

/** Read health only. The durable suite owns recovery; a browser alarm never starts it. */
const monitorQueues = new WeakMap();
export async function runControlRoomMonitor({ deps, notify = showNotification } = {}) {
  deps ??= await chromeDeps();
  const owner = deps.configStore;
  const task = (monitorQueues.get(owner) ?? Promise.resolve()).catch(() => {}).then(async () => {
  if ((await deps.configStore.get('prefs', {})).alertsEnabled === false) return { disabled: true, alerts: [] };
  const snapshot = await runCommand({ name: 'controlRoomStatus', args: {}, deps });
  const transition = controlRoomTransitions(snapshot, await deps.configStore.get('controlRoomMonitor', null), (deps.clock ?? Date.now)());
  await deps.configStore.set('controlRoomMonitor', transition.state);
  for (const alert of transition.alerts) {
    try { await notify(alert); } catch { /* The daemon's durable alerts remain available in the control room. */ }
  }
  return { snapshot, alerts: transition.alerts };
  });
  monitorQueues.set(owner, task);
  task.finally(() => { if (monitorQueues.get(owner) === task) monitorQueues.delete(owner); }).catch(() => {});
  return task;
}

export async function runManagerPoll() {
  return runCommand({ name: 'browserManagerPoll', args: {}, deps: await chromeDeps() });
}

// Listener registration stays synchronous. Re-create missing alarms after every
// worker activation, because Chrome does not guarantee alarm persistence.
// The only failure texts that may be printed: fixed sentences this extension throws itself. Anything else, a message from
// Chrome, the network or a venue, could carry a path or a value, so it is reduced to its class name.
const KNOWN_FAILURES = new Set(['loaded browser source identity unavailable', 'browser identity integrity failed', 'invalid owner control',
  'owner request binding conflict', 'browser owner receipt capacity exhausted', 'browser native registration unavailable',
  'invalid native receipt acknowledgment', 'atomic execution permission is unavailable']);
const failureReason = error => {
  const message = String(error?.message ?? '');
  if (KNOWN_FAILURES.has(message)) return message;
  return ['TypeError', 'RangeError', 'SyntaxError', 'DOMException', 'CommandError'].includes(error?.name) ? error.name : 'Error';
};
async function reportBackgroundFailure(operation, error) {
  const allowed = new Set(['alarm-restore', 'manager-poll', 'control-room-monitor', 'zec-paper', 'perps-portfolio']);
  const code = allowed.has(operation) ? operation : 'background-operation';
  // The files on disk changed under the loaded extension. That happens on every update and heals itself: the
  // worker reloads when the engine is idle. It is a notice, not an error, so it stays off Chrome's Errors page,
  // and the gated reload is asked for now instead of at the next minute. Only fixed text is printed.
  if (/browser source changed|loaded browser source unavailable/.test(String(error?.message ?? ''))) {
    console.info('[smt] the extension files on disk changed since it was loaded; it reloads itself when idle, or reload it at chrome://extensions. Reload open Jupiter tabs afterwards.');
    try { await (await Store.open()).logEvent({ type: 'source-changed', operation: code }); } catch { /* Persistence may be the failing component. */ }
    runBuildCheck().catch(() => {});
    return;
  }
  const reason = failureReason(error);
  console.error('[smt] background operation failed', code, reason);
  try { await (await Store.open()).logEvent({ type: 'background-failure', operation: code, reason }); } catch { /* Persistence may be the failing component. */ }
}
async function restoreAlarms() {
  await Promise.all([
    scheduleManagerAlarm(), scheduleControlRoomAlarm(), schedulePaperAlarms(),
    ...[[ALARM, rescheduleAlarm], [BUILD_ALARM, scheduleBuildAlarm], [ALERT_ALARM, scheduleAlertAlarm]]
      .map(async ([name, create]) => { if (!(await chrome.alarms.get?.(name))) await create(); }),
  ]);
}
restoreAlarms().catch(() => reportBackgroundFailure('alarm-restore'));

/* ----------------------------------------------------------------- lifecycle -- */

/**
 * Chrome fires onInstalled for 'install', 'update' and 'chrome_update', so the
 * reason decides what may be reset.
 *
 * - install: fresh-install defaults. Explicitly disarmed, dry-run, kill switch
 *   clear. An extension that started trading the moment it was installed would
 *   be indefensible.
 * - anything else (an extension or browser update): the operator's state is
 *   theirs. The kill switch is a latched hard stop and an update must NEVER
 *   clear it; the stored mode is kept. The one thing an update changes is
 *   `armed`, forced to false: the new code has not been watched trading yet, so
 *   the operator re-arms on purpose. Keeping `mode` is safe because nothing
 *   trades while disarmed, and rewriting it would silently discard a deliberate
 *   semi-auto/full-auto choice without making anything safer.
 *
 * `store` is injectable for tests. The event log is best-effort and must never
 * stop the safety writes above it from landing.
 */
export async function handleInstalled(details = {}, { store } = {}) {
  const reason = details.reason ?? 'unknown';
  const fresh = reason === 'install';

  if (fresh) {
    const stopGeneration = (await configStore.getRuntime()).stopGeneration;
    await configStore.setRuntime({ armed: false, killSwitch: false }, { expectedStopGeneration: stopGeneration });
    await configStore.setConfig({ mode: MODE.DRY_RUN });
  } else {
    await configStore.setRuntime({ armed: false });
  }
  const managed = await configStore.get('browserManager', null);
  if (managed?.running) await configStore.set('browserManager', { ...managed, running: false, generation: managed.generation + 1 });
  await configStore.set('limits', { ...DEFAULT_LIMITS, ...(await configStore.get('limits', {})) });
  await rescheduleAlarm();
  await scheduleBuildAlarm();
  await scheduleManagerAlarm();
  await scheduleControlRoomAlarm();
  await schedulePaperAlarms();
  await scheduleAlertAlarm({ soon: true });

  const runtime = await configStore.getRuntime();
  const config = await configStore.getConfig();
  if (fresh) await setBadge('—', '#6b7280');
  else await paintBadge({ errors: [] });

  try {
    const target = store ?? (await Store.open());
    await target.logEvent({
      type: fresh ? 'installed' : 'updated',
      reason,
      previousVersion: details.previousVersion ?? null,
      armed: false,
      killSwitch: runtime.killSwitch === true,
      mode: config.mode,
    });
  } catch (err) {
    console.warn('[smt] could not log lifecycle event', String(err?.message ?? err));
  }
}

chrome.runtime.onInstalled.addListener((details) => handleInstalled(details).then(checkManager, () => reportBackgroundFailure('alarm-restore')));

chrome.runtime.onStartup.addListener(() => {
  reconnectZec().catch(() => {});
  restoreAlarms().catch(() => reportBackgroundFailure('alarm-restore'));
  checkManager();
});

// A notification opens the dashboard on the Alerts tab.
chrome.notifications?.onClicked?.addListener((id) => {
  if (!String(id).startsWith('smt-alert:')) return;
  chrome.tabs.create({ url: chrome.runtime.getURL(String(id).startsWith('smt-alert:control-room:')
    ? 'src/ui/dashboard.html#soltui/bots' : 'src/ui/dashboard.html#alerts') }).catch(() => {});
  chrome.notifications.clear(id).catch?.(() => {});
});

// Also check once on cold activation. A simultaneous alarm shares that read.
checkZecPaper();
checkPortfolio();
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === PORTFOLIO_ALARM) return checkPortfolio();
  if (alarm.name === ZEC_AUTO_ALARM) return checkZecPaper();
  if (alarm.name === CONTROL_ROOM_ALARM) return runControlRoomMonitor().catch(() => reportBackgroundFailure('control-room-monitor'));
  if (alarm.name === MANAGER_ALARM) return checkManager();
  if (alarm.name === BUILD_ALARM) {
    reconnectZec().catch(() => {});
    runBuildCheck().catch((err) => console.error('[smt] build check threw', String(err?.message ?? err)));
    return;
  }
  if (alarm.name === ALERT_ALARM) {
    runAlertScan().catch((err) => console.error('[smt] alert scan threw', String(err?.message ?? err)));
    return;
  }
  if (alarm.name !== ALARM) return;
  // Errors are swallowed here on purpose: an unhandled rejection in an alarm
  // handler tears down the worker before the journal is flushed.
  runTick('alarm').catch((err) => console.error('[smt] tick threw', err));
});

/* ------------------------------------------------------------------ messages -- */

/**
 * Legacy message names kept for the bundled UI. New callers should use the
 * registry name directly.
 */
const ALIASES = { tickNow: 'tick' };

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  // Only the standalone extension tab controls the shared paper account.
  // The Jupiter overlays can open it but cannot submit requests for it.
  if (msg?.type === 'soltuiCall' && msg.command === 'paper.monitor' &&
      (sender?.id !== chrome.runtime.id || sender.frameId !== 0 ||
       sender.url?.split('#')[0] !== chrome.runtime.getURL('src/ui/paper-monitor.html'))) {
    respond({ ok: false, error: 'Open the extension’s Paper monitor to use this command.' });
    return false;
  }
  if (COMMANDS[msg?.type]?.zec || ['browserManagerPoll', 'browserManagerSnapshot', 'controlRoomStatus', 'controlRoomStart', 'controlRoomOpen'].includes(msg?.type)) {
    const origin = chrome.runtime.getURL('').replace(/\/$/, '');
    if (sender?.origin !== origin && !String(sender?.url ?? '').startsWith(`${origin}/`)) {
      respond({ ok: false, error: 'local helper messages require an extension origin' });
      return false;
    }
  }
  handleMessage(msg, { sender })
    .then(respond)
    .catch((err) => respond({ ok: false, error: String(err?.message ?? err) }));
  return true; // keep the channel open for the async reply
});

export async function handleMessage(msg, { openStore, soltui, sender } = {}) {
  const requested = msg?.type;
  const name = ALIASES[requested] ?? requested;

  if (!name || !Object.hasOwn(COMMANDS, name)) {
    return {
      ok: false,
      error: `unknown message type "${requested}"`,
      known: Object.keys(COMMANDS),
    };
  }

  const { type, passphrase, ...args } = msg;
  // A stop takes effect even when opening the grid's store fails or waits
  // behind a busy engine. The page checks again immediately before a press.
  if (name === 'kill' || name === 'disarm' || (name === 'reset' && args.confirm === true)) {
    sessions.stop();
  }
  // The passphrase also unlocks the session key inside the chrome deps, but a
  // command that DECLARES it (createSessionKey) needs it in its own args too:
  // runCommand rejects a missing required param. A command that does not
  // declare it must not receive it, or runCommand rejects it as unknown.
  if (passphrase !== undefined && COMMANDS[name].params.some((p) => p.name === 'passphrase')) {
    args.passphrase = passphrase;
  }
  // The PiP gesture crosses the synchronous message→Port relay. Opening the
  // order store first would discard it; UI commands never receive trading deps.
  const deps = COMMANDS[name].zec ? { ...zecDeps, setZecEnabled }
    : COMMANDS[name].browserUi ? { store: browserUiStore, liveWindows, jupiterIndicatorWindows, jupiterScalpWindows, ticketRelay, perpsLive, classicLive, sender }
      : await chromeDeps({ passphrase, openStore, ...(soltui ? { soltui } : {}) });

  try {
    const result = await runCommand({ name, args, deps });

    // A config or tick change can alter the tick period, so reschedule after
    // anything that writes.
    if (name === 'setConfig') await rescheduleAlarm();
    if (name === 'arm') await rescheduleAlarm();
    if (name === 'kill' || name === 'disarm') await paintBadge({ errors: [] });
    if (name === 'setPrefs') await scheduleAlertAlarm();
    if (name === 'scanAlerts') {
      // A scan from the popup or dashboard stores its fresh alerts as seen, so
      // the alarm scan would never notify them: deliver here as well.
      for (const alert of result.notify ?? []) {
        try { await showNotification(alert); } catch (err) { console.warn('[smt] notification failed', String(err?.message ?? err)); }
      }
    }
    if (name === 'scanAlerts' || name === 'ackAlerts') await paintBadge({ errors: [] });

    // Spread for the UI's existing field access (res.config, res.runtime, ...)
    // and expose `result` for generic callers. A soltui envelope has its own
    // ok/error, which spreading would overwrite or leak into the top level, so
    // it is returned only as `result`, byte-for-byte what the CLI and API give.
    return { ok: true, ...(isEnvelope(result) ? {} : result), result };
  } catch (err) {
    if (err instanceof CommandError) return { ok: false, error: err.message, status: err.status };
    throw err;
  }
}
