/** Scalp's paper-only results. All numbers are closed trades, never marks
 * on open positions. The view cannot call a venue or start the Auto box. */
import { botOutcomes, tradeTotals, TRADES_KEPT } from './scalp-trades.js';
import { EVIDENCE_WARMUP, paperEvidence } from './paper-evidence.js';

const $ = id => document.getElementById(id);
const node = (tag, text = '', className = '') => {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = className;
  return el;
};
const PAGE_SIZE = 25;
const closeDate = new Intl.DateTimeFormat(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
const closeTime = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const rate = (wins, n) => n ? `${(100 * wins / n).toFixed(1)}%` : '—';
const price = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 9 });

function botLabel(bot) {
  if (bot.sniper) return bot.name;
  const o = bot.options;
  const exits = [o.closeOnReversal && 'Reversal', o.closeOnOpposite && 'Opposite',
    o.closeOnSecondOpposite && 'Second opposite', o.closeOnTake && 'Take profit'].filter(Boolean);
  return `${bot.name.split(' · ')[0]} · ${exits.join(' + ') || 'No exit'}`;
}

function strategy(bot) {
  const o = bot.options;
  const entry = o.entryNeed === 'turn' ? 'Turn' : o.entryNeed === 'very' ? 'Very strong' : 'Strong';
  const swing = !o.swing ? 'Swing off' : o.swingNeed === 'very' ? 'Very strong swing'
    : o.swingSlope ? `Swing on ${o.swingSlopeS} s slope` : 'Swing on';
  return `${entry} entry · ${bot.payout.leverage}× · ${swing}`;
}

function pct(value) {
  return Number.isFinite(value)
    ? `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(2)}%` : '—';
}

function percent(el, value) {
  el.dataset.sign = value > 0 ? 'up' : value < 0 ? 'down' : '';
  el.textContent = pct(value);
}

function comparisonRows(e) {
  const rows = [
    ['Classic study', `Retrospective sensitivity on ${e.n} comparable closed paper trades · ${e.omitted} unavailable. The bot keeps its original settings and results.`],
    ['Terms', 'Recorded leverage and fills · 1 bp close fee · 2 bp liquidation buffer · 0.2 bp deadband · adjusted gains capped at 30× with progressive 3–6% fees.'],
    ['Path limits', 'Saved extremes can miss ticks. Count a possible rounded bust as a loss. Omit ambiguous cap hits, paths crossing both barriers and manual closes without a verified 15 s hold from fill to press. Exit decisions stay fixed.'],
  ];
  if (e.n) rows.push(
    ['Same trades', `Across ${e.horizons} recorded timeframe${e.horizons === 1 ? '' : 's'} · Original mean ${pct(e.original)} · Classic mean ${pct(e.net)}`],
    ['Concentration', `Best ${pct(e.best)} · Classic mean without that trade ${pct(e.withoutBest)}`],
    ['Prior evidence', `Require ${EVIDENCE_WARMUP} earlier closes on the same recorded timeframe and a positive Classic mean with and without the best. Skipped calls still inform later decisions. Older records may show the timeframe at exit.`],
    ['Screen replay', `${e.kept} of ${e.n} retained · ${e.warmup} in warmup · ${e.kept ? pct(e.perTrade) + ' per retained trade' : 'stayed in cash'}`],
    ['Per opportunity', `${pct(e.perOpportunity)} including zero for skips · change vs all comparable trades ${e.delta > 0 ? '+' : ''}${e.delta.toFixed(2)} percentage points. Only the retained history in this scope counts.`],
  );
  return rows;
}

function cell(label, text, metric) {
  const td = node('td', text);
  td.dataset.label = label;
  if (metric) td.dataset.metric = metric;
  return td;
}

function netCell(label, value, metric) {
  const td = cell(label, '', metric);
  percent(td, value);
  return td;
}

function focusOn(el) {
  el.focus({ preventScroll: true });
  el.scrollIntoView({ block: 'start' });
}

function overview(rows, saved) {
  const { n, ahead, netPct, liquidated } = tradeTotals(rows);
  const losses = rows.filter(row => row.netPct < 0).length;
  $('bots-closed').textContent = n.toLocaleString();
  $('bots-wl').textContent = n ? `${ahead} / ${losses}` : '—';
  $('bots-rate').textContent = rate(ahead, n);
  percent($('bots-average'), n ? netPct / n : null);
  percent($('bots-total'), n ? netPct : null);
  const source = saved ? `From the last ${TRADES_KEPT.toLocaleString()} trades saved for this coin`
    : `Last ${TRADES_KEPT.toLocaleString()} paper bot trades in this window`;
  const result = n ? `${n - ahead - losses} flat · ${liquidated} liquidated. Total net adds each trade’s return on collateral without compounding.`
    : 'No closed bot trades yet. Results appear when a simulated position closes.';
  $('bots-basis').textContent = `${source}. ${result}`;
}

export function paperBotView({ symbol, page, settings, title, toggle, copy, remove, download, reason }) {
  const table = $('bots-table'), filter = $('bots-history'), scope = $('bots-scope'), sort = $('bots-sort');
  const expanded = new Set();
  let results, offset = 0, list = [], previousScope;
  const owners = new Map();
  $('bots-market').textContent = `${symbol} · ${page}`;

  function filtered() {
    if (filter.value === 'archived') return results.archived;
    return results.byId.get(filter.value)?.rows ?? results.rows;
  }

  function history(reset = true) {
    const rows = filtered(), n = rows.length;
    if (reset || offset >= n) offset = 0;
    $('bots-export').disabled = !n;
    $('bots-pages').hidden = n <= PAGE_SIZE;
    $('bots-newer').disabled = !offset;
    $('bots-older').disabled = offset + PAGE_SIZE >= n;
    const visible = rows.slice(offset, offset + PAGE_SIZE);
    $('bot-history-info').textContent = n
      ? `${n === 1 ? '1 closed trade' : `${offset + 1}–${offset + visible.length} of ${n} closed trades`} · newest first · local time`
      : 'No closed trades for this selection.';
    $('bot-trades').hidden = !n;
    $('bot-trades').tBodies[0].replaceChildren(...visible.map(row => {
      const tr = node('tr'), date = new Date(row.closeAt);
      tr.dataset.tradeId = row.id;
      const owner = owners.get(row);
      if (owner) tr.dataset.botId = owner.id;
      const name = cell('Bot', owner ? botLabel(owner) : row.bot);
      name.title = row.bot;
      if (!owner) name.append(node('small', 'Unmatched'));
      const closed = cell('Closed', closeDate.format(date));
      closed.append(node('small', closeTime.format(date)));
      const side = cell('Side', row.side === 'long' ? 'Long' : 'Short');
      if (row.leverage) side.append(node('small', `${row.leverage}×`));
      tr.append(name, closed, side, cell('Entry', price.format(row.entry)), cell('Exit', price.format(row.exit)),
        cell('Held', Number.isFinite(row.heldS) ? `${row.heldS.toFixed(1)} s` : '—'),
        cell('Exit reason', row.liquidated ? 'Liquidated' : reason(row.reason)), netCell('Net', row.netPct));
      return tr;
    }));
  }

  function showHistory(id) {
    filter.value = id;
    history();
    focusOn($('bot-history-title'));
  }

  function botRows(bot) {
    const t = results.byId.get(bot.id), open = expanded.has(bot.id);
    const evidence = paperEvidence(t.rows, { symbol, page, bot });
    const tr = node('tr'), name = node('td'), run = node('td'), management = node('td');
    tr.tabIndex = -1;
    tr.dataset.botId = bot.id;
    tr.dataset.running = String(bot.running);
    name.title = title(bot);
    const short = bot.name.split(' · ')[0];
    name.append(node('strong', botLabel(bot), 'bot-name'), node('small', strategy(bot)),
      node('small', bot.error || bot.activity, 'bot-state'));
    if (evidence) {
      const { n, kept, warmup } = evidence;
      const summary = !n ? 'No comparable closes' : n === warmup ? `Warmup · ${n} closes`
        : kept ? `${kept}/${n} kept` : `0/${n} kept · cash`;
      const label = node('small', 'Study · ' + summary, 'bot-evidence');
      label.title = 'Retrospective Classic comparison only. Open Settings for costs, skipped trades and the effect of the largest win.';
      name.append(label);
    }
    if (bot.error) name.dataset.error = 'true';
    const action = (cls, text, hint, fn) => {
      const button = node('button', text, cls);
      button.type = 'button';
      button.title = hint;
      button.setAttribute('aria-label', `${text} · ${botLabel(bot)}`);
      button.addEventListener('click', fn);
      return button;
    };
    const power = action('bot-power', bot.running ? 'On' : 'Off', bot.running ? 'Stop this bot' : 'Start this bot', () => toggle(bot.id));
    power.setAttribute('aria-pressed', String(bot.running));
    run.append(power);
    const actions = node('div', '', 'bot-actions');
    const expand = action('bot-expand', 'Settings', 'Show strategy settings and backtest results', () => {
      if (open) expanded.delete(bot.id); else expanded.add(bot.id);
      roster();
    });
    expand.setAttribute('aria-expanded', String(open));
    actions.append(expand, action('bot-history', 'Trades', 'Show closed trades for this bot', () => showHistory(bot.id)));
    if (!bot.sniper) actions.append(action('bot-to-auto', 'To Auto',
      `Copy ${short} to Auto while it is off. Take profit and stop loss stay unchanged.`, () => copy(bot.id)));
    if (bot.origin !== 'suite') actions.append(action('bot-remove', 'Remove', 'Remove this bot.', () => {
      expanded.delete(bot.id);
      remove(bot.id);
    }));
    management.append(actions);
    const win = cell('Win rate', rate(t.wins, t.trades), 'rate');
    if (t.trades) win.append(node('small', `${t.wins} W · ${t.losses} L`));
    const last = netCell('Last trade', t.rows[0]?.netPct, 'last');
    if (t.trades) last.append(node('small', closeTime.format(Date.parse(t.rows[0].closeAt))));
    tr.append(name, run, cell('Trades', t.trades, 'trades'), win,
      netCell('Avg. net', t.meanNetPct, 'average'), netCell('Total net', t.trades ? t.netPct : null, 'net'), last, management);
    if (!open) return [tr];
    const detail = node('tr', '', 'bot-detail'), td = node('td'), dl = node('dl');
    td.colSpan = tr.children.length;
    const metrics = `${t.wins} wins, ${t.losses} losses, ${t.flat} flat, ${t.liquidated} liquidated`;
    const rows = [['Outcomes', metrics], ...settings(bot)];
    if (evidence) rows.push(...comparisonRows(evidence));
    for (const [label, value] of rows) dl.append(node('dt', label), node('dd', value));
    td.append(dl);
    detail.append(td);
    return [tr, detail];
  }

  function roster() {
    const active = document.activeElement;
    const focused = table.contains(active) && active.closest('[data-bot-id]')?.dataset.botId;
    const ordered = [...list];
    if (sort.value !== 'roster') ordered.sort((a, b) => {
      const x = results.byId.get(a.id), y = results.byId.get(b.id);
      if (!x.trades || !y.trades || sort.value === 'busy') return y.trades - x.trades;
      return sort.value === 'best' ? y.netPct - x.netPct : x.netPct - y.netPct;
    });
    table.tBodies[0].replaceChildren(...ordered.flatMap(botRows));
    if (focused) {
      const row = table.querySelector(`tr[data-bot-id="${focused}"]`);
      const target = active.tagName === 'BUTTON' ? row?.querySelector('.' + active.className) : row;
      (target ?? $('bots-add')).focus({ preventScroll: true });
    }
  }

  sort.addEventListener('change', roster);
  filter.addEventListener('change', () => history());
  $('bots-journal').addEventListener('click', () => showHistory('all'));
  $('bots-top').addEventListener('click', () => focusOn($('tab-bots')));
  $('bots-export').addEventListener('click', () => download(filtered()));
  for (const [id, shift] of [['bots-newer', -PAGE_SIZE], ['bots-older', PAGE_SIZE]]) {
    $(id).addEventListener('click', () => { offset += shift; history(false); focusOn($('bot-history-title')); });
  }

  return (bots, records) => {
    list = bots;
    const selected = filter.value;
    results = botOutcomes(records, list, { symbol, page });
    overview(results.rows, scope.value === 'saved');
    const options = [new Option('All paper bots', 'all')];
    owners.clear();
    for (const bot of list) {
      options.push(new Option(botLabel(bot), bot.id));
      for (const row of results.byId.get(bot.id).rows) owners.set(row, bot);
    }
    if (results.archived.length) options.push(new Option('Removed or unmatched bots', 'archived'));
    filter.replaceChildren(...options);
    if (options.some(option => option.value === selected)) filter.value = selected;
    roster();
    history(previousScope !== scope.value || filter.value !== selected);
    previousScope = scope.value;
  };
}
