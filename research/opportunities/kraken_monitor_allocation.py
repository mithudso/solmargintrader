"""Plain-language guides to the forward walk's turnover rules.

The model and the last saved portfolio are displayed separately. These rules
describe targets, not guaranteed fills. No simulator or market data is loaded.
"""

from typing import NamedTuple


class _Guide(NamedTuple):
    title: str
    summary: str
    selection: str
    entry: str
    exit: str


_TIE = "Ties favor BTC, then ETH, then SOL."
_MONTH = "Start at most once per UTC calendar month, after any prior schedule ends."
_FLUSH = (
    "Require 24-hour losses of at least 4% for BTC, 6% for the median coin "
    "and 8% for the worst coin."
)
_WORST = f"Select the lowest 24-hour return among BTC, ETH and SOL. {_TIE}"


def _fast(chase: bool, small: bool) -> _Guide:
    direction = "highest" if chase else "lowest"
    sign = "negative" if chase else "positive"
    title = "Daily leader" if chase else "Daily laggard"
    hypothesis = "continues to lead" if chase else "rebounds"
    size = "2%" if small else "10%"
    return _Guide(
        title + (" with smaller trades" if small else " trade"),
        f"Test whether the coin with the {direction} daily return {hypothesis} over four hours.",
        f"Rank BTC, ETH and SOL by 24-hour return and take the {direction}, "
        f"even if all returns are {sign}. {_TIE}",
        f"At 00, 08 and 16 UTC, target {size} of account value in the chosen coin.",
        "Target cash at the next four-hour decision.",
    )


def _breadth(band: bool) -> _Guide:
    threshold = "6% of account value" if band else "$10"
    return _Guide(
        "Trend mix with wider bands" if band else "Trend mix with frequent rebalancing",
        "Test whether skipping small adjustments saves trading costs."
        if band
        else "Test a mix that scales exposure with BTC strength and individual coin trends.",
        "Check BTC, ETH and SOL separately. Each coin above its own 20-day mean close "
        "gets one third of the budget. Keep unused thirds in cash.",
        "As BTC moves from 5% below to 5% above its 60-day mean close, "
        "raise the budget linearly from 0% to 95% of account value, capped at both ends.",
        f"Every four hours, trade each coin's gap from target if it reaches {threshold}. "
        "Always attempt a full sale on a zero target.",
    )


_GUIDES = {
    "btc": _Guide(
        "Buy and hold BTC",
        "Target 98% in BTC once, then let the position drift.",
        "Select BTC regardless of price or trend. Exclude ETH and SOL.",
        "Target 98% in BTC at the first decision and leave 2% for cash and costs.",
        "Keep the coins as prices change. No scheduled rebalance or sale.",
    ),
    "basket": _Guide(
        "Equal-dollar basket",
        "Split 98% equally across BTC, ETH and SOL at launch, then hold.",
        "Include BTC, ETH and SOL equally by dollar value, regardless of momentum.",
        "At the first decision, split 98% of the account equally across all three "
        "coins, about 32.67% each. Leave 2% for cash and costs.",
        "Hold the original quantities. The weights can drift with prices. "
        "There is no scheduled sale or rebalancing.",
    ),
    "trend": _Guide(
        "Bitcoin trend benchmark",
        "Target 95% in BTC above its 60-day average and cash otherwise.",
        "Only BTC qualifies. Compare its signal close with its 60-day mean close.",
        "Target 95% in BTC when strictly above the mean.",
        "Target cash when BTC is at or below the mean.",
    ),
    "chase": _fast(chase=True, small=False),
    "fade": _fast(chase=False, small=False),
    "small_chase": _fast(chase=True, small=True),
    "small_fade": _fast(chase=False, small=True),
    "recoil": _Guide(
        "Short dip rebound",
        "Look for a quick reversal during a rising Bitcoin market.",
        f"Pick the worst four-hour return among BTC, ETH and SOL. {_TIE}",
        "Target 50% in that coin if it fell at least 2% and BTC is above "
        "its close 20 days earlier.",
        "Target cash eight hours after the signal. Wait until a later decision to reenter.",
    ),
    "shelter": _Guide(
        "Strength during Bitcoin losses",
        "Test whether a coin rising through a BTC selloff holds its gains.",
        "Pick the strongest 24-hour gainer between ETH and SOL. Favor ETH on a tie.",
        "If BTC lost at least 3% in 24 hours and the leader gained, target 60% in the leader.",
        "Target cash after three days. Wait until a later decision to reenter.",
    ),
    "release": _Guide(
        "Breakout after quieter trading",
        "Test a breakout after volatility contracts in a broadly rising market.",
        "Among BTC, ETH and SOL, require a close above the prior 20-day closing high "
        "and lower volatility over the prior 7 days than the prior 30 days, measured "
        f"on four-hour returns before the breakout. Pick the largest percentage breakout. {_TIE}",
        "With no coin currently targeted, allocate 95% to the winner only if at least two coins are above "
        "their own 30-day mean closes.",
        "Keep that coin until it closes strictly below its prior 10-day closing low. "
        "Wait until a later decision to reenter.",
    ),
    "relay": _Guide(
        "Weekly momentum rotation",
        "Follow the strongest trend while avoiding switches on small leads.",
        "Of BTC, ETH and SOL above their own 60-day mean closes, choose the "
        f"highest 30-day return. {_TIE}",
        "At 00 UTC each Monday, target 95% in the leader only if BTC also qualifies.",
        "At that review, target cash if BTC fails. Otherwise switch only if the held "
        "coin fails or another eligible coin leads it by more than 8 percentage points.",
    ),
    "breadth": _breadth(band=False),
    "band": _breadth(band=True),
    "flush": _Guide(
        "Rebound after broad losses",
        "Test a single purchase of the hardest-hit coin during a selloff.",
        _WORST,
        f"{_FLUSH} Target 50% in the weakest coin. {_MONTH}",
        "Target cash three days after the signal.",
    ),
    "staircase": _Guide(
        "Staged rebound purchases",
        "Test whether phasing into and out of a selloff improves on a single purchase.",
        _WORST,
        f"{_FLUSH} Target one sixth of the account immediately, one third after "
        f"8 hours and 50% after 16 hours. {_MONTH}",
        "After 72 hours reduce the target to one third, after 80 hours to one sixth "
        "and after 88 hours to cash.",
    ),
    "repair": _Guide(
        "Recovery after a drawdown",
        "Look for a weekly laggard when all three coins start recovering.",
        f"Choose the lowest seven-day return among BTC, ETH and SOL. {_TIE}",
        "If all three gained over 24 hours but each remains at least 10% below its "
        f"own prior 14-day closing high, target 50% in the laggard. {_MONTH}",
        "Target cash five days after the signal.",
    ),
    "catch_up": _Guide(
        "Laggard after Bitcoin breakout",
        "Test whether a recovering coin catches up after a BTC breakout.",
        "Consider ETH and SOL only if up over 24 hours and at least 10% below their "
        "own prior 30-day closing high. Pick the larger percentage shortfall, favoring ETH on a tie.",
        "If BTC closes above its prior 30-day closing high and a coin qualifies, "
        f"target 50% in that coin. {_MONTH}",
        "Target cash ten days after the signal.",
    ),
}


def allocation(name: str) -> dict[str, str]:
    """Look up the rule suffix shared by the Pro and Kraken+ simulations."""
    return _GUIDES[name]._asdict()
