// Advisory only. A new example starts when the previous 30s forecast settles.
const H = 30;
const clip = (v, limit) => Math.max(-limit, Math.min(limit, v));
const positive = v => Number.isFinite(v) && v > 0;
export const forecastKey = asset => 'sniper:JupiterUSD:' + asset + ':30s:v1';

function restore(key, s) {
  if (s?.key === key && Number.isSafeInteger(s.end) && s.end > 0 &&
      Number.isSafeInteger(s.n) && s.n > 0 &&
      [s.mae, s.flat].every(v => Number.isFinite(v) && v >= 0) &&
      Array.isArray(s.w) && s.w.length === 4 &&
      s.w.every(v => Number.isFinite(v) && Math.abs(v) <= 2)) return s;
  return { key, end: 0, n: 0, mae: 0, flat: 0, w: [0, 0, 0, 0] };
}

export class SniperForecast {
  pending = null;
  #prices = [];
  #last = 0;

  constructor(asset, saved) {
    this.state = restore(forecastKey(asset), saved);
  }

  interrupt() {
    this.#prices = [];
    this.pending = null;
  }

  // Return a checkpoint only after scoring a previously issued prediction.
  observe(bar) {
    if (!Number.isSafeInteger(bar?.time) || bar.time <= 0 || !positive(bar.close) || bar.filled) {
      this.interrupt();
      return;
    }
    const { time, close } = bar;
    if (time <= this.#last || time <= this.state.end) return;
    if (time !== this.#last + 1) this.interrupt();
    this.#last = time;
    const p = this.#prices;
    p.push(close);
    if (p.length > H + 1) p.shift();
    if (p.length < H + 1) return;

    let checkpoint;
    const prior = this.pending;
    if (prior) {
      if (time < prior.due) return;
      const actual = 1e4 * (close / prior.base - 1);
      if (!Number.isFinite(actual)) return this.interrupt();
      const error = actual - prior.bps;
      const { w, n, mae, flat, key } = this.state;
      // Normalized least mean squares with decay for regime changes.
      // Bound the gradient, never the realized errors in the scoreboard.
      const gain = 0.15 * clip(error / prior.scale, 3) / (1 + prior.x.reduce((s, v) => s + v*v, 0));
      this.state = checkpoint = {
        key, n: n + 1, end: time,
        mae: mae + (Math.abs(error) - mae) / (n + 1),
        flat: flat + (Math.abs(actual) - flat) / (n + 1),
        w: w.map((v, i) => clip(0.995 * v + gain * prior.x[i], 2)),
      };
    }

    // Normalize 1s, 5s and 30s momentum by trailing realized volatility.
    const scale = Math.max(1, Math.hypot(...p.slice(1).map((v, i) => 1e4 * (v / p[i] - 1))));
    const x = [1, ...[1, 5, H].map(k => clip(1e4 * (close / p.at(-1-k) - 1) / scale, 3))];
    const bps = clip(scale * x.reduce((s, v, i) => s + v * this.state.w[i], 0), 100);
    const price = close * (1 + bps / 1e4);
    if (!positive(scale) || !positive(price)) this.interrupt();
    else this.pending = { due: time + H, base: close, price, bps, scale, x };
    return checkpoint;
  }

  describe(nowMs) {
    const { n, mae, flat } = this.state;
    const f = this.pending;
    const left = f && f.due + 1 - Math.floor(nowMs / 1000);
    const score = n ? `${n} settled · mean absolute error ${mae.toFixed(2)} bp vs unchanged ${flat.toFixed(2)} bp` : 'No settled forecasts';
    if (!f || !(left > 0 && left <= H)) return 'Waiting for continuous live bars · ' + score;
    return `${n ? 'Estimate' : 'Initial baseline'} $${f.price.toFixed(4)} (${f.bps.toFixed(2)} bp) · due in ${left}s · ${score}`;
  }
}

// Hold a single writer per instrument. Save no raw ticks or pending outcomes.
export function mountForecast(asset, anchor) {
  const panel = document.createElement('section');
  const title = document.createElement('strong'), detail = document.createElement('p');
  title.textContent = `Sniper · ${asset} Jupiter oracle · 30s · paper only`;
  detail.className = 'muted';
  panel.id = 'sniper-forecast';
  panel.title = 'One prediction every 30 seconds from closed one-second bars. Lower error is better. Independent of spot filters and Auto. Gaps cancel open predictions.';
  panel.append(title, detail);
  anchor.after(panel);
  let model, warning = '', status = 'Waiting for model access';
  const key = forecastKey(asset);
  void navigator.locks.request(key, async () => {
    let saved;
    try { saved = (await chrome.storage.local.get(key))[key]; }
    catch { warning = ' · Session only'; }
    model = new SniperForecast(asset, saved);
    await new Promise(resolve => window.addEventListener('pagehide', () => {
      model = null;
      resolve();
    }, { once: true }));
  }).catch(() => { status = 'Model lock unavailable'; });
  return {
    update(bar) {
      const checkpoint = model?.observe(bar);
      if (checkpoint && !warning) {
        void chrome.storage.local.set({ [key]: checkpoint }).catch(() => { warning = ' · Session only'; });
      }
    },
    draw(live, now) {
      if (!live) model?.interrupt();
      detail.textContent = model ? model.describe(now) + warning : status;
    },
  };
}
