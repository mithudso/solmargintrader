"""Plain-language descriptions of the forward walk's passive policies.

Keys are canonical rules from the registered walk, shared by its Pro and Strict
accounts. Descriptions do not import the simulator or generate any orders.
"""

_COINS = "BTC, ETH and SOL"
_SEPARATE = f"Check {_COINS} independently."
_VOLATILITY = "the population standard deviation of the last 20 four-hour returns"
_TIMED = "Sell at market once the position is more than 76 hours old."
_DIP = "When flat in that coin, bid $750 at 0.15% below the latest close."
_DAYS = frozenset(f"{d:02d}" for d in range(1, 29))


def _guide(
    title: str, summary: str, selection: str, entry: str, exit: str
) -> dict[str, str]:
    return {
        "title": title,
        "summary": summary,
        "selection": selection,
        "entry": entry,
        "exit": exit,
    }


# kraken_passive.Policy._quotes checks the fill age at decision boundaries.
_WEAKEST = {
    "urgent": (
        "Urgent exit",
        "Buy a short-term laggard and limit how long the sale can wait.",
        (
            "Offer 0.15% above the latest close. Switch to a market sale if the fill "
            "is more than 4 hours old or the close is at least 2% below entry."
        ),
    ),
    "immediate": (
        "Market round trip",
        "Test the laggard signal with market orders on both sides.",
        "Request a market sale at the next decision and repeat while still held.",
    ),
    "take_exit": (
        "Market exit",
        "Test a discounted bid followed by a prompt market sale.",
        "Request a market sale at the next decision and repeat while still held.",
    ),
    "wait": (
        "Patient exit",
        "Test whether waiting for a buyer saves enough to justify the delay.",
        "Refresh the offer 0.15% above each new close until sold. No time limit or stop.",
    ),
}


def _weakest(name: str) -> dict[str, str]:
    title, summary, exit = _WEAKEST[name]
    action = (
        "buy about $750 at market"
        if name == "immediate"
        else "bid $750 at 0.15% below the latest close"
    )
    return _guide(
        title,
        summary,
        f"Choose the lowest 24-hour return among {_COINS}. Ties favor that order.",
        f"At midnight and noon UTC, {action} only if there is no active position.",
        exit,
    )


_RETURNED = (
    "The previous close was on or below its lower band. The latest must be "
    "strictly between its lower band and mean."
)
_BANDS = {
    "fade": (
        "Band recovery",
        "Look for a rebound after a sharp drop starts to reverse.",
        _RETURNED,
    ),
    "veto": (
        "Trend-checked recovery",
        "Skip recoveries while the average price is still falling.",
        _RETURNED + " The mean must be at least as high as six bars ago.",
    ),
    "tag": (
        "Lower band touch",
        "Try buying an unusually low price before a recovery is visible.",
        "The latest close must be on or below the lower band.",
    ),
    "unconditional": (
        "Scheduled dip bid",
        "Test a twice-daily bid without a price signal.",
        "Check at midnight and noon UTC regardless of where price sits in the band.",
    ),
    "continuation": (
        "Upper band breakout",
        "Test whether an unusually strong move continues.",
        "The latest close must be on or above the upper band.",
    ),
}


def _band(name: str) -> dict[str, str]:
    title, summary, trigger = _BANDS[name]
    return _guide(
        title,
        summary,
        f"{_SEPARATE} Use 20 closes with nonzero variation. The bands sit two "
        "population standard deviations above and below their mean.",
        f"{trigger} {_DIP}",
        _TIMED
        if name == "continuation"
        else (
            "Offer at the mean frozen when the bid was placed. Sell at market "
            "if the close reaches that target or the fill is more than 76 hours old."
        ),
    )


_QUOTING = {
    "inventory": (
        "Inventory sizing",
        "Buy more when holdings are low and offer more as they grow.",
    ),
    "neutral": (
        "Fixed quote sizes",
        "Compare constant order sizes with inventory-based sizing.",
    ),
    "price_skew": (
        "Inventory price shift",
        "Move both quotes down as holdings rise to encourage sales.",
    ),
    "cycle": (
        "One trade at a time",
        "Finish selling each purchase before bidding again.",
    ),
    "momentum": ("Positive momentum", "Add inventory only in rising markets."),
    "contrarian": ("Negative momentum", "Add inventory only in falling markets."),
    "directional": (
        "Directional price shift",
        "Move both quotes with the market while retaining inventory sizing.",
    ),
}


def _quoting(name: str) -> dict[str, str]:
    title, summary = _QUOTING[name]
    selection = {
        "momentum": "Bid only on a positive 24-hour return. Sales stay enabled.",
        "contrarian": "Bid only on a negative 24-hour return. Sales stay enabled.",
        "directional": (
            "Shift both quotes up 0.30 percentage points for a positive 24-hour return "
            "or down 0.30 for a negative return. Leave them unchanged on a flat day."
        ),
        "price_skew": (
            "Shift both quotes linearly from 0.30 percentage points up when empty "
            "to neutral at $375 held and 0.30 down at $750 or more."
        ),
        "cycle": "Bid only when flat in that coin.",
    }.get(name, "Allow bids and offers together.")
    fixed = name in ("neutral", "price_skew", "cycle")
    buy = "$125" if fixed else "$250 less $1 for each $3 held"
    sell = (
        "up to $125 of holdings" if fixed else "one third of holdings, capped at $250"
    )
    suffix = " before the shift" if name in ("price_skew", "directional") else ""
    return _guide(
        title,
        summary,
        f"{_SEPARATE} {selection}",
        f"Bid {buy} at 0.60% below the close{suffix}. "
        "Limit purchases to $750 total per coin at current prices.",
        f"Offer {sell} at 0.60% above the close{suffix}. "
        "Sell the full balance if the remainder would fall below minimum size.",
    )


_GRID = {
    "fixed_grid": (
        "Fixed grid",
        "Test three permanent buy levels under the initial price.",
    ),
    "reset_grid": (
        "Resetting grid",
        "Move the ladder with price and volatility without widening it for inventory.",
    ),
    "grid": (
        "Adaptive grid",
        "Space bids farther apart as inventory builds, then sell each lot separately.",
    ),
}


def _grid(name: str) -> dict[str, str]:
    title, summary = _GRID[name]
    center = (
        "Keep the first close as the center and use a fixed 1% step."
        if name == "fixed_grid"
        else f"Start at the first close with a base step of 1.5 times {_VOLATILITY}, "
        "at least 1%. Reset both when the close moves at least three base steps from center."
    )
    spacing = (
        "Widen spacing linearly from one base step when empty to two at $750 held. "
        if name == "grid"
        else "Use the base step as spacing. "
    )
    return _guide(
        title,
        summary,
        f"{_SEPARATE} {center}",
        spacing + "Divide repeatedly by one plus spacing, starting at the center. "
        "Bid up to $250 per empty level below the close, three levels and $750 per coin.",
        "Offer each lot at the higher of one original base step above its bid "
        "and 0.15% above the latest close.",
    )


def _base(name: str) -> dict[str, str]:
    if name in _WEAKEST:
        return _weakest(name)
    if name in _BANDS:
        return _band(name)
    if name in _QUOTING:
        return _quoting(name)
    if name in _GRID:
        return _grid(name)
    if name == "hold":
        return _guide(
            "Equal-dollar hold",
            "Buy about $750 each of BTC, ETH and SOL once and keep the rest in cash.",
            f"Select all three markets, {_COINS}, with equal starting budgets.",
            "At the first decision, request about $750 per coin at market. Keep unused cash.",
            "Hold indefinitely without rebalancing or a scheduled sale.",
        )
    raise KeyError(name)


def passive(rule: str) -> dict[str, str]:
    """Describe one registered rule, including any entry gate or scheduled sale."""
    family, _, name = rule.partition(":")
    if family == "passive":
        return _base(name)
    scheduled = family == "calendar" and name in _DAYS
    unwind = family == "unwind" and name in (
        "urgent",
        "fade",
        "inventory",
        "momentum",
        "grid",
        "volatile_fade",
        "volatile_grid",
    )
    if not (scheduled or unwind or (family == "volatile" and name in ("fade", "grid"))):
        raise KeyError(rule)

    base = "grid" if scheduled else name.removeprefix("volatile_")
    guide = _base(base)
    if scheduled or family == "volatile" or name.startswith("volatile_"):
        guide["title"] = "Volatility-filtered " + guide["title"].lower()
        guide["summary"] = (
            "Test "
            + ("a grid" if base == "grid" else "band recovery")
            + " when markets swing widely."
        )
        measure = "the same volatility measure" if base == "grid" else _VOLATILITY
        guide["selection"] += (
            f" New bids require {measure} to reach 2% in at least two markets. "
            "Sales stay enabled."
        )
    if scheduled or unwind:
        day = 15 if unwind else int(name)
        if unwind:
            guide["title"] += " with pause"
            guide["selection"] += (
                " On day 15, skip the first eight UTC hours and carry the prior close "
                "through the missing bars for signals."
            )
        else:
            guide["title"] = f"Grid sale on day {day}"
            guide["summary"] = (
                "Test how the monthly sale date affects a volatility-filtered grid."
            )
        guide["exit"] += (
            f" At 8 a.m. UTC on day {day} each month, replace normal orders "
            "with market sales of all eligible holdings."
        )
    return guide
