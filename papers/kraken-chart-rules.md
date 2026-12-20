# What a chart indicator has to do before it can earn a return

A chart indicator needs an explicit rule for when to trade and how much to own. A December 19, 2026 study turned publicly distributed TradingView rules into daily spot decisions and compared four ways to execute those decisions on Kraken.

## From a chart to a position

TheOneTrade and PyneSys distributed 449 strategy and 471 indicator publications with source code and Python ports. A separate collection by Alex Orekhov produced 181 usable numerical series from 210 files. These samples leave out private implementations and much of the wider TradingView catalogue.

The replay used daily UTC bars for ten dollar markets. A strategy holding a positive position at the close requested spot ownership. A short or flat position requested cash. The earliest trade was the following day. The conversion left out the original strategy's leverage, position sizing and intraday stops.

Where possible, indicators used paired buy and sell events. One fallback compared a varying numerical series with its 20-observation mean. That extra trading rule can change the result substantially.

## Four ways to pay for the same decision

The study modeled immediate Pro orders, resting maker limits, stricter maker fills and manual Kraken+ app transactions. It applied the December 18, 2026 schedule retrospectively. For a closer look at commissions, a second replay removed explicit fees while retaining slippage, spreads and fill rules.

A consistency screen required the same signal definition across ten markets. At least six had to beat cash and holding in both windows under both maker models, with at least five sell fills per case and drawdown no worse than 25%. That screen was exploratory. Multiple rules share inputs, some publications postdate the historical sample, and daily bars cannot confirm queue priority.

[TheOneTrade and PyneSys collection](https://github.com/theonetrade/pynecore-strategies/tree/13f6388d7d95144bb828f8881bede77cf2008ea7)

[Alex Orekhov's indicator collection](https://github.com/everget/tradingview-pinescript-indicators/tree/2eae480738ebd73983757d7552b2f9b2e19711e6)
