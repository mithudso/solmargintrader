/**
 * Live watches that an extension reload would end.
 *
 * A reload closes every extension page, and the 1000x scalp window is what watches a live position's take profit and
 * stop loss and presses its Close. A position it watched stays open on Jupiter with nothing watching it (a side
 * agent's warning, 2026-11-29, after 0.42.0 auto-reloaded at 22:59 UTC under an open window). So a scalp window that
 * watches a live position, has an entry out or runs live Auto writes a heartbeat to chrome.storage.session every few
 * seconds, and the auto-reload (autoreload.js) waits while any heartbeat is fresh.
 *
 * A heartbeat that stops being renewed (the window closed, crashed or hung) goes stale and no longer holds an update
 * back: there is then nothing left that the reload could interrupt. Pure: callers pass the storage snapshot and the clock.
 */

export const LIVE_WATCH_PREFIX = 'liveWatch:';
// How often an open window renews its heartbeat, and how old one may be and still hold a reload back. Fresh is four
// beats, so one late write (a busy page, a slow storage call) never lets a reload through.
export const LIVE_WATCH_BEAT_MS = 5_000;
export const LIVE_WATCH_FRESH_MS = 20_000;
// Written by the service worker while an update waits for live watches to end; read by the scalp window's version badge.
export const UPDATE_WAITING_KEY = 'updateWaiting';
// The worker renews the marker once a minute while it waits; one older than this is from a wait that has ended.
export const UPDATE_WAITING_FRESH_MS = 3 * 60_000;

const finite = value => typeof value === 'number' && Number.isFinite(value);

/**
 * The fresh live-watch heartbeats in a chrome.storage.session snapshot. A heartbeat is fresh when it was written within
 * `freshMs` of now, either way (a clock step backwards must not make one look ancient, nor a far-future one immortal).
 * Returns [{ key, symbol, what, atMs }].
 */
export function freshLiveWatches(items, nowMs, freshMs = LIVE_WATCH_FRESH_MS) {
  if (!items || typeof items !== 'object' || !finite(nowMs)) return [];
  return Object.entries(items)
    .filter(([key, value]) => key.startsWith(LIVE_WATCH_PREFIX) && finite(value?.atMs) && Math.abs(nowMs - value.atMs) <= freshMs)
    .map(([key, value]) => ({ key, symbol: typeof value.symbol === 'string' ? value.symbol : null, what: typeof value.what === 'string' ? value.what : null, atMs: value.atMs }));
}

/** The update-waiting marker, when it is current: { to, watches, sinceMs, lastMs } or null. */
export function currentUpdateWaiting(marker, nowMs, freshMs = UPDATE_WAITING_FRESH_MS) {
  if (!marker || typeof marker !== 'object' || !finite(marker.lastMs) || !finite(nowMs)) return null;
  return Math.abs(nowMs - marker.lastMs) <= freshMs ? marker : null;
}
