import { soltuiCall } from '../core/soltui.js';

// Only market and rule go to the paper service. It never receives a trading
// capability, wallet, order size or request to change a paper account.
export function signalReader(soltui) {
  return async ({ market, rule, planId, side, opened }) => {
    const request = { action: 'signal', market, strategy: rule };
    const reply = await soltuiCall({ soltui }, { command: 'paper.monitor', params: { request }, timeoutMs: 4000 });
    const s = reply.result;
    if (!reply.ok || reply.command !== 'paper.monitor' || s?.market !== market || s.id !== rule) {
      throw new Error('No current observation for the chosen strategy.');
    }
    const sign = side === 'long' ? 1 : side === 'short' ? -1 : null;
    const recovered = Number.isSafeInteger(opened) && Number.isSafeInteger(s.since) &&
      s.since > opened && s.since <= s.bar;
    const lost = sign && [-1, 0, 1].includes(s.current) ? s.current !== sign || recovered : null;
    return { ...s, eligible: s.eligible === true && s.planId === planId, lost };
  };
}

// Serialize only admission. Never queue stops or page permits behind an
// account read, and never let a delayed storage read undo a stop.
export function exclusiveSessions(storage, perps, classic) {
  let starting = null;
  const wrap = (session, other, otherKey) => session && ({
    async command(sender, args) {
      if (args.action !== 'start') {
        if (args.action === 'stop' && starting?.session === session &&
            starting.source === sender?.documentId) starting.cancelled = true;
        return session.command(sender, args);
      }
      if (starting || other.active()) throw new Error('A live strategy is already starting or active.');
      const request = starting = { session, source: sender?.documentId, cancelled: false };
      try {
        const saved = await storage.get(otherKey);
        if (request.cancelled) throw new Error('Start cancelled.');
        if (!saved || other.active() || saved[otherKey] !== undefined) {
          throw new Error('Check the existing live session and reconcile any outstanding orders first.');
        }
        return await session.command(sender, args);
      } finally {
        starting = null;
      }
    },
  });
  return {
    perpsLive: wrap(perps, classic, 'classicLiveCheckpoint'),
    classicLive: wrap(classic, perps, 'perpsLiveCheckpoint'),
    active: () => Boolean(starting || perps?.active() || classic?.active()),
    stop() {
      if (starting) starting.cancelled = true;
      for (const session of [perps, classic]) {
        if (session?.active()) void session.stop('Emergency stop, disarm or reset.');
      }
    },
  };
}
