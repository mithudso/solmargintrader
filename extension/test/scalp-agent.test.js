import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluateAgent, evidenceText, paperAgent, startAgent, advisorySnapshot, askOpinion } from '../src/1000x/scalp-agent.js';
import { agentNet, AGENT_PAYOUT } from '../src/1000x/agent-terms.js';
import { runCommand } from '../src/core/commands.js';

const call = { ready: true, direction: 'up', tier: 'strong', score: 1, weights: [1], inverse: false };
const slopes = [{ window: 5, ready: true, slopeVote: 1, slope: 0.25 }];
const view = { call, timeframe: 30, forecasts: { 5: 'up', 15: 'up', 30: 'up' }, slopes,
  tiles: [{ ready: true, vote: 1, value: 5, label: 'private' }] };
const feed = { symbol: 'SOL', streamStatus: 'live', quote: { price: 100, receivedMs: 9900, exchangeMs: 9800 } };
const input = { market: 'SOL', now: 10000, bar: { time: 9 }, view, feed, timeframe: 30, inverse: false, pageOk: true, occupied: false };

test('agent requires a current matching tab, quote, closed bar, study and directional agreement', () => {
  assert.equal(evaluateAgent(input).side, 'LONG');
  assert.equal(evaluateAgent(input).expiry, 11800);
  assert.match(evidenceText(evaluateAgent(input)), /No untouched holdout/);
  for (const patch of [
    { now: 11801 }, { market: 'BTC' }, { feed: { ...feed, streamStatus: 'stale' } }, { pageOk: false },
    { occupied: true }, { bar: { time: 3 } }, { bar: { time: 9, filled: true } }, { timeframe: 60 },
    { inverse: true }, { view: null }, { view: { ...view, forecasts: { 5: 'down', 15: 'up' } } },
    { view: { ...view, slopes: [] } }, { market: 'XYZ', feed: { ...feed, symbol: 'XYZ' } },
  ]) assert.equal(evaluateAgent({ ...input, ...patch }).side, 'WAIT');
  const down = { ...view, call: { ...call, direction: 'down', score: -1 }, forecasts: { 5: 'down', 15: 'down' },
    slopes: [{ ...slopes[0], slopeVote: -1 }] };
  assert.equal(evaluateAgent({ ...input, view: down }).side, 'SHORT');
});

test('published scenario charges the close fee, progressive win fee, and liquidates at the buffer', () => {
  const net = (exit, side = 'long') => agentNet({ entry: 100, exit, side });
  assert.equal(net(100).percent, -5);
  assert.equal(net(100.002).percent, -5);
  // 1,376,367 micro-JupUSD gross less 41,291 win fee and 500,000 close fee.
  assert.equal(net(100.05).percent, 8.35076);
  assert.equal(net(99.85).percent, -100);
  assert.equal(net(100.15, 'short').liquidated, true);
  assert.equal(net(99.851).liquidated, false);
  assert.equal(net(105).percent, 950);
  assert.equal(net(105).capped, true);
  assert.equal(net(NaN), null);
});

test('agent rejects live activation, delays fills, and liquidates even within the hold', () => {
  const engine = paperAgent();
  assert.equal(engine.start({ mode: 'live', payout: AGENT_PAYOUT }).ok, false);
  assert.equal(startAgent(engine, null, 0).ok, true);
  assert.equal(engine.onCall({ call, nowMs: 1000, price: 100, slopes }).paper, true);
  assert.equal(engine.paperStep({ nowMs: 2999, price: 95 }), null);
  assert.equal(engine.paperStep({ nowMs: 3000, price: 100 }), 'opened');
  assert.equal(engine.paperStep({ nowMs: 3200, price: 99.85 }), 'liquidated');
  const result = engine.snapshot().results.at(-1);
  assert.equal(result.netPct, -100);
  assert.equal(result.liqBps, 15);
  assert.equal(result.paper, true);
  assert.equal(paperAgent().mode, 'off');
});

test('an unavailable paper fill stops the experiment without retry', () => {
  const engine = paperAgent();
  startAgent(engine, null, 0);
  engine.onCall({ call, nowMs: 200, price: 100, slopes });
  assert.equal(engine.paperStep({ nowMs: 2200, price: null }), 'failed');
  assert.equal(engine.mode, 'off');
  assert.equal(engine.onCall({ call, nowMs: 5000, price: 100, slopes }), null);
});

test('advice uses the registry and sends numeric summaries without private page or wallet data', async () => {
  const snapshot = advisorySnapshot({ ...input, decision: evaluateAgent(input), positions: 0, stats: { n: 0 },
    context: { owner: 'private' }, totals: { paid: 0, wallet: 'private' }, bots: [], histories: [] });
  assert.doesNotMatch(JSON.stringify(snapshot), /private|owner|wallet/);
  assert.equal(snapshot.metrics.forecast15, 1);
  assert.equal(snapshot.metrics.vote0, 1);
  assert.equal(snapshot.metrics.entryBlocked, 1);
  assert.equal(snapshot.metrics.eligible, 0);
  const deps = { store: {}, askAstra: value => {
    assert.deepEqual(value, snapshot);
    return { ok: true, side: 'WAIT', bias: 'UP', reason: 'The scalper has blocked entries.' };
  } };
  const send = async ({ type, ...args }) => ({ result: await runCommand({ name: type, args, deps }) });
  assert.match(await askOpinion(snapshot, send), /WAIT · Bias UP/);
  assert.match(await askOpinion(snapshot, () => new Promise(() => {}), 5), /timed out/);
  assert.match(await askOpinion(snapshot, () => ({ result: { ok: true, side: 'LONG', reason: 'buy' } })), /unavailable/);
  assert.match(await askOpinion(snapshot, () => { throw Error('private'); }), /unavailable/);
});
