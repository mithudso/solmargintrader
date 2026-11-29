import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

import { quotePosition, winFee, payoutPercent } from '../src/1000x/scalp-model.js';
import { check } from '../tools/verify-1000x-payout.mjs';

const fixture = JSON.parse(fs.readFileSync(new URL('./fixtures/1000x-real-closes.json', import.meta.url)));

test('the payout reproduces Jupiter\'s real settlement to the micro-dollar on every recorded close and liquidation', () => {
  const kinds = { win: 0, loss: 0, liquidation: 0 };
  for (const row of fixture.positions) {
    const result = check(row);
    assert.ok(result, 'readable');
    kinds[result.kind] += 1;
    assert.equal(result.model, result.real, `${row.side} ${row.leverage}x ${row.closeReason}: model ${result.model} vs real ${result.real}`);
  }
  assert.ok(kinds.win >= 100 && kinds.loss >= 50 && kinds.liquidation >= 20, JSON.stringify(kinds));
  // The close fee is real: closes inside the 0.2 bp deadband lost exactly 0.2 bp of their size.
  const feeOnly = fixture.positions.filter(row => row.closeReason !== 'liquidate' && BigInt(row.realizedPnl) === -(BigInt(row.notional) * 20n / 1_000_000n));
  assert.ok(feeOnly.length >= 3, `closes that paid only the close fee: ${feeOnly.length}`);
});

test('the payout gives Jupiter\'s published examples, and the win fee rises by bracket', () => {
  // docs.jup.ag/user-docs/trade/1000x/profit-and-fees (2026-11-29): 10 JupUSD at 1,000x, a $10,000 position.
  const entry = 100_000_000_000_000n, margin = 10_000_000n, notional = 10_000_000_000n;
  for (const [movePpm, cents] of [[20n, -20], [100n, -4], [500n, 247], [1_000n, 649], [2_000n, 1_499], [10_000n, 8_460]]) {
    const q = quotePosition({ margin, notional, entry, mark: entry + entry * movePpm / 1_000_000n, side: 'long' });
    assert.equal(Math.round(Number(q.payout - margin) / 10_000), cents, `${movePpm} ppm`);
  }
  const capped = quotePosition({ margin, notional, entry, mark: entry * 103n / 100n, side: 'long' });
  assert.equal(capped.payout - margin, 242_300_000n, 'the 25x cap less the 3% win fee and the close fee');
  // 3% of the first $5,000, 4% of the next $5,000 and 5% of the last $2,000: $450.
  assert.equal(winFee(12_000_000_000n), 450_000_000n);
  assert.equal(winFee(5_000_000_000n), 150_000_000n);
  assert.equal(winFee(7_500_000_000n), 250_000_000n);
  assert.equal(winFee(0n), 0n);
  // $1,000 collateral can win $25,000 before the fee: the brackets take $1,100 ($150 + $200 + $750), not a flat 3%'s $750.
  const big = quotePosition({ margin: 1_000_000_000n, notional: 1_000_000_000_000n, entry, mark: entry * 103n / 100n, side: 'long' });
  assert.equal(big.winNet, 25_000_000_000n - 1_100_000_000n);
  // The paper figure, % of collateral, is unchanged for small collateral.
  assert.equal(payoutPercent({ entry: 100, mark: 100.01, side: 'long', leverage: 1000 }).percent.toFixed(1), '-0.4');
});
