// Paper scenario only. The app's House rules can override the published terms.
// https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees.md
// https://docs.jup.ag/user-docs/trade/1000x/trading.md
import { quotePosition } from './scalp-model.js';

export const AGENT_PAYOUT = Object.freeze({ model: '1000x', leverage: 500, feeBps: 1, bufferBps: 4 });
export const AGENT_BUST_BP = 15;
const margin = 10_000_000n;
const brackets = [[3n * margin, 30_000n], [5n * margin, 40_000n], [7n * margin, 50_000n], [null, 60_000n]];

export function agentNet({ side, entry, exit }) {
  const prices = [entry, exit].map(x => Number.isFinite(x) ? Math.round(x * 1e8) : 0);
  if (!prices.every(x => Number.isSafeInteger(x) && x > 0) || !['long', 'short'].includes(side)) return null;
  const [open, mark] = prices.map(BigInt);
  const loss = side === 'long' ? open - mark : mark - open;
  // Conservatively assume liquidation as soon as the buffer is reached, even within the hold.
  if (loss * 10_000n >= open * BigInt(AGENT_BUST_BP)) return { percent: -100, liquidated: true };
  const { payout } = quotePosition({ margin, notional: 500n * margin, entry: open, mark, side,
    closeFeePpm: 100n, winFeeBrackets: brackets, maxWinMultiple: 10n });
  return { percent: Number(payout - margin) / 100_000, liquidated: false, capped: payout === 105_000_000n };
}
