# What happens when a ZEC position keeps its size but doubles its leverage?

At a fixed $250 position size, 25 times leverage outperformed 50 times leverage in 1,190 of 1,264 paired ZEC simulations. The lower setting left more collateral behind the same exposure. All four strategies chosen during validation still lost money in the test period.

## Keep the exposure fixed

A $25 margin deposit can support twice as much exposure at 50 times leverage as it can at 25 times. Comparing those positions would mix the effects of size and leverage. The study instead matched signals, exit rules and $250 target exposure on separate $1,000 paper accounts.

The replay used 60,480 consecutive one-minute ZEC observations. It warmed up from September 30, 2026, selected rules from October 14 to 28 and scored them from October 28 to November 11. That test period preceded the week that inspired the comparison, making this a retrospective check.

| Signal interval | Leverage | Median test return | Exits through liquidation |
| --- | ---: | ---: | ---: |
| Five minutes | 25× | −1.04% | 1.7% |
| Five minutes | 50× | −5.75% | 63.2% |
| Ten minutes | 25× | −1.04% | 3.8% |
| Ten minutes | 50× | −3.77% | 72.0% |

## Why the old winner failed

One earlier relative strength rule required the index to exceed 100 to exit. The index cannot exceed 100. A single long position had benefited from being held until the replay ended. In the new test that unprotected position liquidated at both leverage levels.

The model applied hourly funding, 3.5 basis points of taker fees, two basis points of slippage and a one-cent allowance per side. Minute trade prices supplied approximate liquidation marks.

[GUM funding history](https://api.gum.ag/app/perps/fundingRate/ZEC/history)
