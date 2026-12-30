/** One port per operation. Only the worker can answer the native sign and
 * publish challenges. A disconnect is never a reason to submit again. */
const HOST = 'com.mitchhudson.solmargintrader_perps';
const VERSION = '1.1.0';

const reasons = {
  gum_unsupported_market: 'This contract has no verified GUM order route.',
  gum_insufficient_collateral: 'Insufficient free USDC in the GUM API account.',
  gum_below_minimum_order: 'Order is below the GUM minimum after fees and lot rounding.',
  gum_open_orders_or_unavailable: 'GUM reports an open order or an incomplete order list.',
  gum_account_already_running: 'Another process is using the GUM account.',
  gum_account_bound_to_another_inbox: 'This GUM account belongs to another strategy.',
  gum_pending_order: 'An earlier GUM order needs reconciliation.',
  gum_position_changed: 'The GUM position changed.',
  gum_disarmed_or_expired: 'GUM API execution is disabled or the order expired.',
  gum_order_cancelled: 'GUM cancelled the order without a fill.',
  gum_reference_changed: 'The order price changed since the latest signal.',
  gum_stale_market: 'GUM market data is stale.',
  gum_host_version: 'Update the local GUM API host.',
};

export const apiIssue = result => Object.hasOwn(reasons, result?.error) ? reasons[result.error]
  : 'Cannot verify the local GUM API account. Check the native host and trading permissions.';

export function createGumApi(runtime) {
  return (request, authorize) => new Promise(resolve => {
    let port, timer, finished = false, count = 0, busy = false;
    function end(result) {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      resolve(result);
      try { port?.disconnect(); } catch { /* already disconnected */ }
    }
    try {
      port = runtime.connectNative(HOST);
      port.onDisconnect.addListener(() => { void runtime.lastError; end(null); });
      port.onMessage.addListener(async data => {
        if (finished) return;
        if (busy) return end(null);
        if (!data?.authorize) {
          if (data?.ok === true && authorize && count !== 2) return end(null);
          return end(data);
        }
        if (!authorize || count >= 2 || !/^[a-f0-9]{32}$/.test(data.authorize)) return end(null);
        busy = true;
        try {
          if (!await authorize(++count) || finished) return end(null);
          busy = false;
          port.postMessage({ permit: data.authorize });
        } catch { end(null); }
      });
      timer = setTimeout(() => end(null), 16000);
      port.postMessage({ version: VERSION, ...request });
    } catch { end(null); }
  });
}

export function apiRequest(s, action) {
  return {
    action, session: s.apiSession, symbol: s.symbol, source: s.market ? 'monitor' : 'dashboard',
    entries: s.entries, number: Math.max(s.used, 1), collateral: s.collateral,
    ...(s.entryDays && { entryDays: s.entryDays, entryDeadline: s.entryDeadline, planId: s.planId }),
    ...(action === 'read' ? { pending: s.intent?.action } : {
      binding: s.wallet, address: s.plan.address, side: s.intent.side,
      reference: s.intent.price, expires: s.intent.expires,
      ...(action === 'close' && { entry: s.position.entryText, sizeBase: s.position.sizeBase }),
    }),
  };
}
