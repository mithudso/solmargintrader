# Kraken maker-only grid results

Version 1.0.0 · December 19, 2026 · First completed hourly replay

**No setting passed both periods.** The only development finalist, BCH/USD with 1% spacing and a 1% sell target, finished the later baseline at **$2,409.09**. The $2,500 account made $124.86 on matched sales after costs and lost $215.77 on unsold inventory. Its stricter fill model ended at $2,532.28 with all three slots occupied by small residuals.

For the multiple-trades-a-day goal, 43 primary settings averaged at least two fills per calendar day in the later baseline. All lost money, ranging from −39.94% to −23.91%. Their median return was −31.74%, their median fee bill was $291.44 and their median effective maker fee was 0.2435%. Eleven settings achieved that pace under both execution models. None earned a positive return under both. A partial fill counts toward frequency. Several fills can belong to one cycle.

## What was tested

The machine-readable registration matched the original 6,986-case export byte for byte. There were 1,056 primary combinations, 96 ZEC sensitivities, three fill models and two independent starting dates. The 6,912 grid accounts had 72 maker-entry hold comparisons and two cash controls. All used $2,500 starting equity. All market orders and forced liquidations were excluded. The full rules and archived market sources are in the design.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-MAKER-GRID.md

- Development covered January 2022 through December 2024. The screen chose the sole survivor before the later simulation. The later accounts started fresh on January 1, 2025 and ran through September 30, 2026. Both spans have been studied previously. This limits claims of independent validation.
- Hourly orders expire after one hour. Limits must rest relative to the opening trade and prices must move strictly through them. Base requires 5 bp penetration and caps fills at 1% of the hourly market volume. Stress requires 20 bp penetration and caps them at half the original leg and 0.1% of volume. The optimistic comparison requires any strict penetration. These are proxies for execution. Candles cannot establish the spread, queue position or available size at a price.
- Both sides pay the modeled rolling Kraken Pro maker rate. Kraken+ contributes no waiver. A $250 reserve stays in cash. Each grid has three slots per coin. Each holds a filled lot until fully sold, including any amount too small for a new order. The anchor can reset only when that market is flat.
- The archive provides 41,616 UTC hours. Both a valid bar and a valid preceding close are required to trade. The study omits the later mixed-cadence data. The choice of ten markets based on available archives entails survivorship bias. Prices and volume are historical. The fee schedule and order constraints are December 2026 snapshots.

## Where the finalist's money went

All changes are cumulative. Fees are already included. Ending equity equals cash plus the final value of open inventory. The screening haircut subtracts 1% of the open mark without creating a sale.

| Period and model | Equity | Return | Matched hold | Drawdown | Fees | Fills | Completed cycles |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2022–24 base | $2,615.26 | +4.61% | −2.36% | 23.40% | $200.19 | 175 | 81 |
| 2022–24 stress | $2,594.11 | +3.76% | +3.94% | 2.59% | $53.09 | 167 | 41 |
| 2025–Sep 2026 optimistic | $2,408.79 | −3.65% | −28.09% | 16.66% | $67.81 | 87 | 26 |
| 2025–Sep 2026 base | $2,409.09 | −3.64% | −28.09% | 16.66% | $68.04 | 84 | 25 |
| 2025–Sep 2026 stress | $2,532.28 | +1.29% | −29.16% | 2.79% | $26.41 | 136 | 35 |

**The development stress pass depended on the specified haircut.** Unadjusted hold finished $4.43 ahead. Applying the same 1% discount to each account's open inventory left the grid at $2,594.05 versus $2,575.05 for hold. The hold account carried far more inventory.

In the later baseline, $1,868.01 cash plus 1.76771937 BCH marked at $306.09 gave $2,409.09. Purchases still held cost $756.85. After the haircut the account was worth $2,403.68. It completed 25 cycles against a minimum of 30, lost money in the 2026 segment and had just one profitable neighbor out of four. It averaged 0.13 fills a day. Over 638 days, its 30-day turnover peaked at $8,347.16. The model spent 547.125 days at 0.40% and 90.875 days at 0.30%, paying an effective 0.3412%.

The stress model held only $4.60 of BCH at the end. The combined 0.01501471 BCH was below the 0.018 BCH order minimum. All three slots were occupied. This prevented new bids, and the 2026 segment was negative. A positive balance in this scenario provides little evidence of a sustainable trading rate.

The paired 14-day moving-block bootstrap used 10,000 draws with seed 20261219. All four 95% intervals for the later return difference included zero. In percentage points they were −28.93 to +25.51 against cash and −213.89 to +70.47 against hold in base, and −3.93 to +7.42 against cash and −227.92 to +85.67 against hold in stress. The intervals compare compounded returns over the full period. They are descriptive and do not correct for selecting among many grids.

## The rest of the matrix

Each row summarizes 96 settings in the later baseline, before the terminal haircut. Best returns were selected with hindsight. Hold uses the same starting capital and its own modeled post-only entries.

| USD market or portfolio | Positive | Median return | Best return | Hold |
| --- | ---: | ---: | ---: | ---: |
| BTC | 5 | −16.67% | +10.46% | −10.39% |
| ETH | 1 | −26.56% | +1.77% | −18.22% |
| SOL | 2 | −34.45% | +7.73% | −34.85% |
| ADA | 1 | −44.09% | +0.62% | −64.11% |
| BCH | 30 | −4.36% | +18.11% | −28.09% |
| DOT | 4 | −50.53% | +2.60% | −73.50% |
| LINK | 11 | −12.03% | +10.35% | −25.85% |
| LTC | 17 | −26.71% | +14.79% | −32.43% |
| XRP | 0 | −30.27% | −5.69% | −26.56% |
| BTC, ETH and SOL | 0 | −24.55% | −4.50% | −21.15% |
| Equal nine | 0 | −30.20% | −11.51% | −34.66% |
| ZEC sensitivity | 96 | +137.53% | +268.10% | +2,155.17% |

ZEC missed 1,188 hours across the full archive and was excluded in advance. Even its best later baseline grid captured only part of the price rise. Its earlier median grid return was −18.68%.

Of 1,056 primary baseline accounts, 1,029 had positive realized profit. **958 of those finished below $2,500.** The median account ended at $1,848.24 with a 48.66% maximum drawdown. The proposed region of 0.5% to 1.5% spacing and 1.25% to 3% targets produced eight positive accounts out of 176, with a median return of −26.34%.

Twenty-six primary settings beat cash and matched hold after the haircut in both later fill models. Five also did so in development. All five had earlier drawdowns above 39%. The only setting passing the later screen alone used BCH with 2% spacing and a 1.5% target. It gained 5.75% in base and 3.66% under stress, but suffered 61.04% development drawdown and failed the development neighborhood check. It cannot replace the frozen finalist.

The clearest follow-up is a separate paper experiment on slot exhaustion. Test pooling subminimum residuals into one inventory balance while keeping their full cost, exposure limits and targets. Compare it with these unchanged results before looking at new forward data. No forward account was changed.

## Verification and replay

A second implementation checked 2,109,064 recorded fills, the hourly tier and drawdown paths, available volume, post-only acceptance, fee rounding, sale proceeds, lot costs, cash and ending marks. An initial control implementation resumed buying when small residual cash became tradable again. The corrected replay stops at the minimum. It removed three DOT hold purchases, one in development and two in later nine-coin controls. All 6,912 grid account rows and daily paths were identical across runs. The shortlist and every overall screening verdict were unchanged.

The linked ledger counts all 6,986 account paths including controls. To reproduce, use a fresh destination and a C++17 compiler with 128-bit integer support. The Python environment supplies NumPy and pandas. A reproduction generates new ledger timestamps. Compare account results and the shortlist rather than timestamped ledger hashes.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_opportunity_kraken_grid*.py'
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_grid_replay /Users/mitch/Downloads/Kraken-BTC-filter-2026-12-17.zip /Users/mitch/Downloads/Kraken-grid-reproduction --workers 4
```

The local deliverables are the interactive heatmap at /Users/mitch/Downloads/Kraken-grid-20261219.html and the combined account table at /Users/mitch/Downloads/Kraken-grid-20261219.csv. The archive at /Users/mitch/Downloads/Kraken-grid-20261219.zip contains the case registration, protocol, final and initial audit receipts, equity paths, fills, trial ledger, candidate checks, intervals and dashboard. The final archive SHA-256 is `5a3ae75bdd95ff52b830afc724802716736ad7ab4c633a1dd4ceeaa6b6de1433`.

Read each fill as case ID, zero-based hour, coin, side, slot, price ticks, quantity units, gross cost, fee, tier, offered quantity, original leg quantity and a two-sided allocation flag. Sale fragments follow, each giving slot, quantity, entry tier, entry ticks, released cost and net proceeds. Quantities use 10⁻⁸ coin and booked amounts use 10⁻⁴ USD. Tier-pair markup averages weight matched fragments equally. The one-hour markout is the signed price move from the limit to the next completed hourly close and omits gaps. Quantity fill percentage divides filled base quantities by all submitted quantities, including renewed quotes. Use the notional version for portfolios of unlike assets.
