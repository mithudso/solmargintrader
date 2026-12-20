# What a winning backtest still has to prove

The best result from a large search deserves more scrutiny than a single prediction made in advance. A useful trading study records what failed, how the winner was chosen and which observations remained untouched until the final test.

## Count the choices

A Sharpe ratio compares excess return with its variability. Trying many rules produces more opportunities for an unusually high ratio. The Deflated Sharpe Ratio accounts for the size of the search and the variation in trial scores. It depends on having a credible record of the alternatives considered, including attempts that produced no usable score.

A separate reserve of unseen observations protects the final comparison. A gap between training and testing helps prevent overlapping forecasts from revealing later outcomes. Once a result has influenced a revision, that period has become part of development.

## Match each claim to its benchmark

- **Timing.** Compare the strategy with random entries that have similar holding periods and trade counts.
- **Risk-adjusted performance.** Compare with holding the same asset. Resample blocks of adjacent observations to preserve some of the dependence between successive returns.
- **Forecast quality.** Compare directional accuracy with always choosing the most common outcome. Check whether stated probabilities agree with the observed frequencies.
- **Repeated selection.** Track how many rules advance over time and control the expected share of false discoveries among them.

## What the checks cannot supply

A statistic cannot recover missing quotes or establish that a simulated order would have filled. Even a careful holdout can inherit information from public histories that informed the original idea. A report needs to show the timing of each decision, the costs paid, and how often the strategy had a genuinely different opportunity from its benchmark.
