// Replay ZEC on the later, previously recorded day. No extension state is read.
import { readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { createHash } from 'node:crypto';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { replay, costScreen } from './adaptive_study.mjs';

const ticks = raw => gunzipSync(raw).toString().trim().split('\n').map(line => JSON.parse(line));
const hash = raw => createHash('sha256').update(raw).digest('hex');
const train = readFileSync(new URL('../json/scalp-1s-20261127/ticks-live.jsonl.gz', import.meta.url));
const raw = readFileSync(join(homedir(), '.local/share/solmargintrader/research/scalp-1s-coins-20261128/ticks.jsonl.gz'));
if (hash(raw) !== '138c1eabaf6dd48bc29e1d14c0502884821efade62bba26a40341741fa737384') {
  throw Error('Changed day archive');
}
const first = ticks(train);
const day = ticks(raw).filter(t => t.a === 'ZEC');
const end = Math.max(...first.map(t => Math.max(t.r, t.e)));
if (day.some(t => Math.min(t.r, t.e) <= end)) throw Error('Overlap');
const seeds = ['ZEC','BTC','ETH','HYPE','SOL'].map(a => replay(a, first).checkpoint);
const mean = xs => xs.reduce((a,b) => a+b,0) / xs.length;
const pooled = seeds[0].w.map((_,i) => mean(seeds.map(s => s.w[i])));
const { coverage, rows } = replay('ZEC',day,seeds[0],pooled);
if (!rows.length || coverage.settled !== rows.length) throw Error('Unmatched outcomes');
const maeBp = Object.fromEntries(Object.keys(rows[0].forecasts).map(k =>
  [k,mean(rows.map(r => Math.abs(r.actual-r.forecasts[k])))]));
console.log(JSON.stringify({train:hash(train),test:hash(raw),first:day[0].r,last:day.at(-1).r,
  coverage,maeBp,adaptiveLong:costScreen(rows,'adaptive')},null,2));
