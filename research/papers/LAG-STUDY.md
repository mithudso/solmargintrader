# After a big move: is there a correction, and is there a 30 second gap?

Version: 1.0.0. Data: Binance 1 second candles for SOL, BTC, ETH, ZEC and HYPE, 2026-11-01 to 2026-11-27 (27 days each); the market recorder's Pyth oracle ticks, Coinbase trades, Jupiter 1000x counters and Jupiter Perps trades from 2026-11-28 17:15 to 19:14 UTC (2.15 hours, a Saturday).

## The question

A trade that closes now was opened about 30 seconds ago by someone reacting to what price had just done. If that is how the market works, two things should show in the data:

1. After a big move, price should correct.
2. Activity should follow price with a gap of about 30 seconds.

Everything here is measured on data nobody tuned: nothing was fitted, and no setting was picked after looking at results. `python -m research.lag_study` reproduces every table. The raw outputs are in [`research/json/lag-study-20261128/`](../json/lag-study-20261128/).

## Answers

| Question | Answer |
| --- | --- |
| Does a big move get corrected? | No. After a 30 second move of four times the usual noise, price over the next 30 seconds went back against the move 49% to 59% of the time and went on with it the rest. The average change was between −1.5 and +0.3 basis points, against moves of 12 to 41. It is a coin flip. |
| Does it give back part of the move on average? | Almost none: −3% to +6% of the move over the next 30 seconds, depending on the coin. The biggest moves (six times the usual noise) went on by 5% to 12% of the move over the next minute, on every coin, though each coin alone is within error. |
| Does price pull back at some point? | Yes, because it gets more active. Inside two minutes price went back to where the move began in about one event in eight (11% to 14%). The next minute moves 1.3 to 2.0 times as far as usual, in both directions, and ends up as likely to be further on as back. |
| Is there a 30 second response gap in trading activity? | No. On Binance, volume follows an earlier price move at once and fades smoothly: strongest in the first 5 seconds, half as strong by 30. Nothing bumps at 30. |
| Does Jupiter's own volume show a gap? | Possibly, and it is about a minute, not 30 seconds. The 1000x volume counter follows price moves with a hump at 45 to 75 seconds (chance of one that large at any lag in two hours of noise: 2.6%). At exactly 30 seconds there is nothing (p = 0.17). Two hours is a thin sample. |
| Can Coinbase volume stand in for Jupiter's? | Not at the same time: Coinbase volume in the same 15 seconds does not track the 1000x counter (correlations −0.02 to +0.09). One minute earlier it does for SOL (+0.20) and slightly for ZEC (+0.09), and not for BTC, ETH or HYPE. |
| Do Jupiter Perps trades show user flow? | No. For 11 of 12 coins they are one account trading the same small size every 20 seconds. |

## Big moves are not corrected

An event is the first second at which the 30 second move reaches `k` times the usual 30 second noise (the 1 second return spread over the previous 30 minutes, scaled up). After an event the next 120 seconds are skipped, so events never overlap. Forward returns are signed with the move: below zero means the move was corrected.

Four times the usual noise, 27 days each:

| Coin | Events | Median move (bp) | Next 30 s, mean (bp) | Next 30 s, share corrected | Next 60 s, mean (bp) | Next 60 s, share corrected |
| --- | --- | --- | --- | --- | --- | --- |
| SOL | 618 | 26.3 | −0.90 | 55% | −0.17 | 54% |
| BTC | 1,756 | 11.7 | +0.33 | 49% | +0.46 | 49% |
| ETH | 1,634 | 15.1 | +0.15 | 54% | +0.48 | 55% |
| ZEC | 905 | 41.1 | −1.45 | 59% | +0.15 | 55% |
| HYPE | 964 | 27.3 | +0.06 | 49% | +0.40 | 51% |

The share of the move given back, by size of the move (next 30 seconds, mean ± standard error, `+` means the move went on):

| z band | SOL | BTC | ETH | ZEC | HYPE |
| --- | --- | --- | --- | --- | --- |
| 1 to 2 | +0.004 ± 0.004 | +0.091 ± 0.005 | +0.062 ± 0.005 | +0.005 ± 0.004 | +0.021 ± 0.004 |
| 3 to 4 | −0.026 ± 0.011 | +0.058 ± 0.008 | +0.027 ± 0.008 | 0.000 ± 0.009 | +0.005 ± 0.008 |
| 6 and up | +0.003 ± 0.073 | +0.042 ± 0.027 | +0.014 ± 0.033 | +0.010 ± 0.033 | +0.028 ± 0.042 |

No size of move is reliably corrected. The bigger the move, the smaller the drift either way. Apart from small moves on BTC (+9%) and ETH (+6%), no cell is more than 6% of the move away from zero. SOL's 3 to 4 band is the only one that gives something back (2.6% ± 1.1). BTC and ETH lean the other way, which fits the one-second momentum those two show (return autocorrelation +0.09 at one second, zero from five seconds on): they go a little further in the first five seconds and then stay there.

### Why it looks like a correction

Price does come back, at some point, after most big moves. The 4 sigma events pulled back at least half the move at some second inside two minutes 40% to 45% of the time, and returned to the start of the move (a full give-back) 11% to 14% of the time. That is not a correction. After an event the market is simply more active:

| Coin | Next 60 s move after a 4 sigma event (bp) | Same, on average (bp) | Ratio |
| --- | --- | --- | --- |
| SOL | 13.5 | 6.9 | 2.0 |
| BTC | 6.5 | 4.9 | 1.3 |
| ETH | 9.2 | 6.0 | 1.5 |
| ZEC | 22.2 | 12.9 | 1.7 |
| HYPE | 14.1 | 8.8 | 1.6 |

Wider swings in both directions give deeper pullbacks and deeper pushes. By the end of the window the two cancel. A random time with no event would show a shallower pullback only because the market is quieter then.

## There is no 30 second gap in exchange activity

Five second bins, 27 days, slow volume and volatility regimes taken out. The number is the correlation between volume now and the size of the price move L seconds earlier:

| Coin | Same bin | 5 s | 15 s | 30 s | 60 s | 120 s |
| --- | --- | --- | --- | --- | --- | --- |
| SOL | +0.32 | +0.058 | +0.041 | +0.030 | +0.022 | +0.008 |
| BTC | +0.37 | +0.076 | +0.048 | +0.038 | +0.023 | +0.008 |
| ETH | +0.30 | +0.073 | +0.048 | +0.037 | +0.025 | +0.008 |
| ZEC | +0.29 | +0.074 | +0.049 | +0.039 | +0.026 | +0.009 |
| HYPE | +0.41 | +0.060 | +0.036 | +0.029 | +0.021 | +0.007 |

It falls smoothly. A response gap of 30 seconds would put a bump at 30. Net taker buying behaves the same way: it follows the signed move of the previous 5 to 20 seconds (+0.01 to +0.04) and fades. Net taker buying does not predict later price: every correlation with the next 5 to 120 seconds is at most 0.014 in size. Flow chases price. Price does not chase flow. Returns have no memory at 30 seconds (autocorrelation between 0.000 and +0.001 on all five coins, against a noise band of ±0.0013).

This does not rule out a gap shorter than the 5 second bin.

## Jupiter 1000x volume does lag, by about a minute

The recorder samples the 1000x market's `totalVolume` counter every 15 seconds. It is the only recorded signal of Jupiter user volume. Keeping only the rises, 15 second bins, the correlation of volume now with the size of the Pyth price move L seconds earlier, averaged over the five coins:

| Lag | 0 s | 15 s | 30 s | 45 s | 60 s | 75 s | 90 s | 105 s | 120 s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Correlation | −0.003 | +0.046 | +0.017 | +0.063 | **+0.093** | +0.051 | +0.020 | +0.011 | +0.016 |
| Chance alone gives this or more | 0.51 | 0.018 | 0.169 | 0.011 | 0.003 | 0.015 | 0.139 | 0.258 | 0.203 |

The chance row slides the volume series by a random 10 minutes or more, 3,000 times, so any link between the two series is broken and the autocorrelation of each is kept. Picking the best of nine lags after the fact, a hump this large turns up by chance 2.6% of the time. At 30 seconds alone, 17%.

What this says: Jupiter 1000x volume trails big price moves by 45 to 75 seconds. That is later than exchange volume, which answers in seconds. Jupiter's documentation defines leaderboard volume as the notional volume on positions opened and closed, so each trade is counted twice, once when it opens and once when it closes (the owner quoted this; press coverage of Jupiter's 1 billion milestone repeats it). It is leveraged exposure, not deposits, which is also why its size is not comparable with Coinbase's spot volume. The product is also not a market: Jupiter's documentation describes simulated trades at up to 1,000x leverage against a single pool that pays profits out of its liquidity, so there is no order book or price discovery on the Jupiter side, and its volume is what people stake against that pool, not trading that moves price. Whether the market's `totalVolume` field uses the same rule was not checked against the page's code. If it does, a trade opened in reaction to a move adds volume once at the reaction and again 30 seconds later when it closes, and the hump at 45 to 75 seconds fits a reaction of about 30 seconds plus a 30 second hold. It fits; it is not proved, and the counter does not say which of its rises are opens and which are closes.

Limits: 2.15 hours, one Saturday, five coins that move together (so the five are less independent than they look), and the counter's rule (Jupiter's documented definition of volume, notional on positions opened and closed) was not checked against the page's own code. The same test on a weekday would settle it, and the recorder is collecting that now.

### Coinbase volume as a stand-in

Correlation of the 1000x rises with Coinbase USD volume in the same 15 seconds: SOL +0.086, BTC +0.040, ETH −0.008, ZEC +0.064, HYPE −0.016. With Coinbase one minute earlier: SOL +0.203, ZEC +0.094, BTC +0.002, ETH +0.001, HYPE −0.012 (HYPE has +0.154 at 45 seconds instead). SOL's 60 second figure is more than four standard errors from zero, which is real but explains about 4% of the variation, and the other coins do not repeat it. So Coinbase volume is not a stand-in at the same moment, and one minute earlier it is a weak guide for one coin of five. The size of the price move a minute earlier is the more general guide to 1000x volume.

## Jupiter Perps trades are one bot

The Perps page streams every trade. Over the two hours:

| Coin | Trades | Median size ($) | Gap between trades, median | One account in | One size in |
| --- | --- | --- | --- | --- | --- |
| SOL | 405 | 6 | 20.0 s | 83% | 83% |
| ETH | 345 | 7 | 20.0 s | 88% | 88% |
| BTC | 320 | 6 | 20.0 s | 99% | 99% |
| ZEC | 541 | 5 | 18.9 s | 61% | 55% |
| the other eight | 338 to 382 | 5 to 8 | 20.0 s | 86% to 100% | 67% to 100% |

Twelve coins together traded $82,000 in two hours, $36,000 of it ZEC. For 11 of 12 coins one account made at least 83% of the trades, at one size, every 20 seconds, with close to equal numbers on each side (ZEC 54% to 46%). That is a machine's heartbeat, and a metronome does not respond to price. It is not user flow and cannot stand in for Jupiter's volume. The Perps order book is a separate stream and is not tested here.

## What this means for the 30 second call

After a big move the next 30 seconds are a coin flip, so a rule that fades the move and a rule that rides it both start at about 50% before fees. The extra activity after a big move makes both swing wider. The 1000x product liquidates more positions in wide swings, and the [one-second scalp study](SCALP-1S-STUDY.md) already found that strong calls are not distinguishable from zero. This study agrees: the information in a large move is that the next minute will be bigger, not which way it goes.

## What was not tested, and limits

- **Binance, not Jupiter.** The event tables use Binance spot because it is the only source with weeks of 1 second data. Whether Binance and the Pyth oracle Jupiter settles against move together second by second was not checked. On the 2.15 hours of oracle data the event counts are 3 to 30 per coin, too few to say anything, and are not used.
- **One month.** 27 days in November 2026. A different regime could behave differently.
- **A 5 second bin hides a gap shorter than 5 seconds** in exchange activity, and a 15 second bin hides one shorter than 15 seconds in the 1000x counter.
- **The 1000x counter** steps down in about 10% of readings (SOL 45 of 445). The study keeps rises only and does not know why it falls.
- **Coinbase side.** The recorded `side` is the maker's. Summed by second, signed volume with `buy` as positive moved against price (SOL −0.28, ZEC −0.22 on the 2.15 hours), so a recorded `buy` means a seller took it. Net Coinbase flow was therefore not used here.
- **Costs.** Nothing here is a profit claim. No fee, spread or 1000x payout is applied.

## Reproduce

```sh
python -m research.lag_study binance --binance <folder of SOLUSDT-1s-2026-11-DD.zip ... from data.binance.vision>
python -m research.lag_study tick   --archive <recorder archive, for example a copy of the 5080's CoinTradingData>
python -m research.lag_study 1000x  --archive <the same archive>
python -m research.lag_study gum    --archive <the same archive>
python -m unittest research.tests.test_lag_study
```

The recorder archive for this run is not in the repository (49 MB, one machine). It was copied from the 5080 at 19:14 UTC on 2026-11-28.
