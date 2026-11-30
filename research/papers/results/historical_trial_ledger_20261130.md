# Historical trial ledger and lead readout

Version 1.0.0, 2026-11-30. Continues [PR 445](https://github.com/mithudso/solmargintrader/pull/445) and [Research Plan W2](../../RESEARCH-PLAN.json) under Method 1.

## Three archived searches

The core ledger now records 8,691 configurations from the three searches named in the handoff. All three windows are seen. Sharpe is unannualized, and variance is the sample variance across scored configurations within a cohort.

| Search | Window or split | Observation | Raw N | Scored N | Mean Sharpe | Variance |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| [ZEC GUM 5m](../../json/lab/global/ZEC-GUM-5m-weekly.jsonl) | Four development weeks, 2026-10-14 to 2026-11-11 at 01:10 UTC | Net return for each reset week | 6,048 | 6,048 | −2.475807680 | 7.597410350 |
| [Coinbase ZEC spot](../../json/lab/global/ZEC-1m.jsonl) | 2026-11-12 04:57 through 2026-11-13 04:56 UTC, baseline, 25 bps per fill | Net marked equity return at regular one-minute boundaries | 1,707 | 1,623 | −0.114844658 | 0.003204282 |
| [Jupiter 1000x paper scalp](../../json/lab/global/BTC-ZEC-JUPITER-1000X-1s-per-trade.jsonl) | BTC/ZEC base recording, first 60% | Net collateral return per closed trade | 936 | 936 | −0.081966216 | 0.001668447 |

- The GUM archive contains the complete signal-by-bracket grid and four reset development returns per configuration. Four weekly observations give a descriptive Sharpe. The added week stays outside this calculation. [GUM study](zec_gum_25x_5m_walk_forward.md)
- The spot readout joins the 1,707 frozen template IDs to the completed baseline rows. At each minute mark the reconstruction uses every fill through that timestamp and the last observed book midpoint at or before it. It reconciles the separate terminal mark for all 1,707 accounts within USD 0.000001. The 84 flat accounts count toward N with undefined Sharpe. This import covers the baseline template census at 1m/25 bps. Other modes, fee levels and cadences remain outside this receipt. [Spot study](../ZEC-EXPANDED-STRATEGIES.md)
- The scalp archive reports sample-standard-error and trade count by strategy. The importer reconstructs sample standard deviation as `SE × sqrt(trades)` and retains the observation count for each strategy. Later segments share the same grid. [Scalp study](../SCALP-PAPER-BACKTEST.md)

The spot baseline enters the ZEC 1m pool under the lab's default archive root. The GUM and scalp ledger names bind their observation units. Neither contributes variance to a bar-level statistic. The raw counts measure what was searched, with dependence between configurations left intact.

## What can be re-deflated

The archived validated-configuration sweep contains 22,913 unique asset, cadence and configuration keys, of which 15,271 are evaluable. Its ZEC daily cell has 673 configurations and 661 evaluable Sharpes. Within that cell `adx_trend(14,25)` has annualized median path Sharpe 0.772936. Using the cell's full raw count, per-day cross-sectional variance 0.0002878817344 and approximately 510 bars per CPCV test path gives **DSR 0.386142**. This uses the archived sweep's 2× base settings and the same Gaussian moment assumption as the historical ranking audit. Rate the lead **not established** for new tests under Method 1's 0.5 stop rule. The separate, already-running paper trial keeps its frozen readout. This scoped estimate supersedes no published result and measures a wider search on the same asset and cadence.

The configuration results, manifest and 2,043-bar ZEC input are pinned below for reproduction on the source host. The manifest supplies CPCV geometry of 2 test groups out of 8. Its dataset digest was checked against the actual history, which runs from 2021-01-01 through 2026-08-05.

| Artifact | SHA-256 |
| --- | --- |
| Validated sweep `results.jsonl` | `7c3038b9bc1e2187081fcceae57ba7ab188a26afa4b9e0fcf11f51d104a3907f` |
| Validated sweep `manifest.json` | `57975dbe2ac37fc4c7832e429f4682012e7691406713fdbc93c903550c52da74` |
| `ZEC_1d.csv` | `ca8f7eaa3f365921506c03eb67b9027966ad2a270124257a1e80854b0c10e0a1` |

The SOL trigger denominators are exactly 13,510 daily plus 30,720 hourly, for 44,230 hypotheses. Each archive retains 300 selected near misses and no survivors. The saved event-study outcomes cannot supply the full per-bar strategy Sharpe population. Keep these counts in the search inventory and exclude them from the Sharpe variance. [Daily trigger archive](../../json/results/triggers_sol_1d.json) · [Hourly trigger archive](../../json/results/triggers_sol_1h.json)

| Lead | Window status | DSR evidence |
| --- | --- | --- |
| ZEC daily `adx_trend(14,25)` | Seen history. A separate paper run is frozen. | 0.386142 on the 673-trial ZEC daily archive cell. Repository-wide correction remains open. |
| HYPE hourly RSI dip buyer | Seen historical replay. The separately frozen forward sample is pending its scheduled readout. | Saved weekly endpoints and grid summaries lack comparable per-hour paths for the whole selection population. [Source](hype_walk_forward_2026-11-27.md) |
| Five-minute `htf_trend` | Seen archived historical OOS comparisons. | The selected rows lack exact per-bar observations and a matched search distribution. [Source](../COMPOUND-FRONTIER.md) |
| TradingView Pivot Reversal and Price Channel | Seen 28.9-day ZEC oracle proxy. | The retained output gives terminal equity and the exporter removes the equity curve. [Source](../TRADINGVIEW-NINE-COMMON-PROXY-2329.md) |
| Zero-fee Z-score short on POL/JTO | Seen screened history. | Retained weekly endpoints do not give a matched zero-fee per-bar return population. [Source](cross_chain_short_zero_fee_reread.md) |
| Volatility as a size forecast | Historical validation has been read. | DSR is inapplicable to a rank correlation on absolute moves. A signed, costed sizing strategy would be a separate candidate. [Source](../BLITZ-15S.md) |

A repository-wide lead DSR still requires deduplication across overlapping archives, compatible scored cohorts, and candidate return evidence. The 8,691 count has no common observation unit and cannot be paired with one pooled variance.

## New prospective tests

For new registrations under W2, start eligible holdout data at **2026-12-14 00:00 UTC** or after the recorded freeze and the latest previously inspected observation for that candidate and market, whichever comes last. Apply the registered purge gap after that boundary. A date alone does not establish that data were unseen. Keep a cutoff and input digest per registration. Previously registered forward cohorts retain their schedules.

Use one e-LOND sequence for new W2 promotion decisions with total FDR `alpha=0.05` and the existing Basel spending sequence. At index `t`, use `alpha × 6/(pi²t²) × (1 + prior rejections)` and submit one valid pre-registered e-value per frozen candidate and window. Start with zero decisions. Historical readouts do not spend this budget. The first threshold is approximately 0.03040, so the first e-value needs to reach approximately 32.90. This fixes the prospective budget. Submission begins when a registered candidate supplies a qualifying readout. [Online gate](../../../docs/STATISTICAL-GATES.md)

## Reproduction

Run from the repository root. The fills, bar file and parent tape stay on the source host. Their public manifest hashes are checked before any ledger append. The command is idempotent on the same inputs.

```bash
python3 -m research.lab.historical_sweeps \
  --ledger-root /Users/mitch/dev/solmargintrader/research/json/lab \
  --expanded-attempt /Users/mitch/.local/state/solmargintrader/zec-expanded-20261113/attempt-01 \
  --parent-tape /Users/mitch/.local/state/solmargintrader/zec-granular-backtests-20261113/attempt-03/tape.npz
```

The archived heads are `17890f57eb9b54784a62c5f3e70886e222d1d0784eb3ab215d772d390148ce49` (GUM, 2 entries including header), `8da70e4fe19e267da04a43f493ce7163250e7ce37d5fdbfad976fe4cd15a7da8` (spot, 86), and `c21e18c48c63e7a712f604271f61aa938c350dc2af8837f9b381677ef32f821f` (scalp, 937).
