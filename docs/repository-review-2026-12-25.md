# Repository review, December 25, 2026

Version 1.0.0 covers the source at `23dd9d8` and the repairs in this change.

**Three reports could mislead a reader.** The bar queries combined prices from
different sources. The strategy audit could call a one-trade result a winner
despite a 30-trade minimum. The documentation check could include an
uncommitted test from a second directory. The repairs keep the underlying
observations and trading policies intact.

## Scope

The starting revision tracked 9,146 files. The router omitted 163 previous
audit records and seven vendor files. Of the other 8,976 paths, it matched
8,268 to specialist reviews. The remaining 708 were mostly data, configuration
and archives. A separate code inventory included configuration and SQL.
The two inventories overlap.

| Area | Work performed | Limits |
| --- | --- | --- |
| Code and commands | The source inventory covered 1,919 paths. Checks included 1,406 Python compilations, 464 JavaScript parses, Bash syntax, TypeScript, C++, YAML, JSON and SQLite. Focused reviews traced the affected callers and regression tests. | Parsing a file does not establish its runtime behavior. The full set of code review passes was applied selectively. |
| Database queries | All ten migrations ran on empty in-memory SQLite. The eight MongoDB examples ran against inert cursors. Regression fixtures exercised aggregation, daily cadence and run isolation. | No hosted database changes or production query timings. The MongoDB fixtures exercise a subset of the server operators. |
| Website, design, UI and search discovery | The visual inventory covered 26 HTML files, 16 stylesheets, 29 PNGs and 21 SVGs. The website review exercised five browser suites, nine automated accessibility samples and public article links. | Keyboard and rendering evidence comes from Chromium. Screen readers, other engines, live search ranking and field performance remain unmeasured. |
| Documentation and retrieval | Scanned 1,760 prose paths, extracted two papers, checked the reference family and verified updated source references. The two papers state their historical sample limits. | Historical catalogues and captured studies retain their original scope. Three archival documents and one dated generated inventory contain unresolved relative links. |
| Agents, prompts, skills, evaluations and configuration | Reviewed four agent definitions, two archived prompt bundles, five skill guides and three evaluation suites including the new cases. Verified the advisory response validator, offline signal behavior and routing fixtures. | Routing labels describe expected behavior. No model quality or live dispatch measurement. Client precedence and guide length remain configuration advisories. |
| Defensive controls | Existing offline executor and liquidity checks passed. The extension stayed disarmed through 32 browser checks. The eight-tick simulation closed one round trip with zero unknown-fee fills. | These are fixture outcomes. No live transaction or provider qualification. |

## What changed

### Price histories

The regression fixture uses three overlapping SOL histories. It previously
produced one row. It now reports each history separately, with a 10% return
and 10% range in each. Source, pair, file path and frame identity distinguish
the histories. The provenance report shortens checksums after grouping.

### Strategy evidence

The 4,434 card paths across three trees contain 1,688 distinct byte sequences.
The active registry contains 34 strategies. Offline checks covered eight
synthetic prefixes for each strategy and 204 cost and delay scenarios.

The audit flags missing scores, incomplete comparisons and 50 repeated
asset, interval and strategy keys across exports. It retains the repeats in
the trial count. Of eight apparent duplicate pairs, only the daily BTC pair
had matching results and prior exposure evidence. The adjustment now counts
199 effective trials out of 200, up from 192.

The audit uses the same search population for the trial count and the
dispersion of annualised Sharpe scores. Previously, splitting four synthetic
trials into two exports changed the leading score's deflated Sharpe ratio
from 0.486 to 0.990. Both arrangements now give 0.486.

The minimum of 30 trades withheld 21 verdicts. None of the remaining 179
rows cleared the revised benchmark. The old report flagged three rows as
winners, including two copies of the same ZEC result. This is a correction
to the historical comparison. It makes no forecast.

The rank comparison uses the 21 strategies that qualified in all eight
datasets. Equal scores share a rank. Ambiguous rows and missing peers can
no longer create a rank swing. The audit also preserves separate exports
with the same filename, rejects blank identifiers and withholds estimates
when the requested split cannot supply enough observations. All 1,084
checked published figures still match.

Of 310 strategy methods, 100 ran, 160 lack sufficient data, 15 require live
observations and 35 do not apply. Some historical durations use fallback bar
counts. The stored summaries cannot reconstruct the missing raw observations
or establish future returns.

### Website 0.4.2

Keyboard focus skips hidden navigation. Escape restores focus to the menu
button. Short screens can scroll to Settings. Skipping navigation or choosing
the current view keeps an edited backtest intact. Independent checks verified
seven loaded asset hashes and 23 browser behaviors at 360 × 640 and 660 × 288.
Automated contrast flags fell from 197 to zero across the nine sampled layouts.
Eight paper citations now resolve through the published article catalogue.

The backtest reconciler merges the queued and running ranges of its existing
index. One global limit selects the oldest 20 items, with job ID breaking ties.
The old and new statements returned identical ordered rows at five fixture
sizes from zero through 50,000 jobs. At 5,000 and 50,000 jobs SQLite 3.55.0
used 509 virtual machine instructions instead of 875 and avoided a temporary
sort. Elapsed times varied.

### Development tools

Test discovery now checks exact paths from committed parents before importing
test modules. The previous fixture counted two tests where only one belonged
to the commit. With a warm interpreter and five alternating pairs, the median
time for the Python discovery portion fell from 343 ms to 117 ms. Both runs
counted 3,240 Python cases. The separate Node tally brought the documentation
total to 4,726. A missing TAP summary now fails the check when Node ran.

Keyword search skips semantic startup in both the CLI and library. The
manifest builder constructs the owner set once and hashes the array once.
Synthetic arrays verified that multiple chunks can share one source while an
unrelated file stays out of the manifest. The review used no model inference.

The simulation context parses as YAML again. The five-minute guide now
explains missing inputs, adaptive weights, coin eligibility and the difference
between an observed direction and a trade. Four new evaluation cases and
20 labeled routing examples cover those boundaries.

Under load, the bot editor tests sometimes replaced the configuration
response before the initial tab activation had finished. The fixtures now
wait for the tab to load and supply the same fields as the command. No
production bot settings changed.

## Remaining evidence

The final Ruff inventory reported 1,163 findings across 369 unchanged files.
The changed Python files pass the configured rules. The earlier catalogues,
live provider checks and incomplete strategy methods remain separate follow-up
work. This review made no production deployment, trading configuration change,
semantic rebuild or revision to published research results.
