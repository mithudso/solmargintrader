import { TV_PRESETS } from './strategies.js';
import { ZEC_STUDY as study } from './zec-study.js';

const $ = id => document.getElementById('study-' + id);
const percent = n => (n > 0 ? '+' : '') + n.toFixed(2) + '%';
const tone = n => n > 0 ? 'up' : n < 0 ? 'down' : '';
const exits = row => row.tp + '/' + row.sl;
const date = time => new Date(time * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const label = preset => ({ channel: 'Channel', pivot: 'Pivot', sma: 'SMA' })[preset.kind] + ' ' + preset.step / 60 + 'm';
const presetFor = row => TV_PRESETS.find(preset => preset.id === row.id);
const delayLoss = row => row.delayed?.validation.trim <= 0 ? 'validation' : row.delayed?.test.trim <= 0 ? 'the later test' : '';
const fills = {
  taker: '3.5 bps fee + 2 bps slippage per side.',
  stress: '3.5 bps fee + 5 bps slippage per side.',
  maker: 'One-minute retest · 0.5 bps maker entry · 3.5 bps taker exit + 2 bps slippage.',
};

function cell(tag, text, className = '') {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  return element;
}

function showMetrics(row) {
  const metrics = [
    ['Closed trades', 'trades'],
    ['Max drawdown', 'dd', n => n.toFixed(2) + '%'],
    ['Liquidations', 'liqs'],
    ['Fees + network ($)', 'feesUsd', n => n.toFixed(2)],
    ['Funding cost ($)', 'fundingUsd', n => n.toFixed(2)],
    ['Net without top 2', 'trim', percent],
  ];
  if (row.mode === 'maker') metrics.push(['Missed entries', 'missed']);
  if (row.validation.refused || row.test.refused) metrics.push(['Refused entries', 'refused']);
  if (row.delayed) metrics.push(['Delayed net', 'net', percent, row.delayed],
    ['Delayed without top 2', 'trim', percent, row.delayed]);
  $('body').replaceChildren(...metrics.map(([title, key, format = String, source = row]) => {
    const tr = document.createElement('tr');
    const header = cell('th', title);
    header.scope = 'row';
    tr.append(header);
    for (const period of [source.validation, source.test]) {
      const value = period[key];
      const style = format === percent ? tone(value) : key === 'liqs' && value ? 'down' : '';
      tr.append(cell('td', format(value), style));
    }
    return tr;
  }));
}

export function mountComparison(loadPaperSettings) {
  const { rows, selected, from, split, end, capital, notional } = study;
  const pick = selected === null ? null : rows[selected];
  const candidates = rows.filter(row => row.mode === 'taker' && row.qualified && row !== pick);
  const high = rows.filter(row => row.leverage === 50);
  const positive = high.filter(row => row.test.net > 0).length;
  const headline = pick?.qualified && !delayLoss(pick) ? 'Validation pick passed both periods. Paper trial only.'
    : pick ? 'No live candidate. The validation pick failed the robustness checks.'
      : 'No live candidate. No taker setup qualified in validation.';
  $('verdict').textContent = `${headline} At 50×, ${positive} of ${high.length} setups made money after costs in the later test.`;
  $('periods').textContent = `Validation ${date(from)}–${date(split - 1)} · Later test ${date(split)}–${date(end - 1)}, ${new Date((end - 1) * 1000).getUTCFullYear()} UTC`;
  $('method').textContent = `${rows.length} replays · $${capital} starting equity · $${notional} fixed notional · long and short. Returns are a share of the account. Channel uses 20 bars, Pivot uses 4 left and 2 right, SMA uses 9 and 18.`;

  const leverage = $('leverage');
  const mode = $('mode');
  const bracket = $('exits');
  for (const value of new Set(rows.map(row => row.leverage))) leverage.add(new Option(value + '×', value));
  for (const value of new Set(rows.map(exits))) bracket.add(new Option(value === '0/0' ? 'Signal only' : value, value));
  let current;
  let lock = 'Checking paper account…';

  function updateCopy() {
    const reason = current.mode !== 'taker' ? 'Comparison only. Choose Taker to load settings.' : lock;
    $('copy').disabled = Boolean(reason);
    $('note').textContent = reason || `Preview $${notional} notional, long and short. The strategy stays off.`;
  }

  function inspect(row) {
    current = row;
    const status = row.qualified ? row === pick ? 'Passed both periods' : 'Hindsight candidate · paper trial only'
      : row.mode === 'taker' ? 'Did not qualify' : 'Comparison only';
    $('name').textContent = `${label(presetFor(row))} · ${row.leverage}× · ${status}`;
    showMetrics(row);
    let caution = '';
    if (row.leverage === 50) caution = '50× leaves about 0.18% to liquidation at entry in this model. A 0.3% stop can trigger too late.';
    else if (row.test.net > 0 && row.test.trim <= 0) caution = 'The later gain disappears without the two biggest wins.';
    else if (delayLoss(row)) caution = `With delayed fills, ${delayLoss(row)} lost money without its two biggest wins.`;
    $('caution').textContent = caution;
    updateCopy();
  }

  // Keep a fixed strategy order and the same radio elements while filtering.
  const choices = TV_PRESETS.map(preset => {
    const radio = document.createElement('input');
    radio.type = 'radio';
    radio.name = 'study-strategy';
    radio.value = preset.id;
    const name = cell('span', label(preset));
    name.prepend(radio);
    const validation = cell('span', '');
    const test = cell('span', '');
    const line = cell('label', '', 'study-row');
    line.append(name, validation, test);
    $('rows').append(line);
    const choice = { radio, validation, test };
    radio.addEventListener('change', () => inspect(choice.row));
    return choice;
  });

  function compare(id) {
    $('costs').textContent = fills[mode.value] + ' Plus funding and $0.01 per fill.';
    const matching = rows.filter(row => row.leverage === Number(leverage.value)
      && row.mode === mode.value && exits(row) === bracket.value);
    for (const choice of choices) {
      const { radio, validation, test } = choice;
      const row = matching.find(item => item.id === radio.value);
      choice.row = row;
      radio.checked = radio.value === id;
      validation.textContent = percent(row.validation.net);
      validation.className = tone(row.validation.net);
      test.textContent = percent(row.test.net);
      test.className = tone(row.test.net);
      radio.setAttribute('aria-label', `${label(presetFor(row))}, validation ${validation.textContent}, later test ${test.textContent}`);
    }
    inspect(matching.find(row => row.id === id));
  }

  function show(row) {
    leverage.value = String(row.leverage);
    mode.value = row.mode;
    bracket.value = exits(row);
    compare(row.id);
  }

  function shortcut(button, title, row) {
    button.append(cell('span', title + ' ↓'), cell('strong', `${label(presetFor(row))} · ${row.leverage}×`),
      cell('span', `Later ${percent(row.test.net)}`), cell('span', `Without top 2 ${percent(row.test.trim)}`));
    if (row.test.net > 0 && row.test.trim <= 0) button.append(cell('span', 'Relies on top wins', 'study-delay'));
    if (row.qualified && delayLoss(row)) button.append(cell('span', 'Delay check failed', 'study-delay'));
    button.hidden = false;
    button.addEventListener('click', () => {
      show(row);
      choices.find(choice => choice.radio.checked).radio.focus();
    });
  }

  if (pick) shortcut($('reset'), 'Validation pick', pick);
  if (candidates.length === 1) shortcut($('candidate'), 'Hindsight only', candidates[0]);
  for (const select of [leverage, mode, bracket]) select.addEventListener('change', () => compare(current.id));
  $('copy').addEventListener('click', () => {
    if (!lock && current.mode === 'taker' && loadPaperSettings(current, notional)) {
      $('note').textContent = 'Paper settings loaded. Review the form below. No strategy started.';
    }
  });
  show(pick ?? high.find(row => row.mode === 'taker' && !row.tp && !row.sl));
  $('link').addEventListener('click', () => {
    $('heading').focus();
    $('heading').scrollIntoView({ block: 'start' });
  });
  $('link').hidden = false;
  document.getElementById('zec-study').hidden = false;
  return { setLock(reason) {
    if (lock === reason) return;
    lock = reason;
    updateCopy();
  } };
}
