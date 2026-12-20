# What a trading monitor should show when prices stop updating

A dashboard can keep displaying a plausible price long after the market feed has stopped. A useful monitor shows when the price was observed, when it arrived and whether anyone has verified the account since then.

## Three records worth comparing

The November 9, 2026 review examined fifteen areas of automated trading oversight. Three records explain many discrepancies a reader might otherwise mistake for trading performance.

- **Market data.** A timestamp on a screen can refer to the latest refresh, even when the underlying price is old. The source event time and receipt time reveal different delays.
- **Orders and balances.** An instruction can be accepted while the fill is still unresolved. Comparing the venue's open orders, completed transactions and positions helps expose the difference.
- **Account value.** Deposits and withdrawals change the balance independently of investment gains. Net performance also depends on fees and financing.

## What recovery would need to demonstrate

After a disconnect, a monitor needs evidence that subscriptions resumed and missed events were reconciled. Repeated alerts may describe one incident. Grouping them should preserve the sequence of observations and show whether the issue reopened after acknowledgement.

The review identified unresolved questions around reconnection, duplicate handling and latency measurement. It did not demonstrate a deployed recovery drill or guarantee an alert deadline. Those claims require observations from the running system, including what happened while the connection was unavailable.
