# HYPE RSI paper-forward result · December 11, 2026

The frozen hourly RSI(14) 30/55 rule completed its 336-bar Binance HYPEUSDT paper trial. The strict account used a one-hour-late fill, a 25 bps fee and 2 bps slippage.

| Registered assessment | Result | Evidence |
| --- | --- | --- |
| Conventional trade-count verdict | **inconclusive** | Three entries produced two completed round trips. The minimum was eight. The strict account returned +7.78% over cash, while buy-and-hold returned −10.78%. |
| Per-bar label | **Not established, uninformative** | Against 20,000 random schedules with matching exposure, the one-sided p-value was 0.06655. The minimum detectable effect was 0.11002 in log return, above the registered 0.03 margin. |

The strict account spent 38 of 336 hours in the market. Its positive return does not establish a timing edge. Under the registered rule, this sample leaves the strategy neither promoted nor retired.

The trial recorded 45 late bars. Engine replay supplied 45 hourly values for each RSI account and 47 for buy-and-hold, including its two opening placeholders. Replay matched the checked snapshots exactly. The final snapshots agreed with trial status, and the strict account’s own schedule reproduced its observed log return through the null model.

The [scored JSON](hype_forward_per_bar_readout_2026-12-11.json) includes all four RSI accounts and the script and store SHA-256 hashes. The script matches commit `412e4c52de8540244cfc6d0df90964f5f04061d3`. The [registered scoring plan](hype_forward_per_bar_scoring_2026-11-30.md) and [walk-forward paper](hype_walk_forward_2026-11-27.md) give the decision rules.
