# TradingView

[All research](../../README.md)

For Pine source, start with the [Pine Script tools review and offline linter](../../../docs/PINE-SCRIPT-TOOLS.md). For chart display and JavaScript integrations, use the [platform reference](../../../docs/TRADINGVIEW-REFERENCE.md). A script description, a translated rule and a replay of that rule represent different levels of implementation.

## Script coverage

| Collection | Description | Inventory |
| --- | --- | --- |
| Native strategies | [Strategy cards](../../papers/TRADINGVIEW-STRATEGY-CARDS.md) | [Coverage](../../../docs/TRADINGVIEW-CARD-COVERAGE.md) · [Files](../../../docs/TRADINGVIEW-CARD-FILES.md) |
| Published scripts | [Script cards](../../papers/TRADINGVIEW-SCRIPT-CARDS.md) | [Files](../../../docs/TRADINGVIEW-SCRIPT-CARD-FILES.md) · [Source profiles](../../json/tradingview-script-profiles/) |
| Incomplete profiles | [Readiness criteria](../../../docs/TRADINGVIEW-CARD-READINESS.md) | [Readiness files](../../../docs/TRADINGVIEW-CARD-READINESS-FILES.md) · [Incomplete cards](../../../backtester/strategy_cards/incomplete/) |

The [research card library](../../papers/strategy_research/) contains ideas without implemented runners. To trace the interpretation process, see the [authoring prompts](../../papers/tradingview-script-profile-prompts.md), [review prompts](../../papers/tradingview-script-profile-audit-prompts.md) and [audits](../../json/tradingview-script-profile-audits/).

## Source rules and proxies

- **Breakouts** — [Channel breakout](../../papers/tv_channel_breakout_rabbithole.md) · [Price channel](../../papers/tv_price_channel_rabbithole.md) · [Volty Close](../../papers/tv_volty_close_rabbithole.md)
- **Trend and momentum** — [One moving average](../../papers/tv_moving_average_rabbithole.md) · [Two moving averages](../../papers/tv_two_ma_rabbithole.md) · [Momentum](../../papers/tv_momentum_rabbithole.md)
- **Reversals** — [SAR and pivot review](../../papers/SAR-PIVOT-SOURCE-REVIEW-2324.md) · [RS ZigZag source rules](../../papers/RS-ZIGZAG-PA-SOURCE-CONTRACT-2333.md) · [ZigZag proxy](../../papers/RS-ZIGZAG-PROXY-2333.md)
- **Shared comparisons** — [Seven source strategies](../../papers/TRADINGVIEW-SEVEN-SOURCE-CONTRACT-2324.md) · [Nine common proxies](../../papers/TRADINGVIEW-NINE-COMMON-PROXY-2329.md)

## Fee replay

Read the [Kraken fee study](../../../docs/KRAKEN-TRADINGVIEW.md) for rule coverage, omissions and execution assumptions. The [signal runner](../../opportunities/kraken_tv_study.py), [fee model](../../opportunities/kraken_tv_fees.py) and [report builder](../../opportunities/kraken_tv_report.py) expose the individual steps. Compare with the [other Kraken studies](../venues/README.md#kraken).

### Daily ETH/USD breakout

The offline daily replay uses a fixed 2022–2026 Kraken spot history. It is a Python interpretation of one daily Pine configuration, with no account access or trading. The data folder must contain the study's four-hour candles in integer cents. The replay verifies the snapshot digest. The optional source argument checks a specific Pine revision without executing it.

Supply a local study directory as the positional argument to the Python module `research.opportunities.kraken_daily_breakout`. For a rebuild, use the daily and minute options with the original Kraken archive inputs and the dated REST snapshots. The two API responses in the study cover Kraken ETHUSD intervals of 1440 and 240 minutes. The last uncommitted REST bar is excluded.

The analysis compares the configured commission, public tier fees and financing sensitivity. All models reuse the same fills. Passive prices are hypothetical. Max drawdown is sampled at trade exits. Three separate years ending 28 April 2025 rank the parameter grid by worst annual stressed performance, with a minimum of five exits per year. A candidate must remain profitable each year after removing its best trade and have no ambiguous or missing execution intervals. The later period begins on 29 April 2025. No settings cleared the screen. Keep the daily results separate from scalping on sub-minute charts.
