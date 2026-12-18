# Does reversing oversold signals in bear markets pay?

**Keep this as a paper test.** A BTC trend filter improved one selected ETH result. It lost on LINK in the same period and on two eight-asset portfolios in both periods. In January through September 2026 the filter made exactly the same trades as shorting every signal for all three selected cases. Those gains tell us little about when to switch direction.

This December 18, 2026 study follows an exploratory screen of 240 indicator and market combinations. It revisits three apparent winners on daily Kraken USD bars. All the history has been examined before. No sealed trial, live order or account was used.

## What happened after costs

Each number is a cumulative return on initial equity. “Follow” buys every signal. “Reverse” shorts every signal. “Conditional” buys in a BTC uptrend, shorts in a downtrend and waits otherwise. Cash earns zero. Trades count conditional entries out of all eligible entries.

| Period | Signal | Follow | Reverse | Conditional | Trades | Conditional with one more day of delay |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2022–25 | ETH RSI + band | −58.01% | +10.50% | **+19.53%** | 6/17 | +11.65% |
| 2022–25 | LINK RSI + band | −42.53% | +12.95% | **−5.48%** | 7/10 | +8.52% |
| 2022–25 | ETH Hurst switch | −24.16% | +16.25% | **+7.58%** | 1/3 | +8.07% |
| Jan–Sep 2026 | ETH RSI + band | −26.12% | +13.69% | **+13.69%** | 4/4 | −1.81% |
| Jan–Sep 2026 | LINK RSI + band | −25.56% | +13.09% | **+13.09%** | 4/4 | +17.31% |
| Jan–Sep 2026 | ETH Hurst switch | −20.22% | +13.84% | **+13.84%** | 2/2 | +2.22% |

**The bear trades explain most of the apparent edge.** In 2022–25 the five ETH RSI + band shorts returned +26.53% together. All five occurred in 2022. The sole bull entry lost 5.53%. Taking out the best trade reduces +19.53% to +0.20%, against a 20.82% maximum drawdown at daily opens. LINK’s two shorts gained 13.44% together, while its five bull entries lost 16.67%. Compounding combines these returns. The one ETH Hurst trade reversed a trend entry. The two 2026 shorts reversed oversold entries.

**The three 2026 winners share a selloff.** Omitting the June 3 entry across all three leaves +0.73% for ETH RSI + band, +2.77% for LINK RSI + band and +0.29% for ETH Hurst. Omitting June 7 instead removes losing trades, lifting ETH and LINK RSI + band to +21.56% and +23.06%. This diagnostic only groups identical entry dates. Adjacent dates can also capture the same move.

**Earlier and later observations challenge the rule.** Conditional ETH RSI + band lost 16.70% in 2019–21. LINK lost 4.40% in 2020–21. Their bear-only shorts lost 24.05% and 28.57% respectively. ETH Hurst made 11.01% from two longs. In the separate October 1 through December 17, 2026 extension, ETH RSI + band lost 6.54% and ETH Hurst lost 0.42%. The extension contains no LINK comparison.

### Transfer to eight other assets

ADA, BCH, BTC, DOT, LTC, SOL, XRP and ZEC each received one eighth of initial capital. Each account compounds independently. These assets share market shocks and were in the original screen.

| Period | Rule | Gross conditional | Conditional after costs | Profitable assets | Trades | Always reverse after costs |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2022–25 | RSI + band | +11.05% | −6.58% | 3/8 | 75 | −40.39% |
| Jan–Sep 2026 | RSI + band | +7.80% | −1.50% | 5/8 | 37 | −1.50% |
| 2022–25 | Hurst | +11.95% | −11.84% | 3/8 | 111 | −67.93% |
| Jan–Sep 2026 | Hurst | −1.74% | −10.83% | 3/8 | 39 | −8.54% |

The simulated ZEC Hurst account exhausted its capital during 2022–25. It stays at zero for the rest of that panel. Even at 42 basis points per side with base financing, the Hurst portfolio lost 1.84% in 2022–25 and 7.40% in January–September 2026. The RSI + band portfolio at that lower cost gained 0.71% and 2.09%.

## Fixed test design

1. **Classify BTC at the decision close.** Require the last seven closes each to be strictly above their own trailing 200-day simple moving average and today's average to exceed its value 20 days ago. Reverse both tests for a downtrend. Otherwise label the day mixed. This residual group can include transitions. A missing history is an error. The first 219 days supply warmup.
2. **Keep the original entry and exit rules.** The joint trigger uses the registry’s 14-period exponentially smoothed RSI below 30 and the daily low at or below the 20-close mean minus two population standard deviations. It holds three days with at least one flat decision before re-entry. Reject zero-width 20-day windows after warmup. Hurst uses the registry’s 250-return variance ratio at lag five. Above 0.55 on its Hurst scale it buys above the 50-day mean. Below 0.45 it buys a 20-day z-score at or below −2. Otherwise it is flat. Label Hurst by the entry branch and keep the original active interval.
3. **Use identical opportunities.** Start each panel in cash. Exclude positions already active before the first close. Choose a direction or skip once, at signal onset. Ignore BTC flips until the original exit. Fill changes at the next UTC open and close remaining positions at the final open. Skip entries that would close immediately. Stress both fills with one extra day of delay.
4. **Separate the alternatives.** Compare cash, follow, reverse, conditional, bull longs alone, bear shorts alone, raw BTC gap sign, opposite conditional direction and mixed-market longs alone. Also repeat the selected RSI tests using RSI alone, band touch alone and RSI plus a strict close below the band. These diagnostics were never used to choose a new threshold. For ETH in 2022–25 those three controls returned +2.96%, −69.70% and −3.69% respectively under the same BTC rule.
5. **Charge each side.** The base case uses 82 basis points of combined fee and slippage per fill. Long buys reserve the fee from cash. Short notional equals initial trade equity, units stay fixed and proceeds remain restricted. Charge 2 basis points of opening notional at entry and every four hours, plus the trading cost at entry and on actual cover value. Stress a short against each held day's high with that day's full financing. If equity reaches zero, stop that account. This is a conservative solvency check. Actual maintenance margin could force an earlier exit. The other cases use zero costs, 42 basis points with base financing, and 110 basis points with 4 basis points for opening and rollover. No historical borrow availability, fill quality or venue eligibility is implied.

## How much evidence is there?

For each of the three selected cases and the two equal-capital portfolios, compare conditional daily log returns with cash, follow and reverse in each of two periods. Pair by calendar day, including idle days. The repository procedure samples 20,000 circular sequences of 28-day blocks with seed 287 and reports the 0.05th and 99.95th percentiles of annualized log-return differences. This uses a conservative allowance for up to 50 comparisons.

**All 26 estimable intervals include zero.** The other four comparisons have identical daily returns. For example, the conditional ETH RSI + band advantage over always reversing in 2022–25 was 9.03 cumulative percentage points. The paired interval ran from −18.64 to +19.69 annualized log percentage points. Sparse trading limits what the bootstrap can tell us. The intervals do not correct the original search across 240 combinations, selection of surviving coins or prior inspection of these dates.

**Next test on fresh data.** Freeze the policies and record every signal, skip, hypothetical fill and exit with contemporaneous bid, ask, loan availability and financing. Count the independent market moves where the conditional and fixed policies disagree. Keep the trading question separate from the statistical studies. Would either conditional rule beat cash and both fixed directions after measured costs, across distinct rallies and selloffs, even without its largest shared gain? Until that has support, keep the rules out of live trading.

## Why these controls

The sources below motivate possible tests. None validates the precise BTC thresholds chosen here or establishes profitability for these instruments.

- John Bollinger warns against buying solely on a lower-band touch. A price can follow the lower band, and a close outside it can indicate continuation. This motivates the stricter close control.

  https://www.bollingerbands.com/bollinger-band-rules

- StockCharts describes sustained low RSI in strong downtrends and favorable conditions for oscillators in trading ranges. This motivates both the short and mixed-market long tests. Our mixed group is only a proxy for a range.

  https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-strength-index-rsi

- Zatwarnicki and coauthors found above-average short-term returns for eight cryptocurrencies after oversold readings. Their long-only oversold portfolio also lagged buy and hold. Fičura found different weekly results by liquidity and size. Both findings argue for testing markets separately and retaining the buy side.

  https://pmc-oa-opendata.s3.amazonaws.com/PMC9920669.1/PMC9920669.1.txt

  https://wp.ffu.vse.cz/pdfs/wps/2023/01/03.pdf

- Lo and MacKinlay caution that rejecting a random walk does not establish stationary mean reversion. Bariviera reported persistence for 2011–14 using 500 daily returns per window. Takaishi and Adachi reported anti-persistence before 2013 with one-year windows. Differences in samples and estimators limit comparisons. We separate the Hurst entry branches and check actual trade outcomes.

  https://ideas.repec.org/p/nbr/nberwo/2168.html

  https://arxiv.org/pdf/1709.08090

  https://arxiv.org/pdf/1902.09253

- Sullivan, Timmermann and White address selection across trading rules. Kraken describes opening and recurring margin charges. The numerical costs used here are scenarios.

  https://ideas.repec.org/a/bla/jfinan/v54y1999i5p1647-1691.html

  https://support.kraken.com/articles/206161568-what-are-the-fees-opening-and-rollover-for-trading-using-margin-

## Reproduction

The full results include per-entry returns in both directions, decisions, original exits, drawdowns, cost variants, controls, paired intervals and data manifest hashes.

https://github.com/mithudso/solmargintrader/blob/master/research/results/regime_inversion.json

The 27 offline tests use synthetic prices and the committed evidence. Replay uses the pinned Kraken USD archive through September 30, 2026. The existing fetch command checks the local cache and downloads missing archive members. The optional December input contains previously saved public replies. Omitting the extension flag verifies only the earlier and primary periods. Full verification also compares the accelerated triggers to the registry bar by bar. The independent long and short accounting checks run on every replay, allowing an earlier short failure under the additional daily-high check.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -B -m unittest research.tests.test_opportunity_inversion
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.btc_filter --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.inversion_study --check
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.inversion_study --check --check-signals --extension /Users/mitch/Downloads/Kraken-2026-12-17-inputs.zip
```
