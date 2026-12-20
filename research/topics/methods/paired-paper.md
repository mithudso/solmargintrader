# Paired paper experiments

Version 1.0.0 · Initial frozen replay, 20 December 2026

Run each experiment independently. None places an order or requires an exchange key.
The historical cuts were already examined. They are regression and sensitivity
checks. Only the short UTC interval designated below was set aside before it began.

## Decisions fixed before evaluation

| Question | Control | Comparison and failure condition |
| --- | --- | --- |
| Does waiting help? | Reverse every qualifying move after 3 seconds | Decide at 6 seconds on the identical asset, direction, magnitude, timestamp and receipt. Compare both against cash after costs. Reject duplicate decisions and report unmatched paths. |
| Are the forecasts useful while a reversal is pending? | Earlier means and the positive-wait training median | Compare absolute and squared error on all events, then on events still open immediately before the cutoff. Cap at 30 seconds. A zero-second hit at the cutoff remains unknown when deciding. The positive-wait-only comparison is retrospective. |
| Do early warnings translate into money? | No filter and holding cash | Compare risk, cost crossing, favorable excursion, positive net, joint rank, short wait and combinations on frozen inputs. A rule with no trades has zero return per signal and undefined return per trade. |
| Can a historical gate survive a change of payout? | Matched hypothetical Auto payouts | Reprice the same calls with Classic economics. Require 20 comparable earlier closes and positive totals with and without the best trade. Challenge conflicts, duplicates, missing horizons and noncausal closures. |
| Does the daily ETH screen add information? | All entries, all shorts, and exhaustive matched subsets | Keep signal dates and fixed $200 allocations. Match count, direction, then year and direction. Preserve the warmup, test each truncated history and compare financing, stress and loss of the largest wins. |
| Does the Kraken history gate add value? | Unfiltered and history-only accounts | Recompute each wallet with a positive prior sum, then omit its best one or two prior days. Test stale evidence, missing continuity and no recent fills. Separately force cash on the original best two days in hindsight and replay the entire path. |

The Jupiter model is frozen to the earlier training set. Use complete archived
marks for BTC, ETH, SOL and ZEC. A change of at least 3 basis points reserves
one minute. The reference replay checks 6,888 decisions across 55 fields against
the pinned independent export. Two seconds to enter, a 15-second hold and two
seconds to exit apply to both clocks. The simulated 1,000× loss barrier is
7 basis points for Classic. Compare 1- and 5-second delays and an adverse
0.5 basis point move on each fill separately. Returns are percentages of one
stake. A liquidation ends that stake. Never compound those returns.

The additional hour starts at 17:00 UTC on 20 December 2026 with a fresh
clock. Preserve that clock across 17:50 UTC. Separate the earlier observations,
any earlier trigger whose reserved minute touches the cutoff, and triggers at or
after the cutoff with a full minute strictly inside the hour. Declared before
17:50 UTC, the last group is a small prospective check. Bootstrap the earlier
reference only, resampling whole UTC blocks jointly across assets and clocks.
Use 10,000 draws and seed 20261220. The ranges are descriptive and cannot
correct for the limited market regimes or previous model selection.

The bot experiment isolates payout curves on the original 6,888 calls. It uses
a common two-second close delay. The Auto simulation normally delays longer.
Full history and the latest 1,000 records per asset are separate views.
Neither represents deployed bot entries or a continuous rolling retention replay.
The load test times the Node calculation on an isolated processor loop.

For ETH/USD, compare the same 25.3% target and original set of opportunities
between 29 April 2025 and 19 December 2026. Price a $2,500 account with 0.85%
cost per fill and four-hour financing. Stress at 0.90% per fill and twice the
upper carry estimate. Keep the earlier 18.4% target separate. Subsets include
the observed selection. Their counts describe overlap and exposure. Native
TradingView execution and intraday performance require separate evidence.

For Kraken spot, replay January 2025 through the 18 December 2026 liquidation
open on the existing BTC, ETH and SOL panel. This retrospective panel omits
other and delisted markets. Use independent $2,500 accounts, rolling Pro taker
tiers and 5 or 20 basis points of slippage per side. The eight turnover rules
and three controls keep their definitions in the turnover study. A midnight
decision uses 20 to 30 consecutive days of the independent control and first
affects the 04:00 open. Arithmetic deletion and forced cash on the two best
days are hindsight diagnostics. They cannot identify future winners. Keep
forward account coverage separate from simulated historical performance.

## Run the tests

Use Node 22 or later and the repository's research Python with NumPy and pandas.
Set REPO to the absolute checkout, PYTHON to its research interpreter, and OUT
to a new private output directory. The tests below use synthetic fixtures.

```sh
cd "$REPO"
node --test "$REPO"/research/paper_validation/*.test.mjs "$REPO"/research/paper_validation/*.test.cjs
"$PYTHON" -B -W error::ResourceWarning -m unittest discover -s "$REPO/research/tests" -p 'test_paper_validation_*.py'
```

## Reproduce the private runs

Keep the source data outside version control. Set ARCHIVE to the sealed oracle
archive root, MODEL to the installed private Classic fit, REFERENCE to the
compressed independent prediction export, ETH_STUDY to the pinned private
Pine study directory and KRAKEN to the original turnover archive. The ETH
harness needs the pinned PineTS 0.13.1 runtime or its offline cache. The Kraken
command defaults to a read-only snapshot of the paper walk. Supply
`--state` with the directory of a copied walk to hold its timestamp fixed.
New result files are exclusive. Use a fresh destination for each rerun.

```sh
set -eu
umask 077
cd "$REPO"
mkdir "$OUT"
LAB="$REPO/research/paper_validation"
node "$LAB/quotes.mjs" --archive "$ARCHIVE" --model "$MODEL" --reference "$REFERENCE" --output "$OUT/quotes.jsonl.gz"
node "$LAB/quotes.mjs" --archive "$ARCHIVE" --model "$MODEL" --reference "$REFERENCE" --fresh --output "$OUT/combined.jsonl.gz" > "$OUT/replay.json"
"$PYTHON" -B -m research.paper_validation.paired "$OUT/combined.jsonl.gz" --output "$OUT/paired.json"
node "$LAB/bots.mjs" --archive "$ARCHIVE" --quotes "$OUT/quotes.jsonl.gz" --output "$OUT/bots.json"
node "$LAB/eth.cjs" "$ETH_STUDY" "$OUT/eth.json"
"$PYTHON" -B -m research.paper_validation.kraken "$KRAKEN" --output "$OUT/kraken-replay.json"
```

Record the run version, input hashes and accepted predictions before comparing
results. The paper controls have no connection to order entry. A later
experiment should use new data and preserve this decision rule unchanged.
