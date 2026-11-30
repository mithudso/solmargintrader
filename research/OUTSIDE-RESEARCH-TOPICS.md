# Research topics for an outside research agent

Version 1.0.0, 2026-11-30. Drawn from the "Topics worth researching" answer to
[RESEARCH-COMPENDIUM](RESEARCH-COMPENDIUM.md) 1.2.0. Each topic stands alone, so it can be
handed to an agent with no access to this repository. Educational research, not trading
advice.

## Brief for the agent (send with every topic)

Context: retail-scale systematic crypto trading research on SOL, ZEC, HYPE, ETH and BTC.
Venues: Coinbase Advanced (spot), Jupiter Perps on Solana, Jupiter's GUM perpetuals API
(beta, ZEC market) and Hyperliquid. Our own backtests found no rule that stays positive
after costs on data it did not influence, so we need external, sourced evidence, not
opinions.

For each topic return:
1. The answer in 3 to 6 bullets, measured evidence first.
2. A source table: title, publisher or author, date, URL, and the exact claim it supports.
3. What is unknown or disputed, and what evidence would settle it.
4. Confidence (high, medium or low) with the reason.

Prefer primary sources: papers, venue documentation, exchange data dictionaries and
published datasets. Date every venue fact, because fees and rules change. Mark vendor or
author claims as claims.

## Topics

1. **Limit-order fill rates and adverse selection for small crypto orders.** For passive
   limit orders of $10 to $1,000 on Coinbase Advanced, Hyperliquid and Solana perp venues,
   what fraction fill, and how far does price move against the filled ones 1 to 60 seconds
   later (markouts)? Context: every scenario we have that assumes maker fees is
   unsupported, because fills were never measured. Deliver: fill-rate and markout estimates
   by venue and horizon, and a measurement protocol for a $10-scale live test.

2. **All-in cost of holding a perp, long and short.** Per day, at 1x to 5x, on Jupiter
   Perps, Hyperliquid and Drift: funding or borrow, open and close fees, price impact by
   size, liquidation fees. Context: Jupiter Perps charges about 6 bps each way plus at
   least 1 bp of impact, and an hourly borrow fee on both sides (longs priced off the asset
   pool's utilisation, shorts off USDC's; we read about 0.0015%/h long and 0.0008%/h short
   on SOL over 2026-11-28 to 30). No study of ours modelled funding, depth and the short
   side together. Deliver: a cost formula per venue with
   current parameters, worked for $100 and $1,000 notional held 1 hour and 1 day.

3. **Historical data for perp funding, marks and order-book depth.** Where can we get
   history of funding rates, mark and oracle prices and L2 depth snapshots for Hyperliquid,
   Jupiter Perps, Drift and Jupiter's GUM ZEC market? Cover official APIs and archives and
   third-party datasets (for example Tardis, Kaiko, Amberdata, Coinalyze, Dune, Flipside).
   Deliver: a table of source, endpoint, start date, granularity, price and licence.

4. **Forecasting volatility for position sizing at intraday horizons.** Which estimator
   best forecasts next-hour and next-day realised volatility for liquid crypto: rolling
   close-to-close, EWMA (RiskMetrics lambda), GARCH(1,1), HAR-RV or range-based (Parkinson,
   Garman-Klass, Yang-Zhang)? Context: in our data the size of the next move is forecastable
   (rank correlation 0.28 to 0.44 for the next 15 seconds) and its direction is not.
   Deliver: estimators ranked by out-of-sample loss (QLIKE or MSE) in crypto studies, with
   defaults per horizon and how each handles intraday seasonality and data gaps.

5. **Volatility targeting as an overlay on crypto trend and mean-reversion signals.** Does
   scaling exposure by inverse forecast volatility improve risk-adjusted returns after
   rebalancing costs? Context: on one gap-free 2023 to 2025 hourly SOL stretch, volatility
   sizing on a 168-hour trend gate raised the worst-quartile path Sharpe from -0.11 to
   +0.01 and the positive paths from 67% to 76%, cut the median return from +25.9% to
   +22.6%, and multiplied trades by 6.7. Deliver: effect sizes from volatility-managed
   portfolio studies and their critiques, crypto replications, and one turnover-control
   rule (bands or partial rebalancing) worth testing.

6. **Causal regime detection for crypto.** Which real-time market-state labels (trend or
   range, rising or falling, volatility state) have out-of-sample value for conditioning
   crypto strategies? Context: most of our datasets sit in one regime each, and gating the
   trade side by the trailing 1-hour and 1-day slope did not help. Deliver: two or three
   methods with exact no-lookahead definitions, their crypto evidence, and their known
   failure modes (label leakage, overfitting the number of regimes).

7. **Testing a single-coin trend-filter result.** How should we test whether a daily
   ADX(14) > 25 trend filter on one coin (ZEC: median CPCV path Sharpe +1.04, deflated
   Sharpe about 0.57, 60 trades) reflects the rule or one long trend? Deliver: what the
   crypto time-series momentum literature shows across coins and periods, and a
   pre-registered test plan with holdout design, minimum trades and pass or fail
   thresholds.

8. **Hourly dip-buying on high-beta altcoins.** What is the out-of-sample, after-cost
   evidence for hourly RSI or z-score mean reversion on volatile altcoins such as HYPE?
   Context: our one positive HYPE lead, an RSI(14) 30/55 hourly dip buyer, was chosen with
   hindsight, trails holding in rising markets and is now in a paper test. Deliver: effect
   sizes, how fast the effect decays, and the conditions under which it fails.

9. **Zero-fee perp venues legally usable by API from the US.** Which venues offer zero or
   near-zero fees on POL, JTO and SOL perpetuals to a US person through an API, and on what
   conditions? Context: a z-score short on POL and JTO was positive only with exchange fees
   removed, and those two coins were picked from about 300, so the result needs a
   selection-bias discount. Deliver: a dated table of venue, eligibility, fee terms, hidden
   costs (spread, funding, rebate conditions) and all-in cost.

10. **Order latency for strategies that hold seconds.** What is the distribution (p50, p90,
    p99) of time from order submission to confirmation for Jupiter swaps and perps on
    Solana, and how much do priority fees, Jito bundles and RPC choice shorten it?
    Context: our one timed order took 1.9 to 2.9 seconds to land, and a 52 to 55%
    one-second directional lean is gone in that time. Deliver: measured distributions with
    sources, the cost of each latency fix, and the floor a retail setup can reach.

11. **Calibration tests for a three-way up, down or flat forecaster.** How should a
    short-horizon probabilistic forecaster be scored for calibration (Brier score, ranked
    probability score, reliability diagrams, expected calibration error), and how many
    independent forecasts are needed to detect a given miscalibration? Deliver: recommended
    metrics, a sample-size table, and how to handle overlapping forecast windows.

12. **Overfitting statistics with a full trial ledger.** Give the formulas, defaults and
    pitfalls for the probabilistic Sharpe ratio, the deflated Sharpe ratio with an estimated
    effective number of trials for correlated configurations, PBO by combinatorially
    symmetric cross-validation, the stationary block bootstrap and a random-entry null.
    Context: we searched about 1,100 configurations; in-sample rank was anti-informative
    (PBO 0.70); the same row's deflated Sharpe was 0.564 against one search and 0.573
    against another. Deliver: an implementation checklist with references, and a method for
    estimating effective trials.

## Not worth an outside agent's time

These were tested here and showed nothing: predicting direction at second-to-minute
horizons, chart patterns, news events, time of day, and searching more parameter
combinations (each extra combination makes the best result look better by chance).
