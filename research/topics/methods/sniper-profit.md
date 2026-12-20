# Sniper profitability and ETH breakout alternatives

Version 1.0.1 · 20 December 2026 · Added the reserved replay and selection audit

The constrained policy never entered in either descriptive window. Its return
per opportunity was zero. Its return per trade is undefined. At 500× the
loss from following a turn was smaller, but still substantial. Keep this
experiment in paper mode. None of the results justify using leverage.

## Sniper

The model uses known receipts of BTC, ETH, SOL and ZEC Pyth marks in UTC.
Training ran from Dec 16 at 12:00 to Dec 18 at 00:00. The historical replay
covers Dec 18–19 and the later replay covers Dec 20 from 00:00 to 20:00.
These windows were known at design time. A separate forward check reserved
Dec 20 from 20:45 to 21:00. Windows are half open and always start fresh.
The short reserved sample is a timing check. Each independent policy
uses one stake at a time per market. Net is a percentage of stake after
the Classic formula, including its fee and profit haircut.

| Experiment | Historical trades | Mean net | Later trades | Mean net |
| --- | ---: | ---: | ---: | ---: |
| Follow at 1000× | 28,378 | −17.27% | 11,764 | −16.66% |
| Follow at 500× | 27,509 | −8.66% | 11,472 | −8.46% |
| Fade at 1000× | 28,576 | −18.74% | 11,815 | −18.21% |
| Estimated net positive, Follow 1000× | 0 | — | 0 | — |
| Remaining distance and time hurdle | 25,673 | −17.30% | 10,135 | −16.79% |
| Best positive ordinary net at 1000× or cash | 49 | −37.45% | 22 | +30.32% |
| Adaptive direction and leverage, both costs positive | 49 | −36.29% | 21 | +26.61% |
| Fade on exhaustion, otherwise follow | 28,413 | −17.51% | 11,780 | −16.77% |
| Follow on BTC and ETH agreement, SOL or ZEC only | 11,773 | −17.37% | 4,832 | −16.68% |
| Regime-conditioned positive net under stress, Follow 1000× | 0 | — | 0 | — |
| At least 5% estimated chance of doubling, Follow 1000× | 3,772 | −18.27% | 1,295 | −16.34% |
| Combined policy and each of four omission tests | 0 | — | 0 | — |

There were 150,453 and 62,070 fully observed opportunities. The remaining
200 and 75 were censored. A turn or five-second refresh can share much
of its future path with another observation. Of 2,204 and 719 overlapping
1000× Follow doubles, the one-position Follow book caught 431 and 123.
The combined policy missed all of them. At 500×, historical Follow busts
fell from 9.97% to 1.11%. The clocks release at different times.

Price turns require a 3 bp reversal. Use 30 seconds of continuous history.
Regimes use the range of the trailing buffer, up to 33 seconds. Below
5 bp is quiet and at least 20 bp is volatile. Between them, drift of
at least 65% of range signals trend. Other cases are range-bound.
Directional speed, acceleration, prior leg size, progress, age, retracement
and the latest strictly earlier BTC and ETH receipts define additional
groups. Missing references remove that input. Cohorts need 60 examples.
Each finer match receives weight n/(n+100) against the earlier estimate.
These grades describe sample support. Estimates share observations.

Remaining distance measures the furthest additional favorable move in
30 seconds or before the next opposite confirmation. Time measures when
that extreme first occurred. Both are zero for no extension. Historical
absolute errors improved from 3.09 to 2.94 bp and 8.82 to 8.63 seconds
against the unconditional per-market model. Later they improved from
2.94 to 2.73 bp and 9.15 to 8.92 seconds. The corresponding trading
hurdle of 2.633 bp and two seconds lost money.

The first exchange mark at least two seconds after the receipt opens the
simulation. Every subsequent mark can bust or cap it, including during
the 15-second lock. Close delay is five seconds. Stress uses ten seconds
and 0.5 bp adverse movement on both fills. Require 45 seconds of clean
subsequent records for comparisons. An incomplete attempted entry still
reserves the position. The live panel settles observable trades as they
finish and counts interruptions separately. The archive lacks venue
fills, book depth, verified feed IDs and account state. Synthetic source
identities isolate markets. All figures are simulations.

The combined rule ranks Follow and Fade at 500× through 1000× by 100×,
requires positive ordinary and stressed net and accepts modeled bust
probability up to 12%. Follow normally stops on exhaustion or two
opposing peers. A modeled doubling chance of at least 5% can override
only that veto. Exhaustion requires a prior two-second move of at least
1 bp, a slowdown of at least 1 bp and either a stall or a 1 bp retracement.
Omitting peer, regime, exhaustion or large-winner logic separately left
coverage at zero. Their marginal benefit remains unidentified. Report
matched skips, independent stress clocks and overlapping opportunity
statistics separately from closed trades.

## Reserved replay and selection audit

The 15 minutes starting at 20:45 UTC yielded 744 decisions with 705
complete paths. The combined policy and the adaptive comparison stayed
flat. Four overlapping 1000× Follow opportunities doubled. The independent
Follow book caught one and lost 15.95% per entry across 137 trades.
At 500× it lost 7.58% per entry across 133 trades. Distance error was
2.62 bp versus 2.84 bp for the symbol baseline. Time error was 8.34
versus 8.44 seconds. The sample covers only a fraction of an hour.

An audit of the two earlier periods explains the zero entries. All
80 positive adaptive forecasts were 900× fades of volatile ZEC, each
with modeled bust risk of 25.52%. The 12% ceiling ruled them out.
The unconstrained comparison skipped ten busy signals, lost 17.42%
per entry across the remaining 70 and recorded 19 busts. The 21 later
entries came from only five UTC hours. Combining the two periods weights
each closed stake equally. It does not simulate a compounded account.
A second replay matched the training file and all three sets of scores
and row digests exactly.

## ETH daily breakout

The offline Pine experiment reuses pinned ETH/USD daily and four-hour
Kraken data through Dec 19 and checks 23 signal prefixes. Each book starts
with $2,500 and uses $200 per attempt. Keep the 25.3% target, 3% stop and
24-day maximum unless the intervention changes an exit. The original
18.4% target has separate controls. Fees are 85 bp per fill, stressed at
90 bp. Carry scenarios add long and short costs every four hours, with
a higher stress bound. These are study assumptions. A real account may
face different fees, collateral limits, financing and fills.

| Family | Finding on reused history |
| --- | --- |
| Partial targets and runners | Full target earned $177.68. The best pivot runner earned $177.61. ATR and channel trails also fell short. |
| Staged entry | Waiting four hours for the hold check earned $173.90. Waiting for additional progress earned $75.12. |
| Carry | Charging both sides 2.5 bp every four hours reduced net to $144.48. |
| Volatility, range, volume and recent wins | Volume earned $187.03 by avoiding one loss. ATR earned $184.72 with one missing lookback. |
| Prior same-side net budget | The ordinary budget matched baseline and the stricter budget earned $130.91. |
| Re-entry after a stop | Both cooldowns earned $158.29. |

All 37 variants lost in the 2026 partition after stressing costs and
removing their two largest gains. This sensitivity check exposes outcome
concentration. It does not estimate future profits. Native TradingView
execution, order routing and the Pine source were unchanged.

## Reproduction

Use Node 22 or later. Supply absolute paths for the checkout, hourly
archive, pinned ETH study bundle with its offline PineTS installation,
and an empty private output directory. The test fixtures are synthetic.
External tapes and personal study data stay outside Git. Verify that
the training output matches the distributed aggregate before scoring.

```sh
set -eu
node "$REPO/research/paper_validation/sniper_profit.mjs" train "$ARCHIVE" "$OUT/model.js" > "$OUT/train-receipt.json"
cmp "$OUT/model.js" "$REPO/extension/src/1000x/profit-data.js"
for window in history later reserved
do
  node "$REPO/research/paper_validation/sniper_profit.mjs" "$window" "$ARCHIVE" "$OUT/$window.jsonl.gz" > "$OUT/$window-receipt.json"
  node "$REPO/research/paper_validation/profit_scores.mjs" "$OUT/$window.jsonl.gz" "$OUT/$window.json"
done
node "$REPO/research/paper_validation/pine_profit.cjs" "$STUDY" "$OUT/pine.json"
```

Check the decompressed row digest against the receipt for each window.
Compare independent dates before considering any parameter changes.
