/** A private, bounded audit trail for Perps UI requests. It never authorizes, sends
 * or retries an order. After an interruption, an exits-only review reads the confirmed
 * entry here. Only the fixed codes below cross into storage. A venue notice is evidence
 * of what the page displayed, never proof of a fill. */
import { apiReasons } from './gum-api.js';

const KEY = 'perpsOrderLog';
const MAX_ATTEMPTS = 20, MAX_EVENTS = 64;
const notices = {
  wallet_prompt: 'Jupiter requested a wallet confirmation.',
  wallet_rejected: 'Jupiter reported a wallet rejection or cancellation.',
  confirmation_dialog: 'Jupiter displayed an order confirmation dialog.',
  dialog_open: 'A Jupiter dialog was visible.',
  order_rejected: 'Jupiter reported an order rejection.',
  insufficient_funds: 'Jupiter reported insufficient funds.',
  transaction_failed: 'Jupiter reported a failed transaction.',
  submission_reported: 'Jupiter displayed a submission notice.',
  success_reported: 'Jupiter displayed a success notice. Position verification is separate.',
  pending_reported: 'Jupiter displayed a pending transaction.',
  network_error: 'Jupiter reported a network error.',
  simulation_failed: 'Jupiter reported a simulation failure.',
  slippage: 'Jupiter reported a slippage error.',
};
const messages = {
  ...notices,
  ...apiReasons,
  requested: 'Order request prepared.',
  news_exit: 'News exit after two publishers and a 0.5% adverse move.',
  api_signed: 'Local signer authorized for the reviewed order.',
  api_send: 'Authorized one GUM API submission. Waiting for acknowledgment.',
  api_pending: 'GUM acknowledged the request. Checking the fill and position.',
  submit: 'Authorized one press of the order button.',
  quick: 'Authorized Quick close.',
  confirm: 'Authorized close confirmation.',
  clicked: 'The page acknowledged the button click. Waiting for position confirmation.',
  no_position: 'No position for this coin in the verified table.',
  still_open: 'The position was still open.',
  first_flat: 'Position absent. Waiting for a second check.',
  no_account: 'Could not verify the Jupiter account.',
  account_restored: 'Account checks resumed.',
  late_flat: 'Position absent at timeout. Closure unconfirmed.',
  changed: 'The position differs from the requested trade.',
  wallet_changed: 'The connected wallet changed.',
  refused: 'Stopped before submit permission. No order sent.',
  checkpoint_failed: 'Could not save the order checkpoint. No click authorized.',
  expired: 'Order deadline passed before the page request.',
  no_reply: 'No acknowledgment from the Jupiter tab.',
  read_failed: 'The Jupiter tab did not return an account check.',
  denied: 'The final order check did not grant permission.',
  timeout: 'No confirmation within 90 seconds. Outcome unknown.',
  late_match: 'Matching position seen at timeout. Check Jupiter now. Automated exits are off.',
  interrupted: 'Monitoring interrupted. Outcome unknown.',
  stopped: 'Automation stopped during confirmation. Outcome unknown.',
  tab_closed: 'A required tab closed during confirmation. Outcome unknown.',
  disabled: 'Trading permission ended during confirmation. Outcome unknown.',
  unconfirmed: 'Order outcome unknown. No automatic retry.',
  opened: 'Matching open position confirmed.',
  closed: 'Position confirmed closed on two separate checks.',
};
const failureNotices = new Set(['wallet_rejected', 'order_rejected', 'insufficient_funds', 'transaction_failed',
  'network_error', 'simulation_failed', 'slippage']);
const finalOutcomes = new Set(['opened', 'closed', 'expired', 'checkpoint_failed', 'late_match']);
const terminalCodes = new Set([...finalOutcomes, 'timeout', 'refused', 'interrupted', 'stopped', 'tab_closed', 'disabled', 'unconfirmed']);
const safeTime = n => Number.isSafeInteger(n) && n > 0 && n <= 8.64e15;

// Recovery of a holding needs the last attempt on its coin, however many
// attempts on other coins followed. A refused close pressed nothing. One that is
// still out may yet be refused, so the last entry stays as well.
function recent(rows) {
  const kept = new Set();
  const first = key => !kept.has(key) && Boolean(kept.add(key));
  return rows.filter((row, i) => {
    const last = !(row.action === 'close' && row.result === 'refused') && first(row.symbol);
    const entry = row.action === 'open' && first(row.symbol + ' open');
    return last || entry || i < MAX_ATTEMPTS;
  });
}

// Keep the original pair of headline fingerprints after the session
// checkpoint is cleared. Never retain text supplied by a publisher.
function articleIds(value) {
  return typeof value === 'string' && /^[a-f0-9]{24}\/[a-f0-9]{24}$/.test(value)
    ? { articles: value } : {};
}

function description(row, labels) {
  const outcome = labels[row.result];
  if (finalOutcomes.has(row.result)) return outcome;
  const last = predicate => row.events.findLast(e => predicate(e.code))?.code;
  const clue = last(code => Object.hasOwn(apiReasons, code)) || last(code => failureNotices.has(code)) ||
    last(code => ['changed', 'wallet_changed', 'no_reply', 'denied', 'read_failed'].includes(code)) ||
    last(code => Object.hasOwn(notices, code) && code !== 'dialog_open') ||
    last(code => code.startsWith('page_') ||
      ['dialog_open', 'no_account', 'still_open', 'no_position', 'first_flat', 'late_flat'].includes(code));
  return [outcome, labels[clue]].filter(Boolean).join(' ') || labels[row.events.at(-1)?.code];
}

export function createOrderLog(storage, now, hints) {
  const labels = { ...messages };
  for (const [code, hint] of Object.entries(hints)) labels['page_' + code] = 'Earlier page check reported “' + hint + '”';
  labels.page_dialog_open = notices.dialog_open;
  const rows = [];
  // Damaged history stays incomplete. A failed access lasts until one succeeds.
  let archive, writing = false, dirty = false, damaged = false, failed = false;

  // Read previous versions as data. Drop extra properties, malformed values and
  // unknown codes. A previous worker's unfinished row can never resume.
  function restore(row) {
    if (!safeTime(row?.at) || !['open', 'close'].includes(row.action) ||
        !['long', 'short'].includes(row.side) || typeof row.symbol !== 'string' || !/^[A-Z0-9]{1,12}$/.test(row.symbol) ||
        typeof row.rule !== 'string' || !/^[A-Za-z0-9_.:-]{1,96}$/.test(row.rule) || !Array.isArray(row.events)) return null;
    const events = row.events.slice(-MAX_EVENTS)
      .filter(e => safeTime(e?.at) && typeof e.code === 'string' && Object.hasOwn(labels, e.code))
      .map(({ at, code }) => ({ at, code }));
    if (!events.length) return null;
    const has = code => events.some(event => event.code === code);
    const api = has('api_signed') && has('api_send');
    const validResult = terminalCodes.has(row.result) && events.at(-1).code === row.result &&
      (row.result !== 'opened' || (row.action === 'open' && (api || (has('submit') && has('clicked'))))) &&
      (row.result !== 'closed' || (row.action === 'close' && (api || (has('quick') && has('clicked'))) && has('first_flat')));
    if (!validResult && row.result !== undefined) damaged = true;
    const result = validResult ? row.result : 'interrupted';
    const { at, action, side, symbol, rule } = row;
    return { at, action, side, symbol, rule, events, result, ...articleIds(row.articles) };
  }

  async function load() {
    const records = (await storage.get(KEY))?.[KEY];
    if (records === undefined) return [];
    if (Array.isArray(records)) return recent(records.slice(0, 200).map(restore).filter(Boolean));
    // Preserve inaccessible history.
    damaged = true;
    return null;
  }
  const stored = () => archive ??= load().catch(error => {
    archive = undefined;
    throw error;
  });

  // Coalesce updates while a write is pending. No logging I/O on the critical
  // path of a permit, Stop, checkpoint, or protective exit.
  async function flush() {
    dirty = true;
    if (writing) return;
    writing = true;
    try {
      const previous = await stored();
      if (!previous) return;
      while (dirty) {
        dirty = false;
        await storage.set({ [KEY]: recent([...rows, ...previous]) });
      }
      failed = false;
    } catch { dirty = failed = true; }
    finally { writing = false; }
  }

  function add(s, code, at = now(), terminal = false) {
    const row = s.attempt;
    if (!row || row.result || !safeTime(at) || typeof code !== 'string' || !Object.hasOwn(labels, code)) return;
    if (!terminal && row.events.at(-1)?.code === code) return;
    if (row.events.length >= MAX_EVENTS) row.events.splice(4, 1);
    row.events.push({ at, code });
    if (terminal) row.result = code;
    s.diagnostic = description(row, labels);
    void flush();
  }

  return {
    get warning() { return damaged || failed; },
    begin(s, newsEvidence) {
      const ids = articleIds(newsEvidence?.key.split('/').slice(-2).join('/'));
      const { at, action, side } = s.intent;
      // An exit refused before permission is decided again on the next check.
      // Keep those checks in one row. They must not push the confirmed entry,
      // which recovery depends on, out of the log.
      if (action === 'close' && s.attempt?.action === action && s.attempt.result === 'refused' && rows.includes(s.attempt)) {
        delete s.attempt.result;
        Object.assign(s.attempt, ids);
        return add(s, 'requested', at);
      }
      s.attempt = { at, action, side, symbol: s.symbol, rule: s.rule, events: [], ...ids };
      rows.unshift(s.attempt);
      rows.splice(0, rows.length, ...recent(rows));
      add(s, 'requested', at);
    },
    add,
    retry() { if (dirty) void flush(); },
    finish(s, code) { add(s, code, now(), true); },
    observe(s, response) {
      if (!s.intent || !Array.isArray(response?.observations)) return;
      const end = now();
      for (const e of response.observations.slice(0, 13)) {
        if (typeof e?.code === 'string' && Object.hasOwn(notices, e.code) &&
            safeTime(e.at) && e.at >= s.intent.at && e.at <= end) add(s, e.code, e.at);
      }
    },
    async read() {
      const previous = await stored().then(saved => { failed &&= dirty; return saved; }, () => { failed = true; });
      return recent([...rows, ...(previous ?? [])]).map(row => ({
        at: row.at, action: row.action, symbol: row.symbol, rule: row.rule, side: row.side,
        outcome: description(row, labels),
        events: row.events.map(e => ({ ...e, message: labels[e.code] + (e.code === 'news_exit' && row.articles ? ' Articles ' + row.articles : '') })).sort((a, b) => a.at - b.at),
      }));
    },
  };
}
