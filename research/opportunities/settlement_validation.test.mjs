import assert from 'node:assert/strict';
import test from 'node:test';
import { quotePosition, winFee } from '../../extension/src/1000x/scalp-model.js';
import { readFileSync } from 'node:fs';
import { documentedTerms, paper, publicAudit, sanitize, settle, study } from './settlement_validation.mjs';

const margin = 10_000_000n, entry = 100_000n;
const quote = (mark, side = 'long') => quotePosition({margin, notional: margin * 1000n,
  entry, mark, side, ...documentedTerms(margin)});

test('without the buffer a flat $10 × 1000 close pays $1 and 9 bp exhausts the stake', () => {
  assert.equal(quote(entry).fee, 1_000_000n);
  for (const [side, sign] of [['long',1n], ['short',-1n]]) {
    assert.equal(quote(entry - 89n*sign, side).liquidatable, false);
    assert.equal(quote(entry - 90n*sign, side).liquidatable, true);
  }
});

test('published close examples include the deadband, progressive fees and cap', () => {
  for (const [delta,cents] of [[2,-100],[10,-84],[50,167],[100,569],[200,1419],[1000,8268],[1200,9450]]) {
    assert.equal(Math.round(Number(quote(entry + BigInt(delta)).payout - margin) / 1e4), cents);
  }
  const brackets = documentedTerms(100_000_000n).winFeeBrackets;
  assert.equal(winFee(800_000_000n, brackets), 33_000_000n);
  assert.equal(winFee(1_000_000_000n, brackets), 45_000_000n);
});

test('4 bp buffer moves liquidation to 5 bp at 1000× and 15 bp at 500×', () => {
  for (const [leverage, delta] of [[1000n,50n],[500n,150n]]) {
    for (const [side, sign] of [['long',1n],['short',-1n]]) {
      const at = ticks => settle({side, margin, entry, notional: margin*leverage, mark: entry-sign*ticks});
      assert.equal(at(delta-1n).liquidatable, false);
      assert.equal(at(delta).liquidatable, true);
      assert.equal(at(delta).pnl, -margin);
    }
  }
});

test('buffer is a trigger, leaving $41 for a $100 position closed 4.9 bp down', () => {
  const amount = 100_000_000n;
  const at = mark => settle({margin:amount, notional:amount*1000n, side:'long', entry, mark});
  assert.equal(amount + at(99_951n).pnl, 41_000_000n);
  assert.equal(amount + at(99_950n).pnl, 0n);
});

const opening = {price:100, nowMs:1, signal:'up', call:{ready:true, direction:'up', tier:'strong'}};
const fill = {price:100, nowMs:5001};

test('intrahold bust and cap close before a price retracement or pending manual exit', () => {
  for (const [price,kind,pct] of [[99.95,'liquidations',-100],[101.2,'capCloses',945]]) {
    const path = [opening,fill,{price,nowMs:5500},{price:100,nowMs:6000}];
    const pnl = paper(path,[true]);
    assert.equal(pnl[kind],1);
    assert.equal(pnl.meanNetPctPerTrade,pct);
    assert.equal(pnl.unresolved,0);
    if (price < 100) assert.equal(paper(path,[true],false).unresolved,1);
  }
});

test('paper timing retains a pending entry through the last tick and resets at gaps', () => {
  const result = paper([opening,null,{...opening,nowMs:5001}],[true,false]);
  assert.equal(result.eligible,2);
  assert.equal(result.accepted,1);
  assert.equal(result.unresolved,1);
  assert.equal(result.adverseNetPctPerWindow,-50);
  assert.equal(result.meanNetPctPerTrade,null);
  const expired = paper([opening,fill,{price:100,nowMs:5001+86_400_000}],[true]);
  assert.equal(expired.timeCloses,1);
  assert.equal(expired.meanNetPctPerTrade,-10);
});

const sample = JSON.parse(readFileSync(new URL('../results/settlement_sample.json',import.meta.url)));
const saved = JSON.parse(readFileSync(new URL('../results/settlement_validation.json',import.meta.url)));

test('the public sample contains only known financial fields, without identity metadata', () => {
  assert.deepEqual(Object.keys(sample),['source','history','limit','read','wallets','positions']);
  for (const row of sample.positions) {
    assert.deepEqual(sanitize({...row, address:'example', signature:'example', id:3, closedAt:1}),row);
  }
  assert.throws(() => sanitize({...sample.positions[0],entryPrice:'1e-10'}),/schema/);
  assert.throws(() => sanitize({...sample.positions[0],closeReason:'other'}),/schema/);
});

test('public fee and trigger validation retains seven unexplained differences', () => {
  const audit = publicAudit();
  assert.deepEqual(audit,saved.settlements);
  assert.equal(audit.positions,764);
  const {close,take_profit,force_close,liquidate} = audit.byReason;
  assert.equal(close.revisedResidualsMatchingLegacy,7);
  assert.equal(close.revisedWithBufferExact + take_profit.revisedWithBufferExact
    + force_close.revisedWithBufferExact,284);
  assert.equal(force_close.revisedAtCap,3);
  assert.equal(liquidate.legacyBeyondBust,33);
  assert.equal(liquidate.revisedBeyondBust,473);
  assert.equal(liquidate.revisedWithBufferExact,473);
});

test('replay matches both pinned arms on bundled data without private archives or network', () => {
  const short = new URL('../json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz',import.meta.url);
  const result = study([short]);
  assert.deepEqual(result,{...saved,sessions:saved.sessions.slice(0,1)});
  const [{legacy,revised,revisedWithoutBuffer}] = result.sessions;
  assert.equal(legacy.filtered.accepted,revised.filtered.accepted);
  assert.equal(revised.filtered.accepted,revised.random.accepted);
  assert.equal(revised.random.draws,99);
  assert.equal(revised.filtered.liquidations,10);
  assert.ok(revised.filtered.liquidations > revisedWithoutBuffer.filtered.liquidations);
  assert.throws(() => study([]),/pinned/);
});
