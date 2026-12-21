/** Pure, receipt-clock Classic experiments. No connection to the order path. */
import { PriceSwings } from './swings.js';
import { oracleIdentity } from './oracle-model.js';
import { LIVE_ORACLE } from './oracle-live-model.js';
import { adjusted, bustBp, classicNet } from './reversal-clock.js';

export const MARKETS = ['BTC', 'ETH', 'SOL', 'ZEC'];
export const LEVELS = [500, 600, 700, 800, 900, 1000];
export const KEYS = ['follow', 'fade'].flatMap(side => LEVELS.map(l => side + l));
export const CLEARANCE = 45_000;
const GAP = LIVE_ORACLE.graceMs;
const change = (a, b) => (b - a) / a * 10_000;
const targets = ['SOL', 'ZEC'];

function readMark(snapshot, symbol, now) {
  const q = snapshot?.quote;
  if (!Number.isSafeInteger(now) || now < 0 || now > 8.64e15 ||
      snapshot?.symbol !== symbol || snapshot.streamStatus !== 'live' ||
      !Number.isSafeInteger(now) || !Number.isFinite(q?.exchangeMs) || q.exchangeMs < 0 ||
      !Number.isSafeInteger(q.receivedMs) || q.receivedMs < q.exchangeMs || q.receivedMs > now ||
      now - q.exchangeMs > GAP || !Number.isFinite(q.price) || q.price <= 0) return null;
  try {
    return { at: q.exchangeMs, received: q.receivedMs, price: q.price, source: oracleIdentity(snapshot).source };
  } catch { return null; }
}

/** Returns reset on discontinuity. A rebroadcast cannot extend a quote lifetime. */
function append(tape, mark) {
  const last = tape.at(-1);
  if (last && mark && last.source === mark.source && mark.at === last.at && mark.price === last.price) return 'repeat';
  const reset = !mark || !last || last.source !== mark.source || mark.at <= last.at ||
    mark.received < last.received || mark.at - last.at > GAP || mark.received - last.received > GAP;
  if (reset) tape.length = 0;
  if (mark && !(last && last.source === mark.source && (mark.at <= last.at || mark.received < last.received))) {
    tape.push(mark);
    while (tape.length > 512 || tape[0].at < mark.at - 33_000) tape.shift();
  }
  return reset ? 'reset' : 'advanced';
}

function reference(tape, at, received) {
  const last = tape.findLast(q => q.at <= at && q.received < received);
  if (!last || received - last.at > GAP) return null;
  const old = tape.findLast(q => q.at <= last.at - 3000);
  if (!old || last.at - old.at > 3000 + GAP) return null;
  return Math.sign(change(old.price, last.price));
}

export class ProfitSignals {
  constructor(symbol) {
    if (!MARKETS.includes(symbol)) throw Error('Unsupported paper market');
    this.symbol = symbol;
    this.swings = new PriceSwings(symbol, 3);
    this.reset();
  }

  reset() {
    this.tape = [];
    this.peers = { BTC: [], ETH: [] };
    this.swings.reset();
    this.lastAt = null;
  }

  peer(snapshot, now) {
    const symbol = snapshot?.symbol;
    if (!targets.includes(this.symbol) || !['BTC', 'ETH'].includes(symbol)) return 'ignored';
    return append(this.peers[symbol], readMark(snapshot, symbol, now));
  }

  fresh(now) {
    const q = this.tape.at(-1);
    return !!q && Number.isSafeInteger(now) && now >= q.received && now - q.at <= GAP;
  }

  observe(snapshot, now) {
    const q = readMark(snapshot, this.symbol, now);
    const state = append(this.tape, q);
    if (state === 'repeat') return { state };
    if (state === 'reset') {
      this.swings.reset();
      this.lastAt = null;
      if (!this.tape.length) return { state };
    }
    this.swings.observe(snapshot, now);
    const swing = this.swings.read(now), latest = swing.history[0];
    const turn = latest?.confirmedAt === q.at;
    const result = { state, mark: q, turn, direction: swing.state };
    const prior = ms => this.tape.findLast(t => t.at <= q.at - ms);
    const start = prior(30_000);
    if (!start || !latest || (!turn && this.lastAt !== null && q.received - this.lastAt < 5000)) return result;
    const sign = swing.state === 'up' ? 1 : -1;
    const speed = sign * change(prior(2000).price, q.price);
    const previous = sign * change(prior(4000).price, prior(2000).price);
    const acceleration = speed - previous;
    const prices = this.tape.map(t => t.price);
    const range = change(Math.min(...prices), Math.max(...prices));
    const drift = change(start.price, q.price);
    const regime = range < 5 ? 'quiet' : range >= 20 ? 'volatile'
      : Math.abs(drift) >= 0.65 * range ? 'trend' : 'range';
    const exhausted = previous >= 1 && acceleration <= -1 && (speed <= 0 || swing.retraceBp >= 1);
    const previousSize = Math.abs(latest.legBp ?? 0);
    const progress = Math.abs(swing.legBp);
    const extended = progress >= Math.max(6, previousSize);
    let cross = 'reference';
    if (targets.includes(this.symbol)) {
      const sides = Object.values(this.peers).map(t => reference(t, q.at, q.received));
      cross = sides.includes(null) ? 'unavailable' : sides.every(v => v === sign) ? 'agree'
        : sides.every(v => v === -sign) ? 'oppose' : 'mixed';
    }
    if (![speed, acceleration, range, drift, progress, previousSize].every(Number.isFinite)) return result;
    this.lastAt = q.received;
    result.signal = { symbol: this.symbol, at: q.received, trigger: turn ? 'turn' : 'refresh',
      direction: swing.state, regime, exhausted, cross, speed, acceleration, extended,
      age: swing.elapsedMs, progress, retrace: swing.retraceBp, previousSize };
    return result;
  }
}

/** Advance an independent hypothetical leg using exchange marks strictly
 * after the decision. A barrier reached during the lock is terminal. */
export function leg(at, direction, key, stress = false) {
  if (!KEYS.includes(key) || !['up', 'down'].includes(direction)) throw Error('Unknown Classic arm');
  const leverage = Number(key.match(/\d+$/)[0]);
  const side = (direction === 'up' ? 1 : -1) * (key.startsWith('follow') ? 1 : -1);
  const slip = stress ? side * 0.5 / 10_000 : 0;
  const barrier = -bustBp(leverage);
  let entry, closeAt, outcome;
  return mark => {
    if (outcome || mark.at < at + 2000) return outcome;
    if (!entry) {
      entry = mark.price * (1 + slip);
      closeAt = mark.at + 15_000 + (stress ? 10_000 : 5000);
    }
    const closing = mark.at >= closeAt;
    const bp = side * change(entry, closing ? mark.price * (1 - slip) : mark.price);
    const bust = bp <= barrier + 1e-9;
    if (bust || closing || adjusted(bp, leverage) >= 30) {
      outcome = { net: classicNet(bp, leverage), bust: Number(bust), endMs: mark.received };
    }
    return outcome;
  };
}

// Each estimate comes from a nested training cohort. The fixed minimum
// support and shrinkage prevent sparse combinations dominating a decision.
export function cells(s, omit = '') {
  const speed = s.speed >= 2 ? '+' : s.speed <= -1 ? '-' : '=';
  const pulse = s.acceleration > 1 ? '+' : s.acceleration < -1 ? '-' : '=';
  const common = s.symbol + '/' + s.trigger;
  const coarse = common + '/' + (omit === 'regime' ? '*' : s.regime);
  const fine = coarse + '/' + speed + (s.extended ? 'L' : 'S') + (s.age > 10_000 ? 'o' : 'y');
  const dynamics = fine + '/' + pulse + (s.retrace >= 1 ? 'r' : 'c') + (s.previousSize >= 10 ? 'b' : 's');
  const keys = [s.symbol, common, coarse, fine, dynamics];
  if (['agree', 'oppose', 'mixed'].includes(s.cross) && omit !== 'cross') keys.push(fine + '/peer/' + s.cross);
  return keys;
}

export function unpack(values) {
  const [samples, remainingBp, remainingSec] = values;
  const byKey = {};
  KEYS.forEach((key, i) => {
    const [win, bust, net, stress, large] = values.slice(3 + i * 5, 8 + i * 5);
    byKey[key] = { win, bust, net, stress, large, leverage: LEVELS[i % LEVELS.length] };
  });
  return { samples, remainingBp, remainingSec, byKey };
}

function estimate(s, model, omit) {
  let vector;
  for (const name of cells(s, omit)) {
    const row = model.cells[name];
    if (!row || row[0] < 60) continue;
    if (!Array.isArray(row) || !Number.isSafeInteger(row[0]) || row.length !== 3 + KEYS.length * 5 ||
        !row.every(Number.isFinite) || row[1] < 0 || row[2] < 0 || row[2] > 30 ||
        KEYS.some((_, i) => {
          const [win, bust, , , large] = row.slice(3 + i * 5, 8 + i * 5);
          return win < 0 || win > 1 || bust < 0 || bust > 1 || large < 0 || large > win;
        })) throw Error('Invalid profit model support');
    if (!vector) vector = row.slice();
    else {
      const weight = row[0] / (row[0] + 100);
      for (let i = 1; i < row.length; i++) vector[i] += (row[i] - vector[i]) * weight;
      vector[0] = Math.min(vector[0], row[0]);
    }
  }
  if (!vector || vector.length !== 3 + KEYS.length * 5 || !vector.every(Number.isFinite))
    throw Error('Missing profit model support');
  return unpack(vector);
}

const score = v => Math.min(v.net, v.stress);
function best(byKey, keys, objective = score) {
  return keys.reduce((a, b) => objective(byKey[b]) > objective(byKey[a]) ? b : a);
}

function select(s, est, omit = '') {
  const { byKey } = est;
  // An exhausted leg or unanimous contrary references can veto following.
  // Keep a high-upside exception only when it also passes the net and risk gates.
  const reasons = [];
  const candidates = KEYS.filter(key => {
    const v = byKey[key];
    if (score(v) <= 0 || v.bust > 0.12) return false;
    const veto = key.startsWith('follow') && ((omit !== 'exhaustion' && s.exhausted) ||
      (omit !== 'cross' && s.cross === 'oppose'));
    if (veto && (omit === 'retention' || v.large < 0.05)) {
      reasons.push('Momentum or peer veto');
      return false;
    }
    return true;
  });
  if (!candidates.length) return { key: 'cash', rationale: reasons[0] ?? 'No positive stressed edge within 12% bust risk' };
  const key = best(byKey, candidates);
  return { key, rationale: 'Positive net in both scenarios, within modeled bust limit' };
}

export function predict(s, model, comparisons = false) {
  if (!model?.cells || model.schema !== 1 || !Number.isSafeInteger(model.endMs) || model.endMs < 0 ||
      !Number.isSafeInteger(s?.at) || s.at < model.endMs || !MARKETS.includes(s.symbol) ||
      !['up', 'down'].includes(s.direction))
    throw Error('Profit model unavailable for this date');
  const e = estimate(s, model), { byKey } = e;
  const { key, rationale } = select(s, e);
  const side = prefix => byKey[key.startsWith(prefix) ? key : best(byKey, KEYS.filter(k => k.startsWith(prefix)))];
  const forecast = { at: s.at, direction: s.direction, regime: s.regime, cross: s.cross, exhausted: s.exhausted,
    remainingBp: e.remainingBp, remainingSec: e.remainingSec, samples: e.samples, rationale,
    confidence: e.samples >= 500 ? 'strong' : e.samples >= 150 ? 'moderate' : 'limited',
    follow: side('follow'), fade: side('fade'), leverage: byKey[key]?.leverage ?? null,
    action: key === 'cash' ? key : key.startsWith('follow') ? 'follow' : 'fade' };
  if (!comparisons) return forecast;
  const baseline = unpack(model.cells[s.symbol]);
  const flat = estimate(s, model, 'regime');
  const fixed = best(byKey, ['follow1000', 'fade1000'], v => v.net);
  const adaptive = best(byKey, KEYS);
  const decisions = {
    policy: key,
    edge: byKey.follow1000.net > 0 ? 'follow1000' : 'cash',
    distance: e.remainingBp > 2.633 && e.remainingSec >= 2 ? 'follow1000' : 'cash',
    choice: byKey[fixed].net > 0 ? fixed : 'cash',
    adaptive: score(byKey[adaptive]) > 0 ? adaptive : 'cash',
    exhaustion: s.exhausted ? 'fade1000' : 'follow1000',
    cross: s.cross === 'agree' ? 'follow1000' : 'cash',
    regime: score(byKey.follow1000) > 0 ? 'follow1000' : 'cash',
    retention: byKey.follow1000.large >= 0.05 ? 'follow1000' : 'cash',
    noCross: select(s, estimate(s, model, 'cross'), 'cross').key,
    noRegime: select(s, flat).key,
    noExhaustion: select(s, e, 'exhaustion').key,
    noRetention: select(s, e, 'retention').key,
  };
  return { forecast, baseline, decisions };
}
