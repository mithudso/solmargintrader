# Signals and timeframes

[All research](../../README.md)

Choose the observation horizon before interpreting a signal. [Signal experiments](../../../docs/SIGNAL-EXPERIMENTS.md) and [transfer tests](../../../docs/SIGNAL-TRANSFER.md) explain which comparisons have been tried.

## Seconds

| Question | Study | Evidence |
| --- | --- | --- |
| What follows a one-second reading? | [Jupiter 1000x](../../papers/SCALP-1S-STUDY.md) scores sixteen trend readings, slope and curvature against the next 30 seconds. | [Base tables](../../json/scalp-1s-20261127/summary.json) · [Cross-coin and order book follow-ups](../../json/scalp-1s-questions-20261128/summary.json) |
| How long does a signal last? | [Signal persistence](../../papers/SIGNAL-SHADOW.md) · [Chart shapes](../../papers/SCALP-SHAPES.md) | [Persistence](../../json/scalp-1s-shadow-20261129/summary.json) · [Shape results](../../json/scalp-1s-shapes-20261129/summary.json) |
| What happens around a large move? | [15-second Blitz](../../papers/BLITZ-15S.md) · [Big-move cycle](../../papers/BIG-MOVE-CYCLE.md) · [30-second lag](../../papers/LAG-STUDY.md) | [Blitz](../../json/blitz-15s-20261129/) · [Cycles](../../json/big-move-cycle-20261129/) · [Lag](../../json/lag-study-20261128/) |
| How do simulated entries compare? | [Paper strategy backtest](../../papers/SCALP-PAPER-BACKTEST.md) · [Short-only](../../papers/SHORT-ONLY-SCALP.md) · [Regime split](../../papers/SHORT-ONLY-REGIMES.md) | [Backtest](../../json/scalp-1s-backtest-20261129/) · [Direction](../../json/scalp-side-split-20261129/) · [Regimes](../../json/scalp-regimes-20261130/) |

The [scalp window guide](../../../docs/JUPITER-1000X-SCALP.md) describes the display. [Sniper v2](../../../docs/SNIPER-V2.md) covers the scanner and controls. The [one-second runner](../../scripts/scalp_1s_study.py) and [lag runner](../../scripts/lag_study.py) reproduce the underlying tests.

From the repository root, `python -m research.scalp_1s_study` writes the study tables, model constants and parity fixture. The follow-ups use `python -m research.scalp_1s_questions` and `python -m research.scalp_1s_coins`. The lag study covers 27 days of one-second Binance candles and the recorder’s first two hours. Its `python -m research.lag_study` subcommands are `binance`, `tick`, `1000x` and `gum`.

## Five minutes

- [Compound scorecard](../../../docs/COMPOUND-5M.md) · [Research paper](../../../docs/COMPOUND-5M-PAPER.md) · [Stronger and longer calls](../../papers/COMPOUND-FRONTIER.md)
- [SOL perpetuals](../../papers/FIVE-MINUTE-PERPS.md) · [Study questions](../../papers/five-minute-perps-suite/competency-questions.md) · [Run report](../../papers/five-minute-perps-suite/run-report.md) · [Study inventory](../../json/five-minute-perps-suite/inventory.json)
- For ZEC mean reversion and leveraged five-minute replays, see [the ZEC studies](../assets/README.md#zec).

## Reversals

- [Jupiter Classic jump reversals](../../jump_reversal/README.md) compares six signals at delayed entry and exit with liquidation and fee rules.

- [Two-bar shapes](../../papers/REVERSAL-SHAPES.md) → [second turn](../../papers/REVERSAL-SECOND-TURN.md) → [multiple timeframes](../../papers/MTF-REVERSAL.md). Each has its own manifest for [shapes](../../json/reversal-shapes-20261116/manifest.json), [second turns](../../json/second-turn-20261116/manifest.json) and [multiple timeframes](../../json/mtf-reversal-20261116/manifest.json).
- [Exit50](../../papers/EXIT50-REVERSAL.md) and [cross-coin patterns](../../papers/CROSSCOIN-REVERSAL-PATTERNS.md) cover ten-minute observations. See [Exit50 evidence](../../json/exit50-reversal-20261116/) and [cross-coin evidence](../../json/crosscoin-reversals-20261115/).

## Events and lead-lag

- [News event study](../../papers/NEWS-EVENT-STUDY.md) · [Event eligibility](../../results/news_events_20261112_eligibility.csv) · [Delayed comparison](../../results/news_events_20261112_latency5_summary.csv)
- [Nonlinear lead–lag](../../papers/NONLINEAR-LEAD-LAG-CHILDREN.md) · [Run report](../../papers/nonlinear-lead-lag-children/run-report.md) · [Claims](../../json/nonlinear-lead-lag-children/claim-index.json)
- [Macro-to-micro signals](../../papers/ULTRA-SHORT-MACRO-MICRO.md) · [Short-horizon leverage](../../papers/docs/short-horizon-leverage-concept-family.md) · [Signal providers](../../papers/docs/trading-signals-concept-family.md)
