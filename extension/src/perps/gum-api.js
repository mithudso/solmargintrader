/** One port per operation. Only the worker can answer the native sign and
 * publish challenges. A disconnect is never a reason to submit again. */
const HOST = 'com.mitchhudson.solmargintrader_perps';
const VERSION = '1.1.1';

export const apiReasons = Object.freeze({
  gum_unverified: 'Could not verify the GUM account or order checks.',
  gum_disconnected: 'The local GUM host disconnected.',
  gum_timeout: 'The local GUM host timed out.',
  gum_host_unavailable: 'The local GUM host could not complete the request.',
  gum_read_unavailable: 'A GUM account or market read failed.',
  gum_trading_unavailable: 'GUM reports that trading is unavailable.',
  gum_stale_account: 'The GUM account checks took too long.',
  gum_signal_unavailable: 'The monitor could not verify a fresh signal.',
  gum_signal_changed: 'The reviewed signal or strategy settings changed.',
  gum_intent_expired: 'The quote or signal expired during the final checks.',
  gum_checkpoint_changed: 'The saved trade no longer matches this request.',
  gum_fee_changed: 'The GUM fee changed during the order check.',
  gum_plan_expired: 'The first GUM quote expired before the final check.',
  gum_plan_budget_changed: 'The updated price requires more margin for these lots.',
  gum_order_notional_cap_exceeded: 'The updated order exceeds the reviewed notional limit.',
  gum_order_limit_exceeded: 'The order exceeds a GUM market or margin limit.',
  gum_insufficient_depth: 'Insufficient GUM liquidity within the price limit.',
  gum_invalid_book: 'GUM order book prices or sizes could not be verified.',
  gum_plan_state_changed: 'Account or position details changed during the order check.',
  gum_account_changed: 'The GUM account or market binding changed.',
  gum_duplicate_intent: 'This request already exists in the GUM journal.',
  gum_missing_intent: 'No matching submission record in the local GUM journal.',
  gum_submission_requires_reconciliation: 'GUM submission unconfirmed. Checking the order history.',
  gum_permission_only: 'Submission permission granted. No GUM acknowledgment received.',
  gum_gap: 'Monitoring was delayed. Checking the original close without resubmitting.',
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
});

export const apiCode = result => typeof result?.error === 'string' && Object.hasOwn(apiReasons, result.error)
  ? result.error : 'gum_unverified';
export const apiIssue = result => apiReasons[apiCode(result)];

// Only before publication permission. A later tick checks the account,
// signal, quote and limits from scratch within the original review.
const transient = new Set(['gum_read_unavailable', 'gum_stale_market', 'gum_stale_account', 'gum_plan_expired',
  'gum_account_already_running', 'gum_insufficient_depth', 'gum_plan_budget_changed', 'gum_reference_changed',
  'gum_intent_expired', 'gum_signal_unavailable']);
export const canRecheck = code => transient.has(code);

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
      port.onDisconnect.addListener(() => { void runtime.lastError; end({ ok: false, error: 'gum_disconnected' }); });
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
      timer = setTimeout(() => end({ ok: false, error: 'gum_timeout' }), 16000);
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
