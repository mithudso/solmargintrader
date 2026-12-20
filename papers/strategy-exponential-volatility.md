# How quickly should a SOL position shrink after a shock?

Giving the latest price move more weight helped a little in one SOL period and hurt a little in the other. The bigger question was whether the trend itself made money.

## Yesterday’s surprise changes today’s size

The strategy holds SOL only above its 100-day average. It estimates volatility by giving the prior variance estimate 94% of the weight and the latest squared return 6%. A large move raises estimated risk immediately. Its influence then fades a little each day. The model divides a 60% annual volatility target by the forecast, with exposure capped at the account balance. The weights stay fixed throughout the test.

## A simpler benchmark for the forecast

Using the last 20 days of returns with equal weight instead produced −21.83% and +13.18%. Both approaches lost in the first window and gained in the second. The exponentially weighted version also took 144 fills in the first window against 121 for its simpler counterpart. Comparing these forecasts fairly would require realized portfolio risk and trading costs alongside returns. No fitted GARCH model was evaluated here.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −18.79% | 34.08% | 144 | −18.07% | −23.73% |
| Dec 29, 2025 – Nov 26, 2026 | +12.49% | 21.70% | 49 | +16.19% | +16.19% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
