# Jupiter Classic jump reversals

This is an offline study. Each event risks a separate unit of collateral on a reversal. No wallet, API key, order submission or execution service is involved.

## Reproduce the comparison

Use Python 3.14 or later with NumPy and pandas from the research environment. From the repository root, set `MARKET_ARCHIVE` to the local recorder archive and `STUDY` to a private output directory. Keep the raw recordings, venue identifiers and derived tables outside Git.

```sh
python -B -m research.jump_reversal.prepare "$MARKET_ARCHIVE" "$STUDY" --end-hour 20261220T09 --workers 2
python -B -m research.jump_reversal.score "$STUDY"
python -B -W error::ResourceWarning -m unittest discover -s research/tests -p 'test_jump_*.py'
```

The input layout is `$MARKET_ARCHIVE/<symbol>/<stream>/<YYYY-MM-DD>/<symbol>-<stream>-YYYYMMDDTHH.jsonl.gz`. Use closed UTC hours in recording order. The oracle stream needs asset `a`, mark `p`, exchange time `e` and receipt time `r` in milliseconds for BTC, ETH, SOL and ZEC. Additional streams are coinbase-depth, coinbase-trades, coinbase-book, gum-book, perps-book and optional forced-liquidations. Missing observations exclude the corresponding comparison. Preparation writes a sample manifest and a compressed event table per asset. Scoring checks the table hashes, then writes model parameters, thresholds, aggregate results and event decisions.

Archived forced prints can also be supplied under `$STUDY/okx` or `$STUDY/kraken`. Supply `<symbol>.csv.gz` with integer UTC milliseconds `t`, forced `side` (buy or sell), positive `usd` and distinct report `id`. Map symbols to half-open millisecond spans in `coverage.json`. In `manifest.json`, OKX uses `symbols[asset].sha256` and `coverage_sha256`. Kraken uses `digests[filename]` for both files. Missing feeds stay unavailable. Invalid hashes abort scoring. A valid digest authenticates consistency with the supplied manifest only.

## Six comparisons

| Signal | Information available at the decision |
| --- | --- |
| Book refill | Fraction of pre-jump depth depleted and restored on the jump-facing side of the Coinbase book. A moving price band cannot identify individual orders. |
| Trade exhaustion | Drop in aligned aggressive Coinbase volume between two adjacent two-second windows with a trade continuity check. |
| Venue divergence | Directional move still unsupported by both Coinbase and GUM midpoint changes. |
| Forced liquidations | Two or more aligned reports over five seconds, allowing one second for publication. Also test two and five seconds on OKX. Count partial fills of one Kraken order once. Declining open interest is a separate control. |
| Local scale | Absolute jump divided by root mean square mark returns over the preceding minute, excluding the jump. |
| Locked-horizon forecast | Asset-specific ridge regressions for the exit move, liquidation and net return using jump size, side, prior volatility, progress, retreat and last-second change. |

Reserve 60 seconds at the first single update of at least 3 bp in either direction. Decide three seconds after receipt. Enter at the first observed mark at least two seconds later. Hold 15 seconds and allow two more seconds for exit. Compare a five-second entry delay and a 20-second hold separately. A 7 bp adverse touch or the profit cap absorbs the position at the first observed crossing. Apply Classic's profit adjustment, progressive win fees and flat charge. Swaps, network fees, missing intratick crossings and actual fill latency remain unobserved.

Require a continuous minute of quotes after each jump, even after exit. This retrospective completeness screen can bias the sample. Exclude events spanning a period boundary. Fit before December 18, 2026 UTC, evaluate through December 20 at 08:00 UTC exclusive and report later observations separately. Use the training 80th percentile per asset and require positive signal strength, except that the forecast ranks even negative estimates. A separate exploratory screen uses the training 20th percentile of predicted bust risk.

Compare each selection with all events covered by that signal. Pool by event, so asset weights can change. Use 2,000 paired UTC-hour bootstrap draws and withhold intervals for selections spanning fewer than eight hours. These are exploratory intervals without a multiple-testing adjustment. Price retracement, risk prediction and net profitability are different outcomes. This retrospective test cannot establish that a single large trader caused a jump or that a strategy is safe to deploy.

## Product rules

- https://docs.jup.ag/user-docs/trade/1000x/trading.md
- https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees.md
