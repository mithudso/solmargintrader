"""Plain-language rules for the two frozen paper rosters, without trading imports."""

from __future__ import annotations

from .kraken_monitor_allocation import allocation
from .kraken_monitor_passive import passive

# Prior development choices in kraken_grid_factorial.FIXED. Every variant
# reuses each of these choices so changing the rule doesn't change its market.
CHOICES = {
    ("BCH", 100, 100): "original grid",
    ("BCH", 25, 81): "inventory-sizing grid",
    ("LTC", 500, 125): "weekly trend grid",
}
GRID = {
    "reference": (
        "Original grid",
        "Place three bids below an anchor price and try to sell each purchase on a rebound.",
    ),
    "trend": (
        "Weekly trend filter",
        "Allow new bids only when the latest close is above the weekly average.",
    ),
    "inventory": (
        "Inventory sizing",
        "Reduce new grid bids as previously bought lots accumulate.",
    ),
    "combined": (
        "Trend and inventory",
        "Require a close above the weekly average and reduce new bids as inventory builds.",
    ),
}

# The walk runs the full set, including comparisons that lost historically.
PRIMARY = {
    "urgent": "urgent exits",
    "fade": "buying dips",
    "inventory": "inventory management",
    "momentum": "trading with momentum",
    "grid": "grid spacing",
}
COMPARISONS = {
    "immediate": "urgent",
    "take_exit": "urgent",
    "wait": "urgent",
    "tag": "fade",
    "veto": "fade",
    "unconditional": "fade",
    "continuation": "fade",
    "neutral": "inventory",
    "price_skew": "inventory",
    "cycle": "inventory",
    "contrarian": "momentum",
    "directional": "momentum",
    "fixed_grid": "grid",
    "reset_grid": "grid",
}
APP_PAIRS = {"small_chase", "small_fade", "flush", "staircase", "repair", "catch_up"}


def _cash(study: str) -> dict[str, str]:
    return {
        "title": "Cash benchmark",
        "summary": "Leave the entire $2,500 in dollars to measure the value of staying out of the market.",
        "selection": "No coins qualify. This account holds USD only.",
        "entry": "Never buy or place orders.",
        "exit": "No holdings to sell. Cash earns no interest.",
        "cadence": "The balance stays fixed for the entire study.",
        "execution": "No fills, trading fees or volume credit.",
        "test": (
            "Each grid must finish above this balance after the inventory discount."
            if study == "grid"
            else "Compare the trading accounts with the same starting cash left untouched."
        ),
    }


def _grid(r: dict) -> dict[str, str]:
    coin, model = r["coin"], r["model"]
    if coin not in {"BCH", "LTC"}:
        raise KeyError(coin)
    trade = {
        "base": "Base needs a move more than 0.05% through the limit. Orders share 1% of hourly volume.",
        "stress": "Stress needs a move more than 0.20% through the limit. Orders share 0.1% of hourly volume. Each fill is capped at half the original order size, rounded up.",
    }[model]
    common = {
        "cadence": "Refresh post-only limits each hour using the previous close. Reject orders that would trade immediately at the open.",
        "execution": trade + " Each fill pays a maker fee.",
    }
    if r["rule"] == "hold":
        return dict(
            title=f"{coin} buy and hold",
            summary=f"Buy {coin} passively and hold it as a benchmark for the grids.",
            selection=f"Only {coin}/USD, matched to grids on the same coin and fill model.",
            entry="Keep $250 in reserve. Bid 0.15% below the last close with the remaining $2,250, including fees. Retry the unspent balance until it is too small to trade.",
            exit="Never sell. Value the remaining coins at the last close.",
            test="A grid must outperform this account after discounting the open inventory of both accounts by 1%.",
            **common,
        )
    if r["rule"] != "grid":
        raise KeyError(r["rule"])
    family = r["family"]
    title, summary = GRID[family]
    origin = CHOICES[coin, r["gap"], r["target"]]
    gap = f"{r['gap'] / 100:g}%"
    target = f"{r['target'] / 100:g}%"
    selection = f"Only {coin}/USD. All four rules use the {gap} spacing and {target} markup chosen for the {origin} in the development test."
    if family in ("trend", "combined"):
        selection += " New bids require the last close to exceed the mean of 168 consecutive hourly closes, including that close. A gap restarts the count."
    entry = f"Reserve $250 and start with $750 per level including fees. Anchor at the first available prior close. Divide by {1 + r['gap'] / 10000:g} at each of three steps. Bid only at empty levels below the last close."
    if family in ("inventory", "combined"):
        entry += " Use ⅔ of each bid budget with one level occupied and ⅓ with two. Count partial lots as occupied before the hour starts."
    benchmark = {
        "reference": "",
        "combined": " Also beat the original and each single change on marked return without higher drawdown.",
        "trend": " Also beat the original on marked return without higher drawdown.",
        "inventory": " Also beat the original on marked return without higher drawdown.",
    }[family]
    return dict(
        title=f"{coin} · {title}",
        summary=summary,
        selection=selection,
        entry=entry,
        exit=f"From the next hour, ask for the higher of {target} above entry or 0.15% above the last close. Recenter only when flat and more than three grid steps from the anchor.",
        test="After 90 complete days, both fill models must beat cash and hold after a 1% inventory discount, with at most 25% drawdown, at least 30 cycles and at least two fills per day on average."
        + benchmark,
        **common,
    )


def _purpose(family: str, name: str) -> str:
    if family == "turnover":
        if name in ("btc", "basket", "trend"):
            return "A benchmark for whether active switching adds value after fees."
        if name in APP_PAIRS:
            return "The same signal runs on Pro and simulated Kraken+ to compare costs and execution."
        return "One of eight active allocation rules tracked against cash, holding BTC, an equal-dollar basket and a BTC trend rule."
    if family == "calendar":
        return "Compare the same volatile grid across 28 possible monthly sale dates to test sensitivity to timing."
    if family == "unwind":
        return "Test the effect of a scheduled trading pause and an attempted inventory sale on the 15th."
    if family == "volatile":
        return "Compare with the same rule without the volatility filter to see whether skipping quiet markets helps."
    if name == "hold":
        return "A benchmark for the value of trading actively instead of holding equal starting allocations."
    if name in PRIMARY:
        return f"One of five main passive designs. Compare its results with the other tests of {PRIMARY[name]}."
    return f"A comparison for the {COMPARISONS[name]} rule. It tests how much the result depends on the approach to {PRIMARY[COMPARISONS[name]]}."


def _walk(r: dict) -> dict[str, str]:
    family, _, name = r["rule"].partition(":")
    profile = r["profile"]
    instant = family == "turnover"
    if profile == "app" and (not instant or name not in APP_PAIRS):
        raise KeyError(r["rule"])
    if profile not in ("app", "pro", "strict"):
        raise KeyError(profile)
    details = allocation(name) if instant else passive(r["rule"])
    purpose = _purpose(family, name)
    clock = "Check at launch, then every four hours UTC. Skip missed decisions."
    if instant and name in ("btc", "basket"):
        clock = "Set the allocation once at launch. If a trade is incomplete, retry at the next four-hour decision."
    elif instant:
        clock += " Signals skip the newest completed four-hour candle."
        if name not in {"breadth", "band"}:
            clock += (
                " Trade when target weights change or retry an incomplete allocation."
            )
    elif name == "hold":
        clock = "Buy only at the first decision. There is no later entry if an order goes unfilled."
    elif name == "immediate":
        clock += " Use the latest completed four-hour candle."
    else:
        clock += " Use completed candles. Resting quotes expire at the next decision boundary."
    if profile == "app":
        execution = (
            "Kraken+ simulation with 0.50% extra spread and a $10,000 monthly allowance resetting on the first UTC day. "
            "Above the allowance, charge 1% of excess volume or prorate $2 on trades below $200. No Pro tier credit."
        )
    else:
        if instant or name in {"hold", "immediate"}:
            execution = "Immediate orders use visible depth plus 0.05% slippage per side and Pro taker fees."
        else:
            if profile == "strict":
                purpose += " This copy tests tougher fill assumptions."
                execution = "Strict limits need a trade more than 0.20% through the price. At most half the order fills."
            else:
                execution = "At the limit, trades must clear the visible queue first. Beyond visible depth, price must trade through the limit."
            slip = "0.20%" if family in ("calendar", "unwind") else "0.05%"
            execution += f" Reject crossing quotes. Pro fees apply. Any market orders use visible depth plus {slip} slippage per side."
    execution += " Orders need funding and must meet minimum sizes."
    if instant:
        execution += " Partial fills can leave holdings different from the target."
    return {**details, "cadence": clock, "execution": execution, "test": purpose}


def describe(study: str, row: dict) -> dict[str, str]:
    """Use the registered rule including comparison mode, never a display-name guess."""
    if study not in ("walk", "grid"):
        raise KeyError(study)
    if row["rule"] == "cash":
        return _cash(study)
    return _grid(row) if study == "grid" else _walk(row)
