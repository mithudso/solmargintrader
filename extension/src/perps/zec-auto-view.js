import { INTERVALS } from './strategies.js';
import { zecAutoPreview } from './workbench.js';

function profile({ step, broker }, usd) {
  const { sizing, amount, leverage, tp, sl } = broker.settings;
  const collateral = sizing === 'collateral';
  const sides = broker.entryDirection === 1 ? 'long only' : broker.entryDirection === -1 ? 'short only' : 'long and short';
  const size = collateral
    ? `${usd(amount)} fixed collateral · ≈${usd(amount * leverage)} notional`
    : `${usd(amount)} fixed notional · ≈${usd(amount / leverage)} collateral`;
  const brackets = tp || sl ? `TP ${tp ? tp + '%' : 'off'} · SL ${sl ? sl + '%' : 'off'}` : 'no fixed TP or SL';
  const difference = collateral || amount !== 250 ? ' · Replay used $250 notional' : '';
  return `${INTERVALS[step]} Price Channel · ${sides} · ${size} · ${broker.position?.exitPolicy ? 'custom exits' : brackets}${difference}`;
}

function timing(account, monitoring, quote, now, utc) {
  const mark = quote ? `Mark at ${utc(quote.time)}`
    : monitoring ? `Last mark at ${utc(account.lastPoint)}` : 'Waiting for a fresh mark';
  if (!monitoring) return mark;
  const heartbeat = account.autoHeartbeat;
  const age = now - heartbeat;
  const worker = !Number.isFinite(heartbeat) || age < -5 ? 'Waiting for background check'
    : age > 75 ? `Background delayed · last check ${utc(heartbeat)}`
    : `Background checked ${Math.max(0, Math.floor(age))}s ago`;
  return `${mark} · ${worker}`;
}

// The view only submits explicit intents. The store rechecks the current account
// inside the write transaction, including the run ID for pause and resume.
export function mountZecAuto(section, { render, usd, utc, start, pause, resume }) {
  const field = id => section.querySelector('#zec-auto-' + id);
  const preset = field('preset');
  const controls = [field('start'), field('pause'), field('resume'), preset];
  let runId;
  function lock() {
    for (const control of controls) control.disabled = true;
  }
  for (const [id, action] of Object.entries({ start, pause, resume })) {
    const button = field(id);
    button.addEventListener('click', () => {
      if (button.disabled || button.hidden) return;
      lock();
      action(id === 'start' ? preset.value : runId);
    });
  }
  preset.addEventListener('change', render);
  section.hidden = false;

  function update({ account, active, feed, quote, now, issue, unavailable, entryReady }) {
    const held = account?.broker.position;
    const running = active && account.running;
    const paused = account?.zecAuto === 1 && !account.running;
    const blocked = !active && (account?.running || held);
    const monitoring = running || (active && held);
    const configured = !blocked && (active || paused);
    const canStart = !account?.running && !held;
    const trial = canStart && zecAutoPreview(feed, preset.value, now);
    const resumable = paused && !blocked && quote && quote.time >= account.lastPoint
      && zecAutoPreview(feed, account.strategy, now);
    // Never reconstruct a consumed stop from candles or carry it across intervals.
    const current = monitoring && quote && account.lastDecision === Math.floor(quote.time / account.step) * account.step;
    const levels = monitoring ? current ? account.broker.signal : null : trial;
    const side = held?.direction === 1 ? 'Long' : 'Short';
    runId = account?.runId;

    const watching = levels && entryReady && !account?.awaitingChannel;
    const state = blocked ? 'Account busy' : running ? held ? `On · ${side}` : watching ? 'On · Watching' : 'On · Waiting'
      : paused ? held ? `Exit only · ${side}` : 'Paused' : unavailable ? 'Checking account' : 'Off';
    if (field('state').textContent !== state) field('state').textContent = state;
    field('profile').textContent = configured ? profile(account, usd) : '';
    field('profile').hidden = !configured;
    field('mark').textContent = usd(quote?.price);
    field('lower').textContent = usd(levels?.lower);
    field('upper').textContent = usd(levels?.upper);
    field('background').textContent = timing(account, monitoring, quote, now, utc);

    const pending = !quote ? 'Waiting for a fresh ZEC mark.'
      : !levels ? 'Waiting for complete channel candles.'
      : !entryReady && !held ? 'Waiting for continuous minute candles.' : '';
    const sides = account?.broker.entryDirection;
    const entry = sides === 1 ? 'Long at the upper level.' : sides === -1 ? 'Short at the lower level.'
      : 'Long at the upper level, short at the lower level.';
    const note = blocked ? 'Another paper strategy or position is active. Use its controls below.'
      : held ? `Opposite breakout closes the ${side.toLowerCase()}.${paused ? ' New entries are paused.' : ''}`
      : running ? entry : 'Levels preview the new trial. Start to watch for a breakout.';
    const warning = issue || (configured && (account.notice || account.broker.note)) || (!blocked && pending)
      || (paused && !blocked && !resumable && 'Waiting for fresh candles to resume the saved trial.');
    field('note').textContent = warning || note;
    section.dataset.tone = warning || paused || blocked ? 'attention' : running ? 'on' : 'off';

    field('setup').hidden = !canStart;
    preset.disabled = unavailable || !canStart;
    field('start').disabled = preset.disabled || !entryReady || !trial;
    field('pause').hidden = !running;
    field('pause').disabled = unavailable || !running || !runId;
    field('resume').hidden = !paused || !!blocked;
    field('resume').disabled = unavailable || !resumable || !entryReady || !runId;
  }
  return { render: update, lock };
}
