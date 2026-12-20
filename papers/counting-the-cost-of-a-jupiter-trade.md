# How much does a Jupiter round trip cost?

A $1,000 perpetual position with a six-basis-point base fee each way costs $1.20 to open and close at unchanged size. Against $100 of collateral, that alone consumes 1.2%. A spot swap requires a different calculation.

## Start with what comes back

For a SOL and USDC spot round trip, compare the USDC spent buying SOL with the USDC received on sale. Deduct separately paid transaction and priority charges after expressing them in the same currency. Divide the result by the original USDC spent.

A route quote may already include some fees. Subtracting them again understates the return. A historical simulation without executable quotes must make its assumed spread and slippage explicit.

## Add the costs of holding a position

For a Jupiter perpetual backed by the JLP pool, begin with the price gain or loss on the position. Subtract opening and closing fees, price impact, borrowing, any collateral swaps and transaction costs. Divide by starting collateral to measure the return on funds posted.

The base-fee example totals 12 basis points. A common simulation charging six basis points plus two of slippage each way totals 16. The apparent $0.40 difference on $1,000 compares a base charge with a broader cost estimate. It cannot rank the two routes by actual cost.

The [Jupiter fee schedule](https://docs.jup.ag/user-docs/trade/perps/fees) and [liquidation guidance](https://docs.jup.ag/user-docs/trade/perps/liquidation) describe separate parts of the calculation. Rates and market conditions can change.
