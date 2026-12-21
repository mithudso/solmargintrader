/** One paper ledger for the portfolio and comparison bots, independent of the
 * workbench and ZEC Auto. Each fill and its accounting commit together. */
import {
  advancePortfolio, createPortfolio, portfolioActive, PORTFOLIO_ID, setPortfolioRunning,
} from './portfolio-engine.js';

export const PORTFOLIO_DB = 'solmargintrader-perps-portfolio';
const LEDGER = 'ledger';
const CACHE = 'candles';
const KEY = 'paper';

function open(database) {
  return new Promise((resolve, reject) => {
    const req = database.open(PORTFOLIO_DB, 1);
    let blocked = false;
    req.onupgradeneeded = () => {
      req.result.createObjectStore(LEDGER);
      req.result.createObjectStore(CACHE);
    };
    req.onerror = () => reject(req.error ?? new Error('Paper storage unavailable.'));
    req.onblocked = () => {
      blocked = true;
      reject(new Error('Close the older portfolio window to unlock paper storage.'));
    };
    req.onsuccess = () => {
      const db = req.result;
      if (blocked) { db.close(); return; }
      db.onversionchange = () => db.close();
      resolve(db);
    };
  });
}

function checked(state) {
  if (state?.version !== 1 || state.id !== PORTFOLIO_ID || typeof state.running !== 'boolean'
      || !Number.isSafeInteger(state.epoch) || state.epoch < 0 || !Number.isFinite(state.started)
      || !Number.isFinite(state.lastTick)) {
    throw new Error('Incompatible paper portfolio. Saved state has been preserved.');
  }
  return state;
}

// Only synchronous reducers run inside a transaction. Network reads happen
// between transactions, never under the ledger lock.
async function transact(database, mode, withCache, action) {
  if (!database) throw new Error('Paper storage unavailable.');
  const db = await open(database);
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(withCache ? [LEDGER, CACHE] : [LEDGER], mode,
        mode === 'readwrite' ? { durability: 'strict' } : undefined);
      let result, failure;
      tx.oncomplete = () => resolve(result);
      tx.onabort = () => reject(failure ?? tx.error ?? new Error('Paper portfolio transaction failed.'));
      const ledger = tx.objectStore(LEDGER);
      const req = ledger.get(KEY);
      req.onsuccess = () => {
        try {
          const current = req.result === undefined ? null : checked(req.result);
          const cache = withCache ? tx.objectStore(CACHE) : null;
          result = action(current, cache);
          if (mode === 'readwrite' && result !== null) ledger.put(checked(result), KEY);
        } catch (error) {
          failure = error;
          tx.abort();
        }
      };
    });
  } finally { db.close(); }
}

const seconds = () => Math.floor(Date.now() / 1000);

export function portfolioStore(database = globalThis.indexedDB, clock = seconds) {
  return {
    read: () => transact(database, 'readonly', false, state => state),

    control(running, expectedEpoch) {
      return transact(database, 'readwrite', false, state => {
        if (running === true && expectedEpoch === null && !state) return createPortfolio(clock());
        if (typeof running !== 'boolean' || !state || expectedEpoch !== state.epoch || state.running === running) {
          throw new Error('Paper controls changed. Refresh before trying again.');
        }
        return setPortfolioRunning(state, running, clock());
      });
    },

    async inputs() {
      // Cold worker activation must never create a trial or an empty database.
      if (!database || (database.databases && !(await database.databases()).some(d => d.name === PORTFOLIO_DB))) {
        return null;
      }
      return transact(database, 'readonly', true, (state, cache) => {
        if (!state || !portfolioActive(state) || (state.lastTick && clock() - state.lastTick < 15)) return null;
        const inputs = { state, candles: {} };
        const req = cache.getAll();
        req.onsuccess = () => {
          inputs.candles = Object.fromEntries(req.result.filter(row => typeof row?.symbol === 'string')
            .map(row => [row.symbol, row.history]));
        };
        return inputs;
      });
    },

    commit(expected, feeds, refreshed) {
      return transact(database, 'readwrite', true, (state, cache) => {
        const now = clock();
        // Another tick, a pause or a pause/resume pair invalidates this read.
        if (!state || state.started !== expected.started || state.epoch !== expected.epoch
            || state.lastTick !== expected.lastTick || !portfolioActive(state) || now <= state.lastTick) return null;
        const next = advancePortfolio(state, feeds, now);
        for (const row of refreshed) cache.put(row, row.symbol);
        return next;
      });
    },
  };
}

export const readPortfolio = () => portfolioStore().read();
export const controlPortfolio = (running, expectedEpoch) => portfolioStore().control(running, expectedEpoch);
