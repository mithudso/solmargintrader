# Does waiting for a return within 1% help BNB entries?

Study 1.0.0 · December 29, 2026 · Historical simulation only

**The 1% wait did not consistently improve BNB entries.** When a price came back into range, the improvement was tiny in the main sample. Most of the difference came from signals that never got a trade. Missing them hurt in one period and saved money in another.

Waiting left capital free for later signals and improved some runs limited to one open position. The evidence does not establish that 1% is the right cutoff or that a late fill is worth waiting for. After the study, the owner chose to remove this cutoff from daily entries. The comparison preserves the original training filter so the same analysis can be reproduced.

## What happened to a BNB start

The main comparison used 163 previously profitable, distinct plans and **134 signal days** between March 4 and September 5, 2026. All BNB starts were long. Four possible UTC start times per plan produced 6,847 comparable starts from 1,715 plan signals. Thirteen more had no entry that met the other conditions. These are overlapping alternatives. The same market move can affect many of them.

| Start outcome | Count | What the monitor could do |
| --- | ---: | --- |
| Inside the band | 5,110 | Enter at the same time under both rules |
| Outside, then eligible | 967 | Enter after a median 80 minutes |
| Outside through expiry | 770 | Stay flat for this signal |
| Total outside | 1,737 | 25.4% of matched starts, across 82 days |

Of the 1,737 affected starts, **44.3% expired**. Counting time through expiry, the median delay was six hours. The 770 expirations avoided 493 losses and missed 277 wins. The missed winners were large enough to outweigh the avoided losses. None of the 1,715 midnight starts encountered the price check. The normal next-open daily backtest alone would have missed the intraday effect.

## Net dollars per start

Each observation models up to $10 collateral at 10× leverage. For the main estimate, average the paired starts within each day and then give each signal day equal weight. An expired start earns zero. Positive differences favor waiting. These numbers cannot be added up as portfolio profits.

| Rule | March 4–September 5 | October 1–November 25 |
| --- | ---: | ---: |
| Enter as soon as all other conditions pass | $2.703 | −$3.194 |
| Wait for a return within ±1% | $2.457 | −$2.836 |
| Skip if initially outside ±1% | $2.512 | −$2.365 |
| Wait within ±2% | $2.751 | −$3.108 |
| Wait only when chasing a move over 1% | $2.493 | −$3.075 |
| **1% wait minus immediate** | **−$0.246** | **+$0.358** |
| Contribution from delayed entries | +$0.017 | −$0.043 |
| Contribution from expirations | −$0.263 | +$0.401 |

The two contribution rows keep the same denominator as the overall difference. Looking only at days with a blocked start and averaging only blocked starts within them, the main difference was −$1.104 per start, with a 95% block resampling interval from −$3.87 to +$0.87. On delayed fills alone, the difference was +$0.004. Whether a price ultimately returns is unknown at entry, so that subgroup cannot be selected in advance.

In the main window the wait gained $0.309 per start in the first half and lost $0.871 in the second. The full-window 95% interval ran from **−$0.94 to +$0.35**. The sign also changed in a separate October–November check added after the original run. That check retrained through September, used Binance perpetual marks, and had only 34 signal days and 776 starts. It avoided 28 losing entries and missed one winner among 29 expirations. Both policies lost money. The short follow-up spans about two 28-day blocks, so its precision is poor.

### Risk and costs

The main loss rate per start fell from 54.6% to 45.0% with the wait, including zero outcomes for expirations. The worst 5% of raw starts averaged about −$5.49 under both policies. Neither had a modeled BNB liquidation. In the high-cost scenario, waiting earned $0.529 per start and immediate entry earned $0.434. Avoiding entries matters more when every fill costs more.

### When one position prevents another

Choose the highest-ranked active plan by training profit at a fixed hour each day. Let each policy follow its own path, with no new position until the UTC day after the previous exit. A skipped or expired start leaves the next day free. The following are **net dollars for an entire run** in the main window, with trade counts in parentheses.

| UTC start | Immediate | Wait within 1% | Skip outside 1% | Realized drawdown, immediate → wait |
| --- | ---: | ---: | ---: | ---: |
| 00:00 | $16.09 (21) | $16.09 (21) | $16.09 (21) | $15.35 → $15.35 |
| 06:00 | −$5.69 (21) | $5.25 (17) | $11.36 (16) | $22.80 → $15.86 |
| 12:00 | $10.43 (18) | $13.44 (17) | $20.79 (16) | $16.28 → $18.89 |
| 18:00 | $23.68 (16) | $30.82 (14) | $25.93 (12) | $11.08 → $11.01 |

Across all 24 possible hourly schedules, waiting beat immediate entry 14 times, trailed eight times and tied twice. The average run earned $18.98 waiting, $14.40 entering immediately and $20.17 skipping. These runs share the same price history. Results are sensitive to timing. At 06:00 the benefit of waiting switched sign under the independent mark and delayed execution checks.

Keeping one strategy for the entire main window also gave mixed results. Among 451 strategy and clock combinations with at least one out-of-band observation, 257 improved, 175 worsened and 19 tied. The median change was only +$0.046 over a whole run. These comparisons test a different question from the matched starts. Each policy can take a different sequence of trades once only one position can be open.

## Robustness checks

| BNB variation | Change per start from waiting |
| --- | ---: |
| Original five-minute Kraken trades | −$0.246 |
| One-minute Kraken trades | −$0.251 |
| Five-minute Binance BNBUSDT perpetual marks | −$0.202 |
| Execute on the following observed opening | −$0.267 |
| Start at every hour instead of four hours | −$0.280 |
| Only the highest-ranked active plan, each start independent | −$0.300 |

The same daily rule also applied to seven other markets. The baseline covered 115,147 matched starts across eight markets, using a separate training cutoff for each. All eight main intervals included zero. Longer histories include breaks of up to 410 minutes between recorded openings, so the cross-market comparison is less precise. The main BNB series had a maximum gap of 20 minutes during evaluation and the five-minute perpetual mark series had no missing bars.

| Market | Signal days | Change per start | 95% block interval |
| --- | ---: | ---: | ---: |
| BNB | 134 | −$0.246 | −$0.942 to +$0.353 |
| BTC | 502 | +$0.077 | −$0.132 to +$0.266 |
| ETH | 541 | −$0.076 | −$0.342 to +$0.171 |
| SOL | 280 | +$0.187 | −$0.238 to +$0.615 |
| ZEC | 497 | −$0.284 | −$0.603 to +$0.022 |
| HYPE | 65 | −$0.659 | −$2.262 to +$0.666 |
| NEAR | 521 | −$0.032 | −$0.384 to +$0.310 |
| JUP | 308 | −$0.009 | −$0.407 to +$0.364 |

## Study design and limits

1. Generate the daily strategy catalog using the first 60% of each market's Kraken USD history through September 30. BNB training ran from April 22, 2025 through March 3, 2026. Fit the original next-open study once on that training segment, discard aliases and nonprofitable plans, then freeze side, entry votes, bracket, hold time and signal-loss rules for all comparisons. The fitted plans use the former 1% opening-gap filter. The question is what happens to the same plans if only the entry check changes. The analysis does not re-optimize each policy. The follow-up refits on data through September 30.
2. Check the training signals against the same prefix of the full series. On each new closed-bar signal, start at 00:00, 06:00, 12:00 or 18:00 UTC the following day. Preserve breakout confirmation at the actual observed quote. Immediate entry takes the first eligible opening print. The wait looks for the first such print within the inclusive band around the signal close. The chase-only alternative limits a long above 101% or a short below 99% of that close. Stop looking at the next UTC boundary, when a new daily signal can replace this one. No candle low or high can retroactively authorize entry.
3. Apply Jupiter paper terms frozen on December 21, 2026, from public market data. BNB uses 0.01-unit lot increments, 3.5 basis points taker fee and five basis points slippage per side, $0.01 per transaction and adverse hourly funding of 0.125 basis points for longs. The stress case charges 100 basis points per GUM fill and doubles adverse carry. JLP uses its own modeled swap, impact and borrowing terms. No favorable funding credits. These costs are scenarios, since a complete historical Jupiter fee and mark stream was unavailable.
4. Set exits from the modeled fill price. Carry accrues to exit, and the holding clock starts when filled. Use the next opening after a signal is lost if the plan requires it. Opening gaps fill at the observed open. If both brackets touch inside one candle, take the stop first and charge through candle end. Check liquidation under both fee scenarios. Use the first recorded opening after a gap, without interpolating. Reserve the last 25 days in each window for exits to avoid selectively dropping unresolved trades.
5. Draw 4,000 paired circular resamples with 28-calendar-day blocks, preserving all starts on each date and days without signals. The main BNB interval also spans zero with 14- and 42-day blocks. These intervals reflect price-path variation within the sample. They do not account for strategy selection, prior research on this history, or searching across the additional diagnostic comparisons.

The study models possible start times and ignores account conflicts, app downtime, quote freshness failures and order rejection. It cannot establish the outcome for a particular live session, BNB shorts or a particular wallet. The useful next check is to record actual Jupiter marks and paper outcomes for immediate, delayed and skipped entries side by side, including periods when a position is already open. No threshold change follows from these results alone.

## Reproduction

The offline Python module accepts a directory or zip of the 39 pinned intraday members and a destination for the results. The standard daily archive must be available to the repository's daily candle reader. The optional later check uses the original December 21 snapshot, whose digest is pinned separately. The module requires the project's Python research environment and Node for daily signals.

```sh
python3 -m research.opportunities.daily_wait "$INTRADAY" "$OUTPUT" --later "$DECEMBER_SNAPSHOT"
python3 -m unittest research.tests.test_opportunity_daily_wait
```

Kraken's 2026 Q3 multipart OHLCVT archive supplies the raw USD bars. The manifest includes compressed byte offsets within the 2,097,152,000-byte parts and the raw member digests. The BTC five-minute stream spans two parts. Every intraday series reconciles to the daily OHLC and volume. Binance supplies BNBUSDT five-minute mark-price klines. The separate June 29 daily archive fills a missing day in the monthly release. Each downloaded ZIP matched its publisher checksum. The mark comparison uses USDT as a dollar proxy.

- https://docs.kraken.com/exchange/guides/general/historical-data
- https://data.binance.vision/?prefix=data/futures/um/monthly/markPriceKlines/BNBUSDT/5m/
- https://data.binance.vision/?prefix=data/futures/um/daily/markPriceKlines/BNBUSDT/5m/
- https://github.com/mithudso/solmargintrader/blob/master/research/results/daily_wait_inputs.json
- https://github.com/mithudso/solmargintrader/blob/master/research/results/daily_wait.json
