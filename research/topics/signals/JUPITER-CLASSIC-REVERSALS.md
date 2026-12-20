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

## Frozen liquidation screen

Use the original experiment directory as `PRIOR` and a fresh private directory as `VALIDATION`. The validation module checks the original decision and result SHA-256 values before reading the new evaluation. It requires the exact original study, including its archived liquidation inputs as reflected in the saved decisions. A different training run needs a separately specified benchmark. The source tree contains no private captures.

```sh
python -B -m research.jump_reversal.prepare "$MARKET_ARCHIVE" "$VALIDATION" --end-hour 20261220T13 --workers 2
python -B -m research.jump_reversal.risk_validation "$MARKET_ARCHIVE" "$PRIOR" "$VALIDATION" --until 20261220T1510
```

Supply separate public forced-order archives in each evaluation directory under the venue names described above, including the forward subdirectory for the final window. A missing venue stays unavailable. Venue reports have assumed delays and limited coverage. Two aligned reports can come from the same liquidation. Open interest alone cannot establish who traded.

The original evaluation ends at 08:00 UTC on December 20. The next comparison uses previously unexamined closed hours from 10:00 through 14:00 UTC exclusive that day. The optional `--until` window begins at 15:00 UTC, after the rules were frozen, and ends at the specified exclusive UTC minute. The first run seals recorded public streams and one warm-up hour in a private archive. Replays verify its membership, record count, time bounds and hashes. Keep the same cutoff on replay. Withhold the incomplete final minute of potential triggers so no outcome crosses the cutoff. This is a paper replay of new observations. No trades or keeper fills were recorded.

Apply the original coefficient matrix, feature transforms, signal thresholds and risk cutoffs to each asset without fitting them again. Reproduce the earlier selections before scoring later signals. The tests cover all six signals separately and include an unfiltered reference plus a Kraken liquidation control. Overlapping rules cannot be added together as a portfolio.

| Test | Comparison and interpretation |
| --- | --- |
| Selective risk | Keep a signal if its predicted liquidation probability is at or below the asset's training 20th percentile. Compare accepted and rejected trades, coverage and mean per original signal with skipped trades in cash. Exclude missing predictions from both sides and count them separately. A fully skipped group earns zero per signal but has no accepted-trade mean. |
| Calibration | Compare Brier loss against the training frequency. Show observed and predicted liquidation rates in fixed probability ranges split at 10%, 20%, 30% and 50%. Lower squared error can reflect better ranking without better calibration. |
| Path and costs | Record first liquidation time, best and worst excursions before absorption and break-even touches. Distinguish terminal moves too small to pay costs from favorable moves after liquidation. Neither a peak nor a trough is available to a live decision. |
| Execution | Replace both two-second delays by one or five seconds. Separately charge 0.5 bp adverse movement on each fill or one extra percent of collateral per trade. The external expense can take a total loss to 101%. Compare fee removal with a symmetric gross control preserving the original barriers. These are sensitivities, not measured execution prices. |
| Temporal validation | Score the periods independently. Estimate paired intervals on the original signal timestamps using 2,000 shared UTC-hour resamples when eight or more hours are available. Tiny later windows cannot establish durability. |

A secondary control added after inspecting the first extension computes the exact expected mean of random subsets with the same retained count in each asset. Weight each asset's unfiltered mean by its retained count. This separates less exposure from better selection. It is exploratory and uses hindsight to match counts.

The aggregate JSON includes period definitions, provenance, calibration and every rule by asset. The compressed decision table includes the execution scenarios on each event. Both remain private. Rerunning the validation in the same directory replaces these two derived outputs.

## Joint path forecasts

Use the original research output, the completed risk validation including its first pilot, and a separate private output directory. The runner verifies the prior results, event table and pilot snapshot by checksum. Repeats require the same frozen fitted parameters. The forward option seals the public recording only after the end of the registered window. Subsequent runs read the sealed copy.

```sh
python -B -m research.jump_reversal.joint_study "$MARKET_ARCHIVE" "$PRIOR" "$VALIDATION" "$JOINT" --forward
```

Each asset uses the same single-update jump of at least 3 bp and a one-minute cooldown. Decide three seconds after receipt. A separate six-second replay takes the original triggers, requires fresh observations again, updates the inputs and moves both fills. Comparing the two does not double the number of independent events. Price inputs stop strictly before decision time. Use only jump magnitude, sign, prior local volatility, signed progress, retreat from the extreme and last-second movement.

| Forecast | Realized label | Standalone selection |
| --- | --- | --- |
| Early liquidation | First observed bust by 15 seconds after fill, including the boundary | Low probability |
| Break-even first | Favorable mark strictly clears the nonlinear cost hurdle before liquidation and by scheduled exit | High probability |
| Maximum favorable excursion | Best move in basis points through absorption or scheduled close | High forecast |
| Remaining duration | Seconds to the first half retracement, zero if already crossed, capped at 30 seconds from decision | Short forecast |
| Net return | Realized percentage of one fixed stake after fees and absorption | High forecast |

Fit 80 nearest neighbors separately per asset and decision time on complete observations before December 18, 2026 UTC. Standardize from the fit sample and clip at five standard deviations. Average all five outcomes over the same neighbors. Reserve 40% of training as warmup and generate predictions in three successive fifths with a full minute of label separation. The five earlier predictions enter a ridge fit for realized net return. The penalty is 0.05 times sample size with a free intercept.

The primary rule requires positive joint expected net. Compare with cash, taking every eligible reversal and the original three-second risk screen. Standalone rules use the favorable fifth of earlier validation scores as an inclusive threshold. Ties and distribution shifts change the fraction accepted. The secondary joint ranking threshold uses nested predictions from the last two fifths. Refit the joint regression without each input to measure its incremental contribution. Thresholds never use the evaluation outcomes.

Historical and later windows match the risk study. Its 15:00–15:10 pilot is also previously observed. The separate December 20, 2026 window runs from 15:25 to 15:40 UTC and requires the full minute after each trigger to fit strictly inside it. A complete observed path is a retrospective data-quality requirement. It can select easier periods and is unavailable when placing a trade.

Score binary forecasts with Brier loss and continuous means with root mean squared error. Also report descriptive mean absolute error. The per-asset training mean is the reference. An exploratory duration diagnostic restricts evaluation to positive remaining times and includes training means and medians for that subset. An observation exactly at the cutoff may resolve a duration without entering the forecast. Treat this subset as descriptive. A capped wait supplies no evidence of the eventual turn time. A favorable mark during the lock can disappear before a close is possible.

Report return per accepted trade and per opportunity with cash for skips. Include the same matched-count, paired hourly interval, delay and slippage comparisons as above. An empty selection has no trade return. Include every rule, even when a threshold accepts nothing. Interpret isolated asset wins cautiously given the shared events, repeated comparisons and small later samples. The fixed model assumes a bust at first eligibility, two seconds of delay each way and immediate submission at the first manual close time for Classic. It cannot establish actual fills, keeper timing, or the identity or motivation of a trader.

## Product rules

- https://docs.jup.ag/user-docs/trade/1000x/trading.md
- https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees.md
