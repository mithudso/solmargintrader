# Can the next win repay a losing streak?

In the best historical example, doubling the next deposit after a loss cleared only 67 of 106 losing streaks on the first subsequent win. The system could also run out of money for its next deposit while the account still had cash.

## A ceiling on the next bet

The study compared six ways to size trades on separate $100 accounts. Deposits began at $10. Under capped doubling, each loss doubled the next deposit. A proposed deposit above $80 ended the cycle. The next signal restarted at $10 with all prior losses still on the books.

The replay used Coinbase data from February 5 through November 27, 2026. Each rule used the second half of its trades for testing, so start dates differed. Missing five-minute observations were filled at the last close, potentially hiding price changes.

The strongest historical combination used a 20-bar price channel on 15-minute ZEC data. At three times exposure it earned $144.28 with $25.90 maximum drawdown measured on closed trades. Fixed deposits earned $21.78. At the same leverage, removing the cap left the doubling account unable to fund its next trade, down $5.34.

## How fragile was the result?

The ZEC model charged 3.5 basis points in fees and 2 in slippage per fill, plus hourly carrying costs. Doubling all costs reduced the capped profit to $105.74.

The study reshuffled five-trade blocks into 1,000 paths of 100 trades. At triple exposure, 20.6% of paths could no longer fund a deposit under base costs. That rose to 29.5% at double costs. At single exposure the base failure frequency was 0.4%, with $48.09 earned in the original replay.

These frequencies describe resampled history. The best combination was selected in hindsight, and drawdowns between exits could exceed the closed-trade figures.
