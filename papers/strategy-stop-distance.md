# Why moving a stop to break even can still leave a loss

A stop placed at the entry price can trigger after a rebound and still produce a net loss. The price available at execution and the cost of both trades determine how much capital comes back.

## Sizing from a planned exit

Suppose an account has $10,000 and sets aside $100 of risk for a trade. With a planned exit $2 below entry, a simple calculation allows 50 units before costs. If the next available price is $3 below entry, the loss reaches $150 before fees. A trailing stop that follows price or recent volatility changes the trigger, while a gap can still carry the fill past it.

## Looking beyond a single loss

Fixed fractional sizing uses an account percentage for the risk budget. Fractional Kelly sizing also needs an estimate of the strategy’s advantage and payoff distribution. Small errors in those estimates can change the position materially. A review would record actual fills, losses beyond the planned amount and the time spent below previous account highs. A drawdown measure such as the Ulcer Index can add context across those observations. The illustration makes no claim about an optimal position size.

Further reading on TradingView includes [volatility stops](https://www.tradingview.com/support/solutions/43000594676-volatility-stop/) and [the Ulcer Index](https://www.tradingview.com/support/solutions/43000773115-ulcer-index/).
