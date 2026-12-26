"""Paper monitor client. The daemon owns paper trades and Chrome owns live consent."""

import asyncio
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime
from math import isfinite
from subprocess import CalledProcessError
from time import time
from typing import ClassVar
from urllib.parse import urlencode
from uuid import uuid4

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Grid, Horizontal, Vertical, VerticalScroll
from textual.coordinate import Coordinate
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Static, Tooltip
from textual.worker import WorkerCancelled

from .columns import LABELS, NUMERIC, TableView, column_help, predicate
from .market import MAX_AGE

UI_VERSION = "2.6.2"
_CLASSIC_LIVE_HOLD_S = 300
_CLASSIC_HOLD_NOTE = "Paper only · Classic live requires a 300s hold"
_AMBIGUOUS = {"GUM:BTC", "GUM:ETH", "GUM:SOL"}
_ROUTE_NOTE = "Jupiter routes this ticker to JLP. Cannot launch this GUM contract."

_REVIEW_TAB = """on run argv
    set reviewURL to item 1 of argv
    tell application "Google Chrome Beta"
        if (count of windows) is 0 then make new window
        tell front window
            make new tab at end of tabs with properties {URL:reviewURL}
            set active tab index to count of tabs
        end tell
        activate
    end tell
end run"""


async def open_review(market, strategy=None, plan_id=None, *, bar=None, side=None):
    """Open a review only. Chrome resolves the selection and owns live consent."""
    extension = os.environ.get("JUPMONITOR_EXTENSION_ID", "")
    if not re.fullmatch("[a-p]{32}", extension):
        raise ValueError("Missing or invalid JUPMONITOR_EXTENSION_ID")
    if strategy is None and plan_id is None and bar is None and side is None:
        if not re.fullmatch(r"(JLP|GUM|1000x):[A-Z][A-Z0-9]{0,11}", market):
            raise ValueError("Invalid market")
        venue, coin = market.split(":")
        fragment = "trade?" + urlencode({"coin": coin, "venue": venue})
    else:
        if not strategy or not plan_id:
            raise ValueError("Incomplete strategy")
        fields = {"market": market, "strategy": strategy, "planId": plan_id}
        if bar is not None or side is not None:
            if type(bar) is not int or bar <= 0 or side not in ("long", "short"):
                raise ValueError("Invalid opportunity")
            fields.update(opportunity="1", bar=str(bar), side=side)
        fragment = urlencode(fields)
    url = f"chrome-extension://{extension}/src/ui/paper-monitor.html#{fragment}"
    # Pass the URL as one argument, never as part of the AppleScript source.
    proc = await asyncio.create_subprocess_exec(
        "/usr/bin/osascript",
        "-e",
        _REVIEW_TAB,
        url,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=8)
        if proc.returncode:
            raise CalledProcessError(proc.returncode, "osascript", stderr=stderr)
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=1)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()


def _stamp(value, day=False):
    if not isinstance(value, (int, float)) or not value:
        return "—"
    try:
        return datetime.fromtimestamp(value, UTC).strftime(
            "%m-%d %H:%M" if day else "%H:%M:%S"
        )
    except (OverflowError, OSError, ValueError):
        return "—"


def _price(value):
    if not isinstance(value, (int, float)) or not isfinite(value):
        return "—"
    return f"${value:,.2f}" if value >= 1000 else f"${value:.7g}"


def _net(value):
    if not isinstance(value, (int, float)) or not isfinite(value):
        return Text("—")
    color = "#6ee7bc" if value > 0 else "#ff998d" if value < 0 else ""
    return Text(f"${value:+,.2f}", style=color)


def _stale_signal(plan, at, now):
    """A positive observation expires at the quote or candle deadline."""
    if type(at) is not int or at <= 0 or not 0 <= now - at < MAX_AGE:
        return "Waiting for a fresh monitor quote"
    bar, interval = plan.get("bar"), plan.get("interval")
    if (
        type(bar) is not int
        or bar <= 0
        or type(interval) is not int
        or interval not in (60, 3600, 86400)
        or bar % interval
        or not bar + interval <= at <= now < bar + 2 * interval
    ):
        return "Waiting for the latest closed candle"
    return None


def _entry_status(plan, at, now):
    """Explain the service observation without deciding whether to trade."""
    if reason := _stale_signal(plan, at, now):
        return reason
    if plan.get("eligible") is True and not plan.get("entryWait"):
        return "Signal eligible · Chrome still checks Jupiter"
    reason = plan.get("entryWait")
    if reason == "basis":
        close, limit = plan.get("entryClose"), plan.get("maxBasis")
        if (
            type(close) in (float, int)
            and isfinite(close)
            and close > 0
            and type(limit) in (float, int)
            and 0 < limit < 1
        ):
            return f"Waiting for mark ≈ ${close * (1 - limit):.7g} to ${close * (1 + limit):.7g}"
        return "Waiting for mark in entry range"
    return {
        "market": "Waiting for a tradable market",
        "bar": "Waiting for the latest closed candle",
        "terms": "Waiting for updated venue terms",
        "breakout": "Waiting for price to cross the breakout level again",
    }.get(str(reason), "Waiting for a strategy signal")


def _opportunity_state(market, row, online, now):
    if not online:
        return "Stale", "Monitor offline"
    plan = row.get("live")
    if (
        not isinstance(plan, dict)
        or plan.get("side") != row.get("side")
        or row.get("side") not in ("long", "short")
    ):
        return "Stale", "Waiting for a matching plan"
    if stale := _stale_signal(plan, market.get("at"), now):
        return "Stale", stale
    price = market.get("price")
    if type(price) not in (int, float) or not 0 < price < float("inf"):
        return "Stale", "Waiting for a fresh monitor quote"
    if plan.get("entryWait") == "bar":
        return "Stale", "Waiting for the latest closed candle"
    if not market["tradable"]:
        return "Waiting", "Waiting for a tradable market"
    if plan.get("eligible") is not True or plan.get("entryWait"):
        return "Waiting", _entry_status(plan, market["at"], now)
    return "Ready", "Current entry conditions match"


def _opportunities(markets, online, now):
    """Rank active patterns from the whole catalog. Do not use the Auto leader."""
    rows = []
    for market in markets:
        for result in market["details"]:
            trades, net = result["trades"], result.get("net")
            if (
                result.get("active") is not True
                or trades <= 0
                or type(net) not in (int, float)
                or not 0 < net < float("inf")
            ):
                continue
            state, reason = _opportunity_state(market, result, online, now)
            wins, score = result.get("wins"), result.get("score")
            win_pct = (
                wins * 100 / trades
                if type(wins) is int and 0 <= wins <= trades
                else None
            )
            score_pct = (
                100 * score if type(score) in (int, float) and 0 <= score <= 1 else None
            )
            side = result.get("side")
            rows.append(
                dict(
                    result,
                    market=market["market"],
                    at=market.get("at"),
                    state=state,
                    reason=reason,
                    side=side if side in ("long", "short") else "—",
                    win_pct=win_pct,
                    score_pct=score_pct,
                )
            )
    # Preserve a measured zero above missing evidence. Rank only, no score cutoff.
    order = {"Ready": 0, "Waiting": 1, "Stale": 2}
    return sorted(
        rows,
        key=lambda r: (
            order[r["state"]],
            r["score_pct"] is None,
            -(r["score_pct"] or 0),
            -r["net"],
            r["market"],
            r["id"],
        ),
    )


def _percent(value):
    return "—" if value is None else f"{value:.1f}%"


def _classic_paper_only(market, plan):
    """The Chrome Classic guard only implements a five-minute exit."""
    if not market["market"].startswith("1000x:"):
        return False
    terms = market.get("terms")
    limit = terms.get("max_hold_s") if isinstance(terms, dict) else None
    return plan.get("hold") != _CLASSIC_LIVE_HOLD_S or (
        limit is not None and (type(limit) is not int or limit < _CLASSIC_LIVE_HOLD_S)
    )


def _validate_snapshot(data):
    """Reject partial refreshes before replacing the last usable table."""
    if (
        not isinstance(data, dict)
        or data.get("mode") != "paper"
        or not isinstance(data.get("markets"), list)
    ):
        raise ValueError("Invalid paper monitor response")
    fields = {"position", "trades", "net_usd", "drawdown_usd"}
    flags = ("auto", "online", "pending", "refreshing")
    if not fields.issubset(data) or any(
        type(data.get(key)) is not bool for key in flags
    ):
        raise ValueError("Incomplete paper monitor response")
    position = data["position"]
    if position is not None and (
        not isinstance(position, dict)
        or position.get("side") not in ("long", "short")
        or not isinstance(position.get("market"), str)
        or type(position.get("opened")) is not int
        or not {
            "strategy",
            "entry",
            "leverage",
            "collateral_usd",
            "size_usd",
            "exit",
        }.issubset(position)
    ):
        raise ValueError("Incomplete paper position")
    events = data.get("events", [])
    if not isinstance(events, list) or any(
        not isinstance(event, dict)
        or type(event.get("at")) is not int
        or not isinstance(event.get("kind"), str)
        or not isinstance(event.get("message"), str)
        for event in events
    ):
        raise ValueError("Incomplete paper log")
    for market in data["markets"]:
        if (
            not isinstance(market, dict)
            or not isinstance(market.get("market"), str)
            or not market["market"].strip()
            or not isinstance(market.get("status"), str)
            or type(market.get("leverage")) not in (int, float)
            or not 0 < market["leverage"] < float("inf")
            or type(market.get("tradable")) is not bool
            or type(market.get("approved")) is not int
            or type(market.get("tests")) is not int
            or not isinstance(market.get("details"), list)
            or any(
                not isinstance(row, dict)
                or not isinstance(row.get("id"), str)
                or type(row.get("trades")) is not int
                for row in market["details"]
            )
        ):
            raise ValueError("Incomplete paper market or strategy results")


def _paper_result(previous, data):
    # The shared log carries no request ID. Never attribute an older result
    # to a completed action, even when the timestamps share one second.
    event = next((e for e in data.get("events", []) if e["kind"] == "result"), None)
    since = previous.get("now")
    if (
        event
        and type(since) is int
        and event["at"] >= since
        and event not in previous.get("events", [])
    ):
        return f"Latest paper result · {event['message']}"
    return "Paper request processed · G Log for details"


def _set_text(label: Static, text: str):
    # Static.update requests a full layout even for unchanged text.
    if label.content != text:
        label.update(text)


class Confirm(ModalScreen[bool]):
    """An explicit second step. Never default to a write on Enter."""

    BINDINGS: ClassVar = [("escape,n", "cancel", "Cancel"), ("y", "accept", "Confirm")]
    AUTO_FOCUS = "#cancel"
    CSS = """
    Confirm { align: center middle; background: #030a12 74%; }
    #confirm-box { width: 60; max-width: 96%; height: auto; padding: 0 1;
                   background: #16273c; border: round #75d7d4; }
    #confirm-title { text-style: bold; color: #7ae8d0; }
    #confirm-copy { height: auto; max-height: 60vh; scrollbar-size: 1 1; }
    #confirm-box Horizontal { height: 1; align-horizontal: right; margin-top: 1; }
    #confirm-box Button { margin-left: 1; min-width: 12; }
    """

    def __init__(self, description, *, review=False):
        super().__init__()
        self.description = description
        self.review = review

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-box"):
            yield Static(
                "Start live trade · Review in Chrome"
                if self.review
                else "Confirm paper action",
                id="confirm-title",
            )
            with VerticalScroll(id="confirm-copy"):
                yield Static(self.description, markup=False)
            with Horizontal():
                yield Button("N  Cancel", id="cancel", compact=True)
                yield Button(
                    "Y  Open Chrome" if self.review else "Y  Confirm",
                    variant="primary",
                    id="accept",
                    compact=True,
                )

    def action_accept(self):
        self.dismiss(True)

    def action_cancel(self):
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        self.dismiss(event.button.id == "accept")


_VARIANTS = {
    "original": "Original",
    "shape": "Shape",
    "volatility": "Volatility",
    "btc": "BTC lead",
    "consensus": "Consensus",
    "adaptive": "Adaptive",
    "vol_exits": "Vol. exits",
}


def _valid_variant(row):
    def amount(v):
        return type(v) in (float, int) and isfinite(v)

    return (
        isinstance(row, dict)
        and row.get("id") in _VARIANTS
        and all(isinstance(row.get(k), str) and row[k] for k in ("source", "exit"))
        and all(
            type(row.get(k)) is int and row[k] >= 0 for k in ("trades", "paper_trades")
        )
        and (
            row.get("wins") is None
            or type(row["wins"]) is int
            and 0 <= row["wins"] <= row["trades"]
        )
        and all(amount(row.get(k)) for k in ("net", "paper_net"))
        and (row.get("open_net") is None or amount(row["open_net"]))
        and all(type(row.get(k)) is bool for k in ("passes", "eligible", "selected"))
        and (not row["eligible"] or row["passes"])
        and (not row["selected"] or row["eligible"])
    )


class MonitorTable(DataTable):
    """Show help only over real header cells, including fixed and scrolled columns."""

    page: str

    def on_mouse_move(self, event: events.MouseMove) -> None:
        # Textual marks headers as row -1 and empty space to their right as column 0.
        meta = event.style.meta
        index = meta.get("column", -1)
        help_text = None
        if (
            meta.get("row") == -1
            and not meta.get("out_of_bounds")
            and 0 <= index < len(self.columns)
        ):
            help_text = column_help(self.page, self.ordered_columns[index].key.value)
        # Textual dismisses an open tooltip on the next move within the same
        # widget. Keep it visible when crossing directly to another heading.
        if (
            help_text
            and self.tooltip
            and (tip := self.screen.query_one_optional(Tooltip)) is not None
        ):
            tip.display = True
        if help_text or self.tooltip:
            self.tooltip = help_text

    def on_leave(self) -> None:
        self.tooltip = None


class PaperComparison(ModalScreen):
    """Poll one pinned strategy. Never use these observations to launch a review."""

    BINDINGS: ClassVar = [
        ("escape,c", "close", "Back"),
        ("r", "refresh_data", "Refresh"),
    ]
    AUTO_FOCUS = "#comparison"
    CSS = """
    PaperComparison { align: center middle; background: #030a12 74%; }
    #compare-box { width: 100%; max-width: 108; height: 100%; max-height: 22;
                   background: #102339; border: round #75d7d4; }
    #compare-title { color: #85eadc; text-style: bold; height: auto; max-height: 2; }
    #compare-status { color: #f2d596; height: auto; max-height: 2; }
    #comparison { height: 1fr; min-height: 3; scrollbar-size: 1 1; }
    #comparison > .datatable--header { background: #1f354b; text-style: bold; }
    #comparison > .datatable--cursor { background: #245370; color: #ffffff; }
    #compare-inspect { height: 6; scrollbar-size: 1 1; }
    #compare-box Horizontal { height: 1; align-horizontal: right; }
    #compare-box Button { padding: 0 1; min-width: 12; }
    """

    def __init__(self, market, strategy, interval):
        super().__init__()
        self.params = {"action": "variants", "market": market, "strategy": strategy}
        self.interval = interval
        self.busy = False
        self.data = {}
        self.rows = []
        self.fresh = False

    def compose(self) -> ComposeResult:
        with Vertical(id="compare-box"):
            yield Static(
                f"Paper only · {self.params['market']} · {self.params['strategy']}",
                id="compare-title",
                markup=False,
            )
            yield Static("Reading comparisons…", id="compare-status", markup=False)
            yield MonitorTable(id="comparison", cursor_type="row", fixed_columns=1)
            with VerticalScroll(id="compare-inspect"):
                yield Static("", id="compare-detail", markup=False)
            with Horizontal():
                yield Button("R Refresh", id="compare-refresh", compact=True)
                yield Button("Esc Back", id="compare-back", compact=True)

    def on_mount(self):
        self.table = self.query_one(MonitorTable)
        self.table.page = "comparison"
        for key, name, width in (
            ("variant", "Variant", 12),
            ("match", "Signal", 8),
            ("net", "History", 10),
            ("paper_net", "Realized", 10),
            ("open_net", "Open P&L", 10),
            ("trades", "Hist. n", 7),
            ("paper_trades", "Closed", 6),
        ):
            self.table.add_column(name, width=width, key=key)
        self.set_interval(2, self.action_refresh_data)
        self.action_refresh_data()

    def action_refresh_data(self):
        if self.fresh and not self._current_data():
            self._display()
        if not self.busy:
            self.busy = True
            self.run_worker(self._read(), name="paper-variants")

    async def _read(self):
        try:
            data = await asyncio.get_running_loop().run_in_executor(
                self.app._pool, self.app._request, self.params
            )
            if (
                not isinstance(data, dict)
                or data.get("market") != self.params["market"]
                or data.get("strategy") != self.params["strategy"]
                or type(data.get("at")) is not int
                or data["at"] < self.data.get("at", 1)
                or not isinstance(data.get("variants"), list)
                or len(data["variants"]) != len(_VARIANTS)
                or not all(map(_valid_variant, data["variants"]))
                or {r["id"] for r in data["variants"]} != set(_VARIANTS)
                or sum(r["selected"] for r in data["variants"]) > 1
            ):
                raise ValueError("Comparison unavailable")
            self.data = data
        except (
            ValueError,
            OSError,
            RuntimeError,
            TypeError,
            KeyError,
            ArithmeticError,
        ):
            self.data = {}
        finally:
            self.busy = False
        if self.app.screen is self:
            self._display()

    def _current_data(self):
        at, now = self.data.get("at"), time()
        quote = self.data.get("quote_at", at)
        return (
            self.data.get("online") is True
            and type(at) is int
            and type(quote) is int
            and 0 <= now - quote < MAX_AGE
            and 0 <= now - at < MAX_AGE
            and self.interval in (60, 3600, 86400)
            and at // self.interval == now // self.interval
            and self.data.get("bar", (now // self.interval - 1) * self.interval)
            == (now // self.interval - 1) * self.interval
        )

    def _entry(self, row):
        if not self.fresh:
            return "Stale"
        if row["id"] == "btc" and self.data.get("btc_missing"):
            return "No BTC"
        if row.get("passes") is not True:
            return "Filtered"
        return "Matched" if row.get("eligible") is True else "Waiting"

    def _display(self):
        self.fresh = self._current_data()
        indexed = {r["id"]: r for r in self.data.get("variants", [])}
        self.rows = [indexed[key] for key in _VARIANTS if key in indexed]
        if not self.rows:
            status = "No comparison yet · Requires a tested plan and monitor 2.6+"
        elif not self.fresh:
            status = "Stale · Waiting for a fresh paper observation"
        else:
            pick = next(
                (_VARIANTS[r["id"]] for r in self.rows if r.get("selected") is True),
                None,
            )
            choice = f"Paper pick {pick}" if pick else "No eligible profitable pick"
            status = (
                f"{_stamp(self.data['at'])} UTC · {choice} · Signal match only · USD"
            )
        if self.fresh and isinstance(self.data.get("context"), str):
            status += "\n" + self.data["context"]
        _set_text(self.query_one("#compare-status", Static), status)
        if self.table.row_count != len(self.rows):
            self.table.clear()
        for index, row in enumerate(self.rows):
            cells = [
                _VARIANTS[row["id"]],
                self._entry(row),
                _net(row["net"]),
                _net(row["paper_net"] if row["paper_trades"] else None),
                _net(row.get("open_net") if self.fresh else None),
                str(row["trades"]),
                str(row["paper_trades"]),
            ]
            if self.table.row_count <= index:
                self.table.add_row(*cells)
            else:
                for col, (old, cell) in enumerate(
                    zip(self.table.get_row_at(index), cells, strict=True)
                ):
                    if old != cell:
                        self.table.update_cell_at(Coordinate(index, col), cell)
        self._detail()

    def _detail(self):
        index = self.table.cursor_row
        text = ""
        if 0 <= index < len(self.rows):
            r = self.rows[index]
            source = ""
            if r["id"] == "adaptive":
                filters = " + ".join(
                    _VARIANTS.get(k, k) for k in r["source"].split("+")
                )
                source = f" · Uses {filters}"
            elif r["id"] == "original":
                source = " · Matched 48-bar warm-up and fresh paper history"
            elif r["id"] == "shape":
                source = " · Skip opposing patterns over 48 bars"
            elif r["id"] == "volatility":
                source = " · Last 5 returns at most 1.5× the volatility of the prior 20"
            elif r["id"] == "btc":
                source = " · Prior BTC bar agrees with direction, bypassed on BTC"
            elif r["id"] == "vol_exits":
                source = " · Scale stop and target by relative volatility (0.5–1.5×)"
            elif r["id"] == "consensus":
                source = " · Requires two of three filters"
            wins = f" · {r['wins']} wins" if r.get("wins") is not None else ""
            realized = _net(r["paper_net"] if r["paper_trades"] else None).plain
            floating = _net(r.get("open_net") if self.fresh else None).plain
            text = (
                f"{_VARIANTS[r['id']]} · {self._entry(r)}{source}\n"
                f"History {_net(r['net']).plain} · {r['trades']} trades{wins}\n"
                f"Forward {realized} · {r['paper_trades']} closed · {floating} open\n"
                f"Exit  {r['exit']}"
            )
        _set_text(self.query_one("#compare-detail", Static), text)

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted):
        event.stop()
        self.query_one("#compare-inspect").scroll_home(animate=False)
        self._detail()

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        event.stop()

    def action_close(self):
        self.dismiss()

    def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        if event.button.id == "compare-back":
            self.action_close()
        else:
            self.action_refresh_data()
            self.table.focus()


class ColumnEditor(ModalScreen):
    """Edit a copy of the view. Only Apply and Reset can change the table."""

    AUTO_FOCUS = "#column-fields Button"
    BINDINGS: ClassVar = [("escape", "dismiss", "Cancel")]
    CSS = """
    ColumnEditor { align: center middle; background: #030a12 74%; }
    #column-box { width: 66; max-width: 98%; height: auto; max-height: 98%;
                  background: #16273c; border: round #75d7d4; padding: 0 1; }
    #column-title { text-style: bold; color: #7ae8d0; }
    #column-hint { color: #c8e3f9; }
    #column-fields { height: auto; max-height: 50vh; scrollbar-size: 1 1; }
    #column-fields Horizontal { height: 1; }
    #column-fields Button { width: 21; padding: 0 1; text-align: left; }
    #column-fields Input { width: 1fr; height: 1; border: none; padding: 0 1; }
    #column-error { color: #ffac9a; height: auto; }
    #column-actions { height: 1; }
    #column-actions Button { width: 1fr; min-width: 8; padding: 0; }
    """

    def __init__(self, page, view):
        super().__init__()
        self.labels = LABELS[page]
        self.draft = replace(view)
        self.page = page

    def compose(self) -> ComposeResult:
        with Vertical(id="column-box"):
            yield Static(f"{self.page.title()} · Sort and filter", id="column-title")
            yield Static(
                "Labels sort. All filters must match.\n"
                "Tab moves · Enter applies · Esc cancels",
                id="column-hint",
            )
            with VerticalScroll(id="column-fields"):
                for key, label in self.labels.items():
                    with Horizontal():
                        yield Button(
                            self._heading(key),
                            id=f"sort-{key}",
                            compact=True,
                            tooltip=column_help(self.page, key),
                        )
                        yield Input(
                            self.draft.filters.get(key, ""),
                            placeholder=self._hint(key),
                            id=f"filter-{key}",
                            tooltip=f"Filter {label}",
                            compact=True,
                            max_length=80,
                        )
            yield Static("", id="column-error", markup=False)
            with Horizontal(id="column-actions"):
                yield Button("Apply", id="apply-view", variant="primary", compact=True)
                yield Button("Reset columns", id="reset-view", compact=True)
                yield Button("Cancel", id="cancel-view", compact=True)

    def _heading(self, key):
        return f"{self.draft.arrow(key):1} {self.labels[key]}"

    @staticmethod
    def _hint(key):
        if key in NUMERIC:
            return "Number · = != < <= > >="
        return {
            "active": "Yes or no",
            "signal": "Long, short or none",
            "at": "YYYY-MM-DD HH:MM:SS",
        }.get(key, "Contains…")

    def _apply(self):
        filters = {}
        for key, label in self.labels.items():
            widget = self.query_one(f"#filter-{key}", Input)
            value = widget.value.strip()
            if value:
                try:
                    predicate(key, value)
                except ValueError as error:
                    self.query_one("#column-error", Static).update(f"{label} · {error}")
                    widget.focus()
                    return
                filters[key] = value
        self.dismiss(replace(self.draft, filters=filters))

    def on_input_submitted(self, event: Input.Submitted):
        event.stop()
        self._apply()

    def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        key = event.button.id
        if key.startswith("sort-"):
            self.draft.toggle(key.removeprefix("sort-"))
            for field in self.labels:
                self.query_one(f"#sort-{field}", Button).label = self._heading(field)
        elif key == "apply-view":
            self._apply()
        else:
            self.dismiss("reset" if key == "reset-view" else None)


class MonitorApp(App):
    TITLE = "Jupiter paper monitor"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS: ClassVar = [
        ("m", "page('markets')", "Markets"),
        ("o", "page('opportunities')", "Opportunities"),
        ("t", "page('tests')", "Tests"),
        ("c", "compare", "Compare paper variants"),
        ("v", "ask('review')", "Start live trade"),
        ("g", "page('events')", "Log"),
        ("slash", "search", "Filter"),
        ("f", "columns", "Sort and filter"),
        ("escape", "back", "Back"),
        ("a", "ask('auto')", "Paper auto"),
        ("u", "ask('refresh')", "Update tests"),
        ("l", "ask('long')", "Long"),
        ("s", "ask('short')", "Short"),
        ("x", "ask('close')", "Close"),
        ("r", "reload", "Refresh"),
        ("q", "quit", "Quit"),
    ]
    CSS = """
    Screen { background: #0a1320; color: #e8f0fc; }
    #top { color: #85eadc; background: #152c41; text-style: bold; padding: 0 1; }
    #top.offline { color: #ffc194; }
    #summary { height: auto; scrollbar-size: 1 1; }
    #totals, #holding, #progress, #notice { padding: 0 1; }
    #holding { color: #f2d596; }
    #progress { color: #b5cce0; }
    #tabs { height: 1; margin: 1 0 0 0; }
    #tabs Button { width: auto; min-width: 8; padding: 0 1; }
    #tabs Button.current { background: #367276; text-style: bold; }
    #tabs Input { width: 1fr; height: 1; border: none; padding: 0 1; }
    #live-bar { height: 1; background: #362b20; }
    #review { width: 19; padding: 0; text-style: bold; }
    #review:disabled { opacity: 80%; }
    #live-state { width: 1fr; height: 1; padding: 0 1; color: #ffe1a9;
                  text-wrap: nowrap; text-overflow: ellipsis; }
    #view-bar { height: 1; }
    #columns { width: 12; min-width: 12; padding: 0; background: #28555e; }
    #compare { width: 12; min-width: 12; padding: 0; background: #28555e; }
    #view-state { width: 1fr; height: 1; padding: 0 1; color: #bde7ef;
                  text-wrap: nowrap; text-overflow: ellipsis; }
    #table { height: 1fr; min-height: 3; background: #0c1928; scrollbar-size: 1 1; }
    #table > .datatable--header { background: #1f354b; color: #c8e3f9; text-style: bold; }
    #table > .datatable--odd-row { background: #112134; }
    #table > .datatable--cursor { background: #245370; color: #ffffff; text-style: bold; }
    #table:focus > .datatable--cursor { background: #245370; }
    #inspect { height: 5; border-left: thick #64bebe; padding: 0 1; background: #102339;
               scrollbar-size: 1 1; }
    #inspect.scan { height: 6; }
    #notice { height: auto; max-height: 2; color: #9eead5; }
    #notice.problem { color: #ffac9a; }
    #buttons { height: 1; grid-size: 5 1; grid-columns: 2fr 2fr 1fr 1fr 1fr; }
    #buttons Button { width: 100%; min-width: 6; padding: 0; }
    #buttons Button:disabled { opacity: 60%; }
    #keys { height: 1; color: #9cb5cc; text-align: center; }
    Screen.small #tabs { margin: 0; }
    Screen.small #inspect { height: 2; }
    Screen.small #inspect.scan { height: 3; }
    Screen.narrow #tabs Button { min-width: 5; padding: 0; }
    Screen.narrow #buttons { grid-size: 6 2; grid-columns: 1fr; height: 2; }
    Screen.narrow #buttons Button { column-span: 2; }
    Screen.narrow #buttons #auto, Screen.narrow #buttons #refresh { column-span: 3; }
    """

    def __init__(self, request, *, review=open_review):
        super().__init__()
        self._request = request
        self._review = review
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="paper-ui")
        self._busy = None
        self._queued = None
        self._available = False
        self._snapshot = {}
        self._market_index = {}
        self._page = "markets"
        self._market = None
        self._market_review = None
        self._last_test = None
        self._detail_key = None
        self._search_terms = {}
        self._views = {page: TableView.default(page) for page in LABELS}
        self._rows = []
        self._columns = ()
        self._cells = []
        self._ids = []
        self._timer = None
        self._expiry = None

    def compose(self) -> ComposeResult:
        yield Static(
            f"JUPITER / PAPER {UI_VERSION}   Connecting…", id="top", markup=False
        )
        with VerticalScroll(id="summary"):
            for name in ("totals", "holding", "progress"):
                yield Static("", id=name, markup=False)
        with Horizontal(id="tabs"):
            yield Button("M Markets", id="markets", classes="current", compact=True)
            yield Button("O Opportunities", id="opportunities", compact=True)
            yield Button("T Tests", id="tests", compact=True)
            yield Button("G Log", id="events", compact=True)
            yield Input(placeholder="/ Filter", id="find", compact=True, max_length=80)
        with Horizontal(id="live-bar"):
            yield Button(
                "V Choose strategy",
                id="review",
                variant="warning",
                compact=True,
                disabled=True,
            )
            yield Static("", id="live-state", markup=False)
        with Horizontal(id="view-bar"):
            yield Button(
                "F Columns",
                id="columns",
                compact=True,
                tooltip="Hover over a heading for help. Click it to sort or use Columns to filter.",
            )
            yield Static("", id="view-state", markup=False)
            yield Button(
                "C Compare",
                id="compare",
                compact=True,
                tooltip="Compare paper variants of the highlighted strategy.",
            )
        yield MonitorTable(
            id="table", cursor_type="row", zebra_stripes=True, fixed_columns=1
        )
        with VerticalScroll(id="inspect"):
            yield Static("", id="detail", markup=False)
        yield Static("Reading paper monitor…", id="notice", markup=False)
        with Grid(id="buttons"):
            for key, label in [
                ("auto", "A Paper auto"),
                ("refresh", "U Update tests"),
                ("long", "L Long"),
                ("short", "S Short"),
                ("close", "X Close"),
            ]:
                yield Button(label, id=key, compact=True, disabled=True)
        yield Static(
            "↑↓ Select   Enter Tests   / Filter   Esc Back   R Refresh   Q Quit",
            id="keys",
        )

    def on_mount(self):
        self.table = self.query_one(MonitorTable)
        self.search = self.query_one(Input)
        self.table.focus()
        self._timer = self.set_interval(2, self.action_reload)
        self.action_reload()
        self._resize()

    def on_resize(self):
        if self._timer:
            self.call_after_refresh(self._resize)

    def _resize(self):
        small = self.size.height < 24
        self.query_one("#opportunities", Button).label = (
            "O Opportunities" if self.size.width >= 52 else "O Opps"
        )
        self.default_screen.set_class(small, "small")
        self.default_screen.set_class(self.size.width < 68, "narrow")
        # Keep at least a header and two selectable rows above every action.
        # Long holdings and refresh reports scroll within their own area.
        reserve = 15 if small else 19
        self.query_one("#summary").styles.max_height = max(
            2, self.size.height - reserve
        )
        self._draw()

    async def on_unmount(self):
        # Requests use short bounded local transactions. Wait for any already
        # running one to finish before returning control to the shell.
        if self._timer:
            self._timer.stop()
        self._timer = None
        if self._expiry:
            self._expiry.stop()
            self._expiry = None
        self._queued = None
        # Textual cancels workers but can finish shutdown while a review
        # launcher is still escalating from terminate to kill and wait.
        for worker in tuple(self.workers):
            if worker.node is self and worker.name == "review-live":
                if not worker.is_cancelled:
                    worker.cancel()
                with suppress(WorkerCancelled):
                    await worker.wait()
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)

    def _notice(self, message, error=False):
        label = self.query_one("#notice", Static)
        label.set_class(error, "problem")
        label.update(message)

    def action_reload(self):
        # App timers can still fire while Textual removes the screen's children.
        if not self.is_running or self.screen is not self.default_screen:
            return
        if self._page == "tests":
            # Quote and candle validity expire even while a read is outstanding.
            self._detail()
        if not self._busy and not self._queued:
            self._submit({"action": "status"})

    def _submit(self, params):
        self._busy = params["action"]
        if self._busy != "status":
            self._notice("Sending paper request…")
            self._controls()
        # Bind this read to one confirmation, even if Esc and a second Y
        # replace the pending request with identical settings mid-read.
        checking = self._queued
        self.run_worker(self._receive(params, checking=checking), name="paper-command")

    async def _receive(self, params, *, checking):
        writing = params["action"] != "status"
        try:
            data = await asyncio.get_running_loop().run_in_executor(
                self._pool, self._request, params
            )
            _validate_snapshot(data)
        except (ValueError, OSError, RuntimeError) as exc:
            reason = (
                str(exc) if isinstance(exc, ValueError) else "Paper monitor unavailable"
            )
            if writing:
                reason += " · Check the log before trying again."
            self._available = False
            self._queued = None
            self._notice(reason, True)
        else:
            if not data["online"]:
                self._notice("Monitor offline · actions disabled", True)
            elif not writing and self._snapshot.get("pending") and not data["pending"]:
                self._notice(_paper_result(self._snapshot, data))
            elif writing or not self._available or not self._snapshot.get("online"):
                self._notice(data.get("message") or "Paper monitor connected")
            self._available = True
            self._snapshot = data
            # Keep duplicate rows visible but never choose one by source order.
            self._market_index = {}
            for row in data["markets"]:
                key = row["market"]
                self._market_index[key] = None if key in self._market_index else row
        finally:
            self._busy = None
        self._draw()
        if self._queued:
            command, self._queued = self._queued, None
            self._send_confirmed(*command, checked=checking is command)

    async def _launch_review(self, params):
        try:
            signal = (
                {"bar": params["bar"], "side": params["side"]}
                if "bar" in params
                else {}
            )
            if "strategy" in params:
                await self._review(
                    params["market"], params["strategy"], params["planId"], **signal
                )
            else:
                await self._review(params["market"])
        except ValueError:
            message = "Check JUPMONITOR_EXTENSION_ID in the terminal launcher."
        except TimeoutError:
            message = "Review timed out · Check Chrome Beta before trying again."
        except (OSError, RuntimeError, CalledProcessError):
            message = "Could not open the review · Check Chrome Beta and macOS Automation access."
        else:
            message = ""
        finally:
            self._busy = None
        if self._timer and self.is_running:
            self._notice(
                message
                or "Review in Chrome Beta · Starting live trading requires confirmation there.",
                bool(message),
            )
            self._detail()

    def _draw(self):
        d = self._snapshot
        top = self.query_one("#top", Static)
        if d:
            online = self._available and d["online"]
            status = "ONLINE" if online else "OFFLINE"
            auto = "ON" if d.get("auto") else "OFF"
            top.set_class(not online, "offline")
            gap = " " if self.size.width < 60 else "   "
            _set_text(
                top,
                gap.join(
                    (
                        f"JUPITER / PAPER {UI_VERSION}",
                        status,
                        f"Auto {auto}",
                        f"{_stamp(d.get('updated'))} UTC",
                    )
                ),
            )
            rows = d["markets"]
            total = sum(r.get("approved") or 0 for r in rows)
            tests = sum(r.get("tests") or 0 for r in rows)
            _set_text(
                self.query_one("#totals", Static),
                f"{len(rows)} markets · {total:,}/{tests:,} approved · {d['trades']} closed · Net {_net(d['net_usd']).plain} · Drawdown {_price(d['drawdown_usd'])}",
            )
            p = d.get("position")
            _set_text(
                self.query_one("#holding", Static),
                f"{p['market']} {p['side'].upper()} {p['leverage']}× · {_price(p['entry'])} → {_price(p.get('price'))} · Net if closed {_net(p.get('net_usd')).plain}\n"
                f"{_price(p['collateral_usd'])} collateral · {_price(p['size_usd'])} size · {p['strategy']} · {p['exit']}"
                if p
                else "Flat · No paper position",
            )
            state = " · ".join(
                str(s)
                for s in (
                    d.get("error"),
                    "Trade pending" if d.get("pending") else "",
                    "Updating tests" if d.get("refreshing") else "",
                    d.get("progress"),
                )
                if s
            )
            _set_text(self.query_one("#progress", Static), state or "Tests idle")
        elif not self._busy:
            top.add_class("offline")
            top.update(f"JUPITER / PAPER {UI_VERSION}   OFFLINE   Retrying…")
        self._draw_table(follow=True)

    def _market_key(self):
        # Scans can select a different contract, even with the same ticker.
        # Leave the Markets selection and its filters untouched.
        if self._page == "opportunities":
            row = self._current()
            return row.get("market") if row else None
        return self._market

    def _market_row(self):
        return self._market_index.get(self._market_key())

    def _expire_matches(self):
        # A poll can be in flight. Age the last observation locally, with no
        # request and no change to the selected market or strategy.
        if (
            self._timer
            and self.is_running
            and self._page == "opportunities"
            and self.screen is self.default_screen
        ):
            self._draw_table()

    def _draw_table(self, *, follow=False):
        if self._expiry:
            self._expiry.stop()
            self._expiry = None
        data = self._snapshot
        width = self.size.width
        view = self._views[self._page]
        labels = LABELS[self._page]
        if self._page == "markets":
            source = data.get("markets", [])
            widths = [14, 11, 7]
            if width >= 51:
                widths.append(10)
            if width >= 64:
                widths.append(10)
            if width >= 80:
                widths.append(17 if width >= 108 else width - 65)
            if width >= 108:
                widths.append(width - 84)

            def cells(r):
                return [
                    r["market"],
                    _price(r.get("price")),
                    r.get("signal") or "—",
                    _net(r.get("net")),
                    f"{r['approved']}/{r['tests']}",
                    r["status"],
                    r.get("leader") or "—",
                ]
        elif self._page == "opportunities":
            source = _opportunities(
                data.get("markets", []), self._available and data.get("online"), time()
            )
            # Non-stale rows have already passed quote and closed-bar validation.
            expiry = min(
                (
                    min(r["at"] + MAX_AGE, r["live"]["bar"] + 2 * r["live"]["interval"])
                    for r in source
                    if r["state"] != "Stale"
                ),
                default=None,
            )
            if expiry is not None and self._timer:
                self._expiry = self.set_timer(
                    max(0.01, expiry - time()), self._expire_matches
                )
            widths = [11, 7, 5, 8]
            for size in (9, 7, 7, 7):
                if sum(widths) + 2 * len(widths) + size + 3 <= width:
                    widths.append(size)
                else:
                    break
            widths[3] += max(0, width - sum(widths) - 2 * len(widths) - 1)

            def cells(r):
                return [
                    r["market"],
                    r["state"],
                    r["side"],
                    r["id"],
                    _net(r["net"]),
                    str(r["trades"]),
                    _percent(r["win_pct"]),
                    _percent(r["score_pct"]),
                ]
        elif self._page == "tests":
            # Until the table is rebuilt, the cursor belongs to the old page.
            market = self._market_row()
            source = (market or {}).get("details", [])
            widths = (
                [max(13, width - 42), 9, 7, 5, 7]
                if width >= 52
                else [max(10, width - 29), 9, 6, 5]
            )

            def cells(r):
                return [
                    r["id"],
                    _net(r.get("net")),
                    str(r["trades"]),
                    r.get("side") or "—",
                    "Yes" if r.get("active") else "No",
                ]
        else:
            source = data.get("events", [])
            widths = [14, 11, max(20, width - 33)]

            def cells(r):
                return [_stamp(r.get("at"), True), r["kind"], r["message"]]

        headings = []
        for (key, label), size in zip(labels.items(), widths, strict=False):
            if (
                self._page == "tests"
                and key == "id"
                and size >= len(label) + len(str(self._market)) + 4
            ):
                label = f"{label} · {self._market}"
            headings.append((key, view.arrow(key) + label, size))
        rows = view.rows(source, self.search.value)
        summary = [f"{len(rows)}/{len(source)} rows"]
        if self._page == "opportunities":
            counts = Counter(r["state"] for r in source)
            counts_text = f"Ready now {counts['Ready']} · Waiting {counts['Waiting']} · Stale {counts['Stale']}"
            overview = (
                counts_text + f" · {len(data.get('markets', []))} markets tracked"
            )
            # Reserve space for the live button and the state label's padding.
            room = width - 21
            if len(counts_text) > room:
                counts_text = f"Ready {counts['Ready']}  Wait {counts['Waiting']}  Stale {counts['Stale']}"
            status = self.query_one("#live-state", Static)
            _set_text(status, overview if len(overview) <= room else counts_text)
            status.tooltip = overview
            if not view.sort:
                summary.append("By readiness, Wilson score and net")
        if view.sort:
            summary.append(f"{view.arrow(view.sort)} {labels[view.sort]}")
        summary.extend(f"{labels[k]} {value}" for k, value in view.filters.items())
        state = self.query_one("#view-state", Static)
        _set_text(state, " · ".join(summary))
        state.tooltip = Text(" · ".join(summary))
        table = self.table
        previous = self._ids[table.cursor_row] if self._current() else None
        if self._page == "events":
            ids = [(r["at"], r["kind"], r["message"]) for r in rows]
            if (
                follow
                and view.sort == "at"
                and view.descending
                and table.cursor_row == 0
            ):
                previous = None  # Follow new events only when already at the top.
        elif self._page == "opportunities":
            ids = [(r["market"], r["id"]) for r in rows]
        else:
            key = "market" if self._page == "markets" else "id"
            ids = [r[key] for r in rows]
        next_cells = [
            [
                v if isinstance(v, Text) else Text(str(v))
                for v in cells(r)[: len(headings)]
            ]
            for r in rows
        ]
        if headings != self._columns or ids != self._ids:
            if headings != self._columns:
                table.tooltip = None
                table.page = self._page
            table.clear(columns=True)
            self._columns = headings
            for key, label, size in headings:
                table.add_column(label, width=size, key=key)
            for row in next_cells:
                table.add_row(*row)
            if previous in ids:
                table.move_cursor(row=ids.index(previous), animate=False)
        else:
            for i, row in enumerate(next_cells):
                for col, val in enumerate(row):
                    if val != self._cells[i][col]:
                        table.update_cell_at(Coordinate(i, col), val)
        self._rows = rows
        self._ids = ids
        self._cells = next_cells
        self._detail()

    def _current(self):
        i = self.table.cursor_row
        return self._rows[i] if 0 <= i < len(self._rows) else None

    def _detail(self):
        row = self._current()
        if self._page == "markets":
            self._market = row["market"] if row else None
        key = (
            self._page,
            self._market,
            self._ids[self.table.cursor_row] if row else None,
        )
        if key != self._detail_key:
            self.query_one("#inspect").scroll_home(animate=False)
            self._detail_key = key
        if not row:
            if self.search.value or self._views[self._page].filters:
                text = "No matching rows · Esc clears filters"
            elif self._page == "tests" and (market := self._market_row()):
                text = f"{self._market} · No results yet · {market['status']}"
            elif self._page == "opportunities" and self._snapshot.get("markets"):
                text = "No active strategy with positive historical net after costs across tracked markets."
            else:
                text = "No data available yet"
        elif self._page == "markets":
            text = (
                f"{self._market} · {row['status']} · {row['leverage']}× · Mark {_stamp(row.get('at'))} UTC\n"
                f"Best  {row.get('leader') or '—'} · Net {_net(row.get('net')).plain} · Tested {_stamp(row.get('tested_at'), True)} UTC\n"
                f"Approved  {row['approved']}/{row['tests']} · Signal  {row.get('strategy') or '—'}"
            )
        elif self._page == "opportunities":
            plan = row.get("live") or {}
            closed = None
            if (
                isinstance(plan, dict)
                and type(plan.get("bar")) is int
                and type(plan.get("interval")) is int
            ):
                closed = plan["bar"] + plan["interval"]
            reason = self._live_block() or row["reason"]
            text = (
                f"{row['market']} · {row['id']} · {row['side'].upper()} · {row['state']} · {reason}\n"
                f"History after costs {_net(row['net']).plain} · {row['trades']} trades · Wins {_percent(row['win_pct'])}\n"
                f"Wilson 95% lower bound {_percent(row['score_pct'])} · Historical ranking only\n"
                f"Entry  {row.get('entry') or '—'}\nExit   {row.get('exit') or '—'}\n"
                f"Quote {_stamp(row['at'])} · Candle close {_stamp(closed, True)} UTC"
            )
        elif self._page == "tests":
            text = f"{self._market} · {row['id']} · History {_net(row.get('net')).plain}\nEntry  {row.get('entry') or '—'}\nExit   {row.get('exit') or '—'}"
            if isinstance(row.get("live"), dict) and not self._live_block():
                text = f"{_entry_status(row['live'], self._market_row().get('at'), time())}\n{text}"
            text += f"\nForward paper · {row.get('paper_trades', 0)} closed · {_net(row.get('paper_net', 0)).plain} realized"
            if row.get("open_net") is not None:
                text += f" · {_net(row['open_net']).plain} open"
            if account := row.get("portfolio"):
                text += f"\nShared account · {account.get('paper_trades', 0)} closed · {_net(account.get('paper_net', 0)).plain} realized"
                if account.get("open_net") is not None:
                    text += f" · {_net(account['open_net']).plain} open"
        else:
            text = f"{_stamp(row['at'], True)} UTC · {row['kind']}\n{row['message']}"
        _set_text(self.query_one("#detail", Static), text)
        self._controls()

    def on_data_table_row_highlighted(self):
        self._detail()

    def on_data_table_row_selected(self):
        if self._page == "markets":
            self.action_page("tests")

    def action_compare(self):
        if (
            self._page not in ("tests", "opportunities")
            or self.query_one("#compare", Button).disabled
        ):
            return
        row = self._current()
        plan = row.get("live")
        interval = plan.get("interval") if isinstance(plan, dict) else None
        self.table.focus()
        self.push_screen(
            PaperComparison(self._market_key(), row["id"], interval),
            lambda _: self.action_reload(),
        )

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected):
        key = event.column_key.value
        if event.data_table is self.table and key in LABELS[self._page]:
            self._views[self._page].toggle(key)
            self._draw_table()

    def action_columns(self):
        page = self._page

        def finish(result):
            if result == "reset":
                self._views[page] = TableView.default(page)
            elif result is not None:
                self._views[page] = result
            self._draw_table()
            self.table.focus()

        self.push_screen(ColumnEditor(page, self._views[page]), finish)

    def action_search(self):
        self.search.focus()

    def on_input_changed(self, event: Input.Changed):
        if event.input is self.search:
            self._draw_table()

    def on_input_submitted(self):
        self.table.focus()

    def action_back(self):
        if self._queued:
            self._queued = None
            self._notice("Cancelled · No request sent")
            self._detail()
        elif self.search.value or self.search.has_focus:
            self.search.value = ""
            self.table.focus()
        elif self._views[self._page].filters:
            self._views[self._page].filters.clear()
            self._draw_table()
            self.table.focus()
        else:
            self.action_page("markets")

    def action_page(self, page):
        if self._page == "opportunities" and page == "tests":
            # An explicit hand-off may change markets. Never silently select a
            # different live strategy if this match is hidden by Tests filters.
            row = self._current()
            if not row or not (market := self._market_index.get(row["market"])):
                return
            tests = self._views["tests"].rows(
                market["details"], self._search_terms.get("tests", "")
            )
            if not any(test["id"] == row["id"] for test in tests):
                self._notice("Tests filters hide this match · M then T to edit filters")
                return
            self._market = row["market"]
            self._last_test = self._market, row["id"]
        if page == "tests" and not self._market_row():
            return
        if self._page == "tests":
            row = self._current()
            self._last_test = (self._market, row["id"]) if row else None
        self._search_terms[self._page] = self.search.value
        self._page = page
        self.query_one("#inspect").set_class(page == "opportunities", "scan")
        self.search.value = self._search_terms.get(page, "")
        for button in self.query("#tabs Button"):
            button.set_class(button.id == page, "current")
        selected = self._market if page == "markets" else None
        if page == "tests" and self._last_test and self._last_test[0] == self._market:
            selected = self._last_test[1]
        self._draw_table()
        if selected and selected in self._ids:
            self.table.move_cursor(row=self._ids.index(selected), animate=False)
            self._detail()
        self.table.focus()

    def _live_block(self):
        """One explanation for the button, its shortcut and the pre-launch recheck."""
        if self._page not in ("markets", "tests", "opportunities"):
            return "Choose a market first"
        if not self._available or not self._snapshot.get("online"):
            return "Monitor offline"
        if self._busy not in (None, "status") or self._queued:
            return "Request in progress"
        key = self._market_key()
        market = self._market_row()
        if not market:
            if key in self._market_index:
                return "Duplicate market"
            return "No market selected"
        if key in _AMBIGUOUS:
            return f"{key} routes to JLP"
        if market.get("tradable") is not True:
            return f"Unavailable · {market['status']}"
        # Chrome's existing live review only supports these two profiles.
        expected = 500 if key.startswith("1000x:") else 10
        if market["leverage"] != expected:
            return f"Paper only · Live review requires {expected}×"
        if not market["details"]:
            return "No strategies · U update tests"
        if self._page == "markets":
            # The coin alone never selects a strategy by historical return.
            reason = "No live plans · U update tests"
            for row in market["details"]:
                plan = row.get("live")
                if isinstance(plan, dict):
                    if not _classic_paper_only(market, plan):
                        return None
                    reason = _CLASSIC_HOLD_NOTE
            return reason
        row = self._current()
        if not row:
            return "No match · Esc clears filters"
        if not isinstance(row.get("id"), str) or not row["id"]:
            return "Missing strategy ID"
        if sum(item["id"] == row["id"] for item in market["details"]) != 1:
            return "Duplicate strategy"
        if self._page == "opportunities":
            # The quote or signal candle can expire between screen updates.
            state, reason = _opportunity_state(market, row, True, time())
            if state != "Ready":
                return reason
        plan = row.get("live")
        if not isinstance(plan, dict):
            return "No live plan · Pick another row"
        if _classic_paper_only(market, plan):
            return _CLASSIC_HOLD_NOTE
        if not isinstance(plan.get("planId"), str) or not re.fullmatch(
            "[0-9a-f]{32}", plan["planId"]
        ):
            return "Invalid live plan ID"
        if plan.get("side") not in ("long", "short") or plan["side"] != row.get("side"):
            return "Plan direction mismatch"
        if not row.get("entry") or not row.get("exit"):
            return "Incomplete entry or exit"
        return None

    def _params(self, key):
        if key == "review":
            if self._live_block():
                return None
            m, row = self._market_row(), self._current()
            if self._page == "markets":
                # Chrome resolves the current openings for this exact venue.
                # Only a Tests or Opportunities row identifies a specific plan.
                for match in _opportunities([m], True, time()):
                    if match["state"] == "Ready" and not _classic_paper_only(
                        m, match["live"]
                    ):
                        return {"market": m["market"]}
                return None
            params = {
                "market": m["market"],
                "leverage": m["leverage"],
                "strategy": row["id"],
                "planId": row["live"]["planId"],
                "side": row["live"]["side"],
                "entry": row["entry"],
                "exit": row["exit"],
            }
            if self._page == "opportunities":
                params.update(bar=row["live"]["bar"], interval=row["live"]["interval"])
            return params
        if self._page == "opportunities":
            return None
        d = self._snapshot
        if (
            not self._available
            or not d.get("online")
            or self._busy not in (None, "status")
            or self._queued
        ):
            return None
        if key == "auto":
            return {"action": "auto", "enabled": not d["auto"]}
        if key == "refresh" and not d.get("refreshing"):
            return {"action": "refresh"}
        if d.get("pending"):
            return None
        p = d.get("position")
        if key == "close" and p:
            return {"action": "close", "market": p["market"], "opened": p["opened"]}
        m = self._market_row()
        if (
            key in ("long", "short")
            and not p
            and self._page == "markets"
            and m
            and m.get("tradable")
        ):
            return {"action": "trade", "market": m["market"], "side": key}
        return None

    def _confirmation_terms(self, key):
        """Bind the displayed contract and position without changing the wire format."""
        if key in ("long", "short", "review"):
            market = self._market_row()
            return market["leverage"], market.get("address"), market.get("feed")
        if key == "close":
            return self._snapshot["position"]["side"]
        return None

    def _controls(self):
        compare = self.query_one("#compare", Button)
        compare.display = self._page in ("tests", "opportunities")
        compare.disabled = (
            not compare.display
            or not self._current()
            or not self._market_row()
            or self._busy not in (None, "status")
            or bool(self._queued)
        )
        self.query_one("#auto", Button).label = (
            "A Pause paper auto" if self._snapshot.get("auto") else "A Start paper auto"
        )
        for button in self.query("#buttons Button"):
            button.disabled = self._params(button.id) is None
        self.query_one("#tests", Button).disabled = (
            not self._current()
            if self._page == "opportunities"
            else not self._market_row()
        )
        self._live_controls()

    def _live_controls(self):
        scanning = self._page == "opportunities"
        review = self.query_one("#review", Button)
        # Keep the action on the displayed button stable until the next draw.
        # A quote expiring during the click must not send the user to Tests.
        self._market_review = (
            self._params("review") if self._page == "markets" else None
        )
        choose = self._page == "markets" and not self._market_review
        review.label = "V Choose strategy" if choose else "V Start live trade"
        self.query_one("#buttons").display = not scanning
        self.query_one("#live-bar").display = self._page != "events"
        reason = self._live_block()
        review.disabled = bool(reason)
        if scanning:
            review.tooltip = reason or "Review this opening in Chrome for real funds"
            keys = (
                "↑↓ Select   V Start live trade   T Tests   / Filter   Esc Back   Q Quit"
                if self.size.width >= 72
                else "↑↓ Select   V Live   T Tests   / Filter   Q Quit"
            )
            _set_text(self.query_one("#keys", Static), keys)
            return
        if self._page == "tests":
            keys = (
                "↑↓ Select   V Review   Esc Back   Q Quit"
                if self.size.width < 51
                else "↑↓ Choose a strategy · V Review · Esc Back · Q Quit"
                if self.size.width < 84
                else "↑↓ Choose a strategy   V Start live trade   / Filter   Esc Back   R Refresh   Q Quit"
            )
        else:
            keys = (
                "/ Find   Esc Back   R Refresh   Q Quit"
                if self.size.width < 68
                else "↑↓ Select   Enter Tests   / Filter   Esc Back   R Refresh   Q Quit"
            )
        _set_text(self.query_one("#keys", Static), keys)
        if reason:
            hint = reason
        elif self._page == "markets":
            action = "Choose a strategy" if choose else "Review in Chrome"
            hint = f"{self._market} · {action}"
        else:
            hint = f"{self._market} · {self._current()['id']}"
            if len(hint) + 41 <= self.size.width:
                hint += " · Review in Chrome"
        state = self.query_one("#live-state", Static)
        _set_text(state, hint)
        state.tooltip = review.tooltip = Text(
            _ROUTE_NOTE if self._market in _AMBIGUOUS else hint
        )

    def action_ask(self, key):
        if key == "review":
            if self._live_block():
                # The persistent bar explains blocks. Keep an in-flight request's notice.
                if (
                    self._market_key() in _AMBIGUOUS
                    and not self._busy
                    and not self._queued
                ):
                    self._notice(_ROUTE_NOTE)
                return
            if self._page == "markets":
                if self._market_review:
                    self._send_confirmed(
                        key, self._market_review, self._confirmation_terms(key)
                    )
                else:
                    self.action_page("tests")
                return
        params = self._params(key)
        if not params:
            return
        terms = self._confirmation_terms(key)
        if key == "review":
            # Return arrow-key focus to the selected strategy after a mouse launch.
            self.table.focus()
            title = (
                f"{params['market']} · {params['side'].upper()} {params['leverage']}× · {params['strategy']}\n"
                f"At review open · {_entry_status(self._current()['live'], self._market_row().get('at'), time())}\n"
                f"Entry  {params['entry']}\nExit   {params['exit']}\n\n"
                "Chrome Beta needs separate confirmation for real funds. No orders from the terminal."
            )
        elif key in ("long", "short"):
            m = self._market_row()
            title = f"{key.upper()} {m['market']} at {m['leverage']}× · up to $10 collateral. Latest mark {_price(m.get('price'))}. The monitor uses a fresh quote and default exits."
        elif key == "close":
            p = self._snapshot["position"]
            title = f"Close {p['market']} {p['side'].upper()} opened {_stamp(p['opened'], True)} UTC at the next available mark."
        elif key == "auto":
            verb = "Start" if params["enabled"] else "Pause"
            title = (
                f"{verb} automatic paper entries across both products. "
                "Perps 10× · 1000x 500× · $10 maximum paper collateral. "
                "The monitor keeps watching open positions and exits."
            )
        else:
            title = "Request a refresh of all paper tests. Open positions keep their original exit rules."

        def finish(confirmed):
            if confirmed:
                self._send_confirmed(key, params, terms)
            else:
                self._notice("Cancelled · No request sent")

        self.push_screen(Confirm(title, review=key == "review"), finish)

    def _send_confirmed(self, key, params, terms, *, checked=False):
        if not checked:
            self._queued = key, params, terms
            self._notice("Waiting for current monitor state… · Esc cancels")
            if not self._busy:
                self._submit({"action": "status"})
            self._controls()
        elif self._params(key) != params or self._confirmation_terms(key) != terms:
            self._notice("Monitor changed · Review and confirm again", True)
            self._detail()
        elif key == "review":
            self._busy = "review"
            self._notice("Opening review in Chrome Beta…")
            self._controls()
            self.run_worker(self._launch_review(params), name="review-live")
        else:
            self._submit(dict(params, confirm=True, request_id=str(uuid4())))

    def on_button_pressed(self, event: Button.Pressed):
        key = event.button.id
        if key in ("markets", "opportunities", "tests", "events"):
            self.action_page(key)
        elif key == "columns":
            self.action_columns()
        elif key == "compare":
            self.action_compare()
        elif key in ("long", "short", "close", "refresh", "auto", "review"):
            self.action_ask(key)


def run():
    """Start a reader/controller only. The owning daemon runs independently."""
    from .console import request

    MonitorApp(request=request).run()
