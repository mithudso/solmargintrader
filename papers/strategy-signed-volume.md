# When a green candle hides aggressive selling

An asset can close higher even when more volume came from sellers crossing the spread. The answer depends on whether the measure classifies entire candles or individual trades.

## The arithmetic of signed trades

Suppose buyers initiate 40 units at the ask and sellers initiate 60 at the bid. The difference is minus 20 units. If quotes then rise and the candle closes higher, a method assigning all volume to the direction of the close could record plus 100 instead. Both are possible descriptions of the same interval. Only the first uses the initiating side of each trade.

## Why data feeds disagree

Cumulative volume delta adds those signed differences over time. Other indicators estimate pressure from where the close sits between the high and low, or from smaller candles inside a larger one. Real-time feeds and end-of-day totals can also differ after corrections. To compare the methods, one would align the trades by timestamp, document corrections, mark uncertain trade directions and restart the cumulative total at the same point. This illustration makes no claim that any version predicts the next move.

Further reading on TradingView includes [volume composition](https://www.tradingview.com/script/d4TDeuRU-Volume-composition-Flowly-Indicators/) and [real-time volume differences](https://www.tradingview.com/script/Xh8tLDTe-Realtime-Delta-Volume-Action-LucF/).
