/** Activity can open a review. Only the dashboard or monitor can start a session. */
import { call, el } from '../ui/ui-kit.js';
import { extensionConnected } from '../core/page-runtime.js';
import { coinFree, entryWindow, sessionButtons } from './live-controls.js';
import { RULE_BY_ID } from './portfolio-signals.js';
import { MARKETS } from './model.js';
import { staleMark } from './portfolio-engine.js';
import { QUOTE_MAX_AGE } from './workbench.js';
import { workbenchPresets } from './strategies.js';
import { openWorkbenchStore, paperMarketKey, WORKBENCH_DB } from './workbench-store.js';
import { readPortfolio, readHypeStatus, PORTFOLIO_DB } from './portfolio-store.js';

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.hash.slice(1));
const symbol = params.get('market');
const profile = RULE_BY_ID.get(params.get('rule'));
// The live session to show. Without one for this coin the worker picks one.
let chosen = params.get('session') ?? symbol ?? undefined;
const launch = $('activity-launch');
// A Jupiter tab can name a newly listed GUM coin without a workbench.
// Never use the worker's fallback session or a paper preset as its strategy.
const knownMarket = Object.hasOwn(MARKETS, symbol);
const selected = knownMarket && profile && params.size === 2;
const coin = params.get('session') ?? symbol;
const scoped = /^[A-Z][A-Z0-9]{0,11}$/.test(coin ?? '');
const destination = selected
  ? 'src/perps/portfolio.html#' + new URLSearchParams({ review: symbol, rule: profile.id })
  : 'src/ui/paper-monitor.html' + (scoped ? '#trade?coin=' + coin : '#opportunities');
const launchNote = selected ? 'Review real 10× trades for ' + symbol + ' · ' + profile.name + ' on the dashboard.'
  : scoped ? 'Review a current ' + coin + ' signal and confirm before trading real funds.'
    : 'Choose a market and strategy in Opportunities.';
launch.textContent = scoped ? 'Start live trade · ' + coin + ' ↗' : 'View opportunities ↗';
launch.onclick = async event => {
  if (launch.disabled || !event.isTrusted || event.detail > 1) return;
  try {
    await chrome.tabs.create({ url: chrome.runtime.getURL(destination) });
  } catch {
    set('launch-note', 'Could not open the review. Reopen Strategy activity and try again.');
  }
};
const when = ms => Number.isFinite(ms) && ms > 0 && ms <= 8.64e15
  ? new Date(ms).toISOString().slice(0, 19).replace('T', ' ') + ' UTC' : '—';
const usd = value => Number.isFinite(value) ? '$' + Number(value.toPrecision(8)).toLocaleString('en-US', { maximumFractionDigits: 10 }) : '—';
const phases = { off: 'Off', starting: 'Starting', waiting: 'Waiting', opening: 'Opening', holding: 'Holding',
  closing: 'Closing', stopped: 'Stopped', blocked: 'Check Jupiter', unknown: 'Unavailable' };
function set(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

function details(s, next) {
  const pairs = [
    ['Last check', when(s.lastTick)], ['Last account read', when(s.lastAccount)],
    ['Entry attempts', Number.isInteger(s.used) ? s.used + ' of ' + s.entries : '—'],
    ['Confirmed entries', Number.isInteger(s.confirmedEntries) ? s.confirmedEntries : 'Unavailable'],
  ];
  if (s.mark) pairs.push(['Last mark', usd(s.mark.price)], ['Mark time', when(s.mark.time * 1000)]);
  if (s.boundary) pairs.push(['Candle closed', when(s.boundary * 1000)]);
  if (next) pairs.push(['Next candle close', when(next)]);
  if (s.signal) pairs.push(['Last signal check', s.signal]);
  if (s.pullback) {
    const { previous, previousEma, close, fast, slow } = s.pullback;
    pairs.push(['Previous close / EMA 9', usd(previous) + ' / ' + usd(previousEma)],
      ['Candle close / EMA 9', usd(close) + ' / ' + usd(fast)], ['EMA 21 at close', usd(slow)]);
  }
  if (s.signalAt) pairs.push(['Monitor observation', when(s.signalAt * 1000)]);
  if (s.lower && s.upper) pairs.push(['Long at or above', usd(s.upper)], ['Short at or below', usd(s.lower)]);
  const p = s.position;
  if (p) pairs.push(['Last confirmed position', p.side + ' from ' + usd(p.entry)]);
  const sign = p?.side === 'long' ? 1 : -1;
  if (s.sl > 0 && s.tp > 0) {
    const threshold = n => Number(n.toFixed(5)) + '%' + (p ? ' · ' + usd(p.entry * (1 + sign * n / 100)) : '');
    pairs.push(['Stop loss', threshold(-s.sl)], ['Take profit', threshold(s.tp)]);
  }
  if (s.hold) pairs.push(['Time exit', p ? when(p.opened + s.hold * 1000) : s.hold / 60 + ' min after entry']);
  return pairs.map(([name, value]) => el('div', {}, el('dt', { text: name }), el('dd', { text: value })));
}

// Retain disclosure state and keyboard focus while new observations arrive.
// Only the worker supplies the safe, fixed labels shown in this log.
const visibleAttempts = new Map();
function renderAttempts(attempts) {
  const list = $('attempts'), visible = new Set();
  $('attempts-empty').hidden = Boolean(attempts.length);
  if (!attempts.length) set('attempts-empty', 'No recent live order attempts recorded.');
  for (const [i, a] of attempts.entries()) {
    const id = JSON.stringify([a.at, a.symbol, a.rule, a.side, a.action]);
    let row = visibleAttempts.get(id);
    if (!row) {
      const outcome = el('strong'), events = el('ol');
      const summary = el('summary', {}, a.symbol + ' · ' + (a.action === 'close' ? 'Close ' : 'Open ') + a.side,
        el('time', { text: when(a.at) }), outcome);
      const details = el('details', { open: i === 0 }, summary, el('p', { text: a.rule }), events);
      row = { details, outcome, events };
      visibleAttempts.set(id, row);
      list.insertBefore(details, list.children[i] ?? null);
    }
    visible.add(id);
    if (row.outcome.textContent !== a.outcome) row.outcome.textContent = a.outcome;
    const key = JSON.stringify(a.events);
    if (row.key !== key) {
      row.events.replaceChildren(...a.events.map(e => el('li', {},
        el('time', { text: when(e.at) }), el('div', {}, e.message, el('code', { text: e.code })))));
      row.key = key;
    }
  }
  for (const [id, row] of visibleAttempts) {
    if (visible.has(id)) continue;
    row.details.remove();
    visibleAttempts.delete(id);
  }
}

function pullbackWait({ previous, previousEma, close, fast, slow }) {
  const up = previous <= previousEma && close > fast;
  const down = previous >= previousEma && close < fast;
  if (up && fast <= slow) return 'Price crossed up, but EMA 9 did not close above EMA 21.';
  if (down && fast >= slow) return 'Price crossed down, but EMA 9 did not close below EMA 21.';
  if (close === fast) return 'Price closed on EMA 9. A crossing requires a close beyond it.';
  return 'Both closes were ' + (close > fast ? 'above' : 'below') + ' EMA 9. Waiting for a new crossing.';
}

let lastRender;
function render(s) {
  const now = Date.now(), phase = s.phase, cutoff = entryWindow(s, now);
  const active = ['starting', 'waiting', 'opening', 'holding', 'closing'].includes(phase);
  const warning = !active ? '' : !(s.lastTick <= now && now - s.lastTick <= 75000)
    ? 'Checks delayed. Confirm positions and orders on Jupiter.'
    : s.mark && now - s.mark.time * 1000 > 20000 ? 'Last mark is stale. Check Jupiter before relying on these levels.' : '';
  const rule = !s.market && RULE_BY_ID.get(s.rule);
  const watching = phase === 'waiting' && !warning && s.entryDeadline > now && s.lastAccount <= now &&
    now - s.lastAccount <= 20000 && s.mark?.time * 1000 <= now + 5000;
  const boundary = rule && s.boundary && (s.boundary + rule.step) * 1000;
  const next = watching && boundary > now && boundary < s.entryDeadline ? boundary : null;
  const key = JSON.stringify([s, cutoff, warning, next, watching]);
  if (lastRender === key) return;
  const name = rule?.name ?? [s.rule, s.side, s.interval && s.interval / 3600 + 'h'].filter(Boolean).join(' · ');
  set('strategy', s.symbol ? (s.market ?? s.symbol) + ' · ' + name
    : phase === 'off' ? 'No live Perps session' : 'Live session status');
  set('phase', watching && s.message === 'No cross' ? 'Running · Waiting for a signal' : phases[phase]);
  const own = selected && s.sessions?.find(x => x.symbol === symbol);
  launch.disabled = phase === 'unknown' || Boolean(selected && !coinFree(s, symbol));
  launch.hidden = Boolean(own && own.symbol === s.symbol && active);
  set('launch-note', !launch.disabled ? launchNote : !own ? 'Check Jupiter before starting another session.'
    : own.phase === 'blocked' ? 'Check Jupiter before starting another session on ' + symbol + '.'
      : launch.hidden && watching ? symbol + ' is monitoring automatically. No need to start it again.'
      : 'A live session is already running on ' + symbol + '.');
  sessionButtons($('sessions'), (s.sessions ?? []).map(x => ({ id: String(x.symbol), current: x.symbol === s.symbol,
    text: (x.market ?? x.symbol ?? 'Unknown record') + ' · ' + phases[x.phase] })), coin => {
    chosen = coin;
    void refresh();
  });
  $('phase').dataset.warning = String(Boolean(warning) || ['unknown', 'blocked'].includes(phase));
  const waiting = watching && s.message === 'No cross' && rule?.kind === 'pullback';
  set('decision', waiting ? (s.pullback ? pullbackWait(s.pullback) : 'No qualifying EMA cross on the last closed candle.') +
    ' Only closed ' + rule.step / 60 + '-minute candles trigger entries.'
    : s.message || 'Live auto is off. Open Opportunities to see current signals.');
  set('diagnostic', s.diagnostic && s.diagnostic !== s.message ? s.diagnostic : '');
  set('log-warning', !Array.isArray(s.attempts) ? 'Order log unavailable. Any rows shown are from the last successful check.'
    : s.logWarning ? 'Order log may be incomplete. Check Jupiter.' : '');
  if (Array.isArray(s.attempts)) renderAttempts(s.attempts);
  else $('attempts-empty').hidden = true;
  set('delayed', warning);
  set('criteria', rule?.description || [s.entry, s.onFlat && 'Exit if the signal is lost.'].filter(Boolean).join(' '));
  set('limits', cutoff);
  $('checks').replaceChildren(...(s.symbol ? details(s, next) : []));
  $('history').hidden = !s.events?.length;
  $('events').replaceChildren(...(s.events ?? []).slice().reverse().map(e =>
    el('li', {}, el('time', { text: when(e.at) }), el('strong', { text: phases[e.phase] }), e.message)));
  lastRender = key;
}

// A selected paper strategy is separate from the worker's live session, even
// when the two happen to have the same symbol. Read only existing books.
async function paper() {
  if (!Object.hasOwn(MARKETS, symbol)) return;
  const databases = await indexedDB.databases(), now = Date.now() / 1000;
  $('selection').hidden = false;
  const items = [];
  if (profile) {
    set('source', 'Selected dashboard profile · Paper');
    set('selected', symbol + ' · ' + profile.name);
    set('description', profile.description);
    if (databases.some(d => d.name === PORTFOLIO_DB)) {
      const books = [await readPortfolio()];
      if (symbol === 'HYPE') books.push(...(await readHypeStatus()).trials);
      for (const book of books) {
        for (const bot of book?.bots ?? []) {
          if (bot.symbol !== symbol || bot.rule !== profile.id) continue;
          const label = book !== books[0] ? 'HYPE trial' : bot.auto ? 'Auto' : 'Comparison';
          const age = now - (book.lastTick || book.started);
          const delayed = age > 75 || age < -5 || staleMark(bot, book.lastTick, now);
          const state = !book.running ? 'Entries paused' : book.halted && bot.auto ? 'Auto halted'
            : delayed ? 'Waiting for fresh data' : 'Running';
          if (delayed && bot.position) items.push('Stale data. Paper exits need a fresh observation.');
          items.push([label, state, bot.status, bot.signal, 'Last mark ' + when(bot.lastPoint * 1000),
            bot.wins + ' wins in ' + bot.trades + ' closed trades'].filter(Boolean).join(' · '));
        }
      }
    }
    if (!items.length) items.push('No paper run for this profile.');
  } else {
    let account;
    if (databases.some(d => d.name === WORKBENCH_DB)) {
      const store = await openWorkbenchStore();
      try { account = (await store.getAccount(paperMarketKey(MARKETS[symbol].venue, symbol)))?.account; }
      finally { store.close(); }
    }
    const p = account?.broker.position, tracked = account?.running || p;
    const preset = workbenchPresets(symbol).find(r => r.id === (tracked ? account.strategy : params.get('preset')));
    const age = now - account?.lastPoint;
    const delayed = tracked && !(age >= -5 && age <= QUOTE_MAX_AGE);
    set('source', 'Paper workbench · ' + (delayed ? 'Stale data' : account?.running ? 'Entries enabled' : 'Strategy off'));
    set('selected', symbol + ' · ' + (preset?.name ?? 'Manual'));
    set('description', preset?.details ?? '');
    if (account) {
      if (delayed) items.push('Keep the Perps workbench open. Paper decisions need a fresh mark.');
      items.push([p ? (p.direction === 1 ? 'Long' : 'Short') + ' from ' + usd(p.entry) : 'Flat',
        account.notice || account.broker.note, 'Last observation ' + when(account.lastPoint * 1000),
        account.lastDecision && 'Last candle decision ' + when(account.lastDecision * 1000)].filter(Boolean).join(' · '));
      if (p) items.push('Stop ' + usd(p.stop) + ' · Target ' + usd(p.take));
      for (const trade of account.recent.slice().reverse())
        items.push([when(trade.time * 1000), trade.strategy, trade.reason, usd(trade.pnl)].join(' · '));
    } else items.push('No paper activity recorded for this market.');
  }
  $('paper').replaceChildren(...items.map(text => el('p', { text })));
}

let timer, disposed = false, readingPaper = false;
async function refresh() {
  if (disposed) return;
  clearTimeout(timer);
  const asked = chosen;
  if (!readingPaper) {
    readingPaper = true;
    void paper().catch(() => {
      $('selection').hidden = false;
      $('paper').textContent = 'Could not read the paper book.';
    }).finally(() => { readingPaper = false; });
  }
  let state;
  try { state = await call({ type: 'perpsLiveAuto', action: 'status', symbol: asked }); }
  catch { /* A failed read cannot establish that a session stopped. */ }
  if (disposed || asked !== chosen) return;
  render(Object.hasOwn(phases, state?.phase) ? state
    : { phase: 'unknown', message: 'Status unavailable. Check Jupiter and reopen Strategy activity.' });
  if (extensionConnected()) timer = setTimeout(refresh, 2000);
}
window.addEventListener('pagehide', () => { disposed = true; clearTimeout(timer); }, { once: true });
void refresh();
