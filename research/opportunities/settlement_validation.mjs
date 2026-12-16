// Research only. No requests on import or replay. Capture uses the same public
// history endpoints as Jupiter's verifier, retaining all unique readable rows.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { AutoTrader } from '../../extension/src/1000x/scalp-auto.js';
import { SCALP_BOT_SUITE } from '../../extension/src/1000x/scalp-bots-data.js';
import { quotePosition, winFee } from '../../extension/src/1000x/scalp-model.js';
import { seeded } from '../../extension/tools/lib/scalp-backtest.mjs';
import { observe, run } from './volatility_tests.mjs';

const api = 'https://yolo-api.jup.ag';
const hash = raw => createHash('sha256').update(raw).digest('hex');
const fields = ['side','leverage','margin','notional','entryPrice','exitPrice','realizedPnl','closeReason'];

export function sanitize(row) {
  if (!['long','short'].includes(row.side) || !['liquidate','close','force_close','take_profit'].includes(row.closeReason)
      || !Number.isInteger(row.leverage) || row.leverage <= 0 || row.leverage > 1000
      || !fields.slice(2,6).every(k => typeof row[k] === 'string' && /^[1-9]\d{0,29}$/.test(row[k]))
      || typeof row.realizedPnl !== 'string' || !/^-?\d{1,30}$/.test(row.realizedPnl)) {
    throw Error('Unrecognized settlement schema');
  }
  return Object.fromEntries(fields.map(k => [k,row[k]]));
}

async function capture() {
  const get = async path => {
    const response = await fetch(api + path, {signal: AbortSignal.timeout(15000)});
    if (!response.ok) throw Error('History unavailable');
    return response.json();
  };
  const open = await get('/positions');
  const wallets = new Set(open.positions.map(r => r.owner).filter(w => /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(w)));
  const rows = new Map(), limit = 35;
  for (const wallet of wallets) {
    const history = await get('/history/' + wallet + '/positions?limit=' + limit);
    for (const row of history.positions ?? history) {
      if (!row.id) throw Error('Cannot deduplicate position');
      rows.set(row.id, sanitize(row));
    }
    await new Promise(resolve => setTimeout(resolve,250));
  }
  if (!rows.size) throw Error('Empty sample');
  // Break wallet grouping and strip account, position, timestamp and transaction metadata.
  const positions = [...rows.values()].sort((a,b) => JSON.stringify(a).localeCompare(JSON.stringify(b), 'en'));
  return {source: api + '/positions', history: api + '/history/<wallet>/positions', limit,
    read: new Date().toISOString().slice(0,10), wallets: wallets.size, positions};
}

export function documentedTerms(margin) {
  return {closeFeePpm: 100n, maxWinMultiple: 10n,
    winFeeBrackets: [[3n*margin,30_000n],[5n*margin,40_000n],[7n*margin,50_000n],[null,60_000n]]};
}

// Buffer is a trigger only. Deduct no buffer on a solvent manual close.
// Keep comparisons rational and monetary amounts in integer micro-JupUSD.
export function settle({margin,notional,entry,mark,side}, buffered = true) {
  const terms = documentedTerms(margin);
  const args = {margin,notional,entry,mark,side,...terms};
  const q = quotePosition(args);
  const adverse = side === 'long' ? entry-mark : mark-entry;
  const bufferPpm = buffered ? 400n : 0n;
  const liquidatable = notional * adverse * 1_000_000n
    >= entry * (q.available * 1_000_000n - notional * bufferPpm);
  const cap = terms.maxWinMultiple*margin;
  // A floored win fee can leave the same net at two adjacent gross profits.
  const capped = q.winNet >= cap - winFee(cap,terms.winFeeBrackets)
    && quotePosition({...args,winFeeBrackets:[]}).winNet === cap;
  return {liquidatable, capped, pnl: liquidatable ? -margin : q.payout-margin};
}

export function publicAudit() {
  const bytes = readFileSync(new URL('../results/settlement_sample.json',import.meta.url));
  const sha256 = hash(bytes);
  if (sha256 !== '1f49565ac3e6979539e1db4ccfe96bbf18291ff03ee5ea54b53bdcee9655bf8f') {
    throw Error('Changed public settlement sample');
  }
  const {positions,...meta} = JSON.parse(bytes);
  const byReason = {};
  for (const row of positions) {
    const r = sanitize(row);
    const margin = BigInt(r.margin), real = BigInt(r.realizedPnl);
    const args = {side:r.side, margin, notional:BigInt(r.notional),
      entry:BigInt(r.entryPrice), mark:BigInt(r.exitPrice)};
    const liquidation = r.closeReason === 'liquidate';
    const old = quotePosition(args), current = settle(args);
    const oldExact = (liquidation ? -margin : old.payout-margin) === real;
    const feeExact = (liquidation ? -margin :
      quotePosition({...args,...documentedTerms(margin)}).payout-margin) === real;
    const count = byReason[r.closeReason] ??= {rows:0, legacyExact:0, revisedFeeExact:0,
      revisedWithBufferExact:0, revisedResidualsMatchingLegacy:0, legacyBeyondBust:0,
      revisedBeyondBust:0, revisedAtCap:0, maxAbsErrorMicroJupUsd:0};
    count.rows++;
    count.legacyExact += +oldExact;
    count.revisedFeeExact += +feeExact;
    count.revisedWithBufferExact += +(current.pnl === real);
    count.revisedResidualsMatchingLegacy += +(current.pnl !== real && oldExact);
    count.legacyBeyondBust += +old.liquidatable;
    count.revisedBeyondBust += +current.liquidatable;
    count.revisedAtCap += +current.capped;
    count.maxAbsErrorMicroJupUsd = Math.max(count.maxAbsErrorMicroJupUsd, Math.abs(Number(current.pnl-real)));
  }
  return {...meta, sha256, positions:positions.length, byReason,
    scope:'Convenience sample of open-position owners. Most recent histories deduplicated by id. Dates and terms of individual fills unknown. Legacy and fee-only tallies assign full loss to labeled liquidations. The buffered model predicts bust independently from exit price. A match cannot prove execution timing.'};
}

const control = SCALP_BOT_SUITE.bots.find(b => b.id === 'suite-1');
const margin = 10_000_000n;
const toPrice = p => BigInt(Math.round(p*1e8));

// Preserve the pilot's AutoTrader timing, cooldown, onset masking and gap resets.
// Check the revised barriers even during the hold and close delay. If crossed,
// close the state machine immediately and value the result independently.
export function paper(tape, mask, buffered = true) {
  let clock, auto, started = 0, trades = 0, totalPnl = 0n, eligible = 0, accepted = 0;
  let liquidations = 0, capCloses = 0, timeCloses = 0;
  for (const tick of tape) {
    if (!tick) { auto = null; continue; }
    const {nowMs,price,call,signal} = tick;
    clock = nowMs;
    if (!auto) {
      auto = new AutoTrader({random: () => seeded(clock)()});
      const result = auto.start({mode:'paper', options:{...control.options,forever:true,maxTrades:1},
        payout:control.payout, call:null, nowMs});
      if (!result.ok) throw Error(result.errors.join(' '));
    }
    const p = auto.position;
    const q = p && settle({margin,notional:margin*BigInt(control.payout.leverage),
      entry:toPrice(p.entry),mark:toPrice(price),side:p.side},buffered);
    const reason = q?.liquidatable ? 'liquidated' : q?.capped ? 'cap'
      : p && nowMs-p.atMs >= 86_400_000 ? 'timeout' : null;
    if (reason) {
      auto.closed({price,nowMs,reason});
      if (reason === 'liquidated') liquidations++;
      else if (reason === 'cap') capCloses++;
      else timeCloses++;
    }
    const event = reason || auto.paperStep({nowMs,price});
    if (!reason && event === 'liquidated') throw Error('Legacy liquidation preceded revised bust');
    if (reason || event === 'closed') {
      trades++;
      totalPnl += q.pnl;
    }
    if (!call) continue;
    const block = signal && !mask[eligible] ? 'forecast veto' : '';
    if (signal) { eligible++; if (!block) accepted++; }
    if (auto.onCall({call,nowMs,price,block})?.type === 'open') started++;
  }
  const unresolved = started-trades;
  const total = Number(totalPnl*100n)/Number(margin);
  return {eligible,accepted,started,trades,unresolved,liquidations,capCloses,timeCloses,
    meanNetPctPerTrade:trades ? total/trades : null,
    adverseNetPctPerWindow:eligible ? (total-unresolved*100)/eligible : null};
}

// Identical direction-stratified permutation order and seed to vetoStudy.
function reprice(tape, buffered) {
  const entries = tape.filter(t => t?.signal);
  const mask = entries.map(t => t.allow);
  const groups = ['up','down'].map(s => entries.flatMap((t,i) => t.signal === s ? [i] : []));
  const random = seeded(20261216);
  const draws = Array.from({length:99}, () => {
    const copy = mask.slice();
    for (const group of groups) {
      for (let i = group.length-1; i > 0; i--) {
        const a = group[i], b = group[Math.floor(random()*(i+1))];
        [copy[a],copy[b]] = [copy[b],copy[a]];
      }
    }
    return paper(tape,copy,buffered);
  });
  const mean = key => {
    const xs = draws.map(d => d[key]).filter(Number.isFinite);
    return xs.length ? xs.reduce((a,b) => a+b,0)/xs.length : null;
  };
  const filtered = paper(tape,mask,buffered);
  return {control:paper(tape,mask.map(() => true),buffered),filtered,
    random:{draws:draws.length, accepted:draws[0].accepted, meanTrades:mean('trades'),
      atLeastAsGoodOnAdverseReturn:draws.filter(d => d.adverseNetPctPerWindow >= filtered.adverseNetPctPerWindow).length,
      meanUnresolved:mean('unresolved'), meanLiquidations:mean('liquidations'),
      meanNetPctPerTrade:mean('meanNetPctPerTrade'), adverseNetPctPerWindow:mean('adverseNetPctPerWindow')}};
}

const short = new URL('../json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz',import.meta.url);
const full = join(homedir(),'.local/share/solmargintrader/research/scalp-1s-coins-20261128/ticks.jsonl.gz');
const pins = ['63f3f9731c5345edda789e0edf77f4350a381b4c2ee24539f05278f6a9d69478',
  '138c1eabaf6dd48bc29e1d14c0502884821efade62bba26a40341741fa737384'];

export function study(paths = [short,full]) {
  if (!paths.length || paths.length > pins.length) throw Error('Expected one or two pinned ZEC sessions');
  const {training,sessions} = run(paths);
  return {
    docs: {read:'2026-12-16',
      fees:{url:'https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees.md',
        sha256:'bad3fb99a517e97ddbf1d7bb5cfc19e67665aee621cb244454a9d2ccc3416355'},
      trading:{url:'https://docs.jup.ag/user-docs/trade/1000x/trading.md',
        sha256:'b4cca93b25d1f6595fa2e9d0c470400091696e313297168c98953e041d0505a9'}},
    settlements:publicAudit(),
    terms:{marginJupUsd:10, leverage:control.payout.leverage, openingAndFundingFees:0, deadbandBp:0.2,
      legacy:{closeFeeBp:0.2, bufferBp:0, bustBp:9.8, adjustedCapMultiple:25,
        winFeePct:[3,4,5], bracketEndsJupUsd:[5000,10000]},
      revised:{closeFeeBp:1, bufferBp:4, bustBp:5, adjustedCapMultiple:10,
        winFeePct:[3,4,5,6], bracketEndsInMargins:[3,5,7]}},
    scope:'Counterfactual ZEC paper pilot under documented terms. The zero-buffer ablation isolates the trigger effect under revised fees. Each unresolved intent loses one stake in adverse return per eligible onset. First observed barrier crossing assumes immediate keeper settlement. Oracle ticks do not establish fills. Excludes network fees, swap, rent and delayed payouts. House settings can change.',
    trainingSha256:training.sha256, modelSha256:training.modelSha256,
    sessions:sessions.map(({sha256,first,end,paper:legacy},i) => {
      const raw = readFileSync(paths[i]);
      if (sha256 !== pins[i] || hash(raw) !== sha256) throw Error('Changed ZEC archive');
      const ticks = gunzipSync(raw).toString().trim().split('\n').map(s => JSON.parse(s));
      const {tape} = observe(ticks,training);
      return {sha256,first,end,legacy,revisedWithoutBuffer:reprice(tape,false),revised:reprice(tape,true)};
    })};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv[2] === '--capture') console.log(JSON.stringify(await capture()));
  else if (process.argv[2] === '--bundled-only') console.log(JSON.stringify(study([short]),null,2));
  else if (!process.argv[2]) console.log(JSON.stringify(study(),null,2));
  else throw Error('Expected --capture, --bundled-only or no arguments');
}
