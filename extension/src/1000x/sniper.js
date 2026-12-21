/** Read-only closed spot bars. Each interval has its own expiry and request.
 * No persistence, order controls, page bridge, sizing or Auto state. */
import { renderV2, validV2 } from './sniper-v2.js';

const labels = { 300: '5m', 3600: '1h', 86400: '1d' };
const fresh = (scan, now) => scan && scan.as_of * 1000 <= now && now < scan.expires_at * 1000;

export function validScan(scan, asset, step, now) {
  if (!Object.hasOwn(labels, step) || !Number.isInteger(step) || scan?.version !== 1 || scan.asset !== asset ||
      scan.source !== 'Coinbase spot' || scan.step !== step || !Number.isSafeInteger(scan.as_of) ||
      scan.as_of <= 0 || scan.as_of % step !== 0 || scan.expires_at !== scan.as_of + step || !fresh(scan, now) ||
      !Number.isInteger(scan.bars) || scan.bars < 100 || scan.bars > 1500 || typeof scan.regime !== 'string' ||
      !Array.isArray(scan.rows) || scan.rows.length !== 25) return false;
  return scan.rows.every((row, i) => {
    if (row?.id !== i + 1 || typeof row.name !== 'string' || !row.name || typeof row.reason !== 'string') return false;
    if (row.status === 'unavailable') return !!row.reason && row.weight === null && row.net_pct === null && row.trades === null;
    if ([18, 24].includes(row.id) || !Number.isInteger(row.trades) || row.trades < 0 || row.trades > scan.bars ||
        (row.trades ? !Number.isFinite(row.net_pct) : row.net_pct !== null)) return false;
    return row.status === 'cash' ? row.weight === 0 :
      row.status === 'long' && Number.isFinite(row.weight) && row.weight > 0 && row.weight <= 1;
  });
}

function reading(row) {
  const item = document.createElement('li'), info = document.createElement('div');
  item.dataset.state = row.status;
  const title = document.createElement('strong'), detail = document.createElement('small'), signal = document.createElement('b');
  title.textContent = `${row.id}. ${row.name}`;
  detail.textContent = row.reason || (row.trades
    ? `Spot net ${row.net_pct.toFixed(2)}% · ${row.trades} ${row.trades === 1 ? 'entry' : 'entries'}`
    : 'No spot entries in this sample');
  signal.textContent = row.status === 'long' ? `Long · ${(row.weight * 100).toFixed(1)}%` :
    row.status === 'cash' ? 'Cash' : 'Unavailable';
  info.append(title, detail);
  item.append(info, signal);
  if (row.status !== 'unavailable') {
    const add = document.createElement('button');
    add.type = 'button';
    add.dataset.addRule = row.id;
    add.dataset.name = row.name;
    item.append(add);
  }
  return item;
}

/** Refresh while visible or needed by a running bot. On failure clear the
 * previous result immediately and limit background retries to once a minute. */
export function sniperPanel({ asset, runningSteps, botState, addBot }) {
  const byId = id => document.getElementById('sniper-' + id);
  const rows = byId('rows'), status = byId('status'), meta = byId('meta'), note = byId('note');
  const select = byId('step'), refresh = byId('refresh'), selected = () => Number(select.value);
  const scans = new Map(), pending = new Set(), retry = new Map(), failures = new Map();
  const market = byId('v2');
  let visible = false, disposed = false, timer;

  function paintButtons() {
    const step = selected();
    function paint(button, id, name, addLabel, prefix = '') {
      const on = botState(id, step);
      const action = on === null ? 'Add and start' : on ? 'View' : 'Restart';
      button.textContent = on === null ? addLabel : prefix + (on ? 'On · View' : 'Off · Start');
      button.dataset.running = String(on === true);
      button.title = `${action} the ${labels[step]} paper bot for ${name}.`;
      button.setAttribute('aria-label', button.title);
    }
    for (const button of rows.querySelectorAll('[data-add-rule]')) {
      paint(button, Number(button.dataset.addRule), button.dataset.name, 'Add bot');
    }
    paint(market.querySelector('button'), 'v2', 'Sniper v2', 'Add v2 paper bot', 'v2 ');
    paint(market.querySelector('[data-btc]'), 'btc200', 'BTC 200', 'Add BTC 200 control', 'BTC 200 ');
  }

  function draw() {
    const step = selected(), scan = scans.get(step);
    renderV2(market, scan, asset, step, Date.now());
    const busy = pending.has(step);
    refresh.disabled = busy;
    status.dataset.error = String(!busy && !scan);
    if (!scan) {
      rows.replaceChildren();
      paintButtons();
      meta.textContent = '';
      const why = failures.get(step) ?? 'Check the SolTUI native host and Coinbase coverage.';
      status.textContent = busy ? `Reading ${asset}-USD closed bars…` :
        `${asset}-USD · ${why} New ${labels[step]} Sniper entries are blocked. Retrying in one minute.`;
      return;
    }
    const count = state => scan.rows.filter(row => row.status === state).length;
    status.textContent = `${asset}-USD · ${scan.regime} · ${count('long')} long · ${count('cash')} cash · ${count('unavailable')} unavailable`;
    const close = new Date(scan.as_of * 1000).toISOString().slice(0, 16).replace('T', ' ');
    meta.textContent = `${scan.source} · ${scan.bars} closed ${labels[step]} bars · through ${close} UTC`;
    const order = { long: 0, cash: 1, unavailable: 2 };
    rows.replaceChildren(...[...scan.rows].sort((a, b) => order[a.status] - order[b.status]).map(reading));
    paintButtons();
  }

  async function load(step, force = false) {
    const now = Date.now();
    if (disposed || pending.has(step)) return;
    const scan = scans.get(step);
    const current = fresh(scan, now);
    if (!force) {
      const retryAt = retry.get(step);
      if (retryAt > now) return;
      // A missing peer can leave all 25 original rows usable but v2
      // unavailable for the full day. Retry only for a current consumer.
      if (current) {
        if (retryAt === undefined) return;
        if (!(visible && step === selected()) && !botState('v2', step) && !botState('btc200', step)) return;
      }
    }
    pending.add(step);
    if (!current || force) scans.delete(step);
    failures.delete(step);
    if (visible && step === selected()) draw();
    try {
      const reply = await chrome.runtime.sendMessage({ type: 'soltuiCall', command: 'scalp.sniper', params: { asset, step } });
      const next = reply?.result?.ok === true && reply.result.result;
      if (!disposed && validScan(next, asset, step, Date.now())) {
        scans.set(step, next);
      } else if (!disposed) {
        scans.delete(step);
        const code = reply?.result?.error?.code;
        if (code === 'insufficient_history')
          failures.set(step, `Coinbase needs 100 consecutive closed ${labels[step]} bars. Try another interval.`);
        else if (code === 'timeout') failures.set(step, 'The spot scan timed out.');
        else if (next) failures.set(step, 'The spot scan expired or returned incomplete data.');
      }
    } catch { scans.delete(step); }
    finally {
      pending.delete(step);
      const received = scans.get(step), at = Date.now();
      if (validV2(received, asset, step, at)) retry.delete(step);
      else retry.set(step, Math.min(at + 60_000, (received?.expires_at ?? Infinity) * 1000));
      if (!disposed && visible && step === selected()) draw();
    }
  }

  function update() {
    const steps = runningSteps();
    if (visible) steps.add(selected());
    for (const step of steps) void load(step);
    if (steps.size && !disposed) timer ??= setInterval(update, 1000);
    else { clearInterval(timer); timer = undefined; }
  }
  function showSelection() {
    note.textContent = '';
    void load(selected());
    draw();
  }
  select.addEventListener('change', showSelection);
  market.addEventListener('click', event => {
    if (!event.target.matches('button')) return;
    const step = selected(), scan = scans.get(step);
    if (!visible || !validV2(scan, asset, step, Date.now())) { showSelection(); return; }
    const spec = event.target.hasAttribute('data-btc') ? { id: 'btc200', name: 'BTC 200 control' }
      : { id: 'v2', name: 'Market filter' };
    note.textContent = addBot({ ...spec, asset }, step, labels[step]);
  });
  refresh.addEventListener('click', () => { note.textContent = ''; void load(selected(), true); });
  rows.addEventListener('click', event => {
    const id = Number(event.target.dataset.addRule);
    const step = selected(), scan = scans.get(step), row = scan?.rows[id - 1];
    if (!visible || !row || row.status === 'unavailable') return;
    if (!fresh(scan, Date.now())) { showSelection(); return; }
    note.textContent = addBot(row, step, labels[step]);
  });
  return {
    scans,
    sync() {
      // Restored bots need a scan even if the Sniper tab never opens.
      update();
      if (visible) paintButtons();
    },
    show(active) {
      visible = active;
      if (visible) showSelection();
      update();
    },
    dispose() { disposed = true; clearInterval(timer); scans.clear(); },
  };
}
