# Could a ZEC trend rule beat random entries of the same length?

A trend follower can make money simply by being invested during a rally. A proposed ZEC test keeps the number and duration of its trades fixed, then asks whether the chosen entry dates beat other schedules with the same exposure.

## Two clocks for one rule

The November 30, 2026 protocol fixed a daily directional-strength rule using a 14-period Average Directional Index and a threshold of 25. Its stress scenario charges 60 basis points per side. The original paper test reaches a decision at the first review with 30 actual exits.

A separate timing study uses the first 365 consecutive complete daily bars strictly after the rule was fixed. The last scheduled bar closes on December 1, 2027 at 00:00 UTC. A position still open at the final close receives a market value but does not count as a completed trade.

## Preserve the time spent invested

The comparison places the same completed holding periods at 2,000 alternative sets of dates without allowing positions to overlap. It keeps the next-open execution rule and preserves the final unfinished position at the observed boundary. Researchers must first reproduce the original decisions and account returns.

The study compares the result with cash and passive ZEC at the same costs. It also checks maximum drawdown, actual exits and time invested. Uncertainty estimates resample seven-day blocks to retain some of the dependence between adjacent days.

A favorable timing result would still address only this fixed comparison. The separate comparison cannot replace the original requirement for completed trades or establish that the simulated prices were executable.
