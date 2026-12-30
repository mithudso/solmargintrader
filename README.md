# solmargintrader

## oraclebot.io website

The public research and wallet-account workspace is hosted at https://oraclebot.io
See [the website guide](website/README.md) for account storage, Stripe seven-day
trials, the research archive and the separate Python analysis adapter. Billing,
analysis availability and live venue execution have independent readiness gates.
Bot configurations in this release are inactive paper definitions.

## Auto-invest design

The design and offline replay compare scheduled purchases with BTC trend filters
under identical deposits.
Change the loss limit and inspect costs, drawdowns and exposure to a single coin.
The historical examples cannot access accounts or place orders.

Read the design at https://github.com/mithudso/solmargintrader/blob/master/docs/AUTO-INVEST.md

Open the standalone preview in a local browser from
[/Users/mitch/dev/solmargintrader/design/auto_invest/index.html](/Users/mitch/dev/solmargintrader/design/auto_invest/index.html)

## Sniper v2

The Scalp window can compare v2 with a BTC 200 paper control and show five leading coins.
The separate spot runner defaults to paper and supports guarded Jupiter and Kraken automation.
The daily replay found no consistent advantage across markets. See
[/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md](/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md)
for results, controls, execution limits and recovery.

The [Jupiter paper monitor](eth_perps/README.md) follows JLP, GUM and Jupiter
1000x listings. Run `python3 -B -m eth_perps.rotation tui` or choose **Paper monitor**
from either Jupiter panel. Both control the same simulated position with up
to $10 collateral, 10× for Perps or 500× for 1000x Classic.
It approves strategies with positive historical net profit after modeled
costs, then ranks current entry signals by that profit. Stress and date
windows are diagnostics. The paper account cannot place a funded order.

**Forward** tracks each tested strategy independently on every Jupiter
listing. Open **Tests** for its realized and open paper results. The local
service keeps comparing signals across tabs and restarts, including when
Paper Auto is off or the shared paper account already has a position.

Choose **Compare paper tests** beside a tested strategy, or press **C** in
JupMonitor, to compare the original with six market-aware alternatives.
The seven simulations start together and keep separate results. The
comparison has no funded controls.

Choose **Start live trade** beside a ready **Opportunities** match to
review one real entry on that signal. JupMonitor offers the same action
with **V** on a highlighted match. To wait for a strategy's next signal,
select the coin, venue and strategy in the monitor's **Live auto** controls.
Chrome Beta requires separate
confirmation for one entry on that venue and coin, with up to 10 USDC
collateral. The real-money session uses the chosen entry and exits even
when the paper leader changes. Keep both the monitor and Jupiter tabs open.

## Trading research, execution tooling and the hosted workspace

[Browse research by topic](research/README.md) for strategy tests, trading costs,
asset studies, signals, TradingView and validation. The [document archive](archive/root-docs/README.md)
holds earlier guides, reviews and project handoffs.

The Oracle winner TUI now has an explicit leveraged-controls panel and a
persistent ZEC/BTC paper forward test. See
[the leveraged Oracle guide](docs/ORACLE-LEVERAGE.md) and the
[5/10/15/20-minute reversal/shape study](research/papers/REVERSAL-SHAPES.md). The [second-turn study](research/papers/REVERSAL-SECOND-TURN.md) evaluates the first downward and subsequent upward moves as retrospective observations.
The [multi-timeframe study](research/papers/MTF-REVERSAL.md) reports its separate retrospective test and paper observer limitations.
The standard10x CLI adapter supports BTC. The1000x integration checks BTC/ZEC
service transactions with the pinned SDK and submits explicit owner-signed
requests through the official keeper service. Trading starts disarmed.

| Path | What it is | Language |
| --- | --- | --- |
| [`website/`](website/README.md) | Cloudflare wallet accounts, optional Stripe billing, public research and a separate read-only canonical analysis adapter. Trading definitions remain inactive. | JavaScript ESM/Python |
| [`ecosystem/`](ecosystem/README.md) | Paper bootstrap, shared Oracle/F5 coordination, external bot registrations and a local paper control room with delegated operations. | Python 3.13 |
| [`oracle/`](oracle/README.md) | Source-labelled market observations, prospective strategy votes, durable history, read-only MCP subscriptions and explicitly enabled TradingView workers for Coinbase spot or Jupiter ZEC Beta perpetuals. | Python 3.13 |
| [`botmanager/`](botmanager/README.md) | Standalone `solbot` CLI: pinned bot specifications, legacy discovery/control and an explicit multi-instance reference-paper supervisor for Grid, DCA, Trend and Momentum. Reuses the shared Oracle archive; Jupiter quote evidence stays separate. | Python 3.13 |
| [`backtester/`](backtester/README.md) | Offline event-driven backtester for spot and Jupiter-Perps-style leveraged strategies, with an honestly modelled borrow fee. **No live-trading capability, by design.** | Python 3.13 |
| [`research/`](research/README.md) | Strategy survey, ranked lists, parameter sweeps and the per-bar rule readout, built on the backtester. | Python |
| [`extension/`](extension/README.md) | Holdings, P&L, pool discovery, backtests and strategy changes, swap quotes and alerts for Base and Solana, plus an experimental grid on Jupiter (Solana) with hard risk rails — a Chrome MV3 extension plus a CLI and a local HTTP API over one shared command registry. **The grid is the part that can place real orders.** | JavaScript (ESM, no deps) |
| [`soltui/`](soltui/README.md) | macOS menu-bar app and TUI for signals, paper positions and research, supervised by launchd. Manual Coinbase spot orders use a separately armed path. | Python 3.13 |
| [`mongo/`](mongo/README.md) | Local MongoDB copy of everything measured — bars, strategies, readouts, backtests, CPCV results — plus a runnable query reference. Derived; the files stay the source of truth. | Python 3.13 + pymongo |
| [`executor/`](executor/README.md) | **Guarded live swaps.** Jupiter spot swaps on Solana behind a semantic transaction verifier, hard rails, a research gate, a dry-run soak and an append-only journal. CLI and loopback API share one JSON envelope. Dry-run by default. | Python 3.13 (own venv) |
| [`liquidity/`](liquidity/README.md) | **Archived on 2026-11-08.** Aero Slipstream LP manager and pool scout on Base, retained for reference. The service stays disabled with its kill switch set. | Python 3.13 + web3 (own venv) |

> Research and educational tooling, not financial advice. Simulated past performance does not
> predict future results. Grid trading is short volatility: it earns in a range and loses in a trend.
> Leveraged positions can be liquidated. Trade only capital you can lose entirely.

**[Perps 10×](docs/JUPITER-PERPS-PAPER.md#perps-10-auto-and-comparison-bots)** ranks
160 Jupiter profiles using two cost scenarios. Auto shares one virtual account.
Ten independent comparison bots track two strategies per market. Open it from the
extension popup or any supported Jupiter Perps panel. Each profile compares fixed
sizing and three loss responses under the same 5% halt. See the
[profitability review](docs/PROFIT-FACTORS.md). **Manual live trade** prepares a
10× ticket for you to submit and manage. **[Start live trade](docs/JUPITER-PERPS-PAPER.md#live-auto-on-a-selected-profile)**
opens a real-money review for the selected coin and strategy. A confirmed session
can submit orders in a dedicated Jupiter tab. Keep both tabs open. **Stop live auto**
ends monitoring and leaves any position or pending request for you to manage.

**[HYPE Auto](docs/JUPITER-PERPS-PAPER.md#hype-auto)** is a separate 10× paper
bot. Use **HYPE Auto · 10× paper** in the popup, select a strategy, then choose
**Start HYPE paper bot**. Its orders, balance and controls are independent of
the 11 portfolio accounts. It cannot place real orders.

The [Jupiter Perps paper panel](docs/JUPITER-PERPS-PAPER.md) covers SOL, ETH, BTC,
ZEC and HYPE with editable margin, leverage and exit levels. The replay compares
fixed collateral and fixed position size under their separate JLP and GUM fees.
On ZEC, **ZEC Auto · 10× paper** watches both sides of a 10-minute or 15-minute
Price Channel. Chrome can check a running trial while the panel is closed.
See the [10× controls and limits](docs/JUPITER-PERPS-PAPER.md#zec-auto).
On ZEC, **Compare strategies** shows the [300-case comparison](docs/JUPITER-PERPS-PAPER.md#zec-strategy-comparison)
and loads a chosen taker setup into the paper form. All 60 modeled 50× cases lost money in both periods.

## Automated paper ecosystem

The operational control room adds server buttons, configuration launches, stage progress, per-coin paper P&L, selected Oracle voters, a source-linked wiki and an isolated manual Jupiter swap page. Oracle also records all strategy directions, the full-catalog aggregate and prior-bar shape for each evaluated tick, then overlays those calls on its observed-price chart. See [the operating guide](docs/ECOSYSTEM-CONTROL-ROOM.md).

`python3 scripts/bootstrap_ecosystem.py start` installs the headless components,
checks health, acquires the configured universe, runs the complete strategy matrix
and hands usable results to registered forward trials with per-coin Oracle
forecasts. See [setup and recovery](docs/ECOSYSTEM-BOOTSTRAP.md) for source,
coverage and lifecycle limits.

## ZEC ensemble study

The ZEC study tests 1m and 1h hypotheses using checksum-verified Binance ZEC/USDT
history, a shared causal ensemble policy, validation-only selection and ten
independent paper forward accounts. The selected top configuration is published
on the Oracle page. See [measured results and reproduction](research/papers/docs/ZEC-ENSEMBLE-STUDY.md)
and [forward owner and recovery](docs/ZEC-ENSEMBLES-FORWARD.md).

The [weekly coin runner](research/papers/WEEKLY-COIN-STUDY.md) repeats the candle-supported
ZEC analyses for a named coin using a fresh seven-day minute snapshot. Its first
[ETH report](research/json/eth-week-20261117/report.md) includes matched BTC/ZEC
correlations, chronological strategy comparisons and explicit input exclusions.
The [ZEC/USD five-minute mean-reversion analysis](research/papers/ZEC-5M-MEAN-REVERSION.md)
covers the frozen RSI, z-score and Bollinger Band ensemble, with a linked strategy card.

## Shape-aware spot study

The [Coinbase spot shape study](research/papers/SHAPE-AWARE-SPOT.md) tags completed hourly,
six-hour and daily candles, compares individual strategies and mixtures, and tests
train-only shape routing. Its zero-commission scenarios retain spread/slippage;
Coinbase One does not waive Advanced Trade fees.

The [ZEC cycle validation](research/papers/ZEC-CYCLE-VALIDATION.md) tests apparent regular
peak/dip spacing against no-clock simulations and frozen future forecasts. A
short local rhythm was visible, but the declared tests did not validate a stable clock.

The [Coinbase top50 study](research/papers/COINBASE50-GRID-CYCLES.md) compares wavelength
consistency, hour-of-day seasonality, grid-coin selection, chart geometry and
persistent homology. Its factorial spot backtests count idle cash, residual
inventory and execution costs, and keep incomplete-history exclusions visible.

## Combined research and prospective plan

The [trial meta-analysis](research/papers/META-ANALYSIS.md) consolidates the retained
strategy families, tests actual API fees and passive attribution, and compares
an independent recommendation. The [frozen paper cohort](docs/META-FORWARD.md)
runs ten separate accounts with durable future-only decisions. The tiny
authenticated live round trip validates execution plumbing; prospective profit
remains unqualified.

## Position news

[Position news](docs/POSITION-NEWS.md) follows public finance and crypto feeds.
It can close a reviewed Jupiter Perps position after a corroborated event and
a fresh adverse move. Paper and funded exits have separate controls.

## News publication and price study

The [coin-news event study](research/papers/NEWS-EVENT-STUDY.md) follows 61 reviewed
publication events across six coins, with prepublication moves, market controls
and delayed-observation checks. Its minute-bar proxies and selected historical
sample do not establish a causal effect or a calibrated trading forecast.

## ZEC Volty 25× bot

The standalone [Volty owner and Chrome section](docs/JUPITER-ZEC-VOLTY.md) track
five-minute ZEC breakouts. The host can place funded long or short GUM orders
when explicitly configured and started in live mode. The Chrome section shows
the signal, order acknowledgment and confirmed venue fills.

## Managed bot suite

The current coordinated source candidate is manager 0.7.11, research-runtime 0.4.8
and ecosystem 0.4.20, with backtester 0.2.2, Oracle 0.2.7, optional executor 0.2.3
and extension source 0.16.0. Archived liquidity source is 0.1.1 and remains disabled. It retains paper/disarmed defaults and separates source
checks from installed acceptance and final delivery. Run `solbot --help` for the ordered
walkthrough, `solbot ui open` for the verified control room, and `solbot health-check`
for collector measurements. The [managed suite guide](docs/bot-manager-managed-suite.md)
covers persistent startup, component alerts, Chrome recovery and platform setup.
Research operations and evidence limits are in [the 0.6 guide](docs/bot-manager-0.6-operations.md); the
[handoff](docs/bot-manager-handoff.md) preserves the earlier M4 0.5.0 release history.

## Quick start

See [how to open the TUIs and run repository scripts](docs/RUNNING-TOOLS.md)
for the SolTUI and Oracle launch commands, the local control room and study verification.

The dated research tables preserve earlier experiments. The 2026-11-06 audit changes
simulation accounting and metrics; rerun experiments before treating stored rankings as
current-engine results. Archive-number checks verify transcription, not a fresh experiment.

Trigger live signing also requires an independent transaction-intent verifier that the
bundled signer does not yet provide. Dry-run remains the verified execution path.

```bash
# Backtester — fetch once, then simulate offline
pip install -r backtester/requirements.txt
python3 -m backtester.core.fetch --asset SOL --interval 1d --start 2021-01-01
python3 -m backtester.cli --asset SOL --strategy all --split 0.7 --out results/

# Extension — no install step, no dependencies
cd extension
npm test                                               # 1513 tests
node tools/dryrun.js --ticks 8 --osc 6 --offline 100   # end-to-end tick loop
node tools/cli.js                                      # every available command
```

Load the extension: `chrome://extensions` → Developer mode → **Load unpacked** → select
`extension/`. It loads **disarmed, in dry-run**.

## Tests

```bash
python3 -m unittest discover -s backtester/tests -t .   # 1433 tests
python3 -m unittest discover -s soltui/tests -t .       # 1734 tests (TUI dependencies required)
python3 -m unittest discover -s mongo/tests -t .        # 74 tests
cd extension && npm test                                # 1513 tests
```

Counts are asserted by CI, so a stale number here fails the build rather than
misleading a reader. See [docs/TESTING.md](docs/TESTING.md) for what each suite covers.

## Secrets and local configuration

No credential is stored in this repository. Every key, token, RPC URL with a key
and wallet path comes from your environment or an owner-only file outside git:

1. Copy the names template: `cp .env.example .env` (`.env` and `.env.*` are gitignored;
   only `.env.example` is tracked).
2. Fill in only the values the component you run needs, then load them into your
   shell: `set -a; . ./.env; set +a`. Components read `os.environ` / `process.env`;
   none of them auto-loads `.env`.
3. Keep wallet keys in mode-0600 files outside the repository and point at them with
   the `*_KEY_FILE` / `*_KEYPAIR_PATH` variables. Hosted Worker secrets go through
   `wrangler secret put` (see [website/README.md](website/README.md)).
4. Before pushing, run `scripts/secret_scan.sh staged` (or `history` for every commit).
   The `Secret scan` CI job runs `scripts/secret_scan.sh all` on every pull request.

The scan uses a pinned, checksum-verified gitleaks and the policy in
[.gitleaks.toml](.gitleaks.toml). Test canaries are allowed by word (`synthetic`,
`fixture`, `canary`), not by path, so a real key pasted into a test still fails.

## Three surfaces, one registry

Every extension action lives in `extension/src/core/commands.js`. The Chrome message handler, the
CLI and the HTTP API are thin adapters over that registry, and a parity test fails the build if any
surface drifts. So anything you can do in the extension UI, you can script:

```bash
cd extension
node tools/cli.js setConfig --lower 60 --upper 90 --rungs 7 --notionalPerRungUsd 12
node tools/cli.js levels          # rung ladder + gross spread per round trip
node tools/cli.js plan --price 75 # what it WOULD place; places nothing
node tools/cli.js arm
node tools/cli.js tick --count 3
node tools/cli.js pnl --json
```

For the HTTP surface, from `extension/`, generate a token in the invoking shell
without printing it. The server requires `SMT_API_TOKEN` and never prints its value:

```bash
export SMT_API_TOKEN="$(openssl rand -hex 24)"
node tools/api-server.js --port 8787
```

An authorized caller must supply that same token in the `Authorization: Bearer`
header. Keep it in the caller's environment; do not echo it or paste its value into
logs. The server prints a URL and an example with the literal `$SMT_API_TOKEN` name,
not a generated credential. See [local API setup](docs/INSTALLATION.md#optional-the-local-http-surface).

Full reference: [docs/API.md](docs/API.md).

## Two findings that shaped the extension

**The bundled HTML dump is not Jupiter's code.** `jup.ag/` holds 16 rendered HTML files and zero
`.js` bundles — it references `jup.ag/assets/index-*.js` but never fetched them. It was still
useful: it identified the intended venue, yielded real token mints, and revealed a bundled
`vendor-anchor-*.js` implying client-side Anchor instruction building. It is gitignored (~42 MB).

**The Perps data adapter is read-only. A confirmed live session can place real orders.**
The extension uses the trading controls in a dedicated Jupiter tab. Check the
contract and risk limits before confirming. For a missing confirmation, follow
[the reconciliation steps](docs/JUPITER-PERPS-PAPER.md#investigate-a-live-request)
before attempting another entry.

The separate **Trigger V2** signing path remains blocked pending independent
transaction verification. The optional Oracle TradingView worker can trade
ZEC through the **GUM Beta** order Action API. See [its funding and signing
requirements](docs/JUPITER-ZEC-WEBHOOK.md).

## Project wiki

The existing [control-room wiki](docs/ECOSYSTEM-WIKI.md) is the maintained project
navigation. It links verified commands, reference guides, scripts and strategy
material to their authoritative sources. Open the control room with `solbot ui open`
and select its Wiki view; `solbot ui status` only discovers a verified current URL.
The wiki guide also works from a source checkout without starting any service.

## Docs

**Start here**

- [docs/onboarding.md](docs/onboarding.md) — an offline-first entry path and optional component setup
- [docs/codebase-overview.md](docs/codebase-overview.md) — the file map, all ten components
- [docs/COMPONENTS.md](docs/COMPONENTS.md) — what each module does and depends on

**Working in it**

- [docs/repository-review-2026-11-08.md](docs/repository-review-2026-11-08.md) — architecture review, executor integrity repairs and remaining limits
- [CONTRIBUTING.md](CONTRIBUTING.md) — focused changes, verification and workflow records
- [docs/requirements.md](docs/requirements.md) — implemented requirements and runtime boundaries
- [docs/MCP.md](docs/MCP.md) — connector boundaries and offline retrieval
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) — setup, commands, env vars, troubleshooting
- [mongo/README.md](mongo/README.md) — the local research store and its query reference
- [docs/INSTALLATION.md](docs/INSTALLATION.md) — prerequisites, install, verify, uninstall
- [docs/SCRIPTS.md](docs/SCRIPTS.md) — every runnable entry point: purpose, options, real output, when *not* to use it
- [docs/TESTING.md](docs/TESTING.md) — what is covered, what is not, how to verify
- [docs/known-issues.md](docs/known-issues.md) — what is already known to be broken

**Design and behaviour**

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — component map, the tick, restart safety, venue seam
- [docs/API.md](docs/API.md) — every command across all three surfaces
- [docs/integrations-and-assumptions.md](docs/integrations-and-assumptions.md) — external services and the assumptions baked in
- [docs/external-calls.md](docs/external-calls.md) — every call that leaves the machine
- [docs/TRADINGVIEW-CARD-COVERAGE.md](docs/TRADINGVIEW-CARD-COVERAGE.md) — source inventory, existence matches and missing indicator/strategy cards
- [docs/TRADINGVIEW-REFERENCE.md](docs/TRADINGVIEW-REFERENCE.md) — TradingView charting docs distilled: indicator parity, PineJS, datafeed, drawings, Broker API, licensing
- [docs/caching-and-optimization.md](docs/caching-and-optimization.md) — cache ownership and invalidation
- [docs/logging.md](docs/logging.md) — what is recorded, and which paths record nothing

**Operating and safety**

- [docs/SECURITY.md](docs/SECURITY.md) — key custody, API token, threat model
- [docs/runbooks/incident.md](docs/runbooks/incident.md) — stop execution and reconcile an unknown outcome
- [docs/runbooks/rollback.md](docs/runbooks/rollback.md) — revert code while preserving live-state evidence
- [docs/runbooks/handoff.md](docs/runbooks/handoff.md) — resume from prompt, memory and Git state
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — dry run to live, kill switch, incident steps
- [CLAUDE.md](CLAUDE.md) / [AGENTS.md](AGENTS.md) / [GEMINI.md](GEMINI.md) — rules for agents working in this repo

`docs/high_signal_file_index.json` is the machine-readable form of the overview, generated by
`scripts/build_doc_index.py`. `scripts/check_docs.py` fails the build if either drifts from the
code — including the test counts quoted above.

## Coin suitability skill and Bots ranking

The simulation-only coin-fit tool supports single and bulk screens, fast provisional ranking and a detailed ten-scenario audit. The Bots tab provides ranking, selected-coin audit, reasons, equity and cancellation; the CLI and reusable Codex skill call the same backend. See [coin-fit usage and limits](research/json/coin-fit/README.md).
