/**
 * Risk rails.
 *
 * Every rail is enforced here, in code, as a gate the executor must pass
 * before anything is submitted. A rail that lives only in the README is not a
 * rail. `evaluate()` is pure so the dashboard can show exactly which rail
 * would block a grid before you arm it.
 */

export const VERDICT = { ALLOW: 'allow', BLOCK: 'block' };

// A single opportunity is narrower than permission to wait for a future
// strategy signal. Its entry grant expires with the selected candle.
export function monitorEntryDeadline({ opening, market, rule, entryDays }, now) {
  const end = now + (entryDays ?? 1) * 86_400_000;
  if (opening === undefined) return end;
  const { bar, side, interval } = opening ?? {};
  const classic = market?.startsWith('1000x:');
  if (!market || !Number.isSafeInteger(bar) || bar <= 0 || !['long', 'short'].includes(side) ||
      !(classic ? interval === 60 && rule.split('.')[2] === side : [3600, 86400].includes(interval)) ||
      bar % interval || bar + interval !== Math.floor(now / (interval * 1000)) * interval) {
    throw new Error('This opening expired or changed. Review the latest opportunity.');
  }
  return Math.min(end, (bar + 2 * interval) * 1000);
}

export function matchesOpening({ opening }, signal) {
  return !opening || (signal?.bar === opening.bar && signal.interval === opening.interval &&
    signal.side === opening.side && signal.eligible === true && signal.tradable === true && !signal.entryWait);
}

// The Perps dashboard authorizes a bounded sequence of USDC collateral
// requests, independently of the spot grid. No balance fractions or top-ups.
export function validatePerpsSession({ collateral, entries, confirmed, market, planId, opening, entryDays }) {
  if (confirmed !== true || typeof collateral !== 'string' ||
      !/^(?:0|[1-9]\d{0,2})(?:\.\d{1,2})?$/.test(collateral) || !(Number(collateral) > 0) ||
      !Number.isSafeInteger(entries) || entries < 1 || entries > 10 ||
      Math.round(Number(collateral) * 100) * entries > 10000) {
    throw new Error('Confirm 1–10 entries totaling at most 100 USDC, in cents.');
  }
  const monitor = market !== undefined || planId !== undefined;
  // Old reviews and one-candle opportunities never acquire repeat authority.
  const repeat = monitor && entries > 1;
  if ((monitor && Number(collateral) > 10) || (repeat
    ? opening !== undefined || ![1, 7, 30].includes(entryDays) || !/^(JLP|GUM):[A-Z][A-Z0-9]{0,11}$/.test(market)
    : entryDays !== undefined)) {
    throw new Error('Review the monitor strategy, entry window and up to 10 USDC per entry.');
  }
}

// The exit must settle first. A price stop cannot recycle the candle that
// opened a trade, or the same uninterrupted daily direction on a later bar.
export function newMonitorSignal(closedAt, signal) {
  if (closedAt === undefined) return true;
  const { bar, interval, since } = signal;
  if (!Number.isSafeInteger(closedAt) || (bar + interval) * 1000 <= closedAt) return false;
  if (interval !== 86400) return true;
  return Number.isSafeInteger(since) && since <= bar && since % interval === 0 &&
    (since + interval) * 1000 > closedAt;
}

export function perpsRuntimeReady(runtime, generation, limits) {
  return limits?.killSwitch === false && runtime?.killSwitch === false && Number.isSafeInteger(generation) && generation >= 0 &&
    runtime.stopGeneration === generation;
}

// A route is part of the review. Neither missing native support nor a
// same-ticker market on another venue can redirect API authority to a tab.
export function perpsRoute(route, venue) {
  if (route === 'page') return 'page';
  if (route !== 'api' || venue !== 'GUM') throw new Error('This contract has no verified GUM API route.');
  return 'api';
}

// The venue computes the market fill. Check actual public fee, funding and
// size constraints here. Paper slippage and network estimates never enter it.
export function perpsEntryBlock(session, account, quote, market, side, nowMs) {
  validatePerpsSession(session);
  if (!Number.isSafeInteger(session.used) || session.used < 0 || session.used >= session.entries ||
      !Number.isSafeInteger(nowMs) || !Number.isSafeInteger(session.started) ||
      nowMs < session.started || nowMs - session.started >= (session.entryDays ?? 1) * 86_400_000)
    return 'Entry budget or time limit reached.';
  const amount = Number(session.collateral), notional = 10 * amount;
  if (session.apiSession && (market?.venue !== 'GUM' || !account?.address ||
      account.address !== quote?.[side]?.address)) return 'GUM contract identity has changed.';
  if (account?.ok !== true || account.position !== null || !session.wallet || session.wallet !== account.wallet ||
      !Number.isFinite(account.balance) || account.balance < amount) return 'Check wallet, open orders, positions and available USDC.';
  const { time, price } = quote?.mark ?? {};
  const terms = quote?.[side], positive = x => Number.isFinite(x) && x > 0;
  if (!['long', 'short'].includes(side) || !positive(time) || !positive(price) ||
      time * 1000 < nowMs - 20000 || time * 1000 > nowMs + 5000 ||
      !market || terms?.venue !== market.venue || !positive(terms.max) || terms.max < 10 ||
      !positive(terms.baseBps) || !positive(terms.maintenanceBps) || !Number.isFinite(terms.carryBps)) {
    return 'Waiting for a current price and verified 10× venue terms.';
  }
  let reserve;
  if (market.venue === 'JLP') {
    if (terms.feed !== market.feed || terms.mint !== market.mint || terms.carryBps < 0 ||
        terms.impactStep !== market.impactStep || !positive(terms.maxImpactBps)) return 'Check pool terms for this market.';
    reserve = 2 * terms.maxImpactBps;
  } else {
    if (market.venue !== 'GUM' || ![terms.maxQty, terms.firstTierCap, terms.maxOrder, terms.minOrder,
      terms.stepSize, terms.liquidationBps].every(positive)) return 'Waiting for GUM market limits.';
    if (typeof terms.address !== 'string' || !/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(terms.address)) {
      return 'Waiting for Jupiter to identify the GUM contract for exit monitoring.';
    }
    const units = Math.floor(notional / price / terms.stepSize) * terms.stepSize;
    if (!positive(units) || units > terms.maxQty || units * price < terms.minOrder ||
        notional > terms.maxOrder || notional >= terms.firstTierCap) return 'Collateral does not fit the venue order limits.';
    if (session.market && (terms.active !== true || terms.symbol !== session.symbol ||
        ![terms.tierMax, terms.minQty, terms.maxCloseQty, terms.maxCloseOrder, terms.maxPosition, terms.room].every(positive) ||
        terms.tierMax < 10 || units < terms.minQty || units > terms.maxCloseQty ||
        notional > Math.min(terms.maxCloseOrder, terms.maxPosition, terms.room))) {
      return 'Check GUM trading status, open interest and size limits for entry and exit.';
    }
    reserve = terms.liquidationBps;
  }
  if (terms.maintenanceBps + 2 * terms.baseBps + reserve >= 1000) return 'Insufficient margin after fees.';
  return null;
}

export const DEFAULT_LIMITS = Object.freeze({
  killSwitch: false,
  maxTotalNotionalUsd: 500,
  maxNotionalPerOrderUsd: 100,
  maxConcurrentOrders: 12,
  maxLeverage: 1, // 1 = unleveraged. Raising this alone does NOT create leverage.
  dailyLossLimitUsd: 50,
  maxSlippageBps: 300,
  minLiquidationDistancePct: 25, // perps only; ignored by spot venues
  maxOrdersPerTick: 4, // rate-limit budget: keeps a cold start from firing 20 requests
});

/** A single named rail. `test` returns true when the rail is violated. */
const RAILS = [
  {
    id: 'kill-switch',
    test: ({ limits }) => limits.killSwitch === true,
    explain: () => 'kill switch is engaged',
  },
  {
    id: 'slippage-bound',
    test: ({ order, limits }) => order.slippageBps > limits.maxSlippageBps,
    explain: ({ order, limits }) =>
      `slippage ${order.slippageBps}bps exceeds max ${limits.maxSlippageBps}bps`,
  },
  {
    id: 'per-order-notional',
    test: ({ order, limits }) => order.notionalUsd > limits.maxNotionalPerOrderUsd,
    explain: ({ order, limits }) =>
      `order $${order.notionalUsd} exceeds per-order cap $${limits.maxNotionalPerOrderUsd}`,
  },
  {
    id: 'total-notional',
    test: ({ order, state, limits }) =>
      order.capitalIncreaseUsd > 0 && state.openNotionalUsd + order.capitalIncreaseUsd > limits.maxTotalNotionalUsd,
    explain: ({ order, state, limits }) =>
      `open $${state.openNotionalUsd} + $${order.notionalUsd} exceeds total cap $${limits.maxTotalNotionalUsd}`,
  },
  {
    id: 'concurrent-orders',
    test: ({ state, limits }) => state.openOrderCount >= limits.maxConcurrentOrders,
    explain: ({ state, limits }) =>
      `${state.openOrderCount} open orders at cap ${limits.maxConcurrentOrders}`,
  },
  {
    id: 'leverage-cap',
    test: ({ state, limits }) => (state.leverage ?? 1) > limits.maxLeverage,
    explain: ({ state, limits }) =>
      `leverage ${state.leverage} exceeds cap ${limits.maxLeverage}`,
  },
  {
    id: 'daily-loss-limit',
    test: ({ state, limits }) => state.realizedPnlUsdToday <= -Math.abs(limits.dailyLossLimitUsd),
    explain: ({ state, limits }) =>
      `today's realized P&L $${state.realizedPnlUsdToday} hit the daily loss limit $${-Math.abs(limits.dailyLossLimitUsd)}`,
  },
  {
    id: 'liquidation-distance',
    test: ({ state, limits }) =>
      state.liquidationDistancePct != null &&
      state.liquidationDistancePct < limits.minLiquidationDistancePct,
    explain: ({ state, limits }) =>
      `liquidation is ${state.liquidationDistancePct}% away, under the ${limits.minLiquidationDistancePct}% floor`,
  },
];

const quantityTolerance = (a, b) => 32 * Number.EPSILON * Math.max(Math.abs(a), Math.abs(b));

function inventoryPool(lots) {
  if (!Array.isArray(lots)) return null;
  const pool = new Map();
  for (const lot of lots) {
    if (!Number.isFinite(lot?.priceUsd) || lot.priceUsd <= 0 || !Number.isFinite(lot?.baseQty) || lot.baseQty <= 0) return null;
    pool.set(lot.priceUsd, (pool.get(lot.priceUsd) ?? 0) + lot.baseQty);
  }
  return pool;
}

// Coverage must match separately supplied owned lots. A side='sell' or a flag
// on an order cannot establish ownership, especially for a perp short entry.
function reserveCoveredExit(intent, pool) {
  if (!pool || intent.side !== 'sell' || !Number.isFinite(intent.baseQty) || intent.baseQty <= 0
      || !Array.isArray(intent.lots) || intent.lots.length === 0) return false;
  const requested = inventoryPool(intent.lots);
  if (!requested) return false;
  const total = [...requested.values()].reduce((sum, qty) => sum + qty, 0);
  if (!Number.isFinite(total) || Math.abs(total - intent.baseQty) > quantityTolerance(total, intent.baseQty)) return false;
  for (const [price, qty] of requested) {
    const available = pool.get(price) ?? 0;
    if (qty - available > quantityTolerance(qty, available)) return false;
  }
  for (const [price, qty] of requested) pool.set(price, Math.max(0, pool.get(price) - qty));
  return true;
}

const remainingLots = (pool) => pool ? [...pool].filter(([, qty]) => qty > 0)
  .map(([priceUsd, baseQty]) => ({ priceUsd, baseQty })) : [];

/** Owned inventory at mark plus commitments which add capital at risk. */
export function capitalExposure({ openLots, outstanding, markPriceUsd }) {
  const pool = inventoryPool(openLots);
  const inventoryKnown = pool && Number.isFinite(markPriceUsd) && markPriceUsd > 0;
  let notional = inventoryKnown
    ? openLots.reduce((sum, lot) => sum + lot.baseQty * markPriceUsd, 0) : NaN;
  for (const intent of outstanding) {
    if (!reserveCoveredExit(intent, pool)) {
      // Missing size is uncertainty, not available headroom. A covered sell
      // reserves owned units but does not add a second copy of their value.
      notional += Number.isFinite(intent.notionalUsd) && intent.notionalUsd > 0 ? intent.notionalUsd : NaN;
    }
  }
  return { openNotionalUsd: notional, openOrderCount: outstanding.length, unreservedLots: remainingLots(pool) };
}

/**
 * Account state with every numeric field guaranteed present and finite.
 *
 * Every rail is a comparison, and a comparison against `undefined` or `NaN` is
 * false — which means a missing field silently DISABLES its rail. For a system
 * whose entire job is refusing bad orders, failing open is the worst possible
 * default, so unusable numbers become 0 and are reported.
 */
export function normaliseState(state = {}) {
  if (!state || typeof state !== 'object' || Array.isArray(state)) state = {};
  const problems = [];
  const num = (key, fallback = 0) => {
    const v = state[key];
    if (v == null) {
      problems.push(`${key} was missing; treated as ${fallback}`);
      return fallback;
    }
    if (!Number.isFinite(v)) {
      problems.push(`${key} was ${v}; treated as ${fallback}`);
      return fallback;
    }
    if ((key !== 'realizedPnlUsdToday' && v < 0) ||
        (key === 'openOrderCount' && !Number.isSafeInteger(v))) {
      problems.push(`${key} was outside its valid domain; treated as ${fallback}`);
      return fallback;
    }
    return v;
  };

  if (state.liquidationDistancePct != null && !Number.isFinite(state.liquidationDistancePct)) {
    problems.push('liquidationDistancePct was non-finite');
  }
  return {
    openNotionalUsd: num('openNotionalUsd'),
    openOrderCount: num('openOrderCount'),
    realizedPnlUsdToday: num('realizedPnlUsdToday'),
    leverage: num('leverage', 1),
    // Genuinely optional: spot venues have no liquidation price, and null here
    // means "not applicable", not "missing".
    liquidationDistancePct:
      state.liquidationDistancePct == null || !Number.isFinite(state.liquidationDistancePct)
        ? null
        : state.liquidationDistancePct,
    problems,
  };
}

/**
 * Limits with every numeric cap guaranteed finite and non-negative.
 *
 * The mirror of `normaliseState`: every rail compares against a limit, and a
 * comparison against NaN, undefined or a string is false, so a bad limit would
 * silently switch its rail off. An unusable value falls back to the DEFAULT_LIMITS
 * value for diagnostics (never to Infinity) and is reported. Admission blocks
 * while a stored limit is invalid. An unclear kill switch means ENGAGED.
 *
 * Does not tighten or loosen anything for valid input.
 */
export function normaliseLimits(limits = {}) {
  const problems = [];
  if (!limits || typeof limits !== 'object' || Array.isArray(limits)) {
    problems.push('limits must be an object; admission refused');
    limits = {};
  }
  const merged = { ...DEFAULT_LIMITS, ...limits };
  for (const key of Object.keys(DEFAULT_LIMITS)) {
    if (key === 'killSwitch') continue;
    const v = merged[key];
    if (typeof v !== 'number' || !Number.isFinite(v) || v < 0 ||
        (['maxConcurrentOrders', 'maxOrdersPerTick'].includes(key) && !Number.isSafeInteger(v))) {
      problems.push(`${key} was invalid; diagnostic default ${DEFAULT_LIMITS[key]} applied`);
      merged[key] = DEFAULT_LIMITS[key];
    }
  }
  if (typeof merged.killSwitch !== 'boolean') {
    problems.push('killSwitch was invalid; treated as engaged');
    merged.killSwitch = true;
  }
  return { ...merged, problems };
}

/**
 * @param {object} arg
 * @param {{notionalUsd:number, slippageBps:number}} arg.order  candidate order
 * @param {object} arg.state  live account state
 * @param {object} arg.limits configured limits
 * @returns {{verdict:string, blockedBy:string[], reasons:string[]}}
 */
export function evaluate({ order, state, limits = DEFAULT_LIMITS, openLots = [] }) {
  const { problems: limitProblems, ...merged } = normaliseLimits(limits);
  const safeState = normaliseState(state);
  const blockedBy = [];
  const reasons = [];

  if (limitProblems.length) {
    blockedBy.push('unusable-limits');
    reasons.push(...limitProblems);
  }

  // An order whose own numbers are unusable cannot be risk-checked at all.
  if (!Number.isFinite(order?.notionalUsd) || order.notionalUsd <= 0 ||
      !Number.isFinite(order?.slippageBps) || order.slippageBps < 0) {
    return {
      verdict: VERDICT.BLOCK,
      blockedBy: ['unusable-order'],
      reasons: ['order requires finite positive notionalUsd and finite nonnegative slippageBps'],
    };
  }

  if (safeState.problems.length) {
    blockedBy.push('unusable-state');
    reasons.push(...safeState.problems);
  }

  const coveredExit = reserveCoveredExit(order, inventoryPool(openLots));
  const capitalIncreaseUsd = coveredExit ? 0 : order.notionalUsd;
  const ctx = { order: { ...order, capitalIncreaseUsd }, state: safeState, limits: merged };
  for (const rail of RAILS) {
    if (rail.test(ctx)) {
      blockedBy.push(rail.id);
      reasons.push(rail.explain(ctx));
    }
  }

  return {
    verdict: blockedBy.length ? VERDICT.BLOCK : VERDICT.ALLOW,
    blockedBy,
    reasons,
    stateProblems: safeState.problems,
    limitProblems,
    capitalIncreaseUsd,
  };
}

/**
 * Filter a planned batch down to what the rails permit, applying state
 * incrementally so a batch cannot collectively breach a cap that each member
 * passes individually.
 */
export function admitBatch({ intents, state, limits = DEFAULT_LIMITS, slippageBps, openLots = [] }) {
  const { problems: limitProblems, ...merged } = normaliseLimits(limits);
  const admitted = [];
  const rejected = [];
  const running = normaliseState(state);
  const unreserved = inventoryPool(openLots);

  for (const intent of intents) {
    if (admitted.length >= merged.maxOrdersPerTick) {
      rejected.push({ intent, blockedBy: ['tick-budget'], reasons: ['per-tick order budget reached'] });
      continue;
    }

    const order = { ...intent, slippageBps };
    // Keep the original invalid fields visible to evaluate; normalization alone
    // cannot turn missing exposure or P&L into proof that an order is safe.
    const result = evaluate({ order, state: running.problems.length ? state : running, limits, openLots: remainingLots(unreserved) });
    if (result.verdict === VERDICT.ALLOW) {
      admitted.push(intent);
      running.openNotionalUsd += result.capitalIncreaseUsd;
      if (result.capitalIncreaseUsd === 0) reserveCoveredExit(intent, unreserved);
      // A resting exit has not sold anything yet, so it cannot fund a new buy.
      running.openOrderCount += 1;
    } else {
      rejected.push({ intent, blockedBy: result.blockedBy, reasons: result.reasons });
    }
  }

  return { admitted, rejected, limitProblems };
}

/** Rolling UTC-day key, used to reset the daily loss counter. */
export function dayKey(nowMs = Date.now()) {
  return new Date(nowMs).toISOString().slice(0, 10);
}

// The Classic monitor has one funded entry, at the same 500× as the tested
// plan. A 1000x ticker is a different contract from a GUM or JLP ticker.
export function validateClassicSession({ market, symbol, rule, planId, entries, collateral, confirmed, entryDays }) {
  if (typeof symbol !== 'string' || !/^[A-Z][A-Z0-9]{0,11}$/.test(symbol) || market !== '1000x:' + symbol ||
      typeof rule !== 'string' || !/^1m\.(trend|breakout|reclaim|momentum)\.(long|short)$/.test(rule) ||
      typeof planId !== 'string' || !/^[a-f0-9]{32}$/.test(planId)) throw new Error('Choose a Classic monitor strategy.');
  if (entries !== 1 || entryDays !== undefined || confirmed !== true || typeof collateral !== 'string' ||
      !/^(?:[5-9]|10)(?:\.\d{1,2})?$/.test(collateral) || Number(collateral) > 10) {
    throw new Error('Confirm one 500× Classic entry with 5–10 USDC collateral.');
  }
}

function classicTerms(terms) {
  const integer = n => Number.isSafeInteger(n) && n >= 0;
  if (!integer(terms?.close_fee_ppm) || !integer(terms.buffer_bps) ||
      !integer(terms.max_win_multiple) || !terms.max_win_multiple ||
      !integer(terms.max_hold_s) || terms.max_hold_s < 300 ||
      !Array.isArray(terms.fee_brackets) || !terms.fee_brackets.length) return false;
  let lower = 0;
  for (const [i, tier] of terms.fee_brackets.entries()) {
    if (!Array.isArray(tier) || tier.length !== 2 || !integer(tier[1]) || tier[1] > 1_000_000) return false;
    if (i === terms.fee_brackets.length - 1) return tier[0] === null;
    if (!integer(tier[0]) || tier[0] <= lower) return false;
    lower = tier[0];
  }
  return false;
}

// The native helper resolves the selected plan against the current catalog
// and the closed candle. Validate the complete decision again at the worker.
export function classicEntryBlock(session, account, signal, now) {
  validateClassicSession(session);
  if (session.used !== 0 || !Number.isSafeInteger(now) || !Number.isSafeInteger(session.started) ||
      now < session.started || now - session.started >= 86_400_000) return 'Entry budget or time limit reached.';
  const amount = Number(session.collateral);
  if (account?.ok !== true || account.position !== null || !session.wallet || session.wallet !== account.wallet ||
      !Number.isFinite(account.balance) || account.balance < amount) return 'Check wallet, positions and available USDC.';
  return classicSignalBlock(session, signal, now);
}

export function classicSignalBlock(session, signal, now) {
  const margin = Math.round(Number(session.collateral) * 1_000_000);
  if (signal?.market !== session.market || signal.id !== session.rule || signal.planId !== session.planId ||
      signal.side !== session.rule.split('.')[2] || signal.interval !== 60 || signal.stop !== 0.001 ||
      signal.target !== 0.002 || signal.hold !== 300 || signal.on_flat !== false ||
      !Number.isSafeInteger(signal.feed) || signal.feed < 1) return 'Waiting for the exact Classic strategy and feed.';
  const boundary = Math.floor(now / 60000) * 60;
  if (signal.bar !== boundary - 60 || !Number.isSafeInteger(signal.at) || signal.at < boundary ||
      now - signal.at * 1000 > 12000 || signal.at * 1000 > now || !Number.isFinite(signal.price) || signal.price <= 0) {
    return 'Waiting for a fresh closed candle and oracle price.';
  }
  if (signal.eligible !== true || !matchesOpening(session, signal)) return 'Waiting for the selected strategy to signal.';
  if (signal.tradable !== true || !Number.isSafeInteger(signal.min_margin) || signal.min_margin <= 0 ||
      signal.min_margin > margin || !Number.isSafeInteger(signal.room?.[signal.side]) ||
      signal.room[signal.side] < margin * 500) return 'Check Classic market availability, margin and open interest.';
  if (!classicTerms(signal.terms)) return 'Waiting for verified Classic venue terms.';
  // The close fee and liquidation buffer are both fractions of notional.
  if (signal.terms.close_fee_ppm + signal.terms.buffer_bps * 100 >= 1_000_000 / 500) {
    return 'Insufficient margin after fees and liquidation buffer.';
  }
  return null;
}

// Reconcile the native monitor's tested contract against Jupiter after the
// signal read. The public catalog carries integral micro-USD as strings.
export function classicMarketBlock(session, signal, catalog, now) {
  const rows = Array.isArray(catalog?.markets) ? catalog.markets.filter(m => m?.symbol === session.symbol) : [];
  const row = rows[0];
  if (rows.length !== 1 || catalog.paused !== false || row.closed !== false || row.closeOnly !== false ||
      (row.closesAt !== null && (!Number.isSafeInteger(row.closesAt) || row.closesAt * 1000 <= now)) ||
      row.feedId !== signal.feed || typeof row.address !== 'string' || !/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(row.address) ||
      row.address !== signal.address) return 'Waiting for the same tradable Classic market and price feed on Jupiter.';
  const usd = text => typeof text === 'string' && /^\d{1,20}$/.test(text) ? BigInt(text) : null;
  const notional = BigInt(Math.round(Number(session.collateral) * 1_000_000)) * 500n;
  const limit = usd(row.maxMarketOi), position = usd(row.maxPositionOi), used = usd(row[signal.side + 'Oi']);
  if (limit === null || position === null || used === null || position < notional || limit - used < notional ||
      usd(catalog.minMargin) !== BigInt(signal.min_margin)) return 'Jupiter margin or open interest limits changed.';
  const terms = signal.terms, tiers = catalog.winFeeTiers, changed = 'Classic venue terms changed. Waiting for a new report.';
  if (catalog.fees?.closeFeePpm !== terms.close_fee_ppm || catalog.maxWinMultiple !== terms.max_win_multiple ||
      catalog.maxHoldSecs !== terms.max_hold_s || catalog.liquidationBufferBps !== terms.buffer_bps ||
      !Array.isArray(tiers) || tiers.length + 1 !== terms.fee_brackets.length) return changed;
  let rate = catalog.fees.winFeePpm;
  for (const [i, tier] of tiers.entries()) {
    if (!tier || Object.hasOwn(tier, 'above') === Object.hasOwn(tier, 'aboveBps')) return changed;
    // The historical monitor normalizes percentage tiers at its $10 stake.
    const cap = Object.hasOwn(tier, 'above') ? usd(tier.above)
      : Number.isSafeInteger(tier.aboveBps) ? 1000n * BigInt(tier.aboveBps) : null;
    const [expectedCap, expectedRate] = terms.fee_brackets[i];
    if (cap !== BigInt(expectedCap) || expectedRate !== rate) return changed;
    rate = tier.ppm;
  }
  return terms.fee_brackets.at(-1)[1] === rate ? null : changed;
}

// A news item supplies neither quantity nor execution price. A freshly
// observed move against an existing position must follow corroboration.
// Times here are seconds, like venue marks. No feed text reaches an order.
const publishers = new Set(['coindesk', 'cointelegraph', 'decrypt', 'cryptoslate', 'cnbc', 'marketwatch', 'fed', 'sec']);
const newsDirection = { halt: -1, breach: -1, etf_rejected: -1, etf_approved: 1,
  list_coinbase: 1, list_binance: 1, list_kraken: 1, list_okx: 1,
  delist_coinbase: -1, delist_binance: -1, delist_kraken: -1, delist_okx: -1,
  rate_hike: -1, rate_cut: 1, mention: 0, disputed: 0 };
const timestamp = n => Number.isSafeInteger(n) && n > 0;
const positiveMark = n => Number.isFinite(n) && n > 0;

export function positionNews(feed, { symbol, side, opened, mark, now, anchor, enabled }) {
  const hold = message => ({ message });
  if (typeof symbol !== 'string' || !/^[A-Z][A-Z0-9]{0,11}$/.test(symbol) || !['long', 'short'].includes(side) ||
      !positiveMark(opened) || !positiveMark(now) || !positiveMark(mark?.price) ||
      !positiveMark(mark.time) || mark.time <= opened || mark.time > now || now - mark.time > 20 ||
      feed?.version !== '1.0.0' || !timestamp(feed.at) || feed.at > now || now - feed.at > 300 ||
      !Array.isArray(feed.sources) || feed.sources.length > publishers.size ||
      !feed.sources.every(p => publishers.has(p)) || new Set(feed.sources).size !== feed.sources.length ||
      !Array.isArray(feed.reports) || feed.reports.length > 256) return hold('News or mark unavailable');
  if (feed.sources.length < 2) return hold('News needs two healthy publishers');
  const reports = [];
  for (const r of feed.reports) {
    if (!r || !feed.sources.includes(r.source) || typeof r.id !== 'string' || !/^[a-f0-9]{24}$/.test(r.id) ||
        typeof r.asset !== 'string' || !/^(\*|[A-Z][A-Z0-9]{0,11})$/.test(r.asset) ||
        typeof r.kind !== 'string' || !Object.hasOwn(newsDirection, r.kind) ||
        (r.kind !== 'disputed' && (r.asset === '*') !== r.kind.startsWith('rate_')) ||
        !timestamp(r.published) || !timestamp(r.seen) || r.published > r.seen || r.seen > feed.at)
      return hold('News data rejected');
    if ((r.asset === symbol || r.asset === '*') && now - r.published <= 900 && r.published > opened)
      reports.push(r);
  }
  const adverse = side === 'long' ? -1 : 1;
  const relevant = reports.filter(r => newsDirection[r.kind] === adverse);
  if (!relevant.length) return hold('News · ' + feed.sources.length + ' feeds · ' +
    (reports.length ? 'no adverse event' : 'no new match'));
  if (reports.some(r => r.kind === 'disputed' || newsDirection[r.kind] === -adverse))
    return hold('Conflicting news · hold');
  // Use the earliest qualifying pair. A later copy cannot move the baseline.
  relevant.sort((a, b) => a.seen - b.seen || a.id.localeCompare(b.id));
  for (const b of relevant) {
    const a = relevant.find(r => r.seen <= b.seen && r.asset === b.asset && r.kind === b.kind &&
      r.source !== b.source && r.id !== b.id && Math.abs(r.published - b.published) <= 600);
    if (!a || mark.time <= b.seen) continue;
    const key = [symbol, side, opened, b.kind, a.id, b.id].join('/');
    const title = b.kind.replaceAll('_', ' ') + ' · ' + a.source + ' + ' + b.source;
    if (anchor?.key !== key || !positiveMark(anchor.price) || !positiveMark(anchor.time) ||
        anchor.time <= b.seen || anchor.time >= mark.time || mark.time - anchor.time > 300) {
      return { message: title + ' · watching price', anchor: { key, time: mark.time, price: mark.price } };
    }
    const move = adverse * (mark.price / anchor.price - 1);
    const exit = Number.isFinite(move) && move >= 0.005 - 1e-12;
    return { anchor, message: title + (exit ? ' · adverse move confirmed' : ' · watching price'),
      ...(exit && enabled === true ? { close: true, evidence: {
        key, title, reference: anchor.price, observed: anchor.time, price: mark.price, time: mark.time,
        expires: Math.min(a.published + 900, b.published + 900, feed.at + 300, anchor.time + 300, mark.time + 20),
      } } : {}) };
  }
  return hold('News · awaiting corroboration and a fresh mark');
}
