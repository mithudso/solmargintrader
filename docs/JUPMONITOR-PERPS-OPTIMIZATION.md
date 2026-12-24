# JupMonitor and Jupiter Perps review

Version: 1.0.0
Delta: Initial review of terminal 2.4.2, paper service 2.3.2 and extension 0.69.2.

## What changed

| User action | Previous behavior | Result and verification |
| --- | --- | --- |
| Review an active strategy | An old quote could outlast the last closed candle in the picker. | Both clients explain what is missing. Fixtures cover expiry at 12 seconds and the next candle boundary. The terminal labels its confirmation as a snapshot. |
| Switch between tests and the log | Returning could lose the selected strategy. | The terminal restores the same strategy within its market. A different market has its own selection. Escape cancels without sending a request. |
| Follow a saved Perps profile | An unknown symbol could leave a different market selected. | An unavailable link leaves the profile empty. A browser fixture checks the selected profile, trading buttons and keyboard focus. |
| Wait for a slow status read | A later poll could invalidate every outstanding result. | The board lets one read finish. Heartbeats and Stop can take priority. Tests resolve requests out of order. |
| Watch an open paper trade | Missing marks made equity look like the realized balance. | Equity and open profit or loss become unavailable until a fresh mark arrives. The side, position and realized result remain visible. The browser fixture drops and restores the price. |
| Refresh the market list | A reused ticker could keep the previous contract's data. | Quotes, studies and late replies are discarded for a replaced contract or feed. Independent checks permuted the completion order of catalog, study and quote jobs on two venues. |
| Check test coverage | Closed listings appeared as data failures and retried every 30 seconds. | The summary counts open markets separately and keeps closed listings visible for pricing. Tests cover closure during a pending study, manual refresh and reopening. |
| Compare historical entries | An intraday signal could fill after its next bar went missing. Exact range endpoints could disagree between replay and ranking. | One-minute and hourly fixtures require an adjacent bar. The existing 1% range includes both boundaries. Tests check the nearest representable values outside the range. |

## Cost of refreshing

In a synthetic Chrome run with 208 strategy rows, eight quote-only updates
caused 6,656 row additions and removals before the change and zero after.
The first action button retained its identity. Median update time fell from
11.05 ms to 1.4 ms in that run. A change to the strategies, their availability
or the trade log still triggers a redraw of the affected table.

With 10,000 completed paper requests in an in-memory SQLite database,
250 empty pending checks took about 38 ms for status and 40 ms for the
worker. A partial index restricted to unfinished requests reduced those
times to about 0.09 ms and 0.12 ms. The query plans used the new index.
The index adds maintenance on enqueue and completion. A short history
will see a smaller benefit. The timings describe only these fixtures.

## Coverage

The deep optimizer 1.5.3 coordinated the following passes.

| Pass | Scope |
| --- | --- |
| Application 1.0.4 and code 1.19.2 | Service lifecycle, late replies, offline recovery, partial snapshots, rendering cost and regression tests |
| Command 1.0.3 | Terminal navigation, cancellation, review handoff and controls from 40×18 through 132×32 |
| UI 1.1.2 and design 1.4.3 | Focus, scrolling, contrast, status text, selected coin and layout down to 320 CSS pixels |
| Query 1.2.3 | Pending paper actions, SQLite query plans and a synthetic completed history |
| Strategy 2.0.1 | Closed bars, gaps, time alignment and consistency of the existing entry rules |
| Security 1.0.0 | Local defensive checks of explicit confirmation, paper isolation, account checks, Stop priority and the disarmed default |

Historical ranking rules, collateral limits, leverage, consent and signal
requirements are unchanged. No strategy was retuned. The browser tests
use a simulated venue for trading. They cannot establish wallet approval,
real fills, profitability or how a screen reader or a participant would
experience every workflow. The review makes no exhaustive certification.
