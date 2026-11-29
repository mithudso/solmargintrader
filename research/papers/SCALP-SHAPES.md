# Chart shapes on one-second bars: what followed each shape over 5 to 60 seconds

Version: 1.0.0. Data: the 1s scalp study's recordings (Jupiter Pyth oracle ticks: the 33-hour BTC and ZEC base capture of 2026-11-16 to 2026-11-17, and the live recordings of 2026-11-27 and 2026-11-28). 2026-11-29.

The owner asked (2026-11-29) for the shape-aware study's "graph shape" analysis ([SHAPE-AWARE-SPOT.md](SHAPE-AWARE-SPOT.md), `research/scripts/shape_study.py` `detect_shapes`) on the 1s scalp window's timeframes: 5, 10, 15, 20, 30 and 60 seconds. The window now shows the shape over each of those windows (the **Shapes** table) and, beside it, what followed that shape on the recording.

**Short answer.** At 5 and 10 seconds the shape says a little about the next 5 or 10 seconds, and it says it as continuation. After a trend down or a cap over the last 5 seconds, the next 5 seconds were up only 42% of the time on the base recording (moves of zero left out). After a trend up or a bowl, they were up 52% to 53%. A range was in between, at 47% to 49%. The same ordering held at 10 seconds, by a smaller margin, and on both halves of the base recording. By 30 seconds the shapes are within about four points of each other, and at 60 seconds the order is gone. On the live recordings the same order held at 5 to 15 seconds: after a trend up, 53% to 58% up; after a trend down, 39% to 49% up. The moves are fractions of a basis point, smaller than the 1000x close fee.

Nothing here was traded. Every figure is a count over recorded prices.

## Method

- **The detector** is `detect_shapes` from the shape-aware study, unchanged, run on one-second bars (high, low and close of each second) with its window set to 5, 10, 15, 20, 30 or 60 bars. The study's own minimum window is 12; the scalp windows of 5 and 10 run the same arithmetic on fewer bars (`min_window=5`), so their labels are noisier. Labels: range (path efficiency under 0.25), trend up or down, V rebound and inverted V (each half moving more than twice the window's one-bar noise), bowl and cap (a parabola with R² of at least 0.80 and its turn inside the window), compression (falling highs, rising lows). Later rules win, as in the study.
- **What followed**: for each second with a label, the move over the next `window` seconds. "Up" is the share of seconds after which price was higher, with moves of zero left out; "bp" is the average move. The share in brackets is how often the shape was the label at that window.
- **The window's port** (`extension/src/1000x/scalp-shapes.js`) is checked against this detector on 240 recorded points (`extension/test/fixtures/1000x-scalp-shapes-parity.json`): 239 agree. The one that differs has a band width of about −4×10⁻⁷ that floating point puts on the other side of zero.
- **Error bars.** Seconds overlap. Counting each 30 seconds as one observation, a rate has a standard error of about 0.7 to 1.5 points on the base recording for the common shapes, and 2.5 to 5 points on each live recording.

Reproduce:

```sh
cd /Users/mitch/dev/solmargintrader
uv run --no-project --python 3.13 --with ./backtester --with pandas --with numpy python -m research.scalp_1s_shapes \
  --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz \
  --out research/json/scalp-1s-shapes-20261129/summary.json \
  --js extension/src/1000x/scalp-shapes-data.js --fixture extension/test/fixtures/1000x-scalp-shapes-parity.json
python3 -m unittest research.tests.test_scalp_1s_shapes
```

The window quotes the whole base recording's figures (`extension/src/1000x/scalp-shapes-data.js`), and only for a shape seen in at least 30 independent 30 second stretches.

## Base recording, first 60%

Each cell: share up / average bp (share of seconds with that label).

| Shape | 5 s | 10 s | 15 s | 20 s | 30 s | 60 s |
|---|---|---|---|---|---|---|
| trend_up | 52.1% / +0.33 (24%) | 51.2% / +0.32 (25%) | 49.7% / +0.33 (23%) | 49.1% / +0.16 (21%) | 48.4% / -0.09 (17%) | 50.4% / +1.12 (12%) |
| bowl | 51.9% / +0.34 (17%) | 50.3% / +0.26 (11%) | 50.1% / +0.35 (10%) | 50.1% / +0.36 (10%) | 49.6% / +0.18 (9%) | 49.8% / +0.35 (8%) |
| v_rebound | – | 52.5% / +0.60 (1%) | 51.9% / +0.29 (4%) | 50.4% / +0.39 (5%) | 49.8% / +0.36 (8%) | 47.3% / -0.24 (11%) |
| range | 48.8% / +0.08 (13%) | 48.8% / +0.06 (21%) | 48.3% / -0.04 (23%) | 48.6% / -0.03 (26%) | 49.0% / +0.14 (29%) | 47.9% / -0.12 (37%) |
| compression | 49.4% / +0.13 (2%) | 48.1% / +0.08 (1%) | 47.5% / -0.17 (1%) | 49.2% / +0.04 (1%) | 47.7% / -0.02 (1%) | 49.9% / +0.59 (0%) |
| inverted_v | – | 47.7% / -0.16 (2%) | 45.2% / -0.36 (4%) | 46.9% / -0.04 (6%) | 46.9% / -0.17 (8%) | 47.6% / +0.16 (11%) |
| cap | 42.5% / -0.33 (16%) | 43.7% / -0.36 (11%) | 45.3% / -0.31 (10%) | 46.3% / -0.30 (9%) | 49.4% / +0.23 (8%) | 50.7% / +0.93 (7%) |
| trend_down | 41.5% / -0.28 (30%) | 44.9% / -0.24 (28%) | 46.2% / -0.16 (25%) | 47.0% / -0.04 (23%) | 48.3% / -0.03 (20%) | 47.6% / -0.23 (14%) |

## Base recording, last 40%

| Shape | 5 s | 10 s | 15 s | 20 s | 30 s | 60 s |
|---|---|---|---|---|---|---|
| trend_up | 52.9% / +0.32 (23%) | 50.8% / +0.37 (26%) | 51.1% / +0.48 (24%) | 50.8% / +0.49 (22%) | 49.9% / +0.71 (19%) | 48.6% / +0.62 (14%) |
| bowl | 53.0% / +0.35 (17%) | 51.5% / +0.25 (12%) | 51.4% / +0.22 (11%) | 51.6% / +0.27 (10%) | 49.5% / +0.17 (9%) | 47.8% / +0.27 (8%) |
| v_rebound | – | 51.0% / +0.27 (1%) | 49.1% / +0.24 (4%) | 50.1% / +0.54 (5%) | 49.5% / +0.38 (7%) | 49.8% / +0.56 (11%) |
| range | 47.1% / -0.01 (13%) | 48.6% / +0.04 (19%) | 48.0% / -0.07 (22%) | 47.2% / -0.08 (23%) | 46.6% / -0.35 (27%) | 47.5% / -0.30 (34%) |
| compression | 44.9% / -0.15 (2%) | 47.5% / -0.18 (1%) | 46.8% / -0.26 (1%) | 48.7% / +0.49 (1%) | 45.5% / -0.50 (0%) | 44.3% / -2.38 (0%) |
| inverted_v | – | 45.0% / -0.27 (1%) | 46.5% / -0.20 (4%) | 46.8% / -0.35 (6%) | 48.7% / -0.46 (8%) | 49.4% / +0.45 (11%) |
| cap | 41.7% / -0.31 (16%) | 43.9% / -0.29 (11%) | 45.9% / -0.28 (10%) | 45.7% / -0.47 (9%) | 46.0% / -0.41 (8%) | 47.4% / -0.21 (7%) |
| trend_down | 41.6% / -0.25 (29%) | 45.0% / -0.30 (28%) | 47.0% / -0.27 (26%) | 48.2% / -0.23 (24%) | 48.8% / +0.14 (21%) | 50.1% / -0.12 (15%) |

## Live recording, 2026-11-27

| Shape | 5 s | 10 s | 15 s | 20 s | 30 s | 60 s |
|---|---|---|---|---|---|---|
| trend_up | 54.8% / +0.47 (22%) | 58.3% / +0.93 (26%) | 57.4% / +1.09 (25%) | 53.0% / +1.08 (25%) | 49.1% / +0.94 (23%) | 51.3% / +1.17 (17%) |
| bowl | 50.0% / +0.20 (17%) | 50.7% / +0.56 (12%) | 52.9% / +0.75 (11%) | 54.6% / +0.76 (10%) | 49.2% / +0.83 (10%) | 47.8% / +1.65 (10%) |
| v_rebound | – | 56.3% / +0.75 (1%) | 55.2% / +1.17 (3%) | 54.3% / +1.43 (4%) | 52.5% / +1.56 (6%) | 57.7% / +2.30 (10%) |
| range | 46.4% / +0.12 (16%) | 45.3% / +0.04 (20%) | 44.5% / +0.22 (21%) | 47.3% / +0.56 (20%) | 52.9% / +1.45 (20%) | 53.3% / +1.73 (23%) |
| compression | 44.2% / -0.04 (2%) | 33.9% / -0.28 (1%) | 43.1% / +0.39 (1%) | 43.2% / -0.71 (1%) | 55.6% / +2.88 (0%) | 53.1% / +3.31 (0%) |
| inverted_v | – | 52.5% / -0.03 (1%) | 40.6% / -0.32 (2%) | 41.3% / +0.37 (4%) | 46.6% / +0.46 (6%) | 57.2% / +1.97 (10%) |
| cap | 46.0% / -0.04 (17%) | 44.3% / +0.05 (10%) | 45.8% / +0.20 (10%) | 42.9% / -0.03 (9%) | 45.1% / +0.13 (9%) | 71.5% / +3.80 (9%) |
| trend_down | 42.6% / -0.03 (25%) | 39.2% / -0.11 (28%) | 39.8% / +0.03 (28%) | 42.8% / +0.39 (27%) | 44.1% / +0.93 (25%) | 48.7% / +2.31 (21%) |

## Live recording, 2026-11-28

| Shape | 5 s | 10 s | 15 s | 20 s | 30 s | 60 s |
|---|---|---|---|---|---|---|
| trend_up | 56.6% / +0.30 (26%) | 53.1% / +0.44 (28%) | 53.0% / +0.53 (26%) | 50.8% / +0.52 (24%) | 52.1% / +0.28 (21%) | 43.5% / -1.46 (15%) |
| bowl | 55.6% / +0.22 (18%) | 52.7% / +0.31 (11%) | 58.3% / +0.77 (9%) | 60.3% / +1.11 (9%) | 48.6% / +0.79 (9%) | 46.7% / -0.07 (7%) |
| v_rebound | – | 49.5% / -0.08 (2%) | 48.6% / -0.04 (4%) | 56.5% / +0.66 (6%) | 60.8% / +1.01 (7%) | 58.9% / +1.13 (13%) |
| range | 47.4% / -0.03 (15%) | 50.3% / +0.16 (21%) | 49.8% / +0.18 (23%) | 50.2% / +0.10 (24%) | 54.8% / +0.56 (28%) | 56.7% / +1.64 (34%) |
| compression | 50.0% / -0.14 (2%) | 48.0% / +0.23 (1%) | 59.2% / +0.11 (1%) | 44.0% / -0.40 (1%) | 48.8% / +0.70 (1%) | 55.0% / -2.40 (0%) |
| inverted_v | – | 53.8% / +0.20 (1%) | 51.3% / +0.13 (4%) | 60.4% / +0.54 (5%) | 49.0% / -0.20 (7%) | 63.0% / +2.67 (12%) |
| cap | 48.2% / +0.03 (18%) | 48.1% / +0.01 (11%) | 48.6% / +0.09 (10%) | 52.9% / +0.30 (9%) | 56.6% / +0.66 (9%) | 47.0% / -0.02 (8%) |
| trend_down | 46.2% / -0.07 (23%) | 47.6% / +0.00 (26%) | 49.3% / +0.11 (25%) | 52.5% / +0.25 (22%) | 59.1% / +0.97 (19%) | 69.9% / +2.81 (12%) |

## Reading it

- **Continuation, briefly.** The shapes that point one way were followed by more of the same over the next few seconds, and less so the longer the window. That fits the main study: one-second readings carry a small, short-lived trend.
- **No shape is a trade by itself.** The largest average move after a shape at 5 to 20 seconds is about half a basis point. A 1000x trade pays its 0.2 bp close fee on the position size and nothing on a win under 0.2 bp, and a paper trade lands 5 seconds after the call.
- **Rare shapes.** V rebound, inverted V and compression are a few percent of seconds or less, and their figures move between halves of the recording. They are shown, not relied on.
- **Very strong** uses the shape over the call's timeframe as one of its five votes (an up shape for an up call). That choice was made before these figures were read, and was not tuned to them.

## Limits

- Two coins for the base recording, five for about 45 minutes each live.
- One-second bars from the oracle stream: a second with no tick repeats the last price, which makes flat stretches look like ranges.
- The 5 and 10 second windows are under the study's own minimum of 12 bars.
