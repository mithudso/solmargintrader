# Six follow-up experiments on Kraken spot grids

Version 1.0.0 · December 19, 2026

**No tested grid earned a recommendation for funded trading.** Across 9,600 settings, 15 passed the development screen and seven passed the later screen. The sets had no overlap. Removing the additional requirement to improve on the original grid still left zero in common. Both windows had been examined before this study, including for the choice of BCH and LINK. The results are exploratory.

For the goal of trading multiple times per day, 386 baseline accounts and 116 stress accounts averaged at least two fills a day in the later window. All 502 lost money after fees and the final inventory mark. The best in each group lost 4.32% and 2.87% respectively. These counts include the reference grid. Partial executions count as fills. A round trip can take several fills.

## Decisions after the tests

- A one-week trend filter is the strongest candidate for a fresh paper test of the mechanism. In the later baseline, 148 of 1,056 settings were positive, compared with 71 on the original grid. Only 19 trend settings beat cash and matched hold on unadjusted marks across all four scenarios. The development choice lost 14.31% in the later baseline. Selecting one of the 19 now would reuse the evaluation results.
- Inventory sizing improved returns and reduced drawdown together in 733 later baseline comparisons. Only 166 achieved both in every scenario. The typical later baseline account still lost 20.26%. This is a possible risk control.
- Larger reserves reduced losses in the weak later market. With 80% cash, the median paired improvement was 19.66 percentage points. After subtracting the change in a hold account with the same reserve the median change was **−2.90 points**. At 20%, 40% and 60% the corresponding changes were −0.28, −1.15 and −2.04 points. The apparent improvement was explained in large part by the cash.
- Widening bids with volatility left only 34 settings with both higher returns and smaller drawdowns in all four scenarios. Pooling produced 290 later baseline and 6,112 stress sales from small balances, but zero settings improved both metrics consistently. A freed slot can increase risk.
- Each of the five earlier settings beat cash and hold in all scenarios on only its coin of origin. None transferred to the other eight coins or the equal BCH/LINK account by that criterion. None of the 96 two-coin settings cleared the full screen in either window.

## What happened to the development choices

Each row is a separate $2,500 account evaluated from January 1, 2025 through September 30, 2026. Returns include fees and inventory at the final hourly mark. No strategy liquidates at the end. Drawdown is the largest hourly decline from a prior equity peak.

| Rule | Coin | Bid gap / sell markup | Base equity | Base return | Stress return | Base drawdown | Base fees |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | BCH | 1% / 1% | $2,409.09 | −3.64% | +1.29% | 16.66% | $68.04 |
| Inventory | BCH | 0.25% / 0.81% | $2,172.64 | −13.09% | −0.04% | 26.34% | $239.59 |
| Trend | LTC | 5% / 1.25% | $2,142.33 | −14.31% | −3.90% | 34.98% | $175.54 |
| 40% reserve | BCH | 0.50% / 1% | $2,435.18 | −2.59% | +0.33% | 14.06% | $140.80 |

The 40% reserve choice realized $133.54 but lost $198.37 on open purchases in the baseline. Under stress it completed only eight cycles. Its small positive stress return depended on much less trading. The stress model can improve results by preventing entries. It does not give a lower bound on profit.

## Results by experiment

Each row includes 1,056 settings, except the two-coin account with 96. Medians describe separate simulated accounts. The last two columns count settings that passed both fill models in each time period, before selecting a single setting per row.

| Rule | Later base median | Later stress median | Later base median drawdown | Later base median fees | Development pass | Later pass |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | −26.07% | −9.78% | 48.66% | $188.56 | 1 | 1 |
| Inventory sizing | −20.26% | −7.20% | 37.31% | $153.44 | 2 | 0 |
| One-week filter | −24.54% | −9.15% | 44.57% | $156.65 | 4 | 6 |
| Volatility spacing | −25.35% | −10.87% | 47.24% | $188.38 | 0 | 0 |
| Residual pool | −26.49% | −11.54% | 49.86% | $200.30 | 0 | 0 |
| 20% reserve | −23.63% | −8.99% | 44.62% | $176.14 | 0 | 0 |
| 40% reserve | −18.17% | −7.22% | 34.47% | $141.32 | 8 | 0 |
| 60% reserve | −12.28% | −4.69% | 23.54% | $105.06 | 0 | 0 |
| 80% reserve | −6.38% | −2.40% | 12.14% | $62.09 | 0 | 0 |
| BCH and LINK | −10.48% | −3.74% | 33.88% | $276.71 | 0 | 0 |

## Rule definitions and reasons for testing

The source review supplies the mechanisms below. All numerical settings are study choices. The six research records have 56 single-source claims covering 50 distinct statements. Independent review checked 58 exact quotations against 22 snapshots. Single-source support carries low confidence under the library rules. The earlier replay supplies context for this design and cannot independently confirm it.

1. **Inventory sizing.** Market making exposes a trader to accumulated inventory. Multiply available funds for each new bid by the number of free slots divided by three, using occupancy before that hour. Test whether it protects cash. A tiny lot and a full lot occupy one slot each.
2. **Trend gate.** Reported time-series momentum and cross-sectional momentum concern different trades. Test entry timing by requiring the last close to exceed the mean of the last 168 consecutive completed hourly closes, including that close. Missing bars restart the warm-up. Asks remain available.
3. **Volatility spacing.** Very tight grids suffer fees and wide grids can be inactive. Use 1.5 times the population standard deviation of the last 24 simple hourly returns, rounded up in basis points. Clamp to one to three times the configured gap. Require 25 consecutive closes. Change only bid spacing. Each existing lot retains its sale floor.
4. **Residual pooling.** Orders must clear base and cost minimums. Detach unsellable fragments into a coin-specific pool while charging their basis against their original slot. Preserve age, quantity and the highest applicable sale floor. A new bid must still be funded. A transfer creates neither a sale nor new money.
5. **Cash reserves.** Compare $500, $1,000, $1,500 and $2,000 held back with $250 in the original grid. Give each hold comparison exactly the corresponding reserve. Report changes in return over the original grid and changes after subtracting the shift in hold return.
6. **BCH and LINK.** Test the entire parameter surface on a common two-coin account with equal starting allocations. The comparison uses the mean of two separate full-size accounts, including their individual drawdowns. This mean cannot measure the drawdown of a blended path. Recheck BCH gaps and targets of 25/500, 150/500, 200/125 and 200/150 bp and LINK 200/300 bp across all nine single assets and the pair. Prior selection used both windows.

## Common protocol

The experiment registered 38,400 grid paths, 224 reserve-matched holds and two cash controls before replay. Each change is tested separately. The 4,270 common reference and control paths matched every previously exported field. The independent accounting code reconciled 10,629,271 fills. The audit checks recorded trades, prices, signals, funding, fees, lots and equity. It cannot detect every possible omitted order.

- Development ran January 2022 through December 2024. The later period ran January 2025 through September 2026. Each starts flat with zero prior volume. No leverage, short selling, deposits, interest or forced exits. The universe includes BTC, ETH, SOL, ADA, BCH, DOT, LINK, LTC and XRP against USD, the first three together and all nine together. ZEC had 1,188 missing hours. Available histories introduce survivorship bias.
- For the nine primary coins 49 development and 16 later clock hours lacked at least one bar. A coin needs the current and previous bar to trade. The last valid mark carries forward for valuation. Missing bars never generate fills.
- Gap choices are 25, 50, 75, 100, 150, 200, 300 and 500 bp. Sale markups are 25, 50, 60, 75, 80, 81, 100, 125, 150, 200, 300 and 500 bp. One basis point equals 0.01%. Three geometric bids share each coin's allocation equally. The anchor can move only when flat. Asks use the higher of the lot target and 15 bp above the last close. Holds accumulate with maker bids 15 bp below the last close.
- Both sides use hourly post-only limits. A quote crossing the opening trade is rejected. Base requires a move strictly through the limit plus 5 bp and caps fills at 1% of hourly volume. Stress uses 20 bp, 0.1% of volume and at most half the original leg. Candles cannot prove the spread, queue priority, liquidity at the limit or actual fills.
- The December 2026 Kraken Pro schedule and pair constraints are scenarios applied to earlier prices. Kraken+ gives no Pro waiver. The highest qualifying tier uses prior filled spot volume over 720 hours or modeled eligible equity. Both buys and sales count. No outside trading is assumed. The first six maker fees are 0.40%, 0.30%, 0.22%, 0.20%, 0.15% and 0.12% at volume thresholds of $0, $2,500, $10,000, $25,000, $50,000 and $100,000. Baseline reference accounts had a median peak of Tier 4 in the later period. The chosen 40% reserve grid peaked at Tier 3 and paid an effective 0.3071% on turnover. Its stress counterpart stayed in Tier 1. A peak tier is temporary.
- Each model must beat cash and matched hold after subtracting 1% of each account's open inventory value. Also require fresh marks, at least 30 cycles, at most 25% drawdown, two positive calendar segments and a strict majority of adjacent gap and target settings profitable before the haircut. Interventions must improve marked return without higher drawdown versus their reference. For each rule select at most one development survivor by largest worst excess over controls, then smallest worst drawdown, then ID. Freeze before the later replay. No replacement. Frequency is reported separately. Multiple comparisons, correlated cells and previously inspected periods preclude a claim of statistical confirmation.

## Supplemental exposure checks

These tests followed the primary replay and did not change the selection.

- Signed movement from a fill to the next hourly close averaged −10.72 bp before fees across 10,626,453 measurable grid fills. Buy fills benefit from rising prices and sales benefit from falling prices. All 40 treatment, window and model groups had adverse means. Repeated accounts share market observations.
- At 0%, 1% and 5% inventory discounts, 4,144, 4,118 and 4,165 grid paths beat both controls. Only 3,613 did so at every discount. Hold can carry more inventory and take a larger haircut. These marks are hypothetical values. No executable liquidation price is known.
- Of 7,296 multi-coin grid paths, 7,229 bought at least two coins in one hour at some point. Peak joint hourly purchases including fees reached $2,247.76. All reserves held even when charging every buy before any sales for that hour. Separate slot allocations constrain what can compete for capital.

## Sources and reproducibility

SKaaS repository `research` · family key `kraken-grid-followups-2026-12-19` · research run `run:cb97e1a536c3723203b03956845b901adbbe25edef894266bd3979058ad179e4`. The family record links all six reports and exact compiled sources. No live or forward account changed.

https://www.kraken.com/pro/fees

https://www.kraken.com/app/kraken-plus

https://support.kraken.com/articles/360001389303-overview-of-cryptocurrency-minimums

https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data

https://arxiv.org/abs/1105.3115

https://arxiv.org/abs/2502.18625

https://www.nber.org/papers/w22208

https://raw.githubusercontent.com/mithudso/solmargintrader/7cc34061cc19a7ed313b4a8220970f06a5e529db/docs/KRAKEN-GRID-RESULTS.md

Local interactive comparison, account table and evidence archive

- /Users/mitch/Downloads/Kraken-grid-followups-20261219.html
- /Users/mitch/Downloads/Kraken-grid-followups-20261219.csv
- /Users/mitch/Downloads/Kraken-grid-followups-20261219.zip

The archive retains the registration, protocol and input hashes, development lock, both screens, account data, fill logs, daily paths, trial ledger, audit, exposure analysis and interactive report. The original market download stays separate. Reproduction requires the research Python environment, C++17 and both pinned inputs. The output directory must be new.

```sh
cd /Users/mitch/dev/solmargintrader
out="$(mktemp -d /private/tmp/kraken-grid.XXXXXXXX)"
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_followups --archive /Users/mitch/Downloads/Kraken-BTC-filter-2026-12-17.zip --prior /Users/mitch/Downloads/Kraken-grid-20261219.csv --out "$out/replay" --workers 6 &&
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_exposure --study "$out/replay" --out "$out/exposure.json"
```

Run the offline contract and corruption tests

```sh
cd /Users/mitch/dev/solmargintrader && /Users/mitch/.venvs/solmargin-research/bin/python -m unittest discover -s research/tests -p 'test_opportunity_kraken_grid*.py' -q
```
