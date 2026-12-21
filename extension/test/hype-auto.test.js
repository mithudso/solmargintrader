import test from 'node:test';
import assert from 'node:assert/strict';
import { hypeSession, hypeStatus } from '../src/perps/hype-auto.js';
import { createPortfolio, setPortfolioRunning, HYPE_RULES } from '../src/perps/portfolio-engine.js';

const now = 1800000000;
const ema = 'pullback-900-guard', atr = 'volty-900-flip';
const empty = () => ({ trials: [], unavailable: [] });
function fixture(read, control) {
  const frames = [];
  const session = hypeSession({ read, control, render: snapshot => frames.push(snapshot) });
  return { ...session, current: () => frames.at(-1) };
}

test('HYPE loads off and switching a strategy never creates an account', async () => {
  let writes = 0;
  const ui = fixture(empty, () => { writes++; });
  await ui.change('start');
  await ui.refresh();
  assert.equal(ui.current().selected, ema);
  assert.equal(ui.current().locked, false);
  assert.equal(HYPE_RULES.length, 32);
  for (const rule of HYPE_RULES) {
    ui.select(rule);
    assert.equal(ui.current().selected, rule);
    assert.equal(ui.current().trial, undefined);
  }
  await ui.change('resume');
  ui.select('bogus');
  assert.equal(ui.current().selected, HYPE_RULES.at(-1));
  assert.equal(writes, 0);
});

test('duplicate clicks and stale reads cannot erase or redirect an in-flight HYPE start', async () => {
  let finishRead, finishStart;
  const calls = [];
  let first = true;
  const ui = fixture(() => {
    if (first) { first = false; return empty(); }
    return new Promise(done => { finishRead = done; });
  }, (...args) => {
    calls.push(args);
    return new Promise(done => { finishStart = done; });
  });
  await ui.refresh();
  const stale = ui.refresh();
  const start = ui.change('start');
  await ui.change('start');
  assert.equal(ui.current().locked, true);
  ui.select(atr);
  finishStart(createPortfolio(now, ema));
  await start;
  finishRead(empty());
  await stale;
  assert.deepEqual(calls, [[ema, true, null]]);
  assert.equal(ui.current().selected, atr);
  assert.equal(ui.current().trial, undefined);
  ui.select(ema);
  assert.equal(ui.current().trial.running, true);
});

test('HYPE restores a running bot first and binds pause and resume to its own epoch', async () => {
  let saved = createPortfolio(now, atr);
  const other = setPortfolioRunning(createPortfolio(now + 1, ema), false, now + 1, ema);
  const calls = [];
  const ui = fixture(() => ({ trials: [other, saved], unavailable: [] }), (rule, running, epoch) => {
    calls.push([rule, running, epoch]);
    saved = setPortfolioRunning(saved, running, now + 2, rule);
    return saved;
  });
  await ui.refresh();
  assert.equal(ui.current().selected, atr);
  await ui.change('start');
  await ui.change('pause');
  await ui.change('pause');
  await ui.change('resume');
  assert.deepEqual(calls, [[atr, false, 1], [atr, true, 2]]);
  ui.select(ema);
  assert.equal(ui.current().trial, other);
});

test('unreadable and halted HYPE accounts cannot be silently replaced or resumed', async () => {
  const halted = { ...createPortfolio(now, atr), halted: true };
  let attempts = 0;
  const ui = fixture(() => ({ trials: [halted], unavailable: [ema] }), () => { attempts++; });
  await ui.refresh();
  for (const id of [ema, atr]) {
    ui.select(id);
    for (const action of ['start', 'pause', 'resume']) await ui.change(action);
  }
  assert.equal(attempts, 0);
  assert.equal(hypeStatus(halted, now).label, 'Halted');
});

test('failed HYPE write locks controls until a successful read and cannot retry as start', async () => {
  const saved = createPortfolio(now, ema);
  let calls = 0;
  const ui = fixture(() => ({ trials: calls ? [saved] : [], unavailable: [] }), () => {
    calls++;
    throw new Error('another tab');
  });
  await ui.refresh();
  await ui.change('start');
  assert.equal(ui.current().locked, true);
  await ui.change('start');
  await ui.refresh();
  assert.equal(ui.current().trial, saved);
  await ui.change('start');
  assert.equal(calls, 1);
});

test('paused HYPE exits stay visible, including stale marks and estimated carry', () => {
  const run = createPortfolio(now, ema);
  assert.equal(hypeStatus(null, now).label, 'Off');
  assert.equal(hypeStatus(run, now).label, 'Running');
  assert.equal(hypeStatus(run, now + 76).label, 'Delayed');
  const paused = setPortfolioRunning(run, false, now, ema);
  assert.doesNotMatch(hypeStatus(paused, now + 76).timing, /stale/);
  paused.bots[0].position = {};
  paused.bots[0].fundingEstimated = true;
  const status = hypeStatus(paused, now + 76);
  assert.equal(status.label, 'Paused');
  assert.match(status.timing, /Exits remain active/);
  assert.match(status.timing, /stale/);
  assert.match(status.timing, /estimated/);
});
