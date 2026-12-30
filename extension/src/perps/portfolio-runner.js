/** Acquire one public observation per market for every strategy in the
 * portfolio. Only a previously started paper run can trigger these reads. */
import { readPositionNews } from './position-news.js';
import { readMinutes, readSnapshot } from './market.js';
import { SYMBOLS } from './portfolio-signals.js';
import { portfolioStore } from './portfolio-store.js';

const positive = n => Number.isFinite(n) && n > 0;

function complete(rows, start, end) {
  if (!Array.isArray(rows) || rows.length !== (end - start) / 60) return false;
  for (const [i, row] of rows.entries()) {
    if (row?.time !== start + i * 60 || row.closed === false || row.partial || (i && row.gapBefore)
        || ![row.open, row.high, row.low, row.close].every(positive)
        || row.high < Math.max(row.open, row.close, row.low) || row.low > Math.min(row.open, row.close)) return false;
  }
  return true;
}

async function observe(symbol, cached, signal, snapshot, minutes, clock) {
  let quote;
  try { quote = await snapshot(symbol, signal); }
  catch { return { issue: 'Market mark or terms unavailable.' }; }
  const now = clock();
  const time = quote?.mark?.time;
  if (!positive(time) || !positive(quote.mark.price) || time < now - 20 || time > now + 5) {
    return { issue: 'Market mark is stale or invalid.' };
  }

  // Each of the two cadences needs 32 complete periods. At most 490
  // contiguous native minutes span both, including misaligned boundaries.
  const ten = Math.floor(time / 600) * 600;
  const fifteen = Math.floor(time / 900) * 900;
  const start = fifteen - 32 * 900;
  const end = Math.max(ten, fifteen);
  if (complete(cached, start, end)) return { snapshot: quote, history: cached };
  try {
    const rows = await minutes(symbol, start, end, signal);
    if (complete(rows, start, end)) {
      return { snapshot: quote, history: rows.map(row => ({ ...row, closed: true })) };
    }
  } catch { /* Keep price exits available. Failed windows are never cached. */ }
  return { snapshot: quote, history: [], historyIssue: 'Waiting for complete market candles.' };
}

export function createPortfolioRunner({
  snapshot = readSnapshot, minutes = readMinutes, news = readPositionNews,
  clock = () => Math.floor(Date.now() / 1000), store = () => portfolioStore(globalThis.indexedDB, clock),
} = {}) {
  async function tick() {
    const ledger = store();
    const inputs = await ledger.inputs();
    if (!inputs) return null;
    // One deadline under Chrome's worker lifetime. An unavailable symbol
    // cannot discard healthy quotes or cause a previous price to be reused.
    const signal = AbortSignal.timeout(14000);
    const symbols = inputs.state ? SYMBOLS : ['HYPE'];
    // Start the local cache read alongside market data, never await it.
    if (inputs.state?.newsExits) news();
    const observations = await Promise.all(symbols.map(async symbol => [
      symbol, await observe(symbol, inputs.candles[symbol], signal, snapshot, minutes, clock),
    ]));
    const refreshed = [];
    for (const [symbol, { history }] of observations) {
      if (history?.length && history !== inputs.candles[symbol]) refreshed.push({ symbol, history });
    }
    // The engine checks freshness again at commit using the current clock.
    // Give every due book the same marks. Write the shared cache once, and
    // finish healthy commits before surfacing any individual write failure.
    const feeds = Object.fromEntries(observations);
    if (inputs.state?.newsExits) {
      const reports = news();
      for (const feed of Object.values(feeds)) feed.news = reports;
    }
    const writes = [];
    if (inputs.state) writes.push(ledger.commit(inputs.state, feeds, refreshed));
    for (const trial of inputs.trials ?? []) {
      writes.push(ledger.commit(trial, feeds, writes.length ? [] : refreshed, trial.bots[0].rule));
    }
    const receipts = await Promise.allSettled(writes);
    const failure = inputs.error ?? receipts.find(r => r.status === 'rejected')?.reason;
    if (failure) throw failure;
    return receipts[0].value;
  }
  let pending;
  return () => pending ??= tick().finally(() => { pending = null; });
}

export const runPortfolio = createPortfolioRunner();
