"""Private, standalone paper walk dashboard. No server or external assets."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import zlib
from contextlib import closing
from datetime import UTC, datetime
from html import escape
from itertools import pairwise
from pathlib import Path

LOOKBACK = 30
MIN_DAYS = 20


def stamp(at):
    if not at:
        return "Waiting"
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _fresh_feed(status):
    from .kraken_walk import MAX_GAP

    return (
        not status.get("stale")
        and bool(status.get("at"))
        and 0 <= time.time() - status["at"] <= MAX_GAP
    )


def health(status):
    if status.get("error"):
        return "Paused · " + status["error"]
    if not status.get("at"):
        return "Waiting for first observation"
    if status.get("suspended"):
        return "Paused"
    if not _fresh_feed(status):
        return "Stale · check service"
    if status.get("gap"):
        return "Resuming · quotes cancelled"
    return "Receiving public data"


def ranked(status):
    return sorted(
        status.get("accounts", {}).items(), key=lambda pair: (-pair[1]["nav"], pair[0])
    )


def _ready(status):
    from . import kraken_walk as walk

    end = status.get("decision")
    return (
        end is not None
        and _fresh_feed(status)
        and not any(status.get(k) for k in ("suspended", "error", "gap"))
        and 0 <= status["at"] - end <= walk.ex.BAR + walk.DECISION_WINDOW
    )


def _counters(row):
    maker, taker = row["maker"], row["taker"]
    if any(type(n) is not int or n < 0 for n in (maker, taker)):
        raise ValueError("Invalid fill counter")
    if not isinstance(row["unpriced"], list):
        raise TypeError("Missing pricing status")
    return maker, taker


def _evidence(account, name, anchors, fresh):
    from .kraken_turnover import SCALE

    marks = []
    newest = None
    previous = _counters(account)
    for point in anchors:
        row = point[name]
        counters = _counters(row)
        if row["unpriced"]:
            break
        if (
            counters[0] > previous[0]
            or counters[1] > previous[1]
            or type(row["nav"]) not in (int, float)
            or row["nav"] < 0
        ):
            raise ValueError("Inconsistent paper history")
        if newest is None:
            newest = sum(counters)
        previous = counters
        marks.append(round(row["nav"] * SCALE))
    # Each adjacent pair covers one day. Exclude activity before the first
    # mark and after the latest decision, even if today's totals include it.
    traded = newest - sum(previous) if newest is not None else 0
    changes = sorted((a - b for a, b in pairwise(marks)), reverse=True)
    n = len(changes)
    totals = [sum(changes[i:]) / SCALE if n > i else None for i in range(3)]
    label = "Wait"
    if n >= MIN_DAYS and not account["unpriced"] and traded and fresh:
        label = (
            "Nonpositive"
            if totals[0] <= 0
            else "Winner dependent"
            if totals[2] <= 0
            else "Positive after exclusions"
        )
    return {"days": n, "totals": totals, "label": label, "fills": traded}


def daily_evidence(directory, status):
    """Use existing decision summaries only. Never bridge a gap or a partial day."""
    from . import kraken_walk as walk

    end = status.get("decision")
    if end is None:
        return {}
    try:
        days = [end - i * 86400 for i in range(LOOKBACK + 1)]
        slots = ",".join("?" for _ in days)
        path = directory / walk.DATABASE
        if path.is_symlink():
            return {}
        with closing(
            sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0)
        ) as db:
            snapshots = {
                day: (at, raw)
                for day, at, raw in db.execute(
                    f"SELECT decision,at,summary FROM observations WHERE decision IN ({slots}) "
                    "AND at BETWEEN decision AND decision + ?",
                    (*days, walk.DECISION_WINDOW),
                )
            }
        # Release the reader before decoding. Never unpack history older
        # than the first break in this continuous sequence.
        anchors = []
        for day in days:
            if day not in snapshots:
                break
            at, raw = snapshots[day]
            point = walk.unpack(raw)
            if (
                point["at"] != at
                or at > status["at"]
                or point["decision"] != day
                or point["gaps"] != status["gaps"]
                or point["skipped"] != status["skipped"]
            ):
                break
            anchors.append(point["accounts"])
        fresh = _ready(status)
        result = {}
        for name, account in status["accounts"].items():
            try:
                result[name] = _evidence(account, name, anchors, fresh)
            except (ValueError, TypeError, LookupError, ArithmeticError):
                # An incomplete account cannot suppress the other accounts.
                continue
        return result
    except (
        OSError,
        sqlite3.Error,
        zlib.error,
        ValueError,
        TypeError,
        LookupError,
        ArithmeticError,
        RecursionError,
    ):
        # A busy or unreadable history must not interrupt the paper walk.
        return {}


def evidence_cell(row, name):
    if not row:
        return "Unavailable"
    values = ["—" if v is None else f"{v:+,.4f}" for v in row["totals"]]
    return (
        f'<details><summary><span class="sr">{escape(name)} · </span>'
        f'<span class="verdict">{escape(row["label"])}</span> · {row["days"]}d</summary>'
        f"{row['fills']} fills in window<br>"
        f"Net {values[0]}<br>Without best day {values[1]}"
        f"<br>Without two best {values[2]}</details>"
    )


def text(status):
    rows = ranked(status)
    lines = [
        f"Kraken paper only   {health(status)}   {stamp(status.get('at'))}",
        (
            f"{len(rows)} accounts   {status.get('observations', 0)} observations   "
            f"{status.get('decisions', 0)} decisions   {status.get('gaps', 0)} gaps   "
            f"next slot {stamp(status.get('next'))}"
        ),
        "Account                          Exit USD      Net USD     Fees   Max DD  Tier    M/T fills  Open",
    ]
    for name, r in rows:
        tier = r["tier"] or "app"
        mark = "*" if r["unpriced"] else " "
        lines.append(
            f"{name:29s} {r['nav']:11.4f}{mark} {r['net']:+11.4f} {r['fees']:8.4f} "
            f"{r['drawdown']:6.2f}% {tier:>5} {r['maker']:5}/{r['taker']:<5} {r['resting']:4}"
        )
    if any(r["unpriced"] for _, r in rows):
        lines.append("* Residual inventory excluded from sale proceeds.")
    lines.append("See the dashboard for daily net excluding the best one and two days.")
    return "\n".join(lines)


def html(status, evidence=None):
    from .kraken_walk import MAX_GAP

    rows = ranked(status)
    active = sum(bool(r["maker"] + r["taker"]) for _, r in rows)
    opened = sum(r["resting"] for _, r in rows)

    def card(label, v):
        return f"<div><strong>{v}</strong>{label}</div>"

    cards = "".join(
        card(label, escape(str(v)))
        for label, v in (
            ("Paper accounts", len(rows)),
            ("With any fills", active),
            ("Resting orders", opened),
            ("Decisions", status.get("decisions", 0)),
            ("Gaps", status.get("gaps", 0)),
            ("Slots missed", status.get("skipped", 0)),
        )
    )
    ready = _ready(status)
    table = []
    for name, r in rows:
        group = (
            "App"
            if name.startswith("app/")
            else "Strict"
            if name.startswith("strict/")
            else "Pro"
        )
        net = r["net"]
        held = " · ".join(f"{n / 1e8:g} {s}" for s, n in r["held"].items()) or "—"
        fee = (
            "Proxy"
            if group == "App"
            else f"{r['tier']} · {r['maker_bp']}/{r['taker_bp']}"
        )
        volume = "—" if group == "App" else f"{r['volume']:,.0f}"
        windows = "".join(
            "<td>—</td>" if v is None else f"<td>{v:+,.2f}</td>"
            for v in (r["delta_1d"], r["delta_7d"], r["delta_30d"])
        )
        shown = name.removeprefix("strict/").removeprefix("app/")
        study = (evidence or {}).get(name)
        if study and (
            not ready
            or r["unpriced"] != []
            or not 0 < study["fills"] <= sum(_counters(r))
            or not MIN_DAYS <= study["days"] <= LOOKBACK
        ):
            study = {**study, "label": "Wait"}
        model = group if name != "cash" else "Control"
        robust = (
            model != "Control"
            and study
            and study["label"] == "Positive after exclusions"
        )
        table.append(f"""<tr data-name="{escape(name)}" data-group="{group}" data-activity="{int(bool(r["maker"] + r["taker"]))}">
        <th scope="row">{escape(shown)}<small>{model}</small></th>
        <td>{"Control" if name == "cash" else evidence_cell(study, name)}</td>
        <td>{r["nav"]:,.2f}{"*" if r["unpriced"] else ""}</td>
        <td class="{"loss" if net < 0 else "gain" if net > 0 and robust else ""}">{net:+,.2f}</td>
        <td>{net / 25:+.2f}%</td><td>{r["drawdown"]:.2f}%</td>
        {windows}<td>{r["fees"]:,.2f}</td>
        <td>{r["maker"]} / {r["taker"]}</td><td>{r["resting"]}</td><td>{volume}</td>
        <td>{escape(fee)}</td><td>{escape(held)}</td></tr>""")
    markets = " &nbsp; ".join(
        f'<span class="market">{escape(c)} &nbsp; {b:,.2f} / {a:,.2f}</span>'
        for c, (b, a) in status.get("markets", {}).items()
    )
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kraken · Forward paper walk</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#142235;background:#f3f6fa;font:15px -apple-system,system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1550px;margin:auto;padding:3vw}header{background:#112542;color:white;border-radius:19px;padding:25px}
h1{font-size:clamp(25px,3vw,38px);margin:10px 0}header p{color:#dbe9ff;margin:9px 0}b{color:#80e7da;letter-spacing:1px}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(139px,1fr));gap:10px;margin:18px 0}
section div,.frame{background:white;border:1px solid #dbe1ed;border-radius:14px}section div{padding:15px;color:#455771}
strong{display:block;color:#10223b;font-size:26px}input,select{padding:8px;max-width:100%;border-radius:7px;border:1px solid #677891;background:white;color:inherit;font-size:15px}
nav{display:flex;gap:16px;flex-wrap:wrap;align-items:center;margin:18px 0}.frame{overflow:auto;max-height:66vh}
table{width:100%;font-size:13px;text-align:right;white-space:nowrap}
th,td{padding:12px 10px;border-bottom:1px solid #e3e8f0}th:first-child{text-align:left}
thead th{position:sticky;top:0;background:#e2ebf7}tbody tr:hover{background:#edf5fb}
.market{display:inline-block}summary{cursor:pointer;min-height:28px;color:#14588c;font-weight:600}
details{line-height:1.6;text-align:left}small{display:block;color:#455771;font-size:12px;font-weight:400}
.frame{scroll-padding:48px 0 0 175px}.frame th:first-child{position:sticky;left:0}
tbody th{background:#f8fafd}thead th{z-index:1}thead th:first-child{z-index:2}
tbody td:first-of-type,thead th:nth-child(2){text-align:left}
table{border-spacing:0;border-collapse:separate}
:focus-visible{outline:3px solid #096597;outline-offset:2px}
label{min-height:28px;display:inline-flex;align-items:center;gap:6px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
@media(max-width:600px){
 section{grid-template-columns:repeat(3,1fr);gap:6px}section div{padding:8px;font-size:13px}
 strong{font-size:20px}header{padding:15px}nav{gap:8px}
 th,td{padding:9px 6px}tbody th{min-width:95px;max-width:110px;overflow-wrap:anywhere;white-space:normal}
 details{width:158px;white-space:normal}.frame{scroll-padding-left:118px}
}
.gain{color:#046a4d}.loss{color:#aa2531}p{line-height:1.5}.warn{color:#ffc579}
</style><main><header><b>KRAKEN &nbsp; / &nbsp; PAPER ONLY</b>"""
        + f"""
<h1>Forward paper walk</h1>
<p id="health" role="status"><span id="state">{escape(health(status))}</span> · {stamp(status.get("at"))}</p>
<p>Started {stamp(status.get("started"))} &nbsp; • &nbsp; Next decision {stamp(status.get("next"))}</p>
<p>Bid / ask in USD &nbsp; {markets}</p></header><section>{cards}</section>
<nav><label>Find <input type="search" id="query" placeholder="Strategy or coin"></label>
<label>Scenario <select id="group"><option>All</option><option>Pro</option><option>Strict</option><option>App</option></select></label>
<label><input type="checkbox" id="active"> With any fills</label>
<label><input type="checkbox" id="pause"> Pause refresh</label><span id="count" role="status"></span></nav>
<div class="frame" tabindex="0" role="region" aria-label="Account results, scroll for more columns">
<table aria-label="Paper account returns"><thead><tr><th>Strategy · model</th><th>Daily evidence · USD</th><th>Exit USD</th><th>Net USD</th><th>Return</th>
<th>Max drawdown</th><th>1d P&amp;L</th><th>7d P&amp;L</th><th>30d P&amp;L</th><th>Fees USD</th><th>Maker / taker fills</th><th>Open</th><th>30d turnover</th>
<th>Tier · M/T bp</th><th>Inventory</th></tr></thead><tbody>{"".join(table)}</tbody></table></div>
<p>Independent $2,500 accounts ranked by estimated sale proceeds after fees. * Any unsellable remainder is valued at zero.
Strict requires trades more than 20 basis points through the limit and caps total fills at half the order.
App estimates Kraken+ costs. Public market data cannot establish actual priority or individual app quotes.</p>
<p>1, 7 and 30-day changes use matched decision slots in USD. Missing observations stay blank.</p>
<p>Expand daily evidence for total change in estimated after-fee sale proceeds and the totals with the best one or two days removed.
The window ends at the latest decision and covers up to {LOOKBACK} consecutive days. Missing slots, gaps or unpriced endpoints break the series.
A verdict needs {MIN_DAYS} days, a priced account, a fresh feed and at least one fill during those days.
The fill filter and maker / taker counts use the full history. Winner dependent means removing the two best days erases the gain.
This sensitivity check does not establish future profitability.</p>
<p>Last decision slot {stamp(status.get("decision"))} · {status.get("observations", 0)} observations. Times in UTC. Refreshes every minute.</p>
</main><script>const asOf={int(status.get("at", 0))},maxAge={MAX_GAP};"""
        + """
const el=id=>document.getElementById(id);
function filter(){
 const q=el('query').value.trim().toLowerCase(),g=el('group').value;let count=0;
 for(const tr of document.querySelectorAll('tbody tr')){
   const text=[tr.dataset.name,tr.dataset.group,tr.lastElementChild.textContent].join(' ').toLowerCase();
   tr.hidden=!text.includes(q)||(g!=='All'&&tr.dataset.group!==g)||(el('active').checked&&tr.dataset.activity==='0');
   if(!tr.hidden)count++;
 }
 el('count').textContent=count?count+' shown':'No matches. Clear the filters.';
 try {history.replaceState(null,'','#'+new URLSearchParams({q,g,a:el('active').checked?'1':'0'}));} catch {}
}
const params=new URLSearchParams(location.hash.slice(1));
el('query').value=params.get('q')||'';el('group').value=params.get('g')||'All';el('active').checked=params.get('a')==='1';
document.querySelector('nav').addEventListener('input',filter);filter();
el('pause').addEventListener('change',()=>{if(!el('pause').checked)location.reload()});
function stale(){
 const age=Date.now()/1000-asOf,h=el('health');
 if(!asOf||(age>=0&&age<=maxAge)||h.classList.contains('warn'))return;
 h.classList.add('warn');
 if(!el('state').textContent.startsWith('Paused'))el('state').textContent='Stale · check service';
 for(const cell of document.querySelectorAll('.gain'))cell.classList.remove('gain');
 for(const verdict of document.querySelectorAll('.verdict'))verdict.textContent='Wait';
}
stale();setInterval(stale,5000);setTimeout(()=>{if(!el('pause').checked)location.reload()},60000);
</script></html>"""
    )


def write(directory, status):
    target = directory / "index.html"
    content = html(status, daily_evidence(directory, status))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=directory, delete=False, encoding="utf-8"
        ) as out:
            temporary = Path(out.name)
            out.write(content)
        os.replace(temporary, target)
    except OSError:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise
