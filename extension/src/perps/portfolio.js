import { newsAvailable } from './position-news.js';
import { mountHype } from './hype-auto.js';
import { linkedProfile, mountLiveControls } from './live-controls.js';
import { estimateTicket } from './portfolio-ticket.js';
import { readSnapshot } from './market.js';
import { profitFactors } from './portfolio-factors.js';
import { SIZING } from './portfolio-sizing.js';
import { call, el, signClass, usd } from '../ui/ui-kit.js';
import { CAPITAL, MAX_OPEN } from './portfolio-core.js';
import { staleMark } from './portfolio-engine.js';
import { RULES, RULE_BY_ID } from './portfolio-signals.js';

const $ = id => document.getElementById(id);
const money = n => usd(n, { sign: true });
const side = d => d === 1 ? 'Long' : d === -1 ? 'Short' : '—';
const role = row => row.auto ? row.bot ? 'Auto + bot' : 'Auto' : row.bot ? 'Bot' : 'Replay';
const name = row => RULE_BY_ID.get(row.rule)?.name ?? 'Unknown rule';
const utc = (time, full = false) => {
  if (!Number.isFinite(time) || time <= 0) return '—';
  const date = new Date(time * 1000);
  return Number.isFinite(date.valueOf()) ? date.toISOString().slice(0, full ? 19 : 10).replace('T', ' ') : '—';
};
const metric = (title, text, className) => el('div', {}, el('dt', { text: title }), el('dd', { text, class: className }));
const cell = (text, css) => el('td', { text, class: css });
const value = n => cell(money(n), signClass(n));
const empty = (text, cols) => el('tr', {}, el('td', { class: 'empty', text, colSpan: cols }));
const info = (id, message) => {
  $(id).textContent = message;
  $(id).hidden = !message;
};

export function matchingProfiles(rows, market, family, scope) {
  // Keep the original global ranks. Later returns never rerank the profiles.
  return rows.filter(row => (!market || row.symbol === market) &&
    (!family || RULE_BY_ID.get(row.rule)?.family === family) && (!scope || row[scope]));
}

function outcomes(left, right, stressLeft, stressRight) {
  const item = (label, a, b) => el('tr', {}, el('th', { scope: 'row', text: label }), a, b);
  return [
    item('Net after costs', value(left.net), value(right.net)),
    ...(stressLeft && stressRight ? [item('Stress net', value(stressLeft.net), value(stressRight.net))] : []),
    item('Net less top 2', value(left.trim), value(right.trim)),
    ...(stressLeft && stressRight ? [item('Stress less top 2', value(stressLeft.trim), value(stressRight.trim))] : []),
    item('Max drawdown', cell(usd(left.dd)), cell(usd(right.dd))),
    item('Wins / closed', cell(left.wins + ' / ' + left.trades), cell(right.wins + ' / ' + right.trades)),
    item('Liquidations', cell(left.liqs), cell(right.liqs)),
    item('Fees', cell(usd(left.fees)), cell(usd(right.fees))),
    item('Carry cost', cell(usd(left.carry)), cell(usd(right.carry))),
  ];
}

function mountComparison(rows) {
  const stats = profitFactors(rows);
  const ratio = s => s.higher + '/' + s.n + ' · ' + money(s.median);
  const pair = (name, s) => el('tr', {}, cell(name), cell(ratio(s.validation)), cell(ratio(s.test)),
    cell(ratio(s.stress)), cell(s.test.lowerDrawdown + '/' + s.test.n));
  $('factors').replaceChildren(pair('15 min vs 10 min', stats.slower), pair('Add 3% target / 1.5% stop', stats.guard));
  $('factor-note').textContent = stats.positive + ' profiles earned money in the later test. ' +
    stats.friction.profitable + ' were profitable under higher costs and delay. Only ' + stats.resilient +
    ' stayed positive in both after removing each run’s two best trades. Comparisons share the same history.';
  const labels = { fixed: 'Fixed', double2: 'Double once', step15: '×1.5 to 7.59×', double8: '×2 to 8×' };
  const halted = (net, hit) => cell(money(net) + (hit ? ' · halted' : ''), signClass(net));
  return row => {
    $('sizing-panel').hidden = !row;
    if (!row) return;
    $('sizing-profile').textContent = row.symbol + ' · ' + name(row);
    const data = SIZING[row.symbol + '/' + row.rule];
    $('sizing-rows').replaceChildren(...Object.entries(labels).map(([id, label]) => {
      const s = data[id];
      return el('tr', {}, cell(label), cell(usd(s.mean)), value(s.net), value(s.matched), value(s.trim),
        cell(usd(s.dd)), halted(s.auto, s.halted), value(s.stress), value(s.stressMatched), halted(s.stressAuto, s.stressHalted));
    }));
  };
}

function mountTicket() {
  const dialog = $('ticket'), side = $('ticket-side'), amount = $('ticket-amount');
  const preview = $('ticket-preview'), submit = $('ticket-open'), check = $('ticket-check');
  const top = $('trade-top'), profile = $('trade-profile'), status = $('ticket-info');
  let selection, estimate, interval, revision = 0, busy = false;
  const fields = () => ({ symbol: selection.symbol, rule: selection.rule, side: side.value, collateral: amount.value });
  function clear(message = '') {
    revision++;
    clearInterval(interval);
    estimate = null;
    status.textContent = message;
    check.checked = false;
    submit.disabled = true;
    $('ticket-review').hidden = true;
    preview.disabled = busy || !side.value || !amount.value;
  }
  function tick() {
    if (!estimate) return;
    const left = Math.ceil((estimate.expires - Date.now()) / 1000);
    if (left <= 0) return clear('The estimate expired. Review a fresh quote.');
    $('ticket-clock').textContent = left + 's left';
    submit.disabled = busy || !check.checked;
  }
  function edit() {
    side.value = amount.value = '';
    clear();
    if (!selection) return;
    $('ticket-title').textContent = selection.symbol + ' · 10× · USDC';
    $('ticket-context').textContent = '#' + selection.rank + ' · ' + name(selection) +
      (selection.eligible ? ' · Passed historical selection criteria.' : ' · Failed historical selection criteria.');
    dialog.showModal();
  }
  dialog.onclose = () => { side.value = amount.value = ''; clear(); };
  $('cancel-ticket').onclick = () => dialog.close();
  side.onchange = amount.oninput = () => clear();
  check.onchange = tick;
  preview.onclick = async () => {
    if (busy || preview.disabled) return;
    clear('Checking Jupiter market terms…');
    const current = revision;
    const draft = fields();
    preview.disabled = true;
    try {
      const snapshot = await readSnapshot(draft.symbol);
      if (current !== revision || !dialog.open) return;
      estimate = estimateTicket(draft, snapshot, Date.now());
      const { position: p, price, carry } = estimate;
      const action = draft.side === 'long' ? 'Long/Buy' : 'Short/Sell';
      status.textContent = action + ' · ' + draft.symbol + ' · ' + draft.collateral + ' USDC at 10×';
      $('ticket-action').textContent = action;
      $('ticket-estimates').replaceChildren(
        metric('Mark', usd(price)), metric('Est. exposure', usd(p.size)),
        metric('Est. entry cost', usd(p.openCost)), metric('Est. hourly cost', '$' + carry.toFixed(4)),
        metric('Est. liquidation', usd(p.liquidation)), metric('Entry fee rate', p.feeBps.toFixed(2) + ' bps'),
        metric('Paper target only', p.take ? usd(p.take) : 'Signal'),
        metric('Paper stop only', p.stop ? usd(p.stop) : 'Signal'));
      $('ticket-review').hidden = false;
      submit.textContent = 'Continue to Jupiter · ' + action;
      interval = setInterval(tick, 500);
      tick();
      preview.disabled = false;
    } catch (error) {
      if (current === revision) clear(error.message || 'Public estimate unavailable.');
    }
  };
  submit.onclick = async event => {
    if (!event.isTrusted || busy || !dialog.open || !check.checked || submit.disabled || !estimate) return;
    const { request, expires } = estimate;
    if (Date.now() >= expires || request.collateral !== amount.value || request.side !== side.value ||
        request.symbol !== selection?.symbol) return clear('Trade changed. Review it again.');
    busy = true;
    clear('Opening a new Jupiter tab for manual confirmation…');
    side.disabled = amount.disabled = true;
    const current = revision;
    let message = 'Draft unverified. Check any partial edits and open orders on Jupiter. Nothing was submitted here.';
    try {
      const result = await call({ type: 'reviewPerpsTrade', ...request });
      if (result?.staged) message = 'Draft prepared. Review and commit on Jupiter. Confirm any fill there before opening another trade.';
    } catch { /* Never retry a failed or uncertain handoff. */ }
    finally {
      busy = false;
      side.disabled = amount.disabled = false;
      if (current === revision) {
        side.value = amount.value = '';
        clear(message);
      } else clear();
    }
  };
  top.onclick = profile.onclick = edit;
  return row => {
    if (dialog.open) dialog.close();
    selection = row;
    top.disabled = profile.disabled = !row;
    top.textContent = row ? 'Manual live trade · ' + row.symbol : 'Manual live trade';
    if (row) profile.textContent = 'Prepare ' + row.symbol + ' live trade';
  };
}

function mountProfiles(study, selectHype, live) {
  const { rows, start, split, end, portfolio, portfolioStress } = study;
  const market = $('profile-market'), family = $('profile-family'), scope = $('profile-role');
  for (const id of new Set(rows.map(row => row.symbol))) market.add(new Option(id, id));
  for (const id of new Set(RULES.map(rule => rule.family))) family.add(new Option(id, id));
  $('dates').textContent = 'Ranked on validation ' + utc(start) + ' – ' + utc(split - 1) +
    ' · Later test ' + utc(split) + ' – ' + utc(end - 1) + ' UTC · Net after costs in USD';
  const selected = rows.filter(row => row.auto);
  $('method').textContent = rows.length + ' profiles · Auto selection ' + (selected.map(row => row.symbol).join(', ') || 'none') +
    ' · ' + rows.filter(row => row.bot).length + ' comparison bots · $2,500 starting equity · $250 exposure per trade.';
  $('eligibility').textContent = study.eligibility;
  $('stress').textContent = study.stressNote;
  $('dates-note').textContent = study.datesNote;
  $('portfolio-replay').textContent = 'Historical Auto results in the later period · ' + money(portfolio.net) +
    ' net · ' + money(portfolioStress.net) + ' under stress · ' + usd(portfolio.dd) + ' max drawdown';
  $('combined').replaceChildren(...outcomes(portfolio, portfolioStress));

  const compare = mountComparison(rows), ticket = mountTicket();
  const activity = $('strategy-activity');
  activity.addEventListener('click', async () => {
    try {
      await chrome.tabs.create({ url: chrome.runtime.getURL('src/perps/activity.html' + (activity.dataset.selection ?? '')) });
    } catch {
      activity.textContent = 'Retry strategy activity ↗';
    }
  });
  const size = 5;
  let offset = 0, filtered;
  function inspect(row) {
    compare(row);
    ticket(row);
    live.select(row);
    activity.dataset.selection = row ? '#' + new URLSearchParams({ market: row.symbol, rule: row.rule }) : '';
    $('jump-profile').hidden = !row;
    $('jump-profile').textContent = row ? 'View ' + row.symbol + ' profile #' + row.rank + ' and trade controls ↓' : '';
    const setup = $('hype-profile');
    setup.hidden = setup.disabled = row?.symbol !== 'HYPE';
    if (row?.symbol === 'HYPE') {
      selectHype(row.rule);
      setup.onclick = () => {
        selectHype(row.rule);
        location.hash = 'hype';
        $('hype-rule').focus({ preventScroll: true });
        $('hype').scrollIntoView({ block: 'start' });
      };
    }
    if (!row) return;
    const rule = RULE_BY_ID.get(row.rule);
    $('detail-name').textContent = row.symbol + ' · ' + name(row);
    $('detail-family').textContent = '#' + row.rank + ' · ' + role(row) + ' · ' + study.terms[row.symbol].venue +
      ' · ' + (row.eligible ? 'Passed validation' : 'Failed validation');
    $('criteria').textContent = rule.description;
    $('exits').textContent = (['volty', 'channel'].includes(rule.kind)
      ? 'Checks each observed mark.' : 'The signal expires one minute after the close.') +
      ' A gap can skip a trigger or cause liquidation.';
    $('detail-rows').replaceChildren(...outcomes(row.validation, row.test, row.validationStress, row.stress));
    for (const item of $('profile-rows').children) {
      const selected = String(row.rank) === item.dataset.rank;
      item.dataset.selected = String(selected);
      item.querySelector('button').setAttribute('aria-pressed', String(selected));
    }
  }
  function render(selection) {
    const page = filtered.slice(offset, offset + size);
    $('previous').disabled = offset === 0;
    $('next').disabled = offset + size >= filtered.length;
    $('range').textContent = !page.length ? 'No matches' : (offset + 1) + '–' + (offset + page.length) + ' of ' + filtered.length;
    $('profile-detail').hidden = !page.length;
    if (!page.length) {
      inspect(null);
      const message = market.value === 'unavailable'
        ? 'This market has no profiles here. Choose a market above or check Paper monitor for other contracts.'
        : 'No matching profiles. Try a different market or indicator.';
      $('profile-rows').replaceChildren(empty(message, 5));
      return;
    }
    $('profile-rows').replaceChildren(...page.map(row => {
      const link = el('button', { class: 'link', 'aria-controls': 'profile-detail' },
        row.symbol, el('span', { class: 'compact', text: ' · #' + row.rank + ' · ' + role(row) }),
        el('small', { text: name(row) }));
      return el('tr', { dataset: { rank: row.rank }, onclick: () => inspect(row) },
        cell(row.rank), el('td', {}, link, live.rowButton(row, () => inspect(row))), cell(role(row), row.auto ? 'accent' : ''),
        value(row.validation.net), value(row.test.net));
    }));
    inspect(selection ?? page[0]);
  }
  function filter() {
    offset = 0;
    filtered = matchingProfiles(rows, market.value, family.value, scope.value);
    render();
  }
  for (const control of [market, family, scope]) control.addEventListener('change', filter);
  $('previous').onclick = () => { offset -= size; render(); };
  $('next').onclick = () => { offset += size; render(); };
  function openMarket() {
    const hash = location.hash;
    const review = new URLSearchParams(hash.slice(1)).has('review');
    if (!review && !hash.startsWith('#profiles-')) return false;
    if (review) {
      const row = linkedProfile(rows, hash);
      if (row) {
        showProfile(row, { focus: false, marketOnly: true });
        void live.reviewLink(row);
        return true;
      }
    }
    // A stale link must never offer a different market as its fallback trade.
    const symbol = review ? null : hash.slice('#profiles-'.length);
    market.value = rows.some(row => row.symbol === symbol) ? symbol : 'unavailable';
    family.value = scope.value = '';
    filter();
    market.focus({ preventScroll: true });
    $('profiles').scrollIntoView({ block: 'start' });
    return true;
  }
  if (!openMarket()) filter();
  window.addEventListener('hashchange', openMarket);
  function showProfile(bot, { focus = true, marketOnly = false } = {}) {
    const next = marketOnly ? rows.filter(r => r.symbol === bot.symbol) : rows;
    const i = next.findIndex(r => r.symbol === bot.symbol && r.rule === bot.rule);
    if (i < 0) return;
    market.value = marketOnly ? bot.symbol : '';
    family.value = scope.value = '';
    filtered = next;
    offset = Math.floor(i / size) * size;
    render(next[i]);
    if (focus) $('detail-name').focus();
  }
  return showProfile;
}

export function workerStatus(state, now) {
  if (!state) return { label: 'Off', timing: 'Start Auto and the comparison bots together.', notice: '' };
  const { running, lastTick, halted } = state;
  const age = now - (lastTick || state.started);
  const pending = running || state.bots.some(bot => bot.position);
  const delayed = pending && (age > 75 || age < -5);
  const label = !running ? 'Paused' : halted ? 'Auto halted' : delayed ? 'Delayed' : 'Running';
  const timing = !lastTick ? pending ? 'Waiting for the first background check' : 'No background checks yet' :
    'Last check ' + utc(lastTick, true) + ' UTC' + (pending && age >= 0 ? ' · ' + Math.floor(age) + 's ago' : '');
  const messages = [];
  if (state.bots.some(bot => bot.fundingEstimated === true))
    messages.push('A gap crossed multiple GUM funding periods. Carry and P&L use an estimated rate.');
  if (delayed) messages.push('Background check delayed. Prices and open P&L may be stale.');
  const stalled = state.bots.filter(b => b.position && staleMark(b, lastTick, now));
  if (stalled.length) {
    const symbols = [...new Set(stalled.map(b => b.symbol))];
    messages.push('Stale marks for ' + symbols.join(', ') + '. Open P&L uses the last quote. Exits need a fresh mark.');
  }
  if (!running) messages.push('Portfolio entries paused. Open positions remain under exit management. Independent HYPE bots have separate controls.');
  if (halted) messages.push('The drawdown limit halted Auto entries.' + (running ? ' Comparison bots continue.' : ''));
  return { label, timing, notice: messages.join(' ') };
}

function renderPositions(bots, lastTick, now) {
  $('positions').replaceChildren(...bots.filter(b => b.position).map(bot => {
    const p = bot.position;
    return el('article', { class: 'panel' },
      el('h3', { text: bot.symbol + ' · ' + side(p.direction) + ' · ' + (bot.auto ? 'Auto' : 'Bot') }),
      el('p', { text: name(bot) + ' · Opened ' + utc(p.openedAt, true) + ' UTC' }),
      staleMark(bot, lastTick, now) ? el('p', { class: 'warn', text: 'Stale mark · exits waiting for a fresh quote' }) : null,
      el('dl', {},
        metric('Entry', usd(p.entry)), metric('Last mark', usd(bot.mark)),
        metric('Open P&L', money(bot.unrealized), signClass(bot.unrealized)),
        metric('Notional', usd(p.size)), metric('Margin', usd(p.deposit)), metric('Est. liquidation', usd(p.liquidation)),
        metric('Take profit', usd(p.take)), metric('Stop loss', usd(p.stop)), metric('Last mark UTC', utc(bot.lastPoint, true))));
  }));
}

// Attach the actual column headings to compact rows so that changing a heading
// cannot silently put a different label on the mobile value.
function renderLedger(body, rows) {
  const headers = body.closest('table').tHead.rows[0].cells;
  for (const row of rows) {
    for (const cell of row.cells) cell.dataset.label = headers[cell.cellIndex].textContent;
  }
  body.replaceChildren(...rows);
}

export function matchingBots(bots, scope) {
  return bots.filter(b => !scope || (scope === 'held' ? b.position : scope === 'auto' ? b.auto : !b.auto));
}

function renderBots(state, showProfile, now, live) {
  const rows = matchingBots(state?.bots ?? [], $('bot-filter').value);
  renderPositions(rows, state?.lastTick, now);
  const open = rows.filter(bot => bot.position).length;
  const count = state ? rows.length + ' of ' + state.bots.length + ' strategies · ' + open + ' open' : '';
  if ($('bot-count').textContent !== count) $('bot-count').textContent = count;
  // Polling must not steal focus from a keyboard user inspecting bot names.
  const focused = document.activeElement?.dataset.key;
  const body = $('bot-rows');
  renderLedger(body, rows.map(bot => {
    const key = [bot.auto, bot.symbol, bot.rule].join('/');
    const link = el('button', { class: 'link bot', dataset: { key }, onclick: () => showProfile(bot) },
      bot.symbol + (bot.auto ? ' · Auto' : ' · Bot'), el('small', { text: name(bot) }));
    const review = live.rowButton(bot);
    if (review) review.dataset.key = 'live/' + key;
    const age = Math.floor(now - bot.lastPoint);
    const stale = staleMark(bot, state.lastTick, now);
    const net = bot.pnl + bot.unrealized;
    return el('tr', {}, el('td', {}, link, review),
      el('td', { class: signClass(net) }, money(net),
        stale && bot.position ? el('small', { class: 'warn', text: 'Stale mark' }) : null),
      el('td', { class: stale ? 'warn' : '' }, usd(bot.mark), el('small', {
        text: !bot.lastPoint ? 'No mark' : stale ? 'Stale' : Math.max(age, 0) + 's ago',
      })),
      el('td', { class: 'wrap' }, bot.status, el('small', { text: bot.signal })),
      bot.position ? value(bot.unrealized) : cell('Flat'), value(bot.pnl), cell(bot.wins + ' / ' + bot.trades),
      cell(usd(bot.dd)), cell(usd(bot.fees) + ' / ' + usd(bot.carry)));
  }));
  if (focused) Array.from(body.querySelectorAll('button')).find(b => b.dataset.key === focused)?.focus({ preventScroll: true });
  if (!rows.length) body.append(empty(state ? 'No bots match this filter.' : 'Start the paper run to see forward results.', 9));
}

let renderedJournal;
function renderJournal(recent) {
  // Unlike the moving quotes, up to 250 closed trades stay identical on
  // most polls. Keep the table and a reader's text selection intact.
  const signature = JSON.stringify(recent);
  if (renderedJournal === signature) return;
  $('trade-count').textContent = recent.length + ' of up to 250 recent exits';
  renderLedger($('trade-rows'), recent.slice().reverse().map(t => el('tr', {},
    cell(utc(t.time, true)),
    el('td', {}, t.symbol + (t.auto ? ' · Auto' : ' · Bot'), el('small', { text: name(t) })),
    cell(side(t.direction)), cell(usd(t.entry)), cell(usd(t.price)), cell(t.reason),
    cell(usd(t.fees)), cell(usd(t.carry)), value(t.pnl))));
  if (!recent.length) $('trade-rows').append(empty('No closed paper positions yet.', 9));
  renderedJournal = signature;
}

function renderForward(state, now, showProfile, live) {
  const a = state?.auto;
  const realized = Number.isFinite(a?.equity) ? a.equity - CAPITAL : null;
  const count = state?.bots.filter(bot => bot.auto && bot.position).length;
  $('auto-started').textContent = state ? 'Started ' + utc(state.started, true) + ' UTC' : 'No saved run';
  $('metrics').replaceChildren(
    metric('Marked equity', usd(a?.marked)),
    metric('Realized net', money(realized), signClass(realized)),
    metric('Open positions', state ? count + ' / ' + MAX_OPEN : '—'),
    metric('Wins / closed', a ? a.wins + ' / ' + a.trades : '—'),
    metric('Max drawdown', usd(a?.dd)), metric('Fees / carry', a ? usd(a.fees) + ' / ' + usd(a.carry) : '—'));
  renderBots(state, showProfile, now, live);
  renderJournal(state?.recent ?? []);
}

// An older asynchronous read must not undo the state shown after a control click.
// The store separately rejects stale controls from other windows by epoch.
export function portfolioSession({ read, control, render, setNews }) {
  let state = null, ready = false, writing = false, reading = false, revision = 0;
  async function refresh() {
    if (writing || reading) return;
    reading = true;
    const before = revision;
    try {
      const value = await read();
      if (before !== revision) return;
      render(value);
      state = value;
      ready = true;
    } catch {
      if (before !== revision) return;
      ready = false;
      render(null, 'Cannot read the saved paper account. Controls are locked until the next successful check.');
    } finally { reading = false; }
  }
  async function change(running, news = false) {
    if (writing || !ready || (news ? !state : running === (state?.running ?? false))) return;
    writing = true;
    revision++;
    try {
      const value = await (news ? setNews : control)(running, state?.epoch ?? null);
      render(value);
      state = value;
    } catch {
      ready = false;
      render(null, 'The account may have changed in another window. Checking the saved state again before accepting a new action.');
    } finally { writing = false; }
  }
  return { refresh, change };
}

function download(state, study) {
  const data = {
    exported: new Date().toISOString(), mode: 'paper', recentLimit: 250,
    rules: RULES, study, historicalSizing: SIZING, pairedSettings: profitFactors(study.rows), account: state,
  };
  const file = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(file);
  try {
    el('a', { href: url, download: 'jupiter-10x-' + data.exported.slice(0, 10) + '.json' }).click();
  } finally { setTimeout(() => URL.revokeObjectURL(url), 30000); }
}

async function mount() {
  const { STUDY } = await import('./portfolio-study.js');
  const { portfolioStore, readPortfolio, controlPortfolio, readHypeStatus, controlHypeTrial } = await import('./portfolio-store.js');
  let showProfile;
  const select = (...args) => showProfile?.(...args);
  const live = mountLiveControls({ rows: STUDY.rows, showProfile: select });
  const hype = mountHype({ rows: STUDY.rows, read: readHypeStatus, control: controlHypeTrial, renderLedger,
    showProfile: select, live });
  const ready = hype.refresh();
  // A slow saved HYPE selection must not replace a later profile review.
  if (location.hash === '#hype') await ready;
  showProfile = mountProfiles(STUDY, hype.select, live);
  if (location.hash === '#hype') hype.show();
  const [start, pause, resume, save] = ['start', 'pause', 'resume', 'export'].map(id => $('portfolio-' + id));
  const news = $('portfolio-news');
  const controls = [start, pause, resume, save, news];
  const now = () => Math.floor(Date.now() / 1000);
  let state;
  function render(current, error = '') {
    state = current;
    info('error', error);
    const { label, timing, notice } = workerStatus(state, now());
    $('portfolio-status').textContent = error ? 'Unavailable' : label;
    $('portfolio-status').className = error || notice ? 'warn' : state?.running ? 'pos' : '';
    $('timing').textContent = error ? '' : timing;
    info('notice', error ? '' : notice);
    start.hidden = Boolean(state);
    pause.hidden = !state?.running;
    resume.hidden = !state || state.running;
    for (const button of controls) button.disabled = button.hidden || Boolean(error);
    news.checked = state?.newsExits === true;
    news.disabled = !state || !newsAvailable() || Boolean(error);
    $('portfolio-news-status').textContent = !newsAvailable() ? 'Available after the next idle update.' :
      !state ? 'Available after starting paper Auto.' :
      news.checked ? state.bots.some(b => b.auto && b.position) ? state.newsStatus || 'Waiting for a mark' :
        'Waiting for an Auto position' : 'Off';
    renderForward(state, now(), showProfile, live);
  }
  const session = portfolioSession({ read: readPortfolio, control: controlPortfolio, setNews: portfolioStore().news, render });
  news.onchange = async () => {
    for (const control of controls) control.disabled = true;
    await session.change(news.checked, true);
  };
  for (const button of [start, pause, resume]) {
    button.onclick = async () => {
      if (button.disabled || button.hidden) return;
      for (const control of controls) control.disabled = true;
      await session.change(button !== pause);
    };
  }
  save.onclick = () => { if (!save.disabled) download(state, STUDY); };
  $('bot-filter').onchange = () => renderBots(state, showProfile, now(), live);
  const visible = () => {
    if (!document.hidden) {
      void session.refresh();
      void hype.refresh();
    }
  };
  setInterval(visible, 5000);
  document.addEventListener('visibilitychange', visible);
  await session.refresh();
}

if (typeof document !== 'undefined') {
  mount().catch(() => {
    $('portfolio-status').textContent = 'Unavailable';
    info('error', 'The paper trading dashboard could not load. Reopen it from the updated Perps panel.');
  });
}
