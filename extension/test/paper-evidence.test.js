import test from 'node:test';
import assert from 'node:assert/strict';
import { EVIDENCE_WARMUP, paperEvidence } from '../src/1000x/paper-evidence.js';
import { botOutcomes, tradeRecord } from '../src/1000x/scalp-trades.js';

const market = { symbol: 'SOL', page: '1000x', timeframeS: 30 };
const bot = { id: 'suite-1', name: 'A', payout: { model: '1000x', leverage: 1000 } };
const at = i => Date.UTC(2026, 11, 20) + i * 60_000;
const iso = ms => new Date(ms).toISOString();
const check = (rows, owner = bot) => paperEvidence(rows, { ...market, bot: owner });
const near = (v, expected) => assert.ok(Number.isFinite(v) && Math.abs(v - expected) < 1e-8, `${v} vs ${expected}`);

function trade(i, bp, changes = {}) {
  const callMs = at(i);
  const row = tradeRecord({
    id: i + 1, paper: true, botId: bot.id, bot: bot.name, payout: '1000x', leverage: 1000,
    side: 'long', bp, entry: 10_000, exit: 10_000 + bp, bestBp: Math.max(bp, 0), worstBp: Math.min(bp, 0),
    callMs, openMs: callMs + 2000, closePressMs: callMs + 17_000, atMs: callMs + 20_000, netPct: 12, liquidated: false,
  }, market);
  return Object.freeze({ ...row, ...changes });
}

test('reprices actual fills at recorded leverage, keeping the original controls', () => {
  // Independent 1,000× fixtures from the Python joint study, including progressive fees.
  const expected = [[-2, -30], [0, -10], [1, -8.418510500618032], [5, 16.70152891282892],
    [50, 400.8883330885269], [65, 529.6195050928312], [100, 826.8041369674506], [500, 2825]];
  for (const [bp, net] of expected) {
    const e = check([trade(0, bp, { side: 'short', exit: 10_000 - bp })]);
    near(e.net, net);
    assert.equal(e.original, 12);
    assert.equal(e.withoutBest, null);
    assert.equal(e.perTrade, null);
    assert.equal(e.perOpportunity, 0);
  }
  const half = { ...bot, payout: { model: '1000x', leverage: 500 } };
  near(check([trade(0, -7, { leverage: 500 })], half).net, -40);
  near(check([trade(0, 0, { leverage: 500, worstBp: -17 })], half).net, -100);
  near(check([trade(0, 5, { leverage: 500 })], half).net, 16.70152891282892 / 2);
});

test('first absorbing barrier outranks a later recovery, but ambiguous ordering is excluded', () => {
  const bust = trade(0, 10, { worstBp: -7 });
  const cap = trade(1, -2, { bestBp: 500 });
  const both = trade(2, 10, { worstBp: -8, bestBp: 500 });
  const e = check([bust, cap, both]);
  assert.equal(e.n, 2);
  assert.equal(e.omitted, 1);
  assert.equal(e.best, 2825);
  assert.equal(e.withoutBest, -100);
  assert.equal(e.original, 12);
  assert.equal(check([trade(3, -8, { closeAt: iso(at(3) + 4500), closePressAt: null })]).net, -100);
  assert.equal(check([trade(4, 10, { closeAt: iso(at(4) + 16_999) })]).n, 0);
});

test('no crossover between bots, assets, live, Blitz, Perps or unpaired records', () => {
  const rows = [trade(0, 10), trade(1, 10, { botId: null }), trade(2, 10, { botId: 'removed' }),
    trade(3, 10, { botId: null, bot: 'Duplicate' }), trade(4, 10, { bot: 'Blitz pair' }),
    trade(5, 10, { symbol: 'BTC' }), trade(6, 10, { mode: 'live' }), trade(7, 10, { page: 'Perps' })];
  const others = [{ id: 'b', name: 'Duplicate' }, { id: 'c', name: 'Duplicate' }];
  const saved = botOutcomes(rows, [bot, ...others], market);
  assert.equal(saved.archived.length, 2);
  assert.equal(check(saved.byId.get(bot.id).rows).n, 2);
  assert.equal(check(rows.slice(2)).n, 0);
  assert.equal(check(rows, { ...bot, payout: { model: 'perps', leverage: 500 } }), null);
  assert.equal(paperEvidence(rows, { symbol: 'SOL', page: 'Perps', bot }), null);
  const invalid = [{ bestBp: null }, { worstBp: NaN }, { worstBp: 1 }, { bestBp: 1 },
    { callAt: '2026-02-30T00:00:00.000Z' }, { openAt: null }, { openAt: iso(at(9)) },
    { closePressAt: null }, { closePressAt: iso(at(0) + 16_999) }, { closePressAt: iso(at(0) + 20_001) },
    { liquidated: true }, { payout: 'perps' }, { leverage: 500 }, { netPct: null }];
  const result = check(invalid.map(patch => trade(0, 10, patch)));
  assert.equal(result.n, 0);
  assert.equal(result.omitted, invalid.length);
  assert.equal(result.net, null);
  assert.equal(result.perOpportunity, null);
});

test('strictly earlier closes only, regardless of storage order, overlapping calls and open delay', () => {
  const n = EVIDENCE_WARMUP;
  assert.equal(n, 20);
  const prior = Array.from({ length: n }, (_, i) => trade(i, 5));
  const next = trade(n, -8);
  for (const offset of [0, 1000, 3000]) {
    const overlap = trade(n - 1, 5, { closeAt: iso(at(n) + offset) });
    const e = check([next, ...prior.slice(0, -1), overlap]);
    assert.equal(e.kept, 0);
    assert.equal(e.warmup, n + 1);
  }
  const records = Object.freeze([...prior, next]);
  const e = check(records);
  assert.deepEqual(check([...records].reverse()), e);
  assert.equal(e.kept, 1);
  assert.equal(e.warmup, n);
  near(e.perTrade, -100);
  near(e.perOpportunity, -100 / (n + 1));
  near(e.delta, e.perOpportunity - e.net);
});

test('the largest winner alone cannot unlock a trade and skipped observations keep settling', () => {
  const n = EVIDENCE_WARMUP;
  const prior = [trade(0, 500), ...Array.from({ length: n - 1 }, (_, i) => trade(i + 1, 0))];
  const e = check(prior);
  assert.ok(e.net > 0);
  near(e.withoutBest, -10);
  const skip = trade(n, 500);
  const skipped = check([...prior, skip]);
  assert.equal(skipped.kept, 0);
  assert.equal(skipped.perOpportunity, 0);
  near(skipped.withoutBest, e.net);
  const after = check([...prior, skip, trade(n + 1, 0)]);
  assert.equal(after.kept, 1);
  near(after.perTrade, -10);
  near(after.perOpportunity, -10 / (n + 2));
});

test('a profitable timeframe cannot admit a different or unknown forecast horizon', () => {
  const first = Array.from({ length: 20 }, (_, i) => trade(i, 5, { timeframeS: 5 }));
  const mixed = [...first, trade(20, -8, { timeframeS: 60 }), trade(21, -8, { timeframeS: null })];
  assert.equal(check(mixed).kept, 0);
  assert.equal(check(mixed).omitted, 1);
  const last = check([...mixed, trade(22, 5, { timeframeS: 5 })]);
  assert.equal(last.kept, 1);
  assert.equal(last.horizons, 2);
  near(last.perTrade, check([first[0]]).net);
  const copy = trade(0, 5, { id: 333, timeframeS: 5 });
  const next = trade(22, -8, { timeframeS: 5 });
  const repeated = [...first.slice(0, 19), copy, next];
  assert.equal(check(repeated).kept, 0);
  assert.equal(check(repeated).n, 20);
  const conflict = [...first, copy, trade(0, -7, { id: 444, timeframeS: 5 }), next];
  assert.equal(check(conflict).kept, 0);
  assert.equal(check(conflict).omitted, 3);
  assert.deepEqual(check(conflict), check(conflict.reverse()));
});
