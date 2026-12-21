/** Window-local shadow decisions. No subscriptions, persistent state, order
 * commands or access to Auto. Use only the observations the page already has. */
import { ProfitSignals, leg, predict } from './profit-policy.js';
import { PROFIT_DATA } from './profit-data.js';
import { calendarRisk } from './sniper-calendar.js';

export class ProfitEngine {
  #stream;
  #model;
  #symbol;
  #calendar = { pending: null, paired: 0, scaled: 0, skipped: 0, total: 0, baseline: 0, exposure: 0 };
  #forecast;
  #open;
  #closedAt = -1;
  #controls = ['follow1000', 'adaptive'].map(name =>
    ({ name, trades: 0, total: 0, invalid: 0, closedAt: -1, advance: null }));
  #watch = [];
  #stats = { signals: 0, trades: 0, winners: 0, missed: 0, invalid: 0 };
  #total = 0;

  constructor(symbol, model = PROFIT_DATA) {
    this.#stream = new ProfitSignals(symbol);
    this.#symbol = symbol;
    this.#model = model;
  }

  #interrupt() {
    this.#forecast = null;
    if (this.#open) this.#stats.invalid++;
    this.#open = null;
    this.#watch.length = 0;
    this.#calendar.pending = null;
    for (const c of this.#controls) {
      if (c.advance) c.invalid++;
      c.advance = null;
      c.closedAt = -1;
    }
    this.#closedAt = -1;
  }

  reset() {
    this.#interrupt();
    this.#stream.reset();
  }

  peer(snapshot, now) {
    if (this.#stream.peer(snapshot, now) === 'reset' && this.#forecast?.cross !== 'unavailable')
      this.#forecast = null;
  }

  #settle(mark) {
    for (const c of this.#controls) {
      const result = c.advance?.(mark);
      if (result) {
        c.closedAt = mark.received;
        c.trades++;
        c.total += result.net;
        // Match Follow 1000×'s exact clock and after-cost result. A skipped
        // opportunity contributes zero on the same one-stake denominator.
        if (c.name === 'follow1000' && this.#calendar.pending != null) {
          const book = this.#calendar;
          book.paired++;
          if (!book.pending) book.skipped++;
          else if (book.pending < 1) book.scaled++;
          book.exposure += book.pending;
          book.total += book.pending * result.net;
          book.baseline += result.net;
          book.pending = null;
        }
        c.advance = null;
      }
    }
    if (this.#open) {
      const result = this.#open.advance(mark);
      if (result) {
        this.#closedAt = mark.received;
        this.#open.result = result;
        this.#stats.trades++;
        this.#total += result.net;
        this.#open = null;
      }
    }
    // A busy or rejected opportunity still has a counterfactual path. Keep a
    // large win only if the policy itself earned at least one stake there.
    this.#watch = this.#watch.filter(ref => {
      ref.result ??= ref.advance(mark);
      if (!ref.result || (ref.entry && !ref.entry.result)) return true;
      if (ref.result.net >= 100) {
        this.#stats.winners++;
        if (!ref.entry?.follow || !(ref.entry.result?.net >= 100)) this.#stats.missed++;
      }
      return false;
    });
  }

  observe(snapshot, now) {
    const row = this.#stream.observe(snapshot, now);
    if (row.state === 'reset') this.#interrupt();
    if (!row.mark) return;
    this.#settle(row.mark);
    if (!row.signal) return;
    this.#forecast = null;
    const { forecast: f, decisions } = predict(row.signal, this.#model, true);
    for (const c of this.#controls) {
      const key = decisions[c.name] ?? c.name;
      if (!c.advance && f.at > c.closedAt && key !== 'cash') {
        c.advance = leg(f.at, f.direction, key);
        if (c.name === 'follow1000') this.#calendar.pending = calendarRisk(this.#symbol, f.at)?.stake;
      }
    }
    this.#forecast = f;
    this.#stats.signals++;
    let entry;
    if (!this.#open && f.at > this.#closedAt && f.action !== 'cash') {
      entry = { follow: f.action === 'follow', advance: leg(f.at, f.direction, f.action + f.leverage) };
      this.#open = entry;
    }
    // Bound counterfactuals if a malformed stream produces rapid turns.
    if (this.#watch.length >= 512) {
      this.reset();
      return;
    }
    this.#watch.push({ advance: leg(f.at, f.direction, 'follow1000'), entry });
  }

  read(now) {
    const fresh = this.#stream.fresh(now);
    if (!fresh) this.reset();
    const stats = this.#stats;
    const forecast = fresh && this.#forecast && now >= this.#forecast.at && now - this.#forecast.at <= 7000
      ? this.#forecast : null;
    const book = this.#calendar;
    // Session attribution only. The fixed fraction is known after the closes,
    // so it cannot participate in forecasts, sizing or entry decisions.
    const avgStake = book.paired ? book.exposure / book.paired : null;
    const baseline = book.paired ? book.baseline / book.paired : null;
    return { state: forecast ? 'ready' : 'waiting', forecast,
      reason: fresh ? 'Collecting 30 seconds and a confirmed 3 bp swing' : 'Waiting for live prices',
      stats: { ...stats, open: !!this.#open, net: stats.trades ? this.#total / stats.trades : null,
        calendar: { paired: book.paired, scaled: book.scaled, skipped: book.skipped, pending: book.pending,
          net: book.paired ? book.total / book.paired : null,
          baseline, avgStake, uniform: avgStake ? avgStake * baseline : avgStake },
        comparisons: this.#controls.map(c => ({ name: c.name, trades: c.trades, open: !!c.advance,
          invalid: c.invalid, net: c.trades ? c.total / c.trades : null })),
        retained: stats.winners ? (stats.winners - stats.missed) / stats.winners : null } };
  }
}
