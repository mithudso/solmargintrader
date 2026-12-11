# ZEC ensembles per-bar scoring plan

Version 1.0.0 (2026-11-30).

## Cohort and read-out

All ten selected Binance ZEC/USDT paper accounts in the November cohort run at one-hour cadence and have the same first eligible timestamp, 2026-11-11 02:00 UTC. A lifecycle-only check found 285 forecast rows per account at or after activation and all ten accounts blocked by `missed_forward_bars_review_required`. Compare their common prefix descriptively. Their stored state provides no complete prospective window for a timing test. The pre-activation forecast row is warmup. [Frozen account and feed contract](https://github.com/mithudso/solmargintrader/blob/master/docs/ZEC-ENSEMBLES-FORWARD.md)

For any separately authorized fresh cohort using this selection, fix the first 4,320 contiguous native hourly bars from its prospective activation. Score after the last bar closes. Use frozen selection rank 1, `0b5f50401a87b47b82f29119`, as the only primary book. Report the other nine in frozen order with no selection by return or p-value. A lifecycle or source block yields a descriptive prefix with no primary inference, and a replacement receives its own identity and calendar.

## Per-bar measurements

Use a consistent read-only copy. Join forecast bars to the stored closed candles and use the original model’s equity starting from the account’s 10,000 USDT capital. Align fills from the stored trade records and reconcile held exposure bar by bar. Check activation, submission timestamps, selection hash and implementation binding. Keep the known historical-open reference-fill caveat in every result. Preserve the native USDT numeraire and 10 bps fee plus 2 bps slippage per side.

On the full future window, use terminal marked log return as the statistic against 2,000 random placements with seed 20261110. Shift observed position episodes with their duration and target-sizing schedules intact. Preserve next-observed-open timing, non-overlap, entry and exit cost treatment and any right-censored terminal position. Compare the real schedule replay with the stored book before interpreting the null. Require agreement on fills, exposure and per-bar equity. Report the plus-one one-sided p-value against the replayed null. If there are no entries, report **No entries**. If results are comparable and p is at most 0.05 with positive net return and positive lower 95% bound on alpha, report **Exposure-matched paper signal**. Otherwise report **Timing advantage not established**, with the null spread and coverage. An invalid or nonvarying null gets no timing verdict.

Show per-bar excess over cost-matched passive ZEC and cash, net return, drawdown and time in market. Use a paired stationary bootstrap with 24-hour mean blocks, 10,000 draws and seed 20261111, and HAC alpha and beta to passive ZEC at lag 24 when identifiable. For the blocked prefix, report coverage and descriptive summaries. Preserve selection, store and scoring hashes.
