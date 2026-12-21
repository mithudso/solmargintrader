import { planPosition, carryCost, MARKETS } from './model.js';
import { RULE_BY_ID } from './portfolio-signals.js';

const MAX_AGE = 30000;
const CONSUMED = 'perpsLastDraftTime';

function destination({ symbol, side, collateral }) {
  if (!Object.hasOwn(MARKETS, symbol) || typeof symbol !== 'string' || !['long', 'short'].includes(side)
      || typeof collateral !== 'string' || !/^(?:0|[1-9]\d{0,2})(?:\.\d{1,2})?$/.test(collateral)
      || Number(collateral) <= 0 || Number(collateral) > 100) {
    throw new Error('Choose a direction and enter 0.01–100.00 USDC with at most two decimals.');
  }
  return 'https://jup.ag/perps/' + side + '/USDC-' + symbol;
}

// A public estimate for the review screen only. Only the owner's explicit
// direction and collateral cross to the form. Jupiter supplies the real quote.
export function estimateTicket(fields, snapshot, now) {
  destination(fields);
  const { symbol, side, collateral, rule } = fields;
  const strategy = RULE_BY_ID.get(rule);
  const { time, price } = snapshot?.mark ?? {};
  const terms = snapshot?.[side], market = MARKETS[symbol];
  if (!strategy || !Number.isFinite(time) || time <= 0 || !Number.isSafeInteger(now) || now <= 0
      || time * 1000 < now - 20000 || time * 1000 > now + 5000 || terms?.venue !== market.venue
      || !Number.isFinite(terms.max) || terms.max < 10 || !(terms.baseBps > 0) || !(terms.maintenanceBps > 0)
      || (market.venue === 'JLP' && (terms.feed !== market.feed || terms.mint !== market.mint
        || terms.impactStep !== market.impactStep || !(terms.maxImpactBps > 0)))) {
    throw new Error('A current mark and venue terms are required.');
  }
  const position = planPosition({
    sizing: 'collateral', amount: Number(collateral), leverage: 10, tp: strategy.tp, sl: strategy.sl,
    slippageBps: 2, additiveBps: 0, networkUsd: 0.01,
  }, terms, price, side === 'long' ? 1 : -1);
  const carry = carryCost(position, time, time + 3600, price);
  if (!Number.isFinite(position.liquidation) || !Number.isFinite(carry)) throw new Error('Invalid trade estimate.');
  return {
    request: { symbol, side, collateral, observed: Math.min(now, Math.floor(time * 1000)) },
    price, position, carry,
    expires: Math.min(now, Math.floor(time * 1000)) + MAX_AGE,
  };
}

// Chrome only, no exchange client, signer or trading-store dependency. A
// single-use time fence survives service-worker eviction without storing size.
export function createTicketRelay({ runtime, storage, tabs, now = Date.now,
  wait = ms => new Promise(resolve => setTimeout(resolve, ms)) }) {
  let busy = false;
  return async (sender, { symbol, side, collateral, observed }) => {
    if (busy || sender?.id !== runtime.id || sender.frameId !== 0 || !Number.isInteger(sender.tab?.id)
        || !sender.tab.active || sender.url?.split('#')[0] !== runtime.getURL('src/perps/portfolio.html')) {
      throw new Error('Use the active Perps 10× dashboard for one ticket at a time.');
    }
    const url = destination({ symbol, side, collateral });
    const fresh = () => {
      const age = now() - observed;
      return Number.isSafeInteger(observed) && observed > 0 && age >= 0 && age < MAX_AGE;
    };
    busy = true;
    try {
      const { [CONSUMED]: last = 0 } = await storage.get(CONSUMED);
      if (!Number.isSafeInteger(last) || last < 0 || !fresh() || observed <= last)
        throw new Error('Review a fresh ticket before continuing.');
      await storage.set({ [CONSUMED]: observed });
      const source = await tabs.get(sender.tab.id);
      if (!source.active || source.pendingUrl || (source.url && source.url.split('#')[0] !== sender.url.split('#')[0])
          || !fresh()) throw new Error('The ticket changed or expired.');
      const created = await tabs.create({ active: true, windowId: source.windowId, url });
      // Wait for the isolated script, never retry a dispatched message.
      for (let i = 0; i < 50 && fresh(); i++) {
        const tab = await tabs.get(created.id);
        if (!tab.active || (tab.url && tab.url !== url)) break;
        if (tab.status === 'complete' && !tab.pendingUrl && fresh()) {
          const result = await tabs.sendMessage(created.id, {
            type: 'perpsManualDraft', symbol, side, collateral, expires: observed + MAX_AGE,
          }, { frameId: 0 });
          return { staged: result?.staged === true };
        }
        await wait(200);
      }
      return { staged: false };
    } finally {
      busy = false;
    }
  };
}
