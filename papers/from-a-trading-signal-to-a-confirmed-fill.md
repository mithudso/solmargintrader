# What happens between a trading signal and a confirmed fill?

An alert can arrive exactly on time and still leave a portfolio unchanged. A trading system needs separate evidence for the signal, the proposed transaction and the resulting balance.

## The decision

A strategy defines when to enter, exit or resize. A signal records one such decision for a particular instrument at a particular time. An alert delivered over the internet carries that message.

For a Solana trade, the asset identity, quote currency and intended change in exposure matter. A request to reduce an existing position has different consequences from a request to take the opposite side. A duplicate alert can unintentionally repeat the change.

## The transaction

The August 4, 2026 review of Jupiter's trading interfaces distinguished a proposed swap route from the later transaction. Available liquidity, price and timing can change between the two. A requested trade can remain unresolved even after the submission service has acknowledged it.

At the time of the review, the workflow relied on checking order status or using separate blockchain monitoring to observe outcomes. Provider capabilities can change, so that historical arrangement needs verification before reuse.

## The account

A confirmed transaction, the amounts actually exchanged and the new account balances provide complementary evidence. When those disagree, the next decision should account for the unresolved position. Comparing signal time, receipt time and settlement time also helps distinguish a weak forecast from a delay that consumed the opportunity.
