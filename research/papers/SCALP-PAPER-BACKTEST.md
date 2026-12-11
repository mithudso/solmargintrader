# Backtest of every paper strategy in the 1s scalp window

Version: 1.2.0 (only 500× to 1,000× can be traded on 1000x; the suite and the window's defaults are chosen from those). Earlier: 1.1.0, the costs checked against Jupiter's settlements. Data: the 1s scalp study's recordings (Jupiter Pyth oracle ticks: the 33-hour BTC and ZEC base capture of 2026-11-16 to 2026-11-17, split at 60%, and the live recordings of 2026-11-27 and 2026-11-28). 2026-11-29.

The owner asked (2026-11-29): backtest all the different paper trade strategies against the current data and see if there are any clear losers; then run the winners as a suite of paper bots.

**Short answer. No strategy won. Most lost clearly.** Of 936 strategies, every combination of the window's entry choice, closing rules, after-hold reading, cooldown, swing and leverage:

- **559 are clear losers**: their average result per trade was below zero with 95% confidence on both halves of the base recording.
- **0 are clear winners.** **0** made money on average on all four samples. Only **3** were above zero on both halves of the base recording, by less than their own standard error (±3.5 to ±4.9% of collateral per trade), and those lost 15% to 17% per trade on both live recordings.
- Averaged over the strategies that share it, every setting (each entry choice, rule set, after-hold reading, cooldown, swing and leverage) lost money on every sample. At 1,000× the average was −5% to −13% of the collateral per trade; at 100× it was −0.9% to −1.7%. Lower leverage loses less per trade because the 1000x close fee (0.2 bp of the position size) is a smaller share of the collateral, not because the trades are better: the average price move per trade was +0.4 to +0.6 bp on the base recording and −0.4 to −0.6 bp on the live recordings, against a 0.2 bp fee and a payout that pays nothing under 0.2 bp.
- Every "take what you can get" combination lost more than the same rules without it on the base recording. Closing small wins early does not pay under the 1000x payout, whose wins grow faster than the move.
- Entering only on a Turn, or only on a Very strong call (without the crowd, which is not recorded), did not turn any setting positive.

Nothing here was traded. Every figure is a count over recorded prices.

## Method

- **The engine is the window's own.** `extension/tools/scalp-backtest.mjs` drives `AutoTrader` (`extension/src/1000x/scalp-auto.js`) in Paper mode bar by bar. That gives the same entries on a new strong call, the 5 s open, the 15 s hold, the close landing 5 to 10 s after it is pressed, the same closing rules, cooldown and swing, the 1000x payout (`quotePosition`) and a liquidation check every second. The slope ladder, shapes and Turn are the window's own code too (`readSlopes`, `readShapes`, `turnRead`).
- **The call at each second** is the weighted grid of sixteen tiles, replayed without look-ahead (`research/scripts/scalp_1s_export_calls.py`, from `scalp_1s_experiments.call_series`), at the 30 second horizon the window uses by default. Strong is |score| ≥ 0.75, lean ≥ 0.375.
- **The grid** is 3 entry choices × 8 closing-rule sets × 2 after-hold readings × 2 cooldowns × up to 4 swing variants × 3 leverages = 936 strategies.
  - Entry: any strong call, a Turn, or Very strong.
  - Closing rules: reversal; opposite; second opposite; reversal + opposite; and reversal, opposite or second opposite with take what you can get on the 5 s slope, plus opposite with it on the 10 s slope.
  - After the hold: the call showing, or a new signal only.
  - Cooldown: 0 or 60 s.
  - Swing: off, on, on only when Very strong, or on only with the 5 s slope; only where a strong opposite call can close the trade.
  - Leverage: 1,000×, 500× or 100× on the 1000x payout.
- **Every stretch** of contiguous bars is a separate run. Paper is set to run for ever. A trade still open at the end of a stretch is dropped, as Paper drops one when it stops. Every strategy draws the same close delays in the same order (a seeded generator).
- **A result** is the trade's net % of its collateral after the payout rules and fees. Trades follow one another, so each trade is one observation; the standard error is the standard deviation over the square root of the number of trades. A "clear loser" has its 95% upper bound below zero on both halves of the base recording.

**The costs are Jupiter's own.** The 1000x payout (`quotePosition`) was checked on 2026-11-29 against Jupiter's public history of closed positions. It gave the realized PnL of all 1,344 real closes to the micro-dollar, and the full loss of collateral on all 1,481 liquidations (`extension/tools/verify-1000x-payout.mjs`; a sample of 355 is a test fixture). It also matches [Jupiter's published profit and fees rules](https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees): a 0.2 bp close fee on every close, no pay inside the 0.2 bp deadband, the adjusted curve, the 25× cap and a 3% win fee. The win fee rises to 4% and 5% above $5,000 of adjusted profit, which $10 of collateral never reaches, so no figure here changes. DefiLlama's adapter (a 2% fee on winning profit, losses free) counts Jupiter's fee revenue, not a trader's costs, and reproduces none of the settlements.

**Limits.**
- The crowd is not recorded, so Very strong here has four votes, not five.
- Liquidation is checked on one-second closes, so a liquidation between two closes is caught at the next.
- Only the 30 second call timeframe and the default paper timing (5 s, 15 s, 5 to 10 s) were tested.
- Two coins for the base recording, five for about 45 minutes each live.
- 936 strategies were tested on the same data, so the best of them looks better than it is.

Reproduce:

```sh
cd /Users/mitch/dev/solmargintrader
uv run --no-project --python 3.13 --with numpy python -m research.scalp_1s_export_calls --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz --out /tmp/scalp-calls.jsonl.gz
cd extension && node tools/scalp-backtest.mjs --calls /tmp/scalp-calls.jsonl.gz --out ../research/json/scalp-1s-backtest-20261129/summary.json
```

Add `--sides` to also run each strategy short-only and long-only and split its trades by side ([SHORT-ONLY-SCALP.md](SHORT-ONLY-SCALP.md)). `research/json/scalp-1s-backtest-20261129/summary.json` holds every strategy's trades, mean and standard error of the net %, win rate, liquidations, mean move and mean time from call to close, on each sample.

## By each setting

Average of the strategies' mean net % per trade, and how many of them are clear losers.

| entry | strategies | clear losers | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|---|
| strong | 312 | 165 | -3.13 | -2.79 | -5.85 | -8.42 |
| turn | 312 | 206 | -3.46 | -3.74 | -8.64 | -6.85 |
| very | 312 | 188 | -3.91 | -3.78 | -4.11 | -8.39 |

| closing rules | strategies | clear losers | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|---|
| reversal | 36 | 18 | -3.32 | -2.91 | -7.56 | -7.06 |
| opposite | 144 | 39 | -2.70 | -3.42 | -7.90 | -9.41 |
| second | 144 | 1 | -1.50 | -2.81 | -9.01 | -10.22 |
| reversal+opposite | 144 | 70 | -3.05 | -2.83 | -7.74 | -6.97 |
| reversal+take5 | 36 | 36 | -4.52 | -3.79 | -3.82 | -6.91 |
| opposite+take5 | 144 | 136 | -4.66 | -3.76 | -4.13 | -6.94 |
| second+take5 | 144 | 131 | -4.74 | -3.96 | -3.81 | -7.71 |
| opposite+take10 | 144 | 128 | -4.12 | -3.89 | -4.86 | -6.53 |

| after the hold | strategies | clear losers | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|---|
| showing | 468 | 289 | -3.53 | -3.48 | -6.20 | -7.86 |
| fresh | 468 | 270 | -3.47 | -3.39 | -6.20 | -7.92 |

| cooldown | strategies | clear losers | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|---|
| cd0 | 468 | 302 | -3.52 | -2.86 | -6.32 | -7.19 |
| cd60 | 468 | 257 | -3.48 | -4.01 | -6.08 | -8.59 |

| swing | strategies | clear losers | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|---|
| swing off | 288 | 181 | -3.53 | -3.53 | -6.17 | -7.98 |
| swing on | 216 | 125 | -3.42 | -3.39 | -6.27 | -7.97 |
| swing on-very | 216 | 127 | -3.55 | -3.42 | -6.16 | -7.79 |
| swing on-slope5 | 216 | 126 | -3.48 | -3.38 | -6.21 | -7.77 |

| leverage | strategies | clear losers | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|---|
| 1000x | 312 | 129 | -5.17 | -5.07 | -9.35 | -13.45 |
| 500x | 312 | 197 | -4.39 | -4.05 | -7.64 | -8.47 |
| 100x | 312 | 233 | -0.94 | -1.19 | -1.61 | -1.74 |

At 1,000× fewer strategies are *clear* losers than at 100× only because each trade's result varies far more (a trade either busts or pays several times its collateral), which widens the error bars; the average loss per trade is larger.

## The only strategies above zero on both halves of the base recording

Mean net % per trade ± standard error (trades).

| Strategy | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| enter strong · second · fresh · cd0 · swing on · 1000x | +0.53 ± 3.51 (1540) | +0.03 ± 4.93 (879) | -15.13 ± 9.15 (112) | -17.13 ± 5.43 (139) |
| enter strong · second · fresh · cd0 · swing on-very · 1000x | +0.68 ± 3.50 (1538) | +0.02 ± 4.88 (877) | -15.12 ± 9.15 (112) | -17.45 ± 5.43 (139) |
| enter strong · second · fresh · cd0 · swing on-slope5 · 1000x | +1.07 ± 3.52 (1536) | +0.00 ± 4.93 (879) | -15.13 ± 9.15 (112) | -17.44 ± 5.43 (139) |

## The ten least bad, by their worst sample

| Strategy | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| enter very · reversal+take5 · showing · cd0 · swing off · 100x | -1.26 ± 0.16 (2598) | -1.01 ± 0.22 (1753) | -0.68 ± 0.39 (232) | -1.30 ± 0.28 (246) |
| enter very · opposite+take5 · showing · cd0 · swing on · 100x | -1.30 ± 0.17 (2457) | -1.21 ± 0.26 (1528) | -0.71 ± 0.49 (211) | -1.23 ± 0.35 (219) |
| enter very · reversal+take5 · fresh · cd0 · swing off · 100x | -1.19 ± 0.16 (2457) | -0.88 ± 0.23 (1663) | -0.72 ± 0.45 (219) | -1.33 ± 0.31 (236) |
| enter very · reversal+opposite · fresh · cd0 · swing off · 100x | -1.00 ± 0.24 (2042) | -0.90 ± 0.30 (1389) | -1.33 ± 0.47 (192) | -1.28 ± 0.31 (211) |
| enter very · opposite+take5 · showing · cd0 · swing off · 100x | -1.23 ± 0.17 (2362) | -1.28 ± 0.27 (1497) | -0.70 ± 0.49 (204) | -1.34 ± 0.39 (217) |
| enter very · reversal · fresh · cd0 · swing off · 100x | -0.96 ± 0.24 (1982) | -0.80 ± 0.31 (1346) | -1.33 ± 0.51 (181) | -1.35 ± 0.33 (205) |
| enter very · opposite+take5 · showing · cd0 · swing on-slope5 · 100x | -1.36 ± 0.17 (2457) | -1.21 ± 0.26 (1528) | -0.60 ± 0.48 (207) | -1.23 ± 0.35 (219) |
| enter strong · opposite+take5 · fresh · cd60 · swing on-very · 100x | -1.05 ± 0.23 (1417) | -1.02 ± 0.36 (868) | -0.18 ± 0.72 (120) | -1.36 ± 0.54 (129) |
| enter very · opposite+take10 · showing · cd0 · swing on · 100x | -1.27 ± 0.18 (2314) | -1.22 ± 0.27 (1439) | -0.70 ± 0.52 (197) | -1.36 ± 0.43 (209) |
| enter very · opposite+take10 · showing · cd0 · swing on-slope5 · 100x | -1.30 ± 0.18 (2315) | -1.23 ± 0.27 (1439) | -0.94 ± 0.53 (194) | -1.36 ± 0.43 (209) |

## The ten worst on the base recording

| Strategy | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| enter very · second+take5 · fresh · cd60 · swing on-very · 1000x | -9.80 ± 2.16 (1209) | -9.65 ± 2.69 (794) | -5.50 ± 5.36 (110) | -14.44 ± 6.05 (107) |
| enter very · second+take5 · fresh · cd60 · swing on · 1000x | -9.90 ± 2.15 (1212) | -9.26 ± 2.69 (793) | -5.50 ± 5.36 (110) | -19.41 ± 4.89 (108) |
| enter very · second+take5 · fresh · cd60 · swing on-slope5 · 1000x | -9.86 ± 2.15 (1211) | -9.26 ± 2.69 (793) | -5.50 ± 5.36 (110) | -14.19 ± 6.05 (107) |
| enter very · second+take5 · showing · cd60 · swing off · 1000x | -9.73 ± 2.18 (1176) | -9.25 ± 2.80 (768) | -2.64 ± 5.48 (104) | -18.41 ± 4.97 (102) |
| enter very · opposite+take5 · showing · cd60 · swing on · 1000x | -8.66 ± 2.08 (1269) | -9.79 ± 2.59 (849) | -3.73 ± 4.87 (117) | -12.00 ± 5.14 (121) |
| enter very · opposite+take5 · showing · cd60 · swing on-slope5 · 1000x | -8.56 ± 2.08 (1268) | -9.79 ± 2.59 (849) | -3.73 ± 4.87 (117) | -12.00 ± 5.14 (121) |
| enter very · opposite+take5 · fresh · cd60 · swing on · 1000x | -9.67 ± 2.06 (1277) | -8.63 ± 2.63 (837) | -4.05 ± 5.00 (114) | -10.64 ± 5.14 (120) |
| enter very · opposite+take5 · fresh · cd60 · swing on-slope5 · 1000x | -9.63 ± 2.06 (1276) | -8.63 ± 2.63 (837) | -4.05 ± 5.00 (114) | -10.64 ± 5.14 (120) |
| enter very · opposite+take5 · showing · cd60 · swing on-very · 1000x | -8.48 ± 2.12 (1262) | -9.71 ± 2.59 (848) | -3.50 ± 4.91 (116) | -13.27 ± 5.32 (118) |
| enter very · second+take5 · fresh · cd60 · swing off · 1000x | -9.54 ± 2.20 (1172) | -8.36 ± 2.86 (769) | -2.64 ± 5.48 (104) | -18.37 ± 5.10 (100) |

## Only 500× to 1,000× can be traded on 1000x

1000x offers 500×, 600×, 700×, 800×, 900× and 1,000× only, in Classic, Double or Nothing and Blitz ([Jupiter's 1000x page](https://docs.jup.ag/user-docs/trade/1000x)). The 100× rows above pay a 1000x payout that no product offers: they show what lower leverage does to the arithmetic, not a strategy to trade. They are the least bad only because the close fee is a tenth as large a share of the collateral. Among the strategies 1000x can trade, the least bad by its worst sample are:

| Strategy | Base, first 60% | Base, last 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| enter strong · opposite+take5 · fresh · cd60 · swing on-very · 500x | −4.94 ± 1.07 (1417) | −2.21 ± 1.69 (866) | −0.52 ± 3.66 (119) | −5.02 ± 2.81 (126) |
| enter strong · opposite+take5 · fresh · cd60 · swing on · 500x | −5.45 ± 1.06 (1430) | −2.18 ± 1.69 (868) | −0.52 ± 3.66 (119) | −5.43 ± 2.82 (127) |
| enter strong · opposite+take5 · fresh · cd60 · swing on-slope5 · 500x | −5.77 ± 1.06 (1430) | −2.18 ± 1.69 (868) | −0.52 ± 3.66 (119) | −5.43 ± 2.82 (127) |
| enter strong · opposite+take5 · showing · cd60 · swing on-slope5 · 500x | −5.86 ± 1.07 (1434) | −3.93 ± 1.65 (873) | −1.49 ± 3.96 (123) | −5.88 ± 2.69 (130) |
| enter very · opposite+take5 · showing · cd0 · swing off · 500x | −5.75 ± 0.82 (2392) | −4.29 ± 1.20 (1530) | −3.56 ± 2.37 (208) | −6.09 ± 1.86 (219) |

The best at 1,000× loses at least 8.6% per trade in its worst sample. Since extension 0.37.0 the scalp window starts on the first row (the owner, 2026-11-29: the least bad strategy as the default).

## What it means for the paper bots

There is no winning strategy to run. The paper-bot suite (extension 0.36.0; since 0.37.0 from tradeable leverages only) therefore runs the closest candidates side by side, for forward testing on live data in Paper, labelled as unproven. `extension/tools/scalp-bots-suite.mjs` chooses them from `summary.json` by a fixed rule and writes `extension/src/1000x/scalp-bots-data.js`:

| Bot | Strategy | Why | Mean net % per trade ± error: base 60% / base 40% / live 11-27 / live 11-28 |
|---|---|---|---|
| A | enter strong · reversal · showing · cd60 · swing off · 1000x | Control: the simplest setting of the window | −5.70 ± 2.85 / −0.97 ± 3.96 / −8.09 ± 5.01 / −14.65 ± 4.00 |
| B | enter strong · second · fresh · cd0 · swing on-slope5 · 1000x | Above zero on both halves of the base recording (within its error), losing on the live recordings | +1.07 ± 3.52 / +0.00 ± 4.93 / −15.13 ± 9.15 / −17.44 ± 5.43 |
| C | enter strong · opposite+take5 · fresh · cd60 · swing on-very · 500x | The least bad by its worst sample: the window's defaults | −4.94 ± 1.07 / −2.21 ± 1.69 / −0.52 ± 3.66 / −5.02 ± 2.81 |
| D | enter strong · opposite+take5 · fresh · cd60 · swing on · 500x | Among the three least bad by its worst sample | −5.45 ± 1.06 / −2.17 ± 1.69 / −0.52 ± 3.66 / −5.43 ± 2.83 |
| E | enter strong · opposite+take5 · fresh · cd60 · swing on-slope5 · 500x | Among the three least bad by its worst sample | −5.76 ± 1.05 / −2.17 ± 1.69 / −0.52 ± 3.66 / −5.43 ± 2.83 |
| F | enter turn · second+take5 · showing · cd60 · swing off · 500x | The best Turn entry by its worst sample | −6.28 ± 1.22 / −6.33 ± 1.78 / −5.61 ± 4.03 / −4.31 ± 3.23 |

In the window, Very strong also counts the crowd, which the backtest could not, so C, D and E enter on a stricter call there. A forward test needs hundreds of trades per bot before a few points of net % can be told apart (the standard errors above).
