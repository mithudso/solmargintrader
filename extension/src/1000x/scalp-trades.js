/**
 * The scalp window's trades table: one flat record per finished Auto trade, kept in the browser's local storage per coin,
 * shown in the window and exported as CSV (for a spreadsheet or a script) or tab-separated text (for pasting).
 *
 * A record holds every time, price and term a result was computed from, so a row can be checked or recomputed without the
 * window: when the call came, when the entry and the close landed, the prices then, how far the price went for and against
 * the trade while it was open, and the payout terms (docs/JUPITER-1000X-SCALP.md, "Trades table").
 *
 * Pure: no storage and no DOM.
 */

export const TRADES_KEPT = 1000;

const finite = value => typeof value === 'number' && Number.isFinite(value);
const iso = ms => finite(ms) ? new Date(ms).toISOString() : null;
const seconds = (from, to) => finite(from) && finite(to) ? Math.round(to - from) / 1000 : null;
const round = (value, places) => finite(value) ? Number(value.toFixed(places)) : null;

/** The closing rules that were On, in a short form for one cell. */
export function rulesText(options) {
  const o = options ?? {}, on = [];
  if (o.closeOnReversal) on.push('reversal');
  if (o.closeOnOpposite) on.push('opposite');
  if (o.closeOnSecondOpposite) on.push('second-opposite');
  if (o.closeOnTake) on.push(`take-${o.takeSlopeS}s`);
  if (o.hasStop) on.push('stop-loss');
  return on.join('+');
}

const count = value => Number.isInteger(value) && value >= 0 ? value : null;
const word = (value, allowed) => allowed.includes(value) ? value : null;

/** What the window read at the call (crowd.js, scalp-shapes.js, very-strong.js): the crowd's top ten, the shape, Very strong. */
function contextFields(context) {
  const c = context ?? {};
  return { crowdTop: count(c.crowdTop), crowdLong: count(c.crowdLong), crowdShort: count(c.crowdShort), crowd1000: count(c.crowd1000), crowd500: count(c.crowd500),
    shapeAtCall: typeof c.shape === 'string' && /^[a-z_]{1,20}$/.test(c.shape) ? c.shape : null, shapeWindowS: count(c.shapeWindowS),
    veryStrong: word(c.veryStrong, ['up', 'down']), veryStrongAgree: count(c.veryStrongAgree),
    turn: word(c.turn, ['up', 'down']), turnBest: typeof c.turnBest === 'boolean' ? c.turnBest : null };
}

/** A result from AutoTrader.closed, with the window's own context, as one flat record. */
export function tradeRecord(result, { symbol, page, timeframeS }) {
  const r = result, t = r.timing ?? {};
  return {
    id: r.id ?? null, symbol, page, mode: r.mode === 'hand' || r.mode === 'page' ? r.mode : r.paper ? 'paper' : 'live', timeframeS: timeframeS ?? null, side: r.side,
    callAt: iso(r.callMs), openAt: iso(r.openMs), holdEndsAt: iso(r.holdUntilMs), closeSignalAt: iso(r.closeSignalMs), closePressAt: iso(r.closePressMs), closeAt: iso(r.atMs),
    openDelayS: seconds(r.callMs, r.openMs), heldS: round(r.heldMs / 1000, 3), tookS: round(r.tookMs / 1000, 3),
    callTier: r.callTier ?? null, callNet: round(r.callNet, 4), swing: r.swing === true,
    entry: finite(r.entry) ? r.entry : null, exit: finite(r.exit) ? r.exit : null,
    moveBp: round(r.bp, 3), bestBp: round(r.bestBp, 3), worstBp: round(r.worstBp, 3),
    payout: r.payout ?? null, leverage: r.leverage ?? null, feeBps: r.feeBps ?? null, bufferBps: r.bufferBps ?? null, liquidationBp: round(r.liqBps, 3),
    netPct: round(r.netPct, 4), liquidated: r.liquidated === null || r.liquidated === undefined ? null : r.liquidated === true,
    reason: r.reason ?? null, oppositeCalls: r.oppositeCalls ?? null,
    rules: rulesText(r.options),
    // Auto's take profit and stop loss for the run, bp from entry (null: none). Paper plays them as live does (0.42.0).
    takeProfitBps: finite(r.takeProfitBps) && r.takeProfitBps > 0 ? r.takeProfitBps : null, stopLossBps: finite(r.stopLossBps) && r.stopLossBps > 0 ? r.stopLossBps : null,
    afterHold: r.options?.afterHold ?? null, cooldownS: r.options?.cooldownS ?? null, swingOn: r.options?.swing === true,
    openS: t.openS ?? null, holdS: t.holdS ?? null, closeMinS: t.closeMinS ?? null, closeMaxS: t.closeMaxS ?? null,
    ...contextFields(r.context),
    // Live and hand trades: the position on Jupiter, and its real result once read from the history (live-results.js).
    positionId: typeof r.positionId === 'string' ? r.positionId : null, marginUsd: finite(r.marginUsd) ? r.marginUsd : null,
    realExit: finite(r.realExit) ? r.realExit : null, realPnlUsd: finite(r.realPnlUsd) ? r.realPnlUsd : null, realNetPct: round(r.realNetPct, 4),
    paidUsd: finite(r.paidUsd) ? r.paidUsd : null, realCloseReason: typeof r.realCloseReason === 'string' ? r.realCloseReason : null,
    reconciled: typeof r.reconciled === 'boolean' ? r.reconciled : null,
    // Live and hand: seconds from the press to the block it landed in, and to the first tick at its fill price (fill-delay.js).
    fillBlockS: finite(r.fillBlockS) ? r.fillBlockS : null, fillFirstS: finite(r.fillFirstS) ? r.fillFirstS : null,
    // The paper bot that made the trade (paper-bots.js), or null for the Auto box and hand trades.
    bot: typeof r.bot === 'string' && r.bot.trim() ? r.bot.trim().slice(0, 80) : null,
    botId: r.paper && typeof r.botId === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$/.test(r.botId) ? r.botId : null,
  };
}

/** Column order and what each column means. The header row of an export is these keys. */
export const TRADE_FIELDS = Object.freeze([
  ['id', 'Trade number on this coin, counting on past cleared rows'], ['symbol', 'Coin'], ['page', 'Jupiter page the window was opened from'],
  ['mode', 'paper, live (Auto), hand (pressed in this window) or page (pressed on the Jupiter page)'], ['timeframeS', 'Seconds ahead the call looked'], ['side', 'long or short'],
  ['callAt', 'When the strong call came and the entry was pressed (UTC)'], ['openAt', 'When the position started'],
  ['holdEndsAt', 'When the hold ended'], ['closeSignalAt', 'When a closing rule fired'], ['closePressAt', 'When Close was pressed'],
  ['closeAt', 'When the close landed, or the liquidation'], ['openDelayS', 'Seconds from the call to the open'], ['heldS', 'Seconds open'],
  ['tookS', 'Seconds from the call to the close'], ['callTier', 'Tier of the entry call'], ['callNet', 'Net score of the entry call'],
  ['swing', 'Opened by a swing'], ['entry', 'Oracle price when the position started (live: the listed entry)'],
  ['exit', 'Oracle price when the close landed (live: the last price seen)'], ['moveBp', 'Price move for the trade, bp'],
  ['bestBp', 'Furthest the price went for the trade while open, bp (paper)'], ['worstBp', 'Furthest it went against, bp (paper)'],
  ['payout', '1000x payout or perps'], ['leverage', 'Leverage paid at'], ['feeBps', 'Perps fee each way, bp'],
  ['bufferBps', 'Perps liquidation buffer, bp'], ['liquidationBp', 'Distance from entry to liquidation, bp'],
  ['netPct', 'Result after fees and the payout rules, % of collateral'], ['liquidated', 'Liquidated'],
  ['reason', 'What closed it'], ['oppositeCalls', 'Strong calls against it after the hold'], ['rules', 'Closing rules that were On'],
  ['takeProfitBps', 'Auto’s take profit for the run, bp from entry'], ['stopLossBps', 'Auto’s stop loss for the run, bp from entry'],
  ['afterHold', 'showing or fresh'], ['cooldownS', 'Cooldown, s'], ['swingOn', 'Swing was On'],
  ['openS', 'Paper open delay, s'], ['holdS', 'Paper hold, s'], ['closeMinS', 'Shortest paper close delay, s'], ['closeMaxS', 'Longest paper close delay, s'],
  ['crowdTop', 'Positions in the crowd read at the call (up to 10)'], ['crowdLong', 'Of those, long'], ['crowdShort', 'Of those, short'],
  ['crowd1000', 'Of those, at 1000x'], ['crowd500', 'Of those, at 500x'], ['shapeAtCall', 'Chart shape over the timeframe at the call'],
  ['shapeWindowS', 'Seconds the shape was read over'], ['veryStrong', 'Very strong direction at the call, if any'], ['veryStrongAgree', 'Very strong votes with the call, of 5'],
  ['turn', 'Turn direction at the call, if any'], ['turnBest', 'The Turn was a V in its last third out of the prior slope the other way'],
  ['positionId', 'Live and hand: the position on Jupiter'], ['marginUsd', 'Live and hand: USDC put up'],
  ['realExit', 'Live and hand: the price the close filled at (Jupiter history)'], ['realPnlUsd', 'Live and hand: realized PnL after fees, USDC'],
  ['realNetPct', 'Live and hand: realized PnL as % of the margin'], ['paidUsd', 'Live and hand: USDC paid back'],
  ['realCloseReason', 'Live and hand: why Jupiter says it closed'], ['reconciled', 'Live and hand: the real result was found (false: not within 3 minutes)'],
  ['fillBlockS', 'Live and hand: seconds from the press to the block it landed in'], ['fillFirstS', 'Live and hand: seconds from the press to the first tick at its fill price'],
  ['bot', 'The paper bot that made the trade, if one did'],
  ['botId', 'Paper bot identifier, empty on older records'],
].map(([key, meaning]) => Object.freeze({ key, meaning })));

/**
 * One cell. Numbers and true/false as they are; text quoted when it holds the separator, a quote or a line break, and a
 * text cell that a spreadsheet would read as a formula is prefixed with an apostrophe. Empty for a missing value.
 */
function cell(value, separator) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  let text = String(value);
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  if (separator === '\t') return text.replace(/[\t\r\n]+/g, ' ');
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

/** Records as CSV text (comma, a header row of field names, CRLF line ends as RFC 4180 has them). */
export function toCsv(records) {
  const keys = TRADE_FIELDS.map(field => field.key);
  return [keys.join(','), ...records.map(record => keys.map(key => cell(record[key], ',')).join(','))].join('\r\n') + '\r\n';
}

/** Records as tab-separated text, for pasting into a spreadsheet. */
export function toTsv(records) {
  const keys = TRADE_FIELDS.map(field => field.key);
  return [keys.join('\t'), ...records.map(record => keys.map(key => cell(record[key], '\t')).join('\t'))].join('\n') + '\n';
}

/** Stored records as read back: anything that is not a record of this shape is left out, and only the last TRADES_KEPT stay. */
export function cleanRecords(stored) {
  if (!Array.isArray(stored)) return [];
  return stored.filter(row => row && typeof row === 'object' && (row.side === 'long' || row.side === 'short') && typeof row.closeAt === 'string').slice(-TRADES_KEPT);
}

/** Retained paper results for this market. A name is a safe fallback only
 * for a legacy row with exactly one matching bot. Keep other rows visible
 * in the history without crediting a replacement bot for past trades. */
export function botOutcomes(records, roster, { symbol, page }) {
  const byId = new Map(), byName = new Map(), archived = [];
  for (const { id, name, displayName } of roster) {
    byId.set(id, { trades: 0, wins: 0, losses: 0, flat: 0, liquidated: 0, netPct: 0, meanNetPct: null, rows: [] });
    // Earlier bot names were capped at 60 characters. Also recognize the
    // complete suite name, only when it identifies a single bot.
    for (const label of new Set([name, displayName].filter(Boolean))) {
      byName.set(label, byName.has(label) ? null : id);
    }
  }
  const rows = cleanRecords(records).filter(row =>
    row.mode === 'paper' && row.symbol === symbol && row.page === page &&
    typeof row.bot === 'string' && row.bot.trim() && !/^Blitz\b/.test(row.bot) &&
    finite(Date.parse(row.closeAt)) && finite(row.netPct) &&
    finite(row.entry) && row.entry > 0 && finite(row.exit) && row.exit > 0
  ).sort((a, b) => b.closeAt.localeCompare(a.closeAt) || b.id - a.id);
  for (const row of rows) {
    const tally = byId.get(row.botId ?? byName.get(row.bot));
    if (!tally) { archived.push(row); continue; }
    tally.rows.push(row);
    tally.trades++;
    if (row.netPct > 0) tally.wins++;
    else if (row.netPct < 0) tally.losses++;
    else tally.flat++;
    if (row.liquidated === true) tally.liquidated++;
    tally.netPct += row.netPct;
  }
  for (const tally of byId.values()) {
    tally.netPct = round(tally.netPct, 4);
    if (tally.trades) tally.meanNetPct = tally.netPct / tally.trades;
  }
  return { byId, archived, rows };
}

/** Totals for the table's caption: trades, how many made money after fees, the total, and liquidations. */
export function tradeTotals(records) {
  const paid = records.filter(row => finite(row.netPct) && row.mode === 'paper'), real = records.filter(row => finite(row.realPnlUsd) && finite(row.marginUsd));
  const realPnlUsd = real.reduce((sum, row) => sum + row.realPnlUsd, 0), realMarginUsd = real.reduce((sum, row) => sum + row.marginUsd, 0);
  const realFields = { real: real.length, realAhead: real.filter(row => row.realPnlUsd > 0).length, realPnlUsd, realMarginUsd, realNetPct: realMarginUsd ? realPnlUsd / realMarginUsd * 100 : 0 };
  return { n: records.length, paid: paid.length, ahead: paid.filter(row => row.netPct > 0).length, netPct: paid.reduce((sum, row) => sum + row.netPct, 0),
    liquidated: records.filter(row => row.liquidated === true).length, moveBp: records.reduce((sum, row) => sum + (finite(row.moveBp) ? row.moveBp : 0), 0), ...realFields };
}
