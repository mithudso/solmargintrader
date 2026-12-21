import { RULE_BY_ID } from './portfolio-signals.js';

function differences(pairs, period) {
  const deltas = pairs.map(([after, before]) => after[period].net - before[period].net).sort((a, b) => a - b);
  const n = deltas.length;
  if (!n || !deltas.every(Number.isFinite)) throw new Error('Missing paired results');
  return {
    n, higher: deltas.filter(x => x > 0).length, tied: deltas.filter(x => x === 0).length,
    median: (deltas[Math.floor((n - 1) / 2)] + deltas[Math.floor(n / 2)]) / 2,
    profitable: pairs.filter(([a]) => a[period].net > 0).length,
    baseline: pairs.filter(([, b]) => b[period].net > 0).length,
    lowerDrawdown: pairs.filter(([a, b]) => a[period].dd < b[period].dd).length,
  };
}

// Pair on symbol, signal family and the unchanged setting, never on rank.
export function profitFactors(rows) {
  const index = new Map(rows.map(row => [row.symbol + '/' + row.rule, row]));
  if (index.size !== rows.length) throw new Error('Duplicate strategy results');
  function compare(change) {
    const pairs = [];
    for (const row of rows) {
      const { kind, step, tp } = RULE_BY_ID.get(row.rule);
      if (change === 'guard' ? !tp : step !== 900) continue;
      const other = change === 'guard' ? step + '-flip' : '600-' + (tp ? 'guard' : 'flip');
      const base = index.get(row.symbol + '/' + kind + '-' + other);
      if (!base) throw new Error('Incomplete strategy comparison');
      pairs.push([row, base]);
    }
    if (pairs.length * 2 !== rows.length) throw new Error('Unpaired strategy results');
    return Object.fromEntries(['validation', 'test', 'stress'].map(p => [p, differences(pairs, p)]));
  }
  return {
    guard: compare('guard'), slower: compare('slower'),
    friction: differences(rows.map(r => [{ test: r.stress }, r]), 'test'),
    positive: rows.filter(r => r.test.net > 0).length,
    resilient: rows.filter(r => r.test.trim > 0 && r.stress.trim > 0 && r.test.net > 0 && r.stress.net > 0).length,
  };
}
