# A day of Zcash trading reconstructed from 134,746 trades

Every active one-minute spot strategy lost money at a simulated commission of 0.60% per fill. The best five- and ten-minute strategies each made just one round trip.

## Rebuilding the market

The study captured Coinbase ZEC/USD activity for 24 hours beginning November 12, 2026 at about 04:56 UTC. The data included 134,746 executed trades as well as order book updates. Six reconnections interrupted the recording.

Each simulated transaction crossed the available book and included two basis points of additional adverse slippage. Buying once at the beginning and selling at the scheduled end lost 9.7879% after costs. Cash returned zero.

## Comparing the signal intervals

| Interval | Active spot rules | Profitable rules | Best net return |
| --- | --- | --- | --- |
| One minute | 786 | 0 | −1.0315% |
| Five minutes | 336 | 1 | 0.2022% |
| Ten minutes | 117 | 11 | 1.1127% |
| One hour | 2 | 0 | −1.2393% |

The eleven positive ten-minute rules produced only six different sequences of trades. Several strategies arrived at identical decisions.

The study also tested benchmarks and other scenarios. Across 10,576 rows, 5,670 lacked enough history to initialize their indicators and 28 were explicitly excluded. The longest valid hourly stretch was just ten candles.

More observations inside a day can improve reconstruction of that day. They cannot show how these strategies behave across a range of market conditions.
