# Is the Bitcoin filter earning its keep?

Version 1.0.1 · December 17, 2026 · Clarify staged purchases and daily rebalancing in the ten-market comparison

**Keep the filter in paper research.** In 2022–25, adding the Bitcoin condition to the existing trend strategy turned a loss into a small gain on the original four markets. On six additional markets it still lost 19%. Simply investing whenever BTC was above its 200-day average earned more on both panels, but lost up to 60% from its peak. A single missed rally erased the gain on the additional markets.

A delay of one hour preserved the gains on both groups. One extra day cut the 2022–25 gain on the original markets roughly in half and wiped it out on the others. The most useful next experiment is to measure what a real order could capture at **the first executable quote**.

## Results after costs

Returns are **cumulative percentages** of the starting capital for each column, including entry, rebalancing and sale at the end. All columns charge 0.82% of each trade. Cash earns zero. The BTC condition applies to every asset in the column. For example, the BTC-only row holds the entire basket while BTC is above its 200-day simple moving average, then moves to cash.

- Early covers BTC, ETH and ZEC in 2019–20.
- Original covers BTC, ETH, SOL and ZEC. The added set covers ADA, BCH, DOT, LINK, LTC and XRP. The six were selected for market coverage before scoring. BTC supplies a signal only in that set.
- The two September columns run from January 1 through September 30, 2026. The last column extends the original set from January 1 through December 17. It overlaps the September sample.

| Strategy | Early | Original 2022–25 | Added 2022–25 | Original to Sep | Added to Sep | Original to Dec 17 |
|---|---:|---:|---:|---:|---:|---:|
| Buy and hold | +380.28 | +70.34 | −16.77 | +38.16 | −21.30 | −32.91 |
| Volatility sizing alone | +111.85 | +10.44 | −11.66 | +11.98 | −13.86 | −19.17 |
| BTC only, full allocation | +160.33 | +148.53 | +17.15 | +55.62 | +38.51 | +12.51 |
| BTC only, volatility sized | +65.47 | +35.58 | +9.58 | +18.05 | +22.39 | −1.37 |
| Local trend, rule 15 | +64.37 | −11.70 | −32.04 | −5.35 | −10.87 | −8.79 |
| Trend scaled by trailing exposure | +31.98 | +1.00 | −20.28 | −3.74 | −3.48 | −4.81 |
| Trend scaled by hindsight exposure | +43.21 | −7.96 | −22.45 | −0.87 | −1.09 | −1.77 |
| Trend plus own 200-day condition | +33.14 | +3.18 | −21.41 | +4.64 | +2.42 | +1.16 |
| **Trend plus BTC, existing filter** | **+24.29** | **+5.38** | **−19.05** | **+4.80** | **+6.83** | **+1.32** |
| BTC at entry only | +19.82 | +1.83 | −19.92 | −0.76 | +6.83 | −3.97 |
| BTC exit, no re-entry | +19.76 | −0.36 | −18.74 | −0.76 | +6.83 | −3.97 |
| Entry buffer | +24.29 | +8.57 | −15.70 | +3.56 | +6.28 | +0.09 |
| Peer majority | +14.73 | −2.10 | −19.27 | +4.80 | +2.43 | +1.32 |
| Local trend exception | +23.51 | +12.24 | −25.94 | +4.04 | +5.66 | +0.61 |
| Staggered weekday entry | +29.14 | +9.19 | −5.36 | +0.84 | +0.79 | −1.60 |

### Why the combined rule failed

**Costs matter more than the headline return suggests.** In 2022–25 the combined rule gained 53.15% before costs and 5.38% after costs on the original assets. The local trend alone gained 44.66% gross and lost 11.70% net. Of the combined rule's 442 annual log basis points of improvement, about 299 came from lower trading costs. On the additional markets, around 270 of the 437 points came from reduced costs. These differences compare the same signals with and without charges.

**The smaller advantage over a lower-exposure control is uncertain.** On the original panel the combined rule invested an average 11.13% of capital per asset versus 15.22% for trend alone and 10.32% for the trailing control. The combined rule's 23.18% maximum closing drawdown exceeded the trailing control's 19.44%. Without SOL the combined rule lost 6.37%. Omitting 2025's daily log returns left a 9.14% loss.

| 2022–25 combined rule minus control | Original annual log bp, simultaneous 95% interval | Added annual log bp, simultaneous 95% interval |
|---|---:|---:|
| Trend alone | +442 [−716, +1,600] | +437 [−550, +1,423] |
| Trailing exposure | +106 [−650, +863] | +38 [−492, +568] |
| Hindsight mean target | +338 [−699, +1,376] | +107 [−786, +1,001] |
| Cash | +131 [−2,079, +2,341] | −528 [−2,330, +1,274] |

The historical screen required a positive return, simultaneous lower bounds above +200 annual log bp against trend and trailing exposure, drawdown no worse than either, and wins against both and cash at 110 bp, with a one-day extra delay, and after dropping each year where possible. No panel passed. None of the six alternatives showed a positive simultaneous lower bound against the combined rule. No causal strategy cleared a positive simultaneous lower bound against cash.

**Staggering cut trading.** Average annual traded notional fell from 11.75 to 7.43 times capital on the originals and 9.65 to 5.47 on the added set. Exposure also fell, from 11.13% to 8.03% and 7.32% to 4.85%. The gain did not persist into the December sample. Selecting the best weekday after the fact would hide this result.

### Did the simpler BTC strategy find a repeatable edge?

These are **follow-up diagnostics** chosen after observing the strong BTC-only returns. For each stress below we restart from the same inputs. We change one assumption at a time.

| BTC-only full allocation, 2022–25 | Original | Added |
|---|---:|---:|
| Next open, 82 bp each way | +148.53% | +17.15% |
| Maximum closing drawdown | 56.00% | 60.01% |
| Next open, 110 bp each way | +127.23% | +7.11% |
| One extra day before every trade, 82 bp | +72.89% | −11.21% |
| Drop the most influential asset | +128.54% without SOL | −15.77% without XRP |
| Skip the most influential of 16 BTC holding periods | +47.83% without April 23, 2025 entry | −27.35% without October 15, 2024 entry |
| Hold constant 58.45% each day, matched to time invested | +71.00% | +4.24% |
| Other schedules matching or beating actual timing, same number of round trips | 165 of 622 | 259 of 622 |

- In 2019–20, skipping the holding period beginning April 30, 2020 turned +160.33% into −14.25%. Passive holding outperformed the BTC switch.
- The 2026 results reflect **one** uninterrupted BTC holding period starting August 20. The September samples end while it is active. In the longer sample, the gain shrank from +55.62% to +12.51%. Removing ZEC left −5.48%. The six new assets share the same switch dates, so their outcomes do not supply six independent timing events.
- Volatility sizing made the drawdowns smaller in 2022–25, at 29.85% and 38.39%. The added basket lost 8.67% with one extra day of delay. The smaller risk does not resolve the timing problem.

## Follow-up experiments

### How much execution delay could the BTC switch tolerate?

I replayed all 16 BTC holding periods using hourly Kraken trades on all ten markets, keeping the BTC decision dates and the 82 bp cost fixed. The baseline and full-day delay reproduce the daily results. The short delays are exploratory. Picking the most profitable time from this table would reuse the same 16 observations.

| 2022–25 delay from the next UTC open | Original four | Added six |
|---|---:|---:|
| None | +148.53% | +17.15% |
| Buy one hour later, sell immediately | +135.84% | +17.94% |
| Buy immediately, sell one hour later | +163.07% | +23.20% |
| Both one hour later | +149.60% | +24.06% |
| Both four hours later | +136.40% | +13.29% |
| Both twelve hours later | +119.28% | +16.16% |
| Both 24 hours later | +72.89% | −11.21% |

One hour of delay did not erase the returns. On the original panel, later exits offset worse entries. These are the first recorded trades in the scheduled hourly buckets. An empty hour moves the order to the next observed bucket, with a six-hour limit and a hard failure if trades would change order. Only ZEC needed this adjustment, always by one hour. The one-hour delay on both sides had no missing execution buckets. No prices were interpolated. Historical executable quotes, available size and actual order latency remain unknown.

### Does a recovery in other coins justify adding size?

For this and the weekly test below, remove BTC as an investment from every comparison. The first group holds ETH, SOL and ZEC. The added group is unchanged. BTC supplies the timing signal. Each asset keeps the cash for any unfilled allocation. Both experiments exit at the next open when BTC falls to or below its average.

| 2022–25, non-BTC assets only | Original three | Added six |
|---|---:|---:|
| Buy immediately at full size | +154.06% | +17.15% |
| Constant weight while BTC is on, matched to confirmation after the fact | +152.54% | +17.85% |
| Add a third on each of the first three days | +126.01% | +21.12% |
| Add a third only after peer confirmation | +137.28% | +26.82% |
| Weekly positive momentum | +132.64% | −5.77% |
| Weekly positive momentum after subtracting BTC exposure | −0.32% | −22.79% |

Buy the first third on the BTC signal. Add the next two thirds on subsequent closes only when the median daily return of all other non-BTC assets is positive. The two qualifying days can be nonconsecutive. Require a full set of peer returns. Keep the current target otherwise. The smaller matched allocation rebalances daily while BTC is on. The stages refer to target weights and include the cost of rebalancing after drift.

Confirmation improved on the automatic three-day ramp in both groups. It lagged an immediate purchase on the original three. On the additional markets it incurred a 58.73% drawdown, lost 8.23% without XRP and lost 21.13% if the October 15, 2024 entry period was skipped. With an extra day's delay it earned just 0.18%. In 2026 both ramps made identical entries, so that sample cannot distinguish them.

### Does independent momentum help?

Each Sunday while BTC is on, select coins with a positive trailing 20-day log return. In the second version, subtract the BTC log return over those 20 days multiplied by the coin's estimated sensitivity to BTC. Estimate sensitivity as sample covariance divided by BTC variance using the preceding 90 daily log returns through Saturday. Wait for Sunday to re-enter after an exit. No short BTC position is involved.

Removing the shared BTC movement hurt both groups in 2022–25. The result reversed in the original three through December 17, 2026, with +12.87% against +6.66% for raw momentum, during a single BTC holding period. Keep the raw version as a control. Neither follow-up earned a positive simultaneous lower bound against any of its controls. The follow-ups use their own seven contrasts per panel, pooled by shared calendar separately from the original screen. The selection of these ideas remains exploratory.

## How the comparison works

**Rules.** Use completed daily UTC closes. Rule 15 requires a close above the asset's 20-day average, that average above its level five days earlier, and 20-day sample volatility of daily simple returns below the 90th percentile of its prior 60 observations. Volatility sizing targets 30% annual volatility with 365 days, capped at full allocation. The combined rule also requires BTC strictly above its own 200-day average. The trailing control scales the local rule by the fraction of its target weights retained by BTC over the latest 180 closes. It reproduces the earlier convention of treating unwarmed BTC dates as off. Hindsight matching uses the full period's ratio separately for each coin and is unsuitable for trading.

| Variation | Decision at each close |
|---|---|
| Entry only | Check BTC at the start of a local trend. Keep resizing until the local trend ends. |
| Exit without re-entry | Also leave when BTC turns off. Wait for a fresh local trend before trying again. |
| Entry buffer | Start above 1.0082 / 0.9918 times the BTC average. Stay while both ordinary conditions hold. This is a fixed round-trip cost hurdle, even in cost stresses. |
| Peer majority | Replace BTC with a strict majority above their own 200-day averages among the other non-BTC assets in that panel. Wait for all peers to warm up. |
| Exception | Allow the local trend despite BTC being off if the asset is above its own 200-day average and up over 90 days. |
| Stagger | Split each coin's capital seven ways. Each part can enter on one weekday while both signals hold. Resize daily, exit on either signal failing and wait for the next eligible weekday. |

**Funding and data.** Fund each asset equally at the start, with no transfers. Begin in cash and allow the last pre-period signal to execute at the first open. Charge changes in actual inventory after price drift, including the final sale at the last close. No leverage, borrowing, cash yield, taxes, minimum sizes or guaranteed fills. The mean exposure and turnover figures average individual accounts. The portfolio return and drawdown use the sum of their daily equity. Dropping a coin removes its funding while keeping the signals fixed. Year omissions remove daily portfolio log increments without reinitializing. A skipped BTC holding period removes both trades and replays the balances.

Kraken USD data come from the October 1, 2026 archive and previously saved daily public API replies with the incomplete candle removed. The early sample warms up from February 2018. Later panels warm up from January 2021, with SOL from June 20, 2021 to preserve the earlier comparison. Every included calendar must be complete. The samples reuse past market cycles and favor surviving listed assets. The added markets extend coverage but share the same BTC history. No sealed or prospective trial was opened.

**Pricing.** The primary case applies the dated Kraken Pro starting taker rate of 80 bp plus a modeled 2 bp each way to all dates. Kraken+ gives no waiver here. The 0, 40 and 110 bp cases are cost sensitivities. The last trade of one day and first of the next can be seconds apart. A next-open fill assumes unusually fast processing. The delayed run executes every signal one open later, including exits. The fee sources and earlier liquidity measurements are in /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md

**Uncertainty.** Use 1,999 paired circular block resamples of 60 consecutive days, seed 20261216. Resample the same dates across all contrasts, divide by each contrast's bootstrap standard error and use the 95th percentile of the maximum absolute standardized deviation. Cover 26 comparisons per panel jointly across the panels sharing a calendar, 52 on each two-panel calendar. This adjustment excludes other windows and past research decisions. The short 2026 sample contains very few blocks. Treat those intervals as rough diagnostics. Multiply mean daily log growth by 365 and 10,000 to express it in annual log basis points.

For the timing check, shift the binary BTC condition through all common calendar offsets. Recompute the per-asset constant multiplier on the trend signal for each offset. In 2022–25, 227 of 1,460 offsets on the original panel and 381 on the added panel matched or beat the combined rule's advantage over this control. For BTC alone, compare to a daily constant target equal to the fraction of invested days. A shifted holding period can split at the sample boundary, so the follow-up also counts schedules with exactly the same number of entries. These overlapping schedules are descriptive checks and cannot supply independent probabilities.

## Research behind the tests

These studies motivate comparisons. None validates this specific 200-day threshold, coin mix or cost model.

- Liu and Tsyvinski's 2018 paper finds BTC momentum over one to four weeks in its historical sample (Table 14). This motivates the local momentum control. https://red-files-public.s3.amazonaws.com/meetpapers/2019/paper_160.pdf
- Liu, Tsyvinski and Wu identify market, size and momentum factors in cryptocurrency returns. This motivates comparing the BTC switch with a peer signal. https://ideas.repec.org/p/nbr/nberwo/25882.html
- Demir and coauthors find stronger short-run effects of BTC declines on ETH, XRP and LTC in July 2015–March 2019. This motivates checking exits separately from entries. https://pure.hud.ac.uk/ws/files/28387332/Manuscript8143.pdf
- Sifat and coauthors report mixed, largely bidirectional BTC–ETH lead-lag findings. A BTC signal could simply summarize contemporaneous market conditions. https://ideas.repec.org/a/eee/riibaf/v50y2019icp306-321.html
- Novy-Marx and Velikov study how separate entry and retention criteria affect trading costs in equities. The entry buffer tests whether the idea transfers to this setting. https://ideas.repec.org/p/nbr/nberwo/20721.html
- Hudson and Urquhart report negative out-of-sample results on both Bitcoin price series for the selected rules, alongside positive results elsewhere (section 6.5, Table 9). This motivates the earlier period and additional markets. https://link.springer.com/content/pdf/10.1007/s10479-019-03357-1.pdf

## Three ideas for independent data

The historical tests above inform these proposals. Leave the existing sealed trials intact and record the scoring rules before seeing additional outcomes.

1. **Test the first executable quote.** Observe both sides of a fixed-size order at 1 second, 1 minute and 15 minutes after each BTC signal. Use displayed depth, allow partial fills and keep missing quotes in the denominator. Compare to a fixed 15-minute delay and to cash. Stop if the apparent advantage requires a trade price unavailable at the first usable quote.
2. **Spend a fixed risk budget per BTC recovery.** Size the initial basket so a repeat of its worst five-day loss over the preceding year would cost 1% of total capital, capped at full allocation. Let unused cash sit idle until BTC switches off. Compare to the same allocation based on trailing volatility and to a constant capital fraction. Reject if drawdown or the loss after missing the best recovery remains worse than either control.
3. **Test whether execution improves as liquidity returns.** Split the first order in half. Release the second half only after the quoted cost of crossing the book returns to its own prior 30-day median for the same UTC hour, with a 24-hour expiry. Always honor exits. Compare to an unconditional two-step order and to half size throughout. Count opportunity costs on missed trades and reject if the savings disappear after realistic latency.

Require positive net results and simultaneous lower bounds above +200 annual log bp versus relevant controls on independent data, with no worse drawdown. Preserve rejected attempts, costs, timestamps and missing quotes. Count independent BTC holding periods explicitly.

## Reproduction

The 14 additional pinned byte ranges and digests (six daily and eight hourly) are in /Users/mitch/dev/solmargintrader/research/results/btc_filter_sources.json and the complete numerical record is in /Users/mitch/dev/solmargintrader/research/results/btc_filter.json

The first two commands after changing directories verify or download the pinned archive members and reproduce the five archive-only panels. The last replay also checks the four previously saved public API responses for October–December. All unit tests use local fixtures and committed results.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.btc_filter --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.btc_filter --check
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.btc_filter --extension /Users/mitch/Downloads/Kraken-2026-12-17-inputs.zip --check
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m unittest research.tests.test_opportunity_btc_rules research.tests.test_opportunity_btc_filter
```
