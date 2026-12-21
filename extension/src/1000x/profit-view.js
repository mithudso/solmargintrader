/** Window-local paper forecasts. The only data shared across windows are
 * the validated public reference quotes below. No bridge or account state. */
import { LIVE_ORACLE } from './oracle-live-model.js';
import { oracleIdentity } from './oracle-model.js';
import { calendarRisk } from './sniper-calendar.js';

const REFERENCES = ['BTC', 'ETH'];
const channelName = 'sniper-public-marks-v1';
function percent(value) {
  if (!Number.isFinite(value)) return '—';
  if (value && Math.abs(value) < 0.05) return value < 0 ? '>−0.05%' : '<0.05%';
  return value.toFixed(1) + '%';
}
const probability = value => Number.isFinite(value) ? percent(100 * value) : '—';
const seconds = ms => (ms / 1000).toFixed(1) + ' s';
const tone = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
const title = word => word[0].toUpperCase() + word.slice(1);

// Project fields explicitly in both directions. In particular, a receiver
// cannot treat a delayed delivery as information available at the source.
function publicMark(snapshot, now) {
  if (snapshot?.streamStatus !== 'live' || !REFERENCES.includes(snapshot.symbol)) return null;
  try { oracleIdentity(snapshot); } catch { return null; }
  const { price, exchangeMs, receivedMs } = snapshot.quote ?? {};
  if (!Number.isFinite(price) || price <= 0 || !Number.isFinite(exchangeMs) || exchangeMs < 0
    || !Number.isSafeInteger(receivedMs) || exchangeMs > receivedMs || receivedMs > now
    || now - exchangeMs > LIVE_ORACLE.graceMs) return null;
  const { symbol, feedId, marketAddress, kind, stream } = snapshot.sourceIdentity;
  return { symbol, streamStatus: 'live', sourceIdentity: { symbol, feedId, marketAddress, kind, stream },
    quote: { price, exchangeMs, receivedMs: now } };
}

function openChannel() {
  try { return new BroadcastChannel(channelName); } catch { return null; }
}

function peerLink(symbol, engine, channel, clock, origin) {
  const reference = REFERENCES.includes(symbol), last = new Map(), stale = new Set();
  let enabled = Boolean(channel), sent = -1;
  if (channel && !reference) channel.onmessage = event => {
    if (!enabled || event.origin !== origin) return;
    const now = clock(), mark = publicMark(event.data, now);
    if (!mark || mark.quote.exchangeMs <= (last.get(mark.symbol) ?? -1)) return;
    try {
      engine.peer(mark, now);
      last.set(mark.symbol, mark.quote.exchangeMs);
      stale.delete(mark.symbol);
    } catch {
      // The next read drops any partial update before displaying results.
      last.set(mark.symbol, -Infinity);
    }
  };
  function clear(now, all) {
    if (all) stale.clear();
    for (const [peer, at] of last) {
      if (all || at > now || now - at > LIVE_ORACLE.graceMs) {
        last.delete(peer);
        if (!all) stale.add(peer);
        engine.peer({ symbol: peer, streamStatus: 'unavailable' }, now);
      }
    }
  }
  return {
    reference,
    get enabled() { return enabled; },
    set(on) { enabled = on && Boolean(channel); if (!enabled) clear(clock(), true); },
    update(snapshot, now) {
      if (!reference) return clear(now, false);
      if (!enabled || snapshot?.symbol !== symbol || snapshot.quote?.exchangeMs <= sent) return;
      const mark = publicMark(snapshot, now);
      if (mark) {
        try { channel.postMessage(mark); sent = mark.quote.exchangeMs; } catch { enabled = false; }
      }
    },
    status(now) {
      if (!channel) return 'Window sharing unavailable';
      if (!enabled) return 'Sharing off';
      if (reference) return 'Public Pyth marks only';
      clear(now, false);
      if (!last.size && !stale.size) return 'Open BTC and ETH 1000x Scalp windows for confirmation.';
      return REFERENCES.map(key => key + ' ' + (last.has(key) ? seconds(now - last.get(key)) + ' old'
        : stale.has(key) ? 'stale' : 'unavailable')).join(' · ');
    },
    reset() { last.clear(); stale.clear(); sent = -1; },
    close() { enabled = false; if (channel) { channel.onmessage = null; channel.close(); } },
  };
}

export function mountProfit(root, symbol, engine, {
  channel = openChannel(), clock = Date.now, origin = globalThis.location?.origin,
} = {}) {
  const link = peerLink(symbol, engine, channel, clock, origin);
  const fields = new Map();
  function field(id) {
    if (!fields.has(id)) fields.set(id, root.querySelector('#profit-' + id));
    return fields.get(id);
  }
  function write(id, text, color = '') {
    const node = field(id);
    if (node.textContent !== text) node.textContent = text;
    if (node.dataset.tone !== color) node.dataset.tone = color;
  }
  const toggle = field('share');
  toggle.disabled = !channel;
  toggle.checked = Boolean(channel);
  write('sharing', link.reference ? 'Share ' + symbol + ' with other Scalp windows' : 'Use BTC + ETH windows');
  root.hidden = false;

  function wait(reason) {
    root.dataset.state = 'waiting';
    field('forecast').hidden = true;
    write('action', 'Waiting');
    write('reason', reason || 'Waiting for a confirmed 3 bp turn.');
  }

  function side(id, direction, estimate) {
    write(id, title(id) + ' · ' + direction + ' · ' + estimate.leverage + '×');
    write(id + '-net', percent(estimate.net) + ' expected net', tone(estimate.net));
    write(id + '-risk', probability(estimate.win) + ' win · ' + probability(estimate.bust) + ' bust');
    write(id + '-tail', probability(estimate.large) + ' chance of doubling');
    write(id + '-stress', 'Stressed net ' + percent(estimate.stress), tone(estimate.stress));
  }

  let lastMinute, currentRisk;
  function calendar(now, book) {
    // The clock only displays minutes. A mark can arrive five times a second.
    const minute = Number.isSafeInteger(now) && now > 0 && now <= 8.64e15 ? Math.floor(now / 60_000) : null;
    if (minute !== lastMinute) {
      currentRisk = calendarRisk(symbol, now);
      lastMinute = minute;
    }
    const risk = currentRisk;
    const box = field('calendar');
    box.hidden = !risk;
    if (!risk) return;
    const { stake, time, move, reference, notes } = risk;
    box.dataset.session = !stake ? 'quiet' : move ? 'morning' : 'standard';
    write('clock', time);
    write('stake', !stake ? 'Quiet Saturday · skip new comparison entries'
      : (move ? 'Active morning' : 'Standard hours') + ' · next stake ' + probability(stake) + ' of Follow 1000×');
    write('movement', move
      ? symbol + ' average hourly move ' + move.toFixed(2) + '% vs ' + reference.toFixed(2) + '% reference'
      : 'Weekday moves peak at 10–11 am ET. Saturday is usually quietest.');
    const result = book?.paired
      ? 'Mean net · Calendar ' + percent(book.net) + ' vs Follow 1000× ' + percent(book.baseline)
        + ' · ' + book.paired + ' matched · ' + book.scaled + ' reduced · ' + book.skipped + ' skipped'
      : 'Waiting for the first closed Follow 1000× comparison.';
    write('calendar-result', result + (book?.pending == null ? ''
      : book.pending ? ' · Open at ' + probability(book.pending) + ' stake' : ' · Current entry skipped'));
    const paired = Boolean(book?.paired && Number.isFinite(book.uniform));
    field('attribution').hidden = !paired;
    if (paired) {
      const delta = book.net - book.uniform;
      write('average-stake', probability(book.avgStake));
      write('uniform', percent(book.uniform), tone(book.uniform));
      // Suppress floating point noise when every trade used the same size.
      const timing = Math.abs(delta) < 1e-9 ? 0 : delta;
      const points = Math.abs(timing) < 0.01 && timing !== 0
        ? (timing < 0 ? '>−0.01' : '<+0.01') : (timing > 0 ? '+' : '') + timing.toFixed(2);
      write('timing', points + ' pp', tone(timing));
    }
    write('research', notes.length ? 'Historical only · ' + notes.join(' · ') : '');
    field('research').hidden = !notes.length;
  }

  function draw(now) {
    if (toggle.checked !== link.enabled) toggle.checked = link.enabled;
    write('peers', link.status(now));
    const { state, reason, forecast: f, stats } = engine.read(now);
    calendar(now, stats.calendar);
    write('book', 'Session · ' + stats.signals + (stats.signals === 1 ? ' signal' : ' signals')
      + ' · ' + stats.trades + ' closed · ' + percent(stats.net) + ' mean net'
      + (stats.open ? ' · 1 open' : '') + (stats.invalid ? ' · ' + stats.invalid + ' incomplete' : ''));
    write('controls', (stats.comparisons ?? []).map(c =>
      (c.name === 'follow1000' ? 'Follow 1000×' : 'Adaptive') + ' · ' + percent(c.net) +
      ' mean on ' + c.trades + ' closed' + (c.open ? ' · 1 open' : '') +
      (c.invalid ? ' · ' + c.invalid + ' incomplete' : '')).join('  /  '));
    write('winners', stats.winners
      ? 'Large winners retained ' + probability(stats.retained) + ' · ' + stats.missed + ' missed of ' + stats.winners
      : 'No large winners measured yet.');
    if (state !== 'ready' || !f) return wait(reason);
    const up = f.direction === 'up', follow = up ? 'Long' : 'Short', fade = up ? 'Short' : 'Long';
    const cash = f.action === 'cash', position = f.action === 'follow' ? follow : fade;
    write('action', cash ? 'No new entry' : title(f.action) + ' · ' + position + ' ' + f.leverage + '×',
      cash ? '' : position === 'Long' ? 'up' : 'down');
    write('reason', f.rationale);
    write('leg', title(f.direction), f.direction);
    write('distance', f.remainingBp.toFixed(2) + ' bp');
    write('time', f.remainingSec.toFixed(1) + ' s');
    write('confidence', title(f.confidence));
    write('context', title(f.regime) + ' regime · ' + (f.exhausted ? 'Exhaustion detected' : 'No exhaustion flag')
      + (link.reference ? ' · Reference asset' : ' · BTC/ETH ' + f.cross));
    side('follow', follow, f.follow);
    side('fade', fade, f.fade);
    write('sample', f.samples + ' historical observations · Estimate ' + seconds(now - f.at) + ' old');
    field('forecast').hidden = false;
    root.dataset.state = 'ready';
  }

  // The guard shares this page. A diagnostic error must never interrupt it.
  let failed = false;
  function safe(operation) {
    try { operation(); }
    catch {
      failed = true;
      field('calendar').hidden = true;
      wait('Forecast unavailable. Waiting for a fresh observation.');
    }
  }
  toggle.addEventListener('change', () => safe(() => { link.set(toggle.checked); if (!failed) draw(clock()); }));
  safe(() => draw(clock()));
  return {
    observe(snapshot, now) {
      safe(() => {
        if (failed) { link.reset(); engine.reset(); }
        link.update(snapshot, now);
        engine.observe(snapshot, now);
        failed = false;
      });
    },
    draw(now) { if (!failed) safe(() => draw(now)); },
    reset() { safe(() => { link.reset(); engine.reset(); failed = false; wait(); }); },
    dispose() { safe(() => link.close()); },
  };
}

export function supportsProfit(symbol) {
  return REFERENCES.includes(symbol) || symbol === 'SOL' || symbol === 'ZEC';
}
