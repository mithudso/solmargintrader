import { PriceSwings, SWING_STEPS } from './swings.js';

const format = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 9 });
const usd = value => '$' + format.format(value);
const time = ms => new Date(ms).toISOString().slice(11, 23);
const seconds = ms => (ms / 1000).toFixed(1) + ' s';
const signed = bp => (bp > 0 ? '+' : '') + bp.toFixed(2) + ' bp';
const kind = pivot => pivot.kind === 'low' ? 'Low' : 'High';
const name = pivot => pivot.comparison ? pivot.comparison + ' ' + pivot.kind : kind(pivot);
const label = pivot => name(pivot) + ' · ' + usd(pivot.price);

function node(tag, text, id) {
  const element = document.createElement(tag);
  if (id) element.id = id;
  if (text) element.textContent = text;
  return element;
}

function write(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function row(pivot) {
  const tr = node('tr');
  const title = node('th', label(pivot));
  title.scope = 'row';
  tr.append(title, node('td', time(pivot.at)), node('td', time(pivot.confirmedAt)),
    node('td', seconds(pivot.confirmedAt - pivot.at)),
    node('td', pivot.legBp === null ? '—' : signed(pivot.legBp)),
    node('td', pivot.durationMs === null ? '—' : seconds(pivot.durationMs)));
  return tr;
}

/** A compact, time-scaled trace. The dashed extension is still movable. */
function trace() {
  const svg = tag => document.createElementNS('http://www.w3.org/2000/svg', tag);
  const chart = svg('svg'), fixed = svg('polyline'), pending = svg('line');
  chart.setAttribute('viewBox', '0 0 128 34');
  chart.setAttribute('aria-hidden', 'true');
  chart.append(fixed, pending);
  return { chart, paint(history, end) {
    const first = history.at(-1);
    const prices = history.map(p => p.price).concat(end.price);
    const min = Math.min(...prices), range = Math.max(...prices) - min;
    const x = p => 3 + 122 * (p.at - first.at) / (end.at - first.at);
    const y = p => 31 - 28 * ((p.price - min) / range);
    fixed.setAttribute('points', history.map(p => x(p) + ',' + y(p)).reverse().join(' '));
    pending.setAttribute('x1', x(history[0]));
    pending.setAttribute('y1', y(history[0]));
    pending.setAttribute('x2', x(end));
    pending.setAttribute('y2', y(end));
  } };
}

export function mountSwings(root, symbol) {
  const model = new PriceSwings(symbol);
  const header = node('div', '', 'swing-header'), select = node('select', '', 'swing-threshold');
  const threshold = node('label', 'Reversal ');
  threshold.title = 'Minimum move back from the extreme. 1 bp = 0.01%. Changing this starts over in this window.';
  for (const bp of SWING_STEPS) select.add(new Option(bp + ' bp', String(bp)));
  threshold.append(select);
  header.append(node('h2', 'Price swings'), node('span', symbol + ' · Pyth USD'), threshold);
  const body = node('div', '', 'swing-body'), line = node('div', '', 'swing-leg');
  const direction = node('strong'), move = node('span'), plot = trace();
  line.append(direction, move);
  body.append(line, plot.chart);
  function field(title, id) {
    const cell = node('div'), value = node('b', '', id), detail = node('span');
    cell.append(node('span', title), value, detail);
    body.append(cell);
    return { value, detail };
  }
  const last = field('Last confirmed', 'swing-last'), forming = field('Forming', 'swing-forming');
  last.value.setAttribute('role', 'status');
  const message = node('p', '', 'swing-message');
  const progress = node('progress', '', 'swing-progress');
  progress.setAttribute('aria-label', 'Reversal toward confirmation');
  const details = node('details'), summary = node('summary', 'Recent swings and method');
  const scroll = node('div', '', 'swing-scroll'), table = node('table');
  scroll.tabIndex = 0;
  table.setAttribute('aria-label', 'Last eight confirmed swings, newest first');
  const headings = table.createTHead().insertRow();
  for (const text of ['Turn', 'Extreme UTC', 'Confirmed UTC', 'Lag', 'Leg', 'Duration']) {
    const th = node('th', text);
    th.scope = 'col';
    headings.append(th);
  }
  const rows = table.createTBody();
  rows.id = 'swing-history';
  scroll.append(table);
  details.append(summary, scroll, node('p', 'Live Pyth ticks only. A high needs a fall from the peak. A low needs a rise from the trough. The dashed leg can move. Higher or lower compares turns of the same kind.'),
    node('p', 'Times use the feed clock. Lag runs from the extreme to confirmation. Leg and duration run between extremes. A gap over 2 s or a new threshold clears this window. Display only, independent of Auto and forecasts.'));
  root.replaceChildren(header, body, message, progress, details);

  let previous = null, endpoint = null;
  function draw(now) {
    const current = model.read(now), { state, history, bp } = current;
    const pivot = history[0];
    if (root.dataset.state !== state) root.dataset.state = state;
    if (previous !== pivot) {
      rows.replaceChildren(...history.map(row));
      write(last.value, pivot ? label(pivot) : '');
      write(last.detail, pivot ? time(pivot.confirmedAt) + ' UTC' : '');
      write(summary, pivot ? 'Recent swings (' + history.length + ') and method' : 'How swings are detected');
      previous = pivot;
      endpoint = null;
    }
    scroll.hidden = body.hidden = progress.hidden = !pivot;
    if (!pivot) {
      write(forming.value, '');
      write(forming.detail, '');
      write(direction, '');
      write(move, '');
      write(message, current.reason || 'Tracking ' + usd(current.low) + ' – ' + usd(current.high) + ' · awaiting a ' + bp + ' bp turn');
      return;
    }
    write(direction, state === 'up' ? '↑ Upswing' : '↓ Downswing');
    write(move, signed(current.legBp) + ' · ' + seconds(current.elapsedMs));
    if (endpoint !== current.forming.at) {
      plot.paint(history, current.forming);
      write(forming.value, label(current.forming));
      write(forming.detail, time(current.forming.at) + ' UTC');
      endpoint = current.forming.at;
    }
    progress.max = bp;
    progress.value = current.retraceBp;
    const condition = state === 'up' ? 'High confirms at or below ' : 'Low confirms at or above ';
    write(message, condition + usd(current.level) + ' · ' + current.retraceBp.toFixed(2) + ' of ' + bp + ' bp reversed');
  }
  select.addEventListener('change', () => {
    const now = Date.now();
    model.setThreshold(Number(select.value), now);
    draw(now);
  });
  draw(Date.now());
  return {
    observe(snapshot, now) { model.observe(snapshot, now); },
    reset() { model.reset(); draw(Date.now()); },
    draw,
  };
}
