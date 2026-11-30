# Short only in down markets, long only in up markets, on the 1000x scalp

Version: 1.0.0
Delta: new paper.
Date: 2026-11-30

## Question

The owner, 2026-11-30: "Can you backtest short only during down markets as measured by the 1hr and 1 day slopes?
Making sure to only include the slope to the point of the test start." Then: "Inversely test long only during up
markets." And: "Also test it on the recorder's oracle data."

Before this, short-only had not been found to win in down markets on the scalp. The short-only win in
[results/zec_gum_25x_5m_directions.md](results/zec_gum_25x_5m_directions.md) was a five-minute strategy, made while ZEC
fell 25.8%. Every scalp recording in [SHORT-ONLY-SCALP.md](SHORT-ONLY-SCALP.md) rose, so a down market on the scalp had
not been tested until now.

## Answer

No. The 1 h and 1 d slopes do not pick the side on the scalp.

- **Binance, 28 days.** Short-only did a little worse in down markets than in up ones. Gating it to down markets
  changed nothing measurable, and every one of the 77 strategies lost in every market.
- **Recorder oracle.** Its two days had no down market to test. In the rising hours, longs gated to up markets did
  better. That is the same pattern as before: the side that matches the session's drift wins.

## Method

**The market at a trade.** At the second a trade is called, two slopes are read:

- the 1 h slope, an OLS slope of log price over the 3,600 seconds ending at that second;
- the 1 d slope, the same over the 86,400 seconds ending there.

Nothing after the call enters either slope. The fit is centred on the first price, so no later price affects even
the last bit of an earlier slope, and a test checks this. The market is a **down market** when both slopes are below
zero, an **up market** when both are above zero, and **mixed** otherwise. A slope whose window is not yet full is
unknown.

**The strategies.** The 77 strategies are the six paper bots (A to F) plus every 13th strategy of the 936-strategy
grid. Each runs through the window's own `AutoTrader`, with Jupiter's 1000x payout and the default paper timing
(open 5 s, hold 15 s, close 5 to 10 s). Each strategy is run as four accounts:

- short-only;
- long-only;
- short-only that may enter only in a down market;
- long-only that may enter only in an up market.

The gates refuse entries, swings included, through the `AutoTrader`'s own `block`. Every trade is filed under the
market at its call. Errors are clustered on coin-day, because trades the same day are not independent.

**The data.**
- **Binance one-second candles,** SOL, BTC, ETH, ZEC and HYPE, 2026-11-01 to 11-28: 12.0 million seconds, 139
  coin-days. Each candle becomes ticks (low and high in the order the price moved, then the close), so the window's
  bar builder rebuilds the same bar. The calls come from the window's call engine, with prior hit rates from the base
  recording only, so nothing is learned from the test data.
- **The market recorder's Pyth oracle ticks,** the same five coins, 2026-11-28 10:37 to the export at 11-30 01:31 UTC: 33.5 hours per
  coin. A slope counts only when at least 80% of its window was recorded, because the Mac's recorder pauses when the
  Mac sleeps. That leaves 7.5 hours per coin with both slopes.

## Binance, 28 days

Share of the seconds in each market: down 29.7%, up 18.4%, mixed 48.2% (the rest is the first day of each coin, when
the 1 d slope is unknown).

The market's own move over the next 30 seconds, by the market at the start:

| Down market | Up market | Mixed |
| --- | --- | --- |
| −0.035 ± 0.026 bp | −0.076 ± 0.029 bp | −0.041 ± 0.019 bp |

Prices drifted down slightly in all three. November fell. After a rising hour and day the next 30 seconds fell no
less than after a falling one, so the slopes do not predict the move a scalp trade lives on.

Median of the 77 strategies' mean net result per trade, % of collateral after fees and the payout rules:

| Account | All | In down markets | In up markets | Mixed | Positive with 95% confidence |
| --- | --- | --- | --- | --- | --- |
| Short-only | −5.63% | −5.94% | −5.26% | −5.66% | 0 of 77 anywhere |
| Long-only | −6.25% | −6.44% | −6.07% | −6.40% | 0 of 77 anywhere |
| Short-only, enters only in down markets | −6.04% | −6.04% | — | — | 0 of 77 |
| Long-only, enters only in up markets | −6.04% | — | −6.04% | — | 0 of 77 |

Every strategy was negative with 95% confidence in every cell. The two gated medians are within a hundredth of a point
of each other by coincidence: their strategies' lists differ.

Comparisons, strategy by strategy, each gap against the two errors combined:

| Comparison | Median gap | Sure better | Sure worse |
| --- | --- | --- | --- |
| Short-only, in down markets against in up markets | −0.47 points | 0 | 26 |
| Long-only, in up markets against in down markets | +0.18 points | 6 | 0 |
| Short-only gated to down markets, against ungated | −0.19 points | 0 | 0 |
| Long-only gated to up markets, against ungated | +0.09 points | 0 | 0 |
| In down markets, short-only against long-only | +0.43 points | 8 | 0 |
| In up markets, long-only against short-only | −0.79 points | 0 | 35 |

Short-only did better than long-only in every market, up markets included. That follows November's fall and
possibly a slightly better short signal; it is not the regime. The best short-only account gated to down markets lost
1.11% ± 0.10 a trade (19,803 trades, 100×); the best ungated short-only lost 1.07% ± 0.04.

Bot B (enter strong · second opposite · fresh · cooldown 0 · swing only with the 5 s slope · 1,000×): short-only
−7.37% a trade, long-only −9.24%, short-only in down markets −7.63%, long-only in up markets −10.14%.

## Recorder oracle, 2026-11-28 to 11-30

No recorded second with both slopes was in a down market: wherever the 1 d slope was known, it was rising.
Short-only in down markets cannot be tested on this data. Of all recorded seconds, 9.3% were in up markets and 13.1%
mixed; the rest had no full, 80%-recorded 1 d window. The 30 second drift
was **+0.60 bp** in up markets and −0.44 bp in mixed ones: those up hours kept rising.

- Long-only did better than short-only in up markets: a median of +8.70 points, sure better for 46 of 77 strategies.
- Long-only gated to up markets did better than ungated long-only: a median of +5.72 points, sure better for 24 of 77.
- The best gated long-only made +29.9% ± 15.0 a trade (252 trades over 10 coin-days, 1,000×). It is one of 77 tried
  on one rising evening.

That is the session-drift pattern of [SHORT-ONLY-SCALP.md](SHORT-ONLY-SCALP.md): in a session that keeps going one
way, the side that goes with it wins. On 28 days of Binance, the slopes did not say in advance which way the next
30 seconds would go.

## What this does not establish

- The Binance prices are exchange trades, not the Pyth oracle 1000x settles on. The calls come from Binance bars
  through the window's engine, with the base recording's priors.
- 77 of the 936 strategies were run, and the paper bots are among them.
- Only one definition of a down market was tried: both slopes below zero at the call. A stricter threshold, or a
  slope over a different window, was not.
- The recorder has 37.5 coin-hours with both slopes, all in a rising market.

## Reproduce

```sh
cd /Users/mitch/dev/solmargintrader
uv run --no-project --python 3.13 --with numpy --with pandas python -m research.scalp_1s_regime_calls \
  --binance /Volumes/dasdata/CoinTradingData/binance-1s --base ~/.local/state/oracle-leverage/dual-quotes \
  --out /tmp/binance-calls.jsonl.gz
uv run --no-project --python 3.13 --with numpy --with pandas python -m research.scalp_1s_regime_calls \
  --recorder /Volumes/dasdata/CoinTradingData --min-cover 0.8 --base ~/.local/state/oracle-leverage/dual-quotes \
  --out /tmp/recorder-calls.jsonl.gz
cd extension
node tools/scalp-regimes.mjs --calls /tmp/binance-calls.jsonl.gz --out /tmp/binance-summary.json
node tools/scalp-regimes.mjs --calls /tmp/recorder-calls.jsonl.gz --out /tmp/recorder-summary.json
```

The exports take about 26 and 2 minutes, the backtests about 26 and 1. The results are in
`research/json/scalp-regimes-20261130/` (gzipped summaries and the run logs). The recorder keeps writing, so a later
recorder run covers more hours.
