# Strategy selection

[All research](../../README.md)

Use the [review](../../../docs/STRATEGY-REVIEW.md) to interpret results, the [strategy register](../../../docs/STRATEGY-REGISTER.md) to identify a rule and the [experiment register](../../../docs/EXPERIMENT-REGISTER.md) to trace its trials.

## Rankings and sweeps

| Question | Studies | Supporting material |
| --- | --- | --- |
| What does each rule do? | [SOL strategy reference](../../papers/STRATEGIES.md) · [Reliable signals](../../papers/RELIABLE_SIGNALS.md) | [Registered strategies](../../../backtester/strategy_cards/) · [Trigger logic](../../scripts/triggers.py) |
| How were rules ranked? | [Ranked lists](../../papers/RANKED_LISTS.md) · [Original top five](../../papers/TOP5-RECOMMENDATION.md) | [Sweep](../../scripts/sweep.py) · [Result tables](../../papers/results/tables.md) |
| Did the ranking transfer? | [Cross-asset transfer](../../papers/CROSS-ASSET-TRANSFER.md) · [Nine-coin sweep](../../papers/SWEEP-9COIN.md) | [Cross-validation](../../scripts/cross_asset_cpcv.py) · [Signal transfer](../../../docs/SIGNAL-TRANSFER.md) |

## Portfolio choices

- [Cash comparison](../../../docs/CASH-COMPARISON.md), [deposit sizing](../../../docs/DEPOSIT-REPLAY.md) and [ratio rotation](../../papers/RATIO-ROTATION.md) cover alternative uses of capital.
- The [1% daily target replay](../../papers/results/target_1pct_day_2026-11-27.md) compared ZEC Volty, HYPE RSI and buy-and-hold at 1× to 25× over 295 days. No tested variant reached the target. See the [costed results](../../json/target-1pct-day/report.md) and [runner](../../scripts/target_1pct_day.py).
- [BTC filtering](../../../docs/BTC-FILTER.md), [regime inversion](../../../docs/REGIME-INVERSION.md) and [rejected shorts](../../../docs/REJECTED-SHORTS.md) examine when to change direction or stay out. The inversion test checks shared selloffs, delays, financing and transfer to eight other markets.

To reproduce the daily target replay from the repository root, use `python3 -m research.scripts.target_1pct_day`.

## New hypotheses

- Follow the [opportunity results](../../../docs/OPPORTUNITY-RESEARCH.md) through the [25 proposed strategies](../../../docs/OPPORTUNITY-STRATEGIES.md), [frontier](../../../docs/OPPORTUNITY-FRONTIER.md), [replication](../../../docs/OPPORTUNITY-REPLICATION.md) and [follow-ups](../../../docs/OPPORTUNITY-FOLLOWUPS.md).
- The [signal ideas](../../../docs/TRADING-SIGNAL-IDEAS.md) and [signal tests](../../../docs/SIGNAL-EXPERIMENTS.md) separate proposed indicators from measured effects. See also the [research-only cards](../../papers/strategy_research/) and [strategy prompts](../../papers/PROMPT_STRATEGIES.md).
- For background, compare the [strategy and yield survey](../../papers/profitable-crypto-strategies-analysis.md), its [reference copy](../../papers/docs/profitable-crypto-strategies-analysis.md) and the [DefiLlama risk review](../../papers/defillama-llms-risk-analysis.md).
