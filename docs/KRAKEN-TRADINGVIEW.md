# TradingView rules under Kraken fees

Version 1.0.1 · Study dated December 19, 2026 · Historical spot simulation

Updated the replay instructions to use portable inputs.

The study directory’s local explorer (`index.html`) lists the signal definition, data limitations and four fee scenarios for each usable rule and market. Choose Coverage to see exclusions. A positive account is one historical combination of rule, market, period and execution assumptions. Multiple entries for the same script are correlated. The tests do not alter the existing forward studies or connect to an exchange account.

## What could be obtained

TradingView describes over 150,000 community scripts. Many hide their source, and section 12 restricts bulk retrieval without permission. No permission for a site export was available. We used independent open-source distributions and existing local records. This inventory has no claim to complete site coverage.

https://www.tradingview.com/pine-script-docs/primer/first-steps/

https://www.tradingview.com/pine-script-docs/writing/publishing/

https://www.tradingview.com/policies/

| Collection | Scope and treatment |
| --- | --- |
| TheOneTrade and PyneSys | 449 strategy and 471 indicator publications with Pine sources and corresponding Python ports. Another 85 libraries are dependencies. The distributor identifies 25 unavailable publications. Each author retains the license in their header. |
| Alex Orekhov (everget) | 210 author-distributed Pine files. Local PineTS adaptations yielded 181 usable numerical series. The remaining 29 lack a suitable output or require other data. File identifiers do not establish a unique TradingView publication. |
| Local rules | Eight source-based order generators, 13 strategy article adaptations and 106 indicator rules covering 108 of the 114 catalogued chart studies. Aliases share a rule. Six visual or session studies lack the inputs for this replay. |
| Prior publication inventory | 747 local records without full Pine source. We joined exact, case-sensitive publication IDs. There are 87 matches to runnable source files. The other entries remain visible even if only a description or removal record exists. |

https://github.com/theonetrade/pynecore-strategies/tree/13f6388d7d95144bb828f8881bede77cf2008ea7

https://github.com/everget/tradingview-pinescript-indicators/tree/2eae480738ebd73983757d7552b2f9b2e19711e6

The local copies retain author credits and licenses. The repository contains the evaluation code. The closed-source, private and invite-only implementations were unavailable. No website automation, credential collection or remote compiler is involved.

## Signals

Use daily UTC bars for BTC, ETH, SOL, ADA, BCH, DOT, LINK, LTC, XRP and ZEC against USD. The hourly archive is hash-checked. Each day includes at least one observation. Aggregate observed trades only. For scripts requesting more timeframes we built exact-market feeds from the same archive, including 17,138,350 minutes with trades, checked against all 414,720 observed hours. No synthetic candles or substitute symbols. A one-minute input does not turn a daily decision into a minute strategy. Default intraday time filters may produce no trades here.

- PyneCore 6.12.1 runs each pinned port in a fresh child using its published default settings. A strategy's positive position at the close becomes a request to own spot. Short and flat become a request for cash. Sizing, shorts, intraday stops and the port's own profit figures do not transfer into the dollar account. A completed signal can act no sooner than the following day.
- Indicators have no inherent profit. Use paired buy/sell, long/short or bull/bear events when available. Otherwise lock the first numeric output that varies over 20 consecutive observations. Buy above its inclusive 20-observation mean, hold cash otherwise. This selection occurs online without a return search. Market-specific output labels appear in Coverage. Lines, colors and tools may lack a usable signal. A script with no eligible plot is excluded.
- The everget adaptations use close versus an overlay, stop direction, or the series versus its prior 20-day mean. PineTS 0.13.1 executes adapted numerical expressions in a restricted Node process. The local rules have individual definitions. The eight source-based order rules follow the direction of the last emulated opening fill. Acting on the next day can add an extra day's delay.
- We compare the BTC signal through December 2024 against its corresponding slice from the longer history. We exclude changed or unavailable checks and possible timing problems such as lookahead, last-bar references and recalculation on fills from rankings. This conservative filter can catch display-only code. It cannot detect all repainting, revision bias or intrabar assumptions. There is no independent parity claim with TradingView.
- Runtime failures, unsupported chart intervals, unavailable symbols and missing plots carry reasons in the ledger. Minute-context charts have a 240-second initial time limit. We retain those records and retry only timeouts or previously missing, now-supported timeframes, allowing 900 seconds. Any final timeout discards the whole series. A valid all-cash signal stays in the accounts and cannot qualify as an active test.

## Execution and fees

Start each independent account with $2,500 cash on January 1, 2022 or January 1, 2025. The first window ends December 31, 2024 and the second ends September 30, 2026. Signal history continues across that boundary while cash, inventory and fee history reset. An existing long signal can trigger an initial purchase. Use all available funds including fees, eight-decimal lots, pair minimums and tick sizes. An unchanged signal can retry the next day. End-of-window equity includes remaining inventory at the last close without a forced sale. Drawdown uses daily closing equity. Cash earns no yield.

| Scenario | Daily execution |
| --- | --- |
| Pro taker | First observed open with 0.05% adverse execution each side plus the prevailing simulated fee. |
| Pro maker | Rest 0.15% below or above yesterday's close, rounded outward. Reject marketable limits at the open. Require a move strictly more than 0.05% through the order. Fills are capped at 1% of observed daily volume. |
| Maker stress | Same placement, 0.20% penetration, at most 0.1% of daily volume and half the original leg per execution. |
| Kraken+ app | Manual instant-trade sensitivity with 0.50% adverse spread and the existing subscription. Waive explicit fees on the first $10,000 each UTC calendar month, then apply 1% to excess volume or prorate $2 for small trades below $200. No Pro tier credit. |

The fixed December 18, 2026 public schedule is applied retrospectively. For each Pro fill, the higher qualifying tier comes from strictly preceding volume within 30 days or prior marked assets. No other account volume, futures activity or special discounts. Tier 1 charges 0.40% maker and 0.80% taker. No Kraken+ waiver applies to Pro. App spreads are assumptions. Daily volumes and ranges do not establish actual depth, latency or queue priority. Fee tier numbers describe the simulation only.

https://www.kraken.com/pro/fees

https://www.kraken.com/app/fees

https://support.kraken.com/articles/kraken-faq-subscription-service-overview

The no-commission replay keeps slippage, spread, eligibility and fill logic, and resizes as cash evolves. Fee impact is its return minus net return, in percentage points. The gross column separately adds the observed fee bill to final equity at fixed fills. Repricing both limit models at the taker schedule isolates the effect of changing the rate schedule while retaining the limit rules. Quantities, tier paths and some fills can change. A maker win against the market replay alone cannot establish that the lower fee caused it.

## How to read comparisons

Count at least five sell fills and require no timing flags for a comparable account. Partial sales count as fills. The matched panel uses identical rule/market combinations across all four execution models. Benchmarks sit outside the panel. A fee reversal means the no-commission rerun was positive and net was zero or negative.

The consistency screen requires the same output definition on all ten markets. At least six markets must each beat both zero and matched buy-and-hold in both windows under both maker models, with at least five sell fills per case and no more than 25% close-to-close drawdown. We also report the count with the drawdown condition removed. The screen is exploratory and establishes no statistical significance.

For the retrospective early rank, compare only the 2022–24 returns of same-definition candidates with ten active markets in both maker models. For each coin use the worse of its two maker returns, then rank the ten-coin medians. Later returns never enter that score. The universe was assembled later, some scripts were published after the early period and both periods have been studied. This and the many comparisons limit any inference about future profitability.

## Reproduce the local fee report

These commands read the preserved offline signals, verify the published collection and the Kraken inputs, replay every account and rebuild the explorer. They require the downloaded local study directory and the two pinned archives. No new strategy code is fetched or executed during this replay.

From the repository root, activate the research Python environment. Set `STUDY_DIR` to the saved study directory, `PRICE_ARCHIVE` to the Kraken BTC filter archive dated December 17, 2026, and `TERMS_ARCHIVE` to the Kraken turnover archive dated December 18, 2026.

```bash
python3 -E -s -B -m research.opportunities.kraken_tv_study \
  "${STUDY_DIR:?}" "${PRICE_ARCHIVE:?}" "${TERMS_ARCHIVE:?}" --workers 5
python3 -E -s -B -m unittest discover -s research/tests -p 'test_opportunity_kraken_tv*.py' -q
```

The private archive retains the input scripts, chart outputs and source receipts. Do not mix chart results from different source revisions or price archives. Regeneration from original source is a separate macOS-only workflow using Python 3.13 for PyneCore, Node 26 for PineTS and the research Python for the ledger. Use a fresh output directory. The batch runner checks both source trees, excludes external networking, limits writes to private scratch and resumes completed jobs by file, market and history length. The hourly and minute supplemental steps handle exact same-symbol dependencies. Each step leaves unusable charts in the inventory.
