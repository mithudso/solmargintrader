/** Public GUM reads and the local ZEC paper ledger only. Nothing here starts a run. */
import { readMinutes, readSnapshot } from './market.js';
import { INTERVALS } from './strategies.js';
import { WORKBENCH_DB, openWorkbenchStore, paperMarketKey } from './workbench-store.js';
import { freshQuote, observePanelPaper as observePaper, zecAutoActive } from './workbench.js';

export const ZEC_AUTO_ALARM = 'zec-paper-auto-10x';
const KEY = paperMarketKey('GUM', 'ZEC');

async function existingStore() {
  const db = globalThis.indexedDB;
  if (!db || (db.databases && !(await db.databases()).some(item => item.name === WORKBENCH_DB))) return null;
  return openWorkbenchStore(db);
}

// Most runs only need a single request. Longer managed exits use the panel's
// 96-bar indicator history, in at most eight 12-hour pages with one deadline.
async function historyFor(account, time, minutes) {
  const end = Math.floor(time / 60) * 60;
  const start = Math.floor(time / account.step) * account.step - 21 * account.step;
  const policy = account.broker.position?.exitPolicy;
  const active = time > policy?.armedAt ? policy : policy?.priorSignal;
  const step = active?.signals?.step;
  const evaluate = Number.isInteger(step) && Object.hasOwn(INTERVALS, step)
    && Math.floor(time / step) * step > active.lastEvaluatedAt;
  const from = evaluate ? Math.min(start, end - 96 * step) : start;
  const signal = AbortSignal.timeout(8000);
  const history = [];
  // readMinutes validates and sorts the GUM rows. Take only a contiguous
  // closed suffix, never a current candle or a candle later than this mark.
  for (let to = end; to > from;) {
    const lower = Math.max(from, to - 43200);
    const rows = await minutes('ZEC', lower, to, signal);
    for (let i = rows.length - 1; i >= 0; i--) {
      const row = rows[i];
      if (row.time >= to) continue;
      if (row.time !== end - (history.length + 1) * 60 || row.partial || row.closed === false) return history.reverse();
      history.push({ ...row, closed: true });
      if (row.gapBefore) return history.reverse();
    }
    if (history.length * 60 !== end - lower) break;
    to = lower;
  }
  return history.reverse();
}

export function createZecRunner({
  openStore = existingStore, snapshot = readSnapshot, minutes = readMinutes,
  clock = () => Math.floor(Date.now() / 1000), makeId = () => crypto.randomUUID(),
} = {}) {
  async function tick() {
    const store = await openStore();
    if (!store) return;
    try {
      const account = (await store.getAccount(KEY))?.account;
      if (!zecAutoActive(account)) return;
      const { runId, autoHeartbeat } = account;
      // A cold worker may wake for a different alarm just after this one.
      const elapsed = clock() - autoHeartbeat;
      if (Number.isFinite(autoHeartbeat) && elapsed >= 0 && elapsed < 15) return;

      const feed = { snapshot: await snapshot('ZEC'), history: [], historyIssue: '' };
      const mark = freshQuote(feed, clock());
      if (!mark) return;
      if (mark.time > account.lastPoint) {
        try { feed.history = await historyFor(account, mark.time, minutes); }
        catch { feed.historyIssue = 'Candle history unavailable'; }
      }
      // The foreground may have paused, restarted or consumed this point while
      // the reads were in flight. Reconcile inside the same ledger transaction.
      await store.update(KEY, current => {
        const now = clock();
        if (!zecAutoActive(current) || current.runId !== runId || !freshQuote(feed, now)) return null;
        const update = observePaper(current, feed, now, makeId);
        if (!update && mark.time > current.lastPoint) return null;
        const result = update ?? { account: current, trades: [] };
        result.account.autoHeartbeat = now;
        return result;
      });
    } finally { store.close(); }
  }

  let pending;
  return () => pending ??= tick().finally(() => { pending = null; });
}

export const runZecAuto = createZecRunner();
