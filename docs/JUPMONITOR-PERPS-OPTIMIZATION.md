# JupMonitor and Jupiter Perps review

Version: 1.2.0
Delta: Terminal 2.4.4, paper service 2.3.4 and extension 0.69.5 add Opportunities and Strategy activity.

## Third review

This pass followed the path from a closed market bar to a displayed
opportunity, a separately reviewed order and the next exit check.
The application, code, command, query, strategy, design and UI reviews
used local fixtures. Trading controls were checked with synthetic accounts.

| Scenario | Change and evidence |
| --- | --- |
| A profitable non-leading rule fires on another coin | Both scanners consider every strategy. Tests cover an unrelated market filter, an inactive leader, ties, missing samples and an unprofitable match. |
| A fresh signal expires between polls | Both clients check the quote and candle deadlines. Expired matches move to Stale even without a new snapshot. |
| Review another profile during a live session | Strategy activity reads the worker's bound session and displays the inspected paper profile separately. A status read leaves the trade count, storage and venue actions unchanged. |
| A review helper ignores termination | The terminal reaps the child before exit. Escape during the last status check cancels the pending request. The fixture counted zero writes after cancellation. |
| A queued paper close waits on SQLite | The service rejects an expired manual mark when it acquires the writer lock. An independently observed stop still settles. Snapshot serialization moved outside the writer transaction. |
| Update all overlaps a catalog request | The service waits for a renewed catalog and subsequent price batch. The in-flight response cannot finish the new refresh. |
| A held position loses access to funding or pool fees | Price exits use the original contract or feed. The JLP test covers a target crossing and recovery between checks. An entry still needs the full fee and risk inputs. |
| The selected strategy changes during a refresh | Chrome keeps stable review buttons when only a quote changes. A changed plan requires a new review. Stopped sessions retain their entry counts. |

The largest synthetic native reply was 821,199 bytes for 27 markets,
1,564 strategy rows and 80 events, below the 1,048,576-byte limit.
That check applies to this fixture. A larger future listing set may need
pagination. An unchanged terminal refresh dropped from eight static
label updates to zero in the rendering fixture.

The opportunity score orders positive-net matches by the lower endpoint
of a two-sided 95% Wilson interval for profitable closes, then by net.
There is no score cutoff. In-sample selection, correlated bars and repeated
tests across markets limit the inference. No funded orders, changes to the
automatic strategy selection, or claims of future predictive accuracy were
part of this review.

## Second review

The follow-up used the first release as the baseline. It focused on
what the user saw when confirming a command and on which observations
were available at a simulated fill. It used isolated paper accounts and
synthetic venue responses. No strategy parameters or live budgets changed.

| Scenario | Baseline | Follow-up |
| --- | --- | --- |
| Change the selected terms during a slow terminal read | An older read opened a review for the previous plan. | The terminal reads again after confirmation. The same test recorded three reads and zero launches. Changed paper terms produced zero writes. |
| Replace a market during review or after queuing | A queued request could follow a reused ticker to another contract. | Chrome rechecks the proposal and accepts cancellation during the read. The service pins the accepted listing and rejects a replaced contract or feed. |
| Return a partial snapshot | Missing fields could replace usable data. A malformed market key could end the terminal session. | Both clients keep the prior display and disable affected actions. Duplicate listings cannot authorize an entry. |
| Change positions during a Perps refresh | Close could act on the incoming position before it appeared. | The displayed identifier must still match. An earlier mark cannot reopen a closed position. Returning to the tab updates controls before the next network response. |
| Delay a Volty candle | The previous signal could trigger a paper exit in a new period. | Expired strategy signals clear independently of the open position's protective orders. |
| Delay a paper entry until the signal rolls over | A recent quote could outlast its signal. | The worker checks both the quote and the signal at commit. Manual entries still obtain their own fresh quote. |

### Replay checks

In the one-minute Classic fixture, a 60-second venue limit ended the
trade at a loss of $0.50. The previous replay counted a later $7.09 gain.
Replay now uses the shorter of the five-minute strategy and the venue
limit. If the limit falls inside a candle without an observable exit,
the replay omits that trade. Shorter holds remain available on paper.
The existing funded Classic worker requires a five-minute plan.

When a later candle opens beyond an exit, the known opening price
precedes both extremes. In paired long and short fixtures the old replay
charged a $10 liquidation after the position could already have closed.
If the open settles neither side, adverse moves still take priority when
the order of the extremes is unknown. These checks test the simulation
rules. They provide no estimate of future returns.

### SQLite checks

With 5,000 completed actions and a 92,628-byte market snapshot,
the signal read used one SELECT instead of two. Reusing the decoded
snapshot for a manual entry reduced JSON processed from 186,467 to
93,839 bytes. Both pending-action queries still used the partial index.
These counts describe work on synthetic inputs. Each confirmed client
command now costs an extra status read to check the current selection.

## First review

Terminal 2.4.2, paper service 2.3.2 and extension 0.69.2.

### What changed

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

### Cost of refreshing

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
