#!/usr/bin/env node
/**
 * Check the window's 1000x payout arithmetic against Jupiter's real settlements.
 *
 *   node tools/verify-1000x-payout.mjs [--write-fixture test/fixtures/1000x-real-closes.json] [--per-wallet 100]
 *
 * It reads Jupiter's public list of open positions (https://yolo-api.jup.ag/positions) for the wallets trading now, then
 * each wallet's public history of closed positions (/history/<wallet>/positions, the page's own History tab), and
 * recomputes every close and liquidation with quotePosition (src/1000x/scalp-model.js). The result is exact or it is
 * not: the program settles in micro-JupUSD. Exit 1 when any position differs, which is how a change to the House rules
 * (the win fee, close fee or cap, which the 1000x team can change) would show up.
 *
 * Read-only public GETs. With --write-fixture it keeps a sample of the positions for the test suite without wallets,
 * position ids, signatures or times: side, leverage, margin, size, entry, exit, realized PnL and close reason only.
 */
import fs from 'node:fs';
import { quotePosition } from '../src/1000x/scalp-model.js';

const API = 'https://yolo-api.jup.ag';
const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : null; };
const perWallet = Number(arg('--per-wallet') ?? 100), fixturePath = arg('--write-fixture');
const get = async url => { const res = await fetch(url, { headers: { accept: 'application/json' } }); if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`); return res.json(); };

/** One closed position, recomputed. Returns null for a row this check cannot read. */
export function check(row) {
  try {
    const margin = BigInt(row.margin), notional = BigInt(row.notional), entry = BigInt(row.entryPrice), exit = BigInt(row.exitPrice), real = BigInt(row.realizedPnl);
    if (row.closeReason === 'liquidate') return { kind: 'liquidation', ok: real === -margin, real, model: -margin };
    const q = quotePosition({ margin, notional, entry, mark: exit, side: row.side });
    return { kind: real > 0n ? 'win' : 'loss', ok: q.payout - margin === real, real, model: q.payout - margin };
  } catch { return null; }
}

async function main() {
  const open = await get(`${API}/positions`);
  const wallets = [...new Set((open.positions ?? []).map(p => p.owner).filter(o => typeof o === 'string' && /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(o)))];
  const rows = new Map();
  for (const wallet of wallets) {
    const history = await get(`${API}/history/${wallet}/positions?limit=${perWallet}`);
    for (const row of Array.isArray(history) ? history : history.positions ?? []) if (row?.id) rows.set(row.id, row);
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  const tally = { wallets: wallets.length, positions: 0, unreadable: 0, wins: 0, losses: 0, liquidations: 0, exact: 0, mismatched: 0 };
  const mismatches = [], kept = [];
  for (const row of rows.values()) {
    const result = check(row);
    if (!result) { tally.unreadable += 1; continue; }
    tally.positions += 1;
    tally[{ win: 'wins', loss: 'losses', liquidation: 'liquidations' }[result.kind]] += 1;
    if (result.ok) tally.exact += 1;
    else { tally.mismatched += 1; if (mismatches.length < 10) mismatches.push({ side: row.side, leverage: row.leverage, margin: row.margin, notional: row.notional, entry: row.entryPrice, exit: row.exitPrice, real: row.realizedPnl, model: String(result.model), reason: row.closeReason }); }
    kept.push({ kind: result.kind, side: row.side, leverage: row.leverage, margin: row.margin, notional: row.notional, entryPrice: row.entryPrice, exitPrice: row.exitPrice, realizedPnl: row.realizedPnl, closeReason: row.closeReason });
  }
  if (fixturePath) {
    // A spread of every kind: all wins above $50 of profit (the curve's far end), then an even sample of the rest.
    const pick = (list, n) => list.length <= n ? list : list.filter((_, i) => i % Math.ceil(list.length / n) === 0);
    const wins = kept.filter(r => r.kind === 'win'), big = wins.filter(r => BigInt(r.realizedPnl) > 50_000_000n);
    const sample = [...big.slice(0, 40), ...pick(wins.filter(r => !big.includes(r)), 160), ...pick(kept.filter(r => r.kind === 'loss'), 120), ...pick(kept.filter(r => r.kind === 'liquidation'), 40)];
    fs.writeFileSync(fixturePath, JSON.stringify({ source: `${API}/history/<wallet>/positions`, read: new Date().toISOString().slice(0, 10), note: 'Real 1000x closes, without wallets, ids, signatures or times. Prices are scaled by 1e12; money by 1e6 (JupUSD).', positions: sample.map(({ kind, ...rest }) => rest) }) + '\n');
    tally.fixture = { path: fixturePath, positions: sample.length };
  }
  console.log(JSON.stringify({ ...tally, mismatches }, null, 1));
  process.exitCode = tally.mismatched || !tally.positions ? 1 : 0;
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch(error => { console.error(error.message); process.exitCode = 2; });
