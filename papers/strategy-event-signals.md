# How early was the news in a market signal?

A model that reacts to an announcement needs the time investors could first see it. A database organized by the date an event took effect can make an accurate prediction appear days earlier than it really was.

## Three clocks for the same event

Consider a token release announced on Monday, picked up by a market data service on Tuesday and completed on Friday. A calendar study might measure returns around Friday. A strategy reacting to that service could first act on Tuesday. A social activity measure might start moving on Monday. Those are different experiments even if every source labels the event with Friday’s date.

## What belongs in a fair comparison

A sentiment measure needs a record of duplicate posts, automated activity and the time each observation arrived. A prediction market adds its own settlement terms and bid prices. A central bank liquidity series may undergo revisions well after publication. A test would retain the first available value of each input, match events with similar uneventful periods and charge the cost of acting after the information arrived. No predictive performance follows from lining up today’s revised series with earlier prices.

Further reading on TradingView includes [a sentiment display](https://www.tradingview.com/script/MEKxYFt0-Bias-And-Sentiment-Strength-BASS-Indicator-by-mattzab/) and [a liquidity comparison](https://www.tradingview.com/script/udTI2IUw-Central-Bank-Liquidity-Gap-Indicator/).
