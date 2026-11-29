import test from 'node:test';
import assert from 'node:assert/strict';

import { openPositions, matchOpened, closedResult, walletOk, HISTORY_URL, MATCH_WINDOW_MS } from '../src/1000x/live-results.js';

const WALLET = 'EMTK62aecgScjEuZqbqeGquk8cBoQF9Z4DnxQZxn8myV', OTHER = '5VWuoaM6FAnnEBWyF1W8BnN7JiX5RDnFGdH5WaRB2KsM';
const T = 1_795_950_000;
const pos = (id, over = {}) => ({ positionId: id, owner: WALLET, market: 'SOL', side: 'long', leverage: 1000, margin: '5000000', entryPrice: '100010000000000', openedAt: String(T + 3), ...over });
const pressed = { coin: 'SOL', side: 'long', leverage: 1000, entry: 100.01, entryText: '$100.0100', pressedMs: T * 1000, usd: '5' };

test('the open positions of one coin are read with their wallet and id', () => {
  const rows = openPositions({ positions: [pos('1'), pos('2', { market: 'BTC' }), pos('3', { owner: 'bad' }), pos('4', { side: 'flat' })] }, 'SOL');
  assert.deepEqual(rows, [{ positionId: '1', owner: WALLET, side: 'long', leverage: 1000, entry: 100.01, openedMs: (T + 3) * 1000, marginUsd: 5 }]);
  assert.deepEqual(openPositions(null, 'SOL'), []);
  assert.equal(walletOk(WALLET), true);
  for (const bad of ['', 'abc', '0OIl' + WALLET.slice(4), null]) assert.equal(walletOk(bad), false);
  assert.equal(HISTORY_URL(WALLET), `https://yolo-api.jup.ag/history/${WALLET}/positions?limit=25`);
});

test('the trade this window opened is the one new matching position, and anything ambiguous matches nothing', () => {
  const read = rows => openPositions({ positions: rows }, 'SOL');
  assert.equal(matchOpened(read([pos('1')]), pressed).positionId, '1');
  assert.equal(matchOpened(read([pos('1')]), pressed, { before: new Set(['1']) }), null, 'open before the press');
  assert.equal(matchOpened(read([pos('1'), pos('2', { owner: OTHER })]), pressed), null, 'two candidates: no guess');
  assert.equal(matchOpened(read([pos('1'), pos('2', { owner: OTHER })]), pressed, { wallet: WALLET }).positionId, '1', 'the known wallet decides');
  assert.equal(matchOpened(read([pos('1', { entryPrice: '100020000000000' })]), pressed), null, 'another entry price');
  assert.equal(matchOpened(read([pos('1', { side: 'short' })]), pressed), null);
  assert.equal(matchOpened(read([pos('1', { leverage: 500 })]), pressed), null);
  assert.equal(matchOpened(read([pos('1', { margin: '10000000' })]), pressed), null, 'a $5 press is a $5 position');
  assert.equal(matchOpened(read([pos('1', { margin: '10000000' })]), { ...pressed, usd: null }).positionId, '1', 'a share of the balance has no fixed margin');
  assert.equal(matchOpened(read([pos('1', { openedAt: String(T - 60) })]), pressed), null, 'opened before the press');
  assert.equal(matchOpened(read([pos('1', { openedAt: String(T + MATCH_WINDOW_MS / 1000 + 5) })]), pressed), null, 'too long after');
});

test('the real result is read from the wallet\'s closed positions', () => {
  const closed = { positionId: '1', margin: '5000000', exitPrice: '100030000000000', realizedPnl: '1520000', paid: '6520000', closeReason: 'close', closedAt: String(T + 40) };
  assert.deepEqual(closedResult([closed], '1'), { realExit: 100.03, realPnlUsd: 1.52, marginUsd: 5, paidUsd: 6.52, realNetPct: 30.4, realCloseReason: 'close', closedMs: (T + 40) * 1000 });
  assert.equal(closedResult([closed], '2'), null, 'not there yet');
  assert.equal(closedResult({ positions: [closed] }, '1').realPnlUsd, 1.52);
  assert.equal(closedResult([{ ...closed, exitPrice: '0' }], '1'), null);
  assert.equal(closedResult([{ ...closed, realizedPnl: 'x' }], '1'), null);
  assert.deepEqual(closedResult([{ ...closed, realizedPnl: '-5000000', paid: '0', closeReason: 'liquidate' }], '1').realNetPct, -100);
});
