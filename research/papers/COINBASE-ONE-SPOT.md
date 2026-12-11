# Coinbase One, spot only, $1,000: does zero commission pay?

Version: 1.0.0
Delta: new paper.
Date: 2026-11-29

## Question

The owner, 2026-11-29: "if I used Coinbase One's no trading fee, but didn't have access to margin since I don't
have $10 million dollars in liquid assets, would trading there be profitable? How long would it take to pay back
the Coinbase One's fees assuming I started with $1000?"

## Answer

No. Coinbase One removes the trading fee on simple trades, but not the spread. Independent reviews put that
spread at about 0.50% each way, so a round trip costs about 1%. The best short-term edge this repository has
measured is under 1 basis point (bp) gross, about a hundredth of that cost. With $1,000, every plan loses money
before the subscription is charged, so the subscription is never paid back.

## What Coinbase One covers

| Plan | Price | Fee-free simple trades |
| --- | --- | --- |
| Basic | $4.99 a month, or $49.99 a year | up to $500 a month |
| Preferred | $29.99 a month | up to $10,000 a month |
| Premium | $299.99 a month | unlimited |

The waiver covers simple crypto trades only. It does not cover Coinbase Advanced, the 1% fee on simple limit
orders, or derivatives, and a spread still applies. Preferred adds a 25% rebate on Advanced spot fees, up to $100
a month. Coinbase does not publish the size of the spread. Third-party reviews in 2026 report about 0.50%, rising
to about 2% when the market is volatile.

Automated trading uses the Advanced API, which the waiver excludes. On the owner's account, Advanced spot is the
Intro tier: 0.50% maker and 0.90% taker.

## Margin and futures without $10 million

Spot margin in the US is open only to "eligible contract participants". For an individual, that generally means
$10 million in investable assets. US perpetual-style futures through Coinbase Financial Markets do not need that.
The owner's futures tier is 0.095% maker and 0.10% taker, with exchange and NFA fees on top. Coinbase One does not
cover futures.

## What the research says about edge

- Hourly shape routing made money at zero commission and 2 bp of execution cost per side. At 25 bp per side it
  lost on every coin. At 50 bp, about the Coinbase spread, it lost on all eight coins over 2026-07-20 to
  2026-11-06, from 9.66% to 62.13%; SOL lost 48.48% ([SHAPE-AWARE-SPOT.md](SHAPE-AWARE-SPOT.md)).
- SOL's average five-minute move is 8.5 bp ([COMPOUND-5M.md](../../COMPOUND-5M.md)). Calling every bar perfectly
  would still lose about 91.5 bp a trade against a 100 bp round trip. In that study no configuration showed an edge
  after costs: the 10 of 1,420 with a positive out-of-sample return were within chance of a coin flip.
- A strong one-second call averaged +0.90 bp at 30 seconds, before any cost
  ([SCALP-1S-STUDY.md](SCALP-1S-STUDY.md)).
- Big moves did not carry on 20 to 30 seconds later: −0.20 bp ([BIG-MOVE-CYCLE.md](BIG-MOVE-CYCLE.md)).

## Payback on $1,000

The fee is 0.50% of $1,000 a month on Basic, 3.0% on Preferred and 30.0% on Premium. One $1,000 round trip is
$2,000 of trading. Basic's $500 cap therefore covers a quarter of one round trip, and Preferred's $10,000 covers
five.

With the measured edge, about −99 bp net per round trip:

- Preferred, five round trips a month: 0.99^5 = 0.951. The account loses about $49, and the subscription adds
  $29.99, so about −$79 a month.
- Premium, ten round trips a day: 0.99^300 = 0.049. About $951 is lost in the first month, before the $299.99 fee.

With a generous +2 bp a trade after the spread:

- Premium, ten round trips a day: 1.0002^300 = 1.062, so about +$62 against a $299.99 fee, which is −$238 a month.
  It breaks even at 50 round trips a day, or with $5,000 of capital.
- Preferred, five round trips a month: +$1.00 against $29.99.

To pay for Preferred within one month at its cap, each round trip has to clear 60 bp after the spread. That is
160 bp gross on every trade.

## What this does not establish

- The spread on the owner's own trades. It appears only in the order preview, and none was run.
- Whether the owner is a member.
- The fee a non-member pays on a simple trade.
- Whether simple trades can be automated at all.

The edge figures come from oracle and exchange data in this repository, not from fills on Coinbase simple trades.

## Sources

- https://help.coinbase.com/en/coinbase/other-topics/coinbase-one/account
- https://help.coinbase.com/en/coinbase/trading-and-funding/pricing-and-fees/fees
- https://help.coinbase.com/en/coinbase/margin/spot-margin-get-started
- https://www.coinbase.com/blog/perpetual-futures-have-arrived-in-the-us
- https://coincub.com/blog/crypto-exchange-spreads-vs-trading-fees-how-to-calculate-the-real-cost-of-a-crypto-trade/
- https://www.bleap.finance/blog/how-to-buy-crypto-with-no-fees
- The owner's fee tiers: read from their Coinbase account through the Coinbase MCP (`coinbase_fees`), 2026-11-29.
