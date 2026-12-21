/**
 * Paper bots: several paper strategies run side by side, each on its own AutoTrader, fed the same calls and prices
 * (the owner, 2026-11-29: "an engine that can run more than one paper strategy independently at the same time").
 *
 * A bot is a name and a set of Auto options, paper timing and payout, exactly as the window's own Auto box takes them,
 * so a bot trades as the window would with those settings. Bots press nothing on the Jupiter page: they are Paper only.
 * Each keeps a running tally (its AutoTrader keeps only its last results), and every trade it closes is handed back for
 * the trades table, tagged with the bot's name.
 *
 * The built-in suite (scalp-bots-data.js) comes from the backtest of every paper strategy
 * (research/papers/SCALP-PAPER-BACKTEST.md). No strategy won it, so the suite runs the closest candidates for forward
 * testing, each labelled with its backtest result, and the window's default as a control.
 *
 * Pure: no clock, storage or DOM.
 */

import { AutoTrader, PAPER_TIMING, PAYOUT_DEFAULT, strongSignal } from './scalp-auto.js';
import { validV2 } from './sniper-v2.js';

// The suite and custom bots share these slots. Each directional Sniper has
// its own slot per interval, even when all six custom slots are occupied.
export const MAX_BOTS = 12;

const tally = () => ({ trades: 0, ahead: 0, netPct: 0, liquidated: 0, moveBp: 0 });

// Rule 18 (carry) and 24 (options) require hedged legs. Neither can be a directional filter.
function validSniper(rule) {
  const hasAsset = typeof rule?.asset === 'string' && /^[A-Z][A-Z0-9]{0,11}$/.test(rule.asset);
  if (rule?.asset !== undefined && !hasAsset) return false;
  if (rule?.id === 'v2' || rule?.id === 'btc200') return hasAsset && [300, 3600, 86400].includes(rule.step);
  return Number.isInteger(rule?.id) && rule.id >= 1 && rule.id <= 25 && ![18, 24].includes(rule.id)
    && [300, 3600, 86400].includes(rule.step);
}

// The window verifies the asset. Recheck the bar at each entry decision, even if the next scan is late.
// Weight represents spot exposure. It never scales the bot's simulated leverage or payout.
function sniperAllows({ id, step, asset }, scan, call, nowMs) {
  if (strongSignal(call) !== 'up' || scan?.step !== step || !Array.isArray(scan.rows)) return false;
  if (asset && (scan.asset !== asset || scan.version !== 1 || scan.source !== 'Coinbase spot')) return false;
  if (id === 'v2') return validV2(scan, asset, step, nowMs) && scan.v2.status === 'long';
  if (id === 'btc200') return validV2(scan, asset, step, nowMs) && scan.v2.metrics.gap > 0;
  const { as_of: close, expires_at: expiry } = scan;
  if (!Number.isSafeInteger(close) || close <= 0 || close % step !== 0 || expiry !== close + step
      || !Number.isFinite(nowMs) || nowMs < close * 1000 || nowMs >= expiry * 1000) return false;
  const matches = scan.rows.filter(row => row?.id === id);
  const row = matches[0];
  return matches.length === 1 && row.status === 'long' && Number.isFinite(row.weight) && row.weight > 0 && row.weight <= 1;
}

function activity(auto) {
  if (auto.mode === 'off') return 'Stopped';
  const p = auto.position;
  if (p) return `${p.side === 'long' ? 'Long' : 'Short'} from ${p.entry}${p.closing ? ' · closing' : ''}`;
  return auto.busy ? 'Opening' : 'Waiting for signal';
}

export class PaperBots {
  #bots = new Map();
  #random;
  #lastCall = null;

  /** `random` is handed to each bot's AutoTrader for its close delays; tests pass a fixed one. */
  constructor({ random = Math.random } = {}) { this.#random = random; }

  /** Add one definition. Its settings are checked when it starts. */
  add({ id, name, options, timing = PAPER_TIMING, payout = PAYOUT_DEFAULT, origin = 'custom', note = '', sniper }) {
    if (typeof id !== 'string' || !id || this.#bots.has(id)) return { ok: false, errors: ['Each bot needs its own id.'] };
    if (typeof name !== 'string' || !name.trim()) return { ok: false, errors: ['Each bot needs a name.'] };
    if ((sniper !== undefined || origin === 'sniper') && !validSniper(sniper)) {
      return { ok: false, errors: ['Choose a directional Sniper rule and interval.'] };
    }
    const roster = [...this.#bots.values()];
    if (sniper && roster.some(bot => bot.sniper?.id === sniper.id && bot.sniper.step === sniper.step)) {
      return { ok: false, errors: ['This rule and interval already have a paper bot.'] };
    }
    if (!sniper && roster.filter(bot => !bot.sniper).length >= MAX_BOTS) {
      return { ok: false, errors: [`At most ${MAX_BOTS} suite and custom bots.`] };
    }
    // A swing after a long would open a short. Long-only bots wait for a new strong up call instead.
    const binding = sniper ? { id: sniper.id, step: sniper.step,
      ...(sniper.asset ? { asset: sniper.asset } : {}) } : null;
    if (binding) options = { ...options, swing: false };
    // Paper only, and for ever: a bot runs until it is stopped.
    this.#bots.set(id, { id, name: name.trim().slice(0, 60), options: { ...options, forever: true, maxTrades: 1 }, timing: { ...timing }, payout: { ...payout },
      origin: binding ? 'sniper' : origin, sniper: binding, note, auto: new AutoTrader({ random: this.#random }), tally: tally(), error: '' });
    return { ok: true, errors: [] };
  }

  remove(id, nowMs) {
    const bot = this.#bots.get(id);
    if (!bot) return false;
    if (bot.auto.mode !== 'off') bot.auto.stop('removed', nowMs);
    this.#bots.delete(id);
    return true;
  }

  /** Start one bot: it waits for the next strong call, as Auto does. Returns { ok, errors }. */
  start(id, { call, nowMs }) {
    const bot = this.#bots.get(id);
    if (!bot) return { ok: false, errors: ['No such bot.'] };
    if (bot.auto.mode !== 'off') return { ok: true, errors: [] };
    const result = bot.auto.start({ mode: 'paper', options: bot.options, call, nowMs, timing: bot.timing, payout: bot.payout });
    bot.error = result.ok ? '' : result.errors.join(' ');
    return result;
  }

  /** Stop one bot. A paper trade under way is dropped uncounted, as Paper does. */
  stop(id, nowMs, reason = 'stopped') {
    const bot = this.#bots.get(id);
    if (bot && bot.auto.mode !== 'off') bot.auto.stop(reason, nowMs);
  }

  startAll(args) { return [...this.#bots.keys()].map(id => ({ id, ...this.start(id, args) })); }
  stopAll(nowMs, reason) { for (const id of this.#bots.keys()) this.stop(id, nowMs, reason); }

  /** Always forward the real call. AutoTrader consumes blocked entries and still sees every exit signal. */
  onCall({ call, nowMs, price, slopes, context, scans }) {
    this.#lastCall = call;
    for (const bot of this.#bots.values()) {
      if (bot.auto.mode === 'off') continue;
      let block = price > 0 && (!bot.sniper || Number.isFinite(price)) ? '' : 'No fresh price.';
      if (bot.sniper && !sniperAllows(bot.sniper, scans?.get(bot.sniper.step), call, nowMs)) block = 'Sniper needs a current long and a strong up call.';
      bot.auto.onCall({ call, nowMs, price, slopes, context, block });
    }
  }

  /** A call on an older bar that closed in the same batch: counted against an open trade (second opposite), never acted on. */
  noteCall({ call, nowMs }) {
    for (const bot of this.#bots.values()) if (bot.auto.mode !== 'off') bot.auto.noteCall({ call, nowMs });
  }

  /** Move every running bot on the clock. Returns the trades that closed now, as [{ bot, result }]. */
  paperStep({ nowMs, price }) {
    const closed = [];
    for (const bot of this.#bots.values()) {
      if (bot.auto.mode === 'off') continue;
      const event = bot.auto.paperStep({ nowMs, price });
      if (event === 'closed' || event === 'liquidated') {
        const result = bot.auto.snapshot().results.at(-1), t = bot.tally;
        t.trades += 1;
        if (result.netPct > 0) t.ahead += 1;
        if (Number.isFinite(result.netPct)) t.netPct += result.netPct;
        if (result.liquidated) t.liquidated += 1;
        if (Number.isFinite(result.bp)) t.moveBp += result.bp;
        closed.push({ bot: { id: bot.id, name: bot.name }, result });
      }
      // An unpriced paper fill is discarded. Stay On for the next *new*
      // signal, without replaying this entry or changing the Auto box.
      if (event === 'failed') this.start(bot.id, { call: this.#lastCall, nowMs });
      if (bot.auto.mode === 'off' && !bot.error) bot.error = bot.auto.status();
    }
    return closed;
  }

  /** Every bot as the window lists it. */
  list(nowMs = null) {
    return [...this.#bots.values()].map(bot => ({ id: bot.id, name: bot.name, origin: bot.origin, note: bot.note, running: bot.auto.mode !== 'off',
      ...(bot.sniper ? { sniper: { ...bot.sniper } } : {}),
      activity: activity(bot.auto), status: bot.auto.status(nowMs), error: bot.error, options: { ...bot.options }, payout: { ...bot.payout }, timing: { ...bot.timing },
      tally: { ...bot.tally, meanNetPct: bot.tally.trades ? bot.tally.netPct / bot.tally.trades : null } }));
  }

  runningState(id) {
    const bot = this.#bots.get(id);
    return bot ? bot.auto.mode !== 'off' : null;
  }
  runningSteps() {
    const steps = new Set();
    for (const bot of this.#bots.values()) if (bot.sniper && bot.auto.mode !== 'off') steps.add(bot.sniper.step);
    return steps;
  }
  get size() { return this.#bots.size; }
  get running() { return [...this.#bots.values()].filter(bot => bot.auto.mode !== 'off').length; }
}
