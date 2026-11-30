# HYPE and ZEC suites re-analysed after the `voltarget` cadence fix (2026-11-30)

Report version: 1.0.0. Research only, not investment advice. No order was placed and no account
was used.

## The short answer

- Three studies run between 2026-11-17 and 2026-11-30 sized every `voltarget` member wrongly:
  the 31-day HYPE and ZEC suites (`research/hype-suite/HYPE-31d`, `ZEC-31d`) and the 7-day
  Binance HYPE week (`research/json/hype-week-20261127`). They were re-analysed on their own
  frozen inputs with the fix.
- **Only rows with a `voltarget` member moved.** In each study 433,536 of the 491,712 strategy
  rows have no `voltarget` member, and not one of them changed. That is the check that nothing
  else in the code changed the results.
- **Three frozen selections change, and each gets worse.** In all three the broken `voltarget`
  had been selected because, sized almost to zero, it barely traded and lost least in
  validation:

| Study | Cadence, fee | Old pick: validation, test | Corrected pick | Validation, test (exits) |
| --- | --- | --- | --- | --- |
| HYPE-31d (Coinbase) | 1m, 25 bp | `voltarget`: -0.00%, -0.12% | ATR-sized trend + slope filter | -0.07%, -1.23% (9) |
| HYPE-31d (Coinbase) | 1m, 60 bp | `voltarget`: -0.02%, -0.34% | grid + slope filter | -0.80%, -0.89% (13) |
| HYPE week (Binance) | 1m, 60 bp | `voltarget` + slope filter: -0.22%, -0.52% | MA ribbon + slope filter | -2.91%, -14.79% (337) |

- Every other selection, ZEC's included, is identical. No conclusion of the original papers
  changes: nothing was validated before, and the corrected 1m picks lose more.

## What was wrong

`VolTargetTrend` was changed on 2026-11-17 (PR 235) to annualise volatility from the bar spacing.
The ZEC ensemble wrapper (`backtester/core/zec_ensemble.py`) and `research/scripts/zec_granular.py`
still divided `voltarget`'s annual target by the square root of the bars per year, the
compensation the old 365-day annualisation had needed. The two corrections compounded: on
one-minute bars the target was cut by sqrt(525,600 / 365), about 38 (the 1m `resolved_config`
reads `target_vol` 0.0158 for a 0.6 target), while the rule's volatility read 38 times higher
than before, so the position came out about 1,440 times too small and the member sat almost
flat. PR 432 removed the extra
scaling for `voltarget` and kept it for `garch_voltarget`, whose ensemble path still annualises
with 365.

## Which runs were affected

A run is affected if it used code with both the cadence-aware `VolTargetTrend` and the old
wrapper scaling. The plan of every `research.coin_week` run records a hash of every code file it
ran with, so this was checked rather than assumed:

- **Affected:** HYPE-31d and ZEC-31d (2026-11-27, plan commit `7badf70`) and the HYPE week
  (2026-11-27, plan commit `6c1f726`).
- **Not affected:** the ETH week and the native-pairs week of 2026-11-17. Their plans record the
  `signals.py` from before PR 235, when the wrapper's scaling was the correct compensation.
- **Not affected:** the running ZEC ensemble forward test. Its daemon runs a virtual environment
  installed before 2026-11-17 (`/Users/mitch/.venvs/zec-ensembles-20261110`).

## How it was re-analysed

`research/scripts/coin_week_reanalyze.py` (new) checks that the source study's raw inputs still
match the ledger they were analysed with, copies them byte for byte into a new directory, writes
a new plan with the source study's parameters and its original 1,707-template catalogue,
stamped with the current code, and runs the offline analysis there. Each run used the same
interpreter and library versions as the original (Python 3.15.2 for the 31-day suites,
3.13.12 for the HYPE week; numpy 2.5.5, pandas 3.1.1), so the code is the only difference.
The tool was hardened after a first pass (a code review added 19 tests and refusals for nested
output paths, a ledger that changes mid-copy and similar cases), and all three studies were then
re-analysed again with the final tool. Every result file of the second pass is byte-identical to
the first; the committed files are from the second. Neither the parameters nor the runtime differ
from the source plans (`parameter_changes` is empty and `runtime_differs` is empty in each
`reanalysis.json`). Fifteen code files differ from the original plans: the vol-target fixes of PR 432, the strategy
card edits of PR 430, and changes to the backtester's perps, leverage, report and types modules
and to `research/scripts/shape_study.py`. The row comparison below shows that only the `voltarget`
fix moved any number.

`research/scripts/coin_week_compare.py` (new) matches rows on candidate, filter, interval, fee
and split, and classes each candidate by whether its committee contains `voltarget`. It exits
non-zero if any row outside that class changed.

| Study | `voltarget` rows changed (1m / 5m / 10m / 1h, of 14,544 each) | Other rows changed (of 433,536) | Selections changed (of 12 or 16) |
| --- | --- | --- | --- |
| HYPE-31d | 9,164 / 8,036 / 5,524 / 0 | 0 | 2 of 12 |
| ZEC-31d | 9,160 / 8,736 / 8,948 / 40 | 0 | 0 of 12 |
| HYPE week | 9,360 / 9,288 / 8,700 / 4,488 | 0 | 1 of 16 |

The 1h `voltarget` rows of HYPE-31d did not move because 45 hourly bars never pass the rule's
warm-up. Each re-analysed run passed `research.coin_week --phase verify` (HYPE-31d 79
artifacts, ZEC-31d 78, the HYPE week 79 from its extracted archive; 491,712 strategy rows each).

## Where the results are

- `research/hype-suite/HYPE-31d/` and `research/hype-suite/ZEC-31d/` now hold the re-analysed
  runs. Each carries `reanalysis.json` (bound into its manifest), naming the source plan,
  manifest and input hashes, both runtimes and the changed code files. Its `source` field is a
  local copy of the 2026-11-27 run extracted from git at `090d95c`; that run is the one these
  files replace in git history. The `.npz` caches stay local, as before:
  `/Users/mitch/.local/share/solmargintrader/research/reanalysis-20261130/v2/`.
- `research/json/hype-week-20261127/` is republished at version 2.1.0 from the re-analysed full
  run; `publication.json` names both the original and the new full run, and the source manifest
  hash in its `reanalysis.json` equals the original publication's (`dbb064ba…`).
- The first-pass comparisons are in
  `/Users/mitch/.local/share/solmargintrader/research/reanalysis-20261130/` as
  `HYPE-31d-compare.json`, `ZEC-31d-compare.json` and `HYPE-week-compare.json`; the second pass
  compares the same (all three exit 0).

## Reproduce

```sh
cd /Users/mitch/dev/solmargintrader
OUT=/absolute/path/to/new-reanalysis
PYTHONPATH=. /Users/mitch/.venvs/solmargin-research/bin/python -m research.coin_week_reanalyze \
    --source <the 2026-11-27 HYPE-31d run> --output $OUT/HYPE-31d --workers 5
PYTHONPATH=. /Users/mitch/.venvs/solmargin-research/bin/python -m research.coin_week_compare \
    --old <the 2026-11-27 HYPE-31d run> --new $OUT/HYPE-31d --watch voltarget
```

The 2026-11-27 runs are in git history before this commit, and the HYPE week's original full run
is at `/Users/mitch/.local/share/solmargintrader/research/weekly-coin/HYPE-20261127-binance-usdt`.
