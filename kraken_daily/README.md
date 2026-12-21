# TradingView daily ETH/USD spot

Version 1.0.0. This first release allows at most one Kraken spot buy and a sell of the confirmed fill. It starts disarmed. It uses the local Kraken CLI 0.6.0 and Chrome Beta on macOS. The browser supplies the alert. The CLI owns account authentication, validation and execution. This process has no HTTP listener.

## Signal source

The private Pine v1.6.1 strategy runs on standard KRAKEN:ETHUSD 1D candles. The historical simulation keeps both directions. Only long entries and exits emit order-fill alerts. The chart's simulated stake cannot set the exchange quantity.

Use one dedicated, signed-in Chrome Beta tab. Keep the Strategy Report and the Alerts panel's Log tab open at the top with no filters hiding new signals. The strategy report title must be `Scalping Line | Kraken ETH daily spot v1.6.1`. The monitor reads only messages under `Kraken ETHUSD daily spot 1.6.1 | one $10 entry`. Use strategy fills, the script's default message and toast notifications. Disable the webhook. TradingView saves a snapshot with each alert, so updating Pine requires checking and recreating the alert.

The account and signed-in browser profile must be trusted. Anyone able to change this chart, its alerts or the rendered page could influence the one authorized trade. Chrome must permit JavaScript from Apple Events. The monitor checks the exact layout, title and log selection, then validates the message and quote. It polls every five seconds and discards alerts older than two minutes. A sleeping Mac, a closed tab, a changed browser UI, an expired login or a disconnected network can prevent an entry or exit. There is no exchange-hosted stop. Monitor open ETH exposure in Kraken.

## Local operation

The read-only commands below use the layout ID between the chart URL's last two slashes. The private ID stays outside the repository. Run from the checkout with Python 3.13 or newer.

```sh
python3 -B -m kraken_daily status
python3 -B -m kraken_daily check --layout "$LAYOUT"
python3 -B -m unittest discover -s kraken_daily -t . -q
```

Kraken's browser login requires the account holder to run `kraken auth login` in Terminal. Keep that login active. The strategy can hold for 24 days, so an entry needs more than 25 days left on the login. Replacing the key blocks further dispatch. Verify the account, open orders, available USD, strategy and log before enabling.

**Live orders.** Only after explicit authorization, `arm --layout "$LAYOUT" --one-10-usd-spot-entry` creates the single-use approval. The separate `watch --layout "$LAYOUT"` operation starts processing future fills. Both operations use the same `python3 -B -m kraken_daily` command prefix. Start only the watcher again after an interruption. Never reinitialize a consumed or missing record to repeat a trade.

Run `python3 -B -m kraken_daily stop` to block further submissions, including exits. It cannot recall an order already sent. The local ledger and stop marker live under the user's private application data. They never belong in Git.

## What the guard checks

The reader ignores short entries and covers, wrong symbols, stale timestamps, extra fields and order quantities supplied in a message. An account-bound SQLite reservation precedes every order attempt. The adapter checks holdings, credit, outstanding ETH orders and positions, exchange minimums, fees, quote age, book depth and a 1% signal deviation limit. It reserves 1% and a cent for fees and rounding inside the $10 cap. Kraken validation checks the estimate again before a cash-only immediate-or-cancel limit order. No leverage, borrowed cash or fallback market order.

The venue determines the actual fees. The sell is limited to the confirmed acquired units above the existing ETH balance. A partial purchase can fall below the exchange sell minimum. An IOC can miss entirely. A zero fill uses the attempt. After a blocked check, uncertain receipt, partial exit or interrupted submission, inspect Kraken orders and balances before taking any further action. The monitor never retries an ambiguous request.
