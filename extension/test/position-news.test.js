import test from 'node:test';
import assert from 'node:assert/strict';
import { positionNews } from '../src/core/risk.js';
import { createNewsReader } from '../src/perps/position-news.js';

const t = 1800000000;
const sources = ['coindesk', 'decrypt', 'cnbc'];
const reports = sources.slice(0, 2).map((source, i) => ({
  source, asset: 'SOL', kind: 'halt', id: String(i).repeat(24), published: t - 120 + i, seen: t - 30,
}));
const feed = { version: '1.0.0', at: t - 20, sources, reports };
const first = { symbol: 'SOL', side: 'long', opened: t - 300, mark: { price: 100, time: t }, now: t, enabled: true };
const second = { ...first, now: t + 5, mark: { price: 99, time: t + 5 }, anchor: positionNews(feed, first).anchor };

test('news gates distinguish the first observed mark, long losses, short losses and favorable moves', () => {
  assert.equal(positionNews(feed, first).close, undefined);
  assert.equal(positionNews(feed, second).close, true);
  for (const [price, close] of [[99.51, false], [99.5, true], [101, false], [NaN, false], [0, false]]) {
    assert.equal(Boolean(positionNews(feed, { ...second, mark: { price, time: t + 5 } }).close), close);
  }
  for (const [kind, asset] of [['etf_approved', 'SOL'], ['rate_cut', '*']]) {
    const good = { ...feed, reports: reports.map(r => ({ ...r, kind, asset })) };
    const short = { ...first, side: 'short' };
    const { anchor } = positionNews(good, short);
    assert.equal(positionNews(good, { ...second, side: 'short', anchor, mark: { price: 100.5, time: t + 5 } }).close, true);
    assert.equal(positionNews(good, { ...second, side: 'short', anchor }).close, undefined);
    assert.equal(positionNews(good, second).close, undefined);
  }
});

test('a missing, duplicate, conflicting, stale or malformed observation cannot close a position', () => {
  for (const invalid of [null, {}, { ...feed, version: 'bad' }, { ...feed, sources: ['decrypt'] },
    { ...feed, at: t + 6 }, { ...feed, at: t - 301 }, { ...feed, reports: [reports[0]] },
    ...[{ id: reports[0].id }, { source: reports[0].source }, { asset: 'ETH' },
      { kind: 'breach' }, { kind: '__proto__' }, { source: 'blog' }, { seen: t + 10 },
      { published: t - 1000 }, { published: first.opened }, { published: t - 1 }].map(patch =>
      ({ ...feed, reports: [reports[0], { ...reports[1], ...patch }] })),
    ...['disputed', 'etf_approved'].map(kind => ({ ...feed, reports: [...reports, { ...reports[0], kind, source: 'cnbc' }] })),
  ]) assert.equal(positionNews(invalid, second).close, undefined);
  for (const patch of [{ enabled: 'true' }, { enabled: false }, { symbol: 'BNB' }, { side: 'short' },
    { opened: t - 130 }, { now: t + 29 }, { now: t + 4 }, { anchor: null },
    { mark: { time: t, price: 99 } }, { anchor: { ...second.anchor, time: t - 40 } },
  ]) assert.equal(positionNews(feed, { ...second, ...patch }).close, undefined);
});

test('native reads coalesce without sending holdings, and a failed refresh clears the cache', async () => {
  let now = t * 1000, calls = 0;
  const reader = createNewsReader({
    async sendNativeMessage(name, message) {
      assert.equal(name, 'com.mitchhudson.solmargintrader_news');
      assert.deepEqual(message, { read: 'position-news-v1' });
      if (++calls > 1) throw new Error('offline');
      return feed;
    },
  }, () => now);
  assert.equal(reader(), null);
  assert.equal(reader(), null);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(reader(), feed);
  assert.equal(calls, 1);
  now += 15000;
  reader();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(reader(), null);
  assert.equal(calls, 2);
});
