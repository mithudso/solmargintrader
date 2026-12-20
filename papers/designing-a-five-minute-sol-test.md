# Which price does SOL reach first in five minutes?

A five-minute forecast can call the final price correctly and still lose the trade. The central question for a leveraged position is whether the favorable exit arrives before a stop or liquidation.

## The cost of being right

The November 8, 2026 research design used an illustrative round-trip fee of 0.14% of position value, assuming unchanged size and minimum linear charges. That consumes 3.5% of collateral at 25 times leverage, 7% at 50 times and 14% at 100 times, before other expenses.

Consider a gain of 0.20% when right and a loss of 0.10% when wrong. After subtracting 0.14% each time, a win earns 0.06% and a loss costs 0.24%. Four wins pay for one loss. The resulting 80% break-even rate is arithmetic, with no measured success rate implied.

## What to measure

A useful test would combine signed buying and selling pressure with available depth and how quickly consumed orders return. It would then compare SOL with BTC and ETH, and examine breakouts after quiet periods alongside brief moves through a level that fail to hold.

Each trial needs the venue's reference prices in time order, including cases where an exit arrives late or never fills. A rule must also be allowed to sit out when uncertainty exceeds its expected gain.

See Jupiter's [fee rules](https://docs.jup.ag/user-docs/trade/perps/fees.md) and [liquidation guidance](https://docs.jup.ag/user-docs/trade/perps/liquidation.md).
