import { causalEntryFeatures } from './workbench-store.js';
import { planPosition } from './model.js';
import { PaperBroker, PAPER_CAPITAL } from './replay.js';
import { isDirectional, signalMap, TV_PRESETS, usesStops, workbenchPresets } from './strategies.js';

export const QUOTE_MAX_AGE = 20;

// A recent mark can still predate the last fill or observation on this book.
export function freshQuote(feed, now, lastPoint = 0) {
  const mark = feed?.snapshot?.mark;
  return !feed?.issue && Number.isFinite(mark?.time) && Number.isFinite(mark?.price)
    && mark.price > 0 && mark.time >= lastPoint && mark.time >= now - QUOTE_MAX_AGE && mark.time <= now + 5 ? mark : null;
}

function hooks(feed, makeId) {
  return { onEntry: ({ time }) => {
    const entryFeatures = causalEntryFeatures(feed.history, time);
    return entryFeatures ? { id: makeId(), entryFeatures } : null;
  } };
}

function saved(account, broker) {
  const trades = broker.ledger.map(row => ({ ...row, strategy: account.strategy ?? 'manual', step: account.step }));
  const recent = [...account.recent, ...trades].slice(-5);
  return {
    account: { ...account, broker: broker.checkpoint(), recent, exits: account.exits + trades.length },
    trades,
  };
}

export function beginPaper(current, feed, { asset, settings, direction, strategy, step, now, makeId }) {
  const quote = freshQuote(feed, now, current?.lastPoint);
  if (!quote || !causalEntryFeatures(feed.history, quote.time)) throw new Error('Wait for a fresh market mark and contiguous closed one-minute candles.');
  if (current?.running || current?.broker.position) throw new Error('This paper account already has an active strategy or position.');
  const preset = strategy && workbenchPresets(asset).find(value => value.id === strategy);
  if (strategy && !preset) throw new Error('Unknown paper strategy.');
  if (!isDirectional(preset) && direction === 0) throw new Error('Choose a single direction for this entry.');
  if (preset && !isDirectional(preset) && direction !== 1) throw new Error('This strategy only supplies long signals.');
  for (const side of direction === 0 ? [1, -1] : [direction]) {
    const terms = side === 1 ? feed.snapshot.long : feed.snapshot.short;
    const position = planPosition(settings, terms, quote.price, side);
    if (position.deposit > (current?.broker.equity ?? PAPER_CAPITAL)) throw new Error('Paper account has insufficient remaining capital.');
  }
  const broker = new PaperBroker(settings, { entryDirection: direction, ...hooks(feed, makeId) });
  if (current) {
    broker.equity = current.broker.equity;
    broker.peak = current.broker.peak;
    broker.drawdown = current.broker.drawdown;
  }
  const lastDecision = preset ? Math.floor(quote.time / preset.step) * preset.step : 0;
  if (preset) {
    const decision = signalMap(feed.history, preset).get(lastDecision);
    if (!decision) throw new Error('Wait for the strategy to warm up on the latest closed candle.');
    if (usesStops(preset.kind)) broker.signal = decision;
  } else {
    broker.open(quote.time, quote.price, direction, direction === 1 ? feed.snapshot.long : feed.snapshot.short, 1);
    if (!broker.position) throw new Error(broker.note || 'Paper entry was refused.');
  }
  return saved({
    asset, strategy: preset?.id ?? null, step: preset?.step ?? step, running: Boolean(preset),
    runId: preset ? makeId() : null,
    lastPoint: quote.time, lastDecision, notice: '', recent: current?.recent ?? [], exits: current?.exits ?? 0,
  }, broker);
}

function pause(account, broker, notice = '') {
  account.running = false;
  account.notice = notice;
  broker.signal = null;
}

export function stopPaperEntries(current, runId) {
  if (!current?.running || (current.runId ?? '') !== runId) return null;
  const broker = PaperBroker.fromCheckpoint(current.broker);
  const account = { ...current };
  if (zecAutoActive(current)) account.zecAuto = 1;
  if (account.zecAuto === 1 && broker.position) {
    // Retain the opposite Channel stop strictly as an exit.
    account.running = false;
    account.notice = '';
  } else pause(account, broker);
  return saved(account, broker);
}

function observation(snapshot, point, decision, decisionKind, history) {
  const { time, price } = point;
  return {
    bar: { time, open: price, high: price, low: price, close: price },
    market: { decision, decisionKind, long: snapshot.long, short: snapshot.short, exitMinutes: history },
  };
}

export function observePaper(current, feed, now, makeId) {
  const quote = freshQuote(feed, now);
  if (!quote || !current || !current.running && !current.broker.position || quote.time <= current.lastPoint) return null;
  const account = { ...current };
  const broker = PaperBroker.fromCheckpoint(current.broker, hooks(feed, makeId));
  const preset = account.strategy && workbenchPresets(account.asset).find(value => value.id === account.strategy);
  if (account.running && !preset) pause(account, broker, 'The saved strategy is unavailable. Entries are paused.');
  const decisions = account.running ? signalMap(feed.history, preset) : null;
  for (const point of feed.snapshot.points) {
    if (point.time <= account.lastPoint) continue;
    if (point.time - account.lastPoint > 25 && account.running) {
      pause(account, broker, 'Market observations were interrupted. Strategy entries are paused.');
    }
    const boundary = preset ? Math.floor(point.time / preset.step) * preset.step : 0;
    const planned = account.running && point.time - boundary < 60 ? decisions.get(boundary) : undefined;
    const decision = boundary > account.lastDecision ? planned : undefined;
    if (account.running && boundary > account.lastDecision && planned === undefined) {
      // Expire the prior candle's strategy stops. Position brackets still apply.
      if (usesStops(preset.kind)) broker.signal = null;
      if (point.time - boundary >= 45) {
        pause(account, broker, 'The next closed signal candle is unavailable. Strategy entries are paused.');
      }
    }
    if (account.running && decision !== undefined) account.lastDecision = boundary;
    const { bar, market } = observation(feed.snapshot, point, decision, account.running ? preset.kind : 'manual', feed.history);
    broker.observe(bar, market);
    account.lastPoint = point.time;
  }
  return saved(account, broker);
}

export function closePaper(current, feed, id, now) {
  const quote = freshQuote(feed, now);
  if (!quote) throw new Error('Wait for a fresh market mark to close this position.');
  if (!current?.broker.position || current.broker.position.id !== id) throw new Error('This paper position has changed.');
  if (quote.time < current.lastPoint) throw new Error('Wait for a newer market mark.');
  const account = { ...current };
  const broker = PaperBroker.fromCheckpoint(current.broker);
  pause(account, broker);
  for (const point of feed.snapshot.points) {
    if (point.time <= account.lastPoint || point.time > quote.time || !broker.position) continue;
    const { bar, market } = observation(feed.snapshot, point, undefined, 'manual', feed.history);
    broker.observe(bar, market);
    account.lastPoint = point.time;
  }
  account.lastPoint = quote.time;
  delete account.zecAuto;
  delete account.autoHeartbeat;
  delete account.awaitingChannel;
  if (broker.position) broker.close(quote.time, { reason: 'manual', price: quote.price });
  return saved(account, broker);
}

// The background owner is limited to the two 10x ZEC Channel paper trials.
// Recognize an already-running pre-upgrade trial without changing its sizing.
// A paused legacy/manual account never opts in through this migration.
const ZEC_TRIAL = Object.freeze({
  sizing: 'notional', amount: 250, leverage: 10, tp: 0, sl: 0,
  slippageBps: 2, networkUsd: 0.01, additiveBps: 0,
});
const CHANNELS = new Map(TV_PRESETS.filter(p => p.kind === 'channel').map(p => [p.id, p]));
const MAX_AUTO_GAP = 75; // Two 30-second alarms plus scheduling and network jitter.

function matchesChannel(a) {
  return a?.asset === 'ZEC' && CHANNELS.has(a.strategy) && CHANNELS.get(a.strategy).step === a.step
    && a.broker?.settings?.leverage === 10 && [0, 1, -1].includes(a.broker.entryDirection)
    && typeof a.runId === 'string' && a.runId.length > 0
    && Number.isFinite(a.lastPoint) && Number.isFinite(a.lastDecision)
    && (a.zecAuto === undefined || a.zecAuto === 1);
}

export function zecAutoActive(a) {
  return matchesChannel(a) && (a.running === true ||
    (a.zecAuto === 1 && a.running === false && Boolean(a.broker.position)));
}

function gumMark(feed, now) {
  const q = freshQuote(feed, now);
  if (!q || !Number.isFinite(now) || ![feed.snapshot.long, feed.snapshot.short].every(t =>
    t?.venue === 'GUM' && Number.isFinite(t.carryBps) && Number.isFinite(t.max) && t.max >= 10 &&
    Number.isFinite(t.baseBps) && t.baseBps > 0 && Number.isFinite(t.maintenanceBps) && t.maintenanceBps > 0 &&
    Number.isFinite(t.liquidationBps) && t.liquidationBps > 0)) return null;
  return q;
}

// The last 21 complete periods include the original channel warm-up bar.
// Exclude future rows and require the native minutes since the boundary too.
function channelAt(feed, preset, time) {
  if (!preset || feed.historyIssue || !Array.isArray(feed.history)) return null;
  const boundary = Math.floor(time / preset.step) * preset.step;
  const start = boundary - 21 * preset.step;
  const cutoff = Math.floor(time / 60) * 60;
  const rows = feed.history.filter(row => row.time >= start && row.time < cutoff);
  if (rows.length !== (cutoff - start) / 60 || rows.some((row, i) =>
    row.time !== start + i * 60 || row.partial || row.closed === false || (i > 0 && row.gapBefore))) return null;
  const decision = signalMap(rows, preset).get(boundary);
  if (!decision || !Number.isFinite(decision.lower) || !(decision.upper > decision.lower) ||
      !Number.isFinite(decision.upper) || decision.lower <= 0) return null;
  return { boundary, decision };
}

export function zecAutoPreview(feed, strategy, now) {
  const q = gumMark(feed, now);
  return q && channelAt(feed, CHANNELS.get(strategy), q.time)?.decision;
}

export function beginPanelPaper(current, feed, options) {
  const { asset, settings, strategy, now } = options;
  const background = asset === 'ZEC' && CHANNELS.has(strategy) && settings.leverage === 10;
  if (background && !zecAutoPreview(feed, strategy, now))
    throw new Error('Wait for a fresh ZEC mark and 21 complete Channel candles.');
  const result = beginPaper(current, feed, options);
  if (background) {
    if (!matchesChannel(result.account)) throw new Error('Invalid ZEC paper trial identity.');
    result.account.zecAuto = 1;
  }
  return result;
}

export function startZecAuto(current, feed, { strategy = 'zec-channel-10m', now, makeId }) {
  if (!CHANNELS.has(strategy) || (current && current.asset !== 'ZEC')) throw new Error('Choose a ZEC Channel trial.');
  return beginPanelPaper(current, feed, {
    asset: 'ZEC', settings: ZEC_TRIAL, strategy, direction: 0, now, makeId,
  });
}

export function resumeZecAuto(current, feed, { runId, now, makeId }) {
  if (!matchesChannel(current) || current.zecAuto !== 1 || current.running !== false || current.runId !== runId)
    throw new Error('The paused ZEC trial has changed.');
  const quote = gumMark(feed, now);
  if (!quote || quote.time < current.lastPoint || !channelAt(feed, CHANNELS.get(current.strategy), quote.time) ||
      !causalEntryFeatures(feed.history, quote.time)) throw new Error('Wait for a fresh ZEC mark and contiguous candles.');
  // Settle only observable exits before resuming a held position. Never replace
  // an existing paper stake, reset equity, or reverse on the resume click.
  const update = current.broker.position && observePanelPaper(current, feed, now, makeId);
  const account = { ...(update?.account ?? current), running: true, runId: makeId(),
    lastPoint: quote.time, notice: '', autoHeartbeat: null, awaitingChannel: false };
  if (!matchesChannel(account) || account.runId === runId) throw new Error('Invalid ZEC resume identity.');
  const broker = PaperBroker.fromCheckpoint(account.broker);
  if (!broker.position) {
    const selected = channelAt(feed, CHANNELS.get(account.strategy), quote.time);
    account.lastDecision = selected.boundary;
    broker.signal = selected.decision;
    broker.lastBreakout = 0;
  }
  account.broker = broker.checkpoint();
  return { account, trades: update?.trades ?? [] };
}

export function observePanelPaper(current, feed, now, makeId) {
  if (!zecAutoActive(current)) {
    if (current?.zecAuto === 1 && (current.running || current.broker?.position))
      throw new Error('The ZEC paper profile is inconsistent.');
    return observePaper(current, feed, now, makeId);
  }
  const quote = gumMark(feed, now);
  if (!quote || quote.time <= current.lastPoint) return null;
  const account = { ...current, zecAuto: 1 };
  const broker = PaperBroker.fromCheckpoint(current.broker, hooks(feed, makeId));
  const preset = CHANNELS.get(account.strategy);
  const boundary = Math.floor(quote.time / account.step) * account.step;
  if (boundary < account.lastDecision) throw new Error('ZEC paper decision clock moved backwards.');
  const channel = channelAt(feed, preset, quote.time);
  const gap = quote.time - account.lastPoint > MAX_AUTO_GAP;
  const ready = channel && causalEntryFeatures(feed.history, quote.time);
  const recovering = gap || Boolean(account.awaitingChannel);
  const roll = boundary > account.lastDecision;
  // GUM returns a single sampled mark. Never synthesize fills from past
  // candle highs/lows or carry a stop across an unobserved boundary.
  let decision;
  if (!ready) {
    // Keep already-consumed stops spent for the rest of this boundary.
    // A current mark can still retire a stop, even while entries are blocked.
    if (roll) broker.signal = null;
    account.awaitingChannel = true;
    account.notice = 'Waiting for complete ZEC candles. Entries are suspended. Price exits still use fresh marks.';
  } else {
    if (roll || !broker.signal) decision = channel.decision;
    account.lastDecision = boundary;
    account.awaitingChannel = false;
    account.notice = recovering ? 'ZEC mark restored. This sample can only close a position.' : '';
  }
  const { bar, market } = observation(feed.snapshot, quote, decision, 'channel', feed.history ?? []);
  broker.observe(bar, { ...market, allowEntry: Boolean(ready && account.running && !recovering) });
  account.lastPoint = quote.time;
  if (!account.running && !broker.position) broker.signal = null;
  return saved(account, broker);
}

export function managePaper(current, id, rule) {
  if (!current?.broker.position || current.broker.position.id !== id) throw new Error('This paper position has changed.');
  const broker = PaperBroker.fromCheckpoint(current.broker);
  broker.managePosition(id, rule);
  return saved(current, broker);
}
