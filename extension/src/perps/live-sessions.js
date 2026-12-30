/** One live Perps session per coin. Each has its own record, grant and Jupiter
 * tab, so an interrupted trade blocks only its own coin. A page can start, stop
 * and review sessions here. Every order rule stays in live-auto.js. */
import { CHECKPOINT, createPerpsAuto, hints } from './live-auto.js';
import { createOrderLog } from './order-log.js';

const PREFIX = CHECKPOINT + '.';
const COIN = /^[A-Z][A-Z0-9]{0,11}$/;
const running = s => ['starting', 'waiting', 'opening', 'holding', 'closing'].includes(s.phase);
// A session of the asking page leads, then an unresolved record, a session of
// another page and the result of an ended one.
const rank = s => running(s) ? s.owner === false ? 2 : 0 : s.phase === 'blocked' ? 1 : 3;

// A stop names a session, its coin or both. Without a name it means every one.
// A resumed session gets a new identifier, so its start is stopped by both.
export const stops = ({ id, symbol }, session) => Boolean(session) &&
  ((!id && !symbol) || (Boolean(id) && session.id === id) || (Boolean(symbol) && session.symbol === symbol));

export function createPerpsSessions({ grace = 1500, ...deps }) {
  const { storage, now = Date.now } = deps;
  const log = createOrderLog(storage, now, hints);
  // By storage key, oldest start first. The first key is the single record of
  // releases before 0.72. It keeps working in place and is never migrated.
  const sessions = new Map();
  let listed, admission;

  function open(key) {
    let session = sessions.get(key);
    if (!session) {
      session = createPerpsAuto({ ...deps, key, log,
        others: () => all().filter(other => other !== session) });
      sessions.set(key, session);
    }
    return session;
  }
  const all = () => [...sessions.values()];
  const legacy = open(CHECKPOINT);

  // Hidden tabs can run once a minute, exactly the lifetime of a cross.
  // A timer belongs only to this worker and cannot restore a saved grant.
  // The same busy flag, owner, stop and freshness checks govern both paths.
  let backup;
  function watchLiveSessions() {
    if (backup !== undefined || !all().some(s => s.live())) return;
    backup = setTimeout(() => {
      backup = undefined;
      for (const session of all()) void session.beat(true);
      watchLiveSessions();
    }, 10000);
  }

  // Only this worker writes the records, so one listing lasts for its lifetime.
  // Until it succeeds nothing can start, because a record could be missed.
  function ready() {
    return listed ??= storage.get(null).then(data => {
      for (const key of Object.keys(data)) if (key === CHECKPOINT || key.startsWith(PREFIX)) open(key).recall(data[key]);
    }).catch(error => {
      listed = undefined;
      throw error;
    });
  }

  async function status(sender, symbol) {
    await ready();
    const states = await Promise.all(all().reverse().map(s => s.command(sender, { action: 'status' })));
    const known = states.filter(s => s.phase !== 'off').sort((a, b) => rank(a) - rank(b));
    const shown = known.find(s => symbol && s.symbol === symbol) ?? known[0] ?? states.at(-1);
    // Strategy activity gets the full detail of one session and only names the others.
    return { ...shown, sessions: shown.attempts
      ? known.map(({ symbol, market, rule, phase }) => ({ symbol, market, rule, phase })) : known };
  }

  // An empty name is a record that identifies no coin. It could be any of them.
  async function holds(symbol) {
    await ready();
    return (await Promise.all(all().map(s => s.coin()))).some(coin => coin === symbol || coin === '');
  }

  // A stop has to reach a start that is still reading the saved records. The
  // session itself takes over cancellation as soon as its command begins.
  async function start(sender, args) {
    const request = admission = { document: sender?.documentId, symbol: args.symbol, id: args.id };
    try {
      if (args.exitOnly !== undefined) {
        const { session, state } = await find(sender, args.id);
        // Two records name one coin only after a return to an earlier release.
        const watched = state && all().some(s => s !== session && s.live()?.symbol === state.symbol);
        return request.cancelled || watched ? undefined : session.command(sender, args);
      }
      if (typeof args.symbol !== 'string' || !COIN.test(args.symbol)) throw new Error('Choose a Perps profile on this page.');
      if (await holds(args.symbol) || request.cancelled) return;
      const key = PREFIX + args.symbol;
      const session = open(key);
      // Status lists the newest start first.
      sessions.delete(key);
      sessions.set(key, session);
      return session.command(sender, args);
    } finally {
      if (admission === request) admission = null;
    }
  }

  // The session with this saved record. The first one refuses an unknown record.
  async function find(sender, id) {
    await ready();
    const states = await Promise.all(all().map(async session => ({ session, state: await session.command(sender, { action: 'status' }) })));
    return states.find(({ state }) => id && state.id === id) ?? { session: legacy };
  }

  async function command(sender, args) {
    const { action, id, symbol } = args;
    // A failed write may hold the entry that a recovery needs, also after its
    // session ended. Every message is a chance to repeat it.
    log.retry();
    // A dedicated Jupiter tab reaches its own session and nothing else.
    const own = all().find(s => Number.isInteger(sender?.tab?.id) && s.live()?.tab === sender.tab.id);
    if (own) {
      if (action === 'tick') for (const other of all()) if (other !== own) void other.beat();
      return own.command(sender, args);
    }
    if (action === 'start') {
      await start(sender, args);
      watchLiveSessions();
    } else if (action === 'clear') await (await find(sender, id)).session.command(sender, args);
    else if (action === 'stop' && legacy.serves(sender)) {
      // Each session checks that the asking page is its owner. Reading the saved
      // records cannot delay a stop. One that names no session stops nothing.
      if (admission?.document === sender.documentId && stops(args, admission)) admission.cancelled = true;
      await Promise.all(all().filter(s => stops(args, s.live()) || stops(args, s.starting())).map(s => s.command(sender, args)));
    } else if (action === 'tick' && legacy.serves(sender)) {
      // One frozen tab must not delay the reply or the next check of the others.
      let timer;
      await Promise.race([Promise.all(all().map(s => s.beat())), new Promise(done => { timer = setTimeout(done, grace); })]);
      clearTimeout(timer);
    } else if (action !== 'status') return legacy.command(sender, args);
    return status(sender, symbol);
  }

  function stop(reason) {
    if (admission) admission.cancelled = true;
    return Promise.all(all().filter(s => s.active()).map(s => s.stop(reason)));
  }

  return { command, holds, stop, active: () => Boolean(admission) || all().some(s => s.active()) };
}
