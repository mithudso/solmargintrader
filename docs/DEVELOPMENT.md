# Development

Setup, the commands you will actually use, and the environment each component needs.

## Prerequisites

| Need | Version | Why that one |
| --- | --- | --- |
| Python | 3.13 | The codebase uses `enum.StrEnum` and 3.13-era typing; CI pins 3.13 |
| Node | 22.16+ on the 22 LTS line, or 24+ | Website SQLite fixtures use `StatementSync.columns()`, added in 22.16.0. `.nvmrc` selects the latest 22 LTS patch. |
| macOS | Any recent | Only for `soltui/` — the menu-bar app and launchd agent are macOS-only |

Backtester and research use NumPy and pandas; mongo uses pymongo; soltui uses Textual
and optional macOS packaging dependencies. Liquidity has a separate web3/httpx stack.
The extension has no build step. The optional soltui app bundle is built with py2app.

## Setup

The standalone manager is packaged separately under `botmanager/`. Its `solbot`
entry point does not import the SolTUI UI. Install its canonical simulation package, Oracle data contract, headless strategy owner
and CLI together with `python -m pip install ./backtester ./oracle ./soltui ./botmanager` in a stable
Python 3.13 environment; see `botmanager/README.md` for
configuration, delivered commands and current capability limits. No service is
installed by a read-only command.

For the coordinated paper ecosystem, `scripts/bootstrap_ecosystem.py start`
installs and verifies the five headless packages, then starts acquisition,
backtesting, forward handoff, Oracle and the local control room. See
`docs/ECOSYSTEM-BOOTSTRAP.md`. The `soltui/pyproject.toml` research-runtime package
includes the headless F5 owner without installing the native macOS app.

```bash
git clone https://github.com/mithudso/solmargintrader.git
cd solmargintrader

# Core backtester and research dependencies; study-specific extras are separate below.
pip install -r backtester/requirements.txt

# Extension: nothing to install. No npm runtime or dev dependencies, on purpose (one vendored charting library).
(cd extension && npm test)

# soltui, only if you want the menu-bar app:
pip install -r soltui/requirements.txt
```

`backtester/requirements.txt` deliberately excludes `pyarrow`, `requests` and `pytest`.
Tests use `unittest`; HTTP uses `urllib`. Do not add a dependency to solve something the
stdlib already covers.

The Coinbase top50 study has additional pinned research dependencies, including
`ripser` for persistent homology and its plotting/numeric versions. Install
`research/coinbase50-requirements.txt` in a separate research environment, not an
existing trading runtime. Its CI correctness gate is:

```bash
python3 -m pip install -r research/coinbase50-requirements.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m unittest research.tests.test_coinbase50_study -v
```

## Commands

### Backtester

```bash
# Fetch once (the only network step), then simulate offline forever.
python3 -m backtester.core.fetch --asset SOL --interval 1d --start 2021-01-01
python3 -m backtester.cli --asset SOL --strategy all --split 0.7 --out results/

python3 -m backtester.gridcli --help    # ladder grid: its own bar loop, its own entry point
python3 -m backtester.paircli --help    # pairs / cointegration
```

### Research

```bash
# What every strategy, signal and indicator says about the last cached bar.
python3 research/scripts/decide.py --asset SOL --interval 1d
python3 research/scripts/decide.py --data data/ZEC_1d.csv --json

python3 research/scripts/sweep.py            # parameter sweeps
python3 research/scripts/cpcv_sweep.py       # CPCV, with the interpretation guard
python3 research/scripts/verify_numbers.py   # re-derives every figure quoted in the research docs

# Parallel, resumable CPCV across every locally cached coin and buildable strategy card:
python3 research/scripts/strategy_config_sweep.py --plan
python3 research/scripts/strategy_config_sweep.py --workers 8
```

The config sweep does not fetch data. It discovers cached 1m/1h/1d coin files,
aggregates minute-only inputs into complete UTC 1h/1d bars when that interval has
enough complete buckets, uses each series' longest continuous window, and writes an append-only `results.jsonl` plus a
provenance manifest and OOS CPCV shortlist under
`~/.local/share/solmargintrader/research/strategy-config-sweep`. Each result is
flushed immediately, so rerunning the same command resumes. Use `--limit N` for
a bounded run. Parameterless cards get clearly labelled execution-sensitivity
cases to reach ten distinct configurations; these do not pretend to tune the
strategy itself. The shortlist requires at least ten trades and is not a
forward-test authorization or proof of profitability.

Historical CPCV evaluation sets `min_confidence=0` because each isolated fold
starts without prior resolved predictions, so the prospective confidence gate
cannot warm up inside that fold. This exception applies only to historical
research; paper and forward testing retain the configured confidence gate.

`verify_numbers.py` exiting 0 is the gate on research prose. Run it after editing any
document that quotes a number.

### Extension

From the repository root, each command below uses a subshell and leaves the parent
shell at the root. The HTTP server requires an already exported `SMT_API_TOKEN`;
see [local API setup](INSTALLATION.md#optional-the-local-http-surface).

```bash
cd extension
npm test                                              # 1072 tests
node tools/dryrun.js --ticks 8 --osc 6 --offline 100  # the integration gate
node tools/cli.js                                     # lists every command in the registry
node tools/api-server.js                              # local HTTP surface; requires SMT_API_TOKEN
node tools/verify-endpoints.js                        # live Jupiter reachability
```

Load it in Chrome: `chrome://extensions` → Developer mode → **Load unpacked** → select
`extension/`. It loads **disarmed, in dry-run**. `npm run e2e` does this load in Chrome for
Testing and checks the dry-run path; the headless dry run remains the economics gate. Neither
verifies live orders, so never claim live execution as verified.

### soltui

```bash
python3 soltui/soltui-service status   # bundle / agent / flag / launchd state
python3 soltui/soltui-service start    # also starts at login
python3 soltui/soltui-service stop     # removes the flag file
python3 soltui/soltui-service build    # rebuild after moving the repo
```

The **flag file is the real off switch**, not the menu-bar Quit item: `KeepAlive`
necessarily overrides Quit, so stopping it means removing
`~/Library/Application Support/soltui/supervise.enabled`. Read `soltui/README.md` before
rebuilding — the py2app traps there have already been paid for once.

### MongoDB

```bash
pip install -r mongo/requirements.txt
python3 mongo/schema.py --describe   # read-only; no server required
python3 -m unittest discover -s mongo/tests -t .
```

The integration cases require a running mongod. Loading with `mongo/load.py` drops and
rebuilds selected collections; use the separate instructions in `mongo/README.md`.

### Separate hosted website

`website/` owns the public wallet-account workspace, its Cloudflare Worker/D1 API and
its own pinned Wrangler development dependency. It has no runtime npm dependencies.
From the repository root, its offline source gates are:

```bash
(cd website && npm ci && npm test && npm run check)
python3 -m unittest website.engine.test_server website.engine.test_research
python3 -m website.scripts.export_research --check
```

The Python checks require the canonical backtester/Oracle packages. See
[website/README.md](../website/README.md) for optional local development, D1 migrations,
Worker bindings and deployment. Use the repository's Wrangler configuration for this
package. Tests do not deploy, configure billing or enable bot execution. The independent
Python analysis bridge uses reviewed market caches and an inert Oracle archive.

### Liquidity

```bash
(cd liquidity && uv sync --extra dev -p 3.13)
(cd liquidity && .venv/bin/ruff check src tests)
(cd liquidity && .venv/bin/ruff format --check src tests)
(cd liquidity && .venv/bin/pytest -q)
```

This component has its own dependencies and lockfile. Offline pytest excludes the
`network` marker by default. See `liquidity/CLAUDE.md` before any live command.

## Verification

Run all of these before claiming a change works:

```bash
python3 -m unittest discover -s backtester/tests -t .   # 1430 tests
python3 -m unittest discover -s soltui/tests -t .       # 1728 tests (TUI dependencies required)
python3 -m unittest discover -s mongo/tests -t .        # 73 tests
cd extension && npm test                                # 1072 tests
node tools/dryrun.js --ticks 8 --osc 6 --offline 100    # a round trip must close POSITIVE
cd extension && npm run e2e                             # real-browser load + dry-run (needs Chrome for Testing)
python3 scripts/check_docs.py                           # doc counts and retrieval indexes
```

The oscillating dry run is the one that matters most: it is the only check that closes a
round trip, so it is the only one that can catch a zero-spread regression.

## Environment variables

The extension tools read the variables below. Python tools also accept component roots,
research cache and liquidity settings. Ordinary component tools require exported settings
or their component configuration. The separate raw-capture uploader can read its selected
dotenv file; it does not export those values into the shell.

| Variable | Read by | Purpose |
| --- | --- | --- |
| `JUPITER_API_KEY` | `tools/verify-endpoints.js:18` | Live reachability check. The extension itself does **not** read this — its key lives in `chrome.storage.local` |
| `SMT_API_PORT` | `tools/api-server.js:211` | Port for the local HTTP surface |
| `SMT_API_TOKEN` | `tools/api-server.js:213,228` | Bearer token the HTTP surface requires |
| `SMT_PASSPHRASE` | `extension/tools/api-server.js` | Unseals the session-key vault for that surface |
| `SOLMT_DATA_DIR` | `research/scripts/sweep.py`, `research/scripts/cross_asset_cpcv.py` | Overrides the research CSV-cache directory |
| `AERO_LP_HOME` | `liquidity/src/aero_lp/state.py`, `soltui/liquidity.py` | Overrides the liquidity state directory |
| `AERO_LP_KEY_FILE` | `liquidity/src/aero_lp/wallet.py` | Optional path to an owner-only mode-0600 signing-key file |
| `AERO_LP_PRIVATE_KEY` | `liquidity/src/aero_lp/wallet.py` | Legacy signing-key fallback; prefer the key file or Keychain, never put a value in tracked files |
| `SOLTUI_PYTHON` | `soltui/bin/soltui` | Interpreter override for the shell launcher |
| `SOLBOT_HOME`, `SOLBOT_ECOSYSTEM_HOME` | Manager storage and machine-health adapters | Select the existing manager/ecosystem owners; reads must not create another owner |
| `SOLTUI_CONFIG_DIR`, `SOLTUI_SUPPORT_DIR`, `SOLTUI_LOG_DIR` | SolTUI configuration, portfolio and command adapters | Override private component roots |
| `SOLTUI_KEY_DIR` | `soltui/wallet.py` | Select the private key-source directory; never print its contents |
| `SOLTUI_API_PORT` | `soltui/api.py` | Local API port, default 8788 |
| `SOLANA_RPC_URL`, `SOLANA_KEYPAIR_PATH` | Manual Jupiter adapters/commands | Explicit RPC/key-path settings; neither enables blocked Jupiter V2 submission |
| `EXECUTOR_HOME`, `EXECUTOR_LOG_DIR`, `EXECUTOR_API_PORT` | Executor configuration/API | Private state/log roots and local API port, default 8789 |
| `ORACLE_WEBHOOK_SECRET` | `oracle/cli.py` | Optional TradingView body secret; prefer its private secret-file argument |
| `MONGODB_URI`, `MONGODB_URI2` | `scripts/capture_market.py` | Selected private raw-capture upload connection; environment takes precedence over its selected dotenv file |
| `ENGINE_DATA_DIR`, `ENGINE_ORACLE_DIR`, `ENGINE_ORACLE_QUOTE` | `website/engine/server.py` | Reviewed market cache, inert archive and instrument quote for read-only analysis |
| `ENGINE_TOKEN` | Website Worker and Python adapter | Server-side bearer credential; never expose it to the browser |
| `INDEX_NO_AUTO` | `index/search.py` | Set to 1 for lookup/testing without automatic semantic indexing |

`SOLTUI_BG_LOCK_FD` is an internal worker handoff, not a user setting. The macOS launcher
sets `PYTHONUTF8` and `LANG` if absent. Standard runtime variables such as `PATH` and `HOME`
retain their normal meaning.

A local `.env` may document shell settings: `.gitignore` covers `.env` and `.env.*` while
un-ignoring `.env.example`. Export settings for ordinary component tools. The raw-capture
uploader reads only its configured URI name from the selected dotenv file when the
environment lacks it. Keep that file and its explicit X509 certificate private. Hosted
Worker bindings and Stripe secrets are listed in [the website guide](../website/README.md)
and use Wrangler's secret store. Never commit a secret file or log a value; see
`docs/logging.md`. Test-only browser/isolation variables are documented by their owning
harness; this table does not make internal handoff variables user settings.

## Data

`data/` is a regenerable cache and is gitignored, so a fresh clone has none. Refetch with
`backtester.core.fetch`. Two shapes live there and they are not interchangeable:

- `<ASSET>_<interval>.csv` — OHLCV bars, `timestamp,open,high,low,close,volume`.
- `JLP_spot.csv` — a one-row Jupiter price snapshot from `core/archive_price.py`, with
  entirely different columns. Tools that expect bars must refuse it, and they do.

Coinbase is the fetch source because Binance is geo-blocked from here; mind its non-OHLCV
row ordering if you touch the fetch path.

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| `no cached data at data/SOL_1d.csv` | Fresh clone, gitignored cache. Run the fetch command |
| `N gap(s) larger than one 1h bar` | The cache has holes. Refetch, or pass `--allow-gaps` to accept it knowingly |
| `data is spaced as 1h bars but --interval says 1d` | `research/scripts/decide.py` refusing a mismatch that would corrupt its staleness and volatility figures. Use the interval it names |
| `missing required column(s)` | You pointed a bar tool at `JLP_spot.csv` |
| soltui not running after login | The flag file, not Quit. `python3 soltui/soltui-service status` |
| soltui bundle broken after moving the repo | It is an **alias** py2app build that references this checkout. `soltui-service build` |
| SolTUI.app: "A Python runtime not could be located" | The bundle's `PyRuntimeLocations` point at a Python framework that no longer exists, or it was built from a non-framework Python. Rebuild from `~/.venvs/soltui-app` (Homebrew python@3.13); `soltui-service status` shows the runtime check |
| Dry run closes a round trip flat or negative | A real regression: the exit must rest one rung above the entry. See `expectedRoundTripUsd` |

## Hosted website development

The independent `website/` package uses Node 22 or newer and pinned Wrangler
development tooling. It has no runtime npm dependencies. From the repository root:

```bash
npm --prefix website ci
npm --prefix website run db:local
npm --prefix website run dev
npm --prefix website test
npm --prefix website run check
python3 -m unittest website.engine.test_server website.engine.test_research
python3 -m website.scripts.export_research --check
```

The development configuration binds `http://localhost:8799` and omits production
custom-domain routes. Reusing the production routes in local Wrangler rewrites
request hosts and can cause `unexpected_host`. Use HTTPS for a normal wallet
session. Dedicated Python cache/archive inputs belong to the separate analysis
service; development does not install a live feed or execution worker.

Production variables and secret names are documented in `website/README.md`.
Reconnecting a conversational Stripe app does not install a Worker secret or
choose a merchant account and subscription price. Never put real credentials in
tracked examples or public browser state.
