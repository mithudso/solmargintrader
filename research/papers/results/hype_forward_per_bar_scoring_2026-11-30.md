# HYPE RSI forward trial: pre-registered per-bar scoring (2026-11-30)

Report version: 1.0.0. Research only. Not investment advice. Paper trial; no order, no funded account and no key is involved. This note is a pre-registration: it fixes how the forward trial will be scored per bar before the trial ends. Its commit on `master` is its timestamp.

## Status at writing

- Trial: the frozen 1h RSI(14) 30/55 dip buyer on Binance HYPEUSDT, described in [hype_walk_forward_2026-11-27.md](hype_walk_forward_2026-11-27.md) ("Live forward trial"). Nothing about the rule, the five accounts, the sample or the hash freeze changes here.
- State read from the trial's own `status` command on 2026-11-30 (about 14:50 UTC): running, 73 of 336 sample bars, 1 late bar, not stale. All four RSI accounts have made 0 fills so far; the buy-and-hold account has made its 1 opening fill.
- No per-bar statistic has been computed on forward bars. The first computation is at the read-out, from the script described below.
- Deadline: this note must be merged before the read-out window opens (sample ends no later than 2026-12-11 12:00 UTC).

## Why a second read-out

The existing read-out rule needs 8 round trips for the strict account (one-hour-late fill, 25 bps) and the walk-forward paper expects only 3 to 5, so it will most likely end "inconclusive". The first 73 bars already show zero RSI fills, so even 3 round trips is not assured. A per-bar score uses every bar, including the bars spent in cash, and compares the rule with a null that has the same exposure. It can show that the sample is too thin to say anything, which the trade-count rule cannot.

**This note never overrides the existing read-out rule and cannot raise its verdict.** "Supported", "mixed", "not supported" and "inconclusive" keep their current meaning. The per-bar result is reported next to them.

## Data and script

- **Source.** The trial store `hype-forward.sqlite3`, opened read-only exactly as `status` opens it (`mode=ro`). Tables used: `snapshots` (per account, per bar, `metrics.total_return`) and `candles`. Nothing is written to the trial's home directory.
- **Per-bar return.** For account A with cumulative return `R_t` at sample bar `t`, `r_t = ln((1 + R_t) / (1 + R_{t-1}))`, with `R_0 = 0` at activation. Only sample bars (`bar >= activation`) count.
- **Consistency check.** The last snapshot of every account must equal the `status` output for that account. If any account differs, there is no per-bar verdict and the mismatch is reported.
- **Script.** To be written as `research/scripts/hype_study/forward_per_bar.py`, tested on stored history before the read-out, and run once on the finished store. It must implement this note and nothing else; its commit hash and the hash of the store file are recorded in the read-out. Any difference between the script and this note is reported as a deviation, and the note wins.
- **Frozen files.** The script must not modify `ecosystem/hype_forward.py` or anything under `backtester/core/`, because a changed frozen file ends the trial. Importing the engine to build the null (below) only reads those files.

## One primary test

- **Account.** `rsi-fill2-fee25`, the strict account (fills one hour late, 25 bps fee, 2 bps slippage).
- **Statistic.** `T = ln(1 + R_final)` of that account over the sample bars that were closed at the end of the run.
- **Entries.** `k` is the number of entries the account made (a round trip still open at the last bar counts as an entry, with its holding time measured to the last bar). Holding times in bars are `h_1 ... h_k`.
- **If `k = 0`:** the verdict is **no entries**. The account stayed in cash, the per-bar score is zero by construction, and the sample says nothing about the rule beyond "it did not trigger". The secondary outputs are still reported.
- **Null: exposure-matched random entry.** Place `k` non-overlapping long periods of lengths `h_1 ... h_k` at random start bars inside the sample (uniform over valid placements, rejection sampling for overlap and for running past the last bar). Run each placement through the same engine configuration as the strict account (fill delay 2, 25 bps fee, 2 bps slippage, close-at-end off) on the same stored candles, and take `ln(1 + R_final)`. Draws: 20,000. Seed: 20261127 (the trial's activation date). The null keeps the same time in market, the same number of entries and the same holding times, so a rule that wins only by sitting in cash through a fall is not rewarded.
- **p-value.** `p = (1 + #{null draws >= T}) / (20,000 + 1)`, one-sided.
- **Informativeness margin.** `MDE = (95th percentile of the null) - (median of the null)`, in log return. It is the smallest excess the sample could have called significant.

## Secondary outputs (descriptive, no verdict)

Reported for all four RSI accounts, never used to change the primary result:

1. **Excess over hold per bar.** `d_t = r_t(A) - r_t(hold-fee10)`. Mean per bar and over the sample, with a 95% stationary-bootstrap interval (10,000 resamples, mean block length 24 bars; 6 and 72 reported as sensitivity).
2. **Alpha and beta.** OLS of `r_t(A)` on `r_t(hold-fee10)`, with Newey-West standard errors at lag 24. Report alpha per bar, alpha over the sample (alpha times bars), beta, and time in market. A beta near the time in market and an alpha interval around zero means the account only scaled the market.
3. **Return over cash** (the account's own `R_final`), entries, round trips, time in market and maximum drawdown.
4. **Fill and fee spread.** The four RSI accounts side by side, so a difference between the optimistic and strict fill is visible.

## Labels

Exactly one of these is reported for the strict account, in addition to the existing read-out:

| Label | Condition | Consequence |
|---|---|---|
| No entries | `k = 0` | No evidence either way. The thread stays open. |
| Exposure-matched signal | `p <= 0.05` and the alpha interval's lower bound is above 0 and `R_final > 0` | Not "supported". It is a reason to run a second consecutive trial of the same frozen rule, not to trade it. |
| Not established, informative | none of the above and `MDE <= 0.03` | The sample could have seen an effect of 3% and did not. Retire the thread: no further frozen HYPE RSI test. |
| Not established, uninformative | none of the above and `MDE > 0.03` | The sample was too thin to say. The thread is neither promoted nor retired; the owner decides whether to run a second trial. |

The 3% margin is set here before any result. It lies between the rule's measured walk-forward returns scaled to 14 days: about 5.5% (+11.1% over the 28 days of Binance test blocks) and about 1.5% (+18.0% over the 168 days of Hyperliquid test blocks). It is a judgment, not a measured optimum.

This replaces the earlier tracked-task wording that retired the thread whenever the interval included zero: a null from a sample too thin to detect anything cannot retire a rule.

## Rules against changing the analysis

- One primary test, one seed, one run on the finished store. Other seeds, other block lengths and other accounts are reported only as the listed sensitivities.
- If the script has a defect, fix it, rerun, and publish both outputs with the reason.
- The trial may end in a state other than "completed" (a gap in the feed, a changed frozen file, expiry). In that case there is no per-bar verdict, as in the existing read-out rule; the descriptive outputs on the bars that were stored may still be shown, labelled partial.
- Bars are not added, dropped or re-fetched. The late bar stays in the sample.

## Limits

- One instrument, one 14-day window, one market regime. The sample's market direction is not controlled; the exposure-matched null removes the cash-versus-market effect, not the regime.
- With few entries the null is coarse. At `k` of 1 to 3 the p-value has few distinct values, and the margin `MDE` will usually exceed 3%, so "not established, uninformative" is the most likely label.
- Stationary-bootstrap and Newey-West intervals assume weak dependence between hourly returns. HYPE hourly returns are clustered in volatility, so the intervals are approximate.
- Fills use candle opens. Perpetual funding, depth and real fills are not modelled, as in the trial.
- This is a correction to how one forward test is read. It is not evidence that the rule works and it does not change the walk-forward conclusion: there is no validated edge.

## Addendum, 2026-11-30: script written, two store facts found

Written after the script and before any per-bar statistic was computed on forward bars. The script is `research/scripts/hype_study/forward_per_bar.py` with tests in `research/tests/test_hype_forward_per_bar.py`. Checking the structure of a copy of the running store (counts only, no returns) showed two facts that the note did not anticipate. Neither changes a registered number; the script handles both and lists both under `deviations` in its report.

1. **A bar can have no stored snapshot.** The trial writes one snapshot per poll, so a bar that was caught up after an outage (a late bar) has none. At 76 sample bars the store had 75 snapshots per account, one bar missing. The note says `R_t` is the stored snapshot's `total_return`. For a bar with no snapshot the script takes `R_t` from an engine replay of the account on the stored candles. The replay is checked against every snapshot that does exist (tolerance 1e-9); if it disagrees anywhere, the run stops with no verdict.
2. **The hold account's first two snapshots are placeholders.** The trial's `_simulate` returns a flat 0.0 when its window holds fewer than 3 bars, and only the hold account is windowed from activation. Its first two stored snapshots therefore say 0.0 while the engine's own figure for the second bar is a small loss (fees and the first move). The script ignores those two snapshots and takes both bars from the replay.

Also added to the script and not in the note: it stops with no verdict if an account has no snapshots, if the last snapshot is not at the last stored sample bar, or if there are fewer than 2 sample bars; it records the checkout's `HEAD` and whether the script differs from it. The null's identity check (the account's own trades, replayed through the null's engine path, must reproduce its stored return to 1e-9) is a correctness gate and is reported under `checks`.

## Scheduled terminal read-out

The last sample candle opens at 12:00 UTC on December 11 and closes at 13:00 UTC.
The local read-out starts checking at 13:00 UTC and waits for a terminal state.
It verifies the installed implementation against the original freeze and scores
a byte-identical private copy once with the merged scorer. The published
read-out records both hashes, the original trade-count verdict and the separate
per-bar label. If the terminal snapshot consistency check fails, the registered
no-verdict rule takes precedence over the label emitted by the scorer.

## Related

- Tracked task "Research method 9: re-score the HYPE RSI forward trial per bar so it can conclude" in the SKaaS project `solmargintrader` (`41b19b06-ee05-4b18-97b8-a03c7ce0d6b5`). The META-FORWARD, ZEC ensemble and Volty paper accounts need their own notes on the same template; they are not covered here.
- [RESEARCH-COMPENDIUM.md](../../RESEARCH-COMPENDIUM.md), section "Method critique and tracked tasks", finding 10.
