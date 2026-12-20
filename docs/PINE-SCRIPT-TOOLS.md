# Pine Script tools and resources

Reviewed December 20, 2026 · Pine Script v6 · [TradingView research index](../research/topics/tradingview-scripts/README.md)

**Use pine-lint for quick local checks.** It caught a wrong argument, a type mismatch and a removed v6 parameter in the examples below. It also accepted a script without a declaration and a calculation that leaks future prices. For scripts you can share with TradingView, finish in Pine Editor and compare the signals on historical and live bars.

## Run the offline check

The [launcher](../tools/pine-lint.mjs) uses Node.js with network permission controls, tested on 26.15.1. It needs no npm packages. From the repository root, run the installer once on a new machine.

```sh
node tools/pine-lint.mjs --install
node tools/pine-lint.mjs --self-test
printf '%s\n' '//@version=6' 'indicator("Example")' 'plot(ta.sma(close, 10))' | node tools/pine-lint.mjs -
```

Expect `pine-lint 0.5.0`, `5 offline checks passed` and `<stdin>: clean`. For a saved file, use `node tools/pine-lint.mjs example.pine`. Where the launcher is installed on PATH, use `pine-lint example.pine`. Supply one file per call. A warning returns 0, an error returns 1 and a launcher or tool failure returns 2. Read warnings even on success.

- **Download.** The [standalone v0.5.0 release](https://github.com/folknor/pine-tools/releases/tag/v0.5.0) is a bundled Node program. The launcher checks SHA-256 `9d2da5994ea4f5fc06a44a310ec867993e6b32d3036457f60d23ed07e15c3f87` before saving and before use. Only `--install` can download it. An existing mismatched copy fails verification.
- **Privacy.** The launcher passes source through stdin, which explains the diagnostic label. It grants the child read access to the linter and no [network permission](https://nodejs.org/api/permissions.html). It rejects the upstream `--tv` flag, which uploads source. Sibling libraries referenced via `/// @source` are unavailable. Verify imports separately. Treat warnings and diagnostic text as private too.
- **Automation.** The [upstream CLI](https://github.com/folknor/pine-tools/blob/v0.5.0/packages/cli/src/cli.ts) returned status 0 with nonempty `result.errors` in JSON mode. The launcher selects `--human` for reliable error exits. Its five tests cover clean input after a license comment, broken syntax, a bad type, a misspelling and a history warning.

## How the linters compared

We tried the same 19 small scripts with three local tools. We used the standalone CLI, the JavaScript package `pinescript-v6-validator` and the Python CLI with its default rules. Each cell describes the specific issue tested. Incidental title or formatting warnings do not count as detection. These examples measure a few behaviors and cannot establish accuracy across Pine.

| Probe | [pine-lint 0.5.0](https://github.com/folknor/pine-tools) | [v6 validator 0.4.3](https://github.com/jpantsjoha/pinescript-vscode-extension/blob/main/packages/validator/README.md) | [MoDarK Python linter](https://github.com/MoDarK-MK/PineScript-Skill/blob/d54c85f3357d2c076abc987af16cef9a04f9d07d/scripts/pine_lint.py) |
| --- | --- | --- | --- |
| v6 average, license first, library, round-trip strategy | All clean | All clean | Strategy sizing warning |
| v5 average and v4 `study` | Both clean | Version warning on v5, errors on v4 | Accepted v5, flagged v4 |
| Unclosed call | Error | Error | Error |
| Unknown `ta` function and missing SMA length | Both errors | Both errors | Missed both |
| String assigned to `int` and `bool b = na` | Both errors | Missed both | Missed both |
| Removed `strategy.entry(..., when=...)` argument | Error | Missed | Error |
| Conditional `plot` | Error | Error | Error |
| No declaration, then empty input | Missed first, rejected empty | Missed first, version warning on empty | Both errors |
| Conditional `ta.sma` | History warning | History warning | Missed |
| Higher-timeframe lookahead, current versus prior close | No distinction | No distinction | No distinction |
| [New tile table](https://www.tradingview.com/pine-script-docs/visuals/tiles/) | Unknown symbol | Unknown namespace | Missed the output |

**Choose by task.** The standalone parser had the widest type coverage here. The JavaScript validator provides `validatePineScript` for reporting inside another program. The Python rules offer editor, JSON and GitHub output, including useful declaration checks. Some rules enforce style. Review each finding before making it a build failure. The [December release notes](https://www.tradingview.com/pine-script-docs/release-notes/) explain why tools with older reference data can reject valid new syntax.

### What the local collection showed

A read-only inventory found 1,216 files with 1,212 distinct byte sequences. The count includes 450 strategies, 374 indicators, 307 older studies and 85 libraries. We counted version directives after comments and ran the pinned parser separately on each v5 and v6 file, with no network permission. No script was executed. Counts include duplicate files. No files timed out or failed to run through the tool.

| Declared version | Files | Clean | Warnings only | Error reported |
| --- | ---: | ---: | ---: | ---: |
| v6 | 344 | 151 | 176 | 17 |
| v5, exploratory | 382 | 302 | 0 | 80 |

The analyzer runs its history checks only for v6. A lower warning count on v5 therefore says little about quality. Treat the error counts as a review queue. No TradingView compiler verdicts were collected. The 137 v3, 352 v4 and one unversioned file remain outside this comparison. The private source collection and individual findings stay out of the repository.

## Check the behavior in TradingView

1. **Compile and migrate.** Use [Pine Editor](https://www.tradingview.com/pine-script-docs/primer/first-indicator/), the [v6 reference](https://www.tradingview.com/pine-script-reference/v6/) and the [error catalog](https://www.tradingview.com/pine-script-docs/errors/overview/). Compile each earlier version before converting it, one version at a time. The [v6 migration guide](https://www.tradingview.com/pine-script-docs/migration-guides/to-pine-version-6/) covers Boolean values, lazy evaluation, dynamic requests and 100% default strategy margins. Compare trades before and after conversion.
2. **Check time and data.** Review [execution and rollback](https://www.tradingview.com/pine-script-docs/language/execution-model/) and [repainting](https://www.tradingview.com/pine-script-docs/concepts/repainting/). Calculate history-dependent functions on every bar and select their outputs afterward. For [CW10003](https://www.tradingview.com/pine-script-docs/errors/CW10003/), compare the series before and after moving the call. Confirm symbol, session, time zone, chart type and warm-up history.
3. **Inspect individual bars.** Use [Pine Logs](https://www.tradingview.com/pine-script-docs/writing/debugging/) in a personal copy, plots and the Data Window. Compare the first differing bar, then reload and check closed bars again. The [Profiler](https://www.tradingview.com/pine-script-docs/writing/profiling-and-optimization/) estimates cost on editable v6 scripts. Check [limits](https://www.tradingview.com/pine-script-docs/writing/limitations/) for plot counts, requests, memory and execution time.
4. **Test fills.** In the [Strategy Tester](https://www.tradingview.com/pine-script-docs/concepts/strategies/), start with standard candles. Record quantity, margin, commissions, slippage, fill timing, pyramiding and any Bar Magnifier or tick settings. Inspect gaps and bars touching both stop and target. Keep a later period untouched for evaluation, then compare new bars in a forward paper test.
5. **Check delivery.** [Alerts](https://www.tradingview.com/pine-script-docs/concepts/alerts/) run on realtime bars with a server snapshot. Recreate them after edits or input changes. Check bar-close versus intrabar frequency and separate strategy fill events from signal events. [Pine Screener](https://www.tradingview.com/support/solutions/43000742436-tradingview-pine-screener-key-features-and-requirements/) uses one indicator and a 500-bar history. Compare the same lookback when diagnosing differences.

### Where to look when a check fails

| Symptom | Start here |
| --- | --- |
| A script has no output or an unexpected declaration | Check [script structure](https://www.tradingview.com/pine-script-docs/language/script-structure/) for exactly one indicator, strategy or library declaration, then the [style guide](https://www.tradingview.com/pine-script-docs/writing/style-guide/) for organization. |
| A function rejects a seemingly valid input | Compare the expected qualifier with the [type system](https://www.tradingview.com/pine-script-docs/language/type-system/). A value that changes per bar can be too dynamic for a parameter that requires a simple value. |
| A counter resets, accumulates too far or changes on reload | Review [variable declarations](https://www.tradingview.com/pine-script-docs/language/variable-declarations/). Check the initialization scope, reassignment with `:=` and the difference between `var` and intrabar persistence with `varip`. |
| A signal moves between intervals or fills on the wrong bar | Read [other timeframes and data](https://www.tradingview.com/pine-script-docs/concepts/other-timeframes-and-data/) and the [strategy FAQ](https://www.tradingview.com/pine-script-docs/faq/strategies/). Check older [PineCoders examples](https://www.pinecoders.com/faq_and_code/) for their declared version before reusing them. |

### A clean result can still leak future prices

On an intraday chart, compare the following two requests for a daily close. The first can expose the completed day's closing price at the start of that historical day. The second requests the last completed daily bar and therefore has a deliberate delay. This pattern assumes the requested interval is strictly higher than the chart interval.

```pine
// Historical lookahead risk
currentDay = request.security(syminfo.tickerid, "D", close, lookahead = barmerge.lookahead_on)
// Last confirmed daily close
priorDay = request.security(syminfo.tickerid, "D", close[1], lookahead = barmerge.lookahead_on)
```

## Editors, runtimes and other resources

The entries below summarize the maintainers' documentation and project code. Only the three linters above received the comparison tests.

| Need | Tool and boundary |
| --- | --- |
| Editor navigation | [Pine Tools](https://github.com/folknor/pine-tools/tree/v0.5.0) includes a VS Code extension, language server, MCP server, bundled manual and reference data. [Pine Script v6 IDE Tools](https://marketplace.visualstudio.com/items?itemName=jpantsjoha.pinescript-v6-extension) shares its validator with the JavaScript package. Choose one diagnostics provider and check extension permissions. |
| Parse or transform source | [Pynescript](https://pypi.org/project/pynescript/0.3.0/) offers an ANTLR syntax tree and source regeneration. Compare the resulting source and recompile after rewriting. |
| Additional policy checks | [Pinesprout](https://pypi.org/project/pinesprout/0.1.0/) offers local rule checks and plugins. Review plugin loading and local records before use. [Pine Publish Check](https://pypi.org/project/pine-publish-check/0.1.0/) reviews publication risks. TradingView controls moderation. |
| JavaScript simulation | [PineTS](https://github.com/LuxAlgo/PineTS) runs supported Pine with supplied candles. Check [feature coverage](https://vela.dev/docs/pinets/api-coverage/) and AGPL or commercial licensing. Compare signals and fills independently. |
| Python simulation and debugging | [PyneCore](https://github.com/PyneSys/pynecore) runs Python ports. [PyneIDE](https://github.com/PyneSys/PyneIDE) offers stepping and breakpoints. Its Pine compilation uses a cloud service. Keep confidential source local. |
| Source privacy | [PineScript Syntax Checker](https://pypi.org/project/pinescript-syntax-checker/0.1.0/) and [PineScript Claude Hook](https://pypi.org/project/pinescript-claude-hook/0.1.0/) send source to TradingView. Exclude these from offline checks. |
| Reuse and publication | Start with [community examples](https://www.tradingview.com/scripts/) and [official help](https://www.tradingview.com/pine-script-docs/where-can-i-get-more-information/). Pin [library versions](https://www.tradingview.com/pine-script-docs/concepts/libraries/), credit authors and check license and [reuse rules](https://www.tradingview.com/support/solutions/43000590599-script-publishing-rules/). Test a separate private draft. Choose privacy and source visibility carefully before [publication](https://www.tradingview.com/pine-script-docs/writing/publishing/). |

## Project resources

- [Script cards](../research/papers/TRADINGVIEW-SCRIPT-CARDS.md) and [readiness report](TRADINGVIEW-CARD-READINESS.md) document 742 saved publication descriptions, 691 trading-related cards and 51 exclusions. None of the 691 qualifies as a standalone coin test. The [21 strategy cards](../research/papers/TRADINGVIEW-STRATEGY-CARDS.md) form a subset. The local Pine source collection has a different origin and count.
- The [Kraken study](KRAKEN-TRADINGVIEW.md) uses a [restricted PineTS adapter](../research/opportunities/kraken_tv_everget.py) and [pinned Python ports](../research/opportunities/kraken_tv_pyne.py). The study obtained usable numerical series from 181 of 210 adapted scripts. Order rules, inputs and costs belong to that study.
- The [bar emulator](../research/scripts/pine_bar_emulator.py) assumes an intrabar path and next-bar order eligibility. It omits spread, funding, margin and liquidation. The [ZigZag comparison](../research/scripts/rs_zigzag.py) illustrates a legacy lookahead error and its delayed alternative.
- The [charting reference](TRADINGVIEW-REFERENCE.md) covers display and JavaScript indicators. PineJS does not compile Pine Script. The [Input Optimizer inventory](../tradingview/tradingviewinputoptimizer_v2-7/README.md) documents a separate browser extension for exploring parameter combinations. Only the documentation is tracked. Keep an independent test period when choosing parameters.
