# Asset studies

[All research](../../README.md)

For a quick reference, open the [coin profiles](../../papers/coin-intelligence/). For a repeated analysis, start with the [weekly study procedure](../../papers/WEEKLY-COIN-STUDY.md).

[BTC](../../papers/coin-intelligence/btc-bitcoin.md) · [ETH](../../papers/coin-intelligence/eth-ethereum.md) · [SOL](../../papers/coin-intelligence/sol-solana.md) · [HYPE](../../papers/coin-intelligence/hype-hyperliquid.md) · [ZEC](../../papers/coin-intelligence/zec-zcash.md) · [BNB](../../papers/coin-intelligence/bnb-binance-coin.md) · [DOGE](../../papers/coin-intelligence/doge-dogecoin.md) · [RAIN](../../papers/coin-intelligence/rain-rain.md) · [TRX](../../papers/coin-intelligence/trx-tron.md) · [XRP](../../papers/coin-intelligence/xrp-ripple.md) · [Profile guide](../../papers/coin-intelligence/README.md)

## ZEC

### Spot, patterns and execution

- [Five-minute mean reversion](../../papers/ZEC-5M-MEAN-REVERSION.md) has a separate [strategy card](../../papers/ZEC-5M-MEAN-REVERSION-CARD.md). Compare [two-bar reversals](../../papers/ZEC-TWO-BAR-REVERSAL.md), [follow-through](../../papers/ZEC-REVERSAL-EXCURSIONS.md) and [cycle validation](../../papers/ZEC-CYCLE-VALIDATION.md).
- [Expanded strategies](../../papers/ZEC-EXPANDED-STRATEGIES.md), [captured-event backtests](../../papers/ZEC-GRANULAR-BACKTESTS.md) and [fee sensitivity](../../papers/ZEC-GRANULAR-FEE-SENSITIVITY.md) retain separate evidence bundles for [expansion](../../json/zec-expanded-20261113.llms/), [events](../../json/zec-granular-20261113.llms/) and [fees](../../json/zec-fee-sensitivity-20261113.llms/).
- [Volty study](../../papers/docs/VOLTY-ZEC-STUDY.md) · [predictive checks](../../papers/docs/VOLTY-PREDICTIVE-CHECKS.md) · [TradingView alert review](../../papers/docs/VOLTY-TRADINGVIEW-ALERT-REVIEW.md) · [walk-forward table](../../results/volty_zec_20261110_walk_forward.csv)
- [Ensemble hypotheses](../../papers/ZEC-ENSEMBLE-HYPOTHESES.md) · [initial study](../../papers/docs/ZEC-ENSEMBLE-STUDY.md) · [paper follow-up](../../../docs/ZEC-ENSEMBLES-FORWARD.md)

### Jupiter GUM perpetuals

Begin with the [25× and 50× replay](../../papers/results/zec_gum_5m_10m_replay.md) for five- and ten-minute comparisons. The [25× five-minute walk-forward study](../../papers/results/zec_gum_25x_5m_walk_forward.md) covers 6,048 configurations. Open the [rankings](../../results/zec_gum_25x_5m_bracket_rankings.csv), [frozen selection](../../json/results/zec_gum_25x_5m_selection.json) or [compressed replay](../../json/results/zec_gum_25x_5m_walk_forward.json.gz).

[Card 1](../../papers/results/zec_gum_25x_5m_card_1.md), [card 2](../../papers/results/zec_gum_25x_5m_card_2.md) and [card 3](../../papers/results/zec_gum_25x_5m_card_3.md) define the profiles. The [matched direction replay](../../papers/results/zec_gum_25x_5m_directions.md) compares long-only, short-only and two-sided entries on those profiles and reproduces the two-sided results.

## HYPE

- The [working paper](../../papers/HYPE-STRATEGIES-PATTERNS-LEVELS.md) brings together [strategy tests](../../papers/HYPE-STUDY.md), the [weekly results](../../json/hype-week-20261127/report.md), [price structure](../../json/hype-structure-20261127/structure.md) and [Coinbase comparison](../../papers/results/hype_suite_20261127.md). The [study record](../../papers/results/hype_study_2026-11-27.md) and [walk-forward analysis](../../papers/results/hype_walk_forward_2026-11-27.md) document the windows.
- Use the [figure builder](../../scripts/hype_paper_figures.py) and [paper specification](../../json/hype-paper-20261127/paper.json) to reproduce the [published PDF](https://oraclebot.io/papers/hype-strategies-patterns-levels.pdf).

The study covers a week of Binance HYPE/USDT minute bars and two years of daily and 208 days of hourly Hyperliquid candles. It maps swing levels, volume by price and calendar effects. The Coinbase run uses HYPE-USD. Use `python -m research.coin_structure` for another Hyperliquid market.

To rebuild the HYPE figures and paper from the repository root, run the commands in order.

```sh
python -m research.hype_paper_figures
python -m website.scripts.build_paper research/json/hype-paper-20261127/paper.json
```

### HYPE backtests by bar size and cost

| Bars | Spot, 6 basis points | Spot, 25 basis points | Short perpetual, 1× |
| --- | --- | --- | --- |
| Hourly | [6 bp hourly](../../json/hype-structure-20261127/backtests/all-1h-spot-6bps/report.md) | [25 bp hourly](../../json/hype-structure-20261127/backtests/all-1h-spot-25bps/report.md) | [Hourly short](../../json/hype-structure-20261127/backtests/all-1h-perp1x-short/report.md) |
| Daily | [6 bp daily](../../json/hype-structure-20261127/backtests/all-1d-spot-6bps/report.md) | [25 bp daily](../../json/hype-structure-20261127/backtests/all-1d-spot-25bps/report.md) | [Daily short](../../json/hype-structure-20261127/backtests/all-1d-perp1x-short/report.md) |

## BTC, ETH, SOL and multi-coin studies

- [Universe selection](../../papers/TOP_COINS.md) · [Coin fit](../../json/coin-fit/README.md) · [ETH week](../../json/eth-week-20261117/report.md) · [Coinbase native pairs](../../json/native-pairs-week-20261117/report.md)
- [BTC daily lab](../../json/lab/btc-1d-s7/report.md) · [SOL daily](../../json/lab/sol-1d-s7/report.md) · [SOL hourly](../../json/lab/sol-1h-s7/report.md) · [HYPE hourly](../../json/lab/hype-1h-s7/report.md)
- [Weekly runner](../../scripts/coin_week.py) · [Batch runner](../../scripts/coin_week_batch.py) · [Price structure](../../scripts/coin_structure.py) · [Cross-coin reversals](../../papers/CROSSCOIN-REVERSAL-PATTERNS.md)

The native-pair batch includes individual reports for [BTC-USD](../../json/native-pairs-week-20261117/markets/BTC-USD/report.md), [ETH-USD](../../json/native-pairs-week-20261117/markets/ETH-USD/report.md) and [ZEC-USD](../../json/native-pairs-week-20261117/markets/ZEC-USD/report.md). The 31-day native spot runs cover [HYPE/USD](../../hype-suite/HYPE-31d/report.md) and [ZEC/USD](../../hype-suite/ZEC-31d/report.md).

### November 2026 archives

Each archive includes its original report, inputs, outputs and SHA-256 manifest. Window ends are exclusive and in UTC. Overlapping runs do not provide independent validation.

| Market | Window | Files |
| --- | --- | ---: |
| Binance ETH/USDT | Nov 10–17 ending at 19:08 | 79 |
| Coinbase native pairs | Nov 10–17 ending at 20:47, subject to availability | 338 |
| Binance HYPE/USDT | Oct 27–Nov 27 ending at 08:49 | 81 |

The Coinbase batch tested four of fifteen combinations. Eleven lacked a market or enough history. The 31-day HYPE run predates the [volatility-targeting correction](../../papers/results/voltarget_rerun_20261130.md). Treat affected rows as historical only. The corrected seven-day study uses a different window.

#### Verified downloads

The SKaaS Crypto repository holds all 498 archive members. For a complete ZIP without a SKaaS login, download the pinned original and verify its SHA-256 before extracting it.

**Binance ETH/USDT** · 18,705,118 bytes · `d237ed364a1f8a591ed85d055d55bed1dbca9e0a9b699dd04f65a852558489e3`

https://raw.githubusercontent.com/mithudso/solmargintrader/fc6d3c71e26317e254e9b57a340675b201237247/research/json/eth-20261117T1908Z.zip

**Coinbase native pairs** · 56,409,248 bytes · `483648fe29c8357288966b92a08741e1c01fb2473138a417ca4c4a3859ca45c2`

https://raw.githubusercontent.com/mithudso/solmargintrader/fc6d3c71e26317e254e9b57a340675b201237247/research/json/native-pairs-20261117T2047Z.zip

**Binance HYPE/USDT** · 50,858,572 bytes · `492f03cd49ecb79c69d95d5388b2ccd7e856f97404605bee6609d04bc82c2320`

https://raw.githubusercontent.com/mithudso/solmargintrader/fc6d3c71e26317e254e9b57a340675b201237247/research/json/hype-20261127T0849Z-31d.zip

The SKaaS recovery record preserves the original member names, order, timestamps, hashes and compression settings. All three reconstructed ZIPs matched the digests above.

https://app.skaas.io/app/mithudso/repos/crypto/browse?category=research&item=crypto-archive-layout
