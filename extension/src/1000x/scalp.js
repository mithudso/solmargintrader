/**
 * The 1s scalp window: a compact read-out of the next 30 seconds from one-second
 * oracle bars, and a take-profit / stop-loss guard for one listed position.
 * The call weighs each reading by its running hit rate, and the Experiments tab
 * keeps testing other settings of every reading (scalp-experiments.js).
 *
 * Market data is the public Jupiter oracle stream (the same validated feed the
 * indicator panel uses). The only things this window can do to the Jupiter page
 * go through the background worker: read its positions table and order form,
 * press one position's own Close button, and press the order form's own size
 * and Long or Short buttons. See exit-guard.js, entry-plan.js and page-bridge.js.
 */
import { mountForecast } from './sniper-forecast.js';
import { mountReversals } from './reversal-view.js';
import { mountSwings } from './swing-view.js';
import { mountProfit, supportsProfit } from './profit-view.js';
import { JupiterFeed, JUPITER_ENDPOINTS } from './feed.js';
import { SecondBars, realizedVolBps, slopeBps, vote } from './scalp-indicators.js';
import { SCALP_MODEL, HORIZON_S, readSlopes, SlopeHistory, SlopeScore, SCORE_HORIZONS, cone, ScoreBook, payoutPercent, bustFraction } from './scalp-model.js';
import { SCALP_EXPERIMENTS, VARIANTS, KINDS, HORIZONS, DEFAULT_ASSIGNMENTS, PROMOTION, RULES, WARMUP_BARS, ExperimentBook, CallTally, variantById, validAssignments,
  readSlots, weightedCall, measuredFor, findPromotions, leaderboard } from './scalp-experiments.js';
import { ExitGuard, parseLevel, parseDistance, resolveLevels, priceLike, positionKey, quoteFresh } from './exit-guard.js';
import { EntryTracker, validateEntry, usdAmount } from './entry-plan.js';
import { AutoTrader, MoveTimer, AUTO_LIMITS, MOVE_LIMITS, TIMEFRAMES, PAPER_TIMING, PAPER_TIMING_MAX_S, paperTimingErrors,
  PAYOUT_DEFAULT, LEVERAGE_MAX, payoutErrors, liquidationBps, perpsLiquidationBps, TAKE_SLOPE_DEFAULT_S, optionErrors, AUTO_DEFAULTS, DEFAULTS_VERSION, moveToDefaults, tradeablePayoutErrors } from './scalp-auto.js';
import { tradeRecord, toCsv, toTsv, cleanRecords, tradeTotals } from './scalp-trades.js';
import { CROWD_ENDPOINT, CROWD_STALE_MS, readCrowd, crowdLean, CrowdHistory } from './crowd.js';
import { readShapes, recordedAfter, SHAPE_TEXT } from './scalp-shapes.js';
import { HISTORY_URL, MATCH_WINDOW_MS, RECONCILE_MS, walletOk, openPositions, matchOpened, closedResult } from './live-results.js';
import { sniperPanel } from './sniper.js';
import { PaperBots } from './paper-bots.js';
import { paperBotView } from './paper-bot-view.js';
import { BlitzPaper, BLITZ_DEFAULTS, blitzErrors, rv60 } from './blitz-paper.js';
import { TickTape, measureFill, fillSummary, cleanFills, newRowFor } from './fill-delay.js';
import { SCALP_BOT_SUITE } from './scalp-bots-data.js';
import { veryStrong, VeryStrongScore, shapeWindowFor, turnRead } from './very-strong.js';
import { POWERED_BY } from '../jupiter/attribution.js';
import { MARKETS as PERPS_MARKETS } from '../perps/model.js';
import { LIVE_WATCH_PREFIX, LIVE_WATCH_BEAT_MS, UPDATE_WAITING_KEY, currentUpdateWaiting } from '../core/live-watch.js';
import { extensionConnected, versionLabel, readLocal, writeLocal, removeWatch } from '../core/page-runtime.js';
import { createChart, CandlestickSeries, LineSeries, LineStyle } from '../../vendor/lightweight-charts/lightweight-charts.standalone.production.mjs';

const $ = id => document.getElementById(id);
const PARAMS = new URLSearchParams(location.hash.slice(1));
const SYMBOL = PARAMS.get('market') || '';
// Opened from the Jupiter Perps page: read-outs only. That page's order form and positions are never read or pressed.
const PERPS = PARAMS.get('venue') === 'perps';
if (PERPS) $('paper-monitor').hash = 'perps';
if (/^[A-Z][A-Z0-9]{0,11}$/.test(SYMBOL)) {
  $('openings').hash = 'trade?coin=' + SYMBOL + (PERPS ? '' : '&venue=1000x');
  $('openings').firstElementChild.textContent = 'Start live trade · ' + SYMBOL + ' ↗';
}
// The beta markets (HYPE, ZEC) have no take profit or stop loss of their own, so there this window opens,
// watches and closes as it does on 1000x. Every other Perps market stays read-outs only.
const PERPS_BETA = PERPS && Object.hasOwn(PERPS_MARKETS, SYMBOL) && PERPS_MARKETS[SYMBOL].venue === 'GUM';
const VIEW_ONLY = PERPS && !PERPS_BETA;
// First maintenance tier, taker fee and liquidation fee, in basis points of position size (docs/JUPITER-PERPS-PAPER.md,
// https://docs.jup.ag/user-docs/trade/perps/beta-markets#liquidation).
const PERPS_TERMS = { HYPE: { maintenanceBps: 200, takerBps: 3.5, liquidationFeeBps: 75 }, ZEC: { maintenanceBps: 100, takerBps: 3.5, liquidationFeeBps: 75 } };
const PAGE_NAME = PERPS ? 'Perps' : '1000x', EDGE = PERPS_BETA ? 'liquidation' : 'bust';
// The oracle this window watches is not the venue's own mark price. Further apart than this and a level is not armed.
const MAX_BASIS_BPS = 25;
const STORAGE = 'jupiter1000xScalp';
const LOG_STORAGE = 'jupiter1000xScalpLog';
const EXPERIMENT_STORAGE = 'jupiter1000xScalpExperiments';
// Finished Auto trades, one key per coin (scalp-trades.js).
const TRADES_STORAGE = 'jupiter1000xScalpTrades';
const SYMBOL_OK = /^[A-Z][A-Z0-9]{0,11}$/.test(SYMBOL);
const COLORS = { up: '#61dbac', down: '#f69b9b', flat: '#8796b0', band: '#8fa3c7', warm: '#27344a' };
const FEED_TEXT = {
  unsupported_market_or_timeframe: 'This market is not supported', market_unavailable: 'Market is unavailable', market_closed: 'Market is closed',
  public_read_failed: 'Public market request failed; retrying', subscription_refused: 'Live subscription was refused',
  reconnect_exhausted: 'Price stream lost; starting it again', stream_disconnected: 'Live stream disconnected; reconnecting',
  stale_quote: 'Price is stale; waiting for a fresh update',
};
const REASONS = {
  ambiguous_position: 'two listed positions look identical', position_not_listed: 'the position is not in the Jupiter list',
  positions_table_not_found: 'the positions table is not visible on the Jupiter tab (English layout, wide window)',
  close_unavailable: 'the row has no usable Close button', close_window_elapsed: 'the Close button stayed unavailable for 30 seconds',
  close_locked: 'the page still shows the minimum-hold countdown', close_disabled: 'the page has Close disabled',
  opened_positions_tab: 'switching the Jupiter page to its Positions tab', jupiter_tab_unavailable: 'the Jupiter 1000x tab is gone',
  page_timeout: 'the Jupiter tab did not answer', page_unreachable: 'the Jupiter tab could not be reached (reload it)',
  page_no_reply: 'the Jupiter tab did not answer', not_on_1000x: 'the Jupiter tab left the 1000x page',
  position_market_mismatch: 'the position is not in this window’s market', extension_error: 'the extension refused the request',
  extension_unreachable: 'the extension background did not answer', page_read_failed: 'the Jupiter page could not be read',
  no_reply: 'no reply from the Jupiter tab', still_listed: 'the position is still listed',
  market_mismatch: 'the Jupiter tab is showing another market', mode_not_classic: 'the Jupiter page is not in Classic mode',
  page_busy: 'the Jupiter page is busy with another request', size_button_unavailable: 'the page’s size button is unavailable (no balance read yet?)',
  amount_not_set: 'the page did not fill in an amount', amount_not_accepted: 'the page did not accept the amount typed', pay_token_not_dollar: 'the pay token on the Jupiter page is not a dollar stablecoin', amount_over_balance: 'the dollar amount is more than the page shows available',
  amount_rejected: 'the page rejected the amount', side_disabled: 'the page has that button disabled',
  recently_opened: 'an entry was pressed moments ago', order_form_not_found: 'the order form is not visible on the Jupiter tab',
  position_not_seen: 'no new position was listed', invalid_request: 'the request was not valid', pending: 'an entry request is already out',
  amount_unexpected: 'the amount the page showed was not the size chosen', balance_unreadable: 'the available balance could not be read',
  too_slow: 'the Jupiter page took too long to accept the size (is its tab hidden?)',
  leverage_button_unavailable: 'the page has no such leverage preset', leverage_not_set: 'the page did not switch leverage',
  guard_live: 'a take profit or stop loss is live', page_changed: 'the Jupiter page changed market or mode',
  page_unreadable: 'the Jupiter page can no longer be read',
  positions_tab_not_shown: 'the Positions tab is not showing on the Jupiter Perps page', mode_not_market: 'the Jupiter order form is not on its Market tab',
  no_balance: 'no USDC is available on the Jupiter Perps page', side_not_set: 'the page did not switch to that side',
  close_dialog_already_open: 'a “Close Entire Position?” question is already open on the Jupiter page', close_confirm_unavailable: 'the page asked to confirm the close and its Confirm button could not be pressed',
  view_only: 'this market is read-outs only on the Perps page', not_on_perps: 'the Jupiter tab is not on this window’s Perps market',
  leverage_unreadable: 'the leverage on the Jupiter order form could not be read', row_unreadable: 'a position row could not be read',
};
const TRANSIENT = new Set(['page_timeout', 'page_unreachable', 'page_no_reply', 'extension_unreachable']);
const FEED_RESTART = new Set(['reconnect_exhausted', 'subscription_refused']);
const LIVE_STATES = ['armed', 'triggered', 'clicked'];
const numeric = value => typeof value === 'number' && Number.isFinite(value);
const signed = (value, digits) => `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(digits)}`;
const small = value => { const v = Number(Math.abs(value).toPrecision(2)); return `${value > 0 ? '+' : value < 0 ? '−' : ''}${v}`; };
const arrow = vote => vote > 0 ? '▲' : vote < 0 ? '▼' : '◆';
const voteName = vote => vote === null || vote === undefined ? 'warming' : vote > 0 ? 'up' : vote < 0 ? 'down' : 'flat';
const clock = ms => new Date(ms).toLocaleTimeString(undefined, { hour12: false });
const windowLabel = seconds => seconds >= 60 && seconds % 60 === 0 ? `${seconds / 60}m` : `${seconds}s`;

const forecast = !PERPS && SYMBOL === 'ZEC' ? mountForecast(SYMBOL, $('sniper-meta')) : null;
const seconds = new SecondBars(), slopeHistory = new SlopeHistory(), slopeScore = new SlopeScore();
const experiments = new ExperimentBook(), tally = new CallTally();
// How far ahead the call looks: 5, 10, 15, 20, 30 or 60 seconds. The session score judges each call this long after it was made.
let timeframe = HORIZON_S, book = new ScoreBook(600, timeframe);
// Which setting each tile of the grid uses, the rule that changes it, and whether a reading under 50% votes the other way.
let assignments = { ...DEFAULT_ASSIGNMENTS }, slotLocks = {}, tuneLog = [], switchRule = PROMOTION.rule, inverseVotes = false, activeTab = 'live';
let experimentsSavedMs = Date.now(), experimentsDrawnMs = 0, rankHorizon = HORIZON_S, kindFilter = '', boardOrder = '', forgetArmedMs = 0;
const LOG_KEPT = 200, LOG_SHOWN = 30;
/** The oracle clock of the last closed bar, which is what the switch rule's locks are kept in. */
const barClock = () => seconds.bars.at(-1)?.time ?? Math.floor(Date.now() / 1000);
/**
 * Distance from entry to the bust (1000x) or to the estimated liquidation (Perps), in basis points. A Beta position is
 * liquidated when its collateral no longer covers the maintenance margin plus the taker fee and the liquidation fee of a
 * forced close, and the open's taker fee has already left it: on ZEC at 50x that is 18 bp, not the 100 bp the margin alone
 * leaves (shown before 0.48.0).
 */
const bustBps = leverage => {
  if (!leverage) return null;
  if (!PERPS_BETA) return bustFraction(leverage) * 1e4;
  const t = PERPS_TERMS[SYMBOL], liq = perpsLiquidationBps(leverage, t.takerBps, t.maintenanceBps + t.liquidationFeeBps);
  return liq === null ? null : Math.max(0, liq);
};
/** Estimated result of a move as a percent of collateral: the 1000x payout formula, or a straight leveraged move less both taker fees. */
function estimateResult({ entry, mark, side, leverage }) {
  if (!PERPS_BETA) return payoutPercent({ entry, mark, side, leverage });
  if (!(entry > 0) || !(mark > 0) || !leverage) return null;
  const move = (side === 'long' ? 1 : -1) * (mark / entry - 1) * 1e4;
  return { liquidated: move <= -bustBps(leverage), percent: (move - 2 * PERPS_TERMS[SYMBOL].takerBps) * leverage / 100 };
}
/** How far the watched oracle price is from the page's own mark price for a position, in basis points; null when unknown. */
const basisBps = position => { const price = currentPrice(); return price !== null && numeric(position?.mark) && position.mark > 0 ? (price / position.mark - 1) * 1e4 : null; };
/** On Perps the levels are judged on the oracle price, so it must be close to the page's mark price. */
function basisErrors(position) {
  if (!PERPS_BETA || !position) return [];
  // The mark price comes from the last read of the page: it must be a whole, current read.
  if (!(pageState?.ok && pageState.recognized) || pageState.unreadable || Date.now() - lastPollMs > 5000) return ['The Jupiter page has not been read in the last few seconds, so its mark price is not current. Show its Positions tab and try again.'];
  const basis = basisBps(position);
  return basis === null ? ['The page’s mark price or the oracle price could not be read, so the levels cannot be checked against each other.']
    : Math.abs(basis) > MAX_BASIS_BPS ? [`The oracle price this window watches is ${signed(basis, 1)} bp from the page’s mark price for ${SYMBOL} (limit ${MAX_BASIS_BPS} bp). The levels would act at the wrong price.`] : [];
}
/** On Perps a stop must clear the listed liquidation price by the basis limit, or the venue could liquidate before the oracle reaches it. */
function stopMarginErrors(position, stopLoss) {
  if (!PERPS_BETA || !position || !numeric(stopLoss) || !numeric(position.bust) || !(position.entry > 0)) return [];
  const room = Math.abs(stopLoss - position.bust) / position.entry * 1e4;
  return room < MAX_BASIS_BPS ? [`Stop loss is only ${room.toFixed(0)} bp from the liquidation price. Keep it at least ${MAX_BASIS_BPS} bp inside, because the levels are judged on the oracle price, not the page’s mark price.`] : [];
}
const emptyTiles = () => readSlots(assignments, new Map(), 0);
// Two take profit and stop loss watches, each on its own position: `guard` for a position opened by hand, with the Order
// box's levels, and `autoGuard` for the one live Auto trade, with Auto's own levels. A hand call keeps its levels while
// Auto trades, and Auto's trade keeps its own while a hand call is open.
const guard = new ExitGuard(), autoGuard = new ExitGuard(), entry = new EntryTracker(), events = [];
const guards = () => [guard, autoGuard];
const isLive = g => LIVE_STATES.includes(g.snapshot().state);
const anyLive = () => guards().some(isLive);
/** The position Auto's watch is on, while it is on one. */
const autoWatchKey = () => isLive(autoGuard) ? autoGuard.snapshot().position?.key ?? null : null;
// Auto trading and the big-move timer. Auto is never remembered: every window starts with it off.
const auto = new AutoTrader(), mover = new MoveTimer();
// Crowd watch (crowd.js): the last read of the coin's top ten open 1000x positions, and the session's reads.
const crowdHistory = new CrowdHistory(), veryScore = new VeryStrongScore(), turnScore = new VeryStrongScore();
let crowd = null, crowdError = '', crowdInFlight = false, lastCrowdAskMs = 0, very = null, turn = null;
// Live and hand trades this window opened (live-results.js): the press, the listed row, and once found the position's
// id and wallet in the public positions list, so that its real result can be read from the history when it closes.
let openNow = [], lastPress = null;
const liveTrades = new Map();
// Paper bots (paper-bots.js): the backtest suite and any added from the Auto settings, each on its own paper engine.
const bots = new PaperBots();
const paperBotKey = `${STORAGE}.paperBots.${PERPS ? 'perps' : '1000x'}.${SYMBOL}`;
const pausedBots = new Set();
const sniperId = (id, step) => `sniper-${step}-${id}`;
const sniper = !PERPS && SYMBOL_OK ? sniperPanel({
  asset: SYMBOL, addBot: addSniperBot,
  runningSteps: () => bots.runningSteps(),
  botState: (id, step) => bots.runningState(sniperId(id, step)),
}) : null;
const swings = sniper ? mountSwings($('price-swings'), SYMBOL) : null;
let profit = null;
const readoutTabs = sniper ? ['live', 'experiments', 'sniper'] : ['live', 'experiments'];
$('tab-sniper').hidden = !sniper;
const showPaper = SYMBOL_OK && !VIEW_ONLY;
const reversals = !PERPS && showPaper ? mountReversals(SYMBOL, saveBots) : null;
if (reversals) $('reversal-link').addEventListener('click', () => {
  showTab('bots');
  $('reversal-power').focus({ preventScroll: true });
  $('reversal-bots').scrollIntoView({ block: 'start' });
});
if (showPaper) readoutTabs.push('bots');
$('tab-bots').hidden = $('bots-link').hidden = !showPaper;
// Paper Blitz (blitz-paper.js): 1000x's fixed-timer mode on paper, beside Auto and the bots.
const blitz = new BlitzPaper();
let blitzKey = '', blitzNote = '';
// Recent oracle ticks, to time when a live press's fill price was first published (fill-delay.js).
const tape = new TickTape();
let fillKey = '';
// Presses made on the Jupiter page itself (the page bridge reports them), waiting for the row each one opened.
const pagePresses = [];
let pagePressSeenMs = Date.now();
let botsKey = '', botsNote = '';
const MAX_CUSTOM_BOTS = 6;
let autoKey = null, autoEntering = false, autoLogKey = '', autoNote = '', openedWatch = null;
const REASON_LABEL = { takeProfit: 'Take profit', stopLoss: 'Stop loss', reversal: 'Reversal signal', opposite: 'Strong opposite call',
  second: 'Second strong opposite call', take: 'Take what you can get', liquidated: 'Liquidated' };
const reasonLabel = reason => REASON_LABEL[reason] ?? 'Stop loss';
let feed, latest = null, lastQuoteMs = 0, view = null, disposed = false, drawQueued = false, barsVersion = 0, drawnVersion = -1;
let attached = false, linked = false, pageState = { ok: false, reason: 'not_started' }, positions = [], polling = false, lastPollMs = 0, closing = false;
// Only these are remembered between windows. The size is never stored: every window starts at a quarter,
// whatever the last one was left at.
// The Perps terms a paper trade is paid by on this coin, when Perps is chosen (docs/JUPITER-PERPS-PAPER.md): JLP markets
// 6 bp base plus at least 1 bp impact each way and 20 bp maintenance; GUM markets 3.5 bp taker and the first maintenance
// tier plus the 75 bp liquidation fee.
const PERPS_MARKET = Object.hasOwn(PERPS_MARKETS, SYMBOL) ? PERPS_MARKETS[SYMBOL] : null;
const payoutDefault = () => PERPS_MARKET?.venue === 'GUM'
  ? { model: PERPS_BETA ? 'perps' : '1000x', leverage: PERPS_BETA ? PERPS_MARKET.max : PAYOUT_DEFAULT.leverage, feeBps: PERPS_TERMS[SYMBOL]?.takerBps ?? 3.5, bufferBps: (PERPS_TERMS[SYMBOL]?.maintenanceBps ?? 100) + (PERPS_TERMS[SYMBOL]?.liquidationFeeBps ?? 75) }
  : { ...PAYOUT_DEFAULT, leverage: AUTO_DEFAULTS.leverage };
const DEFAULT_SETTINGS = Object.freeze({ mode: 'alert', unit: 'bp', takeProfit: '', stopLoss: '', autoTakeProfit: '', autoStopLoss: '', muted: false, timeframe: HORIZON_S, paperTiming: { ...PAPER_TIMING }, afterHold: AUTO_DEFAULTS.afterHold,
  cooldownS: AUTO_DEFAULTS.cooldownS, payouts: {}, entryUsd: '5', entrySize: null, resultsWallet: null, bots: [], blitz: { ...BLITZ_DEFAULTS }, fills: [] });
let settings = { ...DEFAULT_SETTINGS }, trades = [], clearedTrades = null, tradesKey = '', audio = null, priceLines = [], lastStatus = '', opening = false, logCount = -1;
let lastFeedStartMs = 0, unprotectedAlertMs = 0, reportedLive = null, releaseLock = null, readoutError = '';

/* ------------------------------------------------------------------ chart -- */

const chart = createChart($('chart'), {
  autoSize: true, handleScroll: false, handleScale: false,
  layout: { background: { color: '#101723' }, textColor: '#b2bfd4', attributionLogo: true },
  grid: { vertLines: { color: '#202c40' }, horzLines: { color: '#202c40' } },
  timeScale: { timeVisible: true, secondsVisible: true, borderColor: '#46536c' },
  rightPriceScale: { borderColor: '#46536c' },
  crosshair: { horzLine: { labelVisible: true }, vertLine: { labelVisible: true } },
});
const candles = chart.addSeries(CandlestickSeries, { upColor: COLORS.up, downColor: COLORS.down, borderVisible: false,
  wickUpColor: COLORS.up, wickDownColor: COLORS.down, priceLineVisible: true });
const quiet = { priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
const bands = {
  outerHigh: chart.addSeries(LineSeries, { ...quiet, color: '#8fa3c766', lineWidth: 1, lineStyle: LineStyle.Dotted }),
  outerLow: chart.addSeries(LineSeries, { ...quiet, color: '#8fa3c766', lineWidth: 1, lineStyle: LineStyle.Dotted }),
  innerHigh: chart.addSeries(LineSeries, { ...quiet, color: COLORS.band, lineWidth: 1 }),
  innerLow: chart.addSeries(LineSeries, { ...quiet, color: COLORS.band, lineWidth: 1 }),
  // The most likely price line: labelled on the price axis with where it ends at the timeframe.
  mid: chart.addSeries(LineSeries, { ...quiet, color: COLORS.flat, lineWidth: 3, lastValueVisible: true, title: 'likely' }),
};

function drawChart() {
  const bars = seconds.bars.slice(-180), developing = seconds.developing;
  const rows = bars.map(({ time, open, high, low, close }) => ({ time, open, high, low, close }));
  if (developing && (!rows.length || developing.time > rows.at(-1).time)) rows.push(developing);
  candles.setData(rows);
  const last = bars.at(-1);
  const steps = last && view?.call.ready && numeric(view.sigma)
    // The centre line follows the average path after weighted calls of this tier; with none measured it stays flat.
    ? cone({ price: last.close, sigmaBps: view.sigma, direction: view.call.direction, tier: view.call.tier, path: view.call.measured?.path_bps ?? [], horizon: timeframe }) : [];
  for (const [key, series] of Object.entries(bands)) {
    series.setData(steps.length ? [{ time: last.time, value: last.close }, ...steps.map(step => ({ time: last.time + step.seconds, value: step[key] }))] : []);
  }
  bands.mid.applyOptions({ color: COLORS[view?.call.direction ?? 'flat'] ?? COLORS.flat });
  if (rows.length) {
    const end = (last?.time ?? rows.at(-1).time) + HORIZON_S + 2;
    try { chart.timeScale().setVisibleRange({ from: end - 180, to: end }); } catch { /* fewer bars than the range yet */ }
  }
}

function drawPriceLines() {
  for (const line of priceLines) candles.removePriceLine(line);
  priceLines = [];
  const position = selectedPosition();
  const snap = guard.snapshot();
  const active = LIVE_STATES.includes(snap.state);
  const levels = active ? snap.levels : fieldLevels(position);
  const add = (price, color, title, style = LineStyle.Solid) => {
    if (numeric(price) && price > 0) priceLines.push(candles.createPriceLine({ price, color, title, lineWidth: 1, lineStyle: style, axisLabelVisible: true }));
  };
  const shown = active ? snap.position : position;
  if (shown) {
    add(shown.entry, '#b2bfd4', 'entry', LineStyle.Dashed);
    add(shown.bust, '#ffb454', 'bust', LineStyle.Dotted);
  }
  add(levels.takeProfit, COLORS.up, active ? 'TP armed' : 'TP');
  add(levels.stopLoss, COLORS.down, active ? 'SL armed' : 'SL');
  // Auto's trade has its own watch, and its own lines.
  const autoSnap = autoGuard.snapshot();
  if (LIVE_STATES.includes(autoSnap.state)) {
    if (autoSnap.position?.key !== (shown ? shown.key ?? positionKey(shown) : null)) add(autoSnap.position?.entry, '#b2bfd4', 'auto entry', LineStyle.Dashed);
    add(autoSnap.levels.takeProfit, COLORS.up, 'auto TP');
    add(autoSnap.levels.stopLoss, COLORS.down, 'auto SL');
  }
}

// Keep display history independent of the active trading timeframe and session score.
const ribbons = [5, 10, 15, 20, 30, 60, 300, 600].map(horizon => {
  const row = document.createElement('div'), label = document.createElement('span'), canvas = document.createElement('canvas');
  const step = Math.max(1, horizon / 60);
  row.className = 'ribbon-row';
  // Preserve the original selected-timeframe strip for the two optional intervals.
  row.hidden = horizon === 10 || horizon === 20;
  label.textContent = windowLabel(horizon);
  row.title = `Next ${label.textContent} · Last ${windowLabel(120 * step)}. One column per ${windowLabel(step)}, latest call at right. Faint means lean, grey mixed. Dark results are pending or unscored.`
    + (horizon === 600 ? ' Equal votes initially. Weights learn from live 10-minute results only.' : '');
  canvas.setAttribute('role', 'img');
  row.append(label, canvas);
  $('ribbons').append(row);
  return { horizon, row, canvas, step, history: new ScoreBook(120 * step, horizon) };
});

function resetCalls() {
  book.reset();
  for (const { history } of ribbons) history.reset();
}

function drawRibbon() {
  for (const ribbon of ribbons) if (!ribbon.row.hidden) drawHistory(ribbon);
}

function drawHistory({ canvas, horizon, step, history }) {
  const ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (canvas.width !== Math.round(width * ratio)) { canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio); }
  const context = canvas.getContext('2d');
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);
  const entries = history.recent(120 * step), cell = width / 120, half = height / 2;
  let up = 0, down = 0, hit = 0, miss = 0;
  // Show the last call in each fixed time bucket, including the current partial bucket.
  const bucket = entry => Math.floor(entry.time / step);
  entries.forEach((entry, i) => {
    if (entries[i + 1] && bucket(entries[i + 1]) === bucket(entry)) return;
    const age = bucket(entries.at(-1)) - bucket(entry);
    if (age >= 120) return;
    const x = width - (age + 1) * cell;
    context.globalAlpha = entry.tier === 'strong' ? 1 : entry.tier === 'lean' ? 0.55 : 1;
    context.fillStyle = entry.tier === 'warming' ? COLORS.warm : entry.direction === 'flat' ? '#4a5870' : COLORS[entry.direction];
    context.fillRect(x, 0, Math.max(1, cell - 0.5), half - 1);
    context.globalAlpha = 1;
    context.fillStyle = entry.outcome === 'hit' ? COLORS.up : entry.outcome === 'miss' ? COLORS.down : entry.outcome === null ? '#27344a' : '#1d2738';
    context.fillRect(x, half + 1, Math.max(1, cell - 0.5), half - 1);
    if (entry.direction === 'up') up++; else if (entry.direction === 'down') down++;
    if (entry.outcome === 'hit') hit++; else if (entry.outcome === 'miss') miss++;
  });
  canvas.setAttribute('aria-label', `${windowLabel(horizon)} forecast, last ${entries.length} seconds sampled every ${step}s: ${up} up calls, ${down} down calls; of ${hit + miss} settled, ${hit} right`);
}

/* ------------------------------------------------------------- read-outs -- */

const tileNodes = new Map();
const pct = value => `${(value * 100).toFixed(1)}%`;
const CALL_AT = HORIZONS.indexOf(HORIZON_S);
const tone = rate => rate >= 0.52 ? 'up' : rate <= 0.48 ? 'down' : 'flat';
/** The hover text of a tile: what it measures, how it votes, its record and its say in the call. */
function tileHelp(tile, share, inverted = false) {
  const recorded = variantById(tile.variant).prior[CALL_AT], live = experiments.stats(tile.variant);
  const record = (numeric(recorded) ? ` On the recording, following it over the next 30 seconds was right ${pct(recorded)} of the time.` : '')
    + (live.rate === null ? ' None of its own calls has settled yet in live testing.'
      : ` In live testing it has been right ${pct(live.rate)} of the time, over about ${Math.max(1, Math.round(live.eff))} independent calls’ worth of seconds.`);
  const say = numeric(share) ? ` Its say in the call right now: ${Math.round(share * 100)}%${share === 0 ? (inverseVotes ? ', because its hit rate is at 50%' : ', because its hit rate is not above 50%') : ''}.` : '';
  const turned = inverted ? ' Its hit rate is under 50%, so its vote counts the other way in the call (marked ⇄): inverse votes are on in the Experiments tab.' : '';
  const tuned = tile.tuned ? ' The Experiments tab switched this setting in for the starting one (marked ★).' : '';
  const waiting = tile.waiting ? ` ${variantById(tile.waiting).label} is chosen for this tile and takes over once the window has its ${variantById(tile.waiting).need} bars.` : '';
  return `${tile.label}. ${tile.describe} It votes up (green) when the reading is positive and down (red) when negative; grey is neutral.${record}${say}${turned}${tuned}${waiting} Needs ${tile.need} closed one-second bars.`;
}
function buildTiles() {
  for (const slot of SCALP_EXPERIMENTS.slots) {
    const node = document.createElement('div');
    node.className = 'tile'; node.setAttribute('role', 'listitem'); node.dataset.vote = 'warming';
    const name = document.createElement('span'); name.className = 'name';
    const value = document.createElement('span'); value.className = 'value'; value.textContent = 'warming';
    // A bar for this tile's say in the call, relative to the tile with the most.
    const weight = document.createElement('span'); weight.className = 'weight'; weight.setAttribute('aria-hidden', 'true'); weight.append(document.createElement('i'));
    // One cell per horizon: this setting's own running hit rate over the next 5 s, 10 s, ... 5 min.
    const hits = document.createElement('span'); hits.className = 'hits';
    const cells = SCORE_HORIZONS.map(() => { const cell = document.createElement('i'); cell.textContent = '·'; hits.append(cell); return cell; });
    node.append(name, value, weight, hits); $('tiles').append(node); tileNodes.set(slot.key, { node, name, value, weight: weight.firstElementChild, cells });
  }
}
function tileText(tile) {
  if (!tile.ready) return `${tile.have}/${tile.need}s`;
  const mark = arrow(tile.vote);
  if (tile.kind === 'breakout') return tile.vote > 0 ? '▲ above' : tile.vote < 0 ? '▼ below' : '◆ inside';
  if (['zigzag', 'psar', 'supertrend'].includes(tile.kind)) return tile.vote > 0 ? '▲ up' : '▼ down';
  if (tile.unit === 'bars') return `${mark} ${Math.abs(tile.value)}`;
  return `${mark} ${signed(tile.value, 2)}${tile.unit ? ' ' + tile.unit : ''}`;
}
function drawTiles() {
  const tiles = view?.tiles ?? emptyTiles(), call = view?.call, weights = call?.ready ? call.weights : null;
  const top = weights ? Math.max(...weights) : 0;
  for (const [index, tile] of tiles.entries()) {
    const { node, name, value, weight, cells } = tileNodes.get(tile.key), share = weights ? weights[index] : null, inverted = Boolean(weights && call.inverted[index]);
    node.dataset.vote = voteName(tile.ready ? tile.vote : null);
    node.toggleAttribute('data-tuned', tile.tuned);
    node.toggleAttribute('data-inverted', inverted);
    name.textContent = `${tile.label}${tile.tuned ? ' ★' : ''}${inverted ? ' ⇄' : ''}`;
    value.textContent = tileText(tile);
    weight.style.width = `${share !== null && top > 0 ? Math.round(share / top * 100) : 0}%`;
    node.title = tileHelp(tile, share, inverted);
    for (const [i, horizon] of SCORE_HORIZONS.entries()) {
      const score = experiments.stats(tile.variant, horizon), cell = cells[i], label = windowLabel(horizon), shown = score.rate !== null && score.n >= 10;
      cell.textContent = shown ? String(Math.round(score.rate * 100)) : '·';
      cell.dataset.vote = shown ? tone(score.rate) : 'warming';
      cell.title = shown ? `${label}: following ${tile.label} was right ${Math.round(score.rate * 100)}% of the time over the next ${label} (about ${Math.round(score.n)} calls counted, recent ones weighing most; seconds overlap).`
        : `${label}: too few ${tile.label} calls have settled at this interval yet.${numeric(score.prior) ? ` On the recording it was right ${pct(score.prior)} of the time.` : ''}`;
    }
    node.setAttribute('aria-label', `${tile.label}: ${tile.ready ? `${voteName(tile.vote)}, ${tileText(tile)}` : 'warming up'}${inverted ? ', counted the other way' : ''}. ${tile.describe}`);
  }
  $('tiles-count').textContent = call ? `${call.up} up · ${call.down} down · ${call.flat} flat` : '';
  const switched = tiles.filter(tile => tile.tuned).length;
  $('tab-experiments-count').textContent = switched ? `${switched} switched in` : '';
}

const slopeRows = new Map();
function buildSlopes() {
  for (const row of SCALP_MODEL.slopes) {
    const tr = document.createElement('tr'); tr.dataset.state = 'warming';
    const head = document.createElement('th'); head.scope = 'row'; head.textContent = windowLabel(row.window_s);
    const cells = ['slope', 'slopeRange', 'change', 'changeRange', 'held', 'runs', 'hit'].map(key => {
      const td = document.createElement('td'); td.dataset.cell = key; if (key.endsWith('Range')) td.className = 'range'; if (key === 'runs') td.className = 'runs';
      if (key === 'hit') { td.className = 'hit'; const gauge = document.createElement('span'); gauge.className = 'gauge'; gauge.append(document.createElement('i')); const text = document.createElement('span'); td.append(gauge, text); }
      return td;
    });
    const pct = stat => stat ? `${(stat.hit * 100).toFixed(1)}%` : 'n/a';
    head.title = `Recorded baseline for the ${windowLabel(row.window_s)} slope: it kept its sign ${row.runs.mean_s.toFixed(1)} s on average and ${row.runs.max_s.toFixed(0)} s at most `
      + `(${row.runs.count.toLocaleString()} runs). Following the slope was right ${pct(row.slope)} over the next 30 s; ${pct(row.accelerating)} while it steepened, ${pct(row.fading)} while it faded.`;
    tr.append(head, ...cells); $('slopes').tBodies[0].append(tr);
    slopeRows.set(row.window_s, { tr, cells: Object.fromEntries(cells.map(td => [td.dataset.cell, td])) });
  }
}
function drawSlopes() {
  const rows = view?.slopes ?? readSlopes([]), stats = new Map(slopeHistory.stats().map(row => [row.window, row])), scores = slopeScore.stats();
  for (const row of rows) {
    const { tr, cells } = slopeRows.get(row.window), history = stats.get(row.window);
    tr.dataset.state = row.state;
    if (!row.ready) {
      cells.slope.textContent = `${row.have}/${row.window}s`; delete cells.slope.dataset.vote; delete cells.change.dataset.vote;
      for (const key of ['slopeRange', 'change', 'changeRange', 'held', 'runs']) cells[key].textContent = '—';
      drawGauge(cells.hit, null, row);
      continue;
    }
    cells.slope.dataset.vote = voteName(row.slopeVote);
    cells.slope.textContent = `${arrow(row.slopeVote)} ${small(row.slope)}`;
    cells.slope.title = { accelerating: 'Slope and its change agree: the move is steepening', fading: 'The slope is losing steepness',
      steady: 'Slope is steady', flat: 'No slope' }[row.state] ?? '';
    cells.change.dataset.vote = voteName(row.changeVote);
    cells.change.textContent = `${arrow(row.changeVote)} ${small(row.change)}`;
    cells.change.title = row.changeVote > 0 ? 'The slope is increasing' : row.changeVote < 0 ? 'The slope is decreasing' : 'The slope is not changing';
    cells.slopeRange.textContent = history?.samples ? `${small(history.slope.min)} / ${small(history.slope.max)}` : '—';
    cells.changeRange.textContent = history?.samples ? `${small(history.change.min)} / ${small(history.change.max)}` : '—';
    const current = history?.current;
    cells.held.textContent = current?.sign ? `${arrow(current.sign)} ${current.sinceFlip ? '' : '≥'}${current.ageS}s` : '—';
    cells.runs.textContent = history?.runs.count ? `${history.runs.meanS.toFixed(0)} / ${history.runs.maxS}s` : 'none yet';
    cells.runs.title = history?.runs.count ? `${history.runs.count} completed runs this session. Up: ${history.runs.up.count ? `${history.runs.up.meanS.toFixed(0)} s avg, ${history.runs.up.maxS} s max` : 'none'}. `
      + `Down: ${history.runs.down.count ? `${history.runs.down.meanS.toFixed(0)} s avg, ${history.runs.down.maxS} s max` : 'none'}.` : 'No completed slope run yet in this session';
    drawGauge(cells.hit, scores.get(row.window), row);
  }
}

/** The running-accuracy cell of a ladder row: a bar centred on 50% and the count behind it. */
function drawGauge(cell, score, row) {
  const [gauge, text] = cell.children, rate = score?.rate ?? null;
  gauge.firstElementChild.style.width = `${rate === null ? 0 : Math.round(rate * 100)}%`;
  gauge.dataset.vote = rate === null ? 'flat' : rate >= 0.52 ? 'up' : rate <= 0.48 ? 'down' : 'flat';
  text.textContent = rate === null ? '—' : `${Math.round(rate * 100)}% · ${score.n}`;
  const baseline = row.measured?.slope ? ` Recorded baseline for this window: ${(row.measured.slope.hit * 100).toFixed(1)}%.` : '';
  cell.title = rate === null ? `No ${windowLabel(row.window)} slope call has settled yet: each needs 30 seconds.${baseline}`
    : `${score.hit} of ${score.n} settled ${windowLabel(row.window)} slope calls in the last ten minutes matched the move over the next 30 seconds.${baseline} Seconds overlap, so this is a gauge and not a trade record.`;
}

function drawCall(live) {
  const section = $('call'), call = view?.call, have = seconds.bars.length, need = WARMUP_BARS;
  const percent = stat => `${(stat.hit * 100).toFixed(1)}%`;
  // The only sample that played no part in choosing the grid; short, so it carries its error bar.
  const liveCheck = stat => stat.live ? ` On a separate short live check: ${percent(stat.live)} ± ${(stat.live.hit_se * 100).toFixed(1)}.` : '';
  // The weighted tiers' own replay figures; a tier too rare to measure shows none, never the unweighted one.
  const measured = call?.ready ? call.measured ?? null : null;
  // The tier figures were recorded for 30 seconds only. At 15 or 20 the call has none, and says so.
  const noFigure = timeframe === HORIZON_S ? 'This tier was too rare on the recording to measure.'
    : `The ${timeframe} second timeframe has no recorded figure for how often a call of this tier is right; only each reading’s own hit rate was recorded at ${timeframe} seconds.`;
  let direction = 'flat', tier = 'warming', mark = '·', text, detail;
  if (!live) {
    text = 'No live price'; detail = 'The read-out resumes when the oracle stream is fresh again.';
  } else if (readoutError) {
    text = 'Read-out unavailable'; detail = readoutError;
  } else if (!call?.ready) {
    text = `Warming up · ${Math.min(have, need)} / ${need} s`;
    detail = `One-second bars come only from the live stream, so the grid needs ${need} seconds after opening or after a gap.`;
  } else {
    ({ direction, tier } = call);
    const score = `${signed(call.score * 100, 0)}%`, replayed = call.inverse ? (switchRule === 'best' ? ' with the same switch rule and inverse votes' : ' with inverse votes and no switching') : switchRule === 'off' ? '' : ' with the same switch rule';
    const basis = `On the later part of the recording, replayed without looking ahead${replayed}, a weighted call like this`;
    if (tier === 'mixed') {
      mark = '◆'; text = 'MIXED';
      detail = `Readings disagree once weighed (${call.up} up, ${call.down} down, weighted score ${score}). `
        + (measured ? `${basis} was a coin flip: ${percent(measured)} right.${liveCheck(measured)}` : noFigure);
    } else {
      mark = direction === 'up' ? '▲' : '▼';
      text = tier === 'strong' ? `${direction.toUpperCase()} · strong` : `${direction} · lean`;
      detail = `The weighted score is ${score} (${call.up} readings up, ${call.down} down). `
        + (measured ? `${basis} was right ${percent(measured)} of the time over the next 30 s (average move ${signed(measured.mean_follow_bps, 2)} bp).${liveCheck(measured)}`
          : noFigure);
      const breakout = view.tiles.find(tile => tile.kind === 'breakout' && tile.vote && (tile.vote > 0) === (direction === 'up'));
      if (breakout) detail += ` ${breakout.label} is in play; breakouts have the best record and the most say.`;
    }
    const switched = view.tiles.filter(tile => tile.tuned).length, turned = call.inverted.filter(Boolean).length;
    if (switched) detail += ` ${switched} reading${switched === 1 ? ' uses' : 's use'} a setting the Experiments tab switched in.`;
    if (turned) detail += ` ${turned} reading${turned === 1 ? ' is' : 's are'} under 50% and vote${turned === 1 ? 's' : ''} the other way.`;
    if (numeric(view.sigma)) detail += ` Typical ${timeframe} s move now: ±${(SCALP_MODEL.cone.p50 * view.sigma * Math.sqrt(timeframe)).toFixed(1)} bp.`;
  }
  section.dataset.direction = direction; section.dataset.tier = tier;
  $('call-arrow').textContent = mark; $('call-text').textContent = text;
  // The explanation lives in the hover text; the line under the call keeps only the numbers.
  section.title = `${detail} The call weighs each of the sixteen readings by how far its running ${timeframe} second hit rate is ${inverseVotes ? 'from 50%; a reading under 50% votes the other way' : 'above 50%; a reading at or under 50% has no say'}. `
    + 'A weighted score of 75% or more one way is strong, 37.5% or more is a lean, less is mixed. '
    + (VIEW_ONLY ? 'It is a lean: the average move after a strong call was under one basis point on the recording, less than the fees to open and close a Perps position (about 7 bp of position size on HYPE and ZEC, more on SOL, ETH and BTC). The figures were measured on the 1000x oracle price, not on the Perps mark price.'
      : 'It is a lean: the 1000x payout needs a hit rate far above these figures.');
  $('call-meta').textContent = !live || readoutError || !call?.ready ? ''
    : `${call.up}▲ ${call.down}▼ · weighted ${signed(call.score * 100, 0)}%`
      + (measured ? ` · recorded ${percent(measured)}${measured.live ? ` · live check ${percent(measured.live)} ± ${(measured.live.hit_se * 100).toFixed(1)}` : ''}` : ' · not measured')
      + `${numeric(view.sigma) ? ` · typical move ±${(SCALP_MODEL.cone.p50 * view.sigma * Math.sqrt(timeframe)).toFixed(1)} bp` : ''}`;
  const stats = book.stats(), rate = row => `${row.hit}/${row.n} ${(row.rate * 100).toFixed(0)}%`;
  $('call-score').textContent = stats.all.n ? `session: ${stats.strong.n ? `strong ${rate(stats.strong)} · ` : ''}all ${rate(stats.all)}` : '';
  return { mark, text };
}

/* ------------------------------------------------------------ experiments -- */

const boardRows = new Map(), slotRows = new Map(), inverseRows = new Map();
const element = (tag, text = '', title = '') => { const node = document.createElement(tag); node.textContent = text; if (title) node.title = title; return node; };
/** A hit-rate cell: filled when enough live calls have settled, plain coloured text when it is the recorded rate. */
function hitCell(cell, stats, horizon, label) {
  const live = stats.rate !== null && stats.eff >= 2 && stats.n >= 30, rate = live ? stats.rate : stats.prior, span = windowLabel(horizon);
  cell.textContent = numeric(rate) ? String(Math.round(rate * 100)) : '·';
  cell.dataset.vote = numeric(rate) ? tone(rate) : 'warming';
  cell.classList.toggle('rec', !live);
  cell.title = live ? `${label}, next ${span}: right ${pct(stats.rate)} of the time in live testing (about ${Math.round(stats.n)} calls counted, worth about ${Math.round(stats.eff)} independent ones).${numeric(stats.prior) ? ` Recorded: ${pct(stats.prior)}.` : ''}`
    : `${label}, next ${span}: ${numeric(stats.prior) ? `right ${pct(stats.prior)} of the time on the recording (shown as a plain number)` : 'no live figure yet'}. Live testing has ${Math.round(stats.n)} calls at this interval so far; a live figure is shown after about ${Math.max(30, 2 * horizon)} calls.`;
  cell.setAttribute('aria-label', `${numeric(rate) ? `${Math.round(rate * 100)} percent` : 'no figure'}, ${live ? 'live' : numeric(stats.prior) ? 'recorded' : 'waiting for calls'}`);
}
function buildExperiments() {
  const select = $('exp-horizon');
  for (const horizon of HORIZONS) { const option = element('option', windowLabel(horizon)); option.value = String(horizon); select.append(option); }
  select.value = String(rankHorizon);
  const all = element('option', `All readings (${VARIANTS.length})`); all.value = ''; $('exp-kind').append(all);
  for (const row of KINDS) { const option = element('option', `${row.name} (${row.count})`); option.value = row.kind; $('exp-kind').append(option); }
  for (const [name, label] of [['sitout', 'Sit out'], ['inverse', 'Vote the other way']]) {
    const tr = document.createElement('tr'), head = element('th', label); head.scope = 'row';
    const cells = Object.fromEntries(['strong', 'called', 'recorded', 'check'].map(key => [key, document.createElement('td')]));
    tr.append(head, ...Object.values(cells)); $('exp-inverse-table').tBodies[0].append(tr); inverseRows.set(name, { tr, head, label, cells });
  }
  const head = $('exp-board').tHead.rows[0];
  for (const horizon of HORIZONS) {
    const th = element('th', windowLabel(horizon), `Hit rate, in percent, of following the setting over the next ${windowLabel(horizon)}. Filled cells are live results; plain coloured numbers are from the recording until enough live calls settle.`);
    th.scope = 'col'; th.dataset.horizon = String(horizon); head.append(th);
  }
  const calls = element('th', 'Calls', 'Live calls counted at the ranking interval, recent ones weighing most. Seconds overlap, so the number of independent calls is this divided by the interval length.'); calls.scope = 'col'; head.append(calls);
  for (const variant of VARIANTS) {
    const tr = document.createElement('tr'), name = element('th', variant.label, `${variant.label}. ${variant.describe} Needs ${variant.need} closed one-second bars.`); name.scope = 'row';
    const cells = HORIZONS.map(() => document.createElement('td')), count = document.createElement('td');
    tr.append(name, ...cells, count); boardRows.set(variant.id, { tr, name, cells, count });
  }
  for (const slot of SCALP_EXPERIMENTS.slots) {
    const tr = document.createElement('tr'), head = element('th', variantById(slot.variant).kindName); head.scope = 'row';
    const cells = Object.fromEntries(['setting', 'weight', 'live', 'recorded', 'rival'].map(key => [key, document.createElement('td')]));
    tr.append(head, ...Object.values(cells)); $('exp-slots').tBodies[0].append(tr); slotRows.set(slot.key, { tr, cells });
  }
}
/** A live cell of the inverse-vote table: the rate, its tone and the calls behind it. */
function tallyCell(cell, stats, what) {
  const shown = stats.rate !== null && stats.n >= 30;
  cell.textContent = shown ? `${Math.round(stats.rate * 100)}% · ${Math.round(stats.n)}` : stats.n >= 1 ? `· ${Math.round(stats.n)}` : '—';
  cell.dataset.vote = shown ? tone(stats.rate) : 'warming';
  cell.title = shown ? `${what}: right ${pct(stats.rate)} of the time over the next 30 seconds on this coin (about ${Math.round(stats.n)} calls counted, worth about ${Math.max(1, Math.round(stats.eff))} independent ones; recent calls weigh most).`
    : `${what}: ${Math.round(stats.n)} calls have settled so far. A rate is shown after 30.`;
  cell.setAttribute('aria-label', shown ? `${Math.round(stats.rate * 100)} percent over ${Math.round(stats.n)} calls` : `no rate yet, ${Math.round(stats.n)} calls settled`);
}
function drawInverse(tiles) {
  const live = tally.stats(), turned = view?.call?.ready ? null : [];
  for (const [name, row] of inverseRows) {
    const inverse = name === 'inverse', inUse = inverse === inverseVotes, measured = measuredFor({ rule: switchRule, inverse });
    row.tr.toggleAttribute('data-in-use', inUse);
    row.head.textContent = inUse ? `● ${row.label}` : row.label;
    row.head.title = inverse ? 'A reading whose hit rate is under 50% votes the other way, counting by how far under 50% it is.' : 'A reading whose hit rate is at or under 50% has no say in the call.';
    tallyCell(row.cells.strong, live[name].strong, `${row.label}, strong calls`);
    tallyCell(row.cells.called, live[name].called, `${row.label}, strong and lean calls`);
    const strong = measured.strong;
    row.cells.recorded.textContent = strong ? `${pct(strong.hit)} · ${Math.round(strong.share * 100)}% of seconds` : '—';
    row.cells.recorded.title = strong ? `Replayed on the later part of the base recording with the ${switchRule === 'best' ? 'highest-hit-rate' : switchRule === 'clear' ? 'cautious' : 'no-switch'} rule${inverse && switchRule === 'clear' ? ' (the figure is for no switching: this pair was not replayed)' : ''}: strong calls were right ${pct(strong.hit)} of the time and came on ${Math.round(strong.share * 100)}% of seconds, with an average move of ${signed(strong.mean_follow_bps, 2)} bp.` : 'Too rare on the recording to measure.';
    row.cells.check.textContent = strong?.live ? `${pct(strong.live.hit)} ± ${(strong.live.hit_se * 100).toFixed(1)}` : '—';
    row.cells.check.title = strong?.live ? 'The same on a separate 43 minute live recording of five markets. Its error is several points, so it cannot tell 54% from 50%.' : 'No live check.';
  }
  // Which readings the inverse aggregate is turning round at this moment.
  const names = tiles.filter(tile => tile.ready && experiments.blended(tile.variant) < 0.5).map(tile => `${tile.label} (${Math.round(experiments.blended(tile.variant) * 100)}%)`);
  const wrong = SCALP_EXPERIMENTS.usually_wrong;
  const recorded = wrong && numeric(wrong.inverse_hit_later) ? ` On the recording ${wrong.settings} of ${wrong.of} settings were under 50% on the first part${numeric(wrong.lowest_hit) ? `, the lowest at ${pct(wrong.lowest_hit)}` : ''}; betting against those afterwards was right ${pct(wrong.inverse_hit_later)} ± ${(wrong.se * 100).toFixed(1)} of the time.` : '';
  const note = `${turned ? 'Warming up. ' : names.length ? `Under 50% now, so turned round by the inverse vote: ${names.join(', ')}.` : 'No reading in use is under 50% now, so both give the same call.'}${recorded}`;
  if ($('exp-inverse-note').textContent !== note) $('exp-inverse-note').textContent = note;
}
function drawExperiments() {
  experimentsDrawnMs = Date.now();
  const tiles = view?.tiles ?? emptyTiles(), weights = view?.call?.ready ? view.call.weights : null, inUse = new Set(Object.values(assignments));
  const board = leaderboard(experiments, HORIZON_S), minutes = Math.floor(experiments.seconds / 60);
  const status = `Testing ${VARIANTS.length} settings at ${HORIZONS.length} intervals each second · ${minutes >= 120 ? `${(minutes / 60).toFixed(1)} h` : `${minutes} min`} of ${SYMBOL || 'no'} ticks scored so far`
    + ` · ${tiles.filter(tile => tile.tuned).length} of ${tiles.length} readings switched`;
  // A status region is announced when it changes, so it is written only then.
  if ($('exp-status').textContent !== status) $('exp-status').textContent = status;
  // What the switch rule itself would do at this moment, so the table never says otherwise.
  const pending = new Map(findPromotions({ assignments, book: experiments, locks: slotLocks, nowS: barClock(), rule: switchRule }).map(change => [change.slot, change.to]));
  $('exp-rule').value = switchRule; $('exp-inverse').value = inverseVotes ? 'on' : 'off'; $('exp-kind').value = kindFilter;
  const best = switchRule === 'best';
  for (const [index, tile] of tiles.entries()) {
    const { tr, cells } = slotRows.get(tile.key), stats = experiments.stats(tile.variant), share = weights ? weights[index] : null;
    tr.toggleAttribute('data-tuned', tile.tuned);
    cells.setting.textContent = tile.waiting ? `${tile.label} · ${variantById(tile.waiting).label} at ${variantById(tile.waiting).need} bars` : tile.tuned ? `${tile.label} ★` : tile.label;
    cells.setting.title = tile.waiting ? `${variantById(tile.waiting).label} is chosen for this tile and takes over once the window has its ${variantById(tile.waiting).need} bars. Until then the tile reads the starting setting.`
      : tile.tuned ? `Switched in for ${variantById(DEFAULT_ASSIGNMENTS[tile.key]).label}, the starting setting.` : 'The starting setting.';
    cells.weight.textContent = share === null ? '—' : `${Math.round(share * 100)}%${view.call.inverted[index] ? ' ⇄' : ''}`;
    cells.weight.title = share !== null && view.call.inverted[index] ? 'Its hit rate is under 50%, so its vote counts the other way.' : '';
    hitCell(cells.live, { ...stats, prior: null }, HORIZON_S, tile.label);
    cells.recorded.textContent = numeric(stats.prior) ? pct(stats.prior) : '—';
    // The setting the rule is about to switch in, else the unused one of the same kind with the best current estimate.
    // A tile still reading its starting setting, while the chosen one gathers bars, does not list that starting setting as a rival.
    const rival = board.find(row => row.id === pending.get(tile.key)) ?? board.find(row => row.kind === tile.kind && !inUse.has(row.id) && row.id !== tile.variant);
    if (!rival) { cells.rival.textContent = '—'; cells.rival.title = 'No other setting of this kind can take this slot.'; continue; }
    const short = rival.eff < PROMOTION.minEff || stats.eff < PROMOTION.minEff, clear = pending.get(tile.key) === rival.id;
    const mine = experiments.blended(assignments[tile.key]);
    const held = PROMOTION.bestLockS - (barClock() - (slotLocks[tile.key] ?? -Infinity));
    const unknown = rival.eff < PROMOTION.bestMinEff || experiments.stats(assignments[tile.key]).eff < PROMOTION.bestMinEff;
    cells.rival.textContent = best ? `${rival.label} · ${pct(rival.blended)}${clear ? ' · higher, switching' : unknown ? ' · needs more calls' : held > 0 ? ` · tile holds ${Math.ceil(held / 60)} min more` : ' · not a point higher'}`
      : rival.rate === null ? `${rival.label} · no live calls yet`
        : `${rival.label} · ${Math.round(rival.rate * 100)}%${clear ? (switchRule === 'clear' ? ' · clear winner, switching' : ' · clear winner') : short ? ' · needs more calls' : ' · not clearly ahead'}`;
    cells.rival.title = best ? `${rival.label}: current estimate ${pct(rival.blended)} over the next 30 seconds, against ${pct(mine)} for the setting this tile has chosen. `
        + `The estimate is the live hit rate, pulled toward the recorded one (the recording counts as ${SCALP_EXPERIMENTS.prior_seconds} calls). The tile takes the unused setting of its kind with the highest estimate when that is at least ${Math.round(PROMOTION.bestMargin * 100)} point above its own, once both have ${PROMOTION.bestMinEff} independent calls’ worth (at least ${PROMOTION.bestMinEff * HORIZON_S / 60} minutes of ticks), and then keeps it for ${PROMOTION.bestLockS / 60} minutes. The window looks every ${PROMOTION.everyS} seconds.`
      : `${rival.label}: ${rival.rate === null ? 'no live calls yet' : `right ${pct(rival.rate)} live over about ${Math.round(rival.eff)} independent calls’ worth; its cautious estimate is ${pct(rival.lower)}`}. `
        + `Under the cautious rule it takes this slot when both it and the setting in use have ${PROMOTION.minEff} independent calls’ worth, its cautious estimate is above the setting in use’s live rate, it is at least ${Math.round(PROMOTION.minRate * 100)}% right, the recording does not say the opposite, and the slot has not changed in the last ${PROMOTION.lockS / 60} minutes.`;
  }
  drawInverse(tiles);
  const ranked = rankHorizon === HORIZON_S ? board : leaderboard(experiments, rankHorizon), order = ranked.map(row => row.id).join(' '), body = $('exp-board').tBodies[0];
  for (const row of ranked) {
    const node = boardRows.get(row.id), variant = variantById(row.id), hidden = Boolean(kindFilter) && variant.kind !== kindFilter;
    node.tr.hidden = hidden;
    // Hidden rows are not redrawn: with one kind shown, a refresh touches tens of rows, not hundreds.
    if (hidden) continue;
    node.tr.toggleAttribute('data-in-use', inUse.has(row.id));
    node.name.textContent = inUse.has(row.id) ? `● ${variant.label}` : variant.label;
    for (const [i, horizon] of HORIZONS.entries()) hitCell(node.cells[i], experiments.stats(row.id, horizon), horizon, variant.label);
    node.count.textContent = String(Math.round(row.n));
  }
  // Rows are moved only when the ranking changed, so a hover is not interrupted every refresh.
  if (order !== boardOrder) { boardOrder = order; body.replaceChildren(...ranked.map(row => boardRows.get(row.id).tr)); }
  for (const th of $('exp-board').tHead.rows[0].cells) th.toggleAttribute('data-rank', th.dataset.horizon === String(rankHorizon));
  const list = $('exp-log').querySelector('ol');
  list.replaceChildren(...tuneLog.slice(-LOG_SHOWN).reverse().map(entry => element('li',
    `${clock(entry.at)} ${variantById(entry.from).kindName}: ${variantById(entry.from).label} → ${variantById(entry.to).label}`
    + (numeric(entry.rate) && numeric(entry.incumbentRate) ? ` (${pct(entry.rate)} against ${pct(entry.incumbentRate)})` : ''))));
  if (!tuneLog.length) list.append(element('li', 'No setting has been switched yet.'));
}
function showTab(name) {
  activeTab = name;
  for (const tab of readoutTabs) {
    $(`tab-${tab}`).setAttribute('aria-selected', String(tab === name)); $(`tab-${tab}`).tabIndex = tab === name ? 0 : -1;
    $(`panel-${tab}`).hidden = tab !== name;
  }
  sniper?.show(name === 'sniper');
  if (name === 'sniper') profit?.draw(Date.now());
  if (name === 'experiments') drawExperiments();
  if (name === 'bots') drawBots();
  if (name === 'live') { drawRibbon(); queueDraw(); }
}
/** Apply the chosen switch rule: by default a tile takes the setting of its kind with the highest hit rate, once both are known and it is a point ahead. */
function tune(nowS) {
  const changes = findPromotions({ assignments, book: experiments, locks: slotLocks, nowS, rule: switchRule });
  for (const change of changes) {
    assignments = { ...assignments, [change.slot]: change.to };
    slotLocks[change.slot] = nowS;
    tuneLog.push({ at: Date.now(), slot: change.slot, from: change.from, to: change.to, rate: change.rate, incumbentRate: change.incumbentRate });
  }
  if (changes.length) { tuneLog = tuneLog.slice(-LOG_KEPT); void saveExperiments(); }
}
/**
 * Keep what live testing has learned for this coin, so the next window carries on from it.
 * One key per coin and one write: two windows on different coins never overwrite each other.
 */
const coinKey = () => `${EXPERIMENT_STORAGE}.${SYMBOL}`;
async function saveExperiments() {
  experimentsSavedMs = Date.now();
  if (!SYMBOL_OK) return;
  try {
    await chrome.storage.local.set({ [coinKey()]: { savedAt: Date.now(), book: experiments.toJSON(), tally: tally.toJSON(), assignments, log: tuneLog.slice(-LOG_KEPT) },
      [EXPERIMENT_STORAGE]: { rule: switchRule, inverse: inverseVotes } });
  } catch { /* learning is a convenience: the read-outs and the guard run without it */ }
}
async function loadExperiments() {
  try {
    const stored = await chrome.storage.local.get(SYMBOL_OK ? [EXPERIMENT_STORAGE, coinKey()] : [EXPERIMENT_STORAGE]);
    const shared = stored[EXPERIMENT_STORAGE], coin = SYMBOL_OK ? stored[coinKey()] : null;
    // A choice saved before there were two rules: "off" stays off, and "on" becomes the default rule.
    if (shared && typeof shared === 'object') {
      switchRule = RULES.includes(shared.rule) ? shared.rule : shared.auto === false ? 'off' : PROMOTION.rule;
      inverseVotes = shared.inverse === true;
    }
    // Saved rates are carried over setting by setting; a record that cannot be read is dropped, and the settings chosen from it with it.
    if (!coin || typeof coin !== 'object' || !experiments.restore(coin.book)) return;
    tally.restore(coin.tally);
    assignments = validAssignments(coin.assignments);
    tuneLog = (Array.isArray(coin.log) ? coin.log : []).filter(entry => entry && numeric(entry.at) && variantById(entry.from) && variantById(entry.to)).slice(-LOG_KEPT)
      .map(entry => ({ at: entry.at, slot: String(entry.slot).slice(0, 24), from: entry.from, to: entry.to, rate: numeric(entry.rate) ? entry.rate : null, incumbentRate: numeric(entry.incumbentRate) ? entry.incumbentRate : null }));
  } catch { /* start from the recorded rates */ }
}

/* ------------------------------------------------------------------ guard -- */

const send = async (action, extra = {}) => {
  if (disposed || !extensionConnected()) return { ok: false, reason: 'extension_unreachable' };
  try {
    const response = await chrome.runtime.sendMessage({ type: 'jupiterScalpWindow', action, ...extra });
    // The worker spreads a command's result over its envelope, so a relayed
    // { ok: false, reason } arrives with ok false and the result still attached.
    if (response?.result && typeof response.result === 'object') return response.result;
    return { ok: false, reason: 'extension_error', detail: response?.error };
  } catch {
    return { ok: false, reason: 'extension_unreachable' };
  }
};
const reasonText = reason => REASONS[reason] ?? String(reason ?? 'unknown reason').replaceAll('_', ' ');
const selectedPosition = () => positions.find(position => positionKey(position) === $('guard-position').value) ?? null;
const currentPrice = () => latest?.quote && quoteFresh(latest.quote, Date.now()) ? latest.quote.price : null;
const mode = () => document.querySelector('input[name="guard-mode"]:checked').value;
const decimalsOf = position => Math.max(4, (/\.(\d+)$/.exec(position?.entryText ?? '')?.[1].length) ?? 4);
const unit = () => $('guard-unit').value;
const size = () => { const value = document.querySelector('input[name="entry-size"]:checked').value; return value === 'usd' ? 'usd' : Number(value); };
/** The size as a request: a share of the balance, or an exact dollar amount (the typed figure, checked by validateEntry). */
const sizeRequest = () => size() === 'usd' ? { usd: usdAmount($('entry-usd').value) ?? $('entry-usd').value.trim() } : { fraction: size() };
const form = () => pageState?.ok ? pageState.form ?? null : null;
/** Leverage chosen for the next entry: 500, 1000, or null to use what the page shows. */
const chosenLeverage = () => Number(document.querySelector('input[name="entry-leverage"]:checked').value) || null;
/** The fields read as price levels for a position; null for an empty or unusable field. */
const fieldLevels = position => {
  const levels = resolveLevels({ unit: unit(), takeProfitText: $('guard-tp').value, stopLossText: $('guard-sl').value, position });
  return { takeProfit: levels.takeProfit, stopLoss: levels.stopLoss };
};
/** Leverage the levels are judged against: the selected position's, else what the page's form shows. */
const planLeverage = () => selectedPosition()?.leverage ?? chosenLeverage() ?? form()?.leverage ?? null;
/** In bp mode, the fields whose number looks like this market's price rather than a distance. */
const HAND_LEVEL_FIELDS = Object.freeze([['Take profit', 'guard-tp'], ['Stop loss', 'guard-sl']]);
// Auto's levels: always basis points from the trade's entry, and always pressing Close.
const AUTO_LEVEL_FIELDS = Object.freeze([['Auto’s take profit', 'auto-tp'], ['Auto’s stop loss', 'auto-sl']]);
const priceLikeErrors = () => unit() === 'bp' ? priceLikeIn(HAND_LEVEL_FIELDS) : [];
function priceLikeIn(fields) {
  const price = latest?.quote?.price ?? null;
  return fields.flatMap(([label, id]) => {
    const distance = parseDistance($(id).value.trim());
    return distance !== null && priceLike(distance, price)
      ? [`${label} ${$(id).value.trim()} would be read as ${distance} bp from entry, but it looks like a price (${SYMBOL} is ${price}). ${fields === AUTO_LEVEL_FIELDS ? 'Auto’s levels are distances: enter basis points.' : 'Switch “as” to price to type prices, or enter the distance in basis points.'}`] : [];
  });
}
const note = (event, detail = {}) => {
  if (disposed) return;
  const entry = { at: Date.now(), event, ...detail };
  events.push(entry);
  if (events.length > 60) events.shift();
  void readLocal(LOG_STORAGE).then(stored => {
    if (disposed) return;
    const log = Array.isArray(stored[LOG_STORAGE]) ? stored[LOG_STORAGE] : [];
    return writeLocal({ [LOG_STORAGE]: [...log, { ...entry, symbol: SYMBOL }].slice(-200) });
  }).catch(() => {});
};

async function persist() {
  try { await chrome.storage.local.set({ [STORAGE]: settings }); } catch { /* the guard still runs; only the draft is lost */ }
}
async function record(snapshot) {
  try {
    const stored = (await chrome.storage.local.get(LOG_STORAGE))[LOG_STORAGE];
    const log = Array.isArray(stored) ? stored : [];
    const entry = snapshot.journal.at(-1);
    if (entry) log.push({ ...entry, symbol: SYMBOL, key: snapshot.position?.key ?? null });
    await chrome.storage.local.set({ [LOG_STORAGE]: log.slice(-200) });
  } catch { /* storage is a record, never a gate on a protective close */ }
}
function alertOwner(title, message) {
  try {
    void chrome.notifications?.create(`smt-scalp-${Date.now()}`, { type: 'basic', iconUrl: chrome.runtime.getURL('icons/icon-128.png'),
      title, message, priority: 2, requireInteraction: true, silent: settings.muted === true })?.catch(() => {});
  } catch { /* the status line and the sound still report it */ }
  // Muted: the notification and the on-screen status still report it, without sound.
  if (settings.muted) return;
  try {
    audio ??= new AudioContext();
    for (let i = 0; i < 3; i++) {
      const tone = audio.createOscillator(), gain = audio.createGain();
      tone.frequency.value = 880; gain.gain.value = 0.15; tone.connect(gain).connect(audio.destination);
      tone.start(audio.currentTime + i * 0.25); tone.stop(audio.currentTime + i * 0.25 + 0.15);
    }
  } catch { /* no audio device */ }
}

/**
 * Press Close for every watch whose level or signal has fired. One request per fired watch per pass, in turn: a close
 * that is waiting out one position's 15 second hold never holds up the other position's stop loss.
 */
async function pressClose() {
  if (closing) return;
  closing = true;
  try {
    for (let pending = guards().filter(g => g.snapshot().state === 'triggered'); pending.length && !disposed; pending = guards().filter(g => g.snapshot().state === 'triggered')) {
      let again = false;
      for (const g of pending) {
        if (disposed || g.snapshot().state !== 'triggered') continue;
        const reply = await send('closePosition', { expect: g.expect });
        const result = reply?.ok === false ? { clicked: false, retry: TRANSIENT.has(reply.reason), reason: reply.reason } : reply;
        again = g.onCloseResult(result, Date.now()) || again;
        void record(g.snapshot());
        const snap = g.snapshot(), who = g === autoGuard ? ' (auto trade)' : '';
        if (snap.state === 'clicked') alertOwner(`${SYMBOL} close pressed${who}`, 'Approve in your wallet if it asks. Waiting for the position to leave the Jupiter list.');
        if (snap.state === 'failed') alertOwner(`${SYMBOL} guard could not close${who}`, `Reason: ${reasonText(snap.note)}. The position may still be open.`);
        drawGuard();
      }
      if (again) await new Promise(resolve => setTimeout(resolve, 250));
    }
  } finally {
    closing = false;
    drawGuard();
  }
}

function handleGuard(action, g = guard) {
  if (!action) return;
  const snap = g.snapshot(), label = reasonLabel(action.reason), who = g === autoGuard ? ' (auto trade)' : '';
  void record(snap);
  if (action.type === 'alert') alertOwner(`${SYMBOL} ${label.toLowerCase()} reached${who}`, `Price ${action.price}. Alert only: nothing was pressed.`);
  else { alertOwner(`${SYMBOL} ${label.toLowerCase()} reached${who}`, `Price ${action.price}. Pressing Close on the Jupiter page.`); void pressClose(); }
  drawGuard();
}

async function pollPositions() {
  if (polling || !attached || disposed) return;
  polling = true; lastPollMs = Date.now();
  try {
    pageState = await send('positions');
    if (disposed) return;
    const readable = pageState?.ok && pageState.recognized;
    const listed = readable ? pageState.positions : null;
    positions = readable ? listed.filter(position => position.coin === SYMBOL) : positions;
    const complete = readable && !pageState.pending && !pageState.unreadable;
    const change = guard.onPositions(listed, Date.now(), complete), autoChange = autoGuard.onPositions(listed, Date.now(), complete);
    {
      // Every poll, readable or not: the wait for a new position must end even when the page cannot be read.
      const whole = readable && !pageState.pending && !pageState.unreadable, was = entry.snapshot().state;
      const opened = entry.onPositions({ positions: whole ? listed : null, coin: SYMBOL, keyOf: positionKey, nowMs: Date.now() });
      if (opened) onOpened(opened);
      else if (was === 'sent' && entry.snapshot().state === 'unseen') {
        note('entry-unseen', {}); alertOwner(`${SYMBOL} entry not confirmed`, 'No new position was listed within 60 seconds. Check your wallet and the Jupiter tab.');
        if (autoEntering) { autoEntering = false; stopAuto('its entry was not seen in the position list'); }
      }
    }
    for (const [g, what, who] of [[guard, change, ''], [autoGuard, autoChange, ' (auto trade)']]) {
      if (!what) continue;
      // Auto's trade ends with its own watch; the Order box's watch is for hand positions.
      if (g === autoGuard && autoKey && (what === 'closed' || what === 'position_gone')) finishAutoTrade(what === 'closed' ? (g.snapshot().trigger?.reason ?? 'closed') : 'position gone');
      void record(g.snapshot());
      if (what === 'closed') alertOwner(`${SYMBOL} position closed${who}`, 'It left the Jupiter list. Check History for the fill.');
      if (what === 'unconfirmed') alertOwner(`${SYMBOL} close not confirmed${who}`, `Close was pressed but ${reasonText(g.snapshot().note)}. Check your wallet and the Jupiter tab.`);
      if (what === 'position_gone') alertOwner(`${SYMBOL} guard disarmed${who}`, 'The position is no longer listed on the Jupiter page.');
    }
    // A hand trade this window opened that has left the page's list: its row in the trades table.
    if (readable && !pageState.pending && !pageState.unreadable) {
      onPagePresses(pageState, listed);
      for (const tracked of [...liveTrades.values()]) {
        if ((tracked.mode === 'hand' || tracked.mode === 'page') && !listed.some(row => positionKey(row) === tracked.key)) finishHandTrade(tracked, change === 'closed' ? (guard.snapshot().trigger?.reason ?? 'closed') : 'closed');
      }
    }
    // A trade auto still has on its books but that has left the page's list (closed by hand, or after auto stopped).
    if (autoKey && readable && !pageState.pending && !pageState.unreadable && !isLive(autoGuard) && !listed.some(row => positionKey(row) === autoKey)) finishAutoTrade('no longer listed');
    drawPositions();
    drawGuard();
  } finally {
    polling = false;
  }
}

function drawPositions() {
  const select = $('guard-position'), keep = select.value;
  const keys = positions.map(positionKey), watched = autoWatchKey();
  const label = position => `${position.coin} · ${position.leverage.toLocaleString()}× ${position.side} · entry ${position.entryText}${positionKey(position) === watched ? ' · Auto’s trade' : ''}`;
  if (positions.map(position => `${positionKey(position)}\t${label(position)}`).join('\n') !== [...select.options].map(option => `${option.value}\t${option.textContent}`).join('\n')) {
    select.replaceChildren(...positions.map(position => {
      const option = document.createElement('option');
      option.value = positionKey(position);
      option.textContent = label(position);
      return option;
    }));
    // Auto's trade has its levels from the Auto box: the Order box starts on another position when there is one.
    select.value = keys.includes(keep) ? keep : keys.find(key => key !== watched) ?? keys[0] ?? '';
  }
  const readable = pageState?.ok && pageState.recognized;
  $('guard-page').textContent = VIEW_ONLY ? `Opened from the Jupiter Perps page for ${SYMBOL || 'no market'}.`
    : !attached ? `Open this window from the “1s scalp” button on the Jupiter ${PAGE_NAME} tab to use the guard.`
    : !readable ? `Cannot read positions: ${reasonText(pageState?.reason)}.`
      : positions.length ? `${positions.length} open ${SYMBOL} position${positions.length > 1 ? 's' : ''} on the Jupiter tab.`
        : `No open ${SYMBOL} position is listed on the Jupiter tab${pageState.pending ? ' (one is still opening)' : ''}.`;
  const order = form();
  if (attached && readable) {
    $('guard-page').textContent += !order?.recognized ? ' Order form not readable.'
      : order.market !== SYMBOL ? ` The Jupiter tab is on ${order.market || 'another market'}.`
        : ` Available ${order.balanceText ?? 'n/a'} · page leverage ${order.leverage ? `${order.leverage.toLocaleString()}×` : 'n/a'} · ${order.mode ?? 'mode n/a'}.`;
  }
  if (readable && pageState.unreadable) $('guard-page').textContent += ` ${pageState.unreadable} listed row${pageState.unreadable > 1 ? 's' : ''} could not be read (${pageState.problems.map(reasonText).join(', ')}).`;
  const position = selectedPosition();
  $('guard-position-detail').textContent = position
    ? `Mark ${numeric(position.mark) ? position.mark : 'n/a'}${PERPS_BETA && basisBps(position) !== null ? ` (oracle ${signed(basisBps(position), 1)} bp from it)` : ''} · ${EDGE} ${numeric(position.bust) ? position.bust : 'n/a'} · collateral ${position.collateral || 'n/a'} · ${position.mode || 'mode n/a'} · Close button: ${position.close.state}${position.close.label && position.close.state !== 'ready' ? ` (${position.close.label})` : ''}`
    : '';
}

/** The computed line under a level field: its price or distance and the page formula's estimate. */
function levelNote(position, text, kind) {
  if (!text.trim()) return kind === 'tp' ? 'No take profit.' : 'No stop loss.';
  const bp = unit() === 'bp', leverage = planLeverage();
  if (bp) {
    const distance = parseDistance(text);
    if (distance === null) return 'Enter a distance in basis points, for example 10.';
    if (priceLike(distance, latest?.quote?.price ?? null)) return `Looks like a price. Read as ${distance} bp from entry: switch “as” to price.`;
    const move = (kind === 'tp' ? 1 : -1) * distance;
    // Before a position exists the estimate uses a unit entry: the formula depends only on the move.
    const estimate = leverage ? estimateResult({ entry: 1e6, mark: 1e6 * (1 + move / 1e4), side: 'long', leverage }) : null;
    let text2 = position ? `at ${(position.entry * (1 + (position.side === 'long' ? 1 : -1) * move / 1e4)).toFixed(decimalsOf(position))}` : 'from the fill';
    if (estimate) text2 += estimate.liquidated ? ` · beyond ${EDGE}` : ` · est. ${signed(estimate.percent, 0)}%`;
    if (kind === 'sl' && leverage && bustBps(leverage) > 0) text2 += ` · ${Math.round(distance / bustBps(leverage) * 100)}% to ${EDGE}${PERPS_BETA ? ' (est.)' : ''}`;
    return text2;
  }
  const level = parseLevel(text);
  if (level === null) return 'Enter a plain price, for example 71.85.';
  if (!position) return 'Price levels need an open position.';
  const favourable = (position.side === 'long' ? 1 : -1) * (level / position.entry - 1) * 1e4;
  const estimate = estimateResult({ entry: position.entry, mark: level, side: position.side, leverage: position.leverage });
  let text2 = `${signed(favourable, 1)} bp from entry`;
  if (estimate) text2 += estimate.liquidated ? ` · beyond ${EDGE}` : ` · est. ${signed(estimate.percent, 0)}%`;
  if (kind === 'sl' && numeric(position.bust)) text2 += ` · ${Math.round(Math.abs(level - position.entry) / Math.abs(position.bust - position.entry) * 100)}% to ${EDGE}`;
  return text2;
}

/** Tell the worker when a guard is live, and hold a Web Lock so Chrome does not freeze this window under it. */
function reportLive(live) {
  if (live === reportedLive) return;
  reportedLive = live;
  if (attached) void send('guardState', { live });
  if (live && !releaseLock) void navigator.locks?.request('smt-1000x-scalp-guard', () => {
    if (disposed || !reportedLive) return;
    return new Promise(resolve => { releaseLock = resolve; });
  }).catch(() => { /* window closing or Web Locks unavailable */ });
  if (!live && releaseLock) { releaseLock(); releaseLock = null; }
}

function drawGuard() {
  if (disposed) return;
  const snap = guard.snapshot(), now = Date.now(), position = selectedPosition();
  const live = currentPrice() !== null, readable = pageState?.ok && pageState.recognized;
  const busy = LIVE_STATES.includes(snap.state);
  $('guard').dataset.state = snap.state;
  reportLive(anyLive());
  $('guard-badge').textContent = { idle: 'TP/SL off', armed: snap.mode === 'close' ? 'Armed · will press Close' : 'Armed · alert only', triggered: 'Triggered',
    clicked: 'Close pressed', closed: 'Closed', alerted: 'Level reached', unconfirmed: 'Not confirmed', failed: 'Failed' }[snap.state];
  for (const id of ['guard-position', 'guard-tp', 'guard-sl', 'guard-unit']) $(id).disabled = busy;
  for (const input of document.querySelectorAll('input[name="guard-mode"], .chips button')) input.disabled = busy;
  drawEntry(busy);
  $('guard-arm').hidden = busy; $('guard-disarm').hidden = !busy; $('guard-disarm').disabled = snap.state !== 'armed';
  $('guard-arm').disabled = !attached || !position;
  $('guard-arm').dataset.help ??= $('guard-arm').title;
  $('guard-arm').title = !attached ? `Open this window from the Jupiter ${PAGE_NAME} tab first. — ${$('guard-arm').dataset.help}`
    : !position ? `Arm protects a position that is already open, and none is listed for ${SYMBOL}. Open one with Long or Short; its levels are then armed automatically. — ${$('guard-arm').dataset.help}`
      : $('guard-arm').dataset.help;
  $('guard-arm').textContent = mode() === 'close' ? 'Arm · press Close' : 'Arm · alert only';
  $('guard-show').disabled = !linked;
  for (const id of ['guard-tp-unit', 'guard-sl-unit']) $(id).textContent = unit() === 'bp' ? '(bp from entry)' : '(price)';
  $('guard-tp-note').textContent = levelNote(position, $('guard-tp').value, 'tp');
  $('guard-sl-note').textContent = levelNote(position, $('guard-sl').value, 'sl');
  const levels = [snap.levels.takeProfit !== null ? `TP ${snap.levels.takeProfit}` : null, snap.levels.stopLoss !== null ? `SL ${snap.levels.stopLoss}` : null].filter(Boolean).join(' · ');
  const which = reasonLabel(snap.trigger?.reason);
  const unprotected = snap.state === 'armed' && (!live || (snap.mode === 'close' && !readable));
  $('guard').toggleAttribute('data-unprotected', unprotected);
  let status;
  // "Off" here is only the take profit and stop loss watch. It never blocks Long or Short.
  if (snap.state === 'idle') status = snap.note === 'position_gone' ? 'TP/SL off: the position is no longer listed on the Jupiter page.'
    : !attached ? `TP/SL off. Open this window from the “1s scalp” button on the Jupiter ${PAGE_NAME} tab.`
      : position && positionKey(position) === autoWatchKey() ? 'The selected position is Auto’s trade, watched with Auto’s own levels (see Auto). This does not block Long or Short: a hand trade gets the levels above.'
      : position ? 'TP/SL off for the selected position. Enter a take profit or stop loss above and press Arm. This does not block Long or Short.'
        : 'TP/SL off: no open position to protect yet. This does not block Long or Short. A position opened here gets the levels above armed automatically.';
  else if (snap.state === 'armed') status = unprotected
    ? `ARMED BUT NOT PROTECTED: ${!live ? 'no fresh price' : `cannot read the Jupiter page (${reasonText(pageState?.reason)})`}. ${levels}`
    : `Armed · ${levels} · ${snap.mode === 'close' ? 'will press Close on the Jupiter page' : 'alert only'} · price ${((now - latest.quote.exchangeMs) / 1000).toFixed(1)} s old`;
  else if (snap.state === 'triggered') status = `${which} reached at ${snap.trigger.price}. Pressing Close on the Jupiter page…${snap.note ? ` (${reasonText(snap.note)})` : ''}`;
  else if (snap.state === 'clicked') status = `${which} reached at ${snap.trigger.price}. Close pressed at ${clock(snap.clickedAt)}. Approve in your wallet if it asks; waiting for the position to leave the list.`;
  else if (snap.state === 'closed') status = `Closed: the position left the Jupiter list after the ${which.toLowerCase()} at ${snap.trigger.price}. Check History for the fill.`;
  else if (snap.state === 'alerted') status = `${which} reached at ${snap.trigger.price} (${clock(snap.trigger.at)}). Alert only: nothing was pressed.`;
  else if (snap.state === 'unconfirmed') status = `Close was pressed but ${snap.note === 'page_unreadable' ? 'the Jupiter page can no longer be read, so the outcome is unknown' : 'the position is still listed'}. Check the wallet prompt and the Jupiter tab. The guard will not press again.`;
  else status = `COULD NOT CLOSE: ${reasonText(snap.note)}. The position may still be open; act on the Jupiter tab.`;
  if (status !== lastStatus) { $('guard-status').textContent = status; lastStatus = status; }
  const merged = [...snap.journal, ...autoGuard.snapshot().journal.map(row => ({ ...row, watch: 'auto' })), ...events].sort((a, b) => a.at - b.at);
  if (merged.length !== logCount) {
    logCount = merged.length;
    $('guard-log').querySelector('ol').replaceChildren(...merged.map(row => {
      const item = document.createElement('li');
      const { at, event, ...rest } = row;
      item.textContent = `${clock(at)} ${event} ${Object.entries(rest).filter(([, value]) => value !== null && value !== undefined).map(([key, value]) => `${key}=${value}`).join(' ')}`;
      return item;
    }));
  }
  drawPriceLines();
  drawAutoWatch();
}

function arm(event) {
  if (!event.isTrusted) return;
  const errors = [], position = selectedPosition();
  const levels = resolveLevels({ unit: unit(), takeProfitText: $('guard-tp').value, stopLossText: $('guard-sl').value, position });
  errors.push(...(position ? levels.errors : []), ...priceLikeErrors(), ...basisErrors(position));
  const { takeProfit, stopLoss } = levels;
  errors.push(...stopMarginErrors(position, stopLoss));
  if (position && positions.filter(row => positionKey(row) === positionKey(position)).length !== 1) {
    errors.push('Two listed positions look identical (same market, side, leverage and entry), so the guard could not tell them apart.');
  }
  if (position && positionKey(position) === autoWatchKey()) {
    errors.push('This is Auto’s trade: it is watched with the levels in the Auto box. Choose another position, or switch Auto off and press Stop watching under it first.');
  }
  if (mode() === 'close' && position && !['ready', 'locked', 'disabled'].includes(position.close.state)) {
    errors.push('This position has no Close button the guard can press (it may be a locked mode or already closing).');
  }
  if (!errors.length) {
    const result = guard.arm({ position, price: currentPrice(), takeProfit, stopLoss, mode: mode(), nowMs: Date.now() });
    errors.push(...result.errors);
    if (result.ok) {
      saveSettings(); void record(guard.snapshot());
      // Arming is the gesture that lets the alert sound play later.
      try { audio ??= new AudioContext(); void audio.resume(); } catch { /* no audio device */ }
    }
  }
  $('guard-errors').textContent = errors.join(' ');
  drawGuard();
}

function fillLevel(button) {
  $('guard-errors').textContent = '';
  if (button.dataset.clear) {
    if (button.dataset.clear !== 'sl') $('guard-tp').value = '';
    if (button.dataset.clear !== 'tp') $('guard-sl').value = '';
  } else if (unit() === 'bp') {
    const leverage = planLeverage();
    if (button.dataset.tp) $('guard-tp').value = button.dataset.tp;
    else if (!leverage || !(bustBps(leverage) > 0)) $('guard-errors').textContent = `The leverage could not be read from the Jupiter page, so the ${EDGE} distance is unknown.`;
    else $('guard-sl').value = (Number(button.dataset.sl) * bustBps(leverage)).toFixed(2);
  } else {
    const position = selectedPosition(), price = currentPrice();
    if (!position || price === null) $('guard-errors').textContent = 'Price levels need an open position and a live price.';
    else if (button.dataset.tp) $('guard-tp').value = (price * (1 + (position.side === 'long' ? 1 : -1) * Number(button.dataset.tp) / 1e4)).toFixed(decimalsOf(position));
    else if (!numeric(position.bust)) $('guard-errors').textContent = 'The bust price could not be read from the page.';
    else $('guard-sl').value = (price + Number(button.dataset.sl) * (position.bust - price)).toFixed(decimalsOf(position));
  }
  saveSettings();
  drawGuard();
}

/* ------------------------------------------------------------------ entry -- */

function saveSettings() {
  // An unusable timing is kept off the disk: the last good one stays saved, and Paper refuses to start until it is fixed.
  const timing = paperTiming();
  settings = { mode: mode(), unit: unit(), takeProfit: $('guard-tp').value.trim(), stopLoss: $('guard-sl').value.trim(),
    autoTakeProfit: $('auto-tp').value.trim().slice(0, 24), autoStopLoss: $('auto-sl').value.trim().slice(0, 24), muted: settings.muted === true, timeframe,
    paperTiming: paperTimingErrors(timing).length ? settings.paperTiming : timing, afterHold: afterHold(),
    cooldownS: Number.isInteger(cooldown()) && cooldown() >= 0 && cooldown() <= AUTO_LIMITS.cooldownMaxS ? cooldown() : settings.cooldownS,
    // The dollar figure is remembered, and so is choosing $: a new window must not fall back to a share of the balance
    // after the owner has been trading a fixed small amount. A share (¼ to all) is never remembered: it starts on ¼.
    entryUsd: usdAmount($('entry-usd').value) ?? settings.entryUsd,
    entrySize: size() === 'usd' ? 'usd' : null,
    resultsWallet: walletOk(settings.resultsWallet) ? settings.resultsWallet : null,
    bots: Array.isArray(settings.bots) ? settings.bots : [],
    blitz: blitzSaved(),
    fills: cleanFills(settings.fills),
    // The payout is kept per coin: its Perps terms are that coin's. An unusable one is not saved.
    payouts: { ...settings.payouts, ...(SYMBOL_OK && !tradeablePayoutErrors(paperPayout()).length ? { [SYMBOL]: storedPayout(paperPayout()) } : {}) },
    defaults: DEFAULTS_VERSION };
  void persist();
}

/**
 * Why a press of Long or Short would not reach the Jupiter page right now, or '' when it would. The buttons are
 * never disabled on this account: a press that cannot go through says why in the status line.
 */
function entryBlock() {
  const order = form();
  if (!attached) return `Open this window from the Jupiter ${PAGE_NAME} tab.`;
  if (guards().some(g => ['triggered', 'clicked'].includes(g.snapshot().state))) return 'A close is being pressed on the Jupiter page right now. Press again in a moment.';
  if (entry.pending || opening) return 'An entry request is out.';
  // The new position is found by comparing the list before and after, so the list must be whole now.
  if (!pageState?.ok || !pageState.recognized) return `Cannot read the positions list: ${reasonText(pageState?.reason)}. Show the Positions tab on the Jupiter page.`;
  if (pageState.pending || pageState.unreadable) return 'A listed position is still opening or could not be read.';
  if (!order?.recognized) return `Cannot read the order form: ${reasonText(order?.reason ?? pageState?.reason)}.`;
  if (order.market !== SYMBOL) return `The Jupiter tab is on ${order.market || 'another market'}, not ${SYMBOL}.`;
  if (PERPS_BETA ? order.mode !== 'Market' : order.mode !== 'Classic') return PERPS_BETA ? 'Select the Market tab on the Jupiter order form.' : 'Switch the Jupiter page to Classic mode.';
  if (PERPS_BETA && !/[1-9]/.test((order.balanceText ?? '').split(' ')[0])) return 'No USDC is available on the Jupiter Perps page.';
  // This venue keeps one net position per market: a second entry would add to, shrink or flip the open one, and its levels with it.
  if (PERPS_BETA && (pageState.positions ?? []).some(row => row.coin === SYMBOL)) return `A ${SYMBOL} position is already open on the Jupiter page. Close it there before opening another from this window.`;
  if (!order.leverage) return 'The page’s leverage could not be read.';
  if (currentPrice() === null) return 'No fresh price.';
  return '';
}

function drawEntry(guardLive) {
  const snap = entry.snapshot(), block = entryBlock(), order = form();
  const label = { 0.25: '¼', 0.5: '½', 0.75: '¾', 1: 'all' };
  for (const side of ['long', 'short']) {
    // Never disabled. The Jupiter page keeps its own Long and Short disabled until an amount is in its field, and the
    // amount is set as part of the press, so what the page shows before a press says nothing about whether one works.
    const button = $(`entry-${side}`);
    button.disabled = false;
    button.dataset.help ??= button.title;
    button.title = block ? `${block} — ${button.dataset.help}` : button.dataset.help;
  }
  for (const input of document.querySelectorAll('input[name="entry-size"], input[name="entry-leverage"], #entry-usd')) input.disabled = entry.pending || opening || input.dataset.unavailable === 'true';
  const request = snap.request, status = $('entry-status');
  status.dataset.state = snap.state;
  const planned = chosenLeverage() ?? order?.leverage;
  status.textContent = snap.state === 'sent' ? (request.uncertain
      ? `The Jupiter tab did not answer (${reasonText(snap.note)}), so the ${request.side} may or may not have been pressed. Check the Jupiter tab; watching for a new position.`
      : request.clickedAt
        ? `${request.side} pressed for ${request.amountText ?? '?'} at ${request.leverage ? `${request.leverage.toLocaleString()}×` : 'the page’s leverage'}. Approve in your wallet if it asks; waiting for the position to be listed.`
        : `Asking the Jupiter page to open a ${request.side}…`)
      : snap.state === 'opened' ? `Opened ${request.side}. ${openedWatch?.snapshot().state !== 'armed' ? 'No take profit or stop loss is armed.'
        : openedWatch === autoGuard ? 'Auto’s trade: watched with Auto’s own levels.' : 'Levels armed from its entry.'}`
        : snap.state === 'unseen' ? `No new ${request.side} was listed within 60 s. Check the wallet prompt and the Jupiter tab; a position listed in the next ten minutes still gets its levels.`
          : snap.state === 'failed' ? `NOT OPENED: ${reasonText(snap.note)}. The page’s ${request.side} button was not pressed.`
            // Idle: say in plain sight what is needed to open, or that the buttons are ready. Hover is not enough.
            : block ? `A press would not go through: ${block}`
              : `Ready: one press of Live long or Live short opens ${size() === 'usd' ? `$${usdAmount($('entry-usd').value) ?? $('entry-usd').value.trim()}` : `${label[size()]} of the available funds`} at ${planned ? `${planned.toLocaleString()}×` : 'the page’s leverage'}, a real position on the Jupiter tab.${guardLive
                ? ' A take profit or stop loss is live on another position, so the new one opens without levels until that one is disarmed.' : ''}`;
}

async function pressSide(event) {
  // detail counts clicks in one burst: the second half of a double-click is not a new decision.
  if (!event.isTrusted || event.detail > 1) return;
  await openSide(event.currentTarget.dataset.side);
}

/**
 * Open a position: the checks, then one request to the Jupiter tab. A hand press arrives through pressSide, which
 * needs a real click. Auto trading calls it with `byAuto`, and then any refusal stops auto instead of being retried.
 */
async function openSide(side, { byAuto = false } = {}) {
  if (opening) { if (byAuto) stopAuto('an entry request was already out'); return; }
  const errors = [];
  const closePressing = guards().some(g => ['triggered', 'clicked'].includes(g.snapshot().state));
  const block = entryBlock();
  if (block) errors.push(block);
  // A hand press takes the Order box's levels. Auto takes its own, which are always distances and always press Close.
  const fields = byAuto ? AUTO_LEVEL_FIELDS : HAND_LEVEL_FIELDS;
  const takeProfitText = $(fields[0][1]).value.trim(), stopLossText = $(fields[1][1]).value.trim();
  // A new position has no entry until it fills, so its levels must be distances.
  if (!byAuto && (takeProfitText || stopLossText) && unit() !== 'bp') errors.push('A new position needs its levels as distances: switch “as” to bp from entry, or clear them.');
  const takeProfitBps = takeProfitText ? parseDistance(takeProfitText) : null, stopLossBps = stopLossText ? parseDistance(stopLossText) : null;
  if (takeProfitText && takeProfitBps === null) errors.push(`${fields[0][0]} is not a plain distance in basis points.`);
  if (stopLossText && stopLossBps === null) errors.push(`${fields[1][0]} is not a plain distance in basis points.`);
  errors.push(...(byAuto ? priceLikeIn(AUTO_LEVEL_FIELDS) : priceLikeErrors()));
  const order = form(), leverage = chosenLeverage() ?? order?.leverage ?? null;
  if (!errors.length) {
    // On Perps the oracle the stop is judged on can sit up to the basis limit from the page's mark, so the stop must clear the
    // estimated liquidation by at least that much.
    errors.push(...validateEntry({ side, ...sizeRequest(), takeProfitBps, stopLossBps, bustBps: PERPS_BETA && bustBps(leverage) !== null ? Math.max(0, bustBps(leverage) - MAX_BASIS_BPS) : bustBps(leverage),
      form: order, closing: closePressing, pending: entry.pending, expectMode: PERPS_BETA ? 'Market' : 'Classic' }).errors);
  }
  // Auto's refusals stop Auto and are reported there; the Order box's error line is the hand press's.
  if (!byAuto) $('guard-errors').textContent = errors.join(' ');
  if (errors.length) {
    if (byAuto) stopAuto(`its entry was refused: ${errors[0]}`);
    drawGuard(); return;
  }
  const before = (pageState.positions ?? []).map(positionKey);
  const levelMode = byAuto ? 'close' : mode();
  const step = entry.begin({ side, ...sizeRequest(), takeProfitBps, stopLossBps, mode: levelMode, before, nowMs: Date.now() });
  // The open positions at the press: the trade's own is the one that appears after it.
  if (step.send) lastPress = { pressedMs: Date.now(), before: new Set(openNow.map(row => row.positionId)), usd: sizeRequest().usd ?? null };
  saveSettings();
  try { audio ??= new AudioContext(); void audio.resume(); } catch { /* no audio device */ }
  if (!step.send) { if (byAuto) stopAuto('an entry request was already out'); drawGuard(); return; }
  opening = true;
  autoEntering = byAuto;
  note('entry-requested', { side, ...sizeRequest(), leverage, takeProfitBps, stopLossBps, mode: levelMode, auto: byAuto });
  drawGuard();
  try {
    // One request, never repeated: a missing reply is reported, and the owner checks the Jupiter tab.
    const reply = await send('openPosition', { side, ...sizeRequest(), ...(chosenLeverage() ? { leverage: chosenLeverage() } : {}) });
    entry.onReply(reply?.ok === false ? { clicked: false, reason: reply.reason } : reply, Date.now());
    const snap = entry.snapshot();
    if (snap.state === 'failed') { note('entry-failed', { reason: snap.note, detail: reply?.detail }); alertOwner(`${SYMBOL} ${side} was not opened`, `Reason: ${reasonText(snap.note)}.`); }
    else if (snap.request.uncertain) { note('entry-unknown', { reason: snap.note }); alertOwner(`${SYMBOL} ${side}: outcome unknown`, 'The Jupiter tab did not answer. Check it: the position may have opened.'); }
    else note('entry-pressed', { side, amount: snap.request.amountText, leverage: snap.request.leverage });
    // Auto never goes on after an entry whose outcome it cannot state: a failed press, or one the page may or may not have taken.
    if (byAuto && (snap.state === 'failed' || snap.request?.uncertain)) { autoEntering = false; stopAuto(`its entry ${snap.state === 'failed' ? `was refused (${reasonText(snap.note)})` : 'has an unknown outcome'}`); }
  } finally {
    opening = false;
    drawGuard();
  }
}

/** A position this window opened has been listed: select it and arm its levels from the real entry. */
function onOpened({ position, request }) {
  // An entry auto asked for: the trade is auto's from here, and a signal may close it.
  const byAuto = autoEntering && auto.mode === 'live';
  autoEntering = false;
  note('entry-listed', { key: positionKey(position), entry: position.entryText, auto: byAuto });
  // Tracked until it closes, for its row in the trades table and its real result.
  if (lastPress && !PERPS) {
    liveTrades.set(positionKey(position), { key: positionKey(position), mode: byAuto ? 'live' : 'hand', side: position.side, leverage: position.leverage ?? null,
      entry: position.entry, entryText: position.entryText, coin: SYMBOL, openedMs: Date.now(), context: callContext(lastPress.pressedMs), ...lastPress, match: null });
    lastPress = null;
    matchTrades();
  }
  positions = pageState.positions.filter(row => row.coin === SYMBOL);
  // Each trade has its own watch: Auto's trade Auto's, a hand trade the Order box's. A hand trade opened while Auto's is
  // under way is therefore armed with its own levels.
  const watch = byAuto ? autoGuard : guard;
  openedWatch = null;
  drawPositions();
  if (!byAuto) $('guard-position').value = positionKey(position);
  const noLevels = request.takeProfitBps === null && request.stopLossBps === null;
  if (noLevels && !byAuto) { alertOwner(`${SYMBOL} ${request.side} opened`, `Entry ${position.entryText}. No take profit or stop loss is armed.`); return; }
  const levels = resolveLevels({ unit: 'bp', takeProfitText: request.takeProfitBps === null ? '' : String(request.takeProfitBps),
    stopLossText: request.stopLossBps === null ? '' : String(request.stopLossBps), position });
  // One hand watch: while it is on another hand position, this one opens without levels, and the alert says why.
  const refused = noLevels ? [] : !byAuto && isLive(guard) ? ['A take profit or stop loss is still live on another hand position: disarm it there, then arm this one from the Order box.']
    : [...levels.errors, ...basisErrors(position), ...stopMarginErrors(position, levels.stopLoss)];
  const result = refused.length ? { ok: false, errors: refused }
    // Price may already be past a level set before the fill. Arm anyway and let the next line act on it.
    // signalOnly: an auto trade with no levels is still watched, so that a signal can press its Close.
    : watch.arm({ position, price: currentPrice(), takeProfit: levels.takeProfit, stopLoss: levels.stopLoss, mode: request.mode, allowCrossed: true, signalOnly: byAuto, nowMs: Date.now() });
  if (byAuto) {
    if (auto.opened({ side: position.side, price: position.entry, nowMs: Date.now(), leverage: position.leverage })) autoKey = positionKey(position);
    if (!result.ok) stopAuto(`it could not watch the new position (${result.errors.join(' ')})`);
    drawAuto();
  }
  if (result.ok) {
    openedWatch = watch;
    void record(watch.snapshot());
    alertOwner(`${SYMBOL} ${request.side} opened${byAuto ? ' (auto)' : ''}`, `Entry ${position.entryText}. ${noLevels ? 'Watched for a closing signal.' : `Levels armed (${request.mode === 'close' ? 'will press Close' : 'alert only'}).`}`);
    if (latest?.quote) handleGuard(watch.onQuote(latest.quote, Date.now()), watch);
  }
  else {
    // The position is open with no protection: say so as loudly as a failed close.
    $('guard-errors').textContent = `The position opened but its levels could not be armed: ${result.errors.join(' ')}`;
    note('arm-failed', { reason: result.errors.join(' ') });
    alertOwner(`${SYMBOL} ${request.side} opened WITHOUT its levels`, result.errors.join(' '));
  }
}

/* ------------------------------------------------------------- auto trade -- */

/**
 * Why auto could not press an entry right now, or '' when it could. One Auto trade at a time. A position opened by hand
 * does not stop it on 1000x, where each position is separate and has its own watch; on the Perps page entryBlock keeps
 * to one position per market.
 */
function autoBlock() {
  if (auto.mode === 'paper') return currentPrice() === null ? 'No fresh price.' : '';
  const block = entryBlock();
  if (block) return block;
  if (isLive(autoGuard)) return 'Auto’s last trade is still being watched.';
  if (autoKey) return 'Auto’s last trade is still listed on the Jupiter page.';
  return '';
}

/** The exit options as typed. A stop loss counts only as a distance in bp, the only kind a new position can have. */
const ruleOn = name => document.querySelector(`input[name="auto-${name}"]:checked`)?.value === 'on';
const setRule = (name, on) => { document.querySelector(`input[name="auto-${name}"][value="${on ? 'on' : 'off'}"]`).checked = true; };
// A stop loss is a way out only when the window presses Close at a level: in alert-only mode it just sounds.
/** The paper timing as typed, in seconds; anything that is not a number reads as NaN and is refused. */
const PAPER_INPUTS = Object.freeze({ openS: 'paper-open', holdS: 'paper-hold', closeMinS: 'paper-close-min', closeMaxS: 'paper-close-max' });
const paperTiming = () => Object.fromEntries(Object.entries(PAPER_INPUTS).map(([key, id]) => [key, $(id).value.trim() === '' ? NaN : Number($(id).value)]));
const afterHold = () => document.querySelector('input[name="auto-afterhold"]:checked')?.value === 'fresh' ? 'fresh' : 'showing';
const cooldown = () => $('auto-cooldown').value.trim() === '' ? NaN : Number($('auto-cooldown').value);
const autoOptions = () => ({ closeOnReversal: ruleOn('reversal'), closeOnOpposite: ruleOn('opposite'), closeOnSecondOpposite: ruleOn('second'),
  closeOnTake: ruleOn('take'), takeSlopeS: Number($('auto-take-slope').value), swing: ruleOn('swing'), afterHold: afterHold(),
  swingNeed: ruleOn('swing-very') ? 'very' : 'strong', swingSlope: ruleOn('swing-slope'), swingSlopeS: Number($('auto-swing-slope-s').value),
  hasStop: parseDistance($('auto-sl').value.trim()) !== null, maxTrades: Number($('auto-max').value), cooldownS: cooldown(), forever: ruleOn('forever'),
  entryNeed: document.querySelector('input[name="auto-entry"]:checked')?.value ?? 'strong' });
/** The paper payout as typed. maxLeverage is what Perps allows on this coin, or null where it has no market. */
const numberIn = id => $(id).value.trim() === '' ? NaN : Number($(id).value);
const paperPayout = () => ({ model: document.querySelector('input[name="paper-payout"]:checked')?.value === 'perps' ? 'perps' : '1000x',
  leverage: numberIn('paper-leverage'), feeBps: numberIn('paper-fee'), bufferBps: numberIn('paper-buffer'), maxLeverage: PERPS_MARKET?.max ?? null });
const storedPayout = p => ({ model: p.model, leverage: p.leverage, feeBps: p.feeBps, bufferBps: p.bufferBps });
const PAYOUT_INPUTS = Object.freeze(['paper-leverage', 'paper-fee', 'paper-buffer']);

/** The payout terms in words: where the trade is liquidated, and what the fees take. */
function payoutText(p) {
  const errors = tradeablePayoutErrors(p);
  if (errors.length) return { text: errors.join(' '), error: true };
  const lev = p.leverage.toLocaleString('en-US'), liq = liquidationBps(p).toFixed(1);
  if (p.model === 'perps') {
    return { text: `At ${lev}× a Perps trade is liquidated ${liq} bp against it: ${(1e4 / p.leverage).toFixed(0)} bp of collateral less a ${p.feeBps} bp fee each way and a ${p.bufferBps} bp buffer. `
      + `The fees take ${(2 * p.feeBps).toFixed(1)} bp of the move, ${(2 * p.feeBps * p.leverage / 100).toFixed(2)}% of the collateral, on every trade.`, error: false };
  }
  return { text: `At ${lev}× the 1000x payout busts ${liq} bp against the trade. Its close fee is ${(p.leverage * 0.002).toFixed(p.leverage >= 100 ? 1 : 3)}% of the collateral, `
    + 'a win under 0.2 bp pays nothing, a win pays less than the linear profit (most cut on small moves, never over 90%), and a win fee of 3% (4% to 5% above $5,000) comes off it.', error: false };
}

/** What will close the trade, in plain words: the first of these to happen does it. */
/**
 * Auto's two level fields as distances for a run: { levels, errors }. Paper plays them on its trades; live arms them on
 * each entry (openSide), with the same checks.
 */
function autoLevelInput() {
  const errors = [], levels = { takeProfitBps: null, stopLossBps: null };
  for (const [[label, id], key] of [[AUTO_LEVEL_FIELDS[0], 'takeProfitBps'], [AUTO_LEVEL_FIELDS[1], 'stopLossBps']]) {
    const text = $(id).value.trim(), value = text ? parseDistance(text) : null;
    if (text && value === null) errors.push(`${label} is not a plain distance in basis points.`);
    levels[key] = value;
  }
  errors.push(...priceLikeIn(AUTO_LEVEL_FIELDS));
  return { levels, errors };
}

function exitsText() {
  const o = autoOptions(), parts = [];
  // Auto's own levels always press Close, in Paper exactly as live (0.42.0).
  const level = (label, text) => { if (parseDistance(text.trim()) !== null) parts.push(`Auto’s ${label} ${text.trim()} bp`); };
  level('stop loss', $('auto-sl').value); level('take profit', $('auto-tp').value);
  if (o.closeOnReversal) parts.push('the first reversal against the trade');
  if (o.closeOnOpposite) parts.push('the next strong opposite call');
  if (o.closeOnSecondOpposite) parts.push('the second strong opposite call');
  if (o.closeOnTake) parts.push(`in profit after fees with the ${o.takeSlopeS >= 60 ? `${o.takeSlopeS / 60} min` : `${o.takeSlopeS} s`} slope no longer going its way`);
  const when = o.afterHold === 'fresh' ? 'a new signal after the hold' : 'the call showing after the hold';
  const filters = [o.swingNeed === 'very' ? 'only if Very strong' : '', o.swingSlope ? `only with the ${o.swingSlopeS >= 60 ? `${o.swingSlopeS / 60} min` : `${o.swingSlopeS} s`} slope its way` : ''].filter(Boolean);
  const then = `${Number.isInteger(o.cooldownS) ? ` Next entry no sooner than ${o.cooldownS} s after a close` : ''}${o.swing ? `, except a swing into the call that closed it${filters.length ? ` (${filters.join(', ')})` : ''}` : ''}.`;
  return parts.length ? `The trade closes at the first of: ${parts.join(' · ')}. Signals count from ${when}.${then}` : 'No way out chosen yet: turn a closing rule On, or type Auto’s stop loss.';
}

/** Stop acting, say why, and say loudly when that leaves a trade with nothing to close it. */
function stopAuto(reason) {
  if (auto.mode === 'off') return;
  const wasLive = auto.mode === 'live', open = auto.position;
  // An entry still in flight is no longer Auto's: if it lands, it is a position like one opened by hand, and a run
  // started later must not adopt it.
  autoEntering = false;
  const dropped = auto.stop(reason, Date.now());
  autoNote = dropped ? `The paper ${dropped === 'entry' ? 'entry that had not started yet' : 'trade under way'} was dropped and is not counted.` : '';
  const watching = autoGuard.snapshot();
  const bare = wasLive && open && autoKey && watching.state === 'armed' && watching.levels.takeProfit === null && watching.levels.stopLoss === null;
  alertOwner(`${SYMBOL} auto stopped`, `Auto stopped: ${reason}.${bare ? ' The open trade has no take profit or stop loss and no closing signal now: close it yourself on the Jupiter tab.' : ''}${autoNote ? ` ${autoNote}` : ''}`);
  note('auto-stopped', { reason });
  drawAuto();
}

/** The trade auto opened has ended. A live result is estimated from the last price seen, not the fill. */
function finishAutoTrade(reason) {
  const tracked = autoKey ? liveTrades.get(autoKey) : null;
  if (autoKey) liveTrades.delete(autoKey);
  autoKey = null;
  const result = auto.closed({ price: currentPrice(), nowMs: Date.now(), reason });
  if (result) {
    note('auto-closed', { side: result.side, bp: result.bp === null ? null : Number(result.bp.toFixed(2)), reason, paper: result.paper });
    void addTrade({ ...result, ...matchFields(tracked) }).then(record => reconcile(record, tracked?.match?.owner));
  }
  drawAuto();
}

/** The position id and margin a tracked trade was matched to, for its row. */
const matchFields = tracked => ({ leverage: tracked?.leverage ?? null, positionId: tracked?.match?.positionId ?? null, marginUsd: tracked?.match?.marginUsd ?? null,
  fillBlockS: tracked?.fill?.blockS ?? null, fillFirstS: tracked?.fill?.firstS ?? null });

/** Match each tracked trade still without one to the public positions list; the first match teaches the wallet. */
function matchTrades() {
  const now = Date.now();
  for (const tracked of liveTrades.values()) {
    if (tracked.match || now - tracked.pressedMs > MATCH_WINDOW_MS + 30_000) continue;
    const match = matchOpened(openNow, tracked, { before: tracked.before, wallet: settings.resultsWallet });
    if (!match) continue;
    tracked.match = match;
    note('position-matched', { mode: tracked.mode, positionId: match.positionId });
    // How long this press took to fill: kept, shown beside Paper timing, and offered as the paper open delay.
    const fill = measureFill({ pressedMs: tracked.pressedMs, openedMs: match.openedMs, entry: match.entry, tape });
    if (fill) {
      tracked.fill = fill;
      note('fill-measured', { blockS: fill.blockS, firstS: fill.firstS, mode: tracked.mode });
      settings = { ...settings, fills: cleanFills([...(settings.fills ?? []), { ...fill, symbol: SYMBOL }]) };
      void persist(); fillKey = ''; drawFillDelay();
    }
    if (!settings.resultsWallet) { settings = { ...settings, resultsWallet: match.owner }; void persist(); tradesKey = ''; drawTrades(); }
  }
}

/**
 * Presses the owner made on the Jupiter page itself: each waits for the one new row of its side on this coin, then is
 * tracked like a hand trade, so it is timed to its fill and gets a row and its real result when it closes.
 */
function onPagePresses(state, listed) {
  if (PERPS) return;
  const now = Date.now();
  for (const press of Array.isArray(state?.presses) ? state.presses : []) {
    if (!(press?.ms > pagePressSeenMs)) continue;
    pagePressSeenMs = press.ms;
    if (state.form?.market !== SYMBOL || (press.side !== 'long' && press.side !== 'short')) continue;
    pagePresses.push({ pressedMs: press.ms, side: press.side, leverage: Number.isInteger(press.leverage) ? press.leverage : null,
      before: new Set(openNow.map(row => row.positionId)), beforeKeys: new Set(listed.filter(row => row.coin === SYMBOL).map(positionKey)) });
    note('page-press', { side: press.side, leverage: press.leverage ?? null });
  }
  for (const press of [...pagePresses]) {
    const row = now - press.pressedMs > MATCH_WINDOW_MS ? null : newRowFor(listed, press, SYMBOL, positionKey, key => liveTrades.has(key));
    if (!row && now - press.pressedMs <= MATCH_WINDOW_MS) continue;
    pagePresses.splice(pagePresses.indexOf(press), 1);
    if (!row) continue;
    const key = positionKey(row);
    liveTrades.set(key, { key, mode: 'page', side: row.side, leverage: row.leverage ?? press.leverage, entry: row.entry, entryText: row.entryText, coin: SYMBOL,
      openedMs: now, context: callContext(press.pressedMs), pressedMs: press.pressedMs, before: press.before, usd: null, match: null });
    note('page-press-listed', { key, entry: row.entryText });
    matchTrades();
  }
}

/** A hand trade this window opened has left the page's list: its row, then its real result. */
function finishHandTrade(tracked, reason) {
  liveTrades.delete(tracked.key);
  const now = Date.now(), price = currentPrice();
  const bp = price && tracked.entry > 0 ? (tracked.side === 'long' ? 1 : -1) * (price / tracked.entry - 1) * 1e4 : null;
  const result = { side: tracked.side, entry: tracked.entry, exit: price, bp, reason, paper: false, mode: tracked.mode === 'page' ? 'page' : 'hand', atMs: now,
    heldMs: now - tracked.openedMs, tookMs: now - tracked.pressedMs, callMs: tracked.pressedMs, openMs: tracked.openedMs, leverage: tracked.leverage,
    context: tracked.context, ...matchFields(tracked) };
  note('hand-closed', { side: tracked.side, bp: bp === null ? null : Number(bp.toFixed(2)), reason });
  void addTrade(result).then(record => reconcile(record, tracked.match?.owner));
}

/**
 * Read the wallet's closed positions until this one appears, then put its real exit, PnL and net % on its row. A result
 * not there within RECONCILE_MS is left as the estimate, and the row says so.
 */
async function reconcile(record, owner) {
  if (!record?.positionId || !walletOk(owner)) return;
  const until = Date.now() + RECONCILE_MS;
  const update = fields => changeTrades(stored => stored.map(row => row.id === record.id && row.positionId === record.positionId ? { ...row, ...fields } : row))
    .then(saved => { if (saved) trades = saved; tradesKey = ''; drawTrades(); });
  while (Date.now() < until && !disposed) {
    await new Promise(resolve => setTimeout(resolve, 4000));
    if (disposed) return;
    try {
      const response = await fetch(HISTORY_URL(owner), { cache: 'no-store', credentials: 'omit', signal: AbortSignal.timeout(4000) });
      if (!response.ok) continue;
      const real = closedResult(await response.json(), record.positionId);
      if (real) { note('real-result', { positionId: record.positionId, netPct: real.realNetPct }); await update({ ...real, reconciled: true }); return; }
    } catch { /* tried again until the deadline */ }
  }
  if (!disposed) await update({ reconciled: false });
}

/** One closed bar: ask auto what to do, and do it through the paths a hand press uses. */
function autoStep() {
  if (auto.mode === 'off' || !view?.call) return;
  const now = Date.now(), live = auto.mode === 'live';
  const action = auto.onCall({ call: view.call, nowMs: now, block: autoBlock(), price: currentPrice(), slopes: view.slopes, context: callContext(now) });
  if (!action) { drawAuto(); return; }
  if (action.type === 'open') {
    if (live) { void openSide(action.side, { byAuto: true }); drawAuto(); return; }
    // Paper: pressed now, and it lands on the clock (paperTick) at the price of that moment, as a real entry lags.
    note('auto-paper-press', { side: action.side, landsInS: (action.landsMs - now) / 1000 });
  } else if (!live) {
    // Paper: held until the hold ends, then the close takes its delay. paperTick lands it.
    note('auto-paper-close-press', { reason: action.reason, pressInS: (action.pressMs - now) / 1000, landsInS: (action.landsMs - now) / 1000 });
  } else {
    const price = currentPrice(), request = autoGuard.requestClose({ reason: action.reason, price, nowMs: now });
    if (request) { note('auto-close', { reason: action.reason }); handleGuard(request, autoGuard); }
    else if (price === null) auto.retryClose();
    // Nothing armed and no close underway: the trade is out of reach of auto. Say so.
    else if (!isLive(autoGuard)) stopAuto('the open trade is no longer being watched, so a closing signal cannot press its Close');
  }
  drawAuto();
}

/** What else the window reads at this moment, kept with a trade that opens on it: the crowd, the shape, Very strong. */
function callContext(nowMs) {
  const fresh = crowd?.ok && nowMs - crowd.updatedMs <= CROWD_STALE_MS ? crowd.counts : null, window = shapeWindowFor(timeframe);
  const shape = view?.shapes?.find(row => row.window === window)?.shape ?? null;
  return { crowdTop: fresh?.n ?? null, crowdLong: fresh?.long ?? null, crowdShort: fresh?.short ?? null, crowd1000: fresh?.x1000 ?? null, crowd500: fresh?.x500 ?? null,
    shape, shapeWindowS: window, veryStrong: very?.direction ?? null, veryStrongAgree: very?.agree ?? null, turn: turn?.direction ?? null, turnBest: turn ? turn.best : null };
}

/** A paper trade's entry or close has landed, or its entry could not be priced. Runs on the clock, not on bars. */
function paperTick(now) {
  if (auto.mode !== 'paper') return;
  const event = auto.paperStep({ nowMs: now, price: currentPrice() });
  if (event === 'opened') { const p = auto.position; note('auto-paper-open', { side: p.side, price: p.entry }); }
  else if (event === 'level') { const c = auto.position?.close; if (c) note('auto-paper-level', { reason: c.reason, price: c.price, level: c.level, pressInS: Math.max(0, (c.pressMs - now) / 1000) }); }
  else if (event === 'closed' || event === 'liquidated') {
    const result = auto.snapshot().results.at(-1);
    note(event === 'closed' ? 'auto-paper-close' : 'auto-paper-liquidated', { reason: result.reason, bp: result.bp === null ? null : Number(result.bp.toFixed(2)),
      netPct: result.netPct === null ? null : Number(result.netPct.toFixed(2)), tookS: Math.round(result.tookMs / 1000) });
    void addTrade(result);
  } else if (event === 'failed') { note('auto-stopped', { reason: 'paper entry with no price' }); alertOwner(`${SYMBOL} auto stopped`, auto.status()); }
  // The draw loop redraws the countdowns; an event is drawn at once.
  if (event) drawAuto();
}

/** The paper timing in words, for the result line and the box's own read-out. */
const timingText = t => `starts ${t.openS} s after the call, no close for ${t.holdS} s, the close lands ${t.closeMinS === t.closeMaxS ? t.closeMinS : `${t.closeMinS} to ${t.closeMaxS}`} s after it is pressed`;

function drawAuto() {
  const live = auto.mode === 'live', paper = auto.mode === 'paper', running = live || paper;
  const mode = running ? auto.mode : 'off';
  $('auto').dataset.state = mode;
  $('auto').dataset.swing = ruleOn('swing') ? 'on' : 'off';
  for (const input of document.querySelectorAll('input[name="auto-mode"]')) input.checked = input.value === mode;
  $('auto-max').disabled = running || ruleOn('forever');
  for (const input of document.querySelectorAll('input[name="auto-forever"]')) input.disabled = running;
  $('auto-cooldown').disabled = running;
  $('timeframe').disabled = running;
  // A trade under way keeps the timing and the payout it started with.
  for (const id of Object.values(PAPER_INPUTS)) $(id).disabled = running;
  // A run keeps the levels it started with: each live trade is armed with them when it is listed.
  for (const [, id] of AUTO_LEVEL_FIELDS) $(id).disabled = running;
  const typedPayout = paperPayout(), perps = typedPayout.model === 'perps';
  for (const input of document.querySelectorAll('input[name="paper-payout"]')) input.disabled = running;
  $('paper-leverage').disabled = running;
  for (const id of ['paper-fee', 'paper-buffer']) { $(id).disabled = running || !perps; $(id).parentElement.dataset.off = String(!perps); }
  const payout = payoutText(paper ? { ...auto.payout, maxLeverage: typedPayout.maxLeverage } : typedPayout);
  if ($('paper-payout-text').textContent !== payout.text) $('paper-payout-text').textContent = payout.text;
  $('paper-payout-text').dataset.state = payout.error && !paper ? 'error' : '';
  const exits = exitsText();
  if ($('auto-exits').textContent !== exits) $('auto-exits').textContent = exits;
  const typed = paperTiming(), timingErrors = paperTimingErrors(typed), t = paper ? auto.timing : typed;
  const timing = timingErrors.length && !paper ? timingErrors.join(' ') : `A paper trade ${timingText(t)}: at least ${t.openS + t.holdS + t.closeMinS} s from the call to the close.`;
  if ($('paper-timing-text').textContent !== timing) $('paper-timing-text').textContent = timing;
  $('paper-timing-text').dataset.state = timingErrors.length && !paper ? 'error' : '';
  const summary = auto.summary(), paidAt = paper ? `${auto.payout.leverage.toLocaleString('en-US')}× ${auto.payout.model === 'perps' ? 'Perps' : '1000x payout'}` : '';
  const results = !summary.n ? '' : summary.paid
    ? ` Results: ${summary.ahead} of ${summary.paid} made money after fees, ${signed(summary.netPct, 1)}% of one trade's collateral in total at ${paidAt}${summary.liquidated ? `, ${summary.liquidated} liquidated` : ''}; the price moved ${signed(summary.bp, 1)} bp in total.`
    : ` Results: ${summary.wins} of ${summary.n} up, ${signed(summary.bp, 1)} bp in total (estimated from the last price seen, before fees).`;
  // Live trades open at the order panel's size: say which, so a share of the balance is never a surprise.
  const liveSize = live ? ` Each live trade opens ${size() === 'usd' ? `$${usdAmount($('entry-usd').value) ?? $('entry-usd').value.trim()}` : `${{ 0.25: '¼', 0.5: '½', 0.75: '¾', 1: 'all' }[size()]} of the funds available`}.` : '';
  const text = `${auto.status(Date.now())}${liveSize}${results}${autoNote ? ` ${autoNote}` : ''}`;
  const status = $('auto-status');
  status.dataset.state = mode;
  if (status.textContent !== text) status.textContent = text;
  const snap = auto.snapshot(), rows = [...snap.log].slice(-30), rowsKey = `${rows.length}:${rows.at(-1)?.at ?? 0}:${rows.at(-1)?.event ?? ''}`;
  if (rowsKey !== autoLogKey) {
    autoLogKey = rowsKey;
    $('auto-log').querySelector('ol').replaceChildren(...rows.map(row => {
      const item = document.createElement('li'), { at, event, ...rest } = row;
      item.textContent = `${clock(at)} ${event} ${Object.entries(rest).filter(([, value]) => value !== null && value !== undefined).map(([key, value]) => `${key}=${typeof value === 'number' ? Number(value.toFixed(2)) : value}`).join(' ')}`;
      return item;
    }));
  }
}

/** A paper level price, short enough to read: about seven significant figures. */
const levelText = price => String(Number(price.toPrecision(7)));

/** Auto's own take profit and stop loss watch, on the one live Auto trade and apart from the Order box's. */
function drawAutoWatch() {
  const snap = autoGuard.snapshot(), line = $('auto-watch');
  // A paper trade is watched with Auto's levels exactly as a live one is, by the paper trader itself (scalp-auto.js).
  const paperTrade = auto.mode === 'paper' ? auto.position : null;
  if (paperTrade?.levels) {
    const lv = paperTrade.levels, c = paperTrade.close, now = Date.now(), byLevel = c && Object.hasOwn(c, 'level');
    const at = [lv.takeProfit !== null ? `TP ${levelText(lv.takeProfit)}` : null, lv.stopLoss !== null ? `SL ${levelText(lv.stopLoss)}` : null].filter(Boolean).join(' · ');
    const text = byLevel ? `Paper trade: ${reasonLabel(c.reason)} at ${c.price}. ${c.pressMs > now ? `Close is pressed when the hold ends in ${Math.ceil((c.pressMs - now) / 1000)} s` : 'Close pressed'}; it lands in ${Math.max(0, Math.ceil((c.landsMs - now) / 1000))} s.`
      : `Paper trade watched: ${at} · will press Close, as live.`;
    line.dataset.state = byLevel ? 'triggered' : 'armed';
    if (line.textContent !== text) line.textContent = text;
    $('auto-watch-stop').hidden = true;
    return;
  }
  line.dataset.state = snap.state;
  const levels = [snap.levels.takeProfit !== null ? `TP ${snap.levels.takeProfit}` : null, snap.levels.stopLoss !== null ? `SL ${snap.levels.stopLoss}` : null].filter(Boolean).join(' · ');
  const which = reasonLabel(snap.trigger?.reason);
  const typed = [['TP', 'auto-tp'], ['SL', 'auto-sl']].map(([label, id]) => $(id).value.trim() ? `${label} ${$(id).value.trim()} bp` : null).filter(Boolean).join(', ');
  // Kept to about two lines, so the box below does not jump as the state changes.
  const text = snap.state === 'armed' ? `Auto’s trade watched: ${levels ? `${levels} · will press Close` : 'no level, closed by its rules'}.`
    : snap.state === 'triggered' ? `Auto’s trade: ${which} at ${snap.trigger.price}. Pressing Close…`
      : snap.state === 'clicked' ? `Auto’s trade: ${which} at ${snap.trigger.price}. Close pressed ${clock(snap.clickedAt)}; waiting for it to leave the list.`
        : snap.state === 'closed' ? `Auto’s last trade closed: ${which.toLowerCase()} at ${snap.trigger?.price}.`
          : snap.state === 'unconfirmed' ? 'Auto’s trade: Close pressed but not confirmed. Check the Jupiter tab.'
            : snap.state === 'failed' ? `Auto’s trade: COULD NOT CLOSE (${reasonText(snap.note)}). Act on the Jupiter tab.`
              : `Auto’s levels: ${typed ? `${typed} from each entry, pressing Close, in Paper as live` : 'none; a trade closes by its rules'}. Hand trades use the Order box’s.`;
  if (line.textContent !== text) line.textContent = text;
  // Once Auto is off its trade is the owner's: its watch can be stopped, and the position then protected from the Order box.
  $('auto-watch-stop').hidden = !(snap.state === 'armed' && auto.mode !== 'live');
}

/** The mode radios and options. Switching on takes a real click, like every press that can open a trade. */
function onAutoMode(event) {
  const wanted = event.target.value;
  if (!event.isTrusted || VIEW_ONLY) { drawAuto(); return; }
  autoNote = '';
  if (wanted === 'off') {
    if (auto.mode === 'off') { drawAuto(); return; }
    // A paper trade under way is dropped uncounted (auto.stop); a live one stays open on the page.
    stopAuto('you switched it off');
    return;
  }
  if (auto.mode !== 'off') { autoNote = auto.busy ? 'A trade is open: switch Auto off first.' : 'Switch Auto off before changing its mode.'; drawAuto(); return; }
  // Nothing on the Perps page has been opened or closed from here on the real page yet, even by hand: no Auto there.
  if (wanted === 'live' && PERPS_BETA) { autoNote = 'Live auto is not offered on the Perps page: its open and close have not been exercised on the real page. Paper works.'; drawAuto(); return; }
  if (wanted === 'live' && !attached) { autoNote = `Live needs this window opened from the Jupiter ${PAGE_NAME} tab.`; drawAuto(); return; }
  // Paper is paid only as a real trade could be: a 1000x payout at a leverage 1000x does not offer is refused.
  const unpayable = wanted === 'paper' ? tradeablePayoutErrors(paperPayout()) : [];
  if (unpayable.length) { autoNote = unpayable.join(' '); drawAuto(); return; }
  // Paper plays Auto's levels as live does, so it refuses the ones a live entry would refuse. Live checks them on each entry.
  const typedLevels = autoLevelInput();
  if (wanted === 'paper' && typedLevels.errors.length) { autoNote = typedLevels.errors.join(' '); drawAuto(); return; }
  const result = auto.start({ mode: wanted, options: autoOptions(), call: view?.call ?? null, nowMs: Date.now(), timing: paperTiming(), payout: paperPayout(),
    levels: typedLevels.errors.length ? null : typedLevels.levels });
  if (!result.ok) autoNote = result.errors.join(' ');
  else { try { audio ??= new AudioContext(); void audio.resume(); } catch { /* no audio device */ } note('auto-started', { mode: wanted, ...autoOptions(), ...auto.levels, ...(wanted === 'paper' ? { ...auto.timing, ...storedPayout(auto.payout) } : {}) }); }
  drawAuto();
}
function onAutoOption() {
  if (auto.mode === 'off') { drawAuto(); return; }
  const { maxTrades, cooldownS, forever, ...exits } = autoOptions(), result = auto.update(exits);
  // Refused: put the box back, because turning the only exit rule off would leave a trade with no way out.
  if (!result.ok) {
    const o = auto.snapshot().options;
    setRule('reversal', o.closeOnReversal); setRule('opposite', o.closeOnOpposite); setRule('second', o.closeOnSecondOpposite); setRule('take', o.closeOnTake); setRule('swing', o.swing);
    setRule('swing-very', o.swingNeed === 'very'); setRule('swing-slope', o.swingSlope); $('auto-swing-slope-s').value = String(o.swingSlopeS);
    $('auto-take-slope').value = String(o.takeSlopeS);
    document.querySelector(`input[name="auto-entry"][value="${o.entryNeed}"]`).checked = true;
    autoNote = result.errors.join(' ');
  }
  else autoNote = '';
  drawAuto();
}

/* ----------------------------------------------------------- trades table -- */

const tradesStorageKey = () => `${TRADES_STORAGE}.${SYMBOL}`;
let tradesNote = '', tradesChain = Promise.resolve();

/**
 * Every change to the stored table goes through here, one at a time across every window on this coin (a Web Lock),
 * and starts from a fresh read: a second window's rows are never written over. If the table cannot be read, nothing is
 * written and the row stays on screen until this window closes, with a note saying so.
 */
function changeTrades(change) {
  const run = async () => {
    let stored;
    try { stored = cleanRecords((await chrome.storage.local.get(tradesStorageKey()))[tradesStorageKey()]); }
    catch (error) { tradesNote = `The table could not be read, so nothing was saved (${String(error?.message ?? error).slice(0, 60)}). These rows stay until this window closes.`; return null; }
    const next = change(stored);
    if (!next) return stored;
    try { await chrome.storage.local.set({ [tradesStorageKey()]: next }); tradesNote = ''; }
    catch (error) { tradesNote = `The table could not be saved (${String(error?.message ?? error).slice(0, 60)}). These rows stay until this window closes.`; }
    return next;
  };
  const locked = () => globalThis.navigator?.locks ? navigator.locks.request(`scalp-trades-${SYMBOL}`, run) : run();
  tradesChain = tradesChain.then(locked, locked);
  return tradesChain;
}

async function addTrade(result) {
  if (!SYMBOL_OK) return;
  // A paper bot can outlive a change of timeframe. Attribute it to the entry call.
  const horizon = result.paper && result.botId ? result.context?.timeframeS : timeframe;
  let record = tradeRecord(result, { symbol: SYMBOL, page: PAGE_NAME, timeframeS: horizon });
  // The id goes on counting past rows that were cleared, so an Undo never brings back a second row with the same number.
  const nextId = rows => Math.max(0, ...rows.map(row => row.id ?? 0), ...(clearedTrades ?? []).map(row => row.id ?? 0)) + 1;
  const saved = await changeTrades(stored => { record = { ...record, id: nextId(stored) }; return cleanRecords([...stored, record]); });
  if (!saved) record = { ...record, id: nextId(trades) };
  if (record.botId) sessionBotTrades = cleanRecords([...sessionBotTrades, record]);
  trades = saved ?? cleanRecords([...trades, record]);
  tradesKey = '';
  drawTrades();
  return record;
}

async function clearTrades() {
  if (!trades.length) return;
  const before = trades;
  const saved = await changeTrades(stored => { clearedTrades = [...(clearedTrades ?? []), ...stored]; return []; });
  trades = saved ?? before;
  tradesKey = '';
  drawTrades();
}

async function undoClear() {
  if (!clearedTrades) return;
  const back = clearedTrades;
  const saved = await changeTrades(stored => cleanRecords([...back, ...stored].sort((a, b) => a.closeAt.localeCompare(b.closeAt))));
  if (saved) { trades = saved; clearedTrades = null; }
  tradesKey = '';
  drawTrades();
}

const fixed = (value, places) => typeof value === 'number' && Number.isFinite(value) ? value.toFixed(places) : '–';
const signedCell = (value, places) => typeof value === 'number' && Number.isFinite(value) ? signed(value, places) : '–';

function drawTrades() {
  const key = `${trades.length}:${trades.at(-1)?.id ?? 0}:${clearedTrades?.length ?? 0}:${tradesNote}`;
  if (key === tradesKey) return;
  tradesKey = key;
  const t = tradeTotals(trades);
  const wallet = settings.resultsWallet, walletText = wallet ? `Real results for live and hand trades are read from Jupiter's history for wallet ${wallet.slice(0, 4)}…${wallet.slice(-4)}, learned from a trade this window opened.`
    : 'Real results for live and hand trades appear once the wallet is learned from the first position this window opens.';
  if ($('trades-wallet').textContent !== walletText) $('trades-wallet').textContent = walletText;
  $('trades-wallet-forget').hidden = !wallet;
  const cleared = clearedTrades ? ` Cleared ${clearedTrades.length} trade${clearedTrades.length === 1 ? '' : 's'}: Undo brings ${clearedTrades.length === 1 ? 'it' : 'them'} back until this window closes.` : '';
  $('trades-totals').textContent = (!t.n ? `No finished Auto trades on ${SYMBOL || 'this coin'} yet. Each one is added here when it closes, paper and live.`
    : `${t.n} trade${t.n === 1 ? '' : 's'} on ${SYMBOL}. Paper: ${t.ahead} of ${t.paid} made money after fees, ${signed(t.netPct, 1)}% of one trade's collateral in total${t.liquidated ? `, ${t.liquidated} liquidated` : ''}.`
      + (t.real ? ` Live and hand, real: ${t.realAhead} of ${t.real} made money, ${t.realPnlUsd >= 0 ? '+' : '−'}$${Math.abs(t.realPnlUsd).toFixed(2)} on $${t.realMarginUsd.toFixed(2)} put up (${signed(t.realNetPct, 1)}%).` : '')
      + ` Price moved ${signed(t.moveBp, 1)} bp in total.`)
    + cleared + (tradesNote ? ` ${tradesNote}` : '');
  $('trades-undo').hidden = !clearedTrades;
  $('trades-totals').dataset.state = tradesNote ? 'error' : '';
  for (const id of ['trades-csv', 'trades-copy', 'trades-clear']) $(id).disabled = !trades.length;
  $('trades-table').tBodies[0].replaceChildren(...[...trades].reverse().map(row => {
    const tr = document.createElement('tr');
    tr.dataset.liquidated = String(row.liquidated === true);
    const real = typeof row.realNetPct === 'number';
    const cells = [row.id, row.callAt ? clock(Date.parse(row.callAt)) : '–', row.bot ? `bot ${row.bot.split(' · ')[0]}` : row.mode, row.side, row.entry ?? '–', real ? `${row.realExit} ✓` : row.exit ?? '–',
      signedCell(row.moveBp, 2), signedCell(row.bestBp, 1), signedCell(row.worstBp, 1),
      row.leverage ? `${row.leverage.toLocaleString('en-US')}× ${row.payout === 'perps' ? 'Perps' : row.mode === 'paper' ? '1000x' : 'page'}` : '–',
      real ? `${signedCell(row.realNetPct, 2)} ✓` : row.reconciled === false ? 'not found' : signedCell(row.netPct, 2), reasonLabel(row.reason), fixed(row.tookS, 1)];
    tr.append(...cells.map((value, i) => {
      const td = document.createElement('td');
      td.textContent = String(value);
      const number = i === 6 ? row.moveBp : i === 10 ? (real ? row.realNetPct : row.netPct) : null;
      if (i === 10 && real) td.title = `Real result from Jupiter's history: ${row.realPnlUsd >= 0 ? '+' : '−'}$${Math.abs(row.realPnlUsd).toFixed(2)} on $${row.marginUsd} put up, closed at ${row.realExit} (${row.realCloseReason ?? 'closed'}).`;
      if (i === 5 && real) td.title = 'Exit from Jupiter\'s history: the price the close filled at.';
      if (typeof number === 'number' && number !== 0) td.dataset.sign = number > 0 ? 'up' : 'down';
      return td;
    }));
    return tr;
  }));
}

function downloadTrades(records = trades, label = 'trades') {
  if (!records.length) return;
  const url = URL.createObjectURL(new Blob([toCsv(records)], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a'), stamp = new Date().toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-');
  link.href = url; link.download = `scalp-${label}-${SYMBOL}-${stamp}.csv`;
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

async function copyTrades() {
  if (!trades.length) return;
  try { await navigator.clipboard.writeText(toTsv(trades)); $('trades-totals').textContent = `Copied ${trades.length} trade${trades.length === 1 ? '' : 's'} as tab-separated text.`; }
  catch { $('trades-totals').textContent = 'The clipboard refused the copy. Use Download CSV.'; }
  tradesKey = '';
}

/* ------------------------------------------------------------ crowd watch -- */

/** One read of Jupiter's public positions list, at most one at a time and one a second. */
async function pollCrowd(now) {
  if (!SYMBOL_OK || crowdInFlight || now - lastCrowdAskMs < 1000) return;
  crowdInFlight = true; lastCrowdAskMs = now;
  try {
    const response = await fetch(CROWD_ENDPOINT, { cache: 'no-store', credentials: 'omit', signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    if (disposed) return;
    // The same read gives the open positions this window's own trades are matched to (live-results.js).
    openNow = openPositions(payload, SYMBOL);
    if (liveTrades.size) matchTrades();
    const read = readCrowd(payload, SYMBOL);
    if (!read.ok) throw new Error(read.reason);
    crowd = read; crowdError = '';
    crowdHistory.add(read, Date.now());
  } catch (error) {
    crowdError = String(error?.name === 'TimeoutError' ? 'timed out' : error?.message ?? error).slice(0, 60);
  } finally { crowdInFlight = false; }
}

const PLATE_TITLE = $('crowd-meter').title;
function drawCrowd(now) {
  const fresh = crowd?.ok && now - crowd.updatedMs <= CROWD_STALE_MS, c = crowd?.counts, lean = crowdLean(crowd, now);
  const plate = $('crowd-meter');
  plate.dataset.lean = lean ?? 'none';
  plate.dataset.fresh = String(Boolean(fresh && c?.n));
  const share = fresh && c.longShare !== null ? c.longShare : 0.5;
  $('crowd-long').style.width = `${Math.round(share * 100)}%`;
  $('crowd-meter').setAttribute('aria-valuenow', String(Math.round(share * 100)));
  const text = !crowd ? `Crowd: ${crowdError ? `no read yet (${crowdError})` : 'waiting for the first read'}.`
    : !fresh ? `Crowd: last read ${Math.round((now - crowd.updatedMs) / 1000)} s old${crowdError ? ` (${crowdError})` : ''}.`
      : !c.n ? `Crowd: no open 1000x ${SYMBOL} positions.`
        : `Crowd · top ${c.n} by uPnL: ${c.long} long · ${c.short} short${lean ? ` · leans ${lean === 'up' ? 'LONG' : 'SHORT'}` : ''}`;
  if ($('crowd-text').textContent !== text) $('crowd-text').textContent = text;
  const all = crowd?.all, detail = fresh && c.n ? `1000× ${c.x1000} · 500× ${c.x500} · other ${c.other} · all open ${all.n} (${all.long} long, ${all.short} short) · ${crowdHistory.length} reads this session` : '';
  if ($('crowd-detail').textContent !== detail) $('crowd-detail').textContent = detail;
  const tag = fresh && c.n ? `${c.long}L ${c.short}S` : crowd ? `${Math.min(99, Math.round((now - crowd.updatedMs) / 1000))} s old` : '–';
  if ($('crowd-tag').textContent !== tag) $('crowd-tag').textContent = tag;
  const title = `${PLATE_TITLE}\n\nNow: ${text}${detail ? `\n${detail}` : ''}`;
  if (plate.title !== title) plate.title = title;
}

/** A price with as many decimals as its size needs, always the same number, so it keeps one width as it ticks. */
function priceText(price) {
  const digits = price >= 1000 ? 2 : price >= 100 ? 3 : price >= 10 ? 4 : price >= 1 ? 5 : 6;
  return price.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** The live record on both clocks, the entry one first: it is the one a trade lives on. */
function scoreText(s) {
  const delay = Number.isInteger(paperTiming().openS) ? paperTiming().openS : PAPER_TIMING.openS;
  if (!s.call.n && !s.entry.n) return s.waiting ? ` ${s.waiting} waiting to be scored.` : '';
  const right = t => t.n ? `${t.hit} of ${t.n}` : 'none yet';
  return ` This window, ${timeframe} s on: from a ${delay} s entry right ${right(s.entry)}; from the call ${right(s.call)}${s.waiting ? `; ${s.waiting} waiting` : ''}.`;
}

const VERY_TITLE = $('very-strong').title, TURN_TITLE = $('turn').title;
function drawVeryStrong() {
  const v = very, record = scoreText(veryScore.stats());
  const text = !v ? 'Very strong: warming up.'
    : v.direction ? `VERY STRONG ${v.direction === 'up' ? 'UP' : 'DOWN'}: the strong call, both short slopes, the shape and the crowd all agree.${record}`
      : v.agree ? `Very strong: no (${v.agree} of ${v.of} agree; not with it: ${v.parts.filter(part => part.vote !== v.parts[0].vote).map(part => part.label).join(', ')}).${record}`
        : `Very strong: no strong call.${record}`;
  $('very-strong').dataset.direction = v?.direction ?? 'none';
  if ($('very-strong').textContent !== text) { $('very-strong').textContent = text; $('very-strong').title = `${VERY_TITLE}\n\nNow: ${text}`; }
}

function drawTurn() {
  const t = turn, record = scoreText(turnScore.stats());
  const text = !t ? 'Turn: warming up.'
    : t.direction ? `TURN ${t.direction === 'up' ? 'UP' : 'DOWN'}${t.best ? ' (V + prior slope the other way: the best on the recordings)' : ''}: ${t.reasons.join('; ')}.${record}`
      : `Turn: no.${record}`;
  $('turn').dataset.direction = t?.direction ?? 'none';
  if ($('turn').textContent !== text) { $('turn').textContent = text; $('turn').title = `${TURN_TITLE}\n\nNow: ${text}`; }
}

function drawShapes() {
  const rows = view?.shapes ?? [];
  $('shapes').tBodies[0].replaceChildren(...rows.map(row => {
    const tr = document.createElement('tr'), recorded = recordedAfter(row.window, row.shape);
    const cells = [`${row.window} s`, SHAPE_TEXT[row.shape] ?? row.shape, row.position === null ? '–' : `${Math.round(row.position * 100)}%`,
      row.efficiency === null ? '–' : `${Math.round(row.efficiency * 100)}%`,
      recorded ? `${(recorded.up * 100).toFixed(1)}% up · ${recorded.bp >= 0 ? '+' : '−'}${Math.abs(recorded.bp).toFixed(2)} bp` : '–'];
    tr.append(...cells.map((value, i) => {
      const td = document.createElement('td');
      td.textContent = value;
      if (i === 1 && row.direction) td.dataset.direction = row.direction;
      if (i === 4) { td.className = 'recorded'; if (recorded) td.title = `On the recording, after a ${SHAPE_TEXT[row.shape]} over ${row.window} s, price was higher ${row.window} s later ${(recorded.up * 100).toFixed(1)}% of the time (about ${recorded.independent} independent 30 second stretches), average ${recorded.bp.toFixed(2)} bp.`; }
      return td;
    }));
    return tr;
  }));
}

/* ------------------------------------------------------------- paper bots -- */

const botOptions = () => { const { hasStop, maxTrades, forever, ...options } = autoOptions(); return options; };
let sessionBotTrades = [], displayedRecords;

// Save only explicit stops and filter identities. Never restore a market
// reading, pending entry, open position, Auto mode or page permission.
function saveBots(customChanged = false) {
  if (disposed) return;
  const snipers = bots.list().filter(bot => bot.sniper).map(({ sniper, name }) => ({ id: sniper.id, step: sniper.step, name }));
  const state = { version: 1, off: [...pausedBots], snipers, ...(reversals ? { reversalOff: !reversals.running } : {}) };
  const changes = { [paperBotKey]: state };
  if (customChanged) changes[STORAGE] = settings;
  void writeLocal(changes).catch(() => {
    if (disposed) return;
    botsNote = 'Could not save paper bots. Changes may be lost on reload.';
    $('sniper-note').textContent = botsNote;
    drawBots();
  });
  drawBots();
}

function startBots() {
  const args = { call: view?.call ?? null, nowMs: Date.now() };
  const failed = bots.list().filter(bot => !pausedBots.has(bot.id)).map(bot => bots.start(bot.id, args)).filter(r => !r.ok);
  botsNote = failed.length ? `${failed.length} did not start. ${failed[0].errors.join(' ')}` : '';
}

function startAddedBot(id, name, custom = false) {
  pausedBots.delete(id);
  const result = bots.start(id, { call: view?.call ?? null, nowMs: Date.now() });
  botsNote = result.ok ? `${name} is On and waiting for a new signal.` : `${name} did not start. ${result.errors.join(' ')}`;
  saveBots(custom);
  return botsNote;
}

/** Always rebuild a Sniper from control A and this window's symbol. */
function registerSniper(id, step, name) {
  const control = SCALP_BOT_SUITE.bots.find(bot => bot.id === 'suite-1');
  return bots.add({ id: sniperId(id, step), name, options: control.options, payout: control.payout, origin: 'sniper',
    sniper: { step, id, asset: SYMBOL }, note: id === 'v2'
      ? 'Paper A with BTC trend, daily breadth and local signal checks.'
      : 'Paper bot A with a long-only spot filter.' });
}

function addSniperBot(row, step, label) {
  const id = sniperId(row.id, step), name = `Sniper ${row.id} · ${label} · ${row.name}`;
  const running = bots.runningState(id);
  if (running) {
    showTab('bots');
    const tr = $('bots-table').querySelector(`[data-bot-id="${id}"]`);
    tr.scrollIntoView({ block: 'center' });
    tr.focus({ preventScroll: true });
    return `${name} is On in Paper bots.`;
  }
  if (running === null) {
    const result = registerSniper(row.id, step, name);
    if (!result.ok) return result.errors.join(' ');
  }
  return startAddedBot(id, name);
}

function loadBots(saved) {
  if (!SYMBOL_OK || VIEW_ONLY) return;
  for (const bot of SCALP_BOT_SUITE.bots) bots.add({ id: bot.id, name: bot.name, options: bot.options, payout: bot.payout, origin: 'suite', note: bot.why });
  // Perps leverage is capped per coin, so a custom bot takes this coin's cap when it loads.
  for (const { id, name, options, timing, payout } of settings.bots) {
    bots.add({ id, name, options, timing, payout: { ...payout, maxLeverage: PERPS_MARKET?.max ?? null }, origin: 'custom' });
  }
  if (saved?.version === 1) {
    if (sniper && Array.isArray(saved.snipers)) {
      for (const rule of saved.snipers) {
        if (rule && ['number', 'string'].includes(typeof rule.id) && Number.isInteger(rule.step)) {
          registerSniper(rule.id, rule.step, rule.name);
        }
      }
    }
    if (Array.isArray(saved.off)) {
      for (const id of saved.off) if (bots.runningState(id) !== null) pausedBots.add(id);
    }
  }
  // Respect existing Stop all choices before starting new parallel comparisons.
  reversals?.run(saved?.version === 1 && typeof saved.reversalOff === 'boolean'
    ? !saved.reversalOff : pausedBots.size < bots.size);
  startBots();
}

/** A bot's settings in plain words, one [label, value] per line, for its expanded row. */
function botSettingRows(bot) {
  const suite = SCALP_BOT_SUITE.bots.find(row => row.id === bot.id), o = bot.options, p = bot.payout, t = bot.timing;
  const rules = [o.closeOnReversal && 'the first reversal against the trade', o.closeOnOpposite && 'the next strong opposite call',
    o.closeOnSecondOpposite && 'the second strong opposite call', o.closeOnTake && `in profit after fees with the ${o.takeSlopeS} s slope no longer going its way`].filter(Boolean);
  const swing = !o.swing ? 'off' : o.swingNeed === 'very' ? 'on, only into a Very strong call' : o.swingSlope ? `on, only with the ${o.swingSlopeS} s slope pointing the new way` : 'on';
  const liq = liquidationBps(p);
  const rows = [
    ['Enters on', o.entryNeed === 'turn' ? 'a strong call that is also a Turn' : o.entryNeed === 'very' ? 'a strong call that is also Very strong' : 'any strong call'],
    ['Closes at', rules.length ? rules.join('; or ') : 'nothing (it would never close)'],
    ['After the hold', o.afterHold === 'fresh' ? 'a new signal only' : 'the call showing'],
    ['Cooldown', `${o.cooldownS} s after a close`],
    ['Swing', swing],
    ['Payout', `${p.model === 'perps' ? `Perps, ${p.feeBps} bp fee each way` : '1000x payout'} at ${p.leverage.toLocaleString('en-US')}×${Number.isFinite(liq) ? `, liquidated ${liq.toFixed(1)} bp against the trade` : ''}`],
    ['Paper timing', `opens ${t.openS} s after the call, no close for ${t.holdS} s, the close lands ${t.closeMinS === t.closeMaxS ? t.closeMinS : `${t.closeMinS} to ${t.closeMaxS}`} s after it is pressed`],
    ['Take profit, stop loss', 'none: a bot closes only by its rules or by liquidation'],
  ];
  if (suite) {
    rows.push(['Why it is here', suite.why]);
    rows.push(['Backtest', suite.backtest.map(b => `${b.set}: ${signed(b.meanNetPct, 2)}% ± ${b.seNetPct.toFixed(2)} a trade, ${b.trades} trades, ${Math.round(b.winRate * 100)}% won`).join('; ')]);
  } else rows.push(['Origin', bot.sniper ? bot.note : 'added from the Auto settings']);
  const tally = bot.tally;
  rows.push(['In this window', tally.trades ? `${tally.trades} trades, ${tally.ahead} ahead, ${signed(tally.meanNetPct, 2)}% a trade, ${signed(tally.netPct, 1)}% in total` : 'no trade closed yet']);
  return rows;
}

function botTitle(bot) {
  const suite = SCALP_BOT_SUITE.bots.find(row => row.id === bot.id), o = bot.options;
  const rules = [o.closeOnReversal && 'reversal', o.closeOnOpposite && 'opposite', o.closeOnSecondOpposite && 'second opposite', o.closeOnTake && `take (${o.takeSlopeS} s slope)`].filter(Boolean).join(' + ');
  const settingsText = `Enter on ${o.entryNeed ?? 'strong'}; close on ${rules || 'nothing'}; ${o.afterHold === 'fresh' ? 'a new signal' : 'the call showing'} after the hold; cooldown ${o.cooldownS} s; swing ${o.swing ? (o.swingNeed === 'very' ? 'if Very strong' : o.swingSlope ? `with the ${o.swingSlopeS} s slope` : 'on') : 'off'}; ${bot.payout.model === 'perps' ? 'Perps' : '1000x payout'} at ${bot.payout.leverage}×.`;
  const backtest = suite ? ` Backtest, mean % per trade ± error (trades): ${suite.backtest.map(b => `${b.set} ${b.meanNetPct >= 0 ? '+' : ''}${b.meanNetPct.toFixed(2)} ± ${b.seNetPct.toFixed(2)} (${b.trades})`).join('; ')}. ${suite.why}. Not a proven winner: none of the 936 strategies won the backtest.` : bot.sniper ? ' ' + bot.note : ' Added from the Auto settings.';
  return `${bot.name}. ${settingsText}${backtest}${bot.error ? ` ${bot.error}` : ''}`;
}

/*
 * Short only or long only? The window cannot run the backtest itself: it asks the soltui native host to run
 * extension/tools/scalp-sides.mjs (the soltui command scalp.sides) through the registry's soltuiCall, and shows the
 * report. About four minutes; one run at a time.
 */
let sidesRunning = false;
const SIDES_SET_LABEL = { base_first_60pct: 'Base, first 60%', base_after_60pct: 'Base, last 40%', 'ticks-live.jsonl.gz': 'Live 1', 'ticks-live-20261128.jsonl.gz': 'Live 2' };
const sidesPct = v => (Number.isFinite(v) ? `${v >= 0 ? '+' : ''}${v.toFixed(1)}%` : '—');
const sidesSign = v => (Number.isFinite(v) ? (v > 0 ? 'up' : v < 0 ? 'down' : '') : '');
function setSidesNote(text, state = '') {
  const note = $('sides-note');
  note.dataset.state = state;
  if (note.textContent !== text) note.textContent = text;
}
/** The soltui envelope inside the service worker's reply, or a failure in the same shape. */
function sidesEnvelope(reply) {
  if (reply?.result && typeof reply.result === 'object' && 'ok' in reply.result) return reply.result;
  return { ok: false, error: { message: reply?.error?.message ?? reply?.error ?? 'no reply from the extension' } };
}
function drawSides(envelope, tookMs) {
  const table = $('sides-table'), body = table.tBodies[0];
  if (!envelope.ok) {
    const why = envelope.error?.message ?? 'failed';
    const host = /not connected|native host|Specified native messaging host|disconnected|not found/i.test(why) ? ' SolTUI\'s native host is not reachable from Chrome: check `soltui call scalp.sides` in a terminal.' : '';
    setSidesNote(`Could not run the side backtest: ${why}.${host}`, 'error');
    return;
  }
  const report = envelope.result ?? {}, sets = Array.isArray(report.sets) ? report.sets : [];
  const verdict = report.verdict === 'short' ? 'short-only did better on every recording'
    : report.verdict === 'long' ? 'long-only did better on every recording' : 'neither side did better on every recording';
  setSidesNote(`${report.strategies ?? '?'} strategies, ${Math.round(tookMs / 1000)} s: ${verdict}${report.anyShortOnlyPositive ? '' : '; no short-only strategy was positive with 95% confidence'}. Each recording's drift is the side it favours.`);
  body.replaceChildren(...sets.map(s => {
    const row = document.createElement('tr');
    const cells = [
      [SIDES_SET_LABEL[s.set] ?? s.set, ''],
      [Number.isFinite(s.driftBp) ? `${s.driftBp >= 0 ? '+' : ''}${s.driftBp.toFixed(0)} bp` : '—', sidesSign(s.driftBp)],
      [`${s.shortBeatsLong} of ${s.compared}`, ''],
      [sidesPct(s.medianShortOnly), sidesSign(s.medianShortOnly)],
      [sidesPct(s.medianLongOnly), sidesSign(s.medianLongOnly)],
      [`${sidesPct(s.bestShortOnly?.meanNetPct)} · ${s.positiveShortOnly} sure`, sidesSign(s.bestShortOnly?.meanNetPct)],
    ];
    for (const [text, sign] of cells) { const cell = document.createElement('td'); cell.textContent = text; if (sign) cell.dataset.sign = sign; row.append(cell); }
    row.title = s.bestShortOnly ? `Best short-only: ${s.bestShortOnly.strategy}, ${sidesPct(s.bestShortOnly.meanNetPct)} ± ${s.bestShortOnly.seNetPct?.toFixed(1)} over ${s.bestShortOnly.trades} trades. Best long-only: ${s.bestLongOnly?.strategy ?? '—'}, ${sidesPct(s.bestLongOnly?.meanNetPct)}.` : '';
    return row;
  }));
  table.hidden = sets.length === 0;
}
async function runSides(event) {
  if (!event.isTrusted || sidesRunning) return;
  sidesRunning = true;
  $('sides-run').disabled = true;
  const started = Date.now();
  setSidesNote('Running on this Mac through SolTUI: the export, then 936 strategies three ways. About 4 minutes…');
  let reply;
  try { reply = await chrome.runtime.sendMessage({ type: 'soltuiCall', command: 'scalp.sides', params: {} }); }
  catch (error) { reply = { ok: false, error: String(error?.message ?? error) }; }
  sidesRunning = false;
  $('sides-run').disabled = false;
  note('sides-run', { ok: sidesEnvelope(reply).ok, tookS: Math.round((Date.now() - started) / 1000) });
  drawSides(sidesEnvelope(reply), Date.now() - started);
}

const renderBots = paperBotView({
  symbol: SYMBOL, page: PAGE_NAME, settings: botSettingRows, title: botTitle,
  toggle: toggleBot, copy: copyBotToAuto, remove: removeBot,
  download: rows => downloadTrades(rows, 'paper-bots'),
  reason: code => Object.hasOwn(REASON_LABEL, code) ? REASON_LABEL[code] : 'Unknown',
});

function drawBots() {
  if (!showPaper) return;
  const list = bots.list();
  const records = $('bots-scope').value === 'session' ? sessionBotTrades : trades;
  const key = JSON.stringify(list.map(bot => [bot.id, bot.running, bot.activity, bot.tally.trades, bot.error])) + botsNote + tradesNote;
  if (key === botsKey && displayedRecords === records) return;
  // Scan refresh remains independent of the selected tab.
  sniper?.sync();
  $('bots-count').textContent = `${bots.running} of ${bots.size} running`;
  $('bots-link-count').textContent = `${bots.running}/${bots.size} On`;
  $('bots-note').textContent = botsNote;
  $('bots-warning').textContent = tradesNote;
  for (const bot of list) bot.displayName = SCALP_BOT_SUITE.bots.find(row => row.id === bot.id)?.name ?? bot.name;
  renderBots(list, records);
  botsKey = key;
  displayedRecords = records;
}

/**
 * Copy a bot's settings into the Auto box (the owner, 2026-11-30), so it can be run as Auto, in Paper or live. Only while
 * Auto is off: the box is locked while it runs. Auto's own take profit and stop loss are left as they are and said so.
 */
function copyBotToAuto(id) {
  const bot = bots.list().find(row => row.id === id);
  if (!bot || bot.sniper) return;
  const short = bot.name.split(' · ')[0];
  if (auto.mode !== 'off') { botsNote = `Switch Auto off before copying ${short} into it: its settings are locked while it runs.`; botsKey = ''; drawBots(); return; }
  const o = bot.options, p = bot.payout, t = bot.timing;
  const pick = (name, value) => { const input = document.querySelector(`input[name="${name}"][value="${value}"]`); if (input) input.checked = true; };
  const choose = (sel, value) => { if ([...$(sel).options].some(option => option.value === String(value))) $(sel).value = String(value); };
  pick('auto-entry', ['turn', 'very'].includes(o.entryNeed) ? o.entryNeed : 'strong');
  setRule('reversal', o.closeOnReversal === true); setRule('opposite', o.closeOnOpposite === true);
  setRule('second', o.closeOnSecondOpposite === true); setRule('take', o.closeOnTake === true);
  choose('auto-take-slope', o.takeSlopeS ?? TAKE_SLOPE_DEFAULT_S);
  pick('auto-afterhold', o.afterHold === 'fresh' ? 'fresh' : 'showing');
  $('auto-cooldown').value = String(o.cooldownS);
  setRule('swing', o.swing === true); setRule('swing-very', o.swingNeed === 'very'); setRule('swing-slope', o.swingSlope === true);
  choose('auto-swing-slope-s', o.swingSlopeS ?? TAKE_SLOPE_DEFAULT_S);
  pick('paper-payout', p.model === 'perps' ? 'perps' : '1000x');
  $('paper-leverage').value = String(p.leverage);
  if (p.model === 'perps') { $('paper-fee').value = String(p.feeBps); $('paper-buffer').value = String(p.bufferBps); }
  for (const [key, inputId] of Object.entries(PAPER_INPUTS)) $(inputId).value = String(t[key]);
  saveSettings(); drawAuto(); drawAutoWatch();
  const tp = $('auto-tp').value.trim(), sl = $('auto-sl').value.trim();
  const levels = tp || sl ? `take profit ${tp || 'none'}, stop loss ${sl || 'none'}` : 'none set';
  botsNote = `Copied ${short} into Auto: entry, closing rules, after the hold, cooldown, swing, paper payout (${p.leverage.toLocaleString('en-US')}×) and paper timing. Auto's own levels were left as they were (${levels}); ${short} has none, so clear them to run exactly as it does. Live Auto opens at the Manual live trade box's leverage, not the paper payout's.`;
  note('bot-to-auto', { bot: bot.name });
  botsKey = ''; drawBots();
}

function toggleBot(id) {
  const running = bots.runningState(id);
  if (running === null) return;
  botsNote = '';
  $('sniper-note').textContent = '';
  if (running) {
    bots.stop(id, Date.now());
    pausedBots.add(id);
  } else {
    pausedBots.delete(id);
    const result = bots.start(id, { call: view?.call ?? null, nowMs: Date.now() });
    if (!result.ok) botsNote = result.errors.join(' ');
  }
  saveBots();
}

function removeBot(id) {
  if (!bots.remove(id, Date.now())) return;
  pausedBots.delete(id);
  botsNote = '';
  $('sniper-note').textContent = '';
  const custom = id.startsWith('custom-');
  if (custom) settings = { ...settings, bots: settings.bots.filter(bot => bot.id !== id) };
  saveBots(custom);
}

function addBotFromAuto() {
  if (settings.bots.length >= MAX_CUSTOM_BOTS) { botsNote = `At most ${MAX_CUSTOM_BOTS} custom bots: remove one first.`; botsKey = ''; drawBots(); return; }
  const options = botOptions(), timing = paperTiming(), payout = paperPayout();
  // A bot carries no take profit or stop loss (it has no live version), so only a closing rule is its way out.
  const noRule = !(options.closeOnReversal || options.closeOnOpposite || options.closeOnSecondOpposite);
  const errors = [...optionErrors('paper', { ...options, forever: true }).filter(error => !/needs a way out|not a way out on its own/.test(error)),
    ...(noRule ? ['A paper bot carries no take profit or stop loss, so it needs a closing rule On (Auto’s levels are for the Auto box).'] : []),
    ...paperTimingErrors(timing), ...tradeablePayoutErrors(payout)];
  if (errors.length) { botsNote = `Not added: ${errors.join(' ')}`; botsKey = ''; drawBots(); return; }
  const id = `custom-${Date.now()}`, rules = [options.closeOnReversal && 'reversal', options.closeOnOpposite && 'opposite', options.closeOnSecondOpposite && 'second', options.closeOnTake && `take${options.takeSlopeS}`].filter(Boolean).join('+');
  let number = 1;
  while (settings.bots.some(bot => bot.name?.startsWith?.(`Custom ${number} ·`))) number++;
  const name = `Custom ${number} · enter ${options.entryNeed} · ${rules} · ${options.afterHold} · cd${options.cooldownS} · ${payout.leverage}x`;
  const result = bots.add({ id, name, options, timing, payout, origin: 'custom' });
  if (!result.ok) { botsNote = result.errors.join(' '); botsKey = ''; drawBots(); return; }
  settings = { ...settings, bots: [...settings.bots, { id, name, options, timing, payout: storedPayout(payout) }] };
  startAddedBot(id, name, true);
}

/* -------------------------------------------------------------- fill delay -- */

/** How long live presses took to land, beside Paper timing, with the paper open delay they imply. */
function drawFillDelay() {
  const sum = fillSummary(settings.fills), current = Number($('paper-open').value), locked = $('paper-open').disabled;
  const key = JSON.stringify([sum, current, locked]);
  if (key === fillKey) return;
  fillKey = key;
  $('fill-delay-text').textContent = !sum
    ? 'Live fill delay: not measured yet. Each live or hand press is timed from the press to the block it lands in.'
    : `Your live presses landed ${sum.medianBlockS.toFixed(1)} s after the press (median of ${sum.n}; ${sum.minBlockS.toFixed(1)} to ${sum.maxBlockS.toFixed(1)} s)`
      + `${sum.medianFirstS === null ? '' : `; the fill price was first published ${sum.medianFirstS.toFixed(1)} s after`}. Paper opens ${Number.isFinite(current) ? current : '–'} s after a call.`;
  const use = $('fill-delay-use');
  use.hidden = !sum;
  use.disabled = !sum || locked || sum.openDelayS === current;
  use.textContent = sum ? `Use ${sum.openDelayS} s as the paper open delay` : 'Use as the paper open delay';
}

/* ------------------------------------------------------------ paper blitz -- */

const BLITZ_KEYS = Object.freeze(['timerS', 'what', 'entryNeed', 'busyPct', 'leverage']);
/** A saved Blitz setting, or the default for any part that is missing or unusable. */
function cleanBlitz(saved) {
  const o = { ...BLITZ_DEFAULTS, ...Object.fromEntries(BLITZ_KEYS.filter(k => saved && typeof saved === 'object' && k in saved).map(k => [k, saved[k]])) };
  return blitzErrors(o).length ? { ...BLITZ_DEFAULTS } : Object.fromEntries(BLITZ_KEYS.map(k => [k, o[k]]));
}
const checkedValue = name => document.querySelector(`input[name="${name}"]:checked`)?.value;
/** Paper Blitz as set in its box; the fill lands after the Paper timing's open delay. */
const blitzOptions = () => ({ timerS: Number($('blitz-timer').value), leverage: Number($('blitz-leverage').value), what: checkedValue('blitz-what') ?? 'call',
  entryNeed: checkedValue('blitz-entry') ?? 'strong', busyPct: Number(checkedValue('blitz-busy') ?? 99), openDelayS: Math.round(paperTiming().openS) });
function blitzSaved() {
  const { openDelayS, ...kept } = blitzOptions();
  return blitzErrors({ ...kept, openDelayS: 0 }).length ? settings.blitz : kept;
}

/** One leg of a finished Blitz, as a row of the trades table. */
function blitzTrade(done, leg) {
  const way = leg.side === 'long' ? 1 : -1;
  return { paper: true, side: leg.side, callMs: done.pressMs, openMs: done.openMs, atMs: leg.closeMs, heldMs: leg.closeMs - done.openMs, tookMs: leg.closeMs - done.pressMs,
    entry: done.entry, exit: leg.exit, bp: way * Math.log(leg.exit / done.entry) * 1e4, bestBp: leg.bestBp, worstBp: leg.worstBp,
    payout: '1000x', leverage: done.leverage, liqBps: bustFraction(done.leverage) * 1e4, netPct: leg.netPct, liquidated: leg.liquidated,
    reason: leg.liquidated ? 'liquidated' : `Blitz timer (${done.timerS} s)`, callTier: done.callTier, callNet: done.callNet,
    timing: { openS: Math.round((done.openMs - done.pressMs) / 1000) }, bot: `Blitz ${done.timerS} s ${done.what === 'pair' ? 'pair' : 'call'}` };
}

function drawBlitz() {
  const now = Date.now(), t = blitz.tally;
  const tallyText = t.trades
    ? `${t.trades} Blitz${t.trades === 1 ? '' : 'es'}, ${t.ahead} ahead; mean ${signed(t.meanNetPct, 2)}%, total ${signed(t.netPct, 1)}% of one position's collateral; ${t.liquidated} leg${t.liquidated === 1 ? '' : 's'} liquidated.`
    : 'No Paper Blitz finished yet.';
  const key = [blitz.running, blitz.status(now), tallyText, blitzNote].join('|');
  if (key === blitzKey) return;
  blitzKey = key;
  $('blitz-state').textContent = blitz.running ? 'running' : 'off';
  $('blitz-status').textContent = blitzNote || blitz.status(now);
  $('blitz-tally').textContent = tallyText;
  for (const el of document.querySelectorAll('#paper-blitz select, #paper-blitz input')) el.disabled = blitz.running;
  $('blitz-start').disabled = blitz.running; $('blitz-stop').disabled = !blitz.running;
  const pair = checkedValue('blitz-what') === 'pair';
  document.querySelector('[aria-label="Blitz call"]').hidden = pair;
  document.querySelector('[aria-label="Blitz busy"]').hidden = !pair;
}

function startBlitz() {
  const typed = paperTiming(), timing = paperTimingErrors(typed);
  if (timing.length) { blitzNote = `Not started: ${timing.join(' ')}`; blitzKey = ''; drawBlitz(); return; }
  const result = blitz.start(blitzOptions(), { call: view?.call ?? null, context: callContext(Date.now()) });
  blitzNote = result.ok ? '' : `Not started: ${result.errors.join(' ')}`;
  if (result.ok) note('blitz-started', blitzOptions());
  blitzKey = ''; drawBlitz();
}

/* ------------------------------------------------------------- move timer -- */

/** A short tone when the move window opens. Muted, or no audio device: the line still shows it. */
function chime() {
  if (settings.muted) return;
  try {
    audio ??= new AudioContext();
    const tone = audio.createOscillator(), gain = audio.createGain();
    tone.frequency.value = 660; gain.gain.value = 0.1; tone.connect(gain).connect(audio.destination);
    tone.start(); tone.stop(audio.currentTime + 0.2);
  } catch { /* no audio device */ }
}

/** Change the timeframe: the call, its session score and the move timer all take the new length at once. */
function setTimeframe(next) {
  if (!TIMEFRAMES.includes(next) || (auto.mode !== 'off' && next !== timeframe)) return false;
  timeframe = next;
  for (const { horizon, row, history } of ribbons) {
    if (horizon === 10 || horizon === 20) {
      row.hidden = horizon !== timeframe;
      history.reset();
    }
  }
  $('timeframe').value = String(next);
  // The session score judged calls at the old length: it starts again, as it does when the inverse-vote choice changes.
  book = new ScoreBook(600, next);
  mover.setTimeframe(next);
  // The read-out stays until the next closed bar makes the call for the new timeframe, under a second away.
  barsVersion++;
  return true;
}

function drawMove() {
  const snap = mover.snapshot(Date.now()), box = $('move'), line = $('move-text');
  box.dataset.phase = snap.phase;
  const secs = ms => `${Math.ceil(ms / 1000)} s`, last = snap.last, tally = snap.tally;
  let text;
  if (snap.phase === 'counting') {
    const t = snap.trigger;
    text = `${t.dir === 'up' ? '▲' : '▼'} Big move: ${signed(t.bp, 1)} bp in ${snap.timeframe} s (${Math.abs(t.z).toFixed(1)}× usual). Expect movement in ${secs(snap.remainingMs)}; direction unknown.`;
  } else if (snap.phase === 'open') {
    text = `MOVE WINDOW NOW · ${secs(snap.remainingMs)} left. Expect movement; direction unknown.`;
  } else {
    text = `Big move timer: waiting for a ${snap.threshold}× move over ${snap.timeframe} s.`;
    if (last?.abandoned) text += ` Last window dropped (${last.abandoned}).`;
    else if (last) text += ` Last window: moved ${last.movedBp.toFixed(1)} bp, a typical ${snap.timeframe} s is ${last.typicalBp.toFixed(1)} bp.`;
    if (tally.n) text += ` More than typical in ${tally.bigger} of ${tally.n}; chance alone gives about half.`;
  }
  // One line in the header: the whole of it is in the hover text.
  if (line.textContent !== text) { line.textContent = text; line.title = text; }
}

/* ------------------------------------------------------------------- loop -- */

function onClosed(count) {
  const bars = seconds.bars;
  for (let k = count; k >= 1; k--) {
    const prefix = k === 1 ? bars : bars.slice(0, bars.length - k + 1);
    const bar = prefix.at(-1), readings = experiments.observe(prefix);
    if (bar.time % PROMOTION.everyS === 0) tune(bar.time);
    const tiles = readSlots(assignments, readings, prefix.length), slopes = readSlopes(prefix);
    // Both aggregates are made every second from the same tiles, so the inverse-vote experiment never stops; one of them is the call.
    const sitout = weightedCall(tiles, experiments, { measured: measuredFor({ rule: switchRule }) });
    const inverse = weightedCall(tiles, experiments, { inverse: true, measured: measuredFor({ rule: switchRule, inverse: true }) });
    // The two aggregates are always the 30 second ones (their recorded figures exist for 30 only); the call follows the timeframe.
    const call = timeframe !== HORIZON_S ? weightedCall(tiles, experiments, { inverse: inverseVotes, horizon: timeframe, measured: null }) : inverseVotes ? inverse : sitout;
    tally.observe(bar, { sitout, inverse });
    book.observe(bar, call);
    for (const { horizon, row, history } of ribbons) {
      if (row.hidden) continue;
      const prediction = horizon === timeframe ? call : horizon === HORIZON_S ? (inverseVotes ? inverse : sitout)
        : weightedCall(tiles, experiments, { inverse: inverseVotes, horizon, measured: null });
      history.observe(bar, prediction);
    }
    slopeHistory.observe(slopes);
    slopeScore.observe(bar, slopes);
    const shapes = readShapes(prefix), now = Date.now();
    const verdict = veryStrong({ call, slopes, shapes, crowd, timeframe, nowMs: now });
    // Scored from the call and from the entry, the paper open delay later: a trade lives on the second clock.
    const delayS = Number.isInteger(paperTiming().openS) ? paperTiming().openS : PAPER_TIMING.openS;
    veryScore.observe(bar, verdict.direction, timeframe, delayS);
    // Turn: the slope over the 30 seconds that ended 10 seconds ago, against the call, is one of its reasons.
    const priorSlopeVote = prefix.length >= 40 ? vote(slopeBps(prefix.slice(0, prefix.length - 10), 30)) : null;
    const turning = turnRead({ call, slopes, shapes, priorSlopeVote });
    turnScore.observe(bar, turning.direction, timeframe, delayS);
    // Only the newest bar is acted on; an older one that closed in the same batch is still counted against an open trade.
    if (k > 1 && auto.mode !== 'off') auto.noteCall({ call, nowMs: now });
    if (k > 1 && bots.running) bots.noteCall({ call, nowMs: now });
    if (k === 1) { view = { tiles, call, slopes, shapes, sigma: realizedVolBps(bars, 30) }; very = verdict; turn = turning; }
  }
  barsVersion++;
  // Each has its own guard: a fault in either must not touch the read-outs or the guard.
  try { if (mover.onBars(bars, Date.now()) === 'triggered') note('big-move', { ...mover.snapshot(Date.now()).trigger }); }
  catch (error) { mover.reset(); note('move-timer-error', { error: String(error?.message ?? error).slice(0, 80) }); }
  try { autoStep(); }
  catch (error) { if (auto.mode !== 'off') stopAuto(`of an internal error (${String(error?.message ?? error).slice(0, 80)})`); }
  // The paper bots read the same call, independently of Auto and of each other.
  try { if (bots.running && view?.call) { const now = Date.now(); bots.onCall({ scans: sniper?.scans, call: view.call, nowMs: now, price: currentPrice(), slopes: view.slopes, context: { ...callContext(now), timeframeS: timeframe } }); } }
  catch (error) { bots.stopAll(Date.now(), 'internal error'); botsNote = `The bots stopped after an internal error (${String(error?.message ?? error).slice(0, 80)}).`; }
  // Paper Blitz learns the session's volatility from every bar, running or not, and reads the call when it runs.
  try { const now = Date.now(); blitz.onBar({ call: view?.call ?? null, context: blitz.running ? callContext(now) : null, vol: rv60(bars), nowMs: now }); }
  catch (error) { blitz.stop('of an internal error'); blitzNote = `Paper Blitz stopped after an internal error (${String(error?.message ?? error).slice(0, 80)}).`; }
  if (Date.now() - experimentsSavedMs >= 60_000) void saveExperiments();
}

function onUpdate(snapshot) {
  if (!windowActive()) return;
  latest = snapshot;
  const quote = snapshot.quote;
  if (snapshot.streamStatus !== 'live') reversals?.reset();
  if (quote && quote.exchangeMs > lastQuoteMs) {
    lastQuoteMs = quote.exchangeMs;
    tape.push(quote.exchangeMs, quote.price);
    // The guard comes first: a fault in the read-outs must never cost a trigger.
    handleGuard(guard.onQuote(quote, Date.now()));
    handleGuard(autoGuard.onQuote(quote, Date.now()), autoGuard);
    reversals?.update(quote, snapshot.streamStatus === 'live', Date.now());
    // Paper plays Auto's levels on every quote too, as the live watch does, not only on the 250 ms clock.
    try { paperTick(Date.now()); }
    catch (error) { if (auto.mode !== 'off') stopAuto(`of an internal error (${String(error?.message ?? error).slice(0, 80)})`); }
    try {
      const closed = seconds.push(quote);
      if (closed === -1) { resetCalls(); slopeHistory.reset(); slopeScore.reset(); experiments.reset(); tally.reset(); mover.reset(); veryScore.reset(); turnScore.reset(); view = null; very = null; turn = null; barsVersion++; }
      else if (closed > 0) onClosed(closed);
      readoutError = '';
    } catch (error) {
      seconds.reset(); resetCalls(); slopeHistory.reset(); slopeScore.reset(); experiments.reset(); tally.reset(); veryScore.reset(); turnScore.reset(); view = null; very = null; turn = null; barsVersion++;
      readoutError = `The read-out failed and restarted (${String(error?.message ?? error).slice(0, 80)}). The guard is unaffected.`;
    }
    if (forecast) {
      const bar = seconds.bars.at(-1);
      const ready = snapshot.streamStatus === 'live' && quoteFresh(quote, Date.now()) &&
        bar?.time === Math.floor(quote.exchangeMs / 1000) - 1;
      forecast.update(ready ? bar : null);
    }
    // Quotes keep arriving in a hidden window where timers are throttled; use them as the clock too.
    tick();
  }
  swings?.observe(snapshot, Date.now());
  profit?.observe(snapshot, Date.now());
  queueDraw();
}

/** (Re)start the public feed. A terminal feed is replaced, never left dead under an armed guard. */
async function startFeed() {
  if (!windowActive()) return;
  swings?.reset();
  profit?.reset();
  reversals?.reset();
  lastFeedStartMs = Date.now();
  feed?.stop();
  feed = new JupiterFeed({ symbol: SYMBOL, intervalSec: 60, onUpdate });
  try { await feed.start(); } catch { $('feed').textContent = 'Jupiter data unavailable'; $('feed').dataset.state = 'error'; }
}

/** Guard timeouts, the positions poll, the feed watchdog and the repeated unprotected alarm. */
function tick() {
  if (!windowActive()) return;
  const now = Date.now(), snap = guard.snapshot(), autoSnap = autoGuard.snapshot();
  try { beatLiveWatch(now); } catch { /* the heartbeat must never cost a guard step */ }
  for (const g of guards()) {
    if (g.onTimeout(now)) { void record(g.snapshot()); alertOwner(`${SYMBOL} guard could not close${g === autoGuard ? ' (auto trade)' : ''}`, 'The Close button stayed unavailable. The position may still be open.'); }
  }
  // The move timer runs on the clock, not on bars: a countdown ends on time even if a bar is late.
  try { if (mover.step({ nowMs: now, price: currentPrice() }) === 'open') chime(); } catch { mover.reset(); }
  // A paper entry or close lands on time even when no bar closes at that moment.
  void pollCrowd(now);
  try { for (const { bot, result } of bots.paperStep({ nowMs: now, price: currentPrice() })) void addTrade({ ...result, bot: bot.name, botId: bot.id }); }
  catch (error) { bots.stopAll(now, 'internal error'); botsNote = `The bots stopped after an internal error (${String(error?.message ?? error).slice(0, 80)}).`; }
  try { const done = blitz.paperStep({ nowMs: now, price: currentPrice() }); if (done) for (const leg of done.legs) void addTrade(blitzTrade(done, leg)); }
  catch (error) { blitz.stop('of an internal error'); blitzNote = `Paper Blitz stopped after an internal error (${String(error?.message ?? error).slice(0, 80)}).`; }
  try { paperTick(now); }
  catch (error) { if (auto.mode !== 'off') stopAuto(`of an internal error (${String(error?.message ?? error).slice(0, 80)})`); }
  // Auto goes on only while its trade is in order: a close that failed or cannot be confirmed ends it.
  if (auto.mode === 'live' && autoKey && ['failed', 'unconfirmed'].includes(autoSnap.state)) stopAuto(`its close ${autoSnap.state === 'failed' ? 'could not be pressed' : 'was not confirmed'}`);
  if (now - lastPollMs >= (snap.state === 'idle' && autoSnap.state === 'idle' && !entry.pending ? 1000 : 400)) void pollPositions();
  if (feed && FEED_RESTART.has(latest?.error) && now - lastFeedStartMs >= 15_000) void startFeed();
  // On Perps an armed level also loses its meaning when the oracle drifts too far from the page's mark price.
  const drift = PERPS_BETA && snap.state === 'armed' ? basisBps(positions.find(row => positionKey(row) === snap.position?.key)) : null;
  const drifted = drift !== null && Math.abs(drift) > MAX_BASIS_BPS;
  const pageRead = pageState?.ok && pageState.recognized;
  const unprotected = (snap.state === 'armed' && (currentPrice() === null || drifted || (snap.mode === 'close' && !pageRead)))
    || (autoSnap.state === 'armed' && (currentPrice() === null || !pageRead));
  if (!unprotected) unprotectedAlertMs = 0;
  else if (unprotectedAlertMs === 0) unprotectedAlertMs = now + 4000; // ride out a one-quote hiccup before sounding
  else if (now >= unprotectedAlertMs) {
    unprotectedAlertMs = now + 30_000;
    alertOwner(`${SYMBOL} guard is NOT protecting`, currentPrice() === null ? 'No fresh price is arriving. The levels are not being watched.'
      : drifted ? `The oracle price is ${signed(drift, 0)} bp from the page’s mark price (limit ${MAX_BASIS_BPS} bp). The levels would act at the wrong price.`
      : `The Jupiter page cannot be read (${reasonText(pageState?.reason)}). A level could not be acted on.`);
  }
}

function draw() {
  drawQueued = false;
  if (disposed) return;
  const quote = latest?.quote, live = Boolean(quote && latest.streamStatus === 'live' && quoteFresh(quote, Date.now()));
  $('coin').disabled = anyLive() || entry.pending || opening;
  $('price').textContent = quote ? `$${priceText(quote.price)}` : '—';
  forecast?.draw(live, Date.now());
  reversals?.draw(Date.now());
  swings?.draw(Date.now());
  if (activeTab === 'sniper') profit?.draw(Date.now());
  const state = live ? 'live' : latest?.status === 'error' || latest?.status === 'unsupported' ? 'error' : quote ? 'stale' : 'connecting';
  $('feed').dataset.state = state;
  $('feed').textContent = live ? `Live oracle price · ${((Date.now() - quote.exchangeMs) / 1000).toFixed(1)} s old · ${seconds.bars.length} one-second bars`
    : FEED_TEXT[latest?.error] ?? (quote ? 'Price is stale; waiting for a fresh update' : 'Connecting to Jupiter…');
  // A fault in drawing a read-out must never keep the order panel from refreshing.
  try {
    const { mark, text } = drawCall(live);
    document.title = `${mark} ${SYMBOL} ${quote ? quote.price : ''} · ${text}`;
    if (activeTab === 'live') drawChart();
    if (drawnVersion !== barsVersion) { drawnVersion = barsVersion; drawRibbon(); drawTiles(); drawSlopes(); drawShapes(); }
    drawCrowd(Date.now()); drawVeryStrong(); drawTurn(); drawBots(); drawBlitz(); drawFillDelay();
    if (activeTab === 'experiments' && Date.now() - experimentsDrawnMs >= 2000) drawExperiments();
  } catch (error) {
    readoutError = `A read-out could not be drawn (${String(error?.message ?? error).slice(0, 80)}). The guard is unaffected.`;
  }
  drawGuard();
  drawMove(); drawAuto();
  if (activeTab === 'bots') {
    const watch = liveWatchWhat();
    $('bots-watch').hidden = !watch;
    if (watch) $('bots-watch').textContent = `Watching ${watch} · View live controls →`;
  }
}
function queueDraw() {
  if (drawQueued || disposed) return;
  drawQueued = true;
  // A hidden window gets no animation frames; the guard does not depend on drawing.
  if (document.hidden) setTimeout(draw, 200); else requestAnimationFrame(draw);
}

/*
 * An extension reload closes this window, and with it the watch on a live position. While this window watches one
 * (a take profit or stop loss on a live position, an entry out, or live Auto: the same test as the close warning),
 * it renews a heartbeat in chrome.storage.session, and the service worker's auto-reload waits for it (live-watch.js).
 * The version badge says when an update is waiting for that.
 */
const LIVE_WATCH_KEY = `${LIVE_WATCH_PREFIX}${crypto.randomUUID()}`;
const version = versionLabel();
let liveBeat = { atMs: 0, what: '' }, updateWaiting = null;
const liveWatchWhat = () => [anyLive() && 'a take profit or stop loss', (entry.pending || opening) && 'an entry', auto.mode === 'live' && 'live Auto'].filter(Boolean).join(', ');
function beatLiveWatch(now) {
  const session = chrome.storage?.session;
  if (!session) return;
  const what = liveWatchWhat();
  // At once when what is watched changes, so a reload cannot slip in after an arm; otherwise every few seconds.
  if (what === liveBeat.what && now - liveBeat.atMs < LIVE_WATCH_BEAT_MS) return;
  const was = liveBeat.what;
  liveBeat = { atMs: now, what };
  if (what) void session.set({ [LIVE_WATCH_KEY]: { atMs: now, symbol: SYMBOL, what } }).catch(() => {});
  else if (was) void session.remove(LIVE_WATCH_KEY).catch(() => {});
  void session.get(UPDATE_WAITING_KEY).then(got => {
    if (disposed || liveBeat.atMs !== now) return;
    updateWaiting = currentUpdateWaiting(got?.[UPDATE_WAITING_KEY], Date.now());
    drawVersion();
  }).catch(() => {});
}
function drawVersion() {
  const badge = $('version');
  const text = updateWaiting ? `${version} · update waiting` : version;
  if (badge.textContent !== text) badge.textContent = text;
  badge.dataset.state = updateWaiting ? 'waiting' : '';
  badge.title = updateWaiting
    ? `Version of the loaded extension. A newer one is on disk: it loads by itself once no window watches a live position, because loading it closes this window and its take profit and stop loss with it. Waiting since ${clock(updateWaiting.sinceMs)}.`
    : 'Version of the loaded extension.';
}
drawVersion();

// Register before startup awaits. Stopping the feed emits a final update,
// so retire the window before releasing any resource or touching storage.
let timer, experimentsLoaded = false;
function disposeWindow() {
  if (disposed) return;
  disposed = true;
  attached = linked = false;
  clearInterval(timer);
  sniper?.dispose();
  releaseLock?.();
  feed?.stop();
  profit?.dispose();
  chart.remove();
  void removeWatch(LIVE_WATCH_KEY).catch(() => { /* an abandoned heartbeat expires */ });
  if (experimentsLoaded) void saveExperiments();
}

function windowActive() {
  if (disposed) return false;
  if (extensionConnected()) return true;
  disposeWindow();
  document.body.inert = true;
  $('feed').dataset.state = 'error';
  $('feed').textContent = 'Extension disconnected. Monitoring stopped. Check Jupiter directly and reopen this window.';
  return false;
}
window.addEventListener('pagehide', disposeWindow, { once: true });

/** The coin dropdown: the public catalog's markets, with the watched one selected. */
async function loadCoins() {
  const select = $('coin');
  const option = (symbol, text = symbol) => { const node = document.createElement('option'); node.value = symbol; node.textContent = text; return node; };
  select.replaceChildren(option(SYMBOL || '', SYMBOL || 'No market'));
  try {
    const response = await fetch(JUPITER_ENDPOINTS.markets, { credentials: 'omit', cache: 'no-store' });
    const markets = (await response.json())?.markets;
    if (!response.ok || !Array.isArray(markets)) return;
    const listed = markets.filter(market => /^[A-Z][A-Z0-9]{0,11}$/.test(market?.symbol ?? '')).slice(0, 40);
    if (!listed.some(market => market.symbol === SYMBOL)) return;
    select.replaceChildren(...listed.map(market => option(market.symbol, market.closed ? `${market.symbol} (closed)` : market.symbol)));
    select.value = SYMBOL;
  } catch { /* the list is a convenience; the watched coin stays selected */ }
}
/** Watch another coin: the worker re-binds this window to it, then the window reloads clean. */
async function changeCoin() {
  const next = $('coin').value;
  if (next === SYMBOL || !/^[A-Z][A-Z0-9]{0,11}$/.test(next)) return;
  if (anyLive() || entry.pending || opening) { $('coin').value = SYMBOL; return; }
  if (linked) {
    const reply = await send('setMarket', { market: next });
    if (reply?.ok !== true) { $('coin').value = SYMBOL; $('guard-errors').textContent = `Could not switch coin: ${reasonText(reply?.reason)}.`; return; }
  }
  const url = new URL(location.href);
  url.hash = VIEW_ONLY ? `market=${next}&venue=perps` : `market=${next}`;
  location.replace(url.href);
  location.reload();
}
$('coin').addEventListener('change', () => void changeCoin());
void loadCoins();
$('api-attribution').textContent = `${POWERED_BY} — 1000x public catalog; Pyth oracle stream.`;
await loadExperiments();
experimentsLoaded = true;
// The read-outs are built inside a guard of their own: a fault here must not stop the order panel being wired below.
try { buildTiles(); buildSlopes(); buildExperiments(); }
catch (error) { readoutError = `The read-outs could not be built (${String(error?.message ?? error).slice(0, 80)}). The guard is unaffected.`; }
for (const tab of readoutTabs) {
  $(`tab-${tab}`).addEventListener('click', () => showTab(tab));
  $(`tab-${tab}`).addEventListener('keydown', event => {
    const i = readoutTabs.indexOf(tab);
    const other = { ArrowLeft: readoutTabs.at(i - 1), ArrowRight: readoutTabs[(i + 1) % readoutTabs.length],
      Home: readoutTabs[0], End: readoutTabs.at(-1) }[event.key];
    if (!other) return;
    event.preventDefault();
    showTab(other); $(`tab-${other}`).focus();
  });
}
$('exp-rule').addEventListener('change', () => { switchRule = RULES.includes($('exp-rule').value) ? $('exp-rule').value : PROMOTION.rule; void saveExperiments(); drawExperiments(); });
// The call changes with this choice, so the session score starts again: it must not mix the two.
$('exp-inverse').addEventListener('change', () => { inverseVotes = $('exp-inverse').value === 'on'; resetCalls(); void saveExperiments(); drawExperiments(); queueDraw(); });
$('exp-kind').addEventListener('change', () => { kindFilter = KINDS.some(row => row.kind === $('exp-kind').value) ? $('exp-kind').value : ''; drawExperiments(); });
$('exp-horizon').addEventListener('change', () => { rankHorizon = HORIZONS.includes(Number($('exp-horizon').value)) ? Number($('exp-horizon').value) : HORIZON_S; drawExperiments(); });
$('exp-defaults').addEventListener('click', () => {
  // Back to the starting settings; each tile is then left alone for the chosen rule's hold time.
  const nowS = barClock();
  assignments = { ...DEFAULT_ASSIGNMENTS }; slotLocks = Object.fromEntries(Object.keys(assignments).map(key => [key, nowS]));
  view = null; barsVersion++; void saveExperiments(); drawExperiments(); queueDraw();
});
$('exp-forget').addEventListener('click', event => {
  const button = $('exp-forget'), now = Date.now();
  // Two separate presses within four seconds: this throws away everything live testing has learned for this coin.
  // A double-click is one decision, not two.
  if (event.detail > 1 || (forgetArmedMs && now - forgetArmedMs < 600)) return;
  if (now - forgetArmedMs > 4000) { forgetArmedMs = now; button.textContent = 'Press again to forget'; setTimeout(() => { if (Date.now() - forgetArmedMs >= 4000) button.textContent = 'Forget results'; }, 4100); return; }
  forgetArmedMs = 0; button.textContent = 'Forget results';
  experiments.clear(); tally.clear(); assignments = { ...DEFAULT_ASSIGNMENTS }; slotLocks = {}; tuneLog = [];
  view = null; barsVersion++; void saveExperiments(); drawExperiments(); queueDraw();
});
let savedPaperBots, paperReadFailed = false;
try {
  const local = await chrome.storage.local.get([STORAGE, paperBotKey]);
  savedPaperBots = local[paperBotKey];
  const stored = moveToDefaults(local[STORAGE]);
  if (stored && typeof stored === 'object') {
    settings = { mode: ['alert', 'close'].includes(stored.mode) ? stored.mode : 'alert', unit: ['bp', 'price'].includes(stored.unit) ? stored.unit : 'bp',
      takeProfit: typeof stored.takeProfit === 'string' ? stored.takeProfit.slice(0, 24) : '', stopLoss: typeof stored.stopLoss === 'string' ? stored.stopLoss.slice(0, 24) : '',
      autoTakeProfit: typeof stored.autoTakeProfit === 'string' ? stored.autoTakeProfit.slice(0, 24) : '', autoStopLoss: typeof stored.autoStopLoss === 'string' ? stored.autoStopLoss.slice(0, 24) : '', muted: stored.muted === true,
      timeframe: TIMEFRAMES.includes(stored.timeframe) ? stored.timeframe : HORIZON_S,
      paperTiming: paperTimingErrors(stored.paperTiming).length ? { ...PAPER_TIMING } : { ...PAPER_TIMING, ...Object.fromEntries(Object.keys(PAPER_TIMING).map(key => [key, stored.paperTiming[key]])) },
      afterHold: stored.afterHold === 'fresh' ? 'fresh' : 'showing',
      cooldownS: Number.isInteger(stored.cooldownS) && stored.cooldownS >= 0 && stored.cooldownS <= AUTO_LIMITS.cooldownMaxS ? stored.cooldownS : AUTO_DEFAULTS.cooldownS,
      payouts: stored.payouts && typeof stored.payouts === 'object' && !Array.isArray(stored.payouts) ? stored.payouts : {},
      entryUsd: usdAmount(stored.entryUsd) ?? '5', entrySize: stored.entrySize === 'usd' ? 'usd' : null, resultsWallet: walletOk(stored.resultsWallet) ? stored.resultsWallet : null,
      bots: Array.isArray(stored.bots) ? stored.bots.filter(bot => bot && typeof bot === 'object' && typeof bot.id === 'string' && /^custom-\d+$/.test(bot.id)).slice(0, MAX_CUSTOM_BOTS) : [],
      defaults: DEFAULTS_VERSION, blitz: cleanBlitz(stored.blitz), fills: cleanFills(stored.fills) };
  }
} catch { paperReadFailed = true; /* defaults: alert only */ }
try { if (SYMBOL_OK) trades = cleanRecords((await chrome.storage.local.get(tradesStorageKey()))[tradesStorageKey()]); } catch { /* an empty table */ }
document.querySelector(`input[name="guard-mode"][value="${settings.mode}"]`).checked = true;
setTimeframe(settings.timeframe);
document.querySelector(`input[name="auto-afterhold"][value="${settings.afterHold}"]`).checked = true;
$('guard-unit').value = settings.unit;
$('guard-tp').value = settings.takeProfit; $('guard-sl').value = settings.stopLoss;
$('auto-tp').value = settings.autoTakeProfit; $('auto-sl').value = settings.autoStopLoss;
for (const [key, id] of Object.entries(PAPER_INPUTS)) { $(id).max = String(PAPER_TIMING_MAX_S); $(id).value = String(settings.paperTiming[key]); }
$('auto-cooldown').max = String(AUTO_LIMITS.cooldownMaxS); $('auto-cooldown').value = String(settings.cooldownS);
$('entry-usd').value = settings.entryUsd;
if (settings.entrySize === 'usd' && !PERPS) document.querySelector('input[name="entry-size"][value="usd"]').checked = true;
// Typing a dollar figure chooses $: the figure is what the owner means to spend.
$('entry-usd').addEventListener('input', () => { document.querySelector('input[name="entry-size"][value="usd"]').checked = true; entry.reset(); saveSettings(); drawGuard(); });
$('auto-take-slope').value = String(AUTO_DEFAULTS.takeSlopeS);
// The closing rules, entry and swing start on the backtest's least bad strategy (AUTO_DEFAULTS), whatever the page markup says.
for (const [name, on] of [['reversal', AUTO_DEFAULTS.closeOnReversal], ['opposite', AUTO_DEFAULTS.closeOnOpposite], ['second', AUTO_DEFAULTS.closeOnSecondOpposite],
  ['take', AUTO_DEFAULTS.closeOnTake], ['swing', AUTO_DEFAULTS.swing], ['swing-very', AUTO_DEFAULTS.swingNeed === 'very'], ['swing-slope', AUTO_DEFAULTS.swingSlope]]) {
  document.querySelector(`input[name="auto-${name}"][value="${on ? 'on' : 'off'}"]`).checked = true;
}
document.querySelector(`input[name="auto-entry"][value="${AUTO_DEFAULTS.entryNeed}"]`).checked = true;
{
  // This coin's saved payout, if it is still a usable one; else this coin's defaults.
  const saved = SYMBOL_OK ? settings.payouts[SYMBOL] : null, fallback = payoutDefault();
  const payout = saved && !tradeablePayoutErrors({ ...saved, maxLeverage: PERPS_MARKET?.max ?? null }).length ? { ...fallback, ...saved } : fallback;
  document.querySelector(`input[name="paper-payout"][value="${payout.model}"]`).checked = true;
  $('paper-leverage').max = String(LEVERAGE_MAX); $('paper-leverage').value = String(payout.leverage);
  $('paper-fee').value = String(payout.feeBps); $('paper-buffer').value = String(payout.bufferBps);
}

/** The window's only sound is its alert tone. Muting keeps every alert on screen and as a silent notification. */
function drawMute() {
  $('mute').setAttribute('aria-pressed', String(settings.muted === true));
  $('mute').textContent = settings.muted ? 'Muted' : 'Sound on';
}
drawMute();
$('mute').addEventListener('click', () => {
  settings = { ...settings, muted: !settings.muted };
  // Unmuting is a user gesture, which is what lets a later alert tone play.
  if (!settings.muted) { try { audio ??= new AudioContext(); void audio.resume(); } catch { /* no audio device */ } }
  drawMute(); void persist();
});
$('guard-arm').addEventListener('click', arm);
$('guard-disarm').addEventListener('click', event => { if (event.isTrusted && guard.disarm('user', Date.now())) { void record(guard.snapshot()); drawGuard(); } });
$('guard-show').addEventListener('click', () => void send('showJupiter'));
$('guard-position').addEventListener('change', () => { drawPositions(); drawGuard(); });
for (const id of ['guard-tp', 'guard-sl']) $(id).addEventListener('input', () => { $('guard-errors').textContent = ''; saveSettings(); drawGuard(); });
for (const input of document.querySelectorAll('input[name="guard-mode"], input[name="entry-size"], input[name="entry-leverage"], #guard-unit')) {
  input.addEventListener('change', () => {
    // A number typed as a price must not be re-read as a distance, or the reverse.
    if (input.id === 'guard-unit') { $('guard-tp').value = ''; $('guard-sl').value = ''; }
    entry.reset(); saveSettings(); drawGuard();
  });
}
for (const side of ['long', 'short']) $(`entry-${side}`).addEventListener('click', pressSide);
for (const input of document.querySelectorAll('input[name="auto-mode"]')) input.addEventListener('change', onAutoMode);
for (const input of document.querySelectorAll('input[name="auto-reversal"], input[name="auto-opposite"], input[name="auto-second"], input[name="auto-take"], input[name="auto-swing"], input[name="auto-swing-very"], input[name="auto-swing-slope"], input[name="auto-afterhold"], input[name="auto-entry"]')) input.addEventListener('change', onAutoOption);
$('auto-swing-slope-s').addEventListener('change', onAutoOption);
for (const input of document.querySelectorAll('input[name="auto-forever"]')) input.addEventListener('change', () => drawAuto());
$('auto-take-slope').addEventListener('change', onAutoOption);
$('auto-cooldown').addEventListener('input', () => { saveSettings(); drawAuto(); });
for (const [, id] of AUTO_LEVEL_FIELDS) $(id).addEventListener('input', () => { saveSettings(); drawAuto(); drawAutoWatch(); });
$('auto-watch-stop').addEventListener('click', event => {
  if (event.isTrusted && auto.mode !== 'live' && autoGuard.disarm('user', Date.now())) { void record(autoGuard.snapshot()); drawPositions(); drawGuard(); }
});
for (const input of document.querySelectorAll('input[name="paper-payout"]')) input.addEventListener('change', () => { saveSettings(); drawAuto(); });
for (const id of PAYOUT_INPUTS) $(id).addEventListener('input', () => { saveSettings(); drawAuto(); });
$('trades-csv').addEventListener('click', () => downloadTrades());
$('trades-copy').addEventListener('click', () => void copyTrades());
$('trades-clear').addEventListener('click', () => void clearTrades());
$('trades-undo').addEventListener('click', () => void undoClear());
$('fill-delay-use').addEventListener('click', () => {
  const sum = fillSummary(settings.fills);
  if (!sum || $('paper-open').disabled) return;
  $('paper-open').value = String(sum.openDelayS);
  $('paper-open').dispatchEvent(new Event('input', { bubbles: true }));
  $('paper-open').dispatchEvent(new Event('change', { bubbles: true }));
  fillKey = ''; drawFillDelay();
});
$('blitz-start').addEventListener('click', startBlitz);
$('blitz-stop').addEventListener('click', () => { blitz.stop('you stopped it'); blitzNote = ''; blitzKey = ''; drawBlitz(); });
for (const el of document.querySelectorAll('#paper-blitz select, #paper-blitz input')) el.addEventListener('change', () => { blitzNote = ''; saveSettings(); blitzKey = ''; drawBlitz(); });
$('sides-run').addEventListener('click', event => { void runSides(event); });
$('bots-link').addEventListener('click', () => {
  showTab('bots');
  $('tab-bots').focus();
  $('tab-bots').scrollIntoView({ block: 'start' });
});
$('bots-watch').addEventListener('click', () => {
  showTab('live');
  $('tab-live').focus();
  $('guard').scrollIntoView({ block: 'start' });
});
$('bots-scope').addEventListener('change', () => { botsKey = ''; drawBots(); });
$('bots-start').addEventListener('click', () => {
  reversals?.run(true);
  pausedBots.clear();
  $('sniper-note').textContent = '';
  startBots();
  saveBots();
});
$('bots-stop').addEventListener('click', () => {
  reversals?.run(false);
  bots.stopAll(Date.now(), 'you stopped it');
  for (const bot of bots.list()) pausedBots.add(bot.id);
  $('sniper-note').textContent = '';
  botsNote = 'All paper bots stopped. Start all to resume.';
  saveBots();
});
$('bots-add').addEventListener('click', addBotFromAuto);
$('trades-wallet-forget').addEventListener('click', () => { settings = { ...settings, resultsWallet: null }; void persist(); tradesKey = ''; drawTrades(); });
for (const input of document.querySelectorAll('input[name="auto-afterhold"]')) input.addEventListener('change', saveSettings);
$('timeframe').addEventListener('change', () => { if (!setTimeframe(Number($('timeframe').value))) $('timeframe').value = String(timeframe); else saveSettings(); drawAuto(); queueDraw(); });
for (const id of Object.values(PAPER_INPUTS)) $(id).addEventListener('input', () => { saveSettings(); drawAuto(); });
$('move-k').addEventListener('change', () => { if (!mover.setThreshold(Number($('move-k').value))) $('move-k').value = String(mover.threshold); drawMove(); });
for (const button of document.querySelectorAll('.chips button')) button.addEventListener('click', () => fillLevel(button));
// Closing the window ends the guard, so ask first while one is live.
window.addEventListener('beforeunload', event => {
  // An entry that is out would open with nothing watching it if this window went away.
  // A running auto would stop with the window, and a live trade it opened could lose its closing rules.
  if (anyLive() || entry.pending || opening || auto.mode === 'live') { event.preventDefault(); event.returnValue = ''; }
});
window.addEventListener('resize', drawRibbon);
if (windowActive()) timer = setInterval(() => { tick(); queueDraw(); }, 250);
const startup = await send('status');
linked = windowActive() && startup?.attached === true;
// The guard and the entry buttons need a page bridge: 1000x and the Perps beta markets have one, other Perps markets do not.
attached = linked && !VIEW_ONLY;
if (VIEW_ONLY) {
  $('guard').dataset.venue = 'perps';
  $('guard-title').firstChild.textContent = 'Perps page ';
  $('perps-note').hidden = false;
  // Jupiter's own take profit and stop loss exist only on the JLP markets; the page says so itself on the beta ones.
  const venue = Object.hasOwn(PERPS_MARKETS, SYMBOL) ? PERPS_MARKETS[SYMBOL].venue : null;
  $('perps-note').textContent = 'Read-outs only. On the Jupiter Perps page this window presses nothing: it does not open or close a position there and runs no take profit or stop loss. Use the page’s own order form. '
    + (venue === 'GUM' ? `Jupiter’s own take profit and stop loss are NOT offered on ${SYMBOL}: the page’s positions list shows “Take Profit / Stop Loss is not available for ${SYMBOL}”. The venue takes market, limit and post-only orders only, so nothing on the page acts as a stop loss. A position there is protected only by what you do yourself.`
      : venue === 'JLP' ? `On ${SYMBOL} the page’s positions list has its own Add TP / SL, which Jupiter runs without this window (seen in the page’s code; not exercised).`
        : 'Check on the page whether its positions list offers Add TP / SL for this market.');
  $('market').textContent = '1s scalp · Perps view';
  $('guard-page').textContent = `Opened from the Jupiter Perps page for ${SYMBOL || 'no market'}.`;
}
if (PERPS_BETA) {
  const max = PERPS_MARKETS[SYMBOL].max, presets = max >= 50 ? [25, 50] : [10, 25];
  $('market').textContent = '1s scalp · Perps';
  $('perps-note').hidden = false;
  $('perps-note').textContent = `Jupiter offers no take profit or stop loss on ${SYMBOL}, so this window runs them itself: it watches the price and, in Press Close mode, presses the position’s own Quick close on the Jupiter page (a market order; your wallet may still ask). `
    + 'They work only while this window and the Jupiter tab stay open. The levels are judged on the oracle price, which can sit a few basis points from the page’s mark price. Neither an open nor a close has been exercised on the real page.';
  // Size: the page has only HALF and MAX buttons, and no amount is typed on this page.
  for (const input of document.querySelectorAll('input[name="entry-size"]')) {
    if (!['0.5', '1'].includes(input.value)) { input.dataset.unavailable = 'true'; input.disabled = true; input.parentElement.title = 'Not available on the Perps page: its order form has only HALF and MAX buttons, and this window never types an amount there.'; }
    input.checked = input.value === '0.5';
  }
  $('entry-usd').dataset.unavailable = 'true'; $('entry-usd').disabled = true;
  $('entry-size').title = 'How much of the USDC available on the Jupiter Perps page to put up as collateral. Half and All press the page’s own HALF and MAX buttons. A quarter and three quarters are not offered here because the page has no button for them and this window never types an amount on it.';
  // Leverage: the page's own presets for this market.
  const radios = [...document.querySelectorAll('input[name="entry-leverage"]')].filter(input => input.value !== '');
  radios.forEach((input, i) => { input.value = String(presets[i]); input.nextSibling.textContent = ` ${presets[i]}×`; });
  $('entry-leverage').title = `Leverage for a position opened from this window. Page: whatever the Jupiter order form shows. ${presets[0]}× or ${presets[1]}×: the window presses that preset on the page first. ${SYMBOL} allows up to ${max}×. At ${presets[1]}× the estimated liquidation distance is about ${bustBps(presets[1]).toFixed(0)} bp. This choice is never remembered.`;
  for (const button of document.querySelectorAll('.chips button[data-sl]')) button.title = button.title.replace('bust price', 'estimated liquidation price');
  for (const button of document.querySelectorAll('.chips button[data-sl]')) button.textContent = button.textContent.replace('bust', 'liq.');
  for (const side of ['long', 'short']) $(`entry-${side}`).title = $(`entry-${side}`).title.replace('at the leverage the page shows', 'at the leverage chosen above');
}
if (!disposed) loadBots(savedPaperBots);
if (paperReadFailed) botsNote = 'Could not read saved paper bots. Using defaults for this window.';
{
  // Paper Blitz starts on the settings last used.
  const b = settings.blitz ?? BLITZ_DEFAULTS;
  $('blitz-timer').value = String(b.timerS); $('blitz-leverage').value = String(b.leverage);
  for (const [name, value] of [['blitz-what', b.what], ['blitz-entry', b.entryNeed], ['blitz-busy', b.busyPct]]) document.querySelector(`input[name="${name}"][value="${value}"]`).checked = true;
}
if (!disposed) { drawPositions(); draw(); drawTrades(); drawBots(); drawBlitz(); }
// Keep model loading independent of live controls, even if the model fails.
if (!disposed && sniper && supportsProfit(SYMBOL)) {
  const panel = $('sniper-profit');
  void import('./profit-engine.js').then(({ ProfitEngine }) => {
    if (!disposed) profit = mountProfit(panel, SYMBOL, new ProfitEngine(SYMBOL));
  }).catch(() => {
    panel.hidden = false;
    panel.textContent = 'Sniper paper forecast unavailable. The model could not load.';
  });
}
if (SYMBOL_OK) {
  await startFeed();
} else {
  $('feed').textContent = 'Open this window from the “1s scalp” button on a Jupiter 1000x market.'; $('feed').dataset.state = 'error';
}
