import assert from 'node:assert/strict';
import test from 'node:test';
import { beginPaper, managePaper, observePanelPaper, stopPaperEntries } from '../src/perps/workbench.js';
import { createZecRunner } from '../src/perps/zec-runner.js';

const start = 1_800_000;
const terms = {
  venue: 'GUM', max: 50, baseBps: 3.5, maintenanceBps: 100, liquidationBps: 75, carryBps: 0.125,
  firstTierCap: 10000, maxOrder: 20000, minOrder: 5, maxQty: 25, stepSize: 0.001,
};
const settings = { sizing: 'notional', amount: 250, leverage: 10, tp: 0, sl: 0, slippageBps: 2, additiveBps: 0, networkUsd: 0.01 };
function snapshot(time, price) {
  const mark = { time, price };
  return { mark, points: [mark], long: terms, short: terms };
}
function rows(from, to) {
  return Array.from({ length: (to - from) / 60 }, (_, i) =>
    ({ time: from + i * 60, open: 100, high: 101, low: 99, close: 100 }));
}
function trial(strategy = 'zec-channel-10m') {
  return beginPaper(null, { history: rows(start - 315 * 60, start), snapshot: snapshot(start, 100) }, {
    asset: 'ZEC', strategy, settings, direction: 0, now: start, makeId: () => 'paper-run',
  }).account;
}
function fixture(account) {
  const f = { account, now: start + 30, price: 102, quoteReads: 0, ranges: [], trades: [], closes: 0, writes: 0 };
  const store = {
    getAccount(key) {
      assert.equal(key, 'GUM:ZEC:paper');
      return { account: structuredClone(f.account) };
    },
    update(key, reduce) {
      assert.equal(key, 'GUM:ZEC:paper');
      f.beforeWrite?.();
      const result = reduce(structuredClone(f.account));
      if (!result) return;
      f.account = result.account;
      f.writes++;
      f.trades.push(...result.trades);
    },
    close() { f.closes++; },
  };
  f.tick = createZecRunner({
    clock: () => f.now, makeId: () => 'paper-' + f.now, openStore: async () => store,
    snapshot: async asset => {
      f.quoteReads++;
      assert.equal(asset, 'ZEC');
      if (f.offline) throw new Error('offline');
      return snapshot(f.markAt ?? f.now, f.price);
    },
    minutes: async (asset, from, to, signal) => {
      f.ranges.push({ asset, from, to, signal });
      return (f.minutes ?? rows)(from, to);
    },
  });
  return f;
}

test('an empty, paused, mismatched or unrelated paper account makes no public requests', async () => {
  const a = trial();
  for (const account of [null, { ...a, running: false }, { ...a, runId: '' }, { ...a, asset: 'SOL' },
    { ...a, strategy: 'zec-pivot-10m' }, { ...a, step: 900 },
    { ...a, broker: { ...a.broker, settings: { ...settings, leverage: 25 } } }]) {
    const f = fixture(account);
    await f.tick();
    assert.deepEqual([f.quoteReads, f.ranges.length, f.writes, f.closes], [0, 0, 0, 1]);
  }
});

for (const step of [600, 900]) {
  test('worker adopts the ' + step / 60 + 'm trial and coalesces simultaneous wakes into one paper fill', async () => {
    const f = fixture(trial('zec-channel-' + step / 60 + 'm'));
    await Promise.all([f.tick(), f.tick()]);
    await f.tick(); // a second worker event less than 15 seconds later
    assert.deepEqual([f.quoteReads, f.ranges.length, f.writes], [1, 1, 1]);
    const [{ asset, from, to }] = f.ranges;
    assert.deepEqual([asset, from, to], ['ZEC', start - 21 * step, start]);
    assert.equal(f.account.zecAuto, 1);
    assert.equal(f.account.autoHeartbeat, f.now);
    assert.equal(f.account.broker.position.direction, 1);
    assert.ok(f.account.broker.position.entryFeatures.length);
    f.now += 30;
    f.price = 98;
    await f.tick();
    assert.equal(f.account.broker.position.direction, -1);
    assert.equal(f.trades.length, 1);
    assert.equal(f.account.autoHeartbeat, f.now);
    assert.equal(f.ranges.at(-1).to, start + 60);
  });
}

test('a stale active account recovers on a fresh mark without inventing any sleep-time fill', async () => {
  const f = fixture(trial());
  f.now += 86400;
  f.price = 100;
  await f.tick();
  assert.equal(f.account.broker.position, null);
  assert.equal(f.account.lastPoint, f.now);
  assert.equal(f.account.autoHeartbeat, f.now);
  assert.equal(f.ranges.length, 1);
  f.now += 30;
  f.price = 102;
  await f.tick();
  assert.equal(f.account.broker.position.openedAt, f.now);
});

test('a failed request, stale mark, late transaction, new run or stopped account cannot post a heartbeat or a fill', async () => {
  const f = fixture(trial());
  f.offline = true;
  await assert.rejects(f.tick(), /offline/);
  f.offline = false;
  f.markAt = f.now - 21;
  await f.tick();
  assert.equal(f.ranges.length, 0);
  f.markAt = null;
  f.beforeWrite = () => { f.now += 21; };
  await f.tick();
  f.beforeWrite = () => { f.account.runId = 'other-trial'; };
  await f.tick();
  f.beforeWrite = () => { f.account = stopPaperEntries(f.account, 'other-trial').account; };
  await f.tick();
  assert.equal(f.writes, 0);
  assert.equal(f.closes, 5);
  assert.equal(f.account.autoHeartbeat, undefined);
});

test('the panel consuming a newer quote in flight wins while the background check still reports success', async () => {
  const f = fixture(trial());
  f.beforeWrite = () => {
    f.now++;
    f.account = observePanelPaper(f.account, {
      snapshot: snapshot(f.now, 98), history: rows(start - 210 * 60, start),
    }, f.now, () => 'panel-id').account;
  };
  await f.tick();
  assert.equal(f.account.broker.position.id, 'panel-id');
  assert.equal(f.account.lastPoint, f.now);
  assert.equal(f.account.autoHeartbeat, f.now);
  assert.deepEqual(f.trades, []);
});

test('a gap outside the causal minute window still suspends a channel entry, even if a future minute is present', async () => {
  const f = fixture(trial());
  f.minutes = (from, to) => rows(from, to + 60).filter(row => row.time !== to - 150 * 60);
  await f.tick();
  assert.equal(f.account.awaitingChannel, true);
  assert.equal(f.account.broker.position, null);
  assert.equal(f.account.autoHeartbeat, f.now);
});

test('when candle history fails, a paused held trial can liquidate but cannot reverse or keep polling', async () => {
  const f = fixture(trial());
  await f.tick();
  f.account = stopPaperEntries(f.account, f.account.runId).account;
  f.minutes = () => { throw new Error('history unavailable'); };
  f.price = 70;
  f.now += 30;
  await f.tick();
  assert.equal(f.trades[0].reason, 'liquidation');
  assert.equal(f.account.broker.position, null);
  f.now += 30;
  await f.tick();
  assert.equal(f.quoteReads, 2);
});

test('a held trial can exit on an hourly RSI edge using only complete GUM candles under one bounded deadline', async () => {
  const f = fixture(trial());
  await f.tick();
  f.account = managePaper(f.account, f.account.broker.position.id, {
    tp: 0, sl: 0, armedAt: f.now, signals: { step: 3600, mode: 'all', rules: [{ indicator: 'rsi', cross: 'up', level: 60 }] },
  }).account;
  f.account = stopPaperEntries(f.account, f.account.runId).account;
  f.now += 30;
  await f.tick();
  assert.equal(f.ranges.length, 2, 'do not read 96h before the hour closes');
  f.now = start + 3600;
  f.minutes = (from, to) => rows(from, to).map(({ time }) => {
    const close = time >= start ? 114 : 102 + Math.ceil((start - time) / 3600) * 0.1;
    return { time, open: close, high: close + 1, low: close - 1, close };
  });
  await f.tick();
  const pages = f.ranges.slice(2);
  assert.equal(pages.length, 8);
  assert.ok(pages.every(page => page.to - page.from === 43200 && page.signal === pages[0].signal));
  assert.equal(f.trades[0].reason, 'managed-signal');
  assert.equal(f.account.broker.position, null);
  assert.equal(f.account.running, false);
});
