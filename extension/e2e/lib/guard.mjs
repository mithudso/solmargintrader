/**
 * What the e2e harness may ask the extension to do.
 *
 * The harness drives the real service worker through `chrome.runtime.sendMessage`.
 * It must never arm the extension, change its mode, create a key or cancel an
 * order, so every message goes through this allowlist first. A name that is not
 * listed is refused before it leaves the harness, which makes "the e2e never
 * arms" a property of the code rather than of the current checks.
 */

export const ALLOWED_MESSAGES = Object.freeze([
  // read-only inspection
  'status',
  'controlRoomStatus',
  'zecSnapshot',
  'zecAdvisories',
  'getConfig',
  'getLimits',
  'levels',
  'capital',
  'price',
  'plan',
  'pnl',
  'data',
  'exportCsv',
  'venueInfo',
  // Market reads: read-only, and the harness blocks their network, so they
  // can only fail cleanly. overview and getPrefs read storage.
  'getPrefs',
  'holdings',
  'pools',
  'swapTokens',
  'swapQuote',
  'overview',
  // A tick on a disarmed extension returns `not-armed` and places nothing.
  'tick',
  // Stores a canary string so the secrets checks can prove it never leaks.
  'setApiKey',
  // The soltui bridge. soltuiCommands is a listing. soltuiCall can run ANY soltui
  // command, so it is allowed only through assertSoltuiCallAllowed below.
  'soltuiSession', // dashboard lease only; never dispatches a TUI action
  'soltuiCommands',
  'soltuiCall',
]);

export const FORBIDDEN_MESSAGES = Object.freeze([
  // Starting local servers and opening their tab use a separate isolated availability gate.
  'controlRoomStart',
  'controlRoomOpen',
  // Window creation needs a separate trusted-gesture/lifetime browser probe.
  'openLiveWindow',
  'jupiterIndicatorWindow',
  // Opens a window and can relay one Close click to a page; tools/1000x-scalp-e2e.mjs is its own gate.
  'jupiterScalpWindow',
  // Only the isolated Perps ticket fixture may stage a manual Jupiter draft.
  'reviewPerpsTrade',
  // Only the isolated Perps fixture may exercise live automation controls.
  'perpsLiveAuto',
  'classicLiveAuto',
  // Delegated controls require the separate isolated paper-manager gate.
  'browserManagerSnapshot',
  'browserManagerPoll',
  // A separate Chrome/native-host probe tests advisory writes.
  'zecAdvice',
  'zecBridge',
  'arm',
  'disarm',
  'kill',
  'clearKill',
  'setConfig',
  'setLimits',
  'createSessionKey',
  'cancelOrder',
  'resolveIntent',
  'reset',
  // Write extension storage (preferences, the stored scan, acknowledgements).
  'setPrefs',
  'scanAlerts',
  'ackAlerts',
]);

/** Throws unless `type` is an allowlisted message name. */
export function assertAllowedMessage(type) {
  if (!ALLOWED_MESSAGES.includes(type)) {
    throw new Error(`e2e harness refuses to send "${type}": not on the read-only allowlist`);
  }
  return type;
}

/** Throws if a page in the harness ever shows the extension armed. */
export function assertDisarmed(runtime, where) {
  if (runtime?.armed !== false) {
    throw new Error(`e2e invariant broken at ${where}: runtime.armed is ${JSON.stringify(runtime?.armed)}`);
  }
}

/** Positive completion evidence for the separately authorized paper gate. */
export function assertPaperExecutionTick(tick) {
  if (tick?.mode !== 'dry-run' || !(tick.price > 0) || !Number.isFinite(tick.price)
      || !Array.isArray(tick.errors) || tick.errors.length || !tick.pnl
      || !Array.isArray(tick.placed) || !tick.placed.length
      || !Array.isArray(tick.skipped) || tick.skipped.some(item => item.reason === 'not-armed')) {
    throw new Error('Paper tick did not complete a successful permitted plan and simulated placement');
  }
  return tick;
}

/**
 * soltuiCall can reach every soltui command, including ones that change state on
 * a real-money system. The harness may only call a command that soltui itself
 * lists as read_only and not requires_confirm, and never passes a confirm.
 *
 * @param {string} command  the soltui registry name to call
 * @param {object} params   the params it would send
 * @param {Array<object>} listing  the `result` of the soltuiCommands envelope
 */
export function assertSoltuiCallAllowed(command, params, listing) {
  const entry = Array.isArray(listing) ? listing.find((c) => c?.name === command) : undefined;
  if (!entry) throw new Error(`e2e harness refuses soltuiCall "${command}": soltui does not list it`);
  if (entry.read_only !== true || entry.requires_confirm !== false) {
    throw new Error(`e2e harness refuses soltuiCall "${command}": it is not a read-only command`);
  }
  if (params && Object.hasOwn(params, 'confirm')) {
    throw new Error(`e2e harness refuses soltuiCall "${command}": it never sends confirm`);
  }
  return entry;
}
