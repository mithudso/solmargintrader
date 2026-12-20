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

LOOKBACK = 30
MIN_DAYS = 20


def stamp(at):
    if not at:
        return "Waiting"
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def health(status):
    if status.get("error"):
        return "Paused · " + status["error"]
    if not status.get("at"):
        return "Waiting for first observation"
    if time.time() - status["at"] > 120:
        return "Stale · check service"
    if status.get("gap"):
        return "Resuming · quotes cancelled"
    return "Receiving public data"


def ranked(status):
    return sorted(
        status.get("accounts", {}).items(), key=lambda pair: (-pair[1]["nav"], pair[0])
    )


def daily_evidence(directory, status):
    """Use existing decision summaries only. Never bridge a gap or a partial day."""
    from . import kraken_walk as walk
    from .kraken_turnover import SCALE

    end = status.get("decision")
    if end is None:
        return {}
    days = [end - i * 86400 for i in range(LOOKBACK + 1)]
    slots = ",".join("?" for _ in days)
    path = directory / walk.DATABASE
    if path.is_symlink():
        return {}
    try:
        with closing(
            sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0)
        ) as db:
            snapshots = {
                at: walk.unpack(raw)
                for at, raw in db.execute(
                    f"SELECT decision,summary FROM observations WHERE decision IN ({slots}) "
                    "AND at BETWEEN decision AND decision + ?",
                    (*days, walk.DECISION_WINDOW),
                )
            }
        # Gaps and missed slots are cumulative. Stop at the first break
        # instead of treating missing days as zero or cherry-picking winners.
        anchors = []
        for day in days:
            point = snapshots.get(day)
            if (
                not point
                or point["decision"] != day
                or point["gaps"] != status["gaps"]
                or point["skipped"] != status["skipped"]
            ):
                break
            anchors.append(point["accounts"])
        fresh = (
            not status.get("suspended")
            and not status.get("error")
            and not status.get("gap")
            and 0 <= time.time() - status["at"] <= walk.MAX_GAP
        )
        result = {}
        for name, account in status["accounts"].items():
            marks = []
            for point in anchors:
                row = point[name]
                if row["unpriced"]:
                    break
                marks.append(round(row["nav"] * SCALE))
            # Newest first. Each adjacent pair covers one non-overlapping day.
            changes = sorted((a - b for a, b in pairwise(marks)), reverse=True)
            n = len(changes)
            totals = [sum(changes[i:]) / SCALE if n > i else None for i in range(3)]
            label = "Wait"
            if (
                n >= MIN_DAYS
                and not account["unpriced"]
                and account["maker"] + account["taker"]
                and fresh
            ):
                label = (
                    "Nonpositive"
                    if totals[0] <= 0
                    else "Winner dependent"
                    if totals[2] <= 0
                    else "Positive after exclusions"
                )
            result[name] = {"days": n, "totals": totals, "label": label}
        return result
    except (
        sqlite3.Error,
        zlib.error,
        ValueError,
        TypeError,
        LookupError,
        ArithmeticError,
    ):
        # A busy or unreadable history must not interrupt the paper walk.
        return {}


def evidence_cell(row):
    if not row:
        return "Unavailable"
    values = ["—" if v is None else f"{v:+,.4f}" for v in row["totals"]]
    return (
        f"<details><summary>{escape(row['label'])} · {row['days']}d</summary>"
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
    rows = ranked(status)
    active = sum(bool(r["maker"] + r["taker"]) for _, r in rows)
    opened = sum(r["resting"] for _, r in rows)

    def card(label, v):
        return f"<div><strong>{v}</strong>{label}</div>"

    cards = "".join(
        card(label, v)
        for label, v in (
            ("Paper accounts", len(rows)),
            ("With fills", active),
            ("Resting orders", opened),
            ("Decisions", status.get("decisions", 0)),
            ("Gaps", status.get("gaps", 0)),
            ("Slots missed", status.get("skipped", 0)),
        )
    )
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
        robust = study and study["label"] == "Positive after exclusions"
        table.append(f"""<tr data-group="{group}" data-activity="{int(bool(r["maker"] + r["taker"]))}">
        <th>{escape(shown)}</th><td>{group if name != "cash" else "Control"}</td>
        <td>{r["nav"]:,.2f}{"*" if r["unpriced"] else ""}</td>
        <td class="{"loss" if net < 0 else "gain" if net > 0 and robust else ""}">{net:+,.2f}</td>
        <td>{net / 25:+.2f}%</td><td>{r["drawdown"]:.2f}%</td>
        <td>{"Control" if name == "cash" else evidence_cell(study)}</td>{windows}<td>{r["fees"]:,.2f}</td>
        <td>{r["maker"]} / {r["taker"]}</td><td>{r["resting"]}</td><td>{volume}</td>
        <td>{fee}</td><td>{held}</td></tr>""")
    markets = " &nbsp; ".join(
        f"{c} &nbsp; {b:,.2f} / {a:,.2f}"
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
strong{display:block;color:#10223b;font-size:26px}input,select{padding:8px;border-radius:7px;border:1px solid #8494aa;background:white;color:inherit;font-size:15px}
nav{display:flex;gap:16px;flex-wrap:wrap;align-items:center;margin:18px 0}.frame{overflow:auto;max-height:66vh}
table{border-collapse:collapse;width:100%;font-size:13px;text-align:right;white-space:nowrap}
th,td{padding:12px 10px;border-bottom:1px solid #e3e8f0}th:first-child{text-align:left}
thead th{position:sticky;top:0;background:#e2ebf7}tbody tr:hover{background:#edf5fb}
summary{cursor:pointer}details{line-height:1.6;text-align:left}
.gain{color:#046a4d}.loss{color:#aa2531}p{line-height:1.5}.warn{color:#ffc579}
</style><main><header><b>KRAKEN &nbsp; / &nbsp; PAPER ONLY</b>"""
        + f"""
<h1>Forward paper walk</h1>
<p id="health">{escape(health(status))} · {stamp(status.get("at"))}</p>
<p>Started {stamp(status.get("started"))} &nbsp; • &nbsp; Next decision {stamp(status.get("next"))}</p>
<p>{markets}</p></header><section>{cards}</section>
<nav><label>Find <input type="search" id="query" placeholder="Strategy or coin"></label>
<label>Scenario <select id="group"><option>All</option><option>Pro</option><option>Strict</option><option>App</option></select></label>
<label><input type="checkbox" id="active"> With fills only</label><span id="count"></span></nav>
<div class="frame"><table><thead><tr><th>Strategy</th><th>Model</th><th>Exit USD</th><th>Net USD</th><th>Return</th>
<th>Max drawdown</th><th>Daily evidence · USD</th><th>1d P&amp;L</th><th>7d P&amp;L</th><th>30d P&amp;L</th><th>Fees USD</th><th>Maker / taker fills</th><th>Open</th><th>30d turnover</th>
<th>Tier · M/T bp</th><th>Inventory</th></tr></thead><tbody>{"".join(table)}</tbody></table></div>
<p>Independent $2,500 accounts ranked by estimated sale proceeds after fees. * Any unsellable remainder is valued at zero.
Strict requires trades more than 20 basis points through the limit and caps total fills at half the order.
App estimates Kraken+ costs. Public market data cannot establish actual priority or individual app quotes.</p>
<p>1, 7 and 30-day changes use matched decision slots in USD. Missing observations stay blank.</p>
<p>Expand daily evidence for total change in estimated after-fee sale proceeds and the totals with the best one or two days removed.
The window ends at the latest decision and covers up to {LOOKBACK} consecutive days. Missing slots, gaps or unpriced endpoints break the series.
Wait for {MIN_DAYS} days and a filled, priced account with a fresh feed. Winner dependent means removing the two best days erases the gain.
This sensitivity check does not establish future profitability.</p>
<p>Last decision slot {stamp(status.get("decision"))} · {status.get("observations", 0)} observations. Times in UTC. Refreshes every minute.</p>
</main><script>const asOf={int(status.get("at", 0))};"""
        + """
const el=id=>document.getElementById(id);
function filter(){
 const q=el('query').value.toLowerCase(),g=el('group').value;let count=0;
 for(const tr of document.querySelectorAll('tbody tr')){
   tr.hidden=(!tr.textContent.toLowerCase().includes(q)||(g!=='All'&&tr.dataset.group!==g)||(el('active').checked&&tr.dataset.activity==='0'));
   if(!tr.hidden)count++;
 }
 el('count').textContent=count+' shown';
 try {history.replaceState(null,'','#'+new URLSearchParams({q,g,a:el('active').checked?'1':'0'}));} catch {}
}
const params=new URLSearchParams(location.hash.slice(1));
el('query').value=params.get('q')||'';el('group').value=params.get('g')||'All';el('active').checked=params.get('a')==='1';
document.querySelector('nav').addEventListener('input',filter);filter();
function stale(){
 if(Date.now()/1000-asOf>120){const h=el('health');if(!h.classList.contains('warn')){h.className='warn';h.textContent='STALE · '+h.textContent}}
}
stale();setInterval(stale,5000);setTimeout(()=>location.reload(),60000);
</script></html>"""
    )


def write(directory, status):
    target = directory / "index.html"
    with tempfile.NamedTemporaryFile(
        "w", dir=directory, delete=False, encoding="utf-8"
    ) as out:
        out.write(html(status, daily_evidence(directory, status)))
    os.replace(out.name, target)
