/**
 * Auto entry and signal exits for the 1s scalp window, and the big-move timer.
 *
 * AutoTrader decides; it never touches the page. The window asks it once per closed bar what to do,
 * does the pressing through the same paths a hand press uses (entry-plan.js, exit-guard.js), and
 * reports back what happened. Anything it cannot explain stops it: it fails closed, never retries
 * an entry, and never opens a second trade while one is open or being opened.
 *
 * A paper trade is timed the way a real one fills (PAPER_TIMING): it lands a few seconds after the press, cannot be
 * closed inside the hold that follows, and its close lands a few seconds after Close is pressed. Its entry and exit
 * are the oracle prices at those landing moments, not at the moment of the call.
 *
 * A paper trade is also paid the way a real one is (paperNet): at the leverage chosen, by the 1000x page's own payout
 * arithmetic or by a straight leveraged move less the Perps fees, and it is liquidated the moment the oracle price goes
 * past its liquidation distance at any point while it is open, not only at its close.
 *
 * MoveTimer watches for a big move and runs a countdown. What it can honestly say is when to
 * look, not which way: see docs/JUPITER-1000X-SCALP.md and research/papers/LAG-STUDY.md.
 *
 * Pure. Callers pass the clock and the data.
 */

import { AGENT_BUST_BP, AGENT_PAYOUT, agentNet } from './agent-terms.js';
import { payoutPercent, bustFraction, SCORE_HORIZONS } from './scalp-model.js';
import { resolveLevels, crossed } from './exit-guard.js';

const finite = value => typeof value === 'number' && Number.isFinite(value);
const positive = value => finite(value) && value > 0;

/** The leverages 1000x offers, in Classic, Double or Nothing and Blitz alike (docs.jup.ag/user-docs/trade/1000x). */
export const LEVERAGES_1000X = Object.freeze([500, 600, 700, 800, 900, 1000]);

/**
 * The window's starting settings: the least bad paper strategy of the backtest that 1000x can actually trade (the owner,
 * 2026-11-29: "Make the least bad strategy options the default"). research/papers/SCALP-PAPER-BACKTEST.md ranks the
 * 936 strategies by their worst recording; the 100x ones rank higher but 1000x offers only 500x to 1,000x, so of those
 * this is the least bad: enter on any strong call; close on the next strong opposite call, or in profit once the 5 s slope
 * stops going the trade's way; after the hold, a new signal only; 60 s cooldown; swing into the closing call only while it
 * is Very strong; the 1000x payout at 500x. It lost on every recording (-4.9, -2.2, -0.5 and -5.0% of the collateral per
 * trade): least bad is not a winner. The backtest's Very strong had no crowd vote; the window's has one.
 * Only the window reads these: the engine's own fallbacks are unchanged.
 */
export const AUTO_DEFAULTS = Object.freeze({ entryNeed: 'strong', closeOnReversal: false, closeOnOpposite: true, closeOnSecondOpposite: false,
  closeOnTake: true, takeSlopeS: 5, afterHold: 'fresh', cooldownS: 60, swing: true, swingNeed: 'very', swingSlope: false, leverage: 500 });
// Saved settings carry this; one saved before it moves values still on the old defaults to these, once.
export const DEFAULTS_VERSION = 4;

/**
 * Saved window settings move to each newer set of defaults once, step by step, so a choice made after one move is
 * never undone by the next. Pure.
 * - To 2 (AUTO_DEFAULTS): an after-hold reading still on the old default (the call showing) becomes a new signal only,
 *   and a coin's 1000x payout still on the old 1,000x becomes 500x.
 * - To 3: Paper's open delay still on the old 5 s becomes 2 s, about what one measured live press took to land
 *   (the owner, 2026-11-29: "set it to 2s now").
 * - To 4: live Auto gets its own take profit and stop loss, apart from the Order box's, so that a hand call can have
 *   its own while Auto trades. Auto used the Order box's levels before, and counted them only as distances that press
 *   Close, so those are copied to Auto's when they were set that way. The Order box keeps its own.
 * Anything else is kept.
 */
export function moveToDefaults(stored) {
  if (!stored || typeof stored !== 'object') return stored;
  const from = Number.isInteger(stored.defaults) ? stored.defaults : 1;
  if (from >= DEFAULTS_VERSION) return stored;
  let out = { ...stored };
  if (from < 2) {
    const payouts = out.payouts && typeof out.payouts === 'object' && !Array.isArray(out.payouts)
      ? Object.fromEntries(Object.entries(out.payouts).map(([coin, p]) => [coin, p?.model === '1000x' && p.leverage === 1000 ? { ...p, leverage: AUTO_DEFAULTS.leverage } : p]))
      : out.payouts;
    out = { ...out, afterHold: out.afterHold === 'showing' || out.afterHold === undefined ? AUTO_DEFAULTS.afterHold : out.afterHold,
      cooldownS: out.cooldownS === undefined ? AUTO_DEFAULTS.cooldownS : out.cooldownS, payouts };
  }
  if (from < 3 && out.paperTiming && typeof out.paperTiming === 'object' && out.paperTiming.openS === 5) {
    out = { ...out, paperTiming: { ...out.paperTiming, openS: PAPER_TIMING.openS } };
  }
  if (from < 4 && out.autoTakeProfit === undefined && out.autoStopLoss === undefined) {
    const used = out.unit !== 'price' && out.mode === 'close';
    const copy = value => used && typeof value === 'string' ? value : '';
    out = { ...out, autoTakeProfit: copy(out.takeProfit), autoStopLoss: copy(out.stopLoss) };
  }
  return { ...out, defaults: DEFAULTS_VERSION };
}

/** payoutErrors, and a 1000x payout only at a leverage 1000x offers: the window pays paper trades only as they can be traded. */
export function tradeablePayoutErrors(payout) {
  const errors = payoutErrors(payout);
  if (!errors.length && payout.model === '1000x' && !LEVERAGES_1000X.includes(payout.leverage)) {
    errors.push('1000x trades only at 500×, 600×, 700×, 800×, 900× or 1,000×. For a lower leverage choose Perps.');
  }
  return errors;
}

export const AUTO_LIMITS = Object.freeze({
  maxTradesDefault: 3,
  // Live stops after at most this many trades: a cap on real money. Paper may run far longer, or for ever (the owner, 2026-11-29).
  maxTradesCeiling: 20,
  paperMaxTradesCeiling: 10_000,
  // After a close, no new entry for this long, so a flickering call cannot turn into a stream of trades. The owner
  // chooses it (2026-11-29): 0 lets the next strong call in at once; longer suits holding out for a bigger swing.
  cooldownDefaultS: 60,
  cooldownMaxS: 600,
  // The default, in milliseconds.
  cooldownMs: 60_000,
});

/**
 * How a paper trade is paid, chosen by the owner (2026-11-29) so that its result is net of what a real trade costs.
 *
 * '1000x' is the 1000x program's payout arithmetic (scalp-model.js quotePosition, exact on Jupiter's real settlements): a
 * close fee of 0.2 bp of the position size comes out of the collateral, a win under 0.2 bp pays nothing, a larger win pays
 * less than the linear profit (most cut on small moves) and at most 25 times the collateral, less a 3% to 5% win fee, and
 * the position busts 1/leverage less that fee against it.
 *
 * 'perps' is a straight leveraged move less a fee each way (feeBps of the position size), liquidated when the loss
 * leaves only the buffer (bufferBps: the maintenance margin, plus the liquidation fee on the GUM markets) after both fees:
 * 1/leverage - 2 fee - buffer from entry. That reproduces the liquidation distances in docs/JUPITER-PERPS-PAPER.md (6 bp
 * at 250x and 166 bp at 50x on SOL; 18 bp at 50x and 218 bp at 25x on ZEC). Borrow and funding are left out: over a trade
 * of a minute or two they are a small fraction of a basis point (SOL longs paid 0.0015%/h on 2026-11-29). So is the JLP
 * additive impact fee, which a trade pays only when the asset's last-minute long/short flow is above its threshold
 * ($1M on SOL) and the trade adds to it; set the fee higher to model it.
 *
 * Lower leverage puts the liquidation further away (the owner, 2026-11-29); every figure scales with it.
 */
export const PAYOUT_MODELS = Object.freeze(['1000x', 'perps']);
export const LEVERAGE_MAX = 1000;
export const PERPS_FEE_MAX_BPS = 100;
export const PERPS_BUFFER_MAX_BPS = 1000;
export const PAYOUT_DEFAULT = Object.freeze({ model: '1000x', leverage: 1000, feeBps: 7, bufferBps: 20 });

const sign = side => side === 'long' ? 1 : -1;
/** The move from entry to a price in the trade's favour, in basis points. */
const moveBp = (side, entry, price) => sign(side) * (price / entry - 1) * 1e4;

/**
 * How far the price may go against a Perps position before it is liquidated, in bp of entry, before borrow or funding.
 * The open fee has already left the collateral, and the position is liquidated when what is left no longer covers the
 * buffer plus the fee to close it (https://docs.jup.ag/user-docs/trade/perps/liquidation and .../beta-markets#liquidation):
 * 1/leverage - 2 fee - buffer. Null on unusable terms; leverage need not be whole, because the page's may not be.
 */
export function perpsLiquidationBps(leverage, feeBps, bufferBps) {
  return finite(leverage) && leverage >= 1 && finite(feeBps) && finite(bufferBps) ? 1e4 / leverage - 2 * feeBps - bufferBps : null;
}

/** How far the price may go against a paper trade before it is liquidated, in bp of entry; null when the terms are unusable. */
export function liquidationBps(payout) {
  const lev = payout?.leverage;
  if (!Number.isInteger(lev) || lev < 1 || lev > LEVERAGE_MAX) return null;
  if (payout.model === 'perps') return perpsLiquidationBps(lev, payout.feeBps, payout.bufferBps);
  return payout.model === '1000x' ? bustFraction(lev) * 1e4 : null;
}

/**
 * Why these payout terms cannot be used, as plain sentences; empty when they can. `maxLeverage` is the most the Perps
 * market for this coin allows, or null when there is none; it is not used for the 1000x payout.
 */
export function payoutErrors(payout) {
  const errors = [], lev = payout?.leverage;
  if (!PAYOUT_MODELS.includes(payout?.model)) return ['Choose how a paper trade is paid: the 1000x payout or Perps.'];
  if (!Number.isInteger(lev) || lev < 1 || lev > LEVERAGE_MAX) return [`Leverage must be a whole number from 1 to ${LEVERAGE_MAX.toLocaleString('en-US')}.`];
  if (payout.model === 'perps') {
    if (!finite(payout.feeBps) || payout.feeBps < 0 || payout.feeBps > PERPS_FEE_MAX_BPS) errors.push(`The Perps fee must be from 0 to ${PERPS_FEE_MAX_BPS} bp each way.`);
    if (!finite(payout.bufferBps) || payout.bufferBps < 0 || payout.bufferBps > PERPS_BUFFER_MAX_BPS) errors.push(`The liquidation buffer must be from 0 to ${PERPS_BUFFER_MAX_BPS} bp.`);
    if (!Number.isInteger(payout.maxLeverage) || payout.maxLeverage < 1) errors.push('Jupiter Perps has no market for this coin, so there are no Perps terms to pay a paper trade with.');
    else if (lev > payout.maxLeverage) errors.push(`Perps allows at most ${payout.maxLeverage}× on this market.`);
    if (errors.length) return errors;
  }
  const liq = liquidationBps(payout);
  if (!(liq > 0)) errors.push(`At ${lev}× the fees and the buffer use up the whole collateral: the position would be liquidated as it opens.`);
  return errors;
}

/**
 * What a paper trade closed at `exit` made, as a percent of its collateral, after the fees and the payout rules of its
 * terms. A move against it as far as the liquidation distance loses everything. Null on unusable input.
 */
export function paperNet({ payout, side, entry, exit }) {
  if (!positive(entry) || !positive(exit) || (side !== 'long' && side !== 'short')) return null;
  const liq = liquidationBps(payout);
  if (liq === null) return null;
  const move = moveBp(side, entry, exit);
  if (-move >= liq) return { percent: -100, liquidated: true };
  if (payout.model === 'perps') return { percent: Math.max(-100, (move - 2 * payout.feeBps) * payout.leverage / 100), liquidated: false };
  const quote = payoutPercent({ entry, mark: exit, side, leverage: payout.leverage });
  return quote ? { percent: quote.percent, liquidated: quote.liquidated } : null;
}

const cleanPayout = payout => ({ model: payout.model, leverage: payout.leverage,
  feeBps: payout.model === 'perps' ? payout.feeBps : null, bufferBps: payout.model === 'perps' ? payout.bufferBps : null });

/**
 * How a paper trade is timed, in whole seconds (the owner's figures, 2026-11-28). Every press lags: the position starts
 * `openS` after the call. The 1000x page will not close a position for `holdS` after it opens, whatever the signal, and
 * nothing that happens inside the hold counts: a signal in it is dropped, not saved up for the moment the hold ends.
 * The closing rules are read again on each bar from then on. A close then lands a random `closeMinS` to `closeMaxS`
 * after Close is pressed. A trade from a 15 second call therefore takes at least 25 seconds.
 * Auto's own take profit and stop loss are the exception, as they are live (0.42.0, the owner: "paper should act exactly
 * like live"): the live watch triggers on the first fresh quote past a level, even inside the hold, and keeps pressing
 * Close until the page's lock ends. So a paper level crossed inside the hold presses Close the moment the hold ends.
 */
// Open 2 s after the call: about what a measured live press took to land (fill-delay.js; it was 5 s to 2026-11-29).
export const PAPER_TIMING = Object.freeze({ openS: 2, holdS: 15, closeMinS: 5, closeMaxS: 10 });
export const PAPER_TIMING_MAX_S = 60;
// The page's minimum hold on a live position. Closing rules are not looked at inside it, in either mode.
export const LIVE_HOLD_S = 15;

const TIMING_KEYS = Object.freeze(['openS', 'holdS', 'closeMinS', 'closeMaxS']);

/** Why a paper timing cannot be used, as plain sentences; empty when it can. */
export function paperTimingErrors(timing) {
  const errors = [];
  for (const key of TIMING_KEYS) {
    const value = timing?.[key];
    if (!Number.isInteger(value) || value < 0 || value > PAPER_TIMING_MAX_S) {
      errors.push(`Paper timing must be whole seconds from 0 to ${PAPER_TIMING_MAX_S}.`);
      return errors;
    }
  }
  if (timing.closeMinS > timing.closeMaxS) errors.push('The shortest close delay is longer than the longest.');
  return errors;
}

/** The direction of a strong call ('up' or 'down'), or null for anything else, including a call still warming up. */
export function strongSignal(call) {
  return call?.ready === true && call.tier === 'strong' && (call.direction === 'up' || call.direction === 'down') ? call.direction : null;
}

const opposite = side => side === 'long' ? 'down' : 'up';

/** True when the call leans or is strong against a position: the first sign of a reversal not in its favour. */
export function reversalAgainst(call, side) {
  return call?.ready === true && (call.tier === 'strong' || call.tier === 'lean') && call.direction === opposite(side);
}

const clean = options => ({
  closeOnReversal: options?.closeOnReversal === true,
  closeOnOpposite: options?.closeOnOpposite === true,
  // Close on the second strong call against the trade, not the first (the owner, 2026-11-29). Counted after the hold:
  // each time the call turns strong against it is one, however long it stays so.
  closeOnSecondOpposite: options?.closeOnSecondOpposite === true,
  // Take what you can get (the owner, 2026-11-29): close a trade that is in profit after fees as soon as the slope over
  // `takeSlopeS` seconds stops going its way (not up for a long, not down for a short). It never closes a losing trade.
  closeOnTake: options?.closeOnTake === true,
  takeSlopeS: TAKE_SLOPES.includes(options?.takeSlopeS) ? options.takeSlopeS : TAKE_SLOPE_DEFAULT_S,
  // Seconds after a close before a new entry may be pressed.
  cooldownS: options?.cooldownS === undefined ? AUTO_LIMITS.cooldownDefaultS : options.cooldownS,
  // Swing: a trade closed by a strong call the other way is followed by one that way, as soon as the close has landed and
  // while that call still shows; it does not wait for the cooldown or for a new call.
  swing: options?.swing === true,
  // Swing filters (the owner, 2026-11-29). swingNeed 'very': swing only while the closing call is Very strong (the window's
  // reading, passed in the entry context); 'strong' (the default): the strong call is enough. swingSlope: swing only while
  // the slope over swingSlopeS seconds points the new way. Until they are met the swing waits, as long as the call shows.
  swingNeed: options?.swingNeed === 'very' ? 'very' : 'strong',
  swingSlope: options?.swingSlope === true,
  swingSlopeS: TAKE_SLOPES.includes(options?.swingSlopeS) ? options.swingSlopeS : TAKE_SLOPE_DEFAULT_S,
  hasStop: options?.hasStop === true,
  maxTrades: options?.maxTrades,
  // Paper only: no trade cap; it runs until switched off or stopped by something it cannot explain.
  forever: options?.forever === true,
  // Which new strong calls open a trade (the owner, 2026-11-29): 'strong' any; 'turn' only one that is also a Turn;
  // 'very' only one that is also Very strong (both read by the window and passed in the context). A swing is not filtered here.
  entryNeed: ['turn', 'very'].includes(options?.entryNeed) ? options.entryNeed : 'strong',
  // What counts as a closing signal once the hold is over (the owner asked for both to be tried, 2026-11-28):
  // 'showing' closes on a call that is against the trade on a bar after the hold, however long it has been so;
  // 'fresh' closes only on a signal that begins after the hold: the call has to turn against the trade on a bar when it was not
  // against it on the bar before, so a call that turned inside the hold and stays there never closes it.
  afterHold: options?.afterHold === 'fresh' ? 'fresh' : 'showing',
});

/** The slope windows "take what you can get" can watch: the window's slope ladder. */
export const TAKE_SLOPES = Object.freeze([...SCORE_HORIZONS]);
export const TAKE_SLOPE_DEFAULT_S = 5;

/** The direction of the slope over `window` seconds (+1, -1 or 0), or null when it is not ready. */
const slopeVote = (slopes, window) => {
  const row = Array.isArray(slopes) ? slopes.find(item => item?.window === window) : null;
  return row?.ready === true && (row.slopeVote === 1 || row.slopeVote === -1 || row.slopeVote === 0) ? row.slopeVote : null;
};

/** Why these options cannot run in this mode, as a list of plain sentences; empty when they can. */
export function optionErrors(mode, options) {
  const errors = [], o = clean(options);
  const ceiling = mode === 'paper' ? AUTO_LIMITS.paperMaxTradesCeiling : AUTO_LIMITS.maxTradesCeiling;
  if (o.forever && mode !== 'paper') errors.push(`Run forever is for Paper only: a live run stops after at most ${AUTO_LIMITS.maxTradesCeiling} trades.`);
  else if (!o.forever && (!Number.isInteger(o.maxTrades) || o.maxTrades < 1 || o.maxTrades > ceiling)) {
    errors.push(`Max trades must be a whole number from 1 to ${ceiling.toLocaleString('en-US')}${mode === 'paper' ? '' : ' for a live run'}.`);
  }
  if (!Number.isInteger(o.cooldownS) || o.cooldownS < 0 || o.cooldownS > AUTO_LIMITS.cooldownMaxS) {
    errors.push(`The cooldown must be whole seconds from 0 to ${AUTO_LIMITS.cooldownMaxS}.`);
  }
  // Take what you can get is not counted as a way out: it never closes a trade that is losing.
  // Auto's stop loss is a way out in Paper as it is live (0.42.0). The paper bots never carry one (hasStop false).
  const signalExit = o.closeOnReversal || o.closeOnOpposite || o.closeOnSecondOpposite, way = signalExit || o.hasStop;
  if (!way && o.closeOnTake) errors.push('Take what you can get closes only a trade in profit, so it is not a way out on its own: turn another closing rule On, or set Auto’s stop loss.');
  else if (mode === 'paper' && !way) errors.push('A paper trade needs a way out: Auto’s stop loss, or a closing rule turned On. Without one it would never end.');
  else if (mode === 'live' && !way) errors.push('A live auto trade needs a way out: Auto’s stop loss, or a closing rule turned On. Without one nothing would end the trade but the bust.');
  return errors;
}

/** Auto's take profit and stop loss for a run, as distances in bp from entry: each a positive number or null (no level). */
export const cleanLevels = levels => {
  const one = value => typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null;
  return { takeProfitBps: one(levels?.takeProfitBps), stopLossBps: one(levels?.stopLossBps) };
};

/**
 * Why Auto's levels cannot be played in Paper on these terms; empty when they can. The live entry refuses a stop at or
 * beyond the bust distance (entry-plan.js validateEntry), so Paper refuses one at or beyond its liquidation distance.
 */
export function paperLevelErrors(levels, payout) {
  const errors = [];
  for (const [key, label] of [['takeProfitBps', 'Auto’s take profit'], ['stopLossBps', 'Auto’s stop loss']]) {
    const value = levels?.[key];
    if (value !== null && value !== undefined && !(typeof value === 'number' && Number.isFinite(value) && value > 0)) errors.push(`${label} must be a positive distance in basis points.`);
  }
  const stop = cleanLevels(levels).stopLossBps, liq = payout ? liquidationBps(payout) : null;
  if (stop !== null && liq !== null && stop >= liq) errors.push(`Auto’s stop loss is at or beyond the liquidation distance (${liq.toFixed(1)} bp at ${payout.leverage.toLocaleString('en-US')}×); the trade would be liquidated first.`);
  return errors;
}

const LEVEL_LABEL = Object.freeze({ takeProfit: 'take profit', stopLoss: 'stop loss' });
const closeLabel = reason => LEVEL_LABEL[reason] ?? reason;

export class AutoTrader {
  #mode = 'off';
  #options = clean({});
  #timing = { ...PAPER_TIMING };
  #payout = cleanPayout(PAYOUT_DEFAULT);
  // Auto's take profit and stop loss for the run, in bp from entry. Paper plays them; a live run only records them here,
  // because the window's own watch (exit-guard.js) acts on the live trade.
  #levels = cleanLevels(null);
  #random;
  #agentTerms;
  // After a close on a strong call the other way, with Swing on: { direction } of that call, until it stops showing.
  #swing = null;
  #seq = 0;
  #lastSignal = null;
  #position = null;
  #pending = false;
  // When the entry was asked for; for paper also when it lands: { side, pressedMs, landsMs }.
  #entry = null;
  #trades = 0;
  #lastCloseMs = null;
  #results = [];
  #log = [];
  #stopped = '';

  /** `random` returns a number in [0, 1) and picks each paper close delay; tests pass a fixed one. */
  constructor({ random = Math.random, agentTerms = false } = {}) {
    this.#agentTerms = agentTerms;
    this.#random = random;
  }

  #note(event, detail, nowMs) {
    this.#log.push({ at: nowMs, event, ...detail });
    if (this.#log.length > 60) this.#log.shift();
  }

  /** Start waiting for the next strong call. A strong call that is already showing does not count: it must clear or turn first. */
  start({ mode, options, call, nowMs, timing = PAPER_TIMING, payout = PAYOUT_DEFAULT, levels = null }) {
    if (mode !== 'paper' && mode !== 'live') return { ok: false, errors: ['Unknown auto mode.'] };
    if (this.#mode !== 'off') return { ok: false, errors: ['Auto is already running.'] };
    if (this.#agentTerms && (mode !== 'paper' || !Object.entries(AGENT_PAYOUT).every(([k, v]) => payout?.[k] === v))) {
      return { ok: false, errors: ['The agent requires its 500× paper terms.'] };
    }
    const lv = cleanLevels(levels);
    // In Paper the stop that counts as a way out is the one this run plays, not what the box claims.
    const opts = mode === 'paper' ? { ...options, hasStop: lv.stopLossBps !== null } : options;
    const errors = optionErrors(mode, opts);
    if (mode === 'paper') {
      const payoutBad = payoutErrors(payout);
      errors.push(...paperTimingErrors(timing), ...payoutBad, ...(payoutBad.length ? [] : paperLevelErrors(levels, payout)));
    }
    if (this.#position || this.#pending) errors.push('A trade from this window is still open.');
    if (errors.length) return { ok: false, errors };
    this.#mode = mode;
    this.#options = clean(opts);
    this.#levels = lv;
    // Fixed for the run: a trade under way keeps the timing it started with.
    if (mode === 'paper') { this.#timing = Object.fromEntries(TIMING_KEYS.map(key => [key, timing[key]])); this.#payout = cleanPayout(payout); }
    this.#lastSignal = strongSignal(call);
    this.#swing = null;
    this.#trades = 0;
    this.#lastCloseMs = null;
    this.#stopped = '';
    this.#note('started', { mode, ...this.#options, ...this.#levels, ...(mode === 'paper' ? { ...this.#timing, payout: this.#payout.model, leverage: this.#payout.leverage } : {}) }, nowMs);
    return { ok: true, errors: [] };
  }

  /**
   * Stop acting, entries and signal exits both. A live trade that is open stays open: the window must say so, because a
   * trade with no stop loss then has no exit left. A paper trade under way is dropped and not counted: it never
   * reached its timed close. Returns 'entry' or 'position' when one was dropped, else null.
   */
  stop(reason, nowMs) {
    if (this.#mode === 'off') return null;
    const paper = this.#mode === 'paper';
    const dropped = paper ? (this.#position ? 'position' : this.#entry ? 'entry' : null) : null;
    this.#note('stopped', { reason, open: Boolean(this.#position), ...(dropped ? { dropped } : {}) }, nowMs);
    if (paper) this.#position = null;
    this.#entry = null;
    this.#swing = null;
    this.#mode = 'off';
    this.#pending = false;
    this.#stopped = reason;
    return dropped;
  }

  /** Change the exit options while running. Refused if the result would leave a trade with no way out. */
  update(options) {
    const merged = { ...this.#options, ...options };
    const errors = this.#mode === 'off' ? [] : optionErrors(this.#mode, merged);
    if (errors.length) return { ok: false, errors };
    this.#options = clean(merged);
    return { ok: true, errors: [] };
  }

  get mode() { return this.#mode; }
  get position() {
    const p = this.#position;
    return p ? { ...p, ...(p.close ? { close: { ...p.close } } : {}), ...(p.levels ? { levels: { ...p.levels } } : {}) } : null;
  }
  get busy() { return this.#pending || Boolean(this.#position); }
  get timing() { return { ...this.#timing }; }
  get payout() { return { ...this.#payout }; }
  get levels() { return { ...this.#levels }; }

  /**
   * One closed bar. `block` is why an entry could not be pressed right now ('' when it could). `price` is the fresh oracle
   * price (null when there is none) and `slopes` the window's slope ladder: "take what you can get" reads both.
   * Returns { type: 'open', side, paper } or { type: 'close', reason } or null. A paper action also carries when it
   * lands (`landsMs`); a paper close also carries when Close was pressed (`pressMs`, the moment of the signal: it is never queued behind the hold).
   */
  onCall({ call, nowMs, block = '', price = null, slopes = null, context = null }) {
    if (this.#mode === 'off') return null;
    const signal = strongSignal(call), fresh = signal !== null && signal !== this.#lastSignal;
    this.#lastSignal = signal;
    const position = this.#position;
    if (position) {
      if (position.closing) return null;
      // Nothing inside the hold counts. A signal that started in it is read again once the hold is over, as a call
      // showing then, not as one that fired earlier.
      if (nowMs < position.holdUntilMs) {
        // The hold does not fire anything, but the call is still watched: 'fresh' needs to know what it was doing at its end.
        position.seen = { opposite: signal === opposite(position.side), reversal: reversalAgainst(call, position.side) };
        if (!position.holdNoted) { position.holdNoted = true; this.#note('hold', { side: position.side, untilS: (position.holdUntilMs - nowMs) / 1000 }, nowMs); }
        return null;
      }
      let reason = null;
      // 'fresh': a rule fires only on the bar it turns against the trade. 'showing': any bar against it counts.
      const freshOnly = this.#options.afterHold === 'fresh', was = position.seen;
      const { nowOpposite, nowReversal } = this.#track(position, call, signal);
      if (this.#options.closeOnOpposite && nowOpposite && (!freshOnly || !was.opposite)) reason = 'opposite';
      else if (this.#options.closeOnSecondOpposite && position.oppositeCalls >= 2) reason = 'second';
      else if (this.#options.closeOnReversal && nowReversal && (!freshOnly || !was.reversal)) reason = 'reversal';
      else if (this.#options.closeOnTake && this.#takeNow(position, price, slopes)) reason = 'take';
      if (!reason) return null;
      position.closing = true;
      if (this.#mode === 'paper') {
        // Past the hold: Close is pressed now, and the close takes its delay.
        const t = this.#timing, pressMs = nowMs;
        const delayMs = Math.round((t.closeMinS + this.#random() * (t.closeMaxS - t.closeMinS)) * 1000);
        position.close = { reason, signalMs: nowMs, pressMs, landsMs: pressMs + delayMs };
        this.#note('close-signal', { reason, afterHold: this.#options.afterHold, side: position.side, pressInS: (pressMs - nowMs) / 1000, landsInS: (pressMs + delayMs - nowMs) / 1000 }, nowMs);
        return { type: 'close', reason, paper: true, pressMs, landsMs: pressMs + delayMs };
      }
      this.#note('close-signal', { reason, afterHold: this.#options.afterHold, side: position.side }, nowMs);
      return { type: 'close', reason };
    }
    if (this.#pending) return null;
    // A swing waits only as long as the call that closed the last trade still shows.
    if (this.#swing && signal !== this.#swing.direction) this.#swing = null;
    const swinging = this.#swing !== null;
    if (!fresh && !swinging) return null;
    if (!this.#options.forever && this.#trades >= this.#options.maxTrades) {
      this.stop(`reached its limit of ${this.#options.maxTrades} trade${this.#options.maxTrades === 1 ? '' : 's'}`, nowMs);
      return null;
    }
    if (!swinging && this.#options.entryNeed !== 'strong') {
      const read = this.#options.entryNeed === 'turn' ? context?.turn : context?.veryStrong;
      if (read !== signal) {
        this.#note('skipped', { signal, why: this.#options.entryNeed === 'turn' ? 'not a Turn' : 'not Very strong' }, nowMs);
        return null;
      }
    }
    if (!swinging && this.#lastCloseMs !== null && nowMs - this.#lastCloseMs < this.#options.cooldownS * 1000) {
      this.#note('skipped', { signal, why: 'cooling down after the last trade' }, nowMs);
      return null;
    }
    if (swinging) {
      const why = this.#swingWait(slopes, context);
      this.#swing.why = why;
      if (why) {
        if (!this.#swing.waitNoted) { this.#swing.waitNoted = true; this.#note('swing-waiting', { signal, why }, nowMs); }
        return null;
      }
    }
    if (block) {
      // A swing is tried again on the next bar while its call shows; it is noted once.
      if (!swinging || !this.#swing.noted) this.#note('skipped', { signal, why: block, ...(swinging ? { swing: true } : {}) }, nowMs);
      if (swinging) this.#swing.noted = true;
      return null;
    }
    this.#swing = null;
    this.#pending = true;
    const side = signal === 'up' ? 'long' : 'short', paper = this.#mode === 'paper';
    this.#entry = { side, pressedMs: nowMs, landsMs: paper ? nowMs + this.#timing.openS * 1000 : null,
      callTier: call?.tier ?? null, callNet: finite(call?.net) ? call.net : null, swing: swinging,
      // What else the window read at the call (the crowd, the shape, Very strong), kept with the trade for analysis.
      context: context && typeof context === 'object' ? { ...context } : null };
    this.#note('entry-signal', { signal, ...(swinging ? { swing: true } : {}), ...(paper ? { landsInS: this.#timing.openS } : {}) }, nowMs);
    return paper ? { type: 'open', side, paper, landsMs: this.#entry.landsMs } : { type: 'open', side, paper };
  }

  /** Why a swing may not open yet under its filters, or '' when it may. */
  #swingWait(slopes, context) {
    const direction = this.#swing.direction, o = this.#options;
    if (o.swingNeed === 'very' && context?.veryStrong !== direction) return 'the call is not Very strong';
    if (o.swingSlope && slopeVote(slopes, o.swingSlopeS) !== (direction === 'up' ? 1 : -1)) return `the ${o.swingSlopeS} s slope does not point ${direction}`;
    return '';
  }

  /**
   * Read a call against an open position past its hold: what it shows now, and one more strong call against the trade
   * when it turns so. Under 'showing' a strong call already against the trade when the hold ends is the first; under
   * 'fresh' only one that turns after the hold counts. Its own record of the bar before, so that a retried close does
   * not count the same call twice.
   */
  #track(position, call, signal) {
    const freshOnly = this.#options.afterHold === 'fresh', was = position.seen;
    const nowOpposite = signal === opposite(position.side), nowReversal = reversalAgainst(call, position.side);
    position.seen = { opposite: nowOpposite, reversal: nowReversal };
    const before = position.counting ? position.lastOpposite : freshOnly ? was.opposite : false;
    position.counting = true;
    position.lastOpposite = nowOpposite;
    if (nowOpposite && !before) position.oppositeCalls += 1;
    return { nowOpposite, nowReversal };
  }

  /**
   * A bar that closed in the same batch as a later one (the feed skipped a second and both closed at once): only the
   * last bar is acted on, but each is counted, so that a strong call against the trade on an earlier bar of the batch
   * is not missed by "the second strong opposite call". It never opens or closes anything.
   */
  noteCall({ call, nowMs }) {
    const position = this.#position;
    if (this.#mode === 'off' || !position || position.closing) return;
    const signal = strongSignal(call);
    if (nowMs < position.holdUntilMs) { position.seen = { opposite: signal === opposite(position.side), reversal: reversalAgainst(call, position.side) }; return; }
    this.#track(position, call, signal);
  }

  /**
   * In profit after fees and the slope no longer going its way. A paper trade is valued by its own terms; a live one by the
   * page's payout at the leverage it was listed with. With no price, no slope or no leverage the rule does not fire.
   */
  #takeNow(position, price, slopes) {
    if (!positive(price)) return false;
    const vote = slopeVote(slopes, this.#options.takeSlopeS);
    if (vote === null || vote === sign(position.side)) return false;
    const terms = this.#mode === 'paper' ? this.#payout : Number.isInteger(position.leverage) ? { model: '1000x', leverage: position.leverage } : null;
    const net = terms ? (this.#agentTerms ? agentNet : paperNet)({ payout: terms, side: position.side, entry: position.entry, exit: price }) : null;
    return net !== null && !net.liquidated && net.percent > 0;
  }

  /**
   * The trade is open: for a live trade, the position was listed with its real entry price; for a paper one, the
   * entry has landed. A paper position cannot close until its hold has passed. `leverage` is a live position's own,
   * as listed; "take what you can get" values a live trade with it.
   */
  opened({ side, price, nowMs, leverage = null }) {
    if (!['long', 'short'].includes(side) || !positive(price)) return false;
    const pressedMs = this.#entry?.pressedMs ?? nowMs, from = this.#entry, paper = this.#mode === 'paper';
    this.#pending = false;
    this.#entry = null;
    this.#position = { side, entry: price, atMs: nowMs, pressedMs, closing: false,
      holdUntilMs: nowMs + (paper ? this.#timing.holdS : LIVE_HOLD_S) * 1000, close: null, holdNoted: false, seen: { opposite: false, reversal: false },
      leverage: Number.isInteger(leverage) && leverage > 0 ? leverage : null, counting: false, lastOpposite: false, oppositeCalls: 0, callTier: from?.callTier ?? null, callNet: from?.callNet ?? null, swing: from?.swing === true,
      context: from?.context ?? null,
      // Paper only: how far the price has gone for and against the trade while open, and where it is liquidated.
      bestBp: paper ? 0 : null, worstBp: paper ? 0 : null, liqBps: paper ? (this.#agentTerms ? AGENT_BUST_BP : liquidationBps(this.#payout)) : null,
      // Paper only: Auto's levels as prices from this entry, resolved exactly as the live watch resolves them.
      levels: paper ? this.#paperLevels(side, price) : null };
    this.#trades += 1;
    this.#note('opened', { side, price, ...(this.#mode === 'paper' ? { lateS: (nowMs - pressedMs) / 1000 } : {}) }, nowMs);
    return true;
  }

  /**
   * Move a paper trade on the clock. An entry lands once its time has come, at the price then; with no fresh price at
   * that moment its entry is unknown and auto stops, as it does for a live entry it cannot state. A close lands at the
   * first fresh price from its time on: the position stays open until a price can end it.
   * Returns 'opened', 'level' (Auto's take profit or stop loss was reached and Close is pressed), 'closed', 'liquidated',
   * 'failed' or null.
   */
  paperStep({ nowMs, price }) {
    if (this.#mode !== 'paper') return null;
    const entry = this.#entry;
    if (entry && nowMs >= entry.landsMs) {
      if (!positive(price)) { this.#entry = null; this.entryFailed('no fresh price when it landed', nowMs); return 'failed'; }
      this.opened({ side: entry.side, price, nowMs });
      return 'opened';
    }
    const position = this.#position;
    if (position && positive(price)) {
      // Liquidation does not wait for the hold or for a close that is under way: the page would end the trade there.
      const move = moveBp(position.side, position.entry, price);
      position.bestBp = Math.max(position.bestBp, move);
      position.worstBp = Math.min(position.worstBp, move);
      const estimate = this.#agentTerms ? agentNet({ side: position.side, entry: position.entry, exit: price }) : null;
      if (this.#agentTerms ? estimate?.liquidated : position.liqBps !== null && -move >= position.liqBps) {
        this.closed({ price, nowMs, reason: 'liquidated' });
        return 'liquidated';
      }
      if (this.#agentTerms && (estimate?.capped || nowMs - position.atMs >= 86_400_000)) {
        this.closed({ price, nowMs, reason: estimate?.capped ? 'profit cap' : '24h' });
        return 'closed';
      }
    }
    // Auto's take profit and stop loss, as the live watch plays them: the first fresh price past a level presses Close,
    // inside the hold too (the press waits for the hold to end, as the live one waits out the page's lock). A close
    // already out, from a level or a rule, is never pressed twice.
    let pressed = false;
    if (position && !position.closing && position.levels && positive(price)) {
      const reason = crossed({ side: position.side, price, ...position.levels });
      if (reason) {
        const t = this.#timing, pressMs = Math.max(nowMs, position.holdUntilMs);
        const delayMs = Math.round((t.closeMinS + this.#random() * (t.closeMaxS - t.closeMinS)) * 1000);
        position.closing = true;
        position.close = { reason, signalMs: nowMs, pressMs, landsMs: pressMs + delayMs, price, level: position.levels[reason] };
        this.#note('level', { reason, side: position.side, price, level: position.levels[reason], pressInS: (pressMs - nowMs) / 1000, landsInS: (pressMs + delayMs - nowMs) / 1000 }, nowMs);
        pressed = true;
      }
    }
    const close = position?.close;
    if (close && nowMs >= close.landsMs && positive(price)) {
      this.closed({ price, nowMs, reason: close.reason });
      return 'closed';
    }
    return pressed ? 'level' : null;
  }

  /** A close signal could not be acted on this second (no fresh price): let the next bar raise it again. */
  retryClose() {
    if (this.#position) { this.#position.closing = false; this.#position.seen = { opposite: false, reversal: false }; }
  }

  /** The entry did not happen (or its outcome is unknown). Auto stops: it never retries, and never guesses. */
  entryFailed(reason, nowMs) {
    this.#pending = false;
    this.#entry = null;
    this.stop(`the entry did not go through (${reason})`, nowMs);
  }

  #paperLevels(side, entry) {
    const { takeProfitBps: tp, stopLossBps: sl } = this.#levels;
    if (tp === null && sl === null) return null;
    const out = resolveLevels({ unit: 'bp', takeProfitText: tp === null ? '' : String(tp), stopLossText: sl === null ? '' : String(sl), position: { side, entry } });
    return out.errors.length ? null : { takeProfit: out.takeProfit, stopLoss: out.stopLoss };
  }

  /** The trade has ended. `price` is the last price seen, so a live result is an estimate. */
  closed({ price, nowMs, reason = null }) {
    const position = this.#position;
    if (!position) return null;
    this.#position = null;
    this.#lastCloseMs = nowMs;
    const paper = this.#mode === 'paper', priced = positive(price);
    const bp = priced ? moveBp(position.side, position.entry, price) : null;
    if (paper && priced) { position.bestBp = Math.max(position.bestBp, bp); position.worstBp = Math.min(position.worstBp, bp); }
    // A paper trade is paid by its terms; a live one is left to the page, so only its price move is estimated here.
    const net = paper && priced ? (reason === 'liquidated' ? { percent: -100, liquidated: true } : (this.#agentTerms ? agentNet : paperNet)({ payout: this.#payout, side: position.side, entry: position.entry, exit: price })) : null;
    const terms = paper ? this.#payout : { model: null, leverage: null, feeBps: null, bufferBps: null };
    // heldMs: from the open landing to the close; tookMs: from the entry press (the call) to the close.
    const result = { id: ++this.#seq, side: position.side, entry: position.entry, exit: priced ? price : null, bp, reason, paper, atMs: nowMs,
      heldMs: nowMs - position.atMs, tookMs: nowMs - position.pressedMs, ...(position.close ? { closeSignalMs: position.close.signalMs, closePressMs: position.close.pressMs } : {}),
      callMs: position.pressedMs, openMs: position.atMs, holdUntilMs: position.holdUntilMs, callTier: position.callTier, callNet: position.callNet, swing: position.swing,
      oppositeCalls: position.oppositeCalls, bestBp: position.bestBp, worstBp: position.worstBp, liqBps: position.liqBps,
      netPct: net ? net.percent : null, liquidated: net ? net.liquidated : null, payout: terms.model, leverage: terms.leverage, feeBps: terms.feeBps, bufferBps: terms.bufferBps,
      takeProfitBps: this.#levels.takeProfitBps, stopLossBps: this.#levels.stopLossBps,
      options: { ...this.#options }, timing: paper ? { ...this.#timing } : null, context: position.context ? { ...position.context } : null };
    this.#results.push(result);
    if (this.#results.length > 200) this.#results.shift();
    this.#note('closed', { reason, bp, ...(net ? { netPct: net.percent } : {}), ...(paper ? { tookS: result.tookMs / 1000 } : {}) }, nowMs);
    // Swing: the call that closed the trade opens the next one, once the close has landed.
    if (this.#options.swing && (reason === 'opposite' || reason === 'second') && this.#mode !== 'off') this.#swing = { direction: opposite(position.side), noted: false };
    return { ...result, options: { ...result.options }, timing: result.timing ? { ...result.timing } : null, context: result.context ? { ...result.context } : null };
  }

  /** A short line for the window. With the time, a paper trade says how long until its next step. */
  status(nowMs = null) {
    const o = this.#options, left = `${this.#trades}/${o.forever ? '∞' : o.maxTrades}`;
    if (this.#mode === 'off') return this.#stopped ? `Auto stopped: ${this.#stopped}.` : 'Auto is off.';
    const mode = this.#mode === 'paper' ? 'Paper' : 'LIVE', timed = this.#mode === 'paper' && finite(nowMs);
    const secs = ms => `${Math.max(0, Math.ceil(ms / 1000))} s`;
    if (this.#pending) return timed && this.#entry ? `Paper: ${this.#entry.side} pressed, the position starts in ${secs(this.#entry.landsMs - nowMs)}. Trades ${left}.` : `${mode}: opening a trade…`;
    if (this.#position) {
      const p = this.#position;
      if (timed && p.close) {
        // A close lands only on a fresh price: with none, it waits, and the line says so instead of counting past zero.
        const overdue = nowMs - p.close.landsMs;
        const why = closeLabel(p.close.reason), waits = p.close.pressMs > nowMs ? `Close is pressed when the hold ends in ${secs(p.close.pressMs - nowMs)}, and ` : '';
        return overdue > 2000 ? `Paper: ${p.side} from ${p.entry}, closing (${why}): the close is ${secs(overdue)} overdue, waiting for a fresh price. Trades ${left}.`
          : `Paper: ${p.side} from ${p.entry}, closing (${why}): ${waits}the close lands in ${secs(p.close.landsMs - nowMs)}. Trades ${left}.`;
      }
      const hold = timed && nowMs < p.holdUntilMs ? `, no close for ${secs(p.holdUntilMs - nowMs)}` : '';
      const liq = p.liqBps !== null ? `, liquidated ${p.liqBps.toFixed(1)} bp against` : '';
      const lv = this.#levels, levels = p.levels ? `, ${[lv.takeProfitBps !== null ? `take profit ${lv.takeProfitBps} bp` : '', lv.stopLossBps !== null ? `stop loss ${lv.stopLossBps} bp` : ''].filter(Boolean).join(', ')}` : '';
      return `${mode}: ${p.side} open from ${p.entry}${hold}${levels}${liq}${p.closing ? ', closing now' : ''}. Trades ${left}.`;
    }
    if (this.#swing) {
      const side = this.#swing.direction === 'up' ? 'long' : 'short';
      return this.#swing.why ? `${mode}: a swing ${side} waits while the call shows: ${this.#swing.why}. Trades ${left}.`
        : `${mode}: swinging ${side} on the call that closed the last trade. Trades ${left}.`;
    }
    return `${mode}: waiting for the next strong call. Trades ${left}.`;
  }

  /**
   * n: trades with a price at the close. wins: those the price moved for. ahead: paper trades that made money after fees
   * and the payout rules; netPct their total, as a percent of one trade's collateral (every trade puts up the same).
   */
  summary() {
    const done = this.#results.filter(r => r.bp !== null), paid = done.filter(r => r.netPct !== null);
    return { n: done.length, wins: done.filter(r => r.bp > 0).length, bp: done.reduce((sum, r) => sum + r.bp, 0),
      paid: paid.length, ahead: paid.filter(r => r.netPct > 0).length, netPct: paid.reduce((sum, r) => sum + r.netPct, 0),
      liquidated: paid.filter(r => r.liquidated).length };
  }

  snapshot() {
    return { mode: this.#mode, options: { ...this.#options }, timing: { ...this.#timing }, payout: { ...this.#payout }, levels: { ...this.#levels }, swing: this.#swing ? { ...this.#swing } : null,
      position: this.position, pending: this.#pending,
      entry: this.#entry ? { ...this.#entry } : null, trades: this.#trades,
      results: this.#results.map(r => ({ ...r, options: { ...r.options }, timing: r.timing ? { ...r.timing } : null, context: r.context ? { ...r.context } : null })), log: this.#log.map(e => ({ ...e })), stopped: this.#stopped };
  }
}

/** The timeframes the window offers: how far ahead a call looks, and the length of the timer's move, countdown and window. */
// 5, 10 and 60 seconds were added on 2026-11-29 (the owner): every reading has a recorded hit rate at each of them too.
export const TIMEFRAMES = Object.freeze([5, 10, 15, 20, 30, 60]);

export const MOVE_LIMITS = Object.freeze({
  // The defaults, for the 30 second timeframe. The move, the countdown and the window all take the chosen timeframe.
  windowS: 30,
  // The usual noise is measured on the bars before the move, never on the move itself.
  sigmaBars: 600,
  minSigmaBars: 300,
  // After a window closes, no new timer for this long.
  lockMs: 60_000,
  kDefault: 4,
  kMin: 2,
  kMax: 10,
  // Median of |N(0,1)|: the size of the middle 30 second move, in sigmas.
  medianAbs: 0.6745,
});

/**
 * A big move is a move over one timeframe (30 seconds unless chosen otherwise) of k times the usual noise over that
 * time. It starts a countdown of one timeframe to the moment the move's followers are expected, then holds a window
 * of one timeframe open and scores it afterwards.
 * Direction is not predicted: the study found the next minute moves 1.3 to 2 times as far, either way.
 */
export class MoveTimer {
  #k = MOVE_LIMITS.kDefault;
  #windowS = MOVE_LIMITS.windowS;
  #phase = 'idle';
  #trigger = null;
  #dueMs = 0;
  #untilMs = 0;
  #startPrice = null;
  #typicalBp = null;
  #lockUntilMs = 0;
  #last = null;
  #tally = { n: 0, bigger: 0 };

  get threshold() { return this.#k; }

  setThreshold(k) {
    if (!finite(k) || k < MOVE_LIMITS.kMin || k > MOVE_LIMITS.kMax) return false;
    this.#k = k;
    return true;
  }

  get timeframe() { return this.#windowS; }

  /** Change the timeframe. Anything under way is dropped: its countdown and scoring were for the other length. */
  setTimeframe(seconds) {
    if (!TIMEFRAMES.includes(seconds)) return false;
    this.#windowS = seconds;
    this.reset();
    // Scored against a different length: counts from the other timeframe would not mean the same.
    this.#tally = { n: 0, bigger: 0 };
    this.#last = null;
    return true;
  }

  /** Closed bars so far (oldest first, each with a `close`). Returns 'triggered' on the bar that starts a countdown. */
  onBars(bars, nowMs) {
    if (this.#phase !== 'idle' || nowMs < this.#lockUntilMs) return null;
    const W = this.#windowS, last = bars.length - 1;
    if (last < W + MOVE_LIMITS.minSigmaBars) return null;
    const close = i => bars[i].close;
    if (![close(last), close(last - W)].every(positive)) return null;
    const move = Math.log(close(last) / close(last - W)) * 1e4;
    const end = last - W, from = Math.max(1, end - MOVE_LIMITS.sigmaBars + 1), returns = [];
    for (let i = from; i <= end; i++) {
      if (!positive(close(i)) || !positive(close(i - 1))) return null;
      returns.push(Math.log(close(i) / close(i - 1)) * 1e4);
    }
    if (returns.length < MOVE_LIMITS.minSigmaBars) return null;
    const mean = returns.reduce((s, v) => s + v, 0) / returns.length;
    const sd = Math.sqrt(returns.reduce((s, v) => s + (v - mean) ** 2, 0) / (returns.length - 1));
    if (!(sd > 0)) return null;
    const z = move / (sd * Math.sqrt(W));
    if (Math.abs(z) < this.#k) return null;
    this.#trigger = { atMs: nowMs, dir: move > 0 ? 'up' : 'down', bp: move, z, sigmaBp: sd };
    this.#dueMs = nowMs + this.#windowS * 1000;
    this.#phase = 'counting';
    return 'triggered';
  }

  /** Move the clock. Returns 'open' when the window starts and 'done' when it has been scored. */
  step({ nowMs, price }) {
    if (this.#phase === 'counting' && nowMs >= this.#dueMs) {
      if (!positive(price)) { this.#abandon(nowMs, 'no price'); return 'done'; }
      this.#phase = 'open';
      this.#untilMs = nowMs + this.#windowS * 1000;
      this.#startPrice = price;
      this.#typicalBp = MOVE_LIMITS.medianAbs * this.#trigger.sigmaBp * Math.sqrt(this.#windowS);
      return 'open';
    }
    if (this.#phase === 'open' && nowMs >= this.#untilMs) {
      if (!positive(price)) { this.#abandon(nowMs, 'no price'); return 'done'; }
      const moved = Math.abs(Math.log(price / this.#startPrice)) * 1e4, bigger = moved > this.#typicalBp;
      this.#tally.n += 1;
      if (bigger) this.#tally.bigger += 1;
      this.#last = { movedBp: moved, typicalBp: this.#typicalBp, bigger, trigger: { ...this.#trigger } };
      this.#finish(nowMs);
      return 'done';
    }
    return null;
  }

  #abandon(nowMs, why) {
    this.#last = { abandoned: why, trigger: { ...this.#trigger } };
    this.#finish(nowMs);
  }

  #finish(nowMs) {
    this.#phase = 'idle';
    this.#lockUntilMs = nowMs + MOVE_LIMITS.lockMs;
    this.#trigger = null;
    this.#startPrice = null;
  }

  /** Forget a countdown when the price stream breaks: bars across a gap prove nothing. */
  reset() {
    this.#phase = 'idle'; this.#trigger = null; this.#startPrice = null; this.#lockUntilMs = 0;
  }

  snapshot(nowMs) {
    const remainingMs = this.#phase === 'counting' ? Math.max(0, this.#dueMs - nowMs) : this.#phase === 'open' ? Math.max(0, this.#untilMs - nowMs) : null;
    return { phase: this.#phase, threshold: this.#k, timeframe: this.#windowS, trigger: this.#trigger ? { ...this.#trigger } : null, remainingMs,
      last: this.#last ? { ...this.#last } : null, tally: { ...this.#tally } };
  }
}
