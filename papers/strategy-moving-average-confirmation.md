# One moving average can issue a second signal without a crossover

A close exactly on a moving average can reset a strategy’s memory. The next close above the line may produce another buy instruction even though price never closed below it.

## How an equality changes the count

TradingView’s single-average rule counts consecutive closes strictly above or below a nine-bar simple average. With confirmation set to one, the first qualifying close triggers an instruction. A close on the line clears both counts. A fresh close above it can trigger again. Whether another order fills depends on the account’s existing position and order rules.

## What changed with a second average

TradingView’s two-average version waits for the nine-bar average to cross the eighteen-bar average. In a provisional ten-minute ZEC comparison, the single line gained $570.81 before expenses and lost $1,038.57 after them. Two lines gained $545.33 before charges and lost $21.26 after. The second version on fifteen-minute candles instead gained $229.07 after charges. Changing the interval changes the lookback in minutes as well as the opportunities to trade.

## Limits of the ZEC comparison

The [nine-rule comparison](https://github.com/mithudso/solmargintrader/blob/dec93ce7737689dbf5cc2ed8ed02dc7b8f8fd41d/research/papers/TRADINGVIEW-NINE-COMMON-PROXY-2329.md) used Jupiter ZEC/USD reference prices from October 10 to November 8, 2026, a period already studied. It started with $100,000 and targeted $1,000 per entry. The cost scenario charged 0.10% in fees and 0.01% slippage per side. It omitted funding, margin and liquidation. Reference prices cannot verify Coinbase perpetual fills or reproduce TradingView execution.
