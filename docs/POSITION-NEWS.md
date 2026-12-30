# Position news

Version 1.0.0 · Initial local feed subscriptions and Jupiter Perps exit rule in extension 0.75.0.

The collector runs on the Mac every two minutes while the user is logged in and the computer is awake. The Perps worker evaluates each fresh venue mark. No language model, paid feed, subscription account or per-headline approval is required. The collector can run with Chrome closed. Browser exits require Chrome and the owning session to stay open.

## Choose the account

| Surface | Coverage and action |
| --- | --- |
| Local status | The optional GUM watchlist uses the public owner's parent account responses, including reported isolated positions. The collector records matching articles for seven days. It cannot sign, change a position or establish that an account is flat. |
| Perps 10× paper portfolio | After starting paper Auto, select **News exits for paper Auto only**. This applies to existing and future Auto positions. The comparison bots, HYPE trials, historical replays and manual paper positions keep their original rules. The journal records the exit, both fees, carry and slippage. |
| Perps 10× dashboard and JupMonitor | In the live review select **Allow a full news exit** before confirming a strategy. Changing that option clears consent. It starts unchecked. The session reads the existing position, checks its identity on the original venue and reports **News watch only** or **News exits on** while holding. Only positions opened and confirmed under this review can close on news. A confirmed news close ends the session, including any unused entry budget. |
| Other holdings | No automated changes to Classic, independent bots, spot balances, manual positions or earlier grants. Never stop an active monitor to install this feature. |

GUM uses the reviewed local order route when available. JLP uses the Jupiter site and the connected wallet, which can require a signature. The monitor cannot approve wallet prompts. A site, price or native host outage can interrupt automation. Stops can slip or be missed. A new review does not retroactively cover an old position.

## Decision rule

1. Match the subject of an RSS title to the held coin. Recognized names include Bitcoin, Ethereum, Solana, Zcash, Hyperliquid, BNB and NEAR Protocol. Plain English “near”, “ant” and “hype” are insufficient. An unknown cashtag is informational. Ignore ambiguous multi-coin headlines, predictions and promotional language. Do not follow article links or interpret article text as instructions.
2. Screen network outages, breaches, exchange listing changes, SEC ETF decisions and Fed rate changes. Outages, exploits, delistings, ETF rejections and rate hikes count against longs. Listings, ETF approvals and rate cuts count against shorts. Rate events cover all monitored coins. A mere mention cannot trigger an exit.
3. Require two healthy publishers, distinct normalized title fingerprints, the same event class and coin or macro scope, and the same exchange for listing changes. Both publication times must follow position confirmation and fall within ten minutes of each other. Discard reports older than 15 minutes. A correction or opposing report blocks the rule. A source can syndicate or paraphrase another. Corroboration cannot establish independence or truth.
4. Record the first fresh mark strictly after both observations. Only a later fresh mark down at least 0.5% for a long or up at least 0.5% for a short within five minutes can trigger a close. This measures the underlying price move, before leverage. The trigger never supplies an order quantity or price. Stale quotes, unavailable feeds or missing evidence leave the ordinary exits in place. Existing stops, targets and time limits take precedence.
5. A live session records the evidence before requesting one full close through the existing order path. No entries, increases, reversals or retries of uncertain requests come from news. Check **Strategy activity → Live order attempts** for the two article fingerprints and the outcome. A request or acknowledgment is insufficient. Two consistent flat reads are required. Reconcile the original venue before handling any ambiguous result.

The thresholds are starting assumptions. The [historical event study](../research/papers/NEWS-EVENT-STUDY.md) did not establish predictive power. This rule may exit too late, close a profitable trade or miss an event. Compare the paper ledger to its unchanged twin over the same period before relying on it.

## Operate the collector

The following commands target the owner's macOS installation. Installation accepts one Chrome origin. The optional GUM flag reads only the configured public address for ongoing monitoring. Omit it to collect news without an account watchlist. Subscriptions and history survive an update.

```sh
/opt/homebrew/bin/python3.13 /Users/mitch/dev/solmargintrader/scripts/position_news.py install --extension-id pnokcppamfghgaimmmghoegjllhonhbh --watch-gum
/Users/mitch/.local/share/solmargintrader/position-news/position-news status
/Users/mitch/.local/share/solmargintrader/position-news/position-news status --asset SOL
launchctl print "gui/$(id -u)/io.skaas.solmargintrader.position-news"
```

The service uses CoinDesk, Cointelegraph, Decrypt, CryptoSlate, CNBC, MarketWatch, the Federal Reserve and the SEC. To remove and restore one source, use its ID as shown in status.

```sh
/Users/mitch/.local/share/solmargintrader/position-news/position-news unsubscribe decrypt
/Users/mitch/.local/share/solmargintrader/position-news/position-news subscribe decrypt
```

For an additional local news subscription, use the following commands. Extra tickers appear under `watch_only` and persist until removed. They do not establish a position, direction or authority to trade.

```sh
/Users/mitch/.local/share/solmargintrader/position-news/position-news watch BTC
/Users/mitch/.local/share/solmargintrader/position-news/position-news unwatch BTC
```

The healthy list excludes failed feeds immediately. Individual errors back off to at most 32 minutes. The worker refreshes its local read every 15 seconds during monitoring. Snapshots expire after five minutes. Times are UTC Unix seconds. A waiting job between polls is normal. A missing or stale watchlist means coverage is unknown. The native host returns compact public report metadata only. The private database at /Users/mitch/.local/share/solmargintrader/position-news/news.sqlite3 retains article metadata and position matches. Publisher requests contain no asset or wallet details.

Stop polling and invalidate the snapshot without deleting history or stopping any Perps session with the following command. The cached response can persist for one refresh. Use the existing emergency stop for urgent trading control. Stopping live automation leaves positions open.

```sh
/Users/mitch/.local/share/solmargintrader/position-news/position-news stop
```

## Verification

```sh
cd /Users/mitch/dev/solmargintrader
/opt/homebrew/bin/python3.13 -B -m unittest scripts.test_position_news
node --test /Users/mitch/dev/solmargintrader/extension/test/{position-news,perps-live-auto,portfolio-engine,portfolio-runner}.test.js
```

The offline fixtures include both sides, conflicting and duplicate stories, fresh observations, account changes, missed replies, paper costs and the one-use permit. They cannot verify a real wallet prompt, fill or investment return.
