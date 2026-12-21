# Sniper and Jupiter Perps review

21 December 2026 · Version 1.1 · Extension 0.65.1 · Compared with 212ba1d

**Keep the existing selection and risk limits.** Adding fixed price exits improved net results in both cost cases for 28 of 80 paired profiles. It reduced drawdown in both cases for 43 of 80. Only seven profiles with fixed exits finished positive in both cases. The Sniper reproduction again lost on seven of ten markets in the 82 bp next-open case. Keep collecting forward paper results before changing defaults.

## What the exit rule changed

Each pair holds the market, indicator, interval, $250 target exposure and November 19 through December 19 evaluation period fixed. Both variants can reverse on an opposite signal. One also exits at +3% or −1.5% price movement. The comparison includes profiles that failed validation. Each count requires the outcome in **both** the base and stressed cases. The last two columns give the median of the paired differences in dollars, fixed exits minus signal alone.

| Market | Pairs | Higher net | Lower drawdown | Fixed positive | Signal positive | Base difference | Stress difference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BTC | 16 | 4 | 7 | 0 | 1 | +2.51 | −15.86 |
| ETH | 16 | 5 | 8 | 1 | 3 | −9.04 | −17.16 |
| SOL | 16 | 4 | 6 | 1 | 3 | +2.69 | −17.18 |
| HYPE | 16 | 10 | 12 | 2 | 1 | +24.64 | +21.40 |
| ZEC | 16 | 5 | 10 | 3 | 6 | −55.30 | −39.63 |
| All | 80 | 28 | 43 | 7 | 14 | +0.88 | −13.96 |

All 28 pairs with higher net also had smaller drawdowns. HYPE had the largest median improvement, yet only two fixed-exit HYPE profiles were positive in both cases. The profiles share candles and the period has been inspected before. This comparison cannot establish a new edge or justify removing protection. The earlier review below defines costs and selection.

## Independent checks and repairs

- **History and timing.** The original 648,000 one-minute candles reproduced all 160 saved profiles and selection results. Across 31 days, 37,200 indicator frames computed from closed windows of 32 bars matched the historical calculation. At executable minute opens, independent side tracking agreed on 7,134,112 raw decisions, including 49,954 triggers. The replay skipped 259 empty market minutes. Both paths share indicator formulas. These counts do not test intraminute sequencing, venue fills or slippage.
- **Perps trade handling.** Regressions cover price retracement and a repeated breakout during stop settlement, stale or conflicting quotes, and a breakout that disappears before reversal. A protective exit consumes its trigger even when closed bars become available late. Each grant checks saved terms and entry cutoff. A frozen tab times out within 12 seconds. Stop revokes the session without waiting for a reply. Ambiguous submissions still require reconciliation.
- **Sniper.** Missing peer inputs get another check within a minute when needed. Flat 20-bar histories cannot qualify. Recovery recomputes a paper fill from its original bid or ask and rejects inconsistent units, fees, cash and loss dates. Older incomplete intents without the original quote remain unresolved. All 960 saved replay paths matched. Results below still apply.
- **Board.** The active filter now controls both position cards and results. Net P&L includes the marked open result after estimated costs and identifies stale prices. The live review repeats the exact profile, collateral and entry count, shows historical risk and gives a UTC cutoff. Chrome checks covered 320, 390, 768 and 1320 pixel widths, keyboard dismissal and focus return. The compact results fit 290 pixels at the narrowest width. Screen reader and participant testing remain open.
- **Speed.** Reusing a closed frame until the next boundary reduced indicator computations from 4,320 to 24 in a local ZEC 15-minute pullback check. Each of 24 runs sampled 180 ticks five seconds apart using repeated minute opens. Across nine paired measurements, median computation time fell from 42.28 to 4.35 ms. This measures the indicator path alone. Every new price still reaches the exit check.

The follow-up used deep optimizer 1.5.3, strategy 2.0.1, code 1.19.2, application 1.0.4, security 1.0.0, UI 1.1.2 and design 1.4.3. The strategy review revisited input quality, execution, risk, costs, timing and robustness against the existing method inventory. Scope was limited to the three requested surfaces. Private chart checks are recorded separately. Full method convergence, an untouched holdout, native chart execution and funded operation remain unverified.

## Reproduce the offline Perps comparison

Use the original capture with SHA-256 `a8bc12db2877321dc16f894a280b5496c0366845a7d86cf2596c71c6c884b520`. The audit checks its digest before reading the market rows.

```sh
set -e
capture=/Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/portfolio.json
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-capture.mjs --check "$capture"
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-study.mjs --capture "$capture" --check
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-audit.mjs --capture "$capture"
```

## Initial review

21 December 2026 · Version 1.0 · Extension 0.64.0 · Compared with 5300f078

**Keep paper collection running with the current rules.** The daily spot strategy lost money on the median market even in the lowest cost case for 2026. Five of 160 Perps profiles survived two cost cases after removing the largest two wins in each. Just one of those five qualified before the later window. There is no basis here to widen the live universe, increase risk or promote a new rule.

## Spot returns after costs

The extended reproduction matched all 960 saved paths. Ten USD markets share signals and shocks. The table covers January 1 through December 17, 2026, starting in cash. Each asset uses its own compounded account and pays costs on entry and exit. The drawdown column is the deepest peak-to-trough decline in any of those ten accounts. The 38 trades across the markets include correlated entries.

| Cost per side | Days to fill | Median net | Profitable markets | Worst drawdown |
| ---: | ---: | ---: | ---: | ---: |
| 42 bp | 1 | −2.43% | 4 | −8.17% |
| 82 bp | 1 | −3.99% | 3 | −8.74% |
| 82 bp | 2 | −6.15% | 2 | −11.65% |
| 110 bp | 1 | −5.07% | 3 | −9.25% |

The same 82 bp, next-open comparison through September had a median of −1.85%. A fresh start on October 1 lost on all ten markets through December 17. The overlapping windows and earlier inspection limit what the comparison can establish. Neither the spot replay nor the clock profile estimates leveraged execution quality.

## Jupiter Perps validation and later outcomes

October 1 through November 18, 2026 set eligibility and rank. November 19 through December 19 measured later results. Each window started flat. Stress delayed the signal a minute, raised slippage from 2 to 5 bp and added 1 bp of JLP impact. **Trimmed** removes each scenario's two largest winners separately and requires both remaining nets to be positive.

| Market | Profiles | Eligible | Positive later | Also positive under stress | Trimmed | Rank correlation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ZEC | 32 | 2 | 16 | 9 | 3 | 0.211 |
| HYPE | 32 | 0 | 7 | 3 | 2 | 0.038 |
| SOL | 32 | 0 | 7 | 4 | 0 | 0.537 |
| ETH | 32 | 0 | 6 | 4 | 0 | 0.754 |
| BTC | 32 | 0 | 1 | 1 | 0 | 0.382 |
| All | 160 | 2 | 37 | 21 | 5 | 0.384 |

Spearman correlation compares better validation rank with higher later base net. JavaScript and Python agreed to three decimals. ETH illustrates the distinction between ordering and profitability. The best relative ordering still left zero ETH profiles positive in both trimmed cases. Profiles reuse the same candles and often the same entries. The coefficients are descriptive. The saved profile results were reanalyzed here without recapturing market history.

The selected ZEC 15-minute EMA pullback made $18.96 on 139 exits, including 48 wins, with $62.97 maximum drawdown. Stress made $27.63 because delayed fills changed the trades. Removing two wins left $4.37 and $13.19 respectively. This was one previously inspected period. A new evaluation needs later data and the original selection kept fixed.

## What changed for paper users

| Finding | Effect and check |
| --- | --- |
| Sniper could record a planned fill before final approval | An interrupted attempt can no longer become an unapproved paper trade on restart. An admitted intent recovers once. Ambiguous legacy intents stop with the ledger intact. Funded submission still journals first and reconciles without resending. |
| Missing spot bars looked like a broken scan | The affected interval reports the need for 100 consecutive positive-volume bars. A public ETH check saw a December 19 hourly gap while all 25 five-minute rules loaded. The paper watcher waits through that specific gap. Timed-out, mismatched and expired inputs cannot authorize entries. |
| Taking less risk could look like better timing | Sniper now compares Calendar against the same mean stake applied uniformly. Skips count as zero. A synthetic 522-tick check produced two closed opportunities, one skip, 50% mean exposure and −59.52 percentage points from timing. This fixture checks arithmetic only. |
| A healthy worker could hide a stale price | Per-market warnings identify missing quotes and stale open P&L. Fresh marks clear the warnings and preserve open positions. |
| Inconsistent saved positions or used signals could restart | The loader checks cost and equity arithmetic, the retained exit journal and interval flags. Previously valid checkpoints agreed across 32,000 simulated ticks including paused accounts, all 32 HYPE profiles and mixed JLP and GUM positions. |
| A delayed worker could open on an expired signal | A mark inside a crossover minute cannot reopen a position if the decision arrives after that minute. Protective exits still work. |
| Manual review could outlive its context | The manual ticket checks feed, venue, leverage, freshness and the active tab. A fixture staged the reviewed amount once. No venue button was pressed. |

### Local performance checks

The standalone runner skips the 25 historical display replays. Seven paired runs on deterministic 300-bar fixtures yielded the following median times for local computation. Public data fetch time was excluded. At five minutes the median fell from 58.49 to 26.69 ms, hourly from 85.37 to 53.67 ms and daily from 227.86 to 26.70 ms. V2 decisions matched. The browser still receives the full scan.

The paper SQLite index contains fills only. On a 30,000-event fixture with one fill per 300 rows, recent settlement retrieval fell from about 54,189 to 370 virtual machine instructions. Results matched at five limits. The index adds work on writes, about six instructions per hold and ten per fill in this check. These measurements describe the fixtures. They cannot predict the latency of a live order.

## Review coverage and limits

The first pass addressed history, timing, accounting and presentation. An independent review found three remaining cases involving legacy paper intents, reused signals and late crossovers. The second pass reproduced and fixed all three. An independent recheck covered those cases. Chrome inspection also found 9 px labels in the new comparison. They now render at 12 px.

| Optimizer | Evidence and boundary |
| --- | --- |
| Strategy 2.0.1 | Reviewed the nine method families below. The separate private Pine study has its own 273-method applicability table and local verifier. No new strategy fit or promotion. |
| Code 1.19.2 | Scoped review of 30 changed executable and test files. C1–3, S1–5, P1–2, M1–2, M4, T1, T4 for tests and conditional M5 for entry points. M3, T2 and T3 are repository-wide. No whole-repository certification. |
| Application 1.0.4 and defensive security 1.0.0 | Start, monitor, expire, interrupt, restore and hand off. Verified fixed error messages, consent boundaries, isolated storage and dry runs. No credential, funded submission or external account checks. |
| Command 1.0.3 and query 1.2.3 | Explicit flags, bounded waits, no extra display replays, SQLite plan, result equivalence and write cost. |
| UI 1.1.2 and design 1.4.3 | Chrome for Testing at 320, 390, 640 and 1200 px, zoom to 200%, accessible labels, keyboard, warnings, stale and restored states. No participant study or native screen reader session. |
| Document review 2.6.6 | Checked operator instructions against current labels, thresholds, failure states, replay inputs and arithmetic. |

The router's other targets include hosted search pages, reusable model prompts, skill and agent definitions, model evaluations and retrieval guides. None belongs to the three trading tools. The method counts below come from the strategy package itself. A method family can have both a tested result and missing evidence.

| Strategy family | Methods screened | Evidence applied | Open limitations |
| --- | ---: | --- | --- |
| Data and simulation | 34 | Timestamp continuity, warm-up, gap, sign, price, fill and checkpoint tests | No second venue reconstruction or delisted universe |
| Validation | 25 | Chronological selection, later rank agreement, costs, cutoff and restart controls | No unseen holdout or nested refits |
| Statistics | 25 | Counted trials, linked exposures, thin trade counts and reused windows | No significance or multiple-testing-adjusted edge established |
| Risk and return | 16 | Costs, drawdown, trade count, wins and fixed exposure | No reliable ruin probability or capital scaling |
| Robustness | 23 | Delay, start date, fee variation and removing winners | Missing independent regimes and calibrated shock paths |
| Execution | 45 | Funding, borrow, liquidation, size, time fences, stop ordering and reconciliation | Missing venue depth, actual fills and live shortfall |
| Regime and attribution | 35 | Calendar stake, paired opportunities, per-market dispersion and carry | No causal attribution or independent regime count |
| Indicators and forecasts | 30 | Decision equality, unavailable inputs, closed bars and private forecast comparator | No forward calibration or independent lead-lag evidence |
| Reproducibility | 40 | Archive hashes, saved outputs, repeat execution, source identity and regression cases | Native TradingView rendering and owner installations unverified |

## Reproduction

From the checkout with the pinned Kraken data available, the first replay covers 480 paths. The extended replay checks 960 while the ten public daily responses still include the required dates. The final command checks the saved Perps rows without accessing a venue.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m research.opportunities.sniper_replay --check
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m research.opportunities.sniper_replay --extend --check
node --input-type=module - <<'JS'
import { STUDY } from '/Users/mitch/dev/solmargintrader/extension/src/perps/portfolio-study.js';
const rank = (rows, get) => rows.map(row => 1 + rows.reduce((n, x) =>
  n + (get(x) > get(row) ? 1 : get(x) === get(row) && x !== row ? 0.5 : 0), 0));
function correlation(rows) {
  const a = rank(rows, x => -x.rank), b = rank(rows, x => x.test.net);
  const mid = (rows.length + 1) / 2;
  const dot = (x, y) => x.reduce((s, v, i) => s + (v-mid)*(y[i]-mid), 0);
  return (dot(a,b) / Math.sqrt(dot(a,a)*dot(b,b))).toFixed(3);
}
for (const coin of ['All', ...new Set(STUDY.rows.map(r => r.symbol))]) {
  const rows = STUDY.rows.filter(r => coin === 'All' || r.symbol === coin);
  const count = f => rows.filter(f).length;
  console.log(coin, rows.length, count(r => r.eligible), count(r => r.test.net > 0),
    count(r => r.test.net > 0 && r.stress.net > 0),
    count(r => r.test.trim > 0 && r.stress.trim > 0), correlation(rows));
}
JS
```

Operator guides

- [/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md](/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md)
- [/Users/mitch/dev/solmargintrader/docs/JUPITER-1000X-SCALP.md](/Users/mitch/dev/solmargintrader/docs/JUPITER-1000X-SCALP.md)
- [/Users/mitch/dev/solmargintrader/docs/JUPITER-PERPS-PAPER.md](/Users/mitch/dev/solmargintrader/docs/JUPITER-PERPS-PAPER.md)
