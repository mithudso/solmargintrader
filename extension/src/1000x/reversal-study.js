/** Paper-only Classic forecasts. No candles, order actions, or fitted-in-browser thresholds.
 * The byte digest pins both prior studies and the ordering of the training examples. */
export const MODEL_SHA = 'd9e13579c6ca457759cc5f371365999e948b878099ddea6adf93f6dc8c38eb44';
export const ASSETS = ['BTC', 'ETH', 'SOL', 'ZEC'];
export const TARGETS = ['early_bust', 'touch_even', 'mfe_bp', 'remaining_sec', 'net'];
const features = ['bp', 'sign', 'local_rms', 'progress', 'retreat', 'last_second'];
const clip = x => Math.max(-5, Math.min(5, x));
const finite = Number.isFinite;

export async function readBundle(bytes, asset) {
  if (!ASSETS.includes(asset) || bytes?.byteLength !== 2268060) throw new Error('Wrong model bundle');
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  if (Array.from(hash, b => b.toString(16).padStart(2, '0')).join('') !== MODEL_SHA) throw new Error('Model checksum mismatch');
  const { prior, models } = JSON.parse(new TextDecoder().decode(bytes));
  return { prior: prior[asset], 3: models[asset + '-3'], 6: models[asset + '-6'] };
}

// Fit chronology and tie order match joint_model.py. All five labels share the same neighbors.
export function forecast(bundle, asset, event) {
  const { features: raw, observation: sec } = event;
  const model = bundle?.[sec];
  if (![3, 6].includes(sec) || !ASSETS.includes(asset) || model?.cohort?.symbol !== asset ||
      model.cohort.observation !== sec || model.features.join() !== features.join() ||
      model.targets.join() !== TARGETS.join() || !Array.isArray(raw) || raw.length !== 6 ||
      !raw.every(finite) || typeof event.retraced !== 'boolean') return null;
  const { neighbors: n, stack, cutoffs } = model;
  if (n.x.length !== n.y.length || n.x.length < 80) return null;
  const z = raw.map((v, i) => clip((v - n.mean[i]) / n.scale[i]));
  const distances = n.x.map((row, i) => {
    let d = 0;
    for (let k = 0; k < z.length; ++k) d += (row[k] - z[k]) ** 2;
    return { d, i };
  });
  distances.sort((a, b) => a.d - b.d || a.i - b.i);
  const sums = TARGETS.map(() => 0);
  let best = -Infinity;
  for (const { i } of distances.slice(0, 80)) {
    for (let j = 0; j < sums.length; ++j) sums[j] += n.y[i][j];
    best = Math.max(best, n.y[i][4]);
  }
  const p = sums.map(s => s / 80);
  const predicted = Object.fromEntries(TARGETS.map((name, i) => [name, p[i]]));
  const joint = stack.intercept + stack.columns.reduce((s, j, i) =>
    s + (p[j] - stack.mean[i]) / stack.scale[i] * stack.weights[i], 0);
  const withoutBest = (sums[4] - best) / 79;
  if (![...p, joint, withoutBest, ...Object.values(cutoffs)].every(finite)) return null;
  const keep = {
    all: true,
    joint: joint > 0,
    // New exploratory comparison. Never replace the registered joint run or its controls.
    robust: joint > 0 && withoutBest > 0 && !event.retraced,
    rank: joint >= cutoffs.rank,
    early_bust: p[0] <= cutoffs.early_bust,
    touch_even: p[1] >= cutoffs.touch_even,
    mfe_bp: p[2] >= cutoffs.mfe_bp,
    remaining_sec: p[3] <= cutoffs.remaining_sec,
    net: p[4] >= cutoffs.net,
  };
  if (sec === 3) {
    const old = bundle.prior;
    const risk = old.center[1] + raw.reduce((s, v, i) =>
      s + (clip((v - old.mean[i]) / old.scale[i]) - old.offset[i]) * old.coefficients[i][1], 0);
    if (!finite(risk) || !finite(old.risk_cutoff)) return null;
    keep.old_risk = Math.min(1, Math.max(0, risk)) <= old.risk_cutoff;
  }
  return { predicted, joint, withoutBest, keep };
}

export const RULES = {
  joint: ['Positive net', 'Only when the five forecasts together predict a positive net return.'],
  robust: ['Before retrace', 'Exploratory. Require positive combined net, a positive neighbor mean without the best win, and no observed half retracement.'],
  all: ['Every jump', 'Take the opposite side of each qualifying jump.'],
  old_risk: ['Prior risk', 'Original low predicted liquidation screen at three seconds.'],
  early_bust: ['Low bust risk', 'Low chance of liquidation during the 15-second lock.'],
  touch_even: ['Cost hurdle', 'High chance of clearing costs before liquidation or exit.'],
  mfe_bp: ['Large move', 'Largest expected favorable move before absorption or exit.'],
  remaining_sec: ['Short wait', 'Shortest expected wait for a half retracement, including jumps that have already retraced.'],
  net: ['Direct net', 'Upper tail of neighbor mean payout, even when negative.'],
  rank: ['Joint rank', 'Upper tail of combined forecasts, even when negative.'],
};

export const LIMIT = 500;
export const historyKey = asset => 'reversal:classic:v1:' + MODEL_SHA + ':' + asset;
const fields = ['net', 'net_slip', 'net_fast', 'net_slow', 'mfe_bp', 'remaining_sec'];
const bit = v => v === 0 || v === 1;
export function validRecord(r) {
  return r && Number.isSafeInteger(r.at) && r.at > 0 && [3, 6].includes(r.observation) &&
    Number.isSafeInteger(r.decision) && r.decision >= r.at + r.observation * 1000 &&
    r.decision <= r.at + (r.observation + 1) * 1000 &&
    (r.sign === 1 || r.sign === -1) && finite(r.bp) && r.bp >= 3 - 1e-9 &&
    fields.every(k => finite(r[k])) && bit(r.bust) && bit(r.early_bust) && r.early_bust <= r.bust &&
    ['net', 'net_slip', 'net_fast', 'net_slow'].every(k => r[k] >= -100 && r[k] <= 3000) &&
    (r.net === -100) === Boolean(r.bust) &&
    r.remaining_sec >= 0 && r.remaining_sec <= 30 && r.mfe_bp >= 0 &&
    typeof r.censored === 'boolean' && typeof r.touch_even === 'boolean' && typeof r.retracedBefore === 'boolean' &&
    (!r.censored || r.remaining_sec === 30) && (!r.retracedBefore || r.remaining_sec === 0) &&
    [r.joint, r.withoutBest, ...TARGETS.map(t => r.predicted?.[t])].every(finite) &&
    Object.keys(RULES).every(k => (k === 'old_risk' && r.observation === 6) || typeof r.keep?.[k] === 'boolean') &&
    ['early_bust', 'touch_even'].every(k => r.predicted[k] >= 0 && r.predicted[k] <= 1) &&
    r.predicted.remaining_sec >= 0 && r.predicted.remaining_sec <= 30 && r.predicted.mfe_bp >= 0 &&
    r.keep.all && r.keep.joint === (r.joint > 0) &&
    r.keep.robust === (r.joint > 0 && r.withoutBest > 0 && !r.retracedBefore);
}

export function mergeHistory(old, fresh) {
  // Concurrent windows may have watched the same trigger. Never replace its first result.
  const unique = new Map();
  for (const row of [...(Array.isArray(old) ? old : []), ...fresh]) {
    if (!validRecord(row)) continue;
    const key = row.at + '/' + row.observation;
    if (!unique.has(key)) unique.set(key, row);
  }
  return [...unique.values()].sort((a, b) => b.at - a.at || a.observation - b.observation).slice(0, LIMIT);
}

export class ReversalStudy {
  pending = new Map();
  constructor(asset, bundle) {
    this.asset = asset;
    this.bundle = bundle;
  }

  consume(event) {
    const { observation, at } = event;
    if (event.type === 'cancel') {
      for (const [sec, p] of this.pending) {
        if (p.at === at && (!observation || sec === observation)) this.pending.delete(sec);
      }
      return null;
    }
    const prior = this.pending.get(observation);
    if (event.type === 'decision') {
      if (prior?.at === at) return null;
      const prediction = forecast(this.bundle, this.asset, event);
      this.pending.delete(observation);
      if (prediction) this.pending.set(observation, {
        at, observation, ...prediction, decision: event.decision, retracedBefore: event.retraced,
        sign: event.sign, bp: event.bp,
      });
      return null;
    }
    if (event.type !== 'outcome' || prior?.at !== at) return null;
    this.pending.delete(observation);
    const row = { ...prior };
    for (const k of [...fields, 'bust', 'early_bust', 'touch_even', 'censored']) row[k] = event[k];
    return validRecord(row) ? row : null;
  }
}

export function summarize(records, sec, matchedOnly = false) {
  // Two windows can receive the same mark yet disagree about the preceding
  // price. Only pair identical impulses from the same observation start.
  const receiptKey = r => [r.at, r.decision - 1000 * r.observation, r.sign, r.bp].join('/');
  const other = new Set(records.filter(r => r.observation !== sec).map(receiptKey));
  const available = records.filter(r => r.observation === sec);
  const matched = available.filter(r => other.has(receiptKey(r)));
  const data = matchedOnly ? matched : available;
  const unresolved = data.filter(r => !r.retracedBefore);
  const mean = (rows, f) => rows.length ? rows.reduce((s, r) => s + f(r), 0) / rows.length : null;
  const touched = data.filter(r => r.touch_even);
  const policies = Object.keys(RULES).filter(k => k !== 'old_risk' || sec === 3).map(name => {
    const taken = data.filter(r => r.keep[name]);
    const total = taken.reduce((s, r) => s + r.net, 0);
    const [best = null, second] = taken.map(r => r.net).sort((a, b) => b - a);
    return { name, kept: taken.length, n: data.length, best,
      net: taken.length ? total / taken.length : null,
      perSignal: data.length ? total / data.length : null,
      withoutBest: taken.length > 1 ? (total - best) / (taken.length - 1) : null,
      withoutTwo: taken.length > 2 ? (total - best - second) / (taken.length - 2) : null,
      bust: mean(taken, r => r.bust), slip: mean(taken, r => r.net_slip),
      fast: mean(taken, r => r.net_fast), slow: mean(taken, r => r.net_slow),
    };
  });
  return { policies, n: data.length, touches: touched.length, survived: touched.filter(r => r.net > 0).length,
    paired: matched.length, available: available.length,
    capped: data.filter(r => r.censored).length, active: unresolved.length,
    openWaitError: mean(unresolved, r => Math.abs(r.remaining_sec - r.predicted.remaining_sec)),
    waitError: mean(data, r => Math.abs(r.remaining_sec - r.predicted.remaining_sec)),
    bustBrier: mean(data, r => (r.early_bust - r.predicted.early_bust) ** 2),
    late: data.filter(r => r.bust && !r.early_bust).length };
}
