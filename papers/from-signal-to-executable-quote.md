# Would the price on the chart have been available to trade?

A signal can look profitable at a closing price that disappeared before the order could arrive. An execution replay asks a narrower question first. Could a buyer or seller have traded the intended size at a fresh quote after allowing for delay and costs?

## Start the clock at the decision

Historical signals built from candles need an explicit assumption about how long the completed bar took to arrive. A prospective simulation records when the signal actually arrived. The model adds an order delay and then searches for the first eligible quote before the signal expires.

The quote must come from the correct market, agree with a separately timed reference and show enough quantity. A stale price, a crossed market or insufficient size counts as a rejected attempt. A later valid quote can still qualify while the signal remains active.

## Charge both sides

The simulation buys at the ask plus adverse price impact and sells at the bid less impact. Prices round against the trader to the venue's allowed increment. Order size respects cash, minimum amounts and a limit on how much displayed liquidity can be used.

At the end, open holdings receive an estimated sale value after costs. That estimate requires a sufficiently deep, fresh quote. An open position still counts as unfinished.

## What passing means

The strategy and a passive holding account face the same execution constraints. Cash earns zero. Beating both under higher fees, greater impact and longer delays can justify a separate statistical review. Missing evidence leaves the question unresolved.

The method uses sampled spot quotes. Resting limits, routes through multiple pools and positions in derivatives each need different evidence about execution.
