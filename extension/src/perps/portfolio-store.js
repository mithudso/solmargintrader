/** Each paper book has its own ledger key and atomic fill accounting. The
 * original 11 accounts retain their key and schema. Only candles are shared. */
import {
  advancePortfolio, createPortfolio, HYPE_RULES, portfolioActive, setPortfolioRunning,
} from './portfolio-engine.js';

export const PORTFOLIO_DB = 'solmargintrader-perps-portfolio';
const LEDGER = 'ledger';
const CACHE = 'candles';
const ledgerKey = rule => rule === null ? 'paper' : 'hype/' + rule;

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

function checked(state, rule) {
  if (state === undefined) return null;
  try {
    if (!state) throw new Error('Missing checkpoint');
    portfolioActive(state, rule); // Also validates paused books and the expected roster.
  } catch {
    throw new Error('Incompatible paper portfolio. Saved state has been preserved.');
  }
  return state;
}

function hypeStatus(books) {
  const trials = [], unavailable = [];
  for (const rule of HYPE_RULES) {
    try {
      const state = checked(books.get(rule), rule);
      if (state) trials.push(state);
    } catch { unavailable.push(rule); }
  }
  return { trials, unavailable };
}

// Read a snapshot of the requested keys. Writes always target exactly one
// validated book so a broken trial cannot roll back other accounts.
async function transact(database, mode, withCache, rules, action) {
  if (!database) throw new Error('Paper storage unavailable.');
  if (!rules.length || (mode === 'readwrite' && rules.length !== 1)) throw new Error('Invalid paper transaction.');
  const db = await open(database);
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(withCache ? [LEDGER, CACHE] : [LEDGER], mode,
        mode === 'readwrite' ? { durability: 'strict' } : undefined);
      let result, failure;
      tx.oncomplete = () => resolve(result);
      tx.onabort = () => reject(failure ?? tx.error ?? new Error('Paper portfolio transaction failed.'));
      const ledger = tx.objectStore(LEDGER);
      const books = new Map();
      for (const rule of rules) {
        const key = ledgerKey(rule);
        const req = ledger.get(key);
        req.onsuccess = () => {
          books.set(rule, req.result);
          if (books.size !== rules.length) return;
          try {
            const cache = withCache ? tx.objectStore(CACHE) : null;
            result = action(books, cache);
            if (mode === 'readwrite' && result !== null) ledger.put(checked(result, rule), key);
          } catch (error) {
            failure = error;
            tx.abort();
          }
        };
      }
    });
  } finally { db.close(); }
}

const seconds = () => Math.floor(Date.now() / 1000);

export function portfolioStore(database = globalThis.indexedDB, clock = seconds) {
  function control(rule, running, expectedEpoch) {
    return transact(database, 'readwrite', false, [rule], books => {
      const state = checked(books.get(rule), rule);
      if (running === true && expectedEpoch === null && !state) return createPortfolio(clock(), rule);
      if (typeof running !== 'boolean' || !state || expectedEpoch !== state.epoch || state.running === running) {
        throw new Error('Paper controls changed. Refresh before trying again.');
      }
      return setPortfolioRunning(state, running, clock(), rule);
    });
  }

  return {
    read: () => transact(database, 'readonly', false, [null], books => checked(books.get(null), null)),
    news(enabled, expectedEpoch) {
      return transact(database, 'readwrite', false, [null], books => {
        const state = checked(books.get(null), null);
        if (!state || state.epoch !== expectedEpoch || typeof enabled !== 'boolean')
          throw new Error('Refresh the paper account before changing news exits.');
        state.epoch++;
        state.newsExits = enabled;
        delete state.newsStatus;
        for (const bot of state.bots) delete bot.newsAnchor;
        return state;
      });
    },
    control: (running, expectedEpoch) => control(null, running, expectedEpoch),
    readHypeStatus: () => transact(database, 'readonly', false, HYPE_RULES, hypeStatus),
    async controlHypeTrial(rule, running, expectedEpoch) {
      if (!HYPE_RULES.includes(rule)) throw new Error('Unknown HYPE strategy.');
      return control(rule, running, expectedEpoch);
    },

    async inputs() {
      // Cold worker activation must never create a trial or an empty database.
      if (!database || (database.databases && !(await database.databases()).some(d => d.name === PORTFOLIO_DB))) {
        return null;
      }
      return transact(database, 'readonly', true, [null, ...HYPE_RULES], (books, cache) => {
        const now = clock();
        const due = (state, rule) => portfolioActive(state, rule) && now >= state.started &&
          (!state.lastTick || now - state.lastTick >= 15);
        const trials = hypeStatus(books).trials.filter(state => due(state, state.bots[0].rule));
        let state = null, error;
        try {
          const main = checked(books.get(null), null);
          if (due(main, null)) state = main;
        } catch (failure) {
          if (!trials.length) throw failure;
          error = failure;
        }
        if (!state && !trials.length) return null;
        const inputs = { state, trials, error, candles: {} };
        const req = cache.getAll();
        req.onsuccess = () => {
          inputs.candles = Object.fromEntries(req.result.filter(row => typeof row?.symbol === 'string')
            .map(row => [row.symbol, row.history]));
        };
        return inputs;
      });
    },

    commit(expected, feeds, refreshed, rule = null) {
      return transact(database, 'readwrite', true, [rule], (books, cache) => {
        const state = checked(books.get(rule), rule);
        const now = clock();
        // Another tick, a pause or a pause/resume pair invalidates this read.
        if (!state || state.id !== expected.id || state.started !== expected.started || state.epoch !== expected.epoch
            || state.lastTick !== expected.lastTick || !portfolioActive(state, rule) || now <= state.lastTick) return null;
        const next = advancePortfolio(state, feeds, now, rule);
        for (const row of refreshed) cache.put(row, row.symbol);
        return next;
      });
    },
  };
}

export const readPortfolio = () => portfolioStore().read();
export const controlPortfolio = (running, expectedEpoch) => portfolioStore().control(running, expectedEpoch);
export const readHypeStatus = () => portfolioStore().readHypeStatus();
export const controlHypeTrial = (rule, running, expectedEpoch) => portfolioStore().controlHypeTrial(rule, running, expectedEpoch);
