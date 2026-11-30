---
id: voltarget
name: Volatility-Targeted Trend
kind: exposure-strategy
status: measured
family: sma-gated
summary: Trend entry sized inversely to realised volatility. Continuous exposure, not binary.
registry_key: voltarget
runner: backtester.cli
warmup_bars: 101
evaluation: single-split-70-30
data_required: [ohlcv]
data_available: true
success_likelihood: low
success_basis: measured-oos
params:
  trend_window: {default: 100, type: int, desc: "SMA window for the trend gate"}
  vol_window: {default: 20, type: int, desc: "window for realised volatility"}
  target_vol: {default: 0.6, type: float, desc: "annualised volatility target, decimal"}
presets:
  short: {trend_window: 168, vol_window: 24, target_vol: 0.8}
  medium: {trend_window: 100, vol_window: 20, target_vol: 0.6}
  long: {trend_window: 200, vol_window: 60, target_vol: 0.6}
---
# Volatility-Targeted Trend

## What it is
A trend entry, sized inversely to realised volatility. The only card here whose
exposure is **continuous** rather than 0/1.

## What it looks for
Constant *risk* rather than constant *notional*.

## Equation
```
sigma_t  = stdev(log returns over n bars) * sqrt(periods_per_year)
target_t = min(1, target_vol / sigma_t)   if c_t > SMA(trend)_t   else 0
```

## Implementation
`backtester/core/strategies/signals.py::VolTargetTrend`.

## Parameters
- **target_vol** — 0.6 means a 60% annualised volatility target, which is modest for
  SOL and therefore usually binds.
- **vol_window** — sets the lag with which the sizing reacts.

## Works when
Volatility is persistent, which it is in crypto — volatility clusters. This changes the
*shape* of the equity curve rather than the direction of the bet.

## Fails when
Volatility spikes and price rises together, so it de-risks into strength. It also
reacts with a lag equal to the vol window.

## Backtest notes
**This should be tested as a wrapper around other signals, not as a standalone
strategy — and that is exactly what was not done here.** It is the only candidate in
the set that is orthogonal to direction *by construction* rather than by assumption, so
the untested wrapper configuration is the most obvious gap in the whole sweep.

Note the degeneracy: when `sigma < target_vol` the cap binds at 1.0 and this becomes
the plain regime filter. At the short horizon its numbers were near-identical to
`sma_regime_168` for precisely that reason.

## Pairs with
Everything, multiplicatively — that is the whole idea, and it is untested.

## Measured on SOL
Medium: IS +15.7% -> **OOS -31.1%** on 73 OOS trades. Short: OOS -0.519, numerically
near-identical to `sma_regime_168`.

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

OOS -31.1% standalone, and it degenerates into `sma_regime` whenever the vol cap
binds. The old hourly runs showed that on nearly every bar, but that was a defect
(below), not a property of the rule. The rating is **low** rather than very-low only because
it was measured in the one configuration that wastes it: this belongs as a *wrapper*
around another signal, which is the most obvious untested gap in the sweep.

### The old hourly figures measured a defect

The hourly CPCV run on 8,823 bars gave `voltarget`, `garch_voltarget` and `sma_regime`
identical rows: median path Sharpe −2.282, median return −19.9%, 292 trades. This card
used to call that identity "not a bug". It was one. The rule annualised volatility with
365 periods a year on every interval, so on hourly bars `sigma` read about √24 too low,
the cap `min(1, target/sigma)` bound on almost every bar, and the rule became the plain
trend gate it shares with `sma_regime` (findings R1 and R2 in
[audit_realism](../../research/json/strategy_experiment/audit_realism.md)).

`VolTargetTrend` now infers periods per year from the bar spacing and refuses an
irregular cadence (`backtester/core/strategies/signals.py`). The −2.282 / −19.9% / 292
row describes the old code; treat it as archived. With corrected sizing the paired
experiment's hourly holdout (the last 1,323 of 4,410 contiguous bars) moved from
−11.50% to −12.24% net and from Sharpe −2.172 to −2.436
([REPORT](../../research/json/strategy_experiment/REPORT.md)).

**Rerun with the fix (2026-11-30).** The published 8,823-bar window has two 6-hour gaps,
and a volatility target now refuses an irregular cadence, so the rerun uses the longest
gap-free hourly stretch in the cache: 23,178 SOL bars, 2023-03-04 to 2025-10-25, at the
short-horizon presets, CPCV with 8 blocks and k=2
(`research/scripts/voltarget_cadence_cpcv.py`; output in
`research/results/voltarget_cadence_cpcv_1h.csv`). Forcing the old 365-period
annualisation reproduces the defect on this stretch too: all three rules return one row.
With the fix:

| Rule | Median path Sharpe | Q1 | Paths positive | Median return | Trades |
| --- | --- | --- | --- | --- | --- |
| `sma_regime` (and both rules with the old annualisation) | +0.837 | −0.111 | 67% | +25.9% | 780 |
| `voltarget` | +0.822 | +0.006 | 76% | +22.6% | 5,239 |
| `garch_voltarget` | +0.790 | −0.077 | 71% | +21.0% | 5,371 |

Read it narrowly. The stretch is SOL's 2023–2025 rise, so any long-only trend gate looks
good on it, and it cannot be compared with the −2.282 row from a different year. Sizing
by volatility cut the median return a little and lifted the worst-quartile Sharpe and the
share of positive paths, at about 6.7 times the trades, because every resize is a fill that
pays costs. That is the job the rule is meant to do, measured in-sample on one stretch of
one asset; the rating does not use an hourly number.

## Caveats and limitations
- Measured in the one configuration that wastes it. Read the numbers as "vol-targeted
  trend-following on SOL", not as a verdict on vol targeting.
- The degeneracy into `sma_regime` when the cap binds means the standalone result is
  partly a duplicate of another card.
- The −2.282 hourly CPCV row predates the cadence fix and measured the annualisation
  defect, not this rule. The corrected rerun above is one gap-free stretch, in-sample.
- The rule refuses a history with a gap or an irregular bar spacing (it raises rather than
  guess a cadence), so it cannot run on the published gapped hourly window.

## How to run
```bash
python3 -m backtester.cli --strategy voltarget --interval 1d
```
