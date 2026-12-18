import test from 'node:test';
import assert from 'node:assert/strict';

import { AutoTrader } from '../src/1000x/scalp-auto.js';
import { tradeRecord, toCsv, toTsv, cleanRecords, tradeTotals, botOutcomes, rulesText, TRADE_FIELDS, TRADES_KEPT } from '../src/1000x/scalp-trades.js';

const T0 = Date.UTC(2026, 10, 29, 12, 0, 0);
const at = s => T0 + s * 1000;

// A paper trade run through the real AutoTrader, so the record is built from what the window really gets.
function paperResult() {
  const auto = new AutoTrader({ random: () => 0 });
  auto.start({ mode: 'paper', options: { closeOnReversal: true, closeOnTake: true, takeSlopeS: 5, maxTrades: 3, cooldownS: 30 }, call: { ready: true, direction: 'flat', tier: 'mixed' }, nowMs: T0,
    payout: { model: 'perps', leverage: 50, feeBps: 7, bufferBps: 20, maxLeverage: 250 }, timing: { openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10 } });
  auto.onCall({ call: { ready: true, direction: 'up', tier: 'strong', net: 0.5 }, nowMs: at(1) });
  auto.paperStep({ nowMs: at(6), price: 100 });
  auto.paperStep({ nowMs: at(9), price: 99.9 });
  auto.onCall({ call: { ready: true, direction: 'down', tier: 'lean' }, nowMs: at(22) });
  auto.paperStep({ nowMs: at(27), price: 100.2 });
  return auto.snapshot().results.at(-1);
}

test('a record holds every time, price and term the result came from', () => {
  const record = tradeRecord(paperResult(), { symbol: 'SOL', page: '1000x', timeframeS: 15 });
  assert.deepEqual(record, {
    id: 1, symbol: 'SOL', page: '1000x', mode: 'paper', timeframeS: 15, side: 'long',
    callAt: '2026-11-29T12:00:01.000Z', openAt: '2026-11-29T12:00:06.000Z', holdEndsAt: '2026-11-29T12:00:21.000Z',
    closeSignalAt: '2026-11-29T12:00:22.000Z', closePressAt: '2026-11-29T12:00:22.000Z', closeAt: '2026-11-29T12:00:27.000Z',
    openDelayS: 5, heldS: 21, tookS: 26, callTier: 'strong', callNet: 0.5, swing: false, entry: 100, exit: 100.2,
    moveBp: 20, bestBp: 20, worstBp: -10, payout: 'perps', leverage: 50, feeBps: 7, bufferBps: 20, liquidationBp: 166,
    netPct: 3, liquidated: false, reason: 'reversal', oppositeCalls: 0, rules: 'reversal+take-5s', takeProfitBps: null, stopLossBps: null, afterHold: 'showing', cooldownS: 30, swingOn: false,
    openS: 5, holdS: 15, closeMinS: 5, closeMaxS: 10,
    crowdTop: null, crowdLong: null, crowdShort: null, crowd1000: null, crowd500: null, shapeAtCall: null, shapeWindowS: null, veryStrong: null, veryStrongAgree: null, turn: null, turnBest: null,
    positionId: null, marginUsd: null, realExit: null, realPnlUsd: null, realNetPct: null, paidUsd: null, realCloseReason: null, reconciled: null, fillBlockS: null, fillFirstS: null, bot: null, botId: null,
  });
  assert.deepEqual(Object.keys(record), TRADE_FIELDS.map(field => field.key), 'every field has a column, in order');
});

test('CSV has a header of field names and one quoted-where-needed row per trade; TSV pastes into a spreadsheet', () => {
  const record = tradeRecord(paperResult(), { symbol: 'SOL', page: '1000x', timeframeS: 30 });
  const csv = toCsv([record, { ...record, id: 2, reason: 'a, "b"', rules: '=HYPERLINK("x")', exit: null }]).split('\r\n');
  assert.equal(csv[0], TRADE_FIELDS.map(field => field.key).join(','));
  assert.equal(csv.length, 4, 'header, two rows and the final line end');
  assert.match(csv[1], /^1,SOL,1000x,paper,30,long,2026-11-29T12:00:01.000Z,/);
  assert.match(csv[1], /,100,100\.2,20,20,-10,perps,50,7,20,166,3,false,reversal,/, 'numbers as they are, a negative one included');
  assert.match(csv[2], /,"a, ""b""",/, 'a comma or a quote is quoted');
  assert.match(csv[2], /,"'=HYPERLINK\(""x""\)",/, 'text that would be a formula is not one');
  assert.match(csv[2], /,100,,20,/, 'a missing value is an empty cell');
  const tsv = toTsv([{ ...record, reason: 'tab\there' }]).split('\n');
  assert.equal(tsv[0].split('\t').length, TRADE_FIELDS.length);
  assert.match(tsv[1], /\ttab here\t/);
  const bot = tradeRecord({ ...paperResult(), bot: 'Sniper', botId: 'sniper-3600-v2' }, { symbol: 'SOL', page: '1000x' });
  assert.ok(toCsv([bot]).endsWith(',Sniper,sniper-3600-v2\r\n'));
  assert.ok(toTsv([bot]).endsWith('\tSniper\tsniper-3600-v2\n'));
});

test('the crowd, the shape and Very strong at the call are kept, and anything malformed is left empty', () => {
  const result = { ...paperResult(), context: { crowdTop: 10, crowdLong: 7, crowdShort: 3, crowd1000: 6, crowd500: 3, shape: 'trend_up', shapeWindowS: 30, veryStrong: 'up', veryStrongAgree: 5 } };
  const record = tradeRecord(result, { symbol: 'SOL', page: '1000x', timeframeS: 30 });
  assert.deepEqual([record.crowdTop, record.crowdLong, record.crowdShort, record.crowd1000, record.crowd500, record.shapeAtCall, record.shapeWindowS, record.veryStrong, record.veryStrongAgree],
    [10, 7, 3, 6, 3, 'trend_up', 30, 'up', 5]);
  const bad = tradeRecord({ ...result, context: { crowdLong: -1, shape: '=cmd()', veryStrong: 'sideways' } }, { symbol: 'SOL', page: '1000x', timeframeS: 30 });
  assert.deepEqual([bad.crowdLong, bad.shapeAtCall, bad.veryStrong], [null, null, null]);
});

test('stored records are capped and bot history matches only this market and unambiguous identities', () => {
  const record = tradeRecord(paperResult(), { symbol: 'SOL', page: '1000x', timeframeS: 30 });
  assert.deepEqual(cleanRecords(null), []);
  assert.deepEqual(cleanRecords([record, null, { side: 'up' }, { ...record, closeAt: 5 }, 'x']), [record]);
  const many = Array.from({ length: TRADES_KEPT + 5 }, (_, i) => ({ ...record, id: i }));
  assert.equal(cleanRecords(many).length, TRADES_KEPT);
  assert.equal(cleanRecords(many)[0].id, 5, 'the oldest go first');

  const market = { symbol: 'SOL', page: '1000x' };
  const roster = [{ id: 'suite-1', name: 'A' }, { id: 'custom-2', name: 'Same' }, { id: 'custom-3', name: 'Same' }];
  const win = tradeRecord({ ...paperResult(), bot: 'A', botId: 'suite-1' }, market);
  const legacy = { ...record, id: 2, bot: 'A', netPct: 0 };
  delete legacy.botId;
  const loss = { ...win, id: 3, closeAt: new Date(at(30)).toISOString(), netPct: -100, liquidated: true };
  const stored = [win, legacy, loss, { ...legacy, id: 4, bot: 'Same' },
    { ...win, id: 5, bot: 'Same', botId: 'custom-2' }, { ...win, id: 6, botId: 'custom-1' },
    { ...legacy, id: 7, bot: 'Removed' }];
  const ignored = [record, ...[{ mode: 'live' }, { mode: 'hand' }, { mode: 'page' }, { bot: 'Blitz 10 s pair' },
    { symbol: 'BTC' }, { page: 'Perps' }, { entry: 0 }, { exit: null }, { netPct: NaN }, { closeAt: 'bad' }].map(patch => ({ ...win, ...patch }))];
  const { rows, byId, archived } = botOutcomes([...stored, ...ignored], roster, market);
  assert.deepEqual(rows.map(row => row.id), [3, 7, 6, 5, 4, 2, 1]);
  assert.deepEqual(archived.map(row => row.id), [7, 6, 4], 'removed, stale ID and duplicate name');
  assert.deepEqual(byId.get('suite-1'), { trades: 3, wins: 1, losses: 1, flat: 1, liquidated: 1,
    netPct: -97, meanNetPct: -97 / 3, rows: [loss, legacy, win] });
  assert.deepEqual(byId.get('custom-2').rows, [stored[4]]);
  assert.equal(byId.get('custom-3').meanNetPct, null);
  assert.equal(botOutcomes([], roster, market).byId.get('suite-1').trades, 0, 'clearing history resets saved results');
});

test('totals count trades ahead after fees, the net total and liquidations; a live row has no net', () => {
  const record = tradeRecord(paperResult(), { symbol: 'SOL', page: '1000x', timeframeS: 30 });
  const totals = tradeTotals([record, { ...record, netPct: -100, liquidated: true, moveBp: -170 }, { ...record, mode: 'live', netPct: null, liquidated: null, moveBp: 2 }]);
  assert.deepEqual(totals, { n: 3, paid: 2, ahead: 1, netPct: -97, liquidated: 1, moveBp: -148, real: 0, realAhead: 0, realPnlUsd: 0, realMarginUsd: 0, realNetPct: 0 });
  // A live or hand row with its real result from Jupiter's history counts separately, by dollars.
  const real = tradeTotals([{ ...record, mode: 'hand', netPct: null, realPnlUsd: 1.5, marginUsd: 5, realNetPct: 30 }, { ...record, mode: 'live', netPct: null, realPnlUsd: -5, marginUsd: 5, realNetPct: -100 }]);
  assert.deepEqual([real.paid, real.real, real.realAhead, real.realPnlUsd, real.realMarginUsd, real.realNetPct], [0, 2, 1, -3.5, 10, -35]);
  assert.equal(tradeRecord({ ...paperResult(), mode: 'hand', paper: false }, { symbol: 'SOL', page: '1000x', timeframeS: 30 }).mode, 'hand');
  assert.equal(rulesText({ closeOnOpposite: true, closeOnSecondOpposite: true, hasStop: true }), 'opposite+second-opposite+stop-loss');
});
