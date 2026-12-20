# Where a short Jupiter perpetual trade pays its costs

A five-minute position has little time to accumulate borrowing charges. It still pays the full cost of opening and closing, which can outweigh a small favorable move.

## Start with the trading mechanism

The August 6, 2026 study concerned Jupiter perpetuals backed by the JLP liquidity pool. The pool supplies the other side of the position, and a reference price determines execution when the request is fulfilled. The trader cannot earn an order book spread by posting competing bids and offers in this market.

Order size can still affect fees. A quote on an external exchange does not establish the final economics of a position settled against the pool.

## A historical stress calculation

The original example assumed a 0.12% round-trip base fee and 0.008% borrowing per hour. At five minutes, borrowing added roughly 0.0007% of exposure. At one hour it added 0.008%.

The hourly rate was a stress assumption. A later November analysis used a lower observed long borrowing rate of 0.152 basis points per hour, equivalent to 0.00152%. Neither rate should be treated as a current quote.

## Why a small price move can still matter

Higher leverage increases both gains and costs relative to posted collateral. An adverse movement can also reach the liquidation boundary before the reference price recovers. Testing short trades therefore requires the order of prices, realistic fulfillment delays, price impact and fees. A correct forecast of the closing price supplies only part of that evidence.
