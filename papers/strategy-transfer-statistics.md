# How one transaction can make a network look busier

A single transaction can move assets to several recipients. Counting those transfers tells a different story about network activity from counting the transactions that carried them.

## Which event belongs in the numerator

Suppose ten successful transactions each make three nonzero transfers in one second. Throughput is ten transactions per second or thirty transfers per second. A provider that excludes some asset types or failed operations can report a different number from the same blocks. Average transfer value can also rise because of one very large movement even when the median transfer shrinks.

## How blocks shape the measurement

Block height marks progress along a chain. The number of blocks added over an interval describes production during that period. A long gap between blocks can move the mean interval more than the median. Comparing total bytes with the average size of transactions and blocks helps distinguish more activity from larger payloads. A useful comparison would publish the time window, confirmation policy and unit of value alongside every rate. Increased throughput alone gives no estimate of additional users, economic demand or investment return.

Further reading on TradingView includes [transfer rate](https://www.tradingview.com/support/solutions/43000778542-transfer-rate/) and [transaction rate](https://www.tradingview.com/support/solutions/43000778543-transaction-rate/).
