import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { matchingBots, matchingProfiles, portfolioSession, workerStatus } from '../src/perps/portfolio.js';
import { RULES } from '../src/perps/portfolio-signals.js';
import { hypeStatus } from '../src/perps/hype-auto.js';

const now = 1_800_000_000;
const running = { running: true, epoch: 4, started: now - 400, lastTick: now - 15, bots: [] };
const paused = { ...running, running: false, epoch: 5 };

test('paper positions and outcomes share one filter, even for a bot mirroring Auto', () => {
  const auto = { symbol: 'ZEC', rule: 'pullback-900-guard', auto: true, position: {} };
  const copy = { ...auto, auto: false };
  const flat = { symbol: 'ETH', rule: 'channel-600-flip', auto: false, position: null };
  const bots = [auto, copy, flat];
  assert.deepEqual(matchingBots(bots, 'auto'), [auto]);
  assert.deepEqual(matchingBots(bots, 'bot'), [copy, flat]);
  assert.deepEqual(matchingBots(bots, 'held'), [auto, copy]);
  assert.deepEqual(matchingBots(bots, ''), [auto, copy, flat]);
});

test('profiles precede forward accounts and all controls begin locked', () => {
  const page = readFileSync(new URL('../src/perps/portfolio.html', import.meta.url), 'utf8');
  const positions = ['profiles', 'auto', 'bots', 'history'].map(id => page.indexOf('id="' + id + '"'));
  assert.ok(positions.every((p, i) => p > 0 && (!i || p > positions[i - 1])));
  for (const button of ['start', 'pause', 'resume', 'export']) {
    assert.match(page, new RegExp('<button id="portfolio-' + button + '"[^>]*disabled'));
  }
  assert.match(page, /Paper only/);
  assert.match(page, /5% drawdown/);
});

test('indicator, asset and role filters retain validation ranks regardless of later results', () => {
  const [one] = RULES;
  const other = RULES.find(rule => rule.family !== one.family);
  const rows = [
    { symbol: 'ETH', rule: one.id, rank: 1, auto: true, bot: true, test: { net: -90 } },
    { symbol: 'BTC', rule: one.id, rank: 2, auto: false, bot: true, test: { net: 100 } },
    { symbol: 'ETH', rule: other.id, rank: 3, auto: false, bot: false, test: { net: 300 } },
  ];
  assert.deepEqual(matchingProfiles(rows, '', one.family, 'bot'), rows.slice(0, 2));
  assert.deepEqual(matchingProfiles(rows, 'ETH', '', 'auto'), [rows[0]]);
  assert.deepEqual(matchingProfiles(rows, 'BTC', other.family, ''), []);
  assert.deepEqual(matchingProfiles(rows, 'ETH', '', ''), [rows[0], rows[2]]);
});

test('operator status distinguishes a delayed worker, stalled exits, a drawdown halt and a paused flat book', () => {
  assert.equal(workerStatus(null, now).label, 'Off');
  assert.equal(workerStatus(running, now).label, 'Running');
  assert.equal(workerStatus({ ...running, lastTick: 0, started: now - 10 }, now).label, 'Running');
  assert.equal(workerStatus({ ...running, lastTick: 0 }, now).label, 'Delayed');
  assert.match(workerStatus({ ...running, halted: true }, now).notice, /Comparison bots continue/);
  assert.equal(workerStatus(paused, now + 180).label, 'Paused');
  assert.doesNotMatch(workerStatus(paused, now + 180).notice, /stale/);
  const held = workerStatus({ ...paused, bots: [{ position: {} }] }, now + 180);
  assert.match(held.notice, /stale/);
  assert.match(held.notice, /exit management/);
  const estimated = { ...paused, bots: [{ fundingEstimated: true }] };
  assert.match(workerStatus(estimated, now + 180).notice, /A gap crossed multiple GUM funding periods\. Carry and P&L use an estimated rate\./);
});

test('a healthy heartbeat cannot hide stale open P&L and stalled exits on either dashboard', () => {
  const bot = { symbol: 'HYPE', position: {}, lastPoint: now - 50 };
  const book = { ...running, bots: [bot] };
  assert.match(workerStatus(book, now).notice, /HYPE.*Exits need a fresh mark/);
  assert.equal(hypeStatus(book,now).label, 'Waiting for mark');
  assert.match(hypeStatus(book,now).timing, /Stale mark.*Open P&L and exits/);
  const exitOnly = { ...book, running: false };
  assert.equal(hypeStatus(exitOnly, now).label, 'Paused');
  assert.match(hypeStatus(exitOnly, now).timing, /Stale mark/);
  bot.lastPoint = now - 18;
  assert.equal(workerStatus(book,now).notice, '');
  assert.equal(hypeStatus(book,now).label, 'Running');
  bot.lastPoint = 0;
  bot.position = null;
  assert.match(hypeStatus(book, now).timing, /No market mark yet/);
  assert.equal(hypeStatus(exitOnly, now).stale, false);
});

test('no implicit start and a double click commits once with the expected epoch', async () => {
  let release;
  const calls = [];
  const session = portfolioSession({
    read: async () => null, render() {},
    control: (...args) => {
      calls.push(args);
      return new Promise(resolve => { release = resolve; });
    },
  });
  await session.change(true);
  await session.refresh();
  assert.deepEqual(calls, []);
  const start = session.change(true);
  await session.change(true);
  assert.deepEqual(calls, [[true, null]]);
  release(running);
  await start;
  const pause = session.change(false);
  release(paused);
  await pause;
  const resume = session.change(true);
  release({ ...running, epoch: 6 });
  await resume;
  assert.deepEqual(calls, [[true, null], [false, 4], [true, 5]]);
});

test('a late read cannot replace a newer pause in the dashboard', async () => {
  let resolve;
  const rendered = [];
  const session = portfolioSession({
    read: () => rendered.length ? new Promise(done => { resolve = done; }) : Promise.resolve(running),
    control: async () => paused, render: state => rendered.push(state),
  });
  await session.refresh();
  const poll = session.refresh();
  await session.change(false);
  resolve(running);
  await poll;
  assert.deepEqual(rendered, [running, paused]);
});

test('failed controls and storage errors lock actions until an authoritative read', async () => {
  let fail = false, attempts = 0;
  const errors = [];
  const session = portfolioSession({
    read: async () => { if (fail) throw new Error('private detail'); return running; },
    control: async () => { attempts++; throw new Error('private detail'); },
    render: (_, error) => { if (error) errors.push(error); },
  });
  await session.refresh();
  await session.change(false);
  await session.change(false);
  fail = true;
  await session.refresh();
  await session.change(false);
  assert.equal(attempts, 1);
  assert.equal(errors.length, 2);
  assert.ok(errors.every(message => !message.includes('private detail')));
  fail = false;
  await session.refresh();
  await session.change(false);
  assert.equal(attempts, 2);
});
