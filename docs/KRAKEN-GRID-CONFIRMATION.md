# Kraken paper grids with a weekly trend filter and inventory sizing

Version 1.0.0 · December 19, 2026

**No combined setting stayed profitable and beat both individual rules across all four historical scenarios.** The two rules reduced the typical later drawdown and fees. That improvement fell short of the goal of profitable multiple trades per day. Keep the comparison in paper accounts.

## What changed

The earlier study tested each rule separately. The new study ran the original grid, the trend filter alone, inventory sizing alone and both together on the same markets and clock. It also defines a prospective paper comparison at three settings fixed by the earlier study. No trading keys, order endpoints, margin or live balances are involved.

| Later baseline, Jan 2025 through Sep 2026 | Positive out of 1,056 | Median return | Median peak drawdown | Median fees | At least two fills per day |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 71 | −26.07% | 48.66% | $188.56 | 43 |
| Weekly filter | 148 | −24.54% | 44.57% | $156.65 | 25 |
| Inventory sizing | 66 | −20.26% | 37.31% | $153.44 | 45 |
| Both rules | 128 | −20.26% | 35.98% | $132.35 | 19 |

Every later baseline grid reaching that frequency lost money. Under the later stress model zero combined accounts reached the frequency. In development one combined broad-basket baseline account with a 5% bid gap and 0.60% target made 3.01% at 2.07 fills per day. Partial executions count as fills. A completed cycle needs an entry and its exit.

### Separating interaction from profit

For each setting in each scenario, subtract the sizing-only return and the trend-only return from the combined return, then add the original return. The result in percentage points measures how much the effect of either rule changes when the other rule is enabled. For example, if the four returns are −20% original, −18% trend, −17% sizing and −13% combined, the interaction is +2 points. The account still lost 13%.

The median interaction was +0.08 points in the later baseline and −0.04 under later stress. Comparisons below require the identical setting to meet a condition in every window and fill model.

| Condition across all four scenarios | Combined settings |
| --- | ---: |
| Positive account return | 50 |
| Beat cash and reserve-matched hold before discounts | 19 |
| Beat both individual rules on return | 30 |
| Beat both individual rules without increasing drawdown against either | 15 |
| Positive interaction | 78 |
| Positive return and beat both individual rules | **0** |
| Positive return and positive interaction | **0** |

The combined rule passed the original two-model risk screen at 19 development settings and ten later settings. Zero passed in both windows. No other arm had a repeat survivor. The historical windows and coins were previously examined. Shared observations, many dependent trials, historical market selection and model assumptions limit inference. The interaction describes the simulated outcomes and does not establish causation.

### Three settings for the prospective comparison

These are the previous development selections for the original, inventory and trend experiments respectively. All four rules run on all three settings without reselection. The table shows the historical later period only.

| Coin · gap / sell markup | Original base | Inventory base | Trend base | Combined base | Combined stress |
| --- | ---: | ---: | ---: | ---: | ---: |
| BCH · 1% / 1% | −3.64% | +2.48% | +4.74% | −0.96% | +0.28% |
| BCH · 0.25% / 0.81% | −16.80% | −13.09% | −18.84% | +0.37% | −0.03% |
| LTC · 5% / 1.25% | +4.71% | −1.28% | −14.31% | −7.99% | −1.86% |

The combined BCH 0.25% / 0.81% account made $124.36 on closed purchases, lost $114.99 on remaining inventory and ended at $2,509.37 after fees. It paid $190.59 in maker fees at an effective 0.2825% of filled turnover and peaked at Tier 4. The stricter simulation reached only Tier 1 and ended at $2,499.34.

## Experimental contract

- The registration enumerates 1,056 settings from nine USD coins and two baskets, eight spacings and twelve sale targets. Across four rules, two models and two periods this yields 16,896 grids plus 44 hold controls and two cash accounts. All 12,718 common accounts reproduced every comparable field in the prior study. The audit reconciled 4,478,645 fills. A second replay reproduced the account, screen, contrast, registration and audit hashes exactly.
- Each account begins at $2,500 with no prior turnover. A grid keeps $250 in cash and splits the rest among three geometric bid levels per coin. The trend rule requires the last completed close above the inclusive mean of 168 consecutive completed closes. Gaps restart the warm-up. The inventory rule multiplies bid funds by the number of empty slots divided by three. Occupancy is measured before that hour. A flat grid can fill three bids before sizing responds. A partial fill occupies one slot. Neither rule changes the lot's target.
- Orders are post-only limits valid for one hour. Reject opening crosses. Base requires more than 5 bp of penetration and caps participation at 1% of volume. Stress requires more than 20 bp, a 0.1% cap and at most half an original leg. When buy and sell orders coexist they share a volume budget. Suppressing bids can therefore change sale capacity. Candles cannot reveal queue priority or execution certainty.
- December 2026 Kraken Pro terms apply throughout. Both sides pay the modeled maker fee from prior 720-hour filled USD turnover and eligible marked equity. No outside trades or Kraken+ Pro waiver are assumed. Tier 1 starts at 0.40%. The first spot volume thresholds are $2,500 at 0.30%, $10,000 at 0.22% and $25,000 at 0.20%. Reduced turnover can make later fills more expensive. Terminal equity includes the marked value of unsold coins. No forced end sale.
- Development runs from January 2022 through December 2024. The later replay covers January 2025 through September 2026. Historical periods reset all balances and start without signal history to reproduce the previous design. The historical screen requires both models to beat cash and the corresponding hold after discounting each account's open inventory by 1%, fresh marks, at least 30 completed cycles, two positive calendar segments, at most 25% drawdown and a strict majority of profitable adjacent parameter settings.

## Forward paper protocol

The collector has its own registration, stored public candles and dashboard. It never changes the existing Kraken paper walk. An independent user LaunchAgent polls every 15 minutes while logged in. A loaded job is normally idle between polls. The latest observations can be read offline.

- Register before the next full UTC hour. Initialize the signal from the 168 hours preceding that boundary. At registration 167 are already closed. The current unfinished candle cannot join the seed until it closes. Historical seed hours contribute zero fills, fees, tier credit or account returns. The first measured account hour must start after registration.
- Run 24 independent grid accounts, four maker-entry holds and one cash account for 2,160 hours. Both fill models share the public clock. Each step appends newly closed candles and deterministically replays the registered prefix. This is a prospective candle simulation. Delayed observations can be recovered within the public OHLC window. A gap never creates an execution. A changed frozen candle, excessive outage or code mismatch prevents extension. The dashboard warns about stale updates. Keep the original state for diagnosis.
- No ranking or replacement during collection. The final comparison is inconclusive if a candle is missing. With complete data the forward criteria require beating cash and matched hold after the 1% discounts, at most 25% drawdown, 30 cycles and two fills per day on average in both models. Changes must improve on the original net return without increasing drawdown. The combination must also clear that test against each standalone rule. The 90-day design omits historical calendar-year and neighboring-grid criteria. This is a separate prospective screen. Passing does not enable trading.
- An offline 90-day mechanics check used archived bars and split downloads. It preserved all 2,160 clock hours, 90 daily marks per account and 855 simulated fills. These observations have no weight in the new forward comparison.

Dashboard and status

/Users/mitch/.local/share/solmargintrader/kraken-grid-paper/index.html

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_grid_paper status
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_grid_service status
```

The following first-time setup uses an unused private state directory. Initialization refuses to replace a registered study.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_grid_paper init &&
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_grid_service install
```

The service uninstall command stops only this collector and preserves all observations.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_grid_service uninstall
```

## Historical outputs and reproduction

- /Users/mitch/Downloads/Kraken-grid-factorial-20261219.html
- /Users/mitch/Downloads/Kraken-grid-factorial-20261219.csv
- /Users/mitch/Downloads/Kraken-grid-factorial-20261219.zip

The archive contains the registration, exact input hashes, account and contrast tables, screen results, simulated fills, daily marks, retained trials and audit. The pinned market history and previous account export are separate inputs.

```sh
cd /Users/mitch/dev/solmargintrader
out="$(mktemp -d /private/tmp/kraken-comparison.XXXXXXXX)"
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_factorial --archive /Users/mitch/Downloads/Kraken-BTC-filter-2026-12-17.zip --prior /Users/mitch/Downloads/Kraken-grid-followups-20261219.csv --out "$out/study" --workers 6 &&
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_factorial_report --study "$out/study" --out "$out/compare.html"
```

Verify the grid tests offline.

```sh
cd /Users/mitch/dev/solmargintrader && /Users/mitch/.venvs/solmargin-research/bin/python -m unittest discover -s research/tests -p 'test_opportunity_kraken_grid*.py' -q
```

## Evidence

SKaaS repository `research` · family key `kraken-grid-confirmation-2026-12-19` · run `run:10b5225570ef336d0abbd245d78e33450ec4d90741b816e6f5568af1e2b83830`

The three study notes cover bid timing, inventory attribution and their interaction. Independently verified source attributions include 33 claims with 31 distinct statements against 21 cited snapshots. Each has single-source support and low confidence under the library's rule. Results in this report come from the simulation. Neither published momentum research nor a different venue's maker experiment establishes a Kraken execution edge.

https://docs.kraken.com/api-reference/market-data/get-ohlc-data

https://docs.kraken.com/api-reference/market-data/get-server-time

https://www.kraken.com/pro/fees

https://www.itl.nist.gov/div898/handbook/pri/section3/pri333.htm

https://www.itl.nist.gov/div898/handbook/pri/section5/pri595.htm

https://www.nber.org/papers/w24877

https://arxiv.org/abs/1105.3115

https://arxiv.org/abs/2502.18625

https://raw.githubusercontent.com/mithudso/solmargintrader/bf1f1a366fad33dc35e512aa6b7dd94417bd3fcb/docs/KRAKEN-GRID-FOLLOWUPS.md
