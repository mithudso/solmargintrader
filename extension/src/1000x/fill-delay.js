/**
 * How long a real press takes to fill (the owner, 2026-11-29: "Can we run tests to validate my 5s delay claim? It may be
 * shorter or longer depending on latency, or system load").
 *
 * A 1000x position fills at the oracle price of the moment its transaction lands: on 1,072 public positions the fill
 * price was the oracle tick published in the same second as the block (research/papers/BLITZ-15S.md). So the delay that
 * matters is from the press to the landing. For each live or hand press the window measures two figures:
 * - block: Jupiter's open time for the position (its block time, whole seconds, counted at the middle of the second)
 *   less the press, so within half a second;
 * - first: the first oracle tick at or after the press whose price is the position's fill price. The fill cannot have
 *   come earlier, so this is a lower bound, exact when the price was moving.
 * The median of the block figure is what Paper's open delay should be to play the presses as they really fill.
 *
 * Pure: no clock, storage or DOM.
 */

export const TAPE_MS = 180_000;
export const FILLS_KEPT = 50;

/** Recent oracle ticks, by publish time, to find when a fill price was first published. */
export class TickTape {
  #ticks = [];

  push(ms, price) {
    if (!Number.isFinite(ms) || !(price > 0)) return;
    const last = this.#ticks.at(-1);
    if (last && ms <= last.ms) return;
    this.#ticks.push({ ms, price });
    const cut = ms - TAPE_MS;
    let drop = 0;
    while (drop < this.#ticks.length && this.#ticks[drop].ms < cut) drop++;
    if (drop) this.#ticks.splice(0, drop);
  }

  /** The publish time of the first tick at or after `fromMs` priced at `price` to 8 decimals, as the wire carries it. */
  firstAt(price, fromMs) {
    const want = Math.round(price * 1e8);
    for (const tick of this.#ticks) if (tick.ms >= fromMs && Math.round(tick.price * 1e8) === want) return tick.ms;
    return null;
  }

  get size() { return this.#ticks.length; }
}

/** One press measured: seconds from the press to the block, and to the first tick at the fill price (null if unseen). */
export function measureFill({ pressedMs, openedMs, entry, tape }) {
  if (!Number.isFinite(pressedMs) || !Number.isFinite(openedMs)) return null;
  const first = entry > 0 && tape ? tape.firstAt(entry, pressedMs) : null;
  // Block times are whole seconds, rounded down: the landing is counted at the middle of its second.
  return { pressedMs, blockS: Math.round((openedMs + 500 - pressedMs) / 100) / 10, firstS: first === null ? null : Math.round((first - pressedMs) / 100) / 10 };
}

const median = xs => { const s = [...xs].sort((a, b) => a - b), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const tenth = x => Math.round(x * 10) / 10;

/** The presses kept, newest last, at most FILLS_KEPT, each a sane measurement. */
export function cleanFills(list) {
  if (!Array.isArray(list)) return [];
  return list.filter(f => f && Number.isFinite(f.pressedMs) && Number.isFinite(f.blockS) && f.blockS > -2 && f.blockS < 120
    && (f.firstS === null || Number.isFinite(f.firstS))).slice(-FILLS_KEPT);
}

/**
 * The new row a press on the page opened: the one listed row on this coin, of the press's side, that was not listed at
 * the press and is not already tracked. More than one, or none, matches nothing.
 */
export function newRowFor(listed, press, coin, keyOf, taken = () => false) {
  const rows = (listed ?? []).filter(row => row.coin === coin && row.side === press.side && !press.beforeKeys.has(keyOf(row)) && !taken(keyOf(row)));
  return rows.length === 1 ? rows[0] : null;
}

/** Median and range of the presses measured; the paper open delay they imply (whole seconds, at least 0). */
export function fillSummary(list) {
  const fills = cleanFills(list);
  if (!fills.length) return null;
  const block = fills.map(f => f.blockS), first = fills.map(f => f.firstS).filter(Number.isFinite);
  return { n: fills.length, medianBlockS: tenth(median(block)), minBlockS: tenth(Math.min(...block)), maxBlockS: tenth(Math.max(...block)),
    medianFirstS: first.length ? tenth(median(first)) : null, openDelayS: Math.max(0, Math.round(median(block))) };
}
