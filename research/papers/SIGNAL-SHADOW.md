# The signal shadow: how long a strong call keeps pointing the right way

Version: 1.1.0. Delta: the shadow by context: Very strong, the slope before the call, the chart shape and a V in its last third, and both together ("By context" below; 2026-11-29). Data: the 1s scalp study's recordings (Jupiter Pyth oracle ticks: the 33-hour BTC and ZEC base capture of 2026-11-16 to 2026-11-17, and the live recordings of 2026-11-27 and 2026-11-28). 2026-11-29.

The owner asked (2026-11-29): instead of looking only at the 30 second mark after a strong call, how long after the call is price more likely to go its way, and how long and how strong is that shadow after one strong call, two, three or four?

**Short answer.** Counted from the call, the shadow is strongest in the first seconds and fades steadily. Price was with the call 58% to 65% of the time after 1 second, 54% to 62% after 10 seconds and 49% to 55% after 30 seconds. On the base recording it was within about three points of a coin flip from a minute on. The average move in the call's favour grew to about +0.7 bp by 30 seconds and +1 bp by one to two minutes on the base recording. On the 11-28 live recording it had gone the other way by 60 seconds. Counted from 5 seconds after the call, when a paper entry lands, most of the shadow is gone: 49% to 54% at every lag on the base recording, 51% to 54% up to two minutes, with an average of +0.1 to +0.3 bp at 30 seconds. That is less than the 1000x close fee, and a win under 0.2 bp pays nothing. A second, third or fourth strong call the same way did not make the shadow longer or stronger in a way that held across the four samples.

Nothing here was traded. Every figure is a count over recorded prices.

## Method

- **The call** is the window's own: the weighted grid of sixteen tiles, replayed second by second with no look-ahead (`research/scripts/scalp_1s_experiments.py` `call_series`, the code behind the study's other tables). Strong means a weighted score of at least 0.75 one way.
- **An onset** is the first second of a run of strong seconds one way. Onsets the same way form a **streak** while each comes within 120 seconds of the one before and no strong call the other way comes between. The first onset of a streak is number 1, the next is 2, and so on; "5+" is the fifth and later.
- **The shadow** at a lag is the share of onsets after which price had moved the call's way that many seconds later (flat seconds left out), and the average move signed by the call, in basis points. It is measured on two clocks: **from the call**, and **from the entry**, which starts 5 seconds later, when a paper trade (and, roughly, a real press) lands.
- **Slices.** The base recording is split by time at 60%, as in the main study; an onset counts only when its longest lag (305 s) also falls inside its slice. The live recordings are read whole. The prior hit rates the call starts from are learned on the first 60% of the base recording, or on the whole of it for the live recordings.
- **Error bars.** Onsets overlap. Each 30 seconds of onsets is treated as one observation: the standard error of a rate is about 0.7 points on the first 60% of the base recording, 1.0 on the last 40% and 2.5 on each live recording.

Reproduce:

```sh
cd /Users/mitch/dev/solmargintrader
python3 -m research.scalp_1s_shadow --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz \
  --out research/json/scalp-1s-shadow-20261129/summary.json
python3 -m unittest research.tests.test_scalp_1s_shadow
```

`research/json/scalp-1s-shadow-20261129/summary.json` holds every curve, by streak position and clock, at 18 lags from 1 to 300 seconds, with counts and error bars.

## All strong calls, from the call

Each cell is the share with the call / the average move in bp.

| Set | 1 s | 3 s | 5 s | 10 s | 15 s | 20 s | 30 s | 45 s | 60 s | 90 s | 120 s | 180 s | 300 s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Base, first 60% | 62.6% / +0.28 | 60.3% / +0.46 | 58.8% / +0.53 | 56.8% / +0.66 | 55.2% / +0.66 | 54.6% / +0.66 | 53.2% / +0.67 | 53.2% / +0.82 | 52.9% / +0.96 | 52.7% / +1.08 | 52.1% / +1.04 | 51.2% / +0.83 | 50.6% / +0.47 |
| Base, last 40% | 63.9% / +0.31 | 62.3% / +0.50 | 61.4% / +0.60 | 57.6% / +0.70 | 56.1% / +0.79 | 55.5% / +0.82 | 54.5% / +0.84 | 52.7% / +0.84 | 53.3% / +0.90 | 51.6% / +0.92 | 51.6% / +1.15 | 52.9% / +1.53 | 50.3% / +1.29 |
| Live 11-27 | 64.6% / +0.25 | 62.6% / +0.42 | 62.0% / +0.39 | 61.9% / +0.64 | 59.6% / +0.60 | 58.0% / +0.55 | 53.1% / +0.27 | 50.3% / +0.12 | 51.6% / +0.15 | 52.3% / +0.16 | 50.6% / -0.55 | 48.4% / -0.29 | 49.0% / -0.90 |
| Live 11-28 | 57.9% / +0.12 | 57.1% / +0.18 | 56.2% / +0.23 | 53.6% / +0.25 | 53.3% / +0.25 | 50.8% / +0.12 | 49.2% / +0.01 | 49.4% / -0.08 | 47.5% / -0.53 | 50.3% / -0.04 | 47.9% / +0.10 | 47.0% / -1.04 | 45.1% / -0.74 |

## All strong calls, from the entry (5 seconds later)

| Set | 1 s | 3 s | 5 s | 10 s | 15 s | 20 s | 30 s | 45 s | 60 s | 90 s | 120 s | 180 s | 300 s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Base, first 60% | 52.6% / +0.07 | 52.7% / +0.08 | 52.2% / +0.12 | 51.3% / +0.13 | 51.1% / +0.13 | 50.6% / +0.14 | 50.7% / +0.19 | 51.1% / +0.39 | 51.3% / +0.47 | 51.2% / +0.55 | 50.7% / +0.51 | 50.1% / +0.24 | 49.6% / -0.03 |
| Base, last 40% | 53.7% / +0.03 | 52.6% / +0.05 | 51.3% / +0.10 | 51.4% / +0.19 | 51.4% / +0.23 | 50.7% / +0.28 | 50.5% / +0.23 | 50.3% / +0.26 | 50.5% / +0.26 | 49.5% / +0.35 | 50.1% / +0.51 | 51.7% / +0.96 | 49.0% / +0.68 |
| Live 11-27 | 55.0% / +0.06 | 56.7% / +0.14 | 58.3% / +0.25 | 55.7% / +0.21 | 54.5% / +0.16 | 52.1% / +0.02 | 50.0% / -0.04 | 49.5% / -0.26 | 47.6% / -0.25 | 51.0% / -0.30 | 48.0% / -0.95 | 48.1% / -0.62 | 48.3% / -0.90 |
| Live 11-28 | 54.0% / +0.03 | 53.4% / +0.02 | 51.8% / +0.02 | 50.4% / +0.01 | 49.4% / -0.11 | 47.5% / -0.15 | 48.4% / -0.16 | 47.1% / -0.44 | 47.0% / -0.73 | 48.8% / -0.29 | 45.0% / -0.23 | 44.9% / -1.31 | 44.3% / -1.02 |

## By place in the streak, from the call

"Clear until" is the longest lag at which the share was more than two standard errors above 50%. "Above half until" is the longest lag at which it was above 50% at all. Neither is a promise for the next lag.

| Set | Onset | n | 1 s | 5 s | 10 s | 30 s | 60 s | clear until | above half until |
|---|---|---|---|---|---|---|---|---|---|
| Base, first 60% | 1 | 3021 | 65.8% / +0.31 | 59.7% / +0.51 | 57.0% / +0.64 | 53.3% / +0.40 | 53.0% / +0.69 | 90 s | 300 s |
| Base, first 60% | 2 | 2126 | 60.6% / +0.24 | 58.2% / +0.49 | 56.0% / +0.45 | 51.6% / +0.35 | 52.8% / +0.71 | 60 s | 300 s |
| Base, first 60% | 3 | 1605 | 62.4% / +0.30 | 57.7% / +0.39 | 55.7% / +0.53 | 51.8% / +0.53 | 53.1% / +0.99 | 60 s | 180 s |
| Base, first 60% | 4 | 1219 | 63.2% / +0.26 | 60.5% / +0.68 | 57.6% / +0.65 | 53.2% / +0.77 | 54.0% / +1.22 | 60 s | 180 s |
| Base, first 60% | 5+ | 5585 | 61.5% / +0.28 | 58.5% / +0.57 | 57.1% / +0.78 | 54.1% / +0.96 | 52.6% / +1.14 | 120 s | 300 s |
| Base, last 40% | 1 | 1537 | 64.6% / +0.31 | 61.9% / +0.42 | 57.5% / +0.47 | 53.8% / +0.66 | 53.1% / +0.75 | 180 s | 300 s |
| Base, last 40% | 2 | 1160 | 62.5% / +0.20 | 60.0% / +0.44 | 54.7% / +0.47 | 54.6% / +0.85 | 53.9% / +0.77 | 180 s | 300 s |
| Base, last 40% | 3 | 880 | 64.8% / +0.30 | 60.6% / +0.65 | 57.2% / +0.71 | 55.1% / +1.10 | 54.0% / +1.23 | 240 s | 300 s |
| Base, last 40% | 4 | 701 | 62.9% / +0.23 | 63.8% / +0.74 | 60.8% / +0.98 | 54.2% / +0.91 | 52.6% / +0.73 | 180 s | 300 s |
| Base, last 40% | 5+ | 3008 | 64.0% / +0.37 | 61.3% / +0.70 | 58.2% / +0.82 | 54.8% / +0.84 | 53.3% / +0.97 | 60 s | 240 s |
| Live 11-27 | 1 | 211 | 69.7% / +0.46 | 69.4% / +0.66 | 67.9% / +1.07 | 54.3% / +0.88 | 56.9% / +1.06 | 90 s | 300 s |
| Live 11-27 | 2 | 160 | 66.9% / +0.17 | 64.9% / +0.43 | 60.5% / +0.60 | 52.5% / +0.72 | 50.6% / +0.74 | 20 s | 300 s |
| Live 11-27 | 3 | 128 | 58.0% / +0.15 | 52.5% / +0.39 | 57.1% / +0.22 | 47.7% / +0.11 | 53.9% / +1.24 | None s | 240 s |
| Live 11-27 | 4 | 100 | 61.1% / +0.24 | 60.2% / +0.22 | 59.6% / +0.68 | 55.0% / +1.12 | 54.5% / +2.02 | 5 s | 240 s |
| Live 11-27 | 5+ | 450 | 64.0% / +0.21 | 60.5% / +0.28 | 61.5% / +0.57 | 53.8% / -0.32 | 48.0% / -1.27 | 25 s | 45 s |
| Live 11-28 | 1 | 286 | 61.9% / +0.17 | 56.8% / +0.37 | 54.3% / +0.30 | 52.3% / +0.33 | 51.6% / -0.41 | 7 s | 300 s |
| Live 11-28 | 2 | 200 | 58.7% / +0.15 | 57.9% / +0.34 | 55.0% / +0.56 | 51.3% / +0.13 | 49.0% / -0.52 | 5 s | 240 s |
| Live 11-28 | 3 | 156 | 56.9% / +0.10 | 57.8% / +0.16 | 55.1% / +0.26 | 48.4% / +0.25 | 45.0% / -0.26 | 3 s | 120 s |
| Live 11-28 | 4 | 122 | 63.3% / +0.15 | 61.3% / +0.46 | 55.4% / +0.41 | 48.8% / -0.11 | 45.3% / -0.72 | 15 s | 40 s |
| Live 11-28 | 5+ | 390 | 53.2% / +0.06 | 52.6% / +0.04 | 51.3% / +0.01 | 46.2% / -0.35 | 45.3% / -0.66 | None s | 10 s |

## By place in the streak, from the entry

| Set | Onset | 1 s | 5 s | 10 s | 30 s | 60 s |
|---|---|---|---|---|---|---|
| Base, first 60% | 1 | 52.1% / +0.08 | 50.9% / +0.13 | 51.2% / +0.14 | 49.6% / -0.09 | 51.5% / +0.32 |
| Base, first 60% | 2 | 51.4% / +0.00 | 50.0% / -0.04 | 49.5% / -0.09 | 49.5% / -0.02 | 50.4% / +0.18 |
| Base, first 60% | 3 | 52.1% / +0.04 | 52.9% / +0.14 | 51.0% / +0.10 | 50.5% / +0.28 | 51.9% / +0.62 |
| Base, first 60% | 4 | 52.6% / +0.04 | 50.9% / -0.02 | 49.4% / -0.09 | 51.6% / +0.13 | 51.8% / +0.47 |
| Base, first 60% | 5+ | 53.6% / +0.10 | 53.8% / +0.21 | 52.4% / +0.25 | 51.5% / +0.41 | 51.3% / +0.62 |
| Base, last 40% | 1 | 54.1% / +0.04 | 49.6% / +0.05 | 49.8% / +0.04 | 50.2% / +0.23 | 51.3% / +0.31 |
| Base, last 40% | 2 | 53.2% / -0.02 | 49.5% / +0.03 | 49.8% / +0.18 | 50.4% / +0.46 | 52.4% / +0.32 |
| Base, last 40% | 3 | 52.2% / -0.01 | 51.8% / +0.06 | 53.3% / +0.42 | 51.5% / +0.53 | 50.2% / +0.60 |
| Base, last 40% | 4 | 51.7% / +0.01 | 53.2% / +0.23 | 51.3% / +0.14 | 50.6% / +0.17 | 50.0% / +0.09 |
| Base, last 40% | 5+ | 54.6% / +0.07 | 52.2% / +0.12 | 52.3% / +0.22 | 50.4% / +0.08 | 49.5% / +0.15 |
| Live 11-27 | 1 | 54.5% / +0.07 | 59.0% / +0.41 | 52.2% / +0.18 | 48.1% / +0.42 | 50.5% / +0.40 |
| Live 11-27 | 2 | 58.3% / +0.11 | 59.6% / +0.17 | 59.2% / +0.34 | 47.2% / +0.06 | 48.7% / +0.50 |
| Live 11-27 | 3 | 51.8% / -0.31 | 54.8% / -0.17 | 53.5% / +0.24 | 44.5% / -0.10 | 48.4% / +0.91 |
| Live 11-27 | 4 | 55.1% / +0.15 | 56.7% / +0.46 | 51.5% / +0.80 | 50.0% / +1.26 | 49.5% / +1.58 |
| Live 11-27 | 5+ | 54.9% / +0.13 | 58.9% / +0.29 | 57.7% / +0.04 | 53.4% / -0.57 | 45.2% / -1.62 |
| Live 11-28 | 1 | 56.7% / +0.07 | 50.9% / -0.06 | 51.2% / +0.02 | 48.9% / +0.08 | 53.0% / -0.74 |
| Live 11-28 | 2 | 49.4% / +0.06 | 50.3% / +0.22 | 47.2% / -0.00 | 49.5% / +0.07 | 46.9% / -0.70 |
| Live 11-28 | 3 | 51.4% / -0.02 | 53.3% / +0.10 | 54.2% / +0.40 | 57.1% / +0.04 | 51.0% / -0.45 |
| Live 11-28 | 4 | 59.3% / +0.07 | 50.8% / -0.05 | 50.8% / -0.06 | 43.8% / -0.63 | 42.7% / -1.33 |
| Live 11-28 | 5+ | 53.7% / -0.01 | 52.9% / -0.03 | 49.9% / -0.11 | 45.3% / -0.37 | 42.4% / -0.67 |

## Reading it

- **How long.** From the call, the shadow is clearly above a coin flip for about 1 to 3 minutes on the base recording and for 5 to 25 seconds on the live recordings. Its strength falls quickly: about half of the one-second edge is gone by 10 seconds on the base recording.
- **How strong.** On average under 1 bp in the call's favour at 30 seconds. The base recording's slow growth to +1 to +1.5 bp at two to four minutes did not appear on either live recording, which went the other way by then.
- **One, two, three or four.** No ordering held. On the last 40% of the base recording the third and fourth calls of a streak had the largest late moves (+2.5 to +3.2 bp at 180 to 240 seconds). On the first 60% of the same recording they did not, and on both live recordings the fifth and later calls were the worst, going against the call from about 20 seconds on. There is not enough here to trade a streak count.
- **For a trade.** The 5 second wait before a position starts takes most of the shadow. From the entry, the base recording's shares are 51% to 54% up to two minutes, and the live recordings' fall below 50% after 15 to 30 seconds. With the 1000x payout's 0.2 bp close fee on the position size and nothing paid on a win under 0.2 bp, an average of +0.1 to +0.3 bp is not a paying edge. This agrees with [the main study](SCALP-1S-STUDY.md): the call is a lean, not a rule that pays.

## By context: Very strong, the slope before the call, the shape

The owner's follow-up (2026-11-29): with a strong or Very strong call, does the shadow last longer when the slope before it was in its favour than when it was against it? If the chart is a V and price is in its last third, does that change how a strong buy or sell performs? And both together?

**Short answer.** The hunch that agreement makes the shadow last longer did not hold once the 5 second entry lag is counted. Three results held on all four samples, or on three of them:

1. **Very strong is sharper but shorter.** Counted from the call, it was right 2 to 8 points more often over the first 5 seconds than the strong calls that were not Very strong, on all four samples. Counted from the entry, it was right less often 30 seconds later than the strong calls that were not Very strong, on all four (46% to 50% against 51% to 52%; average −0.25 to +0.20 bp against +0.03 to +0.50). When everything agrees, the move has mostly been made.
2. **A slope against the call keeps more of the shadow than a slope with it.** With the trailing 30 second slope against the call, price went the call's way 30 seconds after the entry 50% to 55% of the time; with it in favour, 47% to 51%. The against case was ahead on three samples and level on the fourth. The 30 seconds that ended 10 seconds before the call told the same story on the live recordings (55% against 45% to 48%) and nothing on the base recording.
3. **A V in its last third helps; so does a range.** Over the trailing 30 seconds, a V rebound with price back in its top third (for a buy; an inverted V in its bottom third for a sell) was right 30 seconds after the call 55% to 62% of the time, against 49% to 55% for all strong calls, on all four samples. From the entry it was ahead on three of four. A call out of a range did better after the entry than one inside a trend the same way, on all four. Over the trailing 60 seconds the V in its last third made no difference.
4. **Both together.** A V in its last third (over 10, 30 or 60 seconds) with the 30 seconds before the call against it was the strongest combination after the entry: average +0.17, +0.62, +1.39 and +0.25 bp at 30 seconds on the four samples, and 57% to 61% right on the live recordings. Those live figures rest on about a hundred independent stretches each (standard error near 5 points). A V in its last third that continued a slope already in its favour did no better than any strong call.

The common thread is that a strong call that marks a turn, or comes out of a range, keeps more after a 5 second entry than one that extends a move already under way. Within that, a few points either way and averages under 1.5 bp are small against the 1000x payout (a 0.2 bp close fee on the position size; nothing paid on a win under 0.2 bp).

### Method

The onsets and the two clocks are those of the main study above. For each onset, from the bars up to it only (`research/scripts/scalp_1s_shadow_context.py`):

- **slopes**: the sign of the least-squares slope of the closes over the trailing 10, 30 and 60 seconds, as the window's slope ladder computes it, and over the 30 seconds that ended 10 seconds before the call. Each is *with* the call, *against* it, or flat.
- **shapes**: `shape_study.detect_shapes` over the trailing 10, 30 and 60 seconds. A V rebound for an up call (an inverted V for a down call) is split by where the last close sits in that window's range: the last third (top third for a buy, bottom for a sell, its move after the turn nearly done), the middle third or the first third. The opposite V, other shapes pointing with or against the call (trend, bowl, cap), and range or compression are kept apart.
- **Very strong** is as the window defines it but without the crowd, which the recordings do not hold: a strong call with the 5 and 10 second slopes and the 30 second shape all pointing its way.

A condition is reported only where it holds at least 30 independent 30 second stretches; the count is in brackets. About 45 conditions were measured on four samples, so a difference seen on one sample only can be chance. The findings above are the ones that held on three or four. "Clear until" (the longest lag more than two standard errors above 50%) grows with the number of onsets, so a common condition looks longer-lived than a rare one with the same rates. The tables give the rates instead.

Reproduce:

```sh
cd /Users/mitch/dev/solmargintrader
uv run --no-project --python 3.13 --with ./backtester --with pandas --with numpy python -m research.scalp_1s_shadow_context \
  --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz \
  --out research/json/scalp-1s-shadow-20261129/context.json
python3 -m unittest research.tests.test_scalp_1s_shadow_context
```

`research/json/scalp-1s-shadow-20261129/context.json` holds every condition's curve at 18 lags on both clocks.

### Very strong, from the entry, 30 seconds later

Share right / average bp (independent stretches).

| Condition | Base 60% | Base 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| all strong | 50.7% / +0.19 (4532) | 50.5% / +0.23 (2701) | 50.0% / -0.04 (378) | 48.4% / -0.16 (394) |
| Very strong (no crowd) | 49.6% / -0.07 (3586) | 50.4% / +0.20 (2439) | 49.3% / -0.18 (327) | 46.4% / -0.25 (330) |
| strong, not Very strong | 52.0% / +0.50 (3102) | 51.0% / +0.34 (1177) | 51.7% / +0.33 (187) | 52.0% / +0.03 (228) |
| Very strong + 60 s slope with | 49.3% / -0.03 (3052) | 50.4% / +0.11 (2107) | 49.3% / -0.18 (277) | 46.5% / -0.22 (277) |
| Very strong + 60 s slope against | 50.2% / -0.18 (1200) | 50.2% / +0.56 (754) | 49.2% / -0.20 (133) | 46.3% / -0.35 (126) |

### The slope before the call, from the call, 30 seconds later

| Condition | Base 60% | Base 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| 10 s slope with | 53.1% (4355) | 54.7% (2672) | 53.1% (367) | 49.3% (381) |
| 10 s slope against | 53.9% (1502) | 51.7% (288) | 53.2% (55) | 48.3% (85) |
| 30 s slope with | 52.3% (4138) | 54.7% (2484) | 52.4% (350) | 48.0% (362) |
| 30 s slope against | 56.0% (2158) | 53.6% (949) | 56.5% (131) | 53.3% (165) |
| 60 s slope with | 53.4% (4177) | 54.9% (2417) | 52.4% (332) | 47.7% (348) |
| 60 s slope against | 52.6% (1610) | 53.4% (900) | 55.2% (156) | 53.3% (163) |
| prior 30 s (ended 10 s before) with | 53.0% (3850) | 54.5% (2212) | 51.7% (305) | 45.4% (326) |
| prior 30 s (ended 10 s before) against | 53.6% (2509) | 54.6% (1348) | 55.8% (182) | 55.6% (218) |

### The slope before the call, from the entry, 30 seconds later

| Condition | Base 60% | Base 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| 10 s slope with | 50.6% / +0.13 (4355) | 50.7% / +0.25 (2672) | 50.1% / -0.03 (367) | 48.2% / -0.13 (381) |
| 10 s slope against | 51.2% / +0.50 (1502) | 46.7% / -0.09 (288) | 48.4% / -0.12 (55) | 49.6% / -0.38 (85) |
| 30 s slope with | 50.2% / +0.04 (4138) | 50.5% / +0.20 (2484) | 48.9% / -0.20 (350) | 47.0% / -0.22 (362) |
| 30 s slope against | 52.2% / +0.63 (2158) | 50.3% / +0.40 (949) | 55.4% / +0.78 (131) | 53.1% / +0.05 (165) |
| 60 s slope with | 50.8% / +0.30 (4177) | 50.8% / +0.17 (2417) | 49.7% / -0.19 (332) | 48.1% / -0.09 (348) |
| 60 s slope against | 50.1% / -0.20 (1610) | 49.4% / +0.46 (900) | 50.6% / +0.43 (156) | 49.0% / -0.33 (163) |
| prior 30 s (ended 10 s before) with | 50.7% / +0.21 (3850) | 50.4% / +0.12 (2212) | 47.5% / -0.37 (305) | 44.5% / -0.32 (326) |
| prior 30 s (ended 10 s before) against | 50.6% / +0.16 (2509) | 50.7% / +0.46 (1348) | 54.8% / +0.61 (182) | 55.0% / +0.12 (218) |

### The shape, from the call, 30 seconds later

| Condition | Base 60% | Base 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| 30 s shape: V in its last third | 54.7% (1123) | 56.0% (695) | 58.3% (74) | 62.1% (102) |
| 30 s shape: V, middle third | 54.6% (223) | 48.8% (79) | too few (11) | too few (14) |
| 30 s shape: other shape with | 51.8% (3395) | 54.2% (2213) | 52.5% (322) | 45.0% (317) |
| 30 s shape: other shape against | 55.6% (724) | 53.2% (268) | 60.0% (46) | 45.2% (50) |
| 30 s shape: range or compression | 54.1% (2181) | 55.4% (809) | 50.6% (110) | 55.3% (146) |
| 60 s shape: V in its last third | 50.9% (1429) | 51.3% (846) | 56.6% (104) | 50.2% (147) |
| 60 s shape: other shape with | 52.2% (2327) | 55.4% (1598) | 51.0% (257) | 46.8% (234) |
| 60 s shape: other shape against | 57.7% (604) | 56.4% (284) | 61.1% (47) | 60.3% (50) |
| 60 s shape: range or compression | 54.3% (2604) | 54.7% (1247) | 54.3% (143) | 49.3% (202) |
| V in its last third at 10, 30 or 60 s | 52.2% (2366) | 52.7% (1382) | 56.5% (166) | 52.3% (218) |

### The shape, from the entry, 30 seconds later

| Condition | Base 60% | Base 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| 30 s shape: V in its last third | 49.6% / +0.25 (1123) | 51.6% / +0.32 (695) | 62.9% / +0.58 (74) | 54.3% / +0.09 (102) |
| 30 s shape: V, middle third | 48.5% / +0.45 (223) | 45.3% / -0.59 (79) | too few (11) | too few (14) |
| 30 s shape: other shape with | 49.6% / -0.09 (3395) | 50.2% / +0.23 (2213) | 47.2% / -0.17 (322) | 45.4% / -0.26 (317) |
| 30 s shape: other shape against | 52.9% / +0.52 (724) | 49.5% / -0.46 (268) | 47.3% / -0.23 (46) | 33.9% / -1.98 (50) |
| 30 s shape: range or compression | 52.4% / +0.51 (2181) | 51.5% / +0.40 (809) | 54.3% / +0.09 (110) | 57.8% / +0.50 (146) |
| 60 s shape: V in its last third | 49.4% / -0.27 (1429) | 49.7% / +0.25 (846) | 46.7% / +0.88 (104) | 49.5% / +0.53 (147) |
| 60 s shape: other shape with | 48.6% / -0.04 (2327) | 50.5% / +0.14 (1598) | 48.7% / -0.51 (257) | 46.5% / -0.54 (234) |
| 60 s shape: other shape against | 54.7% / +0.80 (604) | 49.3% / +0.14 (284) | 55.6% / +0.35 (47) | 55.6% / +0.47 (50) |
| 60 s shape: range or compression | 52.4% / +0.50 (2604) | 51.1% / +0.32 (1247) | 53.9% / +0.30 (143) | 48.3% / -0.13 (202) |
| V in its last third at 10, 30 or 60 s | 49.6% / -0.01 (2366) | 50.2% / +0.24 (1382) | 52.0% / +0.56 (166) | 50.3% / +0.23 (218) |

### Slope and shape together, from the entry, 30 seconds later

| Condition | Base 60% | Base 40% | Live 11-27 | Live 11-28 |
|---|---|---|---|---|
| prior slope against + V in its last third (any window) | 49.4% / +0.17 (1282) | 51.7% / +0.62 (745) | 60.8% / +1.39 (94) | 56.7% / +0.25 (124) |
| 60 s slope against + V in its last third (any window) | 49.2% / -0.27 (914) | 49.6% / +0.56 (539) | 51.3% / +0.05 (90) | 53.0% / -0.08 (102) |
| 60 s slope with + V in its last third (any window) | 49.9% / +0.12 (1803) | 50.5% / +0.07 (1044) | 52.5% / +0.99 (109) | 48.5% / +0.45 (153) |
| 60 s slope with + 30 s shape with the call | 49.4% / +0.03 (3392) | 50.3% / +0.13 (2161) | 48.9% / -0.11 (299) | 46.8% / -0.14 (298) |
| 60 s slope against + 30 s shape with the call | 49.9% / -0.19 (1257) | 50.4% / +0.62 (767) | 50.2% / +0.13 (136) | 46.9% / -0.35 (127) |

### What it suggests for the window

Very strong, as the window builds it (0.31.0), selects calls whose move has largely been made by the time an entry lands. The setups that kept more after the entry were turns: a strong call against the slope before it, a call out of a range, and a V in its last third coming out of a slope the other way. None of this has been traded. Before anything leans on it, the window should score it live, as it does Very strong. The crowd vote is not in these figures; the market recorder has kept it since 2026-11-29.

## Limits

- One coin pair (BTC, ZEC) for the base recording and five coins for about 45 minutes each live. Telling a two-point difference apart needs days of ticks per coin.
- The 5 second entry clock is the owner's estimate of the press lag. A shorter real lag would keep more of the shadow; the curve from the call shows how much.
- The streak gap (120 s) is a choice. It was set before the results were read and not tuned.
