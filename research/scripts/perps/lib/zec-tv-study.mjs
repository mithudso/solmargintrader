/** Offline comparison. All times are UTC seconds. Results are % of starting account equity. */
import { createHash } from 'node:crypto';
import { barrier, carryCost, liquidationPrice, planPosition } from '../../../../extension/src/perps/model.js';
import { PAPER_CAPITAL, PaperBroker } from '../../../../extension/src/perps/replay.js';
import { consumeStops, signalMap, TV_PRESETS } from '../../../../extension/src/perps/strategies.js';
import { prepareGumWindows, validateCapture } from './zec-gum-replay.mjs';

const day = 86400;
const round = x => Number(x.toFixed(6));
const exposure = 250;
const leverages = [10, 15, 20, 25, 50];
const exits = [[0, 0], [0.5, 0.1], [0.5, 0.3], [1.5, 0.8]];
const modes = ['taker', 'maker', 'stress'];

export function settingsFor({ leverage, tp, sl, mode }) {
  return { sizing: 'notional', amount: exposure, leverage, tp, sl,
    networkUsd: 0.01, slippageBps: mode === 'stress' ? 5 : 2, additiveBps: 0 };
}

// A trigger requests a limit for the FOLLOWING minute only. Never award a
// maker fee for a stop-market fill. All closes, including reversals, take.
export class RetestBroker extends PaperBroker {
  pending = null;
  missed = 0;

  open(time, price, direction) {
    this.pending = { time, direction, price };
  }

  observe(bar, event) {
    const order = this.pending;
    this.pending = null;
    if (order) {
      const { direction: side, price } = order;
      // Demand at least one tick of penetration, reject marketable gaps,
      // and expire the order if a new signal candle has closed.
      const limit = (side === 1 ? Math.floor : Math.ceil)(price * (1 - side * 0.0002) * 100) / 100;
      const extreme = side === 1 ? bar.low : bar.high;
      if (bar.time === order.time + 60 && event.decision === undefined
          && side * (bar.open - limit) > 0 && side * (limit - extreme) >= 0.01 - 1e-9) {
        const market = side === 1 ? event.long : event.short;
        const entry = planPosition({ ...this.settings, slippageBps: 0 },
          { ...market, baseBps: market.makerBps }, limit, side);
        // Retain maker entry cost, reserve the full taker fee for liquidation.
        const held = { ...entry, market, feeBps: market.baseBps, slippageBps: this.settings.slippageBps,
          carry: 0, time: bar.time, openedAt: bar.time };
        held.liquidation = liquidationPrice(held, 0);
        if (held.deposit > this.equity || side * (limit - held.liquidation) <= 0) {
          this.refused++;
          return;
        }
        this.position = held;
        // The favorable wick may predate a passive fill. Only the close
        // proves recovery after the limit. Count the entire adverse wick.
        const fill = { open: limit, low: side === 1 ? bar.low : Math.min(limit, bar.close),
          high: side === -1 ? bar.high : Math.max(limit, bar.close) };
        const exit = barrier(held, fill, 0);
        if (exit) this.close(bar.time, exit);
        this.mark(bar.close);
        return;
      }
      this.missed++;
    }
    super.observe(bar, event);
  }
}

// Timing sensitivity for the two unbracketed Channel examples only. Move the
// entire reversal to the next tradable open. No exposure changes on the wick.
class DelayedChannelBroker extends PaperBroker {
  pending = null;
  levels = null;

  observe(bar, event) {
    const order = this.pending;
    this.pending = null;
    super.observe(bar, { ...event, decisionKind: 'sma', decision: order ?? undefined });
    if (event.decision !== undefined) this.levels = event.decision;
    if (!this.levels) return;
    const triggered = consumeStops(bar, this.levels, this.position?.direction ?? 0);
    this.pending = triggered.entry;
    this.levels = triggered.remaining;
  }
}

function accrue(held, market, time, price) {
  held.carry += carryCost({ ...held, market: held.direction === 1 ? market.long : market.short },
    held.time, time, price);
  held.time = time;
}

export function runWindow(window, preset, decisions, config) {
  const Broker = config.delayed ? DelayedChannelBroker : config.mode === 'maker' ? RetestBroker : PaperBroker;
  const broker = new Broker(settingsFor(config));
  const event = { decisionKind: preset.kind };
  for (const { bar, market } of window.bars) {
    const decision = decisions.get(bar.time);
    if (bar.trades === 0) {
      // Empty minutes supply a clock and carry, never a tradable price.
      if (broker.pending && !config.delayed) {
        broker.pending = null;
        broker.missed++;
      }
      if (broker.position) accrue(broker.position, market, bar.time, bar.open);
      if (decision !== undefined) {
        if (config.delayed) broker.levels = decision;
        else broker.signal = decision;
        broker.lastBreakout = 0;
      }
      continue;
    }
    const levels = config.delayed ? broker.levels : broker.signal;
    if (!broker.position && !broker.pending && decision === undefined
        && (preset.kind === 'sma' || !levels)) continue;
    event.decision = decision;
    event.long = market.long;
    event.short = market.short;
    broker.observe(bar, event);
  }
  if (broker.position) {
    const last = window.bars.at(-1).bar;
    if (!last.trades) throw new Error('No tradable closing print for terminal exit.');
    accrue(broker.position, window.closingMarket, window.to, last.close);
    const mark = { open: last.close, high: last.close, low: last.close };
    broker.close(window.to, barrier(broker.position, mark, broker.position.carry) ?? { reason: 'end', price: last.close });
  }
  const ledger = broker.ledger;
  const bestTwo = ledger.map(t => t.pnl).filter(p => p > 0).sort((a, b) => b - a).slice(0, 2);
  const net = broker.equity - PAPER_CAPITAL;
  const total = value => round(ledger.reduce((sum, t) => sum + value(t), 0));
  return {
    net: round(100 * net / PAPER_CAPITAL), dd: round(100 * broker.drawdown),
    trim: round(100 * bestTwo.reduce((sum, win) => sum - win, net) / PAPER_CAPITAL),
    trades: ledger.length, wins: ledger.filter(t => t.pnl > 0).length,
    liqs: ledger.filter(t => t.reason === 'liquidation').length,
    feesUsd: total(t => t.openCost + t.closeCost), fundingUsd: total(t => t.carry),
    missed: (broker.missed ?? 0) + Number(Boolean(broker.pending)), refused: broker.refused,
  };
}

export function clears(result) {
  return result.trades >= 10 && result.liqs === 0 && result.refused === 0 && result.net > 0 && result.trim > 0;
}

export function selectValidation(rows) {
  return rows.map((row, i) => ({ ...row, i }))
    .filter(r => r.mode === 'taker' && clears(r.validation))
    .sort((a, b) => b.validation.net - a.validation.net || a.leverage - b.leverage
      || a.validation.dd - b.validation.dd || a.i - b.i)[0]?.i ?? null;
}

export function compare(source) {
  validateCapture(source);
  const { start, end, minutes, funding, terms } = source;
  if (start % day || end - start !== 90 * day
      || minutes.some(b => !Number.isSafeInteger(b.trades) || b.trades < 0 || (!b.trades && b.low !== b.high))
      || [terms.long, terms.short].some(side => side.max < 50
        || !(side.baseBps > 0 && side.makerBps >= 0 && side.maintenanceBps > 0 && side.liquidationBps > 0))) {
    throw new Error('Expected 90 complete UTC days with minute trade counts and ZEC fee terms.');
  }
  // Hash stable observations, excluding capture time and the unused instantaneous funding quote.
  const frozenTerms = Object.fromEntries(['long', 'short'].map(key => {
    const { carryBps, ...market } = terms[key];
    return [key, market];
  }));
  const digest = createHash('sha256').update(JSON.stringify({ minutes, funding, terms: frozenTerms })).digest('hex');
  const from = start + 10 * day;
  const split = end - 31 * day;
  const prepare = prepareGumWindows(source);
  const validation = prepare([from, split]);
  const signals = new Map(TV_PRESETS.map(p => [p.id, signalMap(minutes, p)]));
  const rows = [];
  for (const preset of TV_PRESETS) {
    for (const leverage of leverages) {
      for (const [tp, sl] of exits) {
        for (const mode of modes) {
          const config = { id: preset.id, leverage, mode, tp, sl };
          rows.push({ ...config, validation: runWindow(validation, preset, signals.get(preset.id), config) });
        }
      }
    }
  }
  const selected = selectValidation(rows);
  const test = prepare([split, end]);
  for (const row of rows) {
    const preset = TV_PRESETS.find(p => p.id === row.id);
    row.test = runWindow(test, preset, signals.get(row.id), row);
  }
  for (const row of rows) {
    const adverse = rows.find(r => r.id === row.id && r.leverage === row.leverage && r.mode === 'stress'
      && r.tp === row.tp && r.sl === row.sl);
    row.qualified = row.mode === 'taker' && [row, adverse].every(r => clears(r.validation) && clears(r.test));
  }
  // Post-selection diagnostic. Keep it out of selection and the 300-row grid.
  for (const preset of TV_PRESETS.filter(p => p.kind === 'channel')) {
    for (const row of rows.filter(r => r.id === preset.id && r.leverage === 10 && !r.tp && r.mode !== 'maker')) {
      const delayed = { ...row, delayed: true };
      row.delayed = {
        validation: runWindow(validation, preset, signals.get(row.id), delayed),
        test: runWindow(test, preset, signals.get(row.id), delayed),
      };
    }
  }
  return { start, from, split, end, capital: PAPER_CAPITAL, notional: exposure, digest, terms: frozenTerms,
    emptyMinutes: minutes.filter(b => !b.trades).length, selected, rows };
}
