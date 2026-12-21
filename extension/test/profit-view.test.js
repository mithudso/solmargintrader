import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mountProfit, supportsProfit } from '../src/1000x/profit-view.js';
import { ProfitEngine } from '../src/1000x/profit-engine.js';

const origin = 'chrome-extension://fixture';
const page = readFileSync(new URL('../src/1000x/scalp.html', import.meta.url), 'utf8');

function tick(symbol, at = 1000) {
  return { symbol, streamStatus: 'live', sourceIdentity: { symbol, feedId: symbol === 'BTC' ? 1 : 2,
    marketAddress: 'A'.repeat(32), stream: 'fixed_rate@200ms', kind: 'oracle-ohlc' },
  quote: { exchangeMs: at, receivedMs: at + 10, price: 101 } };
}

const stats = { signals: 12, trades: 5, net: -12.3, retained: 0.75, winners: 4, missed: 1, invalid: 2, open: true };
const forecast = { at: 1000, direction: 'up', action: 'fade', confidence: 'limited', leverage: 500,
  rationale: 'Demo only', regime: 'range', exhausted: true, cross: 'mixed', remainingBp: 4.125,
  remainingSec: 7.1, samples: 65, follow: { leverage: 700, win: 0.28, bust: 0.12, net: -12, stress: -15, large: 0.02 },
  fade: { leverage: 500, win: 0.63, bust: 0.01, net: 5.2, stress: 1.4, large: 0.05 } };

function scenario(symbol = 'SOL', sharing = true, engine) {
  const nodes = new Map();
  for (const [, selector] of page.matchAll(/id="profit-([^"]+)"/g)) {
    assert(!nodes.has(selector));
    nodes.set(selector, { dataset: {}, textContent: '', addEventListener(k, f) { this[k] = f; } });
  }
  const root = { hidden: true, dataset: {}, querySelector: key => nodes.get(key.slice('#profit-'.length)) };
  const channel = sharing ? { messages: [], postMessage(msg) { this.messages.push(msg); }, close() { this.closed = true; } } : null;
  const model = engine ?? {
    peers: [], marks: [], view: { state: 'ready', forecast, stats },
    peer(mark) { this.peers.push(mark); },
    observe(mark) { this.marks.push(mark); },
    read() { return this.view; },
    reset() { this.cleared = true; },
  };
  const clock = { now: 1500 };
  const view = mountProfit(root, symbol, model, { channel, origin, clock: () => clock.now });
  return { model, clock, view, channel, root, node: key => nodes.get(key), text: key => nodes.get(key).textContent };
}

test('only modeled venues can mount the panel, and it has no order controls', () => {
  assert.deepEqual(['BTC', 'ETH', 'SOL', 'ZEC', 'HYPE', ''].map(supportsProfit), [true, true, true, true, false, false]);
  const html = page.split('<section id="sniper-profit"')[1].split('</section>')[0];
  assert.doesNotMatch(html, /<button|<form|<a\b/);
  assert.equal(html.match(/<input/g).length, 1);
});

test('both forecasts, risk and large winners remain legible for cash and active simulations', () => {
  const { root, view, model, text, node } = scenario();
  assert.equal(root.hidden, false);
  assert.equal(root.dataset.state, 'ready');
  assert.equal(node('forecast').hidden, false);
  assert.equal(text('action'), 'Fade · Short 500×');
  assert.equal(text('follow'), 'Follow · Long · 700×');
  assert.equal(text('follow-risk'), '28.0% win · 12.0% bust');
  assert.equal(text('follow-tail'), '2.0% chance of doubling');
  assert.equal(text('fade-net'), '5.2% expected net');
  assert.equal(text('fade-stress'), 'Stressed net 1.4%');
  assert.match(text('context'), /Range.*Exhaustion.*mixed/);
  assert.equal(text('distance'), '4.13 bp');
  assert.equal(text('time'), '7.1 s');
  assert.match(text('winners'), /75\.0%.*1 missed of 4/);
  assert.match(text('book'), /5 closed.*-12\.3%.*1 open.*2 incomplete/);
  model.view = { state: 'ready', forecast: { ...forecast, direction: 'down', action: 'cash', leverage: null },
    stats: { ...stats, trades: 0, net: null, retained: null, winners: 0 } };
  view.draw(1600);
  assert.equal(text('action'), 'No new entry');
  assert.equal(text('fade'), 'Fade · Long · 500×');
  assert.match(text('book'), /— mean net/);
  assert.match(text('winners'), /No large/);
  model.view = { state: 'waiting', forecast: null, stats, reason: 'Stale' };
  view.draw(5000);
  assert.equal(text('action'), 'Waiting');
  assert.equal(text('reason'), 'Stale');
  assert(node('forecast').hidden);
});

test('calendar shows paper comparisons independently of forecast readiness and hides unsupported coins', () => {
  const { view, model, node, text } = scenario();
  model.view = { state: 'waiting', reason: 'Waiting', stats: { ...stats, calendar: {
    paired: 3, scaled: 1, skipped: 1, net: 0.7, baseline: 1.3, pending: 0.5, avgStake: 0.5, uniform: 0.65 } } };
  view.draw(Date.parse('2026-05-13T14:00Z'));
  assert.equal(node('calendar').dataset.session, 'morning');
  assert.equal(text('clock'), 'Wed 10:00 ET');
  assert.match(text('stake'), /62\.5% of Follow 1000×/);
  assert.match(text('calendar-result'), /0\.7% vs Follow 1000× 1\.3%.*3 matched.*1 reduced.*1 skipped.*50\.0%/);
  assert.equal(text('average-stake'), '50.0%');
  assert.equal(text('uniform'), '0.7%');
  assert.equal(text('timing'), '+0.05 pp');
  assert.match(text('research'), /Historical only.*Wednesday.*13th/);
  model.view.stats.calendar.pending = 0;
  view.draw(Date.parse('2026-05-16T14:00Z'));
  assert.equal(node('calendar').dataset.session, 'quiet');
  assert.match(text('calendar-result'), /entry skipped/);
  assert.equal(node('research').hidden, true);
  assert.equal(text('research'), '');
  assert.equal(scenario('ZEC').node('calendar').hidden, true);
});

test('reference windows share only valid fresh quote fields and suppress repeats', () => {
  const { channel, view, node } = scenario('BTC');
  const mark = tick('BTC');
  view.observe({ ...mark, snapshotOnly: 'discard', quote: { ...mark.quote, extra: 'discard' },
    sourceIdentity: { ...mark.sourceIdentity, other: true } }, 1500);
  view.observe(mark, 1600);
  view.observe(tick('ETH', 1200), 1700);
  view.observe({ ...tick('BTC', 1500), streamStatus: 'stale' }, 1700);
  view.observe(tick('BTC', 1600), 4000);
  assert.deepEqual(channel.messages, [{ ...mark, quote: { ...mark.quote, receivedMs: 1500 } }]);
  node('share').checked = false;
  node('share').change();
  view.observe(tick('BTC', 5200), 5400);
  assert.equal(channel.messages.length, 1);
  view.dispose();
  assert(channel.closed);
});

test('peer updates use delivery time, reject malformed marks and expire even without new messages', () => {
  const { channel, clock, view, text, model } = scenario('ZEC');
  const send = (data, source = origin) => channel.onmessage({ data, origin: source });
  send(tick('BTC'), 'https://jup.ag');
  send(tick('SOL'));
  send(tick('ETH', 1500));
  send({ ...tick('ETH'), sourceIdentity: tick('BTC').sourceIdentity });
  send({ ...tick('BTC'), quote: { ...tick('BTC').quote, price: NaN } });
  assert.equal(model.peers.length, 0);
  send(tick('ETH'));
  send(tick('ETH'));
  send(tick('ETH', 950));
  assert.equal(model.peers.length, 1);
  assert.equal(model.peers[0].quote.receivedMs, clock.now);
  view.draw(clock.now);
  assert.match(text('peers'), /BTC unavailable.*ETH 0.5 s old/);
  clock.now = 3001;
  send(tick('BTC'));
  view.draw(clock.now);
  assert.deepEqual(model.peers.slice(1), [{ symbol: 'ETH', streamStatus: 'unavailable' }]);
  assert.match(text('peers'), /BTC unavailable.*ETH stale/);
  view.observe(tick('ZEC', 2900), 3001);
  assert.equal(model.marks.length, 1);
  assert.equal(channel.messages.length, 0);
});

test('switching off immediately invalidates references and disposal rejects queued deliveries', () => {
  const { channel, model, node, view } = scenario();
  const send = channel.onmessage;
  for (const symbol of ['BTC', 'ETH']) send({ origin, data: tick(symbol) });
  node('share').checked = false;
  node('share').change();
  assert.deepEqual(model.peers.slice(2), ['BTC', 'ETH'].map(symbol => ({ symbol, streamStatus: 'unavailable' })));
  send({ origin, data: tick('BTC', 1200) });
  view.reset();
  assert(model.cleared);
  view.dispose();
  assert.equal(channel.onmessage, null);
  send({ origin, data: tick('ETH', 1200) });
  assert.equal(model.peers.length, 4);
});

test('missing channel, observation failure and model outage do not interrupt the page', () => {
  const { node, text, view, model } = scenario('SOL', false);
  assert(node('share').disabled);
  assert.match(text('peers'), /unavailable/);
  model.observe = () => { throw new Error('internal'); };
  view.observe(tick('SOL'), 1500);
  view.draw(1500);
  assert(node('forecast').hidden);
  assert.doesNotMatch(text('reason'), /internal/);
  model.observe = () => {};
  view.observe(tick('SOL', 1600), 1700);
  view.draw(1700);
  assert(model.cleared);
  assert(!node('forecast').hidden);
  model.read = () => { throw new Error('internal'); };
  view.draw(1800);
  assert(node('forecast').hidden);
});

test('real 200 ms marks need a full 30 s, then peers, chart and expiration stay in sync', () => {
  const { view, root, node, text, channel, clock } = scenario('SOL', true, new ProfitEngine('SOL'));
  const start = Date.UTC(2026, 11, 19);
  for (let n = 0; n <= 150; n++) {
    const at = start + n * 200;
    clock.now = at + 11;
    for (const symbol of ['BTC', 'ETH']) {
      const data = tick(symbol, at - 10);
      data.quote.price += n / 1000;
      channel.onmessage({ data, origin });
    }
    clock.now = at + 20;
    const tickSol = tick('SOL', at);
    if (n >= 145) tickSol.quote.price += 0.08;
    view.observe(tickSol, clock.now);
    view.draw(clock.now);
    if (n < 150) assert(node('forecast').hidden);
  }
  assert.equal(root.dataset.state, 'ready');
  assert.match(text('context'), /BTC\/ETH agree/);
  assert.match(text('follow-risk'), /% win.*% bust/);
  node('share').checked = false;
  node('share').change();
  assert(node('forecast').hidden);
  assert.match(text('peers'), /Sharing off/);
  clock.now += 2500;
  view.draw(clock.now);
  assert(node('forecast').hidden);
  assert.match(text('reason'), /live prices/i);
});
