# META-FORWARD per-bar scoring plan

Version 1.0.0 (2026-11-30).

## Cohort and read-out

The November 11 Coinbase USD paper cohort contains five books at each of two cost settings. Its declared hypothesis, four paired comparisons and review calendar stay in force. A lifecycle-only check on November 30 found 15 common snapshot hours, one before the first eligible open at 2026-11-11 18:00 UTC. The store is blocked by `source_candle_changed`. Any review of the preserved prefix is descriptive. The terminal calendar and promotion conditions cannot be met by this cohort.

The original dates are December 11, 2026 at 18:00 UTC for engineering review, May 10, 2027 at 18:00 UTC for descriptive economics and November 11, 2027 at 18:00 UTC for terminal review. A separately authorized replacement would use its own store, activation and clock. [Frozen protocol](https://github.com/mithudso/solmargintrader/blob/master/docs/META-FORWARD-PROTOCOL.json)

## Per-bar measurements

Use a consistent read-only store copy. Join `snapshots` across all ten book IDs for every committed hour from activation. Join breakout decisions to post-commit confirmations and their eligible candles. Record the first missing or revised hour and the block reason. A gap ends the comparable prefix. Use estimated net-liquidation equity including the modeled exit charge. Set the net-liquidation equity before the first prospective hour to the virtual account starting value. Measure log equity changes and compare the 90 bps fee plus 2 bps drag per-side breakout to cash, ZEC hold, BTC/ETH hold and the fixed initial ZEC sleeve. Report the 50 bps plus 2 bps scenario descriptively.

The declared primary inference remains the four paired comparisons on the valid terminal calendar, with the protocol’s 10,000 stationary-bootstrap draws, 168-hour mean block length, seed 1391 and Holm adjustment. For timing attribution, use 2,000 exposure-matched simulations with seed 20261111 on the primary breakout book. Move complete confirmed holding episodes to admissible hours on the unchanged source calendar. Keep duration, size and the two-bar delay. Keep any open episode anchored at the right boundary to preserve its cost and marking convention. Use the same accounting engine for the observed schedule and each draw. Require the original schedule to reproduce exposure, modeled costs and net-liquidation equity. Report terminal log return, null median and 95th percentile, and the one-sided plus-one p-value as secondary estimates. An infeasible null or a failed reproduction yields no timing estimate.

Report paired excess, drawdown, exposure share and HAC alpha and beta to passive ZEC and the BTC/ETH book (168 hourly lags, if the design is identifiable). On the blocked prefix report coverage, equity differences and any available exposure summaries. The terminal inference and timing null require a complete valid calendar. Preserve the config, protocol, implementation, scorer and store hashes with any read-out.
