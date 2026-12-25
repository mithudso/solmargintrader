// One Classic monitor grant belongs to one dashboard document and one new
// Jupiter tab. The checkpoint blocks restarts. It cannot authorize a click.
import { classicEntryBlock, classicMarketBlock, classicSignalBlock, matchesOpening,
  monitorEntryDeadline, perpsRuntimeReady, validateClassicSession } from '../core/risk.js';
import { readJson } from '../perps/market.js';
import { JUPITER_ENDPOINTS } from './feed.js';

const KEY = 'classicLiveCheckpoint', DASHBOARD = 'src/ui/paper-monitor.html';
const CHECK = 'Check Jupiter positions and wallet requests before continuing.';
const OFF = { phase: 'off', message: '' };
const url = symbol => 'https://jup.ag/1000x?market=' + symbol + '&mode=classic';
const positive = n => Number.isFinite(n) && n > 0;
const state = (s, phase, message) => Object.assign(s, { phase, message });
const same = (a, b) => a && b && ['coin', 'mode', 'side', 'leverage', 'size', 'collateral', 'entry', 'entryText']
  .every(key => a[key] === b[key]);
const amount = text => typeof text === 'string' && /^\$(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$/.test(text)
  ? Number(text.slice(1).replaceAll(',', '')) : NaN;

function matchesEntry(s, row) {
  // Each collateral cent buys exactly five dollars of exposure at 500×.
  const notional = Math.round(Number(s.collateral) * 100) * 5;
  return row?.coin === s.symbol && row.side === s.side && row.mode === 'Classic' && row.leverage === 500 &&
    positive(row.entry) && amount(row.entryText) === row.entry && amount(row.size) === notional &&
    typeof row.collateral === 'string' && row.collateral.endsWith(' USDC') &&
    amount(row.collateral.slice(0, -5)) === Number(s.collateral) &&
    ['locked', 'ready', 'disabled'].includes(row.close?.state);
}

function summary(s) {
  const { id, phase, market, symbol, rule, planId, entries, used, collateral, entryDeadline, message } = s;
  return { id, phase, market, symbol, rule, planId, entries, used, collateral, entryDeadline, message, recovery: phase === 'blocked' };
}

function checkpoint(s) {
  const record = summary(s);
  if (s.intent) record.intent = { ...s.intent };
  if (s.position) record.holding = { side: s.side, entry: s.position.entry };
  return record;
}

// Chrome may return stored dictionaries in a different key order.
function matches(saved, expected) {
  if (!expected || typeof expected !== 'object') return saved === expected;
  return saved && typeof saved === 'object' && !Array.isArray(saved) &&
    Object.keys(saved).length === Object.keys(expected).length &&
    Object.keys(expected).every(k => Object.hasOwn(saved, k) && matches(saved[k], expected[k]));
}

const hints = {
  wallet_disconnected: 'Connect the wallet in the dedicated Jupiter tab.',
  wallet_unverified: 'Keep the connected wallet button visible in the Jupiter header.',
  wallet_ambiguous: 'Multiple wallet controls are visible.',
  wallet_changed: 'Jupiter wallet changed.',
  existing_positions: 'A Classic position is already open for the selected coin.',
  other_position: 'The selected coin has multiple positions or its position changed.',
  positions_unverified: 'Keep the Positions tab visible and wait for a complete table.',
  invalid_form: 'Keep the Classic market order form visible.',
  collateral_unavailable: 'Select USDC on the Classic form and check the balance.',
  amount_not_empty: 'The amount field is already filled.',
  dialog_open: 'A Jupiter dialog is open.',
  page_changed: 'The dedicated Classic tab changed.',
};

// Read prices directly after entry. A plan disappearing from a new report or
// the monitor going offline cannot change the price feed or cancel the exits.
async function priceSamples(read, feed, now) {
  const end = Math.floor(now() / 1000) - 1;
  const query = new URLSearchParams({ feedId: feed, fromMs: (end - 10) * 1000, toMs: end * 1000 });
  const { data } = await read('https://yolo-api.jup.ag/pyth/fixed_rate%40200ms/prices?' + query, AbortSignal.timeout(4000));
  if (!Array.isArray(data) || !data.length || data.length > 150) return null;
  const samples = new Map();
  for (const row of data) {
    const t = row?.feed_update_timestamp;
    if (row?.price_feed_id !== feed || !Number.isSafeInteger(t) || t <= 0 || t > now() * 1000 ||
        !Number.isSafeInteger(row.price) || !Number.isInteger(row.exponent) || Math.abs(row.exponent) > 18) return null;
    const price = Number(row.price + 'e' + row.exponent);
    if (!positive(price) || (samples.has(t) && price !== samples.get(t))) return null;
    samples.set(t, price);
  }
  return [...samples].sort(([a], [b]) => a - b);
}

export function createClassicAuto({ runtime, storage, tabs, configStore, monitorSignal,
  now = Date.now, uuid = () => crypto.randomUUID(), read = readJson }) {
  let current, pending, stopping, last = OFF;
  const active = s => current === s && !s.cancelled;
  const owner = (s, sender) => sender?.tab?.id === s.source && sender?.documentId === s.document;
  const dashboard = sender => sender?.id === runtime.id && sender.frameId === 0 && Number.isInteger(sender.tab?.id) &&
    Boolean(sender.documentId) && sender.url?.split('#')[0] === runtime.getURL(DASHBOARD);
  const save = s => storage.set({ [KEY]: checkpoint(s) });

  async function status(sender) {
    const data = current ? null : await storage.get(KEY);
    if (current) return { ...summary(current), owner: owner(current, sender) };
    if (!Object.hasOwn(data, KEY)) return last;
    const saved = data[KEY];
    if (!saved || typeof saved.id !== 'string' || !saved.id) {
      return { phase: 'blocked', recovery: true, message: 'Invalid Classic checkpoint. ' + CHECK };
    }
    return summary({ ...saved, phase: 'blocked', message: saved.phase === 'blocked' ? saved.message : 'Classic session interrupted. ' + CHECK });
  }

  // Classic runs one session. Its record blocks Perps on that coin, or on every
  // coin if it cannot be read.
  async function holds(symbol) {
    const running = current?.symbol ?? pending?.symbol;
    if (running) return running === symbol;
    const data = await storage.get(KEY);
    if (current) return current.symbol === symbol;
    if (!Object.hasOwn(data, KEY)) return false;
    const saved = data[KEY];
    return typeof saved?.id !== 'string' || !saved.id || typeof saved.symbol !== 'string' || !saved.symbol || saved.symbol === symbol;
  }

  async function page(s, action, extra = {}, expires = now() + 8000) {
    const remaining = expires - now();
    if (!(remaining > 0 && remaining <= 8000)) throw new Error('Expired Classic request.');
    let timer;
    try {
      const result = await Promise.race([
        tabs.sendMessage(s.tab, { type: 'classicLiveSession', action, token: s.token, symbol: s.symbol, expires, ...extra }, { frameId: 0 }),
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('Classic tab timed out.')), remaining); }),
      ]);
      if (now() >= expires) throw new Error('Late Classic response.');
      return result;
    } finally { clearTimeout(timer); }
  }

  function finish(s, message, uncertain = Boolean(s.intent || s.position)) {
    if (!active(s)) return stopping;
    s.cancelled = true;
    state(s, uncertain ? 'blocked' : 'stopped', message + (uncertain ? ' ' + CHECK : ''));
    if (Number.isInteger(s.tab)) void page(s, 'stop').catch(() => {});
    stopping = (async () => {
      try {
        if (uncertain) await save(s);
        else await storage.remove(KEY);
        last = summary(s);
      } catch {
        last = { phase: 'blocked', recovery: true, message: 'Could not record the Classic stop. ' + CHECK };
      } finally { current = null; }
      return last;
    })();
    return stopping;
  }

  async function authorized(s) {
    const [settings, limits, docs] = await Promise.all([
      configStore.getRuntime(), configStore.get('limits', null), runtime.getContexts({ documentIds: [s.document] }),
    ]);
    if (!active(s)) return false;
    const present = docs.some(c => c.documentId === s.document && c.tabId === s.source && c.frameId === 0);
    if (present && perpsRuntimeReady(settings, s.generation, limits)) return true;
    await finish(s, present ? 'Trading permission was revoked.' : 'Monitor closed or reloaded.');
    return false;
  }

  async function start(sender, args, request) {
    validateClassicSession(args);
    if (typeof monitorSignal !== 'function') throw new Error('The strategy monitor is unavailable.');
    if ((await status()).recovery) return;
    const [source, settings, limits] = await Promise.all([
      tabs.get(sender.tab.id), configStore.getRuntime(), configStore.get('limits', null),
    ]);
    if (request.cancelled || !sender.tab.active || !source.active || source.pendingUrl ||
        source.url?.split('#')[0] !== runtime.getURL(DASHBOARD)) {
      last = { phase: 'stopped', message: 'Start from the active monitor tab.' };
      return;
    }
    if (!perpsRuntimeReady(settings, settings?.stopGeneration, limits)) {
      last = { phase: 'stopped', message: 'Trading disabled. Check the emergency stop.' };
      return;
    }
    const started = now();
    if (!Number.isSafeInteger(started) || started <= 0) throw new Error('Invalid clock.');
    const { market, symbol, rule, planId, collateral, entries, confirmed } = args;
    const s = current = {
      id: uuid(), token: uuid(), source: sender.tab.id, document: sender.documentId, generation: settings.stopGeneration,
      market, symbol, rule, planId, collateral, entries, confirmed, side: rule.split('.')[2], used: 0,
      started, opening: args.opening, entryDeadline: monitorEntryDeadline(args, started), lastTick: started,
      phase: 'starting', message: 'Opening Jupiter Classic. Keep both tabs open.',
    };
    await save(s);
    if (!active(s)) return;
    const tab = await tabs.create({ active: true, windowId: source.windowId, url: url(symbol) });
    if (!Number.isInteger(tab.id) || tab.id === s.source) throw new Error('Invalid Jupiter tab.');
    s.tab = tab.id;
  }

  // Burn each grant synchronously when it is accepted. An overlapping permit,
  // stopped worker, changed checkpoint or reloaded tab cannot inherit it.
  async function permit(s, sender, { id, stage }) {
    const grant = s.grant;
    const valid = () => active(s) && pending && grant && s.grant === grant && grant.id === id &&
      grant.stage === stage && sender.documentId && (!s.pageDocument || sender.documentId === s.pageDocument) &&
      now() >= s.intent.at && now() < s.intent.expires;
    if (!valid()) return { permitted: false };
    if (s.opening && stage === 'submit') {
      // The user authorized this one signal. Recheck after preparing
      // the Jupiter form, before the one-use submit permission.
      const signal = await observation(s);
      if (!valid() || classicSignalBlock(s, signal, now()) ||
          classicMarketBlock(s, signal, grant.catalog, now())) return { permitted: false };
    }
    if (!await authorized(s)) return { permitted: false };
    const saved = (await storage.get(KEY))[KEY];
    if (!valid() || !matches(saved, checkpoint(s))) return { permitted: false };
    s.pageDocument = sender.documentId;
    s.grant = null;
    return { permitted: true };
  }

  async function press(s, action, price, until, reason, catalog) {
    const expires = Math.min(now() + 8000, Math.floor(until));
    if (expires - now() < 1000) { s.message = 'Waiting for a fresh price.'; return; }
    s.intent = { action, price, side: s.side, at: now(), expires };
    if (action === 'open') s.used++;
    state(s, action === 'open' ? 'opening' : 'closing', reason + ' · Check Jupiter for a wallet prompt.');
    await save(s);
    if (!active(s) || !await authorized(s)) return;
    const fields = action === 'open' ? { side: s.side, collateral: s.collateral } : { position: s.position };
    s.grant = { id: uuid(), stage: action === 'open' ? 'submit' : 'close', catalog };
    const reply = await page(s, action, { ...fields, wallet: s.wallet, permit: s.grant.id, generation: s.generation }, expires);
    if (!active(s)) return;
    if (s.grant || reply?.ok !== true || reply.clicked !== true) return finish(s, 'Unverified ' + action + ' request. No retry.');
    s.message = 'Waiting for Jupiter to confirm the ' + action + '. No automatic retry.';
  }

  async function observation(s) {
    let timer;
    try {
      return await Promise.race([
        monitorSignal({ market: s.market, rule: s.rule, planId: s.planId }),
        new Promise(resolve => { timer = setTimeout(resolve, 5000); }),
      ]);
    } catch { /* The next heartbeat may have a fresh report. */ }
    finally { clearTimeout(timer); }
  }

  async function enter(s, account) {
    const signal = await observation(s);
    if (!active(s)) return;
    if (signal && signal.market === s.market && signal.id === s.rule && signal.planId !== s.planId) {
      return finish(s, 'The selected plan changed. Review it again before trading.');
    }
    if (signal && !matchesOpening(s, signal)) return finish(s, 'The selected opening is no longer active. No trade sent.');
    const blocked = classicEntryBlock(s, account, signal, now());
    if (blocked) { s.message = blocked; return; }
    const catalog = await read(JUPITER_ENDPOINTS.markets, AbortSignal.timeout(4000)).catch(() => null);
    if (!active(s)) return;
    const problem = classicMarketBlock(s, signal, catalog, now());
    if (problem) { s.message = problem; return; }
    s.plan = { feed: signal.feed, stop: signal.stop, target: signal.target, hold: signal.hold };
    const closes = catalog.markets.find(m => m.symbol === s.symbol).closesAt;
    const until = Math.min(s.entryDeadline, (signal.bar + 120) * 1000, signal.at * 1000 + 12000, closes === null ? Infinity : closes * 1000);
    return press(s, 'open', signal.price, until, 'Selected ' + s.side + ' signal', catalog);
  }

  async function exit(s, row) {
    const elapsed = now() - s.opened;
    s.message = 'Watching ' + s.side + ' from ' + row.entryText + ' · 0.10% stop · 0.20% target · 5 min max.';
    if (elapsed < 15000 || row.close?.state !== 'ready') {
      s.message += ' Waiting for Jupiter to allow Close.';
      return;
    }
    const samples = await priceSamples(read, s.plan.feed, now).catch(() => null);
    if (!active(s)) return;
    const at = now(), earliestUs = (s.opened + 15000) * 1000, staleUs = (at - 12000) * 1000;
    const [latestUs, price] = samples?.at(-1) ?? [];
    if (!samples || latestUs < earliestUs || latestUs <= s.lastMarkUs || latestUs <= staleUs || latestUs > at * 1000) {
      s.message = 'Waiting for a fresh Classic price. Check the position on Jupiter now.';
      return;
    }
    const sign = s.side === 'long' ? 1 : -1;
    const stop = row.entry * (1 - sign * s.plan.stop), target = row.entry * (1 + sign * s.plan.target);
    const deadline = s.opened + s.plan.hold * 1000;
    // Replies overlap. Preserve the first actionable crossing even when price
    // has recovered by the heartbeat. Only the latest mark can authorize Close.
    for (const [us, observed] of samples) {
      if (s.exitReason) break;
      if (us <= s.lastMarkUs || us < earliestUs || us <= staleUs) continue;
      if (sign * (observed - stop) <= 0) s.exitReason = 'Stop loss';
      else if (sign * (observed - target) >= 0) s.exitReason = 'Take profit';
      else if (us >= deadline * 1000) s.exitReason = 'Maximum hold';
    }
    s.lastMarkUs = latestUs;
    if (at >= deadline) s.exitReason ??= 'Maximum hold';
    if (s.exitReason) return press(s, 'close', price, latestUs / 1000 + 12000, s.exitReason);
  }

  async function tick(s) {
    const at = now();
    if (!Number.isSafeInteger(at) || at < s.lastTick || at - s.lastTick > 75000) return finish(s, 'Clock or monitoring interrupted.');
    if (at - s.lastTick < 1000 || !await authorized(s)) return;
    s.lastTick = at;
    if (!s.bound) {
      if (at - s.started > 60000) return finish(s, 'Jupiter did not finish loading.');
      const tab = await tabs.get(s.tab);
      if (!active(s) || tab.status !== 'complete' || tab.pendingUrl) return;
      if (tab.url !== url(s.symbol)) return finish(s, hints.page_changed);
      const binding = await page(s, 'bind', { side: s.side, collateral: s.collateral });
      if (!active(s)) return;
      if (!binding?.ok || binding.bound !== true) return finish(s, 'Cannot bind the dedicated Classic tab.');
      s.bound = true;
    }
    if (s.intent && at - s.intent.at > 90000) return finish(s, 'Order outcome is unknown. No retry.');
    const account = await page(s, 'read');
    if (!active(s)) return;
    if (account?.ok !== true || typeof account.wallet !== 'string' || !account.wallet) {
      s.flatAt = null;
      const code = account?.reason, why = Object.hasOwn(hints, code) ? hints[code] : 'Classic account unavailable.';
      if (['existing_positions', 'other_position', 'page_changed', 'wallet_changed'].includes(code) ||
          (s.wallet && code?.startsWith('wallet_')) || at - (s.lastAccount ?? s.started) > 60000) return finish(s, why);
      s.message = why + (s.position ? ' Exit monitoring is interrupted.' : ' No new entries.');
      return;
    }
    if (s.wallet && s.wallet !== account.wallet) return finish(s, hints.wallet_changed);
    s.wallet = account.wallet;
    s.lastAccount = at;
    const row = account.position;
    if (s.intent?.action === 'open') {
      if (row === null) return;
      if (!matchesEntry(s, row)) return finish(s, 'The position does not match the requested Classic entry.');
      s.position = row;
      s.opened = now();
      s.lastMarkUs = s.opened * 1000;
      s.intent = null;
      state(s, 'holding', 'Watching the confirmed Classic position.');
      await save(s);
      if (!active(s)) return;
    } else if (s.intent?.action === 'close') {
      if (row !== null) {
        s.flatAt = null;
        if (!same(row, s.position)) return finish(s, 'The position changed during close.');
        return;
      }
      // Require two complete reads with no position for this coin.
      s.flatAt ??= at;
      if (at - s.flatAt >= 1000) return finish(s, 'Position closed. Session complete.', false);
      return;
    } else if (s.position ? !same(row, s.position) : row !== null) {
      return finish(s, 'Unexpected Classic position change.', true);
    }
    if (s.position) return exit(s, row);
    if (now() >= s.entryDeadline) return finish(s, s.opening
      ? 'The selected opening expired. No trade sent.' : 'The 24-hour entry window ended.');
    state(s, 'waiting', 'Checking the selected strategy.');
    return enter(s, account);
  }

  function stop(reason = 'Live monitoring stopped. Stop does not close a position.') {
    if (pending) pending.cancelled = true;
    return current ? finish(current, reason) : status();
  }

  async function command(sender, args) {
    const { action } = args;
    const venue = current?.bound && sender?.id === runtime.id && sender.frameId === 0 && sender.tab?.id === current.tab &&
      sender.url === url(current.symbol) && sender.documentId && (!current.pageDocument || current.pageDocument === sender.documentId);
    if (action === 'permit') return venue ? permit(current, sender, args) : { permitted: false };
    if (!(venue && ['tick', 'stop'].includes(action)) && !dashboard(sender)) throw new Error('Open the strategy monitor in its own tab.');
    if (action === 'stop') {
      if (!venue && (current || pending) && !owner(current || pending, sender)) return status(sender);
      return stop();
    }
    if (action === 'status' || pending || current?.cancelled) return status(sender);
    if (action === 'tick' && (!current || (!venue && !owner(current, sender)))) return status(sender);
    if (!['start', 'tick', 'clear'].includes(action)) throw new Error('Unknown Classic live action.');
    if (action === 'start' && current) return status(sender);
    const request = pending = { cancelled: false, source: sender.tab.id, document: sender.documentId, symbol: args.symbol };
    try {
      if (action === 'start') await start(sender, args, request);
      if (action === 'tick') await tick(current);
      if (action === 'clear') {
        const old = await status();
        if (current || !sender.tab.active || !old.recovery || !args.id || args.id !== old.id || args.confirmed !== true) {
          throw new Error('Confirm reconciliation of the current session first.');
        }
        await storage.remove(KEY);
        last = OFF;
      }
    } catch (error) {
      if (!current || action === 'clear') throw error;
      await finish(current, 'Classic monitoring interrupted. No retry.');
    } finally { pending = null; }
    return status(sender);
  }

  tabs.onRemoved?.addListener(id => {
    if (current && (id === current.tab || id === current.source)) void stop('A Classic session tab closed.');
  });
  return { command, stop, holds, active: () => Boolean(current || pending) };
}
