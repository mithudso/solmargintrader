"""Experimental entry caps for the intraday Sniper paper control."""

from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Coinbase USD spot, 2023-01-01 through 2026-12-18. Mean absolute hourly
# returns in percent, scaled by 10,000. Reference excludes the 10 AM peak.
# Each row is (reference, 9 AM, 10 AM, 11 AM), weekdays in New York.
MOVES = {
    "SOL": (6261, 8475, 10022, 8354),
    "ETH": (4319, 6494, 7798, 6054),
    "BTC": (3391, 5518, 6594, 4873),
}
_MONTH_NOTES = {
    ("SOL", 6): "June weak",
    ("SOL", 7): "July strong",
    ("SOL", 9): "September strong",
    ("BTC", 2): "February strong",
    ("BTC", 10): "October strong",
    ("ETH", 6): "June weak",
}


def calendar_risk(asset: str, as_of: int) -> tuple[Decimal, dict[str, object]]:
    """Use the completed bar's decision timestamp in Unix seconds."""
    reference, *morning = MOVES[asset]
    utc = datetime.fromtimestamp(as_of, UTC)
    try:
        local = utc.astimezone(ZoneInfo("America/New_York"))
    except ZoneInfoNotFoundError:
        # Missing local time must never grant entry or prevent an exit.
        return Decimal(0), {"session": "New York clock unavailable"}

    day, hour = local.weekday(), local.hour
    stake, session = Decimal(1), "Regular"
    if day == 5:
        stake, session = Decimal(0), "Saturday entry pause"
    elif day < 5 and 9 <= hour < 12:
        stake = min(stake, Decimal(reference) / morning[hour - 9])
        session = "Weekday morning"

    # These signs failed robustness checks. They never affect exposure.
    notes = []
    if day in (2, 3):
        notes.append("Wednesday stronger" if day == 2 else "Thursday weaker")
    if asset == "SOL" and day < 5 and hour == 11:
        notes.append("SOL weekday 11 AM weaker")
    if local.day == 13:
        notes.append("13th stronger")
    month = _MONTH_NOTES.get((asset, utc.month))
    if month:
        notes.append(month + " (UTC)")
    return stake, {
        "at_et": local.isoformat(),
        "month_utc": utc.month,
        "session": session,
        "research_only": notes,
    }
