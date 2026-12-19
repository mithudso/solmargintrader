"""Self-contained progress display for the registered Kraken grid paper study."""

from __future__ import annotations

from html import escape

_LABELS = {
    "reference": "Original",
    "inventory": "Sizing",
    "trend": "Trend",
    "combined": "Both",
}
_STATES = {
    "waiting": "Waiting for the first completed hour.",
    "collecting": "Collecting hourly observations. Results are provisional.",
    "inconclusive": "Inconclusive. The evidence requirements were not met.",
    "complete": "The 90-day observation window has ended.",
}


def _signed(value: float, unit: str = "%") -> str:
    if value is None:
        return "—"
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return f"{sign}{abs(value):.2f}{unit}"


def _row(account: dict) -> str:
    hold = account["strategy"] == "hold"
    name = "Hold" if hold else _LABELS[account["variant"]]
    values = (
        f"${account['equity_usd']:,.2f}",
        _signed(account["return_pct"]),
        f"{account['max_drawdown_pct']:.2f}%",
        f"${account['fees_usd']:,.2f}",
        f"${account['inventory_usd']:,.2f}",
        f"{account['fills']:,}",
        f"{account['fills_per_day']:.2f}",
        "—" if hold else f"{account['cycles']:,}",
        str(int(account["peak_tier"])),
        _signed(account["markout_bp"], ""),
    )
    cells = "".join(f"<td>{v}</td>" for v in values)
    return f'<tr data-case="{escape(account["case_id"])}"><th scope="row">{name}</th>{cells}</tr>'


def _key(item: dict) -> tuple:
    return item["universe"], item["spacing_bp"], item["target_bp"], item["model"]


def _panel(comparison: dict, books: dict, final: bool, index: int, status: str) -> str:
    market, gap, target, model = _key(comparison)
    matched = [books[_key(comparison) + (arm,)] for arm in _LABELS]
    matched.append(books[market, None, None, model, "hold"])
    title = f"{escape(market)}/USD · {gap / 100:g}% gap · {target / 100:g}% sale target"
    name = escape(model.capitalize())
    decision = "Decision withheld" if status == "inconclusive" else "Decision pending"
    if final and comparison["qualified"] is not None:
        passed = [_LABELS[arm] for arm in comparison["qualified"]]
        decision = (
            "Passed this model · " + ", ".join(passed)
            if passed
            else "No rule qualified"
        )
    beat = (
        ("Yes" if comparison["dominates_singles"] else "No")
        if status != "waiting"
        else "—"
    )
    interaction = (
        _signed(comparison["interaction_pp"], " pp") if status != "waiting" else "—"
    )
    return f"""<section>
<h2 id="panel-{index}">{title} <span>{name}</span></h2>
<div class="scroll" role="region" aria-labelledby="panel-{index}" tabindex="0">
<table><caption>{name} fills · {title}</caption>
<thead><tr><th scope="col">Rule</th><th scope="col">Equity</th><th scope="col">Return</th>
<th scope="col">Max drawdown</th><th scope="col">Fees</th><th scope="col">Open value</th>
<th scope="col">Fills</th><th scope="col">Fills/day</th><th scope="col">Cycles</th>
<th scope="col">Peak tier</th><th scope="col">Markout (bp)</th></tr></thead>
<tbody>{"".join(_row(r) for r in matched)}</tbody></table></div>
<div class="details"><span>Interaction <b>{interaction}</b></span>
<span>Both beat each single rule at no extra drawdown <b>{beat}</b></span>
<strong>{decision}</strong></div>
</section>"""


def render(report: dict) -> str:
    """Render saved observations. The browser only handles freshness and reloads."""
    status = report["status"]
    hours = report["hours"]
    required = report["required_hours"]
    final = status == "complete" and hours >= required
    accounts = report["accounts"]
    pairs = report["comparisons"]
    cash = [a for a in accounts if a["strategy"] == "cash"]
    books = {
        _key(a) + (a["variant"] if a["strategy"] == "grid" else "hold",): a
        for a in accounts
        if a["strategy"] in ("grid", "hold")
    }
    if (
        len(books) != 28
        or len(cash) != 1
        or len({a["case_id"] for a in accounts}) != 29
        or len(accounts) != 29
        or len(pairs) != 6
        or len({_key(p) for p in pairs}) != 6
    ):
        raise ValueError("incomplete or duplicate paper study")
    try:
        panels = "".join(
            _panel(p, books, final, n, status)
            for n, p in enumerate(sorted(pairs, key=_key))
        )
    except KeyError as exc:
        raise ValueError("unmatched grid comparison") from exc
    decision = ""
    if final and report.get("passed_both") is not None:
        winners = ", ".join(escape(name) for name in report["passed_both"]) or "None"
        decision = f"<p><strong>Passed both fill models</strong> · {winners}</p>"
    fills = sum(a["fills"] for a in accounts)
    missing = report["missing"]
    dates = {
        k: escape(report[k + "_utc"])
        for k in ("registered", "start", "end", "updated", "observed_until")
    }
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>Kraken grid paper study · {status.capitalize()}</title>
<style>{_STYLE}</style></head>
<body data-status="{status}" data-start="{dates["start"]}" data-updated="{dates["updated"]}" data-through="{dates["observed_until"]}">
<main>
<header><div class="headline"><h1>Kraken grid paper study</h1>
<button id="refresh" hidden>Pause auto-refresh</button></div>
<p><strong>{status.capitalize()}</strong> · {_STATES[status]} No live orders.</p>
{decision}
<p id="stale" role="alert" hidden></p>
<noscript>Check the update time manually. Automatic refresh and age warnings require JavaScript.</noscript>
<div class="metrics"><div>Study hours<b>{hours:,} / {required:,}</b></div>
<div>Simulated fills<b>{fills:,}</b></div><div>Cash control<b>${cash[0]["equity_usd"]:,.2f}</b></div>
<div>Missing hours<b>BCH {missing["BCH"]:,} · LTC {missing["LTC"]:,}</b></div></div>
<progress aria-label="Elapsed study hours" value="{hours}" max="{required}"></progress>
<p>Updated <time>{dates["updated"]}</time> · Observed until <time>{dates["observed_until"]}</time></p>
<p>Window <time>{dates["start"]}</time> to <time>{dates["end"]}</time>. UTC end times are exclusive.</p>
</header>
<p>29 separate $2,500 accounts · 24 grids with a $250 reserve, four shared hold comparisons and one cash control.
The figures count each account once. Fills include partial executions and come from hourly candles. Actual trade prints are unavailable.</p>
<p>Historical results and 168 warm-up hours are excluded. Wait for the full 90 days before drawing conclusions.
Returns include maker fees and marked inventory. Each table compares identical settings under one fill model.</p>
<p><b>Sizing</b> scales bids by free slots. <b>Trend</b> enables new bids when the previous close is above its trailing weekly mean. <b>Both</b> applies both rules.
Interaction is the return of Both minus Trend and Sizing plus Original, in percentage points.
Markout measures signed movement to the next hourly close, in basis points. A dash means unavailable or inapplicable.</p>
<details><summary>What must a rule pass?</summary>
<p>Each rule needs both base and stress fills to beat cash and hold after a 1% discount on open inventory,
with at most 25% drawdown, at least 30 cycles and two fills per day on average.
Changes must improve the original return without increasing drawdown. The combined rule must also
do so against each change separately.</p></details>
{panels}
<footer>Registered <time>{dates["registered"]}</time> · Protocol SHA-256 <code>{escape(report["protocol_sha256"])}</code>
<p>While active, this page checks its age every minute and reloads the local file every five minutes. Narrow screens can scroll tables sideways.</p></footer>
</main><script>{_SCRIPT}</script></body></html>"""


_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f0f5f8;color:#173345;font:16px/1.5 system-ui,sans-serif}
main{max-width:1260px;margin:auto;padding:clamp(12px,3vw,32px)}
header,section{background:white;border:1px solid #bcced8;border-radius:12px;padding:clamp(12px,2vw,22px);margin-bottom:18px}
details{margin-bottom:16px}summary{cursor:pointer;color:#0c4771;font-weight:650}
h1,h2,p{margin:0 0 10px}h1{font-size:clamp(1.4rem,3vw,2rem)}h2{font-size:1.1rem}
.headline,.details{display:flex;flex-wrap:wrap;gap:8px 20px;align-items:baseline;justify-content:space-between}
button,h2 span{border-radius:7px;background:#e0eef9;color:#0c4771;padding:4px 9px;font-size:.9rem}
button{cursor:pointer;border:1px solid #316182;padding:8px 12px}
:focus-visible{outline:3px solid #00768a;outline-offset:2px}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:10px;color:#34556b}
.metrics b{display:block;color:#173345;font-size:1.12rem}
progress{width:100%;height:12px;accent-color:#02756d;margin:8px 0}
#stale{background:#fff2d6;color:#784000;border-left:4px solid #af6200;padding:10px}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums;font-size:.92rem}
caption{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
th,td{padding:7px 9px;border-bottom:1px solid #cedbe3;white-space:nowrap}
thead th{color:#315368;background:#eef4fa}
th:first-child{position:sticky;left:0;background:white;text-align:left}
tbody tr:nth-child(4),tbody tr:nth-child(4) th{background:#e5f5ef;color:#125748}
.details,footer{margin-top:12px;color:#365466;font-size:.92rem}
strong{color:#0c5b56}
code,time{overflow-wrap:anywhere}
@media print{body{background:white;font-size:10pt}button{display:none}section{break-inside:avoid}
table{font-size:7pt}th,td{padding:3px;white-space:normal}.scroll{overflow:visible}}
"""

_SCRIPT = """
const data=document.body.dataset;
if (data.status==="collecting" || data.status==="waiting") {
  const stale=document.getElementById("stale");
  function checkAge() {
    const cutoff=Date.now()-7200000;
    const oldUpdate=Date.parse(data.updated)<cutoff;
    const lag=Date.parse(data.status==="waiting"?data.start:data.through)<cutoff;
    stale.hidden=!(oldUpdate||lag);
    stale.textContent=oldUpdate?"Stale report. The last update was over two hours ago.":
      lag?"Stale observations. Data collection is over two hours behind.":"";
  }
  checkAge();
  setInterval(checkAge,60000);
  if (location.protocol==="file:") {
    const button=document.getElementById("refresh");
    button.hidden=false;
    let paused=false;
    button.onclick=()=>{
      paused=!paused;
      button.textContent=paused?"Resume auto-refresh":"Pause auto-refresh";
    };
    setInterval(()=>{if (!paused) location.reload()},300000);
  }
}
"""
