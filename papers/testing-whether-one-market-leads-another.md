# How to test whether one market leads another

Two coins can appear to predict each other simply because they respond to the same market shock at different speeds. A credible test needs to separate that shared response from information unique to the proposed leader.

## Four ways the result can go wrong

1. **A missing driver.** Transfer entropy measures how much one series' history adds to prediction of another. Including the histories of plausible common drivers can change the answer. The interpretation depends on which drivers were observed.
2. **A biased estimate.** Some methods infer information from the distances between observations. Ordinary resampling can duplicate points and create an artificial pattern of very close neighbors. A narrow uncertainty interval can still surround a biased estimate.
3. **A search across delays.** The most impressive delay among dozens gets an unfair advantage if tested in isolation. Repeat the entire search on simulated comparisons that preserve the dependencies required by the hypothesis. Compare the observed maximum with the resulting maxima.
4. **A lost arrow.** A network showing that two markets are connected can discard which led, by how long and with what strength. Keep those details and measure whether the direction persists.

## What a trading test still needs

The November 8, 2026 methods review proposed comparing the nonlinear measure with a market's own history and simpler linear forecasts on untouched dates. Achievable entry times, adverse moves and costs would then decide whether the information was usable.

The review produced no five-minute SOL performance estimate. Further reading includes [Schreiber on information transfer](https://arxiv.org/abs/nlin/0001042) and [Holmes and Nemenman on estimation uncertainty](https://arxiv.org/html/1903.09280).
