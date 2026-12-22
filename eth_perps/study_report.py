"""Self-contained, read-only daily paper replay report."""

import base64
import hashlib
import json
from html import escape

_GROUPS = {
    "new": ("ZEC", "HYPE", "NEAR", "JUP", "BNB"),
    "original": ("BTC", "ETH", "SOL"),
}


def _money(amount):
    style = "gain" if amount > 0 else "loss" if amount < 0 else ""
    return f'<span class="{style}">{amount:+,.2f}</span>'


def _summary(coin, market):
    symbol = escape(coin)
    tested = [
        row
        for row in market["strategies"]
        if not row.get("alias") and row["best"] and row["best"]["history"]["n"]
    ]

    def score(row):
        result = row["best"]["history"]
        return result["net"], result["stress"], -result["drawdown"]

    leader = max(tested, key=score, default=None)
    if leader:
        plan = leader["best"]
        history = plan["history"]
        title = escape(leader["title"])
        link = f'<button data-id="{escape(leader["id"])}">{title}</button>'
        note = escape(plan["side"].capitalize())
        if leader["id"] in market["approved"]:
            note += " · Approved · " + ("Signal" if plan["active"] else "Waiting")
        else:
            note += " · No profitable result"
        peak = f"<td>{link}<small>{note}</small></td><td>{_money(history['net'])}</td><td>{_money(history['stress'])}</td><td>{history['n']:,}</td>"
    else:
        peak = "<td>No closed trades</td><td>—</td><td>—</td><td>0</td>"
    count = len(market["approved"])
    status = (
        f'<button data-eligible aria-label="Show {count} approved {symbol} strategies">{count} approved</button>'
        if count
        else "None approved"
    )
    return f"""<tr data-coin="{symbol}">
      <th scope="row"><button data-filter>{symbol}</button></th>
      <td>{escape(market["first"])} – {escape(market["last"])}<small>{market["bars"]:,} daily bars</small></td>
      <td>{market["unique"]:,} paths<small>{market["trials"]:,} trials</small></td>
      {peak}<td>{status}</td>
    </tr>"""


def render(payload):
    """Render trusted template code and inert JSON, including arbitrary labels."""
    markets = payload["markets"]
    groups = {
        name: [coin for coin in coins if coin in markets]
        for name, coins in _GROUPS.items()
        if any(coin in markets for coin in coins)
    }
    order = [coin for group in groups.values() for coin in group]
    order.extend(sorted(set(markets) - set(order)))
    body = "".join(_summary(s, markets[s]) for s in order)
    data = (
        json.dumps(
            {"markets": {s: markets[s] for s in order}, "groups": groups},
            allow_nan=False,
            separators=(",", ":"),
        )
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    digest = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jupiter daily paper study</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
<header>
  <span class="tag">Jupiter &nbsp; / &nbsp; Daily paper study &nbsp; / &nbsp; v{escape(str(payload["version"]))}</span>
  <h1>Daily strategy performance</h1>
  <p>Paper approval requires a positive total net on closed trades after standard modeled costs.
  Each strategy uses its most profitable settings across all available dates for that coin.</p>
  <p class="limits">Paper only &nbsp; · &nbsp; One position &nbsp; · &nbsp; 10× leverage &nbsp; · &nbsp; Up to $10 collateral</p>
</header>
<section aria-labelledby="leaders">
<h2 id="leaders">Historical leaders</h2>
<p>Select a leader for its entry and exits or an approval count for that coin’s full list of approved strategies.
The signal reflects the last daily candle in this report. A paper trade still needs a current entry signal
and a tradable price. Each distinct strategy path counts once.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Market leaders">
<table class="summary">
<thead><tr><th>Coin</th><th>UTC history</th><th>Coverage</th><th>Best in hindsight</th><th>Net $</th><th>Stress $</th><th>Trades</th><th>Paper</th></tr></thead>
<tbody id="summary">{body}</tbody>
</table>
</div>
</section>
<details>
<summary>How entries, exits and paper approval work</summary>
<p><strong>Entry.</strong> The study reads closed Kraken USD daily candles as proxies for Jupiter markets.
It tests entry at the next open and skips a gap of more than 1% from the signal close.
Each plan uses its own entry rule. “New direction alone” has no vote minimum.
For plans that require votes, the four long confirmations are EMA 9 above EMA 21,
a positive MACD (8, 17, 6) histogram, RSI 14 above 50 and volume above its prior 20-day mean.
Shorts reverse the first three comparisons and keep the same volume test.
First alignment means the first day the direction and required votes hold together.</p>
<p>The paper monitor can also review during the day or just after an exit. This daily replay
does not reproduce those intraday fills. Compare totals within a coin since listing dates differ.</p>
<p><strong>Exit.</strong> Stops and targets are price moves from entry. The simulation checks opening gaps first.
If the bar touches both levels, the stop wins. A time limit caps the holding period.
Signal loss, where enabled, closes at the next open. Drawdown measures peak-to-trough losses on closed trades.
Each window starts flat and omits unresolved trades. Individual strategy totals cannot be added to estimate portfolio profit.</p>
<p><strong>Costs.</strong> Current fees, carry rates and size rules are scenarios. Historical fills and rates are unknown.
The model charges a full day of carry on intraday exits and ignores favorable credits.
Stress charges 100 basis points per fill plus 5 for slippage and doubles adverse carry.</p>
<p><strong>Selection.</strong> The monitor ranks approved plans with active signals by full-history net profit.
Rules that share the same daily sequence of long, short or cash signals can share a result.
The report shows the number of trades, performance under higher costs and results in shorter periods
for context only. These measures do not block approval. A few trades can dominate a result,
and choosing the best of many settings using the same history can overstate future returns.</p>
</details>
<section id="explorer" aria-labelledby="all">
<h2 id="all">Strategy results</h2>
<p>Choose a strategy for details. Periods show the same entry and exit settings.
Only full-history net determines approval. A dash means no measured result.</p>
<noscript>The full table requires JavaScript. All report data is embedded in this page.</noscript>
<div class="filters">
<label>Market<select id="market"></select></label>
<label>Period<select id="period">
<option value="history">Full history</option>
<option value="train">First 60%</option>
<option value="validation">Next 20%</option>
<option value="audit">Final 20%</option>
</select></label>
<label>Outcome<select id="filter">
<option value="">Any outcome</option><option value="eligible">Paper approved</option>
<option value="triggered">Approved with signal</option>
<option value="rejected">No full-history profit</option><option value="loss">Period loss or break-even</option>
<option value="empty">No closed trades in period</option><option value="missing">Unavailable</option>
<option value="alias">Duplicate paths</option>
</select></label>
<label>Sort by<select id="sort">
<option value="net">Highest net</option><option value="stress">Highest stressed net</option>
<option value="drawdown">Smallest drawdown</option><option value="n">Most trades</option>
<option value="title">Strategy name</option><option value="coin">Coin, then net</option>
</select></label>
<label>Find a rule<input type="search" id="search" placeholder="Name, ID or condition"></label>
<button id="reset">Reset</button>
</div>
<p id="count" role="status"></p>
<div class="scroll results" tabindex="0" role="region" aria-label="Strategy outcomes">
<table>
<thead><tr><th>Coin</th><th>Strategy</th><th>Entry</th><th>Exit</th>
<th>Net $</th><th>Stress $</th><th>Drawdown $</th><th>Trades</th><th>Win %</th><th>Paper</th></tr></thead>
<tbody id="rows"></tbody>
</table>
</div>
</section>
</main>
<dialog id="detail" aria-labelledby="heading">
<form method="dialog"><button autofocus>Close</button></form>
<h2 id="heading"></h2>
<div id="plans"></div>
</dialog>
<script type="application/json" id="data">{data}</script>
<script>{_SCRIPT}</script>
</body></html>"""


_STYLE = """
:root{font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#1a3045;background:#f3f6fa}
*{box-sizing:border-box}
main{max-width:1500px;margin:auto;padding:32px 3vw 56px}
header,section,details,dialog{background:white;border:1px solid #d7e1ec;border-radius:16px;padding:22px;margin-bottom:16px}
header{background:#102c43;color:white;border-color:#102c43;padding:30px}
.tag{font-size:.8rem;font-weight:700;color:#94dddb;letter-spacing:.08em;text-transform:uppercase}
h1,h2,h3,p{margin:0 0 10px}
h1{font-size:clamp(1.8rem,3vw,2.6rem);letter-spacing:-.04em;margin-top:6px}
h2{font-size:1.4rem}
h3{font-size:1.03rem;margin-top:18px}
header p{color:#e0eaf6}
.limits{color:#abeddf;margin:15px 0 0;font-weight:600}
section p,details p,dialog p,#count,small{color:#465d72}
summary{font-weight:650;cursor:pointer}
details p{margin:12px 0 0}
.scroll{overflow:auto;border:1px solid #dce4ed;border-radius:10px}
.results{max-height:72vh}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:.89rem;font-variant-numeric:tabular-nums}
td,th{text-align:right;vertical-align:middle;white-space:nowrap;padding:10px 12px}
thead th{position:sticky;top:0;background:#eaf0f7;color:#405973;font-size:.8rem;z-index:1}
tbody tr+tr>*{border-top:1px solid #e4eaf0}
tbody tr:hover{background:#f1f8fc}
main :is(th,td):nth-child(-n+4),dialog :is(th,td):first-child{text-align:left;white-space:normal}
.summary td:nth-child(2){white-space:nowrap}
.results td:nth-child(2){min-width:170px;max-width:280px;overflow-wrap:anywhere}
.results td:nth-child(3){min-width:138px;max-width:245px}
.results td:nth-child(4){min-width:162px}
small{display:block;font-size:.8rem}
button,input,select{font:inherit;color:inherit}
button{font-weight:600;cursor:pointer;background:#eef5fc;border:1px solid #c8d9e9;border-radius:7px;padding:8px 13px}
td button,th button{color:#005d9c;text-align:inherit;background:none;border:0;padding:3px 0;overflow-wrap:anywhere}
button:hover{text-decoration:underline}
:focus-visible{outline:3px solid #d6780a;outline-offset:2px}
.gain,.eligible{color:#00634c;font-weight:650}
.loss{color:#a3282b;font-weight:650}
.filters{display:flex;flex-wrap:wrap;align-items:end;gap:12px;margin:16px 0}
label{font-size:.83rem;font-weight:600;color:#304960}
select,input{display:block;width:100%;height:38px;padding:6px 9px;border:1px solid #9cb2c8;border-radius:7px;background:#fff;font-size:.9rem;font-weight:400;margin-top:4px}
dialog{width:min(790px,94vw);max-height:90vh;margin:auto;color:inherit;overflow-wrap:anywhere}
dialog::backdrop{background:#0c253abb}
dialog form{float:right;margin:0 0 10px 12px}
dialog table{margin:5px 0 12px}
dialog td,dialog th{padding:8px}
@media(max-width:740px){main{padding:10px}section,details,dialog,header{padding:14px}.filters label{flex:1 1 145px;min-width:0}.filters{gap:8px}}
"""

_SCRIPT = """
const byId = id => document.getElementById(id);
const { markets, groups } = JSON.parse(byId("data").textContent);
const rows = [];
const [market, period, filter, sort, search] = ["market","period","filter","sort","search"].map(byId);
for (const [id, coins] of Object.entries(groups)) {
  const label = id === "original" ? "Original" : "New";
  market.add(new Option(label + " · " + coins.join(", "), id));
}
market.add(new Option("All markets", ""));
const initial = market.value;
for (const [coin, data] of Object.entries(markets)) {
  market.add(new Option(coin, coin));
  for (const row of data.strategies) {
    rows.push({
      ...row, coin, approved: data.approved.includes(row.id),
      keywords: [coin,row.title,row.id,row.rule,row.reason,row.best?.entry].join(" ").toLowerCase()
    });
  }
}
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
const usd = new Intl.NumberFormat("en-US", {minimumFractionDigits:2,maximumFractionDigits:2,signDisplay:"exceptZero"});
const pct = value => (100 * value).toLocaleString("en-US",{maximumFractionDigits:2}) + "%";
const winRate = metric => (100 * metric.wins / metric.n).toFixed(1) + "%";
const exit = plan => [pct(plan.stop) + " stop", pct(plan.target) + " target"].join(" · ");
const expiry = plan => plan.days + "d max" + (plan.on_flat ? " · exit on signal loss" : "");
const measured = metric => metric?.n > 0;
const status = row => {
  if (row.unavailable) return "Unavailable";
  if (row.alias) return "Duplicate";
  if (row.approved) return "Approved";
  return measured(row.best?.history) ? "No profit" : "No trades";
};
const signal = row => row.best.active ? "Signal on last bar" : "Waiting for signal";
function addMetrics(tr, metric) {
  for (const key of ["net","stress"]) {
    const v = measured(metric) ? metric[key] : null;
    tr.append(node("td", v === null ? "—" : usd.format(v), v > 0 ? "gain" : v < 0 ? "loss" : ""));
  }
  tr.append(node("td", measured(metric) ? metric.drawdown.toFixed(2) : "—"),
    node("td", metric ? metric.n : "—"), node("td", measured(metric) ? winRate(metric) : "—"));
}
function explain(row) {
  const info = markets[row.coin], output = byId("plans");
  byId("heading").textContent = row.coin + " · " + row.title;
  output.replaceChildren(node("p", row.id + " · " + status(row), row.approved ? "eligible" : ""));
  output.append(node("p", row.rule));
  if (row.alias) output.append(node("p","Same path as " + row.alias + ". Counted once under that strategy."));
  else output.append(node("strong",row.reason));
  const p = row.best;
  if (p) {
    if (row.approved) output.append(node("p",signal(row) + " · " + info.last + " UTC"));
    output.append(node("h3","Best settings across all dates"),
      node("p",p.side.toUpperCase() + " · " + p.entry),
      node("p",exit(p) + " · " + expiry(p)));
    const box = node("div",undefined,"scroll"), table = node("table");
    box.tabIndex = 0;
    table.setAttribute("aria-label","Same settings by period");
    const head = table.createTHead().insertRow();
    for (const label of ["Period starting UTC","Net $","Stress $","Drawdown $","Trades","Win %"]) head.append(node("th",label));
    const body = table.createTBody();
    for (const [label,key] of [["Full history · " + info.first,"history"],["First 60% · " + info.first,"train"],
        ["Next 20% · " + info.validation_start,"validation"],["Final 20% · " + info.audit_start,"audit"]]) {
      const tr = body.insertRow();
      const th = node("th",label);
      th.scope = "row";
      tr.append(th);
      addMetrics(tr,p[key]);
    }
    box.append(table);
    output.append(box, node("p","Through " + info.last + " UTC. Each period starts flat and excludes unresolved trades, so period results may not sum to the full replay."));
    const e = p.evidence;
    if (e) {
      const amount = v => Number.isFinite(v) ? usd.format(v) : "—";
      output.append(node("h3","Higher costs · USD per trade"),
        node("p","Mean " + amount(e.stress_mean) + " · Standard error " + amount(e.stress_se) +
          " · Mean excluding two best trades " + amount(e.stress_ex_two)),
        node("p","First half " + amount(e.stress_first) + " · Second half " + amount(e.stress_last)),
        node("p","Small samples can exaggerate profits. These diagnostics do not change paper approval."));
    }
  }
  byId("detail").showModal();
}
function matches(row,metric) {
  switch (filter.value) {
    case "eligible": return row.approved;
    case "triggered": return row.approved && row.best.active;
    case "rejected": return status(row) === "No profit";
    case "loss": return measured(metric) && metric.net <= 0;
    case "missing": return !!row.unavailable;
    case "empty": return !row.unavailable && !measured(metric);
    case "alias": return !!row.alias;
    default: return true;
  }
}
function visible(coin) {
  const id = market.value;
  return !id || (Object.hasOwn(groups, id) ? groups[id].includes(coin) : coin === id);
}
function draw() {
  const mode = period.value, key = sort.value, text = search.value.toLowerCase().trim();
  const chosen = [];
  for (const row of rows) {
    if (!visible(row.coin) || !row.keywords.includes(text)) continue;
    const plan = row.best;
    const metric = plan?.[mode];
    if (matches(row,metric)) chosen.push({row,plan,metric});
  }
  chosen.sort((a,b) => {
    if (key === "title") return a.row.title.localeCompare(b.row.title);
    if (key === "coin" && a.row.coin !== b.row.coin) return a.row.coin.localeCompare(b.row.coin);
    if (!measured(a.metric) || !measured(b.metric)) return Number(measured(b.metric)) - Number(measured(a.metric));
    if (key === "drawdown") return a.metric.drawdown - b.metric.drawdown;
    const field = key === "coin" ? "net" : key;
    return b.metric[field] - a.metric[field] || b.metric.net - a.metric.net;
  });
  const fragment = document.createDocumentFragment();
  for (const {row,plan,metric} of chosen) {
    const tr = node("tr"), title = node("td"), open = node("button",row.title);
    open.addEventListener("click",() => explain(row));
    open.setAttribute("aria-label",row.coin + " " + row.title + " details");
    title.append(open, node("small",row.id));
    const entry = node("td",plan ? plan.side.toUpperCase() : "—");
    if (plan) entry.append(node("small",plan.entry));
    else entry.append(node("small",row.reason));
    const closing = node("td",plan ? exit(plan) : "—");
    if (plan) closing.append(node("small",expiry(plan)));
    tr.append(node("td",row.coin),title,entry,closing);
    addMetrics(tr,metric);
    const disposition = node("td",status(row),row.approved ? "eligible" : "");
    disposition.title = row.alias ? "Counted under " + row.alias : row.reason;
    if (row.approved) disposition.append(node("small",signal(row)));
    if (plan && mode !== "history") disposition.append(node("small","All dates $ " + usd.format(plan.history.net)));
    tr.append(disposition);
    fragment.append(tr);
  }
  byId("rows").replaceChildren(fragment);
  byId("rows").closest(".scroll").scrollTop = 0;
  const approved = chosen.filter(x => x.row.approved);
  const triggered = approved.filter(x => x.plan.active).length;
  byId("count").textContent = chosen.length ? chosen.length.toLocaleString() + " rows · " + approved.length +
    " approved · " + triggered + " approved with a signal on the last bar" :
    "No matching strategies. Change the filters or select Reset.";
}
function reset(coin = initial, outcome = "") {
  market.value = coin;
  period.value = "history";
  filter.value = outcome;
  sort.value = "net";
  search.value = "";
  draw();
}
byId("summary").addEventListener("click",event => {
  const button = event.target.closest("button");
  if (!button) return;
  const symbol = button.closest("tr").dataset.coin;
  if (button.dataset.id) {
    explain(rows.find(row => row.coin === symbol && row.id === button.dataset.id));
    return;
  }
  reset(symbol,button.hasAttribute("data-eligible") ? "eligible" : "");
  byId("explorer").scrollIntoView();
  market.focus({preventScroll:true});
});
byId("reset").addEventListener("click",() => reset());
for (const input of [market, period, filter, sort]) input.addEventListener("change", draw);
search.addEventListener("input",draw);
draw();
"""
