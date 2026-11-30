---
id: sma_regime
name: Slow-MA Regime Filter
kind: exposure-strategy
status: measured
family: sma-gated
summary: Long above a slow moving average, flat below it. The most valuable partner in the set.
registry_key: sma_regime
runner: backtester.cli
warmup_bars: 200
evaluation: single-split-70-30
data_required: [ohlcv]
data_available: true
success_likelihood: low
success_basis: measured-oos
params:
  window: {default: 200, type: int, desc: "SMA window in bars"}
presets:
  short: {window: 168}
  medium: {window: 100}
  long: {window: 200}
---
# Slow-MA Regime Filter

## What it is
Fully long above a slow moving average, flat below it.

## What it looks for
A one-line answer to "is this a bull or a bear regime".

## Equation
```
target_t = 1 if c_t > SMA(n)_t else 0
```

## Implementation
`backtester/core/strategies/signals.py::Sma200Regime`.

## Parameters
- **window** — 168 hourly (one week), 100 or 200 daily. Longer means later turns and
  fewer of them.

## Works when
Regimes are persistent. Its value is less in returns than in *avoiding* the worst
drawdowns.

## Fails when
Price oscillates around the average, producing repeated entries and exits at the worst
possible points. Late by construction at every regime turn.

## Backtest notes
This is the strategy every more elaborate signal should be measured against. If an
eight-parameter system cannot beat "price above its 200-day average", the extra
parameters are not earning their keep.

## Pairs with
**This is the single most valuable partner in the whole set.** Mean reversion's fatal
mode is buying dips inside a downtrend, and this is the only component here that
answers "is there a downtrend". Measured as the top short-horizon pair and the top
triple.

## Measured on SOL
Standalone medium (100): IS +34.8% -> **OOS -35.8%**, 13 OOS trades.
**As a partner it is transformative:** `all(sma_regime + zscore)` reached **OOS Sharpe
+2.572** at the short horizon, against +0.441 for `zscore` alone. `all(sma_regime +
rsi)` reached **+1.456**.

The figures below come from a **single 70/30 walk-forward split**, and
`research/RANKED_LISTS.md` documents why that split is structurally hostile: its
in-sample window ends within one bar of the highest close in the entire series
($261.99 on bar 1311 of 1875). It separated a bull market from a bear leg almost
exactly, so any long-biased rule *had* to look excellent in-sample and terrible
out-of-sample. In-sample rank did not predict out-of-sample rank — the medium-horizon
Spearman correlation was **-0.419**, actively inverted.

Read these numbers as evidence about **one regime transition**, not as a performance
estimate. Across the whole sweep, 45 of 311 rankable configurations (14%) had a
positive out-of-sample Sharpe and 28 (9%) made money. The evidence floor is 10
out-of-sample trades: fewer than that and a row is listed, never ranked.

## Likelihood of success: low

*Basis: measured-oos. There is no 'high' rating in this scheme — across 311 rankable
configurations, 14% had a positive out-of-sample Sharpe and 9% made money.*

Standalone it lost 35.8% out-of-sample, which alone would be very-low. It is rated
**low** on the strength of what it does for *others*: `all(sma_regime+zscore)` reached
OOS Sharpe **+2.572** against +0.441 for zscore alone, and `all(sma_regime+rsi)`
reached +1.456. That is a real mechanical story — it vetoes the
buy-the-dip-in-a-downtrend failure — but it is one number from one hostile split, and
the partner effect belongs to the pair rather than to this card.

### The hourly match with the vol-target rules was a defect

On 8,823 hourly bars this rule's CPCV row is median path Sharpe −2.282, median return
−19.9%, 292 trades. Those figures are this rule's own: it does no volatility sizing.
`voltarget` and `garch_voltarget` returned the identical row, and this card used to call
that "not a bug". It was one: both rules annualised volatility with 365 periods a year
on hourly bars, so their cap bound on almost every bar and they collapsed into this
trend gate (findings R1 and R2 in
[audit_realism](../../research/json/strategy_experiment/audit_realism.md)).
Both are now cadence-corrected (2026-11-30). On the longest gap-free hourly stretch
(23,178 bars, 2023-03-04 to 2025-10-25) this rule's CPCV row is median path Sharpe
+0.837, 67% of paths positive, 780 trades; the corrected vol-target rules now differ from
it (`voltarget` +0.822 at 76% and 5,239 trades). The full table is on
[voltarget](voltarget.md).

The lesson stands in a sharper form. Three "strategies" returning one identical row says
the configuration count overstates the distinct ideas in a sweep, and it is also a
reason to audit the shared code before explaining the match.

## Caveats and limitations
- Standalone it lost money out-of-sample. Its case rests almost entirely on what it
  does for *other* signals, which is a different claim and should not be blurred.
- A pair result built on the same hostile split inherits the same fragility. The
  partner effect is mechanically plausible — it vetoes the exact failure mode — but
  +2.572 is one number from one split.

## How to run
```bash
python3 -m backtester.cli --strategy sma_regime --interval 1d
```
