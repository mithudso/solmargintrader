import test from 'node:test';
import assert from 'node:assert/strict';

import { readCrowd, crowdLean, crowdRow, CrowdHistory, CROWD_TOP, CROWD_STALE_MS } from '../src/1000x/crowd.js';
import { veryStrong, VeryStrongScore, shapeWindowFor, turnRead } from '../src/1000x/very-strong.js';

const T = 1_795_949_356;
// One position as yolo-api.jup.ag/positions sends it: prices scaled by 1e12, USDC by 1e6.
const pos = (market, side, leverage, upnl, extra = {}) => ({ address: 'a', owner: 'o', positionId: '1', market, side, leverage, margin: '10000000',
  notional: String(10_000_000 * leverage), entryPrice: '69292932270000', openedAt: String(T - 60), markPrice: '69292932270000', unrealizedPnl: String(Math.round(upnl * 1e6)), liquidatable: false, ...extra });
const payload = positions => ({ updatedAt: String(T), markets: [{ market: 'SOL', positions: positions.length, longNotional: '367948146500', shortNotional: '121458076000' }, { market: 'BTC', positions: 1 }], positions });

test('the top ten are the coin\'s open positions with the highest unrealized PnL, counted by side and leverage', () => {
  const rows = [
    ...Array.from({ length: 8 }, (_, i) => pos('SOL', 'long', i < 5 ? 1000 : 500, 10 + i)),
    ...Array.from({ length: 4 }, (_, i) => pos('SOL', 'short', i === 0 ? 800 : 1000, 30 + i)),
    pos('SOL', 'long', 1000, -50), pos('BTC', 'short', 1000, 999),
  ];
  const crowd = readCrowd(payload(rows), 'SOL');
  assert.equal(crowd.ok, true);
  assert.equal(crowd.updatedMs, T * 1000);
  assert.equal(crowd.top.length, CROWD_TOP);
  assert.deepEqual(crowd.top.map(row => row.upnl).slice(0, 4), [33, 32, 31, 30], 'best first; BTC is not SOL');
  // Top ten: the four shorts (30 to 33) and the six best longs (12 to 17): 1000x longs at 12..14, 500x at 15..17.
  assert.deepEqual(crowd.counts, { n: 10, long: 6, short: 4, x1000: 6, x500: 3, other: 1, longShare: 0.6 });
  assert.deepEqual({ n: crowd.all.n, long: crowd.all.long, short: crowd.all.short }, { n: 13, long: 9, short: 4 });
  assert.equal(crowd.all.longNotional, 367948.1465);
  assert.equal(crowd.top[0].entry, 69.29293227, 'prices are scaled by 1e12');
});

test('a payload that cannot be read is refused, and one bad row of the coin refuses the ranking', () => {
  assert.equal(readCrowd(null, 'SOL').ok, false);
  assert.equal(readCrowd({ positions: [] }, 'SOL').ok, false);
  assert.equal(readCrowd({ ...payload([]), updatedAt: 'x' }, 'SOL').ok, false);
  assert.equal(readCrowd(payload([pos('SOL', 'long', 1000, 1), pos('SOL', 'up', 1000, 2)]), 'SOL').reason, 'a position could not be read');
  assert.equal(readCrowd(payload([pos('SOL', 'long', 1000, 1, { unrealizedPnl: 'n/a' })]), 'SOL').ok, false);
  assert.equal(readCrowd(payload([pos('BTC', 'long', 1000, 1, { side: 'x' })]), 'SOL').ok, true, 'another coin\'s bad row does not matter');
  const empty = readCrowd(payload([]), 'SOL');
  assert.deepEqual(empty.counts, { n: 0, long: 0, short: 0, x1000: 0, x500: 0, other: 0, longShare: null });
});

test('the crowd leans when six of ten are one side, and not on a stale read or too few positions', () => {
  const lean = (longs, shorts) => crowdLean(readCrowd(payload([...Array.from({ length: longs }, (_, i) => pos('SOL', 'long', 1000, i)), ...Array.from({ length: shorts }, (_, i) => pos('SOL', 'short', 1000, i))]), 'SOL'), T * 1000);
  assert.equal(lean(6, 4), 'up');
  assert.equal(lean(4, 6), 'down');
  assert.equal(lean(5, 5), null);
  assert.equal(lean(2, 0), null, 'fewer than three is no crowd');
  const crowd = readCrowd(payload([pos('SOL', 'long', 1000, 1), pos('SOL', 'long', 1000, 2), pos('SOL', 'long', 1000, 3)]), 'SOL');
  assert.equal(crowdLean(crowd, T * 1000 + CROWD_STALE_MS), 'up');
  assert.equal(crowdLean(crowd, T * 1000 + CROWD_STALE_MS + 1), null, 'stale');
});

test('every server update is one row, as the window keeps it and the recorder writes it', () => {
  const crowd = readCrowd(payload([pos('SOL', 'long', 1000, 5), pos('SOL', 'short', 500, 3)]), 'SOL');
  assert.deepEqual(crowdRow(crowd, 42), { r: 42, t: T * 1000, top: 2, long: 1, short: 1, x1000: 1, x500: 1, other: 0, open: 2, openLong: 1, openShort: 1,
    longNotional: 367948.1465, shortNotional: 121458.076, topUpnl: [5, 3], topSide: ['L', 'S'], topLeverage: [1000, 500] });
  const history = new CrowdHistory();
  assert.equal(history.add(crowd, 1), true);
  assert.equal(history.add(crowd, 2), false, 'the same update again');
  assert.equal(history.add({ ok: false }, 3), false);
  assert.equal(history.length, 1);
  assert.equal(history.last().t, T * 1000);
});

// Very strong ---------------------------------------------------------------------------------------------------------

const strongUp = { ready: true, tier: 'strong', direction: 'up' };
const slopes = (v5, v10) => [{ window: 5, ready: true, slopeVote: v5 }, { window: 10, ready: true, slopeVote: v10 }, { window: 20, ready: true, slopeVote: -1 }];
const shapes = (window, direction) => [{ window, shape: 'x', direction }];
const longCrowd = () => readCrowd(payload(Array.from({ length: 10 }, (_, i) => pos('SOL', 'long', 1000, i))), 'SOL');

test('Very strong needs a strong call with both short slopes, the shape over the timeframe and the crowd all agreeing', () => {
  const now = T * 1000, base = { call: strongUp, slopes: slopes(1, 1), shapes: shapes(30, 'up'), crowd: longCrowd(), timeframe: 30, nowMs: now };
  assert.deepEqual({ ...veryStrong(base), parts: undefined }, { direction: 'up', agree: 5, of: 5, parts: undefined });
  assert.equal(veryStrong({ ...base, slopes: slopes(1, 0) }).direction, null, 'a flat 10 s slope');
  assert.equal(veryStrong({ ...base, slopes: slopes(1, 0) }).agree, 4);
  assert.equal(veryStrong({ ...base, shapes: shapes(30, null) }).direction, null, 'a range is not agreement');
  assert.equal(veryStrong({ ...base, shapes: shapes(20, 'up') }).direction, null, 'the shape is read over the timeframe');
  assert.equal(veryStrong({ ...base, crowd: null }).direction, null, 'no crowd read takes it away');
  assert.equal(veryStrong({ ...base, nowMs: now + CROWD_STALE_MS + 1 }).direction, null, 'nor does a stale one');
  assert.equal(veryStrong({ ...base, call: { ...strongUp, tier: 'lean' } }).agree, 0, 'only a strong call can be very strong');
  assert.deepEqual(veryStrong(base).parts.map(part => part.key), ['call', 'slope5', 'slope10', 'shape', 'crowd']);
  assert.equal(shapeWindowFor(30), 30);
  assert.equal(shapeWindowFor(45), 30);
  assert.equal(shapeWindowFor(3), 5);
});

test('each Very strong call that begins is scored from the call and from the entry; a run counts once', () => {
  const score = new VeryStrongScore();
  const bar = (time, close) => ({ time, close });
  // Up at 100 s: price rises in the first 5 s, then falls back. From the call it is right; from the 5 s entry it is wrong.
  score.observe(bar(100, 10), 'up', 30, 5);
  score.observe(bar(101, 10.1), 'up', 30, 5);
  score.observe(bar(105, 10.4), null, 30, 5);
  score.observe(bar(110, 10.2), 'down', 30, 5);
  assert.equal(score.stats().waiting, 2);
  score.observe(bar(130, 10.2), null, 30, 5);
  assert.deepEqual(score.stats().call, { hit: 1, miss: 0, flat: 0, n: 1, rate: 1 });
  assert.equal(score.stats().entry.n, 0, 'the entry clock settles 5 s later');
  score.observe(bar(135, 10.3), null, 30, 5);
  assert.deepEqual(score.stats().entry, { hit: 0, miss: 1, flat: 0, n: 1, rate: 0 }, 'entered at 10.4, 10.3 thirty seconds on');
  // The down call from 110: the first bar at or after its entry time (115) is 130, at 10.2; scored at 145 on the entry clock.
  score.observe(bar(140, 10.0), null, 30, 5);
  assert.deepEqual(score.stats().call, { hit: 2, miss: 0, flat: 0, n: 2, rate: 1 });
  score.observe(bar(145, 10.0), null, 30, 5);
  assert.deepEqual(score.stats().entry, { hit: 1, miss: 1, flat: 0, n: 2, rate: 0.5 });
  assert.equal(score.stats().waiting, 0);
  score.observe(bar(150, 10), 'up', 30, 0);
  score.reset();
  assert.equal(score.stats().waiting, 0, 'a feed break drops what was waiting');
  assert.equal(score.stats().call.n, 2, 'and keeps the counts');
});

test('Turn: a strong call against the slope before it, out of a range, or out of a V in its last third', () => {
  const slopes30 = vote => [{ window: 30, ready: true, slopeVote: vote }];
  const shape = (window, name, position = 0.5) => ({ window, shape: name, position });
  const base = { call: strongUp, slopes: slopes30(1), shapes: [shape(30, 'trend_up')], priorSlopeVote: 1 };
  assert.deepEqual(turnRead(base), { direction: null, reasons: [], best: false }, 'an extension is not a turn');
  assert.deepEqual(turnRead({ ...base, call: { ...strongUp, tier: 'lean' }, slopes: slopes30(-1) }).direction, null, 'only a strong call');
  assert.deepEqual(turnRead({ ...base, slopes: slopes30(-1) }).reasons, ['the 30 s slope is against it']);
  assert.deepEqual(turnRead({ ...base, priorSlopeVote: -1 }).reasons, ['the 30 s before the last 10 went the other way']);
  assert.deepEqual(turnRead({ ...base, shapes: [shape(30, 'range')] }).reasons, ['it comes out of a 30 s range']);
  assert.equal(turnRead({ ...base, shapes: [shape(30, 'compression')] }).direction, 'up');
  // A V in its last third: top third for an up call; a V lower down is not one.
  assert.deepEqual(turnRead({ ...base, shapes: [shape(10, 'v_rebound', 0.8), shape(30, 'trend_up'), shape(60, 'v_rebound', 0.9)] }).reasons, ['a V in its last third over 10, 60 s']);
  assert.equal(turnRead({ ...base, shapes: [shape(10, 'v_rebound', 0.5)] }).direction, null);
  // The mirror for a down call: an inverted V in its bottom third.
  const down = { call: { ...strongUp, direction: 'down' }, slopes: slopes30(-1), shapes: [shape(30, 'inverted_v', 0.2)], priorSlopeVote: 1 };
  assert.deepEqual(turnRead(down), { direction: 'down', reasons: ['the 30 s before the last 10 went the other way', 'a V in its last third over 30 s'], best: true });
  assert.equal(turnRead({ ...down, shapes: [shape(30, 'v_rebound', 0.2)] }).best, false, 'a V the wrong way round');
  assert.equal(turnRead({ ...down, priorSlopeVote: null }).best, false, 'no prior slope yet');
});
