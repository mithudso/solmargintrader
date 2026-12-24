"""Local table views. Sort and filter observations without changing the snapshot."""

import operator
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isfinite

# The displayed fields come first, followed by fields from the detail pane.
# Narrow layouts can still use all of them through the column editor.
LABELS = {
    "markets": {
        "market": "Market",
        "price": "Mark",
        "signal": "Signal",
        "net": "Best net",
        "approved": "Approved",
        "status": "Status",
        "leader": "Best strategy",
        "tests": "Total tests",
        "venue": "Venue",
    },
    "tests": {
        "id": "Strategy",
        "net": "History",
        "trades": "Trades",
        "side": "Side",
        "active": "Signal",
        "paper_trades": "Paper trades",
        "paper_net": "Paper net",
        "open_net": "Open net",
        "entry": "Entry",
        "exit": "Exit",
    },
    "opportunities": {
        "market": "Market",
        "state": "State",
        "side": "Side",
        "id": "Strategy",
        "net": "Net USD",
        "trades": "Trades",
        "win_pct": "Win %",
        "score_pct": "Wilson",
        "entry": "Entry",
        "exit": "Exit",
        "reason": "Reason",
    },
    "events": {"at": "Time UTC", "kind": "Event", "message": "Message"},
}
NUMERIC = {
    "price",
    "net",
    "approved",
    "tests",
    "trades",
    "paper_trades",
    "paper_net",
    "open_net",
    "win_pct",
    "score_pct",
}
_COMPARE = {
    "=": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
}


def _value(row, key):
    # The service only appends realized totals after a strategy closes a trade.
    value = row.get(key, 0 if key in {"paper_trades", "paper_net"} else None)
    if key in NUMERIC or key == "at":
        return value if type(value) in (float, int) and isfinite(value) else None
    if key == "active" and type(value) is bool:
        return "yes" if value else "no"
    return value.casefold() if isinstance(value, str) and value else None


def predicate(key, term):
    """Validate once, then compare raw amounts with no display rounding."""
    if key in NUMERIC:
        match = re.fullmatch(
            r"(!=|<=|>=|=|<|>)?\s*([+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+))", term
        )
        if not match or not isfinite(number := float(match[2])):
            raise ValueError("Use a number or comparison, e.g. >=10")
        compare = _COMPARE[match[1] or "="]
        return lambda row: (
            (value := _value(row, key)) is not None and compare(value, number)
        )
    text = term.casefold()

    def matches(row):
        value = _value(row, key)
        if value is None:
            return key == "signal" and text == "none"
        if key == "at":
            try:
                value = datetime.fromtimestamp(value, UTC).strftime("%Y-%m-%d %H:%M:%S")
            except (OverflowError, OSError, ValueError):
                return False
        return text in value

    return matches


@dataclass
class TableView:
    sort: str | None = None
    descending: bool = False
    filters: dict[str, str] = field(default_factory=dict)

    @classmethod
    def default(cls, page):
        return cls({"tests": "net", "events": "at"}.get(page), page != "markets")

    def toggle(self, key):
        self.descending = (
            not self.descending if self.sort == key else key in NUMERIC or key == "at"
        )
        self.sort = key

    def arrow(self, key):
        return ("↓" if self.descending else "↑") if key == self.sort else ""

    def rows(self, source, search):
        term = search.strip().casefold()
        tests = [predicate(key, value) for key, value in self.filters.items()]
        rows = [
            row
            for row in source
            if all(test(row) for test in tests)
            and (
                not term
                or term
                in " ".join(
                    str(v) for k, v in row.items() if k not in {"details", "live"}
                ).casefold()
            )
        ]
        if self.sort is None:
            return rows
        # Sort only known values, preserving source order for all ties and
        # always keeping missing quotes and unavailable backtests at the end.
        present, missing = [], []
        for row in rows:
            value = _value(row, self.sort)
            if value is None:
                missing.append(row)
            else:
                if self.sort == "market":
                    venue, _, symbol = value.rpartition(":")
                    value = symbol, venue
                present.append((value, row))
        present.sort(key=operator.itemgetter(0), reverse=self.descending)
        return [row for _, row in present] + missing
