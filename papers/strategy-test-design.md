# How to keep a strategy search from picking its own exam

A trading rule can earn money during a rally simply by staying invested. A stricter test asks whether it beat both cash and holding the asset after higher trading costs, then checks whether the result survives data collected after the rule was fixed.

## Separate search from evaluation

The November 30, 2026 protocol fixes the data, costs, search budget, random seed and decision criteria before scoring a candidate. It draws candidates from 14 strategy families and records each attempt. Repeating the exercise on the same market history does not erase the earlier search.

The first 60% of observations are available for discovery. This section is divided into eight blocks to compare performance across different periods. The baseline charges six basis points in fees and two in slippage per fill. The stress case charges 25 basis points. The next open is the earliest possible execution.

Up to three candidates advance based on how well they perform in their weaker periods under stress. The next 20% of observations supply a pass or fail decision on average trade profit and performance against the two benchmarks. The final 20% are reserved for a single evaluation.

## Why even the last test has limits

Among other requirements, the final comparison calls for at least 30 exits and a one-sided 95% lower bound above zero for average net profit per round trip. It compares results with random entries matched for trade count and holding periods. It also adjusts for the number of trials and checks how often apparently strong candidates fare poorly in other samples.

A rule that clears these conditions qualifies for prospective paper observation. The first genuinely new evidence comes from decisions recorded on later prices, with the strategy and evaluation criteria held fixed.
