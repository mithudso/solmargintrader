# The signal shadow: how long a strong call keeps pointing the right way

Version: 1.0.0. Data: the 1s scalp study's recordings (Jupiter Pyth oracle ticks: the 33-hour BTC and ZEC base capture of 2026-11-16 to 2026-11-17, and the live recordings of 2026-11-27 and 2026-11-28). 2026-11-29.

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

## Limits

- One coin pair (BTC, ZEC) for the base recording and five coins for about 45 minutes each live. Telling a two-point difference apart needs days of ticks per coin.
- The 5 second entry clock is the owner's estimate of the press lag. A shorter real lag would keep more of the shadow; the curve from the call shows how much.
- The streak gap (120 s) is a choice. It was set before the results were read and not tuned.
