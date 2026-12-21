/** A live session is a temporary grant from one Perps dashboard document.
 * It and its bound venue tab drive the loop. On worker loss the on-disk record
 * blocks new grants, but can never authorize a press or resume a session. */
import { perpsEntryBlock, perpsRuntimeReady, validatePerpsSession } from '../core/risk.js';
import { readSnapshot, readMinutes } from './market.js';
import { MARKETS } from './model.js';
import { RULE_BY_ID, SYMBOLS } from './portfolio-signals.js';
import { liveSignal, exitReason, matchesEntry, samePosition } from './live-strategy.js';

const KEY = 'perpsLiveCheckpoint';
const DASHBOARD = 'src/perps/portfolio.html';
const DAY = 86_400_000;
const CHECK = 'Inspect Jupiter positions, orders and wallet requests before continuing.';
const OFF = { phase: 'off', message: '' };
const safeTime = n => Number.isSafeInteger(n) && n > 0;
const state = (s, phase, message) => Object.assign(s, { phase, message });
function summary(s) {
  const { id, phase, symbol, rule, entries, used, collateral, message } = s;
  return { id, phase, symbol, rule, entries, used, collateral, message, recovery: phase === 'blocked' };
}

const hints = {
  wallet_unverified: 'Connect one identifiable Jupiter wallet in the live tab.',
  open_orders: 'Resolve open orders on Jupiter.',
  positions_unverified: 'Keep the Jupiter Positions tab visible.',
  orders_unverified: 'Waiting for the Jupiter open order count.',
  collateral_unavailable: 'Check available USDC on Jupiter.',
  page_changed: 'The Jupiter page changed.',
};

export function createPerpsAuto({ runtime, tabs, storage, configStore,
  now = Date.now, uuid = () => crypto.randomUUID(), snapshot = readSnapshot, minutes = readMinutes }) {
  let current, pending, stopping, last = OFF;
  const active = s => current === s && !s.cancelled;
  const owner = (s, sender) => sender.tab.id === s.source && sender.documentId === s.document;
  const dashboard = sender => sender?.id === runtime.id && sender.frameId === 0 &&
    Number.isInteger(sender.tab?.id) && Boolean(sender.documentId) && sender.url?.split('#')[0] === runtime.getURL(DASHBOARD);

  async function status() {
    if (current) return summary(current);
    const data = await storage.get(KEY);
    if (current) return summary(current);
    if (!Object.hasOwn(data, KEY)) return last;
    const saved = data[KEY];
    if (!saved || typeof saved.id !== 'string' || !saved.id || !SYMBOLS.includes(saved.symbol)
        || !RULE_BY_ID.has(saved.rule)) {
      return { phase: 'blocked', recovery: true, message: 'Invalid live checkpoint. ' + CHECK };
    }
    return summary({ ...saved, phase: 'blocked',
      message: saved.phase === 'blocked' ? saved.message : 'Interrupted live session. ' + CHECK });
  }

  function page(s, action, extra = {}, expires = now() + 12000) {
    return tabs.sendMessage(s.tab, { type: 'perpsLiveSession', action, token: s.token,
      symbol: s.symbol, expires, ...extra }, { frameId: 0 });
  }

  async function save(s) {
    // A pending press remains unresolved across crashes. Never store the
    // page capability, wallet label, DOM contents or account balance.
    const record = summary(s);
    if (s.intent) record.intent = { ...s.intent };
    if (s.position) record.holding = { side: s.position.side, entry: s.position.entry };
    await storage.set({ [KEY]: record });
  }

  function finish(s, message, uncertain = Boolean(s.intent || s.position)) {
    if (!active(s)) return stopping;
    s.cancelled = true;
    state(s, uncertain ? 'blocked' : 'stopped', message + (uncertain ? ' ' + CHECK : ''));
    // Revoke in the venue document immediately, including during UI hydration.
    const revoke = Number.isInteger(s.tab) ? page(s, 'stop').catch(() => {}) : null;
    stopping = (async () => {
      try {
        await revoke;
        if (uncertain) await save(s);
        else await storage.remove(KEY);
        last = summary(s);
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
    ]);
    if (!active(s)) return false;
    const valid = contexts.some(c => c.documentId === s.document && c.tabId === s.source && c.frameId === 0);
    if (valid && perpsRuntimeReady(settings, s.generation, limits)) return true;
    await finish(s, 'Dashboard closed or trading disabled.');
    return false;
  }

  async function start(sender, args, request) {
    const { symbol, rule, entries, collateral, confirmed } = args;
    validatePerpsSession(args);
    if (!SYMBOLS.includes(symbol) || !RULE_BY_ID.has(rule)) throw new Error('Choose a Perps profile.');
    if (current || (await status()).recovery) return;
    const [source, settings, limits] = await Promise.all([
      tabs.get(sender.tab.id), configStore.getRuntime(), configStore.get('limits', null),
    ]);
    if (!sender.tab.active || !source.active || source.pendingUrl || request.cancelled ||
        source.url?.split('#')[0] !== runtime.getURL(DASHBOARD)) {
      last = { phase: 'stopped', message: 'Start from the active Perps dashboard.' };
      return;
    }
    if (!perpsRuntimeReady(settings, settings?.stopGeneration, limits)) {
      last = { phase: 'stopped', message: 'Trading disabled. Check the emergency stop.' };
      return;
    }
    const started = now();
    if (!safeTime(started)) throw new Error('Invalid clock.');
    const s = current = {
      id: uuid(), token: uuid(), symbol, rule, entries, collateral, confirmed, used: 0, started,
      source: sender.tab.id, document: sender.documentId, generation: settings.stopGeneration,
      phase: 'starting', message: 'Opening the dedicated Jupiter tab. Keep both tabs open.',
      cursor: { time: 0, boundary: 0, spent: 0 }, lastTick: started,
    };
    await save(s);
    if (!active(s)) return;
    const tab = await tabs.create({ active: true, windowId: source.windowId,
      url: 'https://jup.ag/perps/long/USDC-' + symbol });
    if (!Number.isInteger(tab.id) || tab.id === s.source) throw new Error('Invalid Jupiter tab.');
    s.tab = tab.id;
  }

  async function press(s, action, reason, price, side, until) {
    if (!active(s)) return;
    const expires = Math.min(now() + 12000, until);
    if (expires - now() < 1000) return;
    s.intent = { action, price, side, reason, at: now(), expires };
    if (action === 'open') s.used++;
    state(s, action === 'open' ? 'opening' : 'closing', reason + ' · Check Jupiter for a wallet prompt.');
    await save(s);
    if (!await authorized(s)) return;
    if (now() >= expires || now() < s.intent.at) return finish(s, 'Order deadline passed.');
    const fields = action === 'open' ? { side, collateral: s.collateral, reference: price } : { position: s.position };
    // Round-trip back to this worker immediately before each funded press.
    // A service worker replacement cannot inherit the ephemeral grant.
    s.grant = { id: uuid(), stage: action === 'open' ? 'submit' : 'quick' };
    let result, authorizedClick;
    try {
      result = await page(s, action, { wallet: s.wallet, ...fields, permit: s.grant.id, generation: s.generation }, expires);
      authorizedClick = s.grant.stage === null || (action === 'close' && s.grant.stage === 'confirm');
    } finally {
      s.grant = null;
    }
    if (!active(s)) return;
    if (!authorizedClick || result?.ok !== true || result.clicked !== true) {
      return finish(s, 'No confirmed response to the ' + action + ' request. No retry.');
    }
    // A click is not a fill. Only fresh reads can advance the session.
    s.message = 'Waiting for Jupiter to confirm the ' + action + '. No automatic retry.';
  }

  async function permit(s, sender, { id, stage }) {
    const g = s.grant, intent = s.intent;
    const matches = () => active(s) && pending && g && s.grant === g && intent && g.id === id &&
      g.stage === stage && Boolean(stage) && sender.documentId &&
      (!s.pageDocument || s.pageDocument === sender.documentId) &&
      now() >= intent.at && now() < intent.expires;
    if (!matches() || !await authorized(s)) return { permitted: false };
    const saved = (await storage.get(KEY))[KEY];
    if (!matches() || saved?.id !== s.id || saved.intent?.at !== intent.at ||
        saved.intent.action !== intent.action || saved.intent.side !== intent.side) return { permitted: false };
    s.pageDocument = sender.documentId;
    g.stage = stage === 'quick' ? 'confirm' : null;
    return { permitted: true };
  }

  async function reconcile(s, account) {
    const row = account.position;
    if (s.intent) {
      if (now() - s.intent.at > 90000) {
        await finish(s, 'Jupiter has not confirmed the request. No retry.');
        return false;
      }
      if (s.intent.action === 'open') {
        if (row === null) return false;
        if (!matchesEntry(row, s)) {
          await finish(s, 'The listed position does not match the requested trade.');
          return false;
        }
        s.position = row;
        s.intent = null;
        state(s, 'holding', 'Watching ' + row.side + ' from ' + row.entryText + '.');
      } else {
        if (row !== null) {
          s.flatAt = null;
          if (!samePosition(row, s.position)) await finish(s, 'Position changed during close.');
          return false;
        }
        // One empty frame can be a re-render. Require two independent reads.
        if (!s.flatAt) s.flatAt = now();
        if (now() - s.flatAt < 1000) return false;
        s.flatAt = null;
        s.intent = null;
        s.position = null;
        if (s.used >= s.entries || now() - s.started >= DAY) {
          await finish(s, 'Position closed. Session complete.');
          return false;
        }
        state(s, 'waiting', 'Position closed. Waiting for a fresh signal.');
      }
      await save(s);
    } else if (s.position ? !samePosition(row, s.position) : row !== null) {
      await finish(s, 'Unexpected position or external change. No trade attempted.', true);
      return false;
    }
    return active(s);
  }

  async function tick(s) {
    const at = now();
    if (!safeTime(at) || at < s.lastTick || at - s.lastTick > 75000) return finish(s, 'Clock or monitoring interrupted.');
    if (at - s.lastTick < 3000 || !await authorized(s)) return;
    s.lastTick = at;
    if (!s.bound) {
      if (at - s.started > 60000) return finish(s, 'Jupiter did not finish loading.');
      const tab = await tabs.get(s.tab);
      if (!active(s) || tab.status !== 'complete' || tab.pendingUrl) return;
      const result = await page(s, 'bind');
      if (!active(s)) return;
      if (result?.ok !== true || result.bound !== true) return finish(s, 'Cannot bind the dedicated Jupiter tab.');
      s.bound = true;
    }
    const rule = RULE_BY_ID.get(s.rule);
    const account = await page(s, 'read', { label: rule.name + ' · ' + s.message });
    if (!active(s)) return;
    if (s.intent && at - s.intent.at > 90000) return finish(s, 'Order outcome is unknown. No retry.');
    if (account?.ok !== true || typeof account.wallet !== 'string' || !account.wallet) {
      s.cursor.missing = true;
      s.reverse = null;
      s.flatAt = null;
      const why = Object.hasOwn(hints, account?.reason) ? hints[account.reason] : 'Jupiter account unavailable.';
      if (s.wallet && (account?.reason === 'wallet_unverified' || account?.reason === 'page_changed') ||
          at - (s.lastAccount ?? s.started) > 60000) return finish(s, why);
      s.message = why + (s.position ? ' Exit monitoring is interrupted.' : ' No new entries.');
      return;
    }
    if (s.wallet && account.wallet !== s.wallet) return finish(s, 'The connected wallet changed.');
    s.wallet = account.wallet;
    s.lastAccount = at;
    if (!await reconcile(s, account) || !active(s)) return;
    if (!s.position && at - s.started >= DAY) return finish(s, 'The 24-hour session ended.');
    if (s.phase === 'starting') state(s, 'waiting', 'Checking closed candles.');

    const abort = AbortSignal.timeout(12000);
    const quote = await snapshot(s.symbol, abort).catch(() => null);
    if (!active(s)) return;
    const mark = quote?.mark;
    const fresh = () => Number.isFinite(mark?.time) && mark.time > 0 && Number.isFinite(mark.price) && mark.price > 0 &&
      mark.time * 1000 >= now() - 20000 && mark.time * 1000 <= now() + 5000;
    if (!fresh()) {
      s.cursor.missing = true;
      s.reverse = null;
      s.message = s.position ? 'No fresh price. Check the position on Jupiter now.' : 'Waiting for a current market price.';
      return;
    }
    // An exit from an observed price does not depend on indicator history.
    const close = reason => press(s, 'close', reason, mark.price, s.position.side, Math.floor(mark.time * 1000) + 20000);
    const protection = s.position && exitReason(s.position, rule, mark.price, 0);
    if (protection) return close(protection);
    const end = Math.floor(mark.time / rule.step) * rule.step;
    if (s.historyEnd !== end) {
      const from = end - rule.step * 32;
      const bars = await minutes(s.symbol, from, end, abort).catch(() => null);
      if (!active(s)) return;
      s.history = bars;
      s.historyEnd = end;
    }
    if (!fresh()) {
      s.cursor.missing = true;
      s.reverse = null;
      s.message = 'Stale quote after loading candles. Waiting for a new price.';
      return;
    }
    const signal = liveSignal(s.cursor, rule, mark, s.history, now());
    if (s.cursor.missing) {
      s.historyEnd = null;
      s.reverse = null;
    }
    if (s.position) {
      const reason = exitReason(s.position, rule, mark.price, signal.direction);
      if (reason) {
        if (signal.eligible) s.reverse = signal;
        return close(reason);
      }
      s.message = 'Watching ' + s.position.side + ' from ' + s.position.entryText + ' · ' + signal.message;
      return;
    }
    const candidate = s.reverse && signal.eligible && now() < s.reverse.until &&
      (!signal.direction || signal.direction === s.reverse.direction) ? s.reverse : signal;
    s.reverse = null;
    s.message = signal.message;
    if (!candidate.eligible || !candidate.direction) return;
    const side = candidate.direction === 1 ? 'long' : 'short';
    const reason = perpsEntryBlock(s, account, quote, MARKETS[s.symbol], side, now());
    if (reason) {
      s.message = reason;
      return;
    }
    const until = Math.min(candidate.until, s.started + DAY, Math.floor(mark.time * 1000) + 20000);
    return press(s, 'open', 'New ' + side + ' signal', mark.price, side, until);
  }

  // This is intentionally not a queue. Discard concurrent heartbeat requests
  // and let a stop invalidate a pending read or press without waiting for it.
  function stop(message = 'Live auto stopped. No position was closed by Stop.') {
    if (pending) pending.cancelled = true;
    return current ? finish(current, message) : status();
  }

  async function command(sender, args) {
    const { action } = args;
    const venue = current && sender?.id === runtime.id && sender.frameId === 0 &&
      Number.isInteger(current.tab) && sender.tab?.id === current.tab && sender.url?.startsWith('https://jup.ag/perps/');
    if (action === 'permit') return venue && current.bound ? permit(current, sender, args) : { permitted: false };
    const pulse = venue && current.bound && action === 'tick';
    if (!(pulse || (venue && action === 'stop')) && !dashboard(sender)) throw new Error('Open the Perps dashboard in its own tab.');
    if (action === 'stop') return stop();
    if (action === 'status' || pending || current?.cancelled) return status();
    if (action === 'tick' && (!current || (!pulse && !owner(current, sender)))) return status();
    if (!['start', 'tick', 'clear'].includes(action)) throw new Error('Unknown Perps live action.');
    if (action === 'start' && current) return status();
    const request = pending = { cancelled: false };
    try {
      if (action === 'start') await start(sender, args, request);
      else if (action === 'tick') await tick(current);
      else if (action === 'clear') {
        const old = await status();
        if (current || !sender.tab.active || !old.recovery || !args.id || args.id !== old.id || args.confirmed !== true) {
          throw new Error('Confirm reconciliation of the current session first.');
        }
        await storage.remove(KEY);
        last = OFF;
      } else throw new Error('Unknown Perps live action.');
    } catch (error) {
      if (current && action !== 'clear' && (action === 'tick' || action === 'start')) {
        await finish(current, 'Monitoring interrupted. Live auto stopped.');
      } else if (action !== 'tick') throw error;
    } finally {
      pending = null;
    }
    return status();
  }

  function removed(id) {
    if (current && (current.tab === id || current.source === id)) void stop('A live session tab closed.');
  }
  tabs.onRemoved?.addListener(removed);
  return { command, stop, active: () => Boolean(current || pending) };
}
