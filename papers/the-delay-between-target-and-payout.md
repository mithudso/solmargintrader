# A 50% profit target can disappear before settlement

In simulations of ten-minute BTC and ZEC reversals, even the selected exit rules lost money on average during validation. A price touching the target gave no guarantee of collecting it.

## What happened after a trigger

The model posted 10 JupUSD of collateral and assumed exposure 1,000 times that amount. It recorded the first request to exit, triggered either by the target or by a momentum signal calculated at the end of a minute.

An order could go out no earlier than 15 seconds after entry. The main scenario allowed another ten seconds for closure. Liquidation took priority until then. A successful target exit required a modeled payout of at least 15 JupUSD.

## How the rules scored

Each asset needed at least 30 scored validation entries per eligible rule. The highest-ranked qualifying choices produced these average returns on collateral after modeled trade fees.

- BTC lost 8.7% across 44 entries.
- ZEC lost 6.4% across 126 entries.

The researchers had already examined the period while developing the patterns. Splitting it again could not provide independent confirmation. Even observations 200 milliseconds apart can miss a price crossing between samples.

The fee settings were a scenario. Actual fills and additional entry, network and execution costs remain unverified. These limits make the result useful for understanding exit risk, with little basis for a precise prediction of live returns.
