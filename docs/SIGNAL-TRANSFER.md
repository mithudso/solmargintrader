# Do the eight trading signals survive additional controls?

**Keep the strategies on paper.** The original BTC filter still deserves a forward comparison with a simple gap threshold. The five short trades add little evidence for reversing rejected trades. All three hourly rules lost money across the eight additional markets. The spot takeover rule repeated the momentum decisions in both added years.

These are cumulative historical scenarios. Cash earns zero. The primary cost is 82 basis points (0.82%) per side, including on turnover, carried over for comparison. It is an assumption. Historical bars lack receipt times and executable quotes at size. No sealed trial or trading system was changed.

## 2. Would shorting the rejected periods have worked?

The test uses every upward cross of BTC's 200-day mean, starting in cash. A rejection occurs if any of the next seven hypothetical flat closes would leave BTC at or below the updated mean. This uses the old observations dropping out of the window. Only information available at the signal enters the decision. The first actual return to or below the mean ends the spell. Enter and exit at subsequent daily opens and liquidate at the last open of each panel.

The control asks how far the initial BTC close is above the mean. At each cross, use all earlier crossings to fit a threshold that most closely matches the number the original rule accepted. Choose the lower threshold in a tie. There are no returns in this fit. The main calibration begins on December 26, 2014, immediately after the last missing day in the Kraken BTC series. It has 19 earlier crossings before the first trade. A sensitivity starts the input in 2021 as in the earlier screen.

| Nine-coin basket, 2022–25 | Rejections out of 16 | Long and otherwise cash | Short rejections only | Long and short |
|---|---:|---:|---:|---:|
| Seven flat closes | 5 | +106.31% | +5.78% | +118.23% |
| Initial gap, expanding history | 4 | +98.95% | +5.74% | +110.38% |
| Initial gap, expanding from 2021 | 2 | +80.61% | +5.78% | +91.04% |
| Five smallest gaps, hindsight only | 5 | +105.59% | +5.60% | +117.10% |

The main control disagreed just once, on October 19, 2025. Staying in cash avoided a 3.57% long loss. The modeled short earned just **0.033%** over those three days. The most profitable short contributed 5.07% by itself. Removing it leaves +0.67% across the other four, falling to −2.64% when the four-hour financing assumption doubles. January–September 2026 had one accepted crossing and no rejected trades.

Longs rebalance daily. Shorts start at one times equity split equally by value across nine fixed quantities. Proceeds remain restricted. Charge 2 bp of opening notional upfront and every four hours, plus 82 bp on the opening and repurchase values. Stop any selection if a mark consumes its modeled equity. Borrow access, liquidation thresholds, intraday losses and actual financing are unknown. Risk could be substantially worse.

### How special were the five periods?

The five positions occupied 30 days. The historical comparison enumerates every choice of five out of 16 whole spells. Each starts and ends flat, and the actual selection reproduces the continuous replay. Duration is known only afterward.

| Short selections | Total | Equity exhausted | Better than the original | Tied | Worse with equity remaining |
|---|---:|---:|---:|---:|---:|
| Any five | 4,368 | 3,081 | 232 | 1 | 1,054 |
| Five totaling 30 days | 36 | 0 | 18 | 1 | 17 |

Three prolonged rallies exhausted the modeled short capital individually. Every selection containing one of them failed. The median of the 36 duration matches was **+5.87%**, slightly above the original +5.78%. Every one included the same 21-day July 2024 position. Overlap, exposure and selection after seeing losses rule out interpreting these ranks as probabilities or significance tests.

## 1, 4 and 5. Transfer beyond SOL

Start with one eighth of capital in each of ETH, ZEC, ADA, BCH, DOT, LINK, LTC and XRP on Kraken. Each allocation waits in cash between trades. Gains stay with that asset. Use the same BTC events, fixed rules and fourth-quarter 2021 warm-up as the SOL screen. Start each panel flat. Group contemporaneous exposures by combining wealth before resampling daily returns. The early panel lacks 21 BTC hours and 1,188 ZEC hours.

| Signal and control | 2022–25 net | Jan–Sep 2026 net |
|---|---:|---:|
| 1. Relative strength through BTC fall and recovery | −22.28% | −0.28% |
| Final relative strength alone | −46.34% | −5.28% |
| 4. Smaller damage on second selloff | −26.29% | −2.07% |
| Current resilience alone | −0.91% | −0.56% |
| 5. Exit after protection fails | −93.67% | −25.52% |
| Unmodified trend exit | −91.04% | −35.85% |

All eight markets lost money on each candidate in 2022–25. The first idea made 83 entries across 38 distinct fill hours and later seven across two hours. These are clustered events. The later advantage of the defensive exit disappears when ZEC is omitted, leaving −54.73% against −54.71% for trend. For the earlier period that exit made +34.43% before costs, but 1,792 entries across the eight allocations made friction decisive.

The saved results include an extra bar of delay, 110 bp per side, trailing stops, the strongest market removed, and 20,000 paired circular 28-day block draws. The 18 pooled contrasts plus 24 premium comparisons use 0.05% and 99.95% quantiles, allowing up to 50 contrasts within this follow-up. Dependence, previous trials and the tiny event counts still limit inference.

## 3. Leadership and the combined strategy

The original test requires six of nine peers above their 20-day average both now and three days ago. All eight early dates and all three later dates retained at least five names. No low-retention comparison exists.

The exploratory comparison broadens both counts to one through eight. With counts a and b, independent uniformly sampled memberships would retain a × b / 9 names on average. The actual windows overlap. Use this value only to split positive excess retention from the rest. Match both counts, BTC trend and 20-day volatility within 0.5 percentage points. Pair disjoint seven-day return windows without replacement. Use the next open and equal starting weights.

| Window | Dates above reference | Pairs | Positive differences | Mean difference | Without best pair |
|---|---:|---:|---:|---:|---:|
| 2022–25 | 700 of 737 | 18 | 8 | −0.11 pp | −1.38 pp |
| Jan–Sep 2026 | 126 of 139 | 5 | 3 | −1.12 pp | −2.67 pp |

Differences are higher retention minus matched control in percentage points. Matching is a retrospective comparison. The original SOL combination had zero opportunities. Testing all nine assets as substitutes produced 90 entries at 39 distinct decision times, 48 during durable BTC spells and one with recent leadership. That one was LINK on November 21, 2023 at 16:00 UTC. In the later window none of seven entries passed durability. There is no observed liquidity decision for the LINK candidate and no combined return estimate.

## 6 and 7. Exits at size and agreement across pools

The offline quote replay walks complete bid and ask levels at the stated size. For idea 6 it compares the sale price at full and one-tenth size, using the previous 168 hourly observations and earlier eligible breakouts for calibration. For idea 7 it checks every hop on synchronized routes, including shared intermediates. A Jupiter AMM key may name a program. The supplier must resolve actual pool accounts first. The replay checks the supplied identities and cannot establish independence of liquidity providers.

The available first-day snapshots and aggregate derivatives depth cannot establish a continuous week of executable spot depth. No synchronized historical route panel was available. Synthetic captures verify behavior for ideas 6–8, including stale fields, incomplete size and missing fills. They supply no estimate of profitability. A missed entry stays cash. An unresolved exit counts as a full loss in the conservative opportunity bound.

## 8. Does spot takeover beat momentum?

The input consists of 730 daily SOLUSDT open-interest archives and 48 monthly spot and perpetual candle archives verified against Binance SHA-256 checksums. Observe open interest at the start of the closing five-minute bar. Wait another five minutes after confirmation, then hold spot for four hours. Use the same premium compression, spot rise and perpetual retention tests as in the original 2024 study. The historical archive lacks arrival timestamps.

| Calendar year | Jumps | Compressions | Trades | Gross | 10 bp per side | 10 bp without best | 82 bp per side |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023 | 93 | 71 | 5 | +2.84% | +1.82% | −6.82% | −5.25% |
| 2025 | 45 | 35 | 4 | +5.05% | +4.22% | −2.57% | −1.62% |

All nine entries coincided with spot momentum after compression. The original 2024 screen also matched all six entries. Requiring the perpetual to retain its gain made no difference on any of these 15 decisions. The original year returned −3.55% at 82 bp per side.

Of 105,120 cuts per year, 2023 lacked 16 spot bars and had 36 unusable open-interest values including 20 missing. For 2025 those counts were zero, 27 and three. No interpolation. Using five-minute older open interest changed net results to +3.96% and −6.90%. Removing the rising-interest requirement but retaining the validity check gave −7.63% and −1.32%. Each change rebuilds the event clock. These results include changes in which jumps qualify.

## Reproduction and next decision

The next useful test records future BTC crossovers where the two filters disagree, with tradeable quotes, financing and availability for the whole basket. Until those observations exist, cash remains the control for rejected periods. Do not retune the rules on these histories.

The original definitions and prior studies are in the following documents.

- /Users/mitch/dev/solmargintrader/docs/TRADING-SIGNAL-IDEAS.md
- /Users/mitch/dev/solmargintrader/docs/SIGNAL-EXPERIMENTS.md
- /Users/mitch/dev/solmargintrader/docs/REJECTED-SHORTS.md

The exact inputs and outputs are recorded in /Users/mitch/dev/solmargintrader/research/results/signal_transfer_sources.json and /Users/mitch/dev/solmargintrader/research/results/signal_transfer.json

Run the two fetch commands only to populate or verify the public data cache. The check and fixture tests are offline.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.btc_filter --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m research.opportunities.signal_transfer --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m research.opportunities.signal_transfer --check
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m unittest research.tests.test_opportunity_{leadership_transfer,quote_tape,shock_transfer,signal_transfer}
```

The complete input schema is in /Users/mitch/dev/solmargintrader/research/opportunities/quote_tape.py and its command help. Each example emits one synthetic event.

```sh
cd /Users/mitch/dev/solmargintrader
set -eo pipefail
for i in 6 7 8; do
 /Users/mitch/.venvs/solmargin-research/bin/python -W error -m research.tests.test_opportunity_quote_tape --fixture "$i" | /Users/mitch/.venvs/solmargin-research/bin/python -W error -m research.opportunities.quote_tape - | /Users/mitch/.venvs/solmargin-research/bin/python -c 'import sys,json; r=json.load(sys.stdin); print(r["method"]["concept"],r["method"]["synthetic"],r["status"],len(r["replay"]["events"]));assert r["method"]["synthetic"] and r["replay"]["events"]'
done
```
