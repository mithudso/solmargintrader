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

import { AutoTrader, PAPER_TIMING, PAYOUT_DEFAULT } from './scalp-auto.js';

export const MAX_BOTS = 12;

const tally = () => ({ trades: 0, ahead: 0, netPct: 0, liquidated: 0, moveBp: 0 });

export class PaperBots {
  #bots = new Map();
  #random;

  /** `random` is handed to each bot's AutoTrader for its close delays; tests pass a fixed one. */
  constructor({ random = Math.random } = {}) { this.#random = random; }

  /** Add a bot; refused past MAX_BOTS or with an id already used. Its settings are checked when it starts. Returns { ok, errors }. */
  add({ id, name, options, timing = PAPER_TIMING, payout = PAYOUT_DEFAULT, origin = 'custom', note = '' }) {
    if (this.#bots.size >= MAX_BOTS) return { ok: false, errors: [`At most ${MAX_BOTS} bots.`] };
    if (typeof id !== 'string' || !id || this.#bots.has(id)) return { ok: false, errors: ['Each bot needs its own id.'] };
    if (typeof name !== 'string' || !name.trim()) return { ok: false, errors: ['Each bot needs a name.'] };
    // Paper only, and for ever: a bot runs until it is stopped.
    this.#bots.set(id, { id, name: name.trim().slice(0, 60), options: { ...options, forever: true, maxTrades: 1 }, timing: { ...timing }, payout: { ...payout },
      origin, note, auto: new AutoTrader({ random: this.#random }), tally: tally(), error: '' });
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

  /** One closed bar, to every running bot. Bots never block on the page: a paper entry needs only a fresh price. */
  onCall({ call, nowMs, price, slopes, context }) {
    for (const bot of this.#bots.values()) {
      if (bot.auto.mode === 'off') continue;
      bot.auto.onCall({ call, nowMs, price, slopes, context, block: price > 0 ? '' : 'No fresh price.' });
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
      // A bot that stopped itself (an entry with no price) says why.
      if (bot.auto.mode === 'off' && !bot.error) bot.error = bot.auto.status();
    }
    return closed;
  }

  /** Every bot as the window lists it. */
  list(nowMs = null) {
    return [...this.#bots.values()].map(bot => ({ id: bot.id, name: bot.name, origin: bot.origin, note: bot.note, running: bot.auto.mode !== 'off',
      status: bot.auto.status(nowMs), error: bot.error, options: { ...bot.options }, payout: { ...bot.payout }, timing: { ...bot.timing },
      tally: { ...bot.tally, meanNetPct: bot.tally.trades ? bot.tally.netPct / bot.tally.trades : null } }));
  }

  get size() { return this.#bots.size; }
  get running() { return [...this.#bots.values()].filter(bot => bot.auto.mode !== 'off').length; }
}
