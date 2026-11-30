# Short only on the 1000x scalp: does the ZEC short-only pattern hold?

Version: 1.1.0
Delta: the scalp window runs it (Short only or long only?, through SolTUI), `tools/scalp-sides.mjs`, and a reproduce command that does not depend on the PATH's python3 having numpy.
Date: 2026-11-29

## Question

The owner, 2026-11-29: "Before we had tested short only strategies very effectively, does that same pattern hold
here?" Here means the 1000x scalp window: 15 to 30 second calls, the window's own paper strategies, 500× to 1,000×.

## Answer

No. On the scalp, short-only did worse than long-only on all four recordings. No short-only strategy was positive
with 95% confidence on any of them. The earlier short-only result came from a ZEC market that fell 25.8% over its
21 days. Over seconds, the side of a trade mostly bets on which way the market drifts during the session, and every
recording here rose.

## The earlier result

[ZEC GUM at 25× on five-minute signals](results/zec_gum_25x_5m_directions.md): ungated Volty returned **+6.92%**
short-only, −1.99% long-only and +4.75% with both sides, over the 21 days from 2026-10-28 to 11-18 (01:10 UTC).
Short-only also beat the other two on all three frozen profiles. In the last seven days of that window, short-only
plain Volty lost 0.25%.

ZEC's price over the same window, from Binance's hourly ZECUSDT opens
(https://data-api.binance.vision/api/v3/klines):

| From | To | ZEC |
| --- | --- | --- |
| 2026-10-28 01:00 | 2026-11-18 01:00 | 1,300.6 → 965.0, **−25.8%** |
| 2026-10-28 01:00 | 2026-11-11 01:00 | −20.6% |
| 2026-11-11 01:00 | 2026-11-18 01:00 | −6.6% |

The window short-only won was a steady fall. In its last week ZEC still fell 6.6%, and short-only plain Volty
still lost.

## The scalp backtest, by side

The scalp backtest ([SCALP-PAPER-BACKTEST.md](SCALP-PAPER-BACKTEST.md)) replays all 936 paper strategies through
the window's own `AutoTrader`, with Jupiter's payout and the default paper timing. It now has a `--sides` option.
For each strategy it runs three accounts on each recording: both sides, short-only and long-only. A one-sided account
refuses every entry the other way, swings included, through the AutoTrader's own `block`, and keeps every closing
rule. Results are the mean net % of collateral per trade.

| Recording | Price drift | Short-only beat long-only | Median, short-only | Median, long-only | Two-sided run, median of its short trades / long trades | Best short-only |
| --- | --- | --- | --- | --- | --- | --- |
| Base, first 60% (39.9 coin-hours) | +264 bp | 246 of 936 | −5.2% | −3.3% | −4.5% / −2.2% | −0.9% ± 0.3 (1,053 trades) |
| Base, last 40% (26.4 coin-hours) | +136 bp | 329 of 936 | −3.5% | −2.8% | −3.3% / −2.1% | −0.5% ± 0.4 (544) |
| Live, `ticks-live` (3.6 coin-hours) | +358 bp | 0 of 936 | −12.2% | +1.9% | −12.7% / +0.2% | −1.7% ± 0.8 (71) |
| Live, `ticks-live-20261128` (3.8 coin-hours) | +260 bp | 4 of 936 | −9.1% | −3.8% | −10.1% / −5.1% | −1.0% ± 0.4 (86) |

Drift is each recording's log price change summed over its stretches (coins), and coin-hours are seconds of bars summed over coins. The strategies compared are those with at
least 20 trades on each side. ± is one standard error.

- No short-only strategy had a 95% lower bound above zero on any recording. On the first live recording, the one
  that rose most, 60 long-only strategies did. That is the rise, not the signal.
- On the first 60% of the base recording, a trade's price move averaged +0.26 bp short-only and +0.50 bp long-only,
  across the strategies. The median strategy still lost on both sides once the payout rules and the close fee were
  applied.

## The paper trades saved on 2026-11-29

The window's trade rows, from the paper bots and Paper Blitz, split the same way:

| Coin, engine | Span | Long, mean net | Short, mean net |
| --- | --- | --- | --- |
| ZEC, paper bots (272 trades) | 5 h | −5.7% ± 5.8 | −0.9% ± 6.3 |
| SOL, paper bots (117 trades) | 21 min | −21.3% ± 5.5 | +1.0% ± 6.3 |

On ZEC the two sides are within one standard error of each other. On SOL the price fell over those 21 minutes:
longs' moves averaged −2.1 bp and shorts' +2.2 bp, a mirror image.

## Why the pattern does not carry over

Five-minute trades, many of them over 21 days, add up the trend. A 25.8% fall over 21 days is about −0.1 bp a minute.
A scalp trade lasts 25 to 40 seconds, so the same fall is worth about 0.05 bp to it. That is small against the 1000x
close fee (2% of the collateral at 1,000×, about 0.2 bp of the price) and against a single session's swings, which
here ran +136 to +358 bp. Choosing a side on the scalp is therefore a bet on that session's direction, not an edge.

## What this does not establish

- All four recordings rose, so there is no falling recording to check that shorts lead there by the same margin.
  The direction of the gap follows the drift on every recording, which is what that explanation predicts.
- 936 strategies were tested on the same data, so the best of each kind looks better than it is.
- The base recording covers two coins, the live ones five, for about four hours each.

## Reproduce

From the scalp window: **Short only or long only?** under Paper bots (extension 0.44.0). It runs on this Mac through
SolTUI (the soltui command `scalp.sides`) and shows the table above in about four minutes.

From a terminal, the same helper:

```sh
cd /Users/mitch/dev/solmargintrader/extension && node tools/scalp-sides.mjs
```

It finds a Python with numpy by itself: `--python`, then `$SCALP_SIDES_PYTHON`, then `uv run --with numpy`. Plain
`python3 -m research.scalp_1s_export_calls` fails where the first `python3` on the PATH has no numpy, as it did for the
owner on 2026-11-29. The two steps by hand:

```sh
cd /Users/mitch/dev/solmargintrader
uv run --no-project --python 3.13 --with numpy python -m research.scalp_1s_export_calls \
  --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz --out /tmp/scalp-calls.jsonl.gz
cd extension && node tools/scalp-backtest.mjs --calls /tmp/scalp-calls.jsonl.gz --out /tmp/sides.json --sides
```

The result is in `research/json/scalp-side-split-20261129/summary.json.gz` (gzipped). For each strategy and
recording it holds the two-sided summary, its long and short trades, the short-only and long-only accounts, and the
recording's drift.
