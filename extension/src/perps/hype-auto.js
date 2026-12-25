import { el, usd, signClass } from '../ui/ui-kit.js';
import { RULE_BY_ID } from './portfolio-signals.js';
import { HYPE_RULES, staleMark } from './portfolio-engine.js';

const initialRule = 'pullback-900-guard';
const key = trial => trial.bots[0].rule;
const money = n => usd(n, { sign: true });
const clock = time => new Date(time * 1000).toISOString().slice(0, 19).replace('T', ' ') + ' UTC';

export function hypeStatus(trial, now) {
  if (!trial) return { label: 'Off', timing: 'Start to watch for the next fresh signal.' };
  const bot = trial.bots[0];
  const monitoring = Boolean(bot.position) || (trial.running && !trial.halted);
  const age = now - (trial.lastTick || trial.started);
  const delayed = monitoring && (age > 75 || age < -5);
  const stale = monitoring && staleMark(bot, trial.lastTick, now);
  const label = trial.halted ? 'Halted' : !trial.running ? 'Paused' : delayed ? 'Delayed' : stale ? 'Waiting for mark' : 'Running';
  const notes = [];
  if (trial.halted) notes.push('5% drawdown halt. No new entries.');
  if (bot.position && (!trial.running || trial.halted)) notes.push('Exits remain active.');
  if (delayed) notes.push('Worker delayed. Prices and exits may be stale.');
  if (stale) notes.push((bot.lastPoint ? 'Stale mark from ' + clock(bot.lastPoint) + '.' : 'No market mark yet.') +
    (bot.position ? ' Open P&L and exits need a fresh quote.' : ' Entries need a fresh quote.'));
  if (bot.fundingEstimated) notes.push('Funding across a gap is estimated.');
  if (trial.lastTick) notes.push('Last check ' + clock(trial.lastTick));
  else if (monitoring) notes.push('Waiting for the first background check.');
  return { label, timing: notes.join(' '), stale };
}

// A delayed read must never undo a clicked control. Bind every write to the
// displayed rule and epoch, even if another tab has already changed that run.
export function hypeSession({ read, control, render }) {
  let selected, revision = 0, ready = false, busy = false, reading = false;
  let trials = [], unavailable = [], error = '';
  const current = () => trials.find(t => key(t) === selected);
  const draw = () => render({ selected: selected ?? initialRule, trial: current(), trials, unavailable,
    busy, locked: !ready || busy || unavailable.includes(selected), error });
  function select(rule) {
    if (!HYPE_RULES.includes(rule)) return;
    selected = rule;
    draw();
  }
  async function refresh() {
    if (busy || reading) return;
    reading = true;
    const before = revision;
    try {
      const result = await read();
      if (before !== revision) return;
      ({ trials, unavailable } = result);
      if (!selected) {
        const latest = [...trials].sort((a, b) => b.started - a.started);
        const active = latest.find(t => t.running && !t.halted || t.bots[0].position);
        selected = latest.length ? key(active ?? latest[0]) : initialRule;
      }
      ready = true;
      error = '';
    } catch {
      if (before !== revision) return;
      ready = false;
      error = 'HYPE accounts unavailable. Controls will unlock after a successful read.';
    } finally {
      reading = false;
      if (before === revision) draw();
    }
  }
  async function change(action) {
    if (!ready || busy || unavailable.includes(selected)) return;
    const rule = selected, trial = current();
    const allowed = !trial ? 'start' : trial.halted ? null : trial.running ? 'pause' : 'resume';
    if (!allowed || action !== allowed) return;
    busy = true;
    revision++;
    draw();
    try {
      const saved = await control(rule, action !== 'pause', trial?.epoch ?? null);
      if (key(saved) !== rule) throw new Error('Unexpected HYPE account');
      trials = [saved, ...trials.filter(t => key(t) !== rule)];
    } catch {
      ready = false;
      error = 'Could not confirm the change. Checking saved HYPE accounts before another action.';
    } finally {
      busy = false;
      draw();
    }
  }
  return { select, refresh, change };
}

export function mountHype({ rows, read, control, showProfile, renderLedger, live }) {
  const byId = id => document.getElementById('hype-' + id);
  const profiles = new Map(rows.filter(r => r.symbol === 'HYPE').map(r => [r.rule, r]));
  const picker = byId('rule');
  for (const [id, row] of profiles) picker.add(new Option('#' + row.rank + ' · ' + RULE_BY_ID.get(id).name, id));
  picker.value = initialRule;
  const actions = ['start', 'pause', 'resume'];
  const review = (rule, focus = false) => showProfile(profiles.get(rule), { focus, marketOnly: true });
  function select(rule) {
    session.select(rule);
    review(rule);
  }
  function render({ selected, trial, trials, unavailable, locked, busy, error }) {
    const now = Math.floor(Date.now() / 1000);
    if (picker.value !== selected) picker.value = selected;
    picker.disabled = busy;
    const profile = profiles.get(selected), bot = trial?.bots[0];
    const failed = Boolean(error) || unavailable.includes(selected);
    const { label, timing, stale } = hypeStatus(trial, now);
    const active = trials.filter(t => t.running && !t.halted).length;
    byId('count').textContent = error ? 'Status unavailable' : active + ' running · ' + trials.length + ' saved';
    byId('status').textContent = failed ? 'Unavailable' : busy ? 'Saving…' : label;
    byId('status').className = failed || stale || label === 'Halted' || label === 'Delayed' ? 'warn' : label === 'Running' ? 'pos' : '';
    byId('timing').textContent = failed ? '' : timing;
    byId('error').hidden = !error && !unavailable.length;
    byId('error').textContent = error || (unavailable.length ? 'Unavailable accounts preserved. ' +
      unavailable.map(id => RULE_BY_ID.get(id).name).join(', ') : '');
    byId('criteria').textContent = RULE_BY_ID.get(selected).description;
    byId('evidence').textContent = 'Historical net · Validation ' + money(profile.validation.net) +
      ' · Later ' + money(profile.test.net) + ' · Stress ' + money(profile.stress.net);
    const p = bot?.position;
    byId('signal').hidden = !bot || failed;
    byId('signal').textContent = !bot ? '' : bot.status + ' · ' + bot.signal + ' · Equity ' + usd(trial.auto.marked) +
      (p ? ' · Entry ' + usd(p.entry) + ' · Target ' + usd(p.take) + ' · Stop ' + usd(p.stop) +
        ' · Est. liquidation ' + usd(p.liquidation) : '');
    const action = !trial ? 'start' : trial.halted ? null : trial.running ? 'pause' : 'resume';
    for (const name of actions) {
      const button = byId(name);
      button.hidden = action !== name;
      button.disabled = locked || button.hidden;
    }
    byId('review').disabled = busy;
    byId('list').hidden = Boolean(error) || !trials.length;
    byId('export').disabled = busy || Boolean(error) || !trials.length;
    byId('export').onclick = () => {
      const data = { mode: 'paper', symbol: 'HYPE', trials, unavailable };
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
      el('a', { href: url, download: 'hype-auto-' + now + '.json' }).click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    };
    const focus = document.activeElement?.dataset.hype;
    const cell = (text, css) => el('td', { text, class: css });
    renderLedger(byId('trials'), trials.map(t => {
      const b = t.bots[0], status = hypeStatus(t, now), held = b.position;
      const choose = el('button', { class: 'link', text: RULE_BY_ID.get(b.rule).name,
        dataset: { hype: b.rule }, 'aria-pressed': String(b.rule === selected), disabled: busy,
        onclick: () => select(b.rule) });
      const launch = live.rowButton(b);
      if (launch) launch.dataset.hype = 'live/' + b.rule;
      return el('tr', { dataset: { selected: String(b.rule === selected) } },
        el('td', {}, choose, launch), cell(status.label), cell(!held ? 'Flat' : held.direction > 0 ? 'Long' : 'Short'),
        cell(usd(b.mark) + (status.stale ? ' · stale' : ''), status.stale ? 'warn' : ''),
        cell(held ? money(b.unrealized) : '—', signClass(b.unrealized)),
        cell(money(b.pnl), signClass(b.pnl)), cell(b.wins + ' / ' + b.trades), cell(usd(b.dd)),
        cell(usd(b.fees) + ' / ' + usd(b.carry)));
    }));
    if (focus) Array.from(byId('trials').querySelectorAll('button')).find(b => b.dataset.hype === focus)?.focus({ preventScroll: true });
  }
  const session = hypeSession({ read, control, render });
  picker.onchange = () => select(picker.value);
  byId('review').onclick = () => review(picker.value, true);
  for (const name of actions) byId(name).onclick = () => {
    if (byId(name).disabled || byId(name).hidden) return;
    void session.change(name);
  };
  const show = () => review(picker.value);
  window.addEventListener('hashchange', () => { if (location.hash === '#hype') show(); });
  return { ...session, show };
}
