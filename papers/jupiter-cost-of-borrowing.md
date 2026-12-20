# A smaller borrowing charge changes who gets the return

A revised borrowing assumption more than doubled the simulated gain from passively holding a HYPE perpetual. On Solana, cheaper borrowing narrowed losses at most leverage levels. The median result still fell below zero at every level tested.

## Change one cost

The November 30, 2026 comparison used Jupiter pool observations from November 28 to 30. It reduced assumed hourly borrowing charges on position value from 0.8 to 0.152 basis points for longs and from 0.15 to 0.0805 for shorts. Prices, sizing rules, execution timing, commissions, slippage and liquidation rules stayed fixed within each pair.

At the revised long rate it took 78.9 hours for borrowing to equal a 12-basis-point round-trip commission. Under the earlier assumption it took 15 hours. The difference grows with time in the market.

## Compare with doing less

On a $10,000 daily HYPE account, modeled passive borrowing costs fell from $15,083.79 to $2,474.23. The return rose from 143.44% to 343.03%. Any active rule claiming an improvement from lower costs needs to clear that stronger passive benchmark.

For SOL, each leverage level covered 514 overlapping historical paths across 25 strategies.

| Exposure | Earlier median return | Revised median return |
| --- | ---: | ---: |
| 1× | −28.98% | −12.80% |
| 2× | −62.55% | −36.53% |
| 5× | −98.47% | −94.82% |
| 20× | −100.00% | −100.00% |

A spot ladder that paid no borrowing charges returned 32.10% under both assumptions. The revised rates are fixed scenarios based on a short observation period. They cannot reconstruct historical borrowing costs for every asset or establish a new trading advantage.
