# First observed spot cohort

Version 1.0.0. The pilot compares two BTC-USD spot rules on common Coinbase Advanced Trade captures, with Bitstamp BTC/USD as a separately timestamped reasonableness check. The private workspace retains public provider bodies, the fee-rate projection, receive times, hashes, contracts, paired batches and journal receipts.

## Hypothesis and controls

The plain trend arm holds when the last completed Coinbase hourly close exceeds the average of the preceding 24 completed closes. The challenger holds when that same relative distance, expressed in basis points, exceeds two observed taker fees, the current full quoted spread, two one-basis-point base impact allowances, and a ten-basis-point buffer. This distance is a rule input. It is not an estimated return. The two rules return to cash whenever their respective conditions fail. The existing engine applies the same opening cash, maximum participation, spread, latency and expiry rules and derives passive hold and cash controls in both journals. Spot inventory is simulated.

The provider price tick, cash increment, size step and minimum notional come from native market metadata. The capture code checks tradability flags at each intake. It records an authenticated spot fee observation before each quote, retains the quoted taker rate as a decimal converted to basis points, and halts both arms on an observed change. The freeze is an assumption for the bounded window, backed by repeated reads. Provider metadata can omit extra-charge flags. Known additional taxes or cost-plus rules require a different model.

Coinbase book time and Bitstamp microtimestamp are retained separately. Receipt times are UTC Unix milliseconds. The Coinbase server time read bounds observed disagreement with the collector clock over one HTTP request. The reference must already have arrived when the Coinbase quote is seen. Both books must be fresh and the reference must agree within the frozen basis tolerance. Coinbase recommends sending `Cache-Control: no-cache` for fresh public REST reads. A stale or nonadvancing timestamp is rejected regardless of HTTP status. This is sampled top-of-book pricing, with simulated marketable fills subject to displayed size. It does not establish a full execution feed or fill queue.

## Verified source contracts

- Public Coinbase product, book, hourly candles and server time. https://docs.cdp.coinbase.com/coinbase-app/advanced-trade-apis/rest-api
- Authenticated Coinbase transaction summary, scoped to `SPOT`, for the account-specific taker observation. https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/rest-api/fees/get-transaction-summary
- Independent Bitstamp spot order book and microtimestamp. https://www.bitstamp.net/api/

## Run the pilot

Use Python 3.13, the locally configured Coinbase CLI, and a private workspace. In the examples, the checkout is `/path/to/checkout` and the workspace is `/path/to/private-pilot`.

```sh
cd /path/to/checkout
python -m research.spot_cohort --root /path/to/private-pilot probe --samples 6
python -m research.spot_cohort --root /path/to/private-pilot history --days 90 --end-epoch-seconds UTC_HOUR
python -m research.spot_cohort --root /path/to/private-pilot prepare --start-epoch-ms UTC_START --end-epoch-ms UTC_END
python -m research.spot_cohort --root /path/to/private-pilot run
python -m research.spot_cohort --root /path/to/private-pilot status
```

The engineering window starts and ends on UTC-hour boundaries and runs from one hour to one day. Freeze it before the start. Launch `run` during that window. The single writer samples about once per minute, then increases cadence in the final ten seconds to obtain an eligible endpoint mark. The endpoint remains unqualified if the last usable quote is over three seconds old. A scheduler can independently invoke `tick` if it also covers the close. The immutable pair batch can finish the second journal after an interruption. Receipts record both the decision and quote admission times in each journal. They flag more than 250 ms of skew, differing quote freshness, and different eligibility under either modeled delay. Exclude a flagged batch from any paired conclusion. A signal is taken only from a complete hour received within three minutes of the close. After expiry, the historical candle stays in its original evidence category. When the window is open, status verifies the receipt chain and omits returns. When it closes, verify that both arms used the same quote timeline. Drop a comparison when a recovery or clock discrepancy makes the hypothetical arrival evidence incomparable. The first pilot is an engineering check for feed, clock, coverage, and economics accounting.

## Test sequence and interpretation

1. **Archive history.** The collector validates hourly OHLCV continuity and records 60/20/20 time boundaries, source hashes and date coverage. Reserve the last 20% until the hypothesis, minimum effect, test and data rules are pinned. A historical candle test can measure the ungated rule's sensitivity to modeled costs. Quote-dependent historical confirmation needs timestamped Coinbase touch and depth, independently timed reference data, and effective fee history. Current fees and book observations cannot attest to historical schedules or fills.
2. **Verify paper intake.** Hold the initial venue, $25 simulated capital, depth participation and timing assumptions fixed. Compare the two arms with the same quote receipts and require matching event provenance. Check cash, quantity, venue increments and fee rounding independently from the ledger. Establish tolerance for journal admission differences, sample availability and quoted pricing from this engineering cohort before fitting a study. Recorded clocks measure receipt and eligibility. Order latency is a frozen model, not a realized execution measurement.
3. **Preregister the confirmatory cohort separately.** Compare paired net returns on synchronized fixed UTC boundaries. Use a one-sided paired block interval for incremental return after costs, with a meaningful effect threshold and block length chosen using development data. Set a sample size for 80% power, a maximum drawdown, depth/coverage floors, family correction and one scheduled blind read. Compare against cash, passive hold and an exposure-matched control. Preserve all trials and label low sample or missing matched marks inconclusive.
4. **Forward replicate.** Run two disjoint sealed paper cohorts after the engineering and historical evidence gates. A reactive change to a rate, rule or threshold creates a new registered challenger. No stage can promote an engineering sample to a profitability result.

A bounded Tardis sample for 2026-10-01 returned both Coinbase BTC-USD and Bitstamp BTCUSD quote rows with exchange and capture timestamps, prices and sizes. The first day of each month is available without an API key. That sample can test an importer. Continuous holdout coverage, matching Coinbase market lineage, capture-clock semantics and dated account fee evidence still need proof. https://docs.tardis.dev/downloadable-csv-files/api


Verification uses `python -m unittest research.tests.test_spot_cohort research.tests.test_strategy_validation`. The suites cover future time rejection, stale independent prices, fee drift, historical partitioning, paired recovery and hypothetical fills. The actual fee output and market capture evidence are private.
