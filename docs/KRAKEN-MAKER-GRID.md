# Kraken maker-only grid backtest design

Version 1.0.1 · December 19, 2026 · Link the completed replay. Experiment settings remain at 1.0.0.

**Question.** Can a $2,500 spot account earn more than both cash and holding the same coins after maker fees and losses on unsold inventory? A second question is which profitable settings, if any, average at least two fills a day. The planner generates cases and checks input coverage. The historical replay and screening results are available here.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-GRID-RESULTS.md

## Experiment set

One basis point (bp) is 0.01%. Margin means the geometric distance between bids. The sale target is a separate gross markup on the actual purchase. All accounts are long-only and fully funded in USD. The equal-spacing diagonal includes the classic one-step grid. Off-diagonal cells test a faster exit or a larger rebound without moving the bids.

| Dimension | Fixed choices |
| --- | --- |
| Bid spacing | 0.25%, 0.50%, 0.75%, 1%, 1.5%, 2%, 3%, 5% |
| Sell markup | 0.25%, 0.50%, 0.60%, 0.75%, 0.80%, 0.81%, 1%, 1.25%, 1.5%, 2%, 3%, 5% |
| Individual USD markets | BTC, ETH, SOL, ADA, BCH, DOT, LINK, LTC, XRP |
| Equal-dollar portfolios | BTC + ETH + SOL, and all nine primary coins |
| Gap sensitivity only | ZEC/USD, kept out of selection and both portfolios |
| Development | January 2022 through December 2024 |
| Historical evaluation | January 2025 through September 2026 |

Each market or portfolio gets 8 × 12 = 96 settings. The 11 primary universes give 1,056 candidates. ZEC adds 96 diagnostics. Each of the 1,152 settings gets three execution models in two windows, giving **6,912 grid accounts**. Add 72 matched hold accounts and one cash account per window for **6,986 planned accounts**. Each account starts fresh. No account lends cash or qualifying volume to another.

## Funding and grid rules

- Keep $250 cash in reserve. Divide the remaining $2,250 equally across constituents, then into three slots per coin. Each slot can spend at most $750 for one coin, $250 in the three-coin portfolio or $83.3333 in the nine-coin portfolio, including entry fees. Leave rounding remainders in cash. Maintain each slot's own balance and cap its next allocation at the initial limit. Profits stay in cash. No averaging beyond the three slots.
- At the first complete hourly close in the window, set each coin's anchor A. For spacing g in decimal form, post bids at A / (1 + g)^i for i = 1, 2, 3. Round bids down to a tick. Skip bids at or above the prior close and merge no duplicate prices. Keep the shallower slot in a tick collision. When flat in that coin, reset A to the latest complete close if it is outside [A / (1 + g)^3, A × (1 + g)^3]. Never reset an occupied grid.
- A filled bid becomes one lot in its slot. Cancel any unfilled bid remainder at hourly expiry. From the next hour, offer that lot at the higher of its purchase price × (1 + target) and the prior close × 1.0015, rounded up to a tick. Preserve the original target floor through renewals. Report the effective markup separately. A slot can bid again only in an hour after it is fully sold.
- For example, with A = $100, g = 1%, a $0.01 tick and a 1.5% sale target, the bids are $99.00, $98.02 and $97.05. A $99.00 fill sets a minimum ask of $100.49. A high of $102 in the purchase hour cannot close that new lot.

## Maker-only execution

Every buy and sale, including hold entries, must be a post-only limit order. No market, crossing, emergency or end-of-window liquidation is permitted. A funding or inventory deficit, a taker fill or a child filled in its parent's hour invalidates the replay.

1. Build and reserve the whole batch using only completed hours. Round quantities down to eight decimals, check the pair minimum and $0.50 minimum value, and allow for fees at the maximum modeled rate and ledger rounding. Reject any self-crossing bids. Each order lasts one hour. Expire before recalculating. Proceeds and new inventory are unavailable until the next batch.
2. Use the opening trade only as an acceptance proxy. Reject buys at or above the open and sales at or below it. Never move a rejected order using that open. A resting buy at L needs a low strictly below L × (1 − d), a sale needs a high strictly above L × (1 + d). Book fills at L. A touch alone earns nothing.

| Model | Required penetration d | Per qualifying hour | Aggregate cap per coin and hour |
| --- | ---: | ---: | ---: |
| Optimistic diagnostic | >0 bp | 100% of original leg | 1% of traded base volume |
| Base | >5 bp | 100% | 1% |
| Stress | >20 bp | 50% | 0.1% |

3. Share the volume cap across all slots and both sides. If both sides are quoted, reserve half for each before matching, with no reassignment. Prioritize better price, then lower slot number. Limit fills to outstanding quantity, the remaining side budget and the model's fraction of the **original** leg quantity. Round the fraction up to a quantity tick and the available volume down. Two qualifying hours can sell one full lot under stress. Never repeatedly halve the remainder.
4. Keep subminimum sale balances in inventory with their cost and occupied slots. Pool them only within the same pair at the highest applicable ask floor when enough can be offered together. Allocate pooled sales oldest first, then by slot. Pooling creates no volume. Report residual dust.
5. Use UTC timestamps. A missing hour earns no fills in that market. Require a fresh completed close before reposting. Carry the last mark with a stale flag for valuation only. Retain inventory and age qualifying turnover through gaps. Suppress portfolio comparisons at stale endpoints. Candles cannot verify queue position, spread, cancellation latency or actual resting status.

## Fees and controls

Use the frozen December 18, 2026 Kraken Pro schedule for all dates as a cost scenario. The archived list of 634 discounted pairs contains none of these ten USD markets. There is no Kraken+ waiver for these order-book trades. Start with no prior volume, outside assets, financing, yield or subscription charge. Count both buys and sales at gross filled USD value across each account. Use the better tier from eligible assets at the prior mark and qualifying turnover. Expire amounts aged 720 hours or more. Freeze the tier before each hour's batch and credit its fills afterward to avoid inventing an intrahour order across pairs. Record tier days, turnover, fees and effective rates.

The first maker tiers are 0.40% at $0, 0.30% at $2,500, 0.22% at $10,000 and 0.20% at $25,000 of volume. The manifest includes all 17 tiers. For each partial fill round USD fees half up to the pair's cost precision, then to four USD ledger decimals. Round cost separately. Use the public pair snapshot from December 19 for tick sizes and minimum orders. These terms do not reconstruct historical rule changes.

The gross break-even markup is (1 + entry fee) / (1 − exit fee) − 1. At 0.40% each way that is 0.80321%. For $250 of coin before fees, sales at exactly +0.80%, +0.81% and +1% yield −$0.0080, +$0.0169 and +$0.4900 before price rounding. These are arithmetic checks. Report realized margins by actual entry and exit tier.

Cash stays at $2,500. The matched hold account uses the same $250 reserve and per-coin allocations. Bid 15 bp below the last close each hour until the intended allocation is spent or below minimum, using the same acceptance, size, fee and liquidity rules. Fix the original leg size from the first eligible bid for the partial-fill cap. Hold acquired coins to the end. Report undeployed cash and time to invest.

## Scoring and selection

Score by hourly marked equity, including reserved cash and **all** remaining inventory at the last completed close. Show a second valuation with a 1% haircut on open inventory. No sale, fee tier credit or closed cycle is generated by either mark. Reconcile the change in equity to matched-lot profit and loss plus unrealized gains and losses after all paid fees. Show cash, open cost basis, oldest lot, capital trapped for over 30 days, hours with all slots full, drawdown and time underwater alongside every return.

1. Register all settings before running. Use development data only to rank. Plot a spacing-by-markup heatmap per universe for each model. Show net returns, excess over matched hold, peak-to-trough drawdown, days with at least two fills, fills and completed cycles per calendar day including zeros, and the share of submitted quantity that filled. Record rejections, partials and one-hour markouts. Never annualize a single grid cycle.
2. Apply these proposed screening thresholds to primary settings in both base and stress. Require positive ending gain after the inventory haircut, positive excess over equivalently marked hold, drawdown at most 25%, and at least 30 completed cycles. Require positive net returns in at least two of the three development years and positive ending gains in a majority of immediate horizontal and vertical neighbors in both models. Carry positions across year ends. Report a separate flag for at least two fills per day on average in both models. A missed frequency goal never justifies extra trades.
3. Rank survivors by the smaller of their two excess returns over the stronger control, then lower worst drawdown, then case identifier. Freeze up to three distinct settings, at most one per universe, before examining later returns. Zero survivors is a valid result. The optimistic model and ZEC cannot qualify a candidate.
4. Evaluate the frozen choices first with fresh balances. Require the same gain, excess, drawdown, neighboring-cell and cycle checks and positive returns in both 2025 and January–September 2026. Show the other evaluation cells only as diagnostics. No replacement winners. For each finalist resample paired daily equity returns against both controls in 14-day moving blocks, 10,000 replicates with seed 20261219. Report the 95% intervals and flag any interval that crosses zero. Count the full search in the trial ledger. This history was inspected in earlier studies, so the intervals are descriptive. A fresh forward sample of trades and quotes is needed before claiming a repeatable edge.

Before historical execution, require synthetic fixtures for an opening cross, an exact touch, a candle spanning both sides, shared volume, a partial exit that completes, fee-tier expiry, missing candles, dust, a no-fill path and a falling market that finishes with underwater lots. The design tests validate the plan and fee arithmetic only. This study has no connection to the running forward accounts.

## Data and reproduction

The archived hourly Kraken series cover 41,616 clock hours in the two windows. All nine primary markets have data in 26,255 of 26,304 development hours and 15,296 of 15,312 evaluation hours. Each has at least 99.8% coverage separately. ZEC lacks 1,154 and 34 hours respectively. The selection reflects available market histories and is subject to survivorship bias. Later four-hour updates stay out of this hourly comparison.

The planner emits JSON by default. The optional history check verifies the input ZIP and every selected member against the pinned digests. The CSV export prints one row per planned account with spacing and targets in basis points.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_plan --history /Users/mitch/Downloads/Kraken-BTC-filter-2026-12-17.zip
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_plan --csv
/Users/mitch/.venvs/solmargin-research/bin/python -m unittest research.tests.test_opportunity_kraken_grid_plan
```

Public references for pricing, membership, maker eligibility, pair terms and the candle archive

https://www.kraken.com/pro/fees

https://www.kraken.com/app/kraken-plus

https://support.kraken.com/articles/360000526126-what-are-maker-and-taker-fees-

https://api.kraken.com/0/public/AssetPairs?pair=XBTUSD,ETHUSD,SOLUSD,ADAUSD,BCHUSD,DOTUSD,LINKUSD,LTCUSD,XRPUSD,ZECUSD

https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data
