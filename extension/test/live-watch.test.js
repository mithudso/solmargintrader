import test from 'node:test';
import assert from 'node:assert/strict';

import { freshLiveWatches, currentUpdateWaiting, LIVE_WATCH_PREFIX, LIVE_WATCH_BEAT_MS, LIVE_WATCH_FRESH_MS, UPDATE_WAITING_FRESH_MS } from '../src/core/live-watch.js';

const NOW = 1_800_000_000_000;

test('a heartbeat holds a reload back only while it is fresh, and only under its own prefix', () => {
  assert.ok(LIVE_WATCH_FRESH_MS >= 3 * LIVE_WATCH_BEAT_MS, 'one late beat must not let a reload through');
  const items = {
    [`${LIVE_WATCH_PREFIX}a`]: { atMs: NOW - 4_000, symbol: 'SOL', what: 'a take profit or stop loss' },
    [`${LIVE_WATCH_PREFIX}b`]: { atMs: NOW - LIVE_WATCH_FRESH_MS - 1, symbol: 'ZEC', what: 'live Auto' },
    [`${LIVE_WATCH_PREFIX}c`]: { atMs: NOW + 1_000, symbol: 'HYPE', what: 'an entry' },
    [`${LIVE_WATCH_PREFIX}d`]: { atMs: NOW + 10 * 60_000 },
    [`${LIVE_WATCH_PREFIX}e`]: { atMs: 'soon' },
    scalpWindows: { atMs: NOW },
  };
  assert.deepEqual(freshLiveWatches(items, NOW).map(w => [w.key, w.symbol, w.what]),
    [[`${LIVE_WATCH_PREFIX}a`, 'SOL', 'a take profit or stop loss'], [`${LIVE_WATCH_PREFIX}c`, 'HYPE', 'an entry']],
    'stale, far-future, malformed and foreign keys do not count');
  for (const bad of [null, undefined, 'x', 7]) assert.deepEqual(freshLiveWatches(bad, NOW), []);
  assert.deepEqual(freshLiveWatches(items, NaN), []);
});

test('the update-waiting marker is shown only while the worker keeps renewing it', () => {
  const marker = { to: 'abcdef012345', watches: 1, sinceMs: NOW - 600_000, lastMs: NOW - 60_000 };
  assert.deepEqual(currentUpdateWaiting(marker, NOW), marker);
  assert.equal(currentUpdateWaiting({ ...marker, lastMs: NOW - UPDATE_WAITING_FRESH_MS - 1 }, NOW), null, 'a wait that ended');
  for (const bad of [null, undefined, {}, { lastMs: 'x' }]) assert.equal(currentUpdateWaiting(bad, NOW), null);
});
