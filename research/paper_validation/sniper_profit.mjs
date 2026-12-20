/** Deterministic, offline train/evaluate protocol. Only aggregate means leave
 * the training sample. The order of events is the collector's receipt order. */
import { createHash } from 'node:crypto';
import { createWriteStream, readFileSync, writeFileSync } from 'node:fs';
import { link, mkdtemp, rm } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { pathToFileURL } from 'node:url';
import { createGzip } from 'node:zlib';
import { ProfitSignals, MARKETS, CLEARANCE, KEYS, cells, leg, predict } from '../../extension/src/1000x/profit-policy.js';
import { archiveMarks } from './swing_ticks.mjs';

const hash = s => createHash('sha256').update(s).digest('hex');
const modelPath = new URL('../../extension/src/1000x/profit-data.js', import.meta.url);
const header = '// Generated aggregate paper estimates. Reproduce with the offline Sniper study.\nexport const PROFIT_DATA = ';
export const WINDOWS = {
  train: ['2026-12-16T12:00Z', '2026-12-18T00:00Z'],
  history: ['2026-12-18T00:00Z', '2026-12-20T00:00Z'],
  later: ['2026-12-20T00:00Z', '2026-12-20T20:00Z'],
  reserved: ['2026-12-20T20:45Z', '2026-12-20T21:00Z'],
};

function snapshot(symbol, q) {
  // The archive has no address or feed identifier. Keep a distinct synthetic
  // session per market without claiming to recover its original provenance.
  return { symbol, streamStatus: 'live', sourceIdentity: { symbol, stream: 'fixed_rate@200ms',
    kind: 'oracle-ohlc', feedId: MARKETS.indexOf(symbol) + 1, marketAddress: 'A'.repeat(32) },
  quote: { exchangeMs: q.at, receivedMs: q.received, price: q.price } };
}

function actual(signal, first, tail) {
  const data = { remainingBp: 0, remainingSec: 0 };
  for (const { mark, turn } of tail) {
    if (mark.received > signal.at + 30_000 || turn) break;
    const bp = (signal.direction === 'up' ? 1 : -1) * (mark.price - first.price) / first.price * 10_000;
    if (bp > data.remainingBp) {
      data.remainingBp = bp;
      data.remainingSec = (mark.received - signal.at) / 1000;
    }
  }
  for (const key of KEYS) {
    const base = leg(signal.at, signal.direction, key), stress = leg(signal.at, signal.direction, key, true);
    let a, b;
    for (const { mark } of tail) {
      a ??= base(mark);
      b ??= stress(mark);
      if (a && b) break;
    }
    if (!a || !b) return null;
    data[key] = { ...a, stress: b.net, stressEndMs: b.endMs, stressBust: b.bust };
  }
  return data;
}

export function* opportunities(symbol, marks, peers = [], audit = {}) {
  const stream = new ProfitSignals(symbol), queue = [];
  Object.assign(audit, { marks: 0, resets: 0, decisions: 0, incomplete: 0 });
  // A null sentinel has no usable receipt clock. Assigning one would
  // create a false ordering between the reference and target markets.
  function next(iterator) {
    const row = iterator.next();
    if (!row.done && !row.value) throw Error('Unattributed receipt boundary');
    return row;
  }
  const sources = peers.map(([market, iterator]) => ({ market, iterator, next: next(iterator) }));
  function* release(complete) {
    while (queue.length && (!complete || queue.at(-1).mark.received - queue[0].mark.received >= CLEARANCE)) {
      const { mark, signal } = queue.shift();
      if (!signal) continue;
      const label = complete ? actual(signal, mark, queue) : null;
      audit.decisions++;
      if (!label) audit.incomplete++;
      yield { signal, actual: label };
    }
  }
  for (const q of marks) {
    if (!q) throw Error('Unattributed receipt boundary');
    audit.marks++;
    for (const p of sources) {
      while (!p.next.done && p.next.value.received < q.received) {
        stream.peer(snapshot(p.market, p.next.value), p.next.value.received);
        p.next = next(p.iterator);
      }
    }
    const row = stream.observe(snapshot(symbol, q), q.received);
    if (row.state === 'reset') {
      audit.resets++;
      yield* release(false);
    }
    if (!row.mark) continue;
    queue.push(row);
    yield* release(true);
  }
  yield* release(false);
  // Drain to enforce archive validation at the right boundary too.
  for (const p of sources) while (!p.next.done) p.next = next(p.iterator);
}

function* marketRows(root, startMs, endMs, receipt) {
  for (const symbol of MARKETS) {
    const audit = receipt.counts[symbol] = {};
    const peers = ['SOL', 'ZEC'].includes(symbol) ? ['BTC', 'ETH'].map(m =>
      [m, archiveMarks(root, m, startMs, endMs, receipt.peers)]) : [];
    yield* opportunities(symbol, archiveMarks(root, symbol, startMs, endMs, receipt.inputs), peers, audit);
  }
}

export function train(rows, endMs) {
  if (!Number.isSafeInteger(endMs) || endMs <= 0) throw Error('Invalid training cutoff');
  const bins = new Map();
  for (const { signal, actual: a } of rows) {
    if (!Number.isSafeInteger(signal.at) || signal.at < 0 || signal.at >= endMs) throw Error('Training decision crosses boundary');
    if (!a) continue;
    const x = [1, a.remainingBp, a.remainingSec];
    for (const key of KEYS) {
      const { net, bust, stress, endMs: end, stressEndMs } = a[key];
      if (![end, stressEndMs].every(t => Number.isSafeInteger(t) && t >= signal.at && t < endMs))
        throw Error('Training outcome crosses boundary');
      x.push(Number(net > 0), bust, net, stress, Number(net >= 100));
    }
    if (!x.every(Number.isFinite)) throw Error('Nonfinite training observation');
    for (const key of new Set([...cells(signal), ...cells(signal, 'regime')])) {
      let v = bins.get(key);
      if (!v) bins.set(key, v = new Float64Array(x.length));
      for (let i = 0; i < v.length; i++) v[i] += x[i];
    }
  }
  const estimates = {};
  for (const [key, v] of bins) {
    if (v[0] < 60) continue;
    estimates[key] = Array.from(v, (n, i) => i ? Number((n / v[0]).toFixed(6)) : n);
  }
  return { schema: 1, endMs, cells: estimates };
}

export async function run(name, root, output) {
  if (!Object.hasOwn(WINDOWS, name) || !root || !output) throw Error('Expected train|history|later|reserved ARCHIVE NEW_OUTPUT');
  const [startMs, endMs] = WINDOWS[name].map(Date.parse);
  if (endMs > Date.now()) throw Error('Window is still open');
  const receipt = { name, startMs, endMs, inputs: [], peers: [], counts: {}, identity: 'synthetic per market' };
  const rows = marketRows(root, startMs, endMs, receipt);
  if (name === 'train') {
    const model = train(rows, endMs);
    if (MARKETS.some(m => !model.cells[m])) throw Error('No training support for all markets');
    const source = header + JSON.stringify(model) + ';\n';
    writeFileSync(output, source, { flag: 'wx', mode: 0o600 });
    receipt.modelSha256 = hash(source);
    receipt.cells = Object.keys(model.cells).length;
  } else {
    const source = readFileSync(modelPath, 'utf8');
    const { PROFIT_DATA: model } = await import(modelPath.href);
    if (model.endMs !== Date.parse(WINDOWS.train[1]) || startMs < model.endMs ||
        source !== header + JSON.stringify(model) + ';\n') throw Error('Unexpected model or overlapping training');
    receipt.modelSha256 = hash(source);
    const digest = createHash('sha256');
    function* lines() {
      for (const { signal, actual } of rows) {
        const row = { symbol: signal.symbol, receivedAt: signal.at, trigger: signal.trigger,
          ...predict(signal, model, true), actual };
        const line = JSON.stringify(row) + '\n';
        digest.update(line);
        yield line;
      }
    }
    const dir = await mkdtemp(join(dirname(output), '.profit-'));
    try {
      const file = join(dir, 'data');
      await pipeline(Readable.from(lines()), createGzip({ level: 2 }), createWriteStream(file, { flags: 'wx', mode: 0o600 }));
      await link(file, output);
    } finally { await rm(dir, { recursive: true, force: true }); }
    receipt.rowsSha256 = digest.digest('hex');
  }
  return receipt;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(JSON.stringify(await run(...process.argv.slice(2))));
}
