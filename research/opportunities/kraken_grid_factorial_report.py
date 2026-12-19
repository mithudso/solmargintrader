"""Build a local, self-contained explorer for a completed Kraken grid factorial study."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path

from . import kraken_grid_factorial as study
from . import kraken_grid_plan as plan
from . import kraken_grid_screen as screen

FIELDS = (
    "return_pct",
    "equity_usd",
    "max_drawdown_pct",
    "fees_usd",
    "fills",
    "fills_per_day",
    "cycles",
    "haircut_usd",
    "realized_usd",
    "unrealized_usd",
    "peak_tier",
    "hold_pct",
)
_INPUTS = (
    *FIELDS[:-1],
    "positive_years",
    "markout_count",
    "markout_bp",
    "effective_maker_bp",
)


def _checked(path: Path, digest: str) -> csv.DictReader:
    """Parse only the bytes that were hashed."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"input digest mismatch for {path.name}")
    return csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))


def _account(row: dict, spec: dict) -> dict:
    if any(row[k] != ("" if v is None else str(v)) for k, v in spec.items()):
        raise ValueError("account does not match the registered design")
    if row["stale_end"] not in ("True", "False"):
        raise ValueError("missing freshness indicator")
    result = dict(**spec, stale_end=row["stale_end"] == "True")
    for key in _INPUTS:
        if not row[key] and key in ("markout_bp", "effective_maker_bp"):
            result[key] = None
            continue
        value = float(row[key])
        if not math.isfinite(value):
            raise ValueError(f"nonfinite {key}")
        result[key] = value
    return result


def _data(directory: Path) -> dict:
    raw = (directory / "summary.json").read_bytes()
    summary = json.loads(raw)
    hashes = summary["hashes"]
    specs = {s["case_id"]: s for s in study.cases()}
    rows = []
    for record in _checked(directory / "accounts.csv", hashes["accounts.csv"]):
        spec = specs.pop(record["case_id"], None)
        if spec is None:
            raise ValueError("unexpected or duplicate account")
        rows.append(_account(record, spec))

    # Reuse the original account joins and both-model gates rather than introducing
    # another definition of a pass just for the explorer.
    effects, checks = study.match(rows)
    observed = list(_checked(directory / "effects.csv", hashes["effects.csv"]))
    if observed != [{k: str(v) for k, v in effect.items()} for effect in effects]:
        raise ValueError("paired effects do not match the accounts")
    recalculated = study.summarize(rows, effects, checks)
    recalculated.update(
        accounts=len(rows),
        fills=sum(r["fills"] for r in rows),
        grids=sum(r["strategy"] == "grid" for r in rows),
    )
    if any(summary[k] != v for k, v in recalculated.items()):
        raise ValueError("summary does not match the accounts")

    # One key per setting, independent of CSV order. A window's gate failures
    # include both models and therefore belong to the setting, not its heatmap row.
    accounts = {r["case_id"]: r for r in rows}
    groups = {}
    for match in effects:
        window, model, cell = match["window"], match["model"], match["id"]
        market, params = cell.split("-", 1)
        prefix = f"{window}-{market}-{model}-{params}"
        arms = [[accounts[f"{arm}-{prefix}"][k] for k in FIELDS] for arm in study.ARMS]
        groups[f"{window}/{model}/{cell}"] = [
            arms,
            match["interaction_pp"],
            match["dominates_singles"],
            match["dominates_all"],
        ]
    return {
        "arms": study.ARMS,
        "fields": FIELDS,
        "fixed": study.FIXED,
        "markets": screen.UNIVERSES,
        "spacings": plan.SPACING_BP,
        "targets": plan.TARGET_BP,
        "groups": groups,
        "failures": {
            f"{r['window']}/{r['id']}/{r['treatment']}": r["reasons"] for r in checks
        },
        "all": summary["all_scenarios"],
        "passes": summary["both_windows"]["combined"],
        "count": len(rows),
        "fills": summary["fills"],
        "hashes": {
            "summary.json": hashlib.sha256(raw).hexdigest(),
            "accounts.csv": hashes["accounts.csv"],
            "effects.csv": hashes["effects.csv"],
        },
    }


def render(study_dir: Path) -> str:
    payload = json.dumps(_data(study_dir), allow_nan=False, separators=(",", ":"))
    return _PAGE.replace("__DATA__", payload.replace("<", r"\u003c"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    html = render(args.study)
    with args.out.open("x", encoding="utf-8") as out:
        out.write(html)


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Kraken grid · Inventory and trend</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#edf2f5;color:#152f44;font:15px/1.45 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{margin:auto;max-width:1360px;padding:clamp(10px,2.5vw,32px)}
h1,h2,p,dd,dl{margin:0}h1{font-size:clamp(25px,3vw,36px);letter-spacing:-.04em}h2{font-size:18px}
header,section{border:1px solid #cddae3;border-radius:16px;padding:18px 22px;background:#fff;margin-bottom:14px}
header{background:#103249;color:#fff}header strong{color:#8ce6d8;text-transform:uppercase;letter-spacing:.13em;font-size:12px}
dl,.filters{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}
dl div{display:flex;flex-direction:column;justify-content:space-between;background:#1e445d;padding:10px 14px;border-radius:10px}dt{font-size:13px;color:#e2f4fc}dd{font-size:24px;font-weight:700}
.filters{grid-template-columns:1.05fr 1.1fr .8fr 1fr 1.35fr;margin-top:0}
.note,th,label,footer,details{font-size:13px;color:#456073}label{font-weight:650}
button,select{font:inherit;color:inherit;cursor:pointer;border-radius:7px;background:white}
button{border:none;padding:0}select{border:1px solid #a6b8c4;width:100%;padding:9px 6px;color:#132f43;display:block;margin-top:4px}
#fixed button{border:1px solid #b7a6e5;color:#43228f;margin:2px 3px;padding:4px 8px}
:focus-visible{outline:3px solid #5138ca;outline-offset:2px}
.bar{display:flex;gap:4px 18px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-top:12px}
.scroll{overflow-x:auto;scroll-padding-inline-start:110px;padding:4px 2px;margin:4px -4px}
table{width:100%;min-width:972px;border-spacing:4px}
#grid{table-layout:fixed}
th:first-child{position:sticky;left:0;z-index:1;background:white}
td{padding:0}
#grid button{position:relative;width:100%;height:40px;font-size:13px;font-weight:640}
button[aria-pressed=true],#grid button:hover{box-shadow:inset 0 0 0 3px #142d41}
#grid button.fixed:after{position:absolute;top:3px;right:3px;content:"";width:8px;height:8px;border-radius:50%;background:#5327a4}
#legend{display:inline-flex;gap:8px;align-items:center}
#scale{width:98px;height:11px;border-radius:4px}
#compare{border-collapse:collapse;font-size:14px;text-align:right}
#compare td,#compare th{padding:8px 5px;border-bottom:1px solid #dce8ed}
#compare th:first-child{text-align:left}
#compare tr.selected>*{background:#e2f4ef}
.up{color:#05634d}.down{color:#9f3414}
#contrast{background:#fff3dc;color:#74400e;padding:9px 12px;border-radius:8px;margin-top:8px}
#screen{margin:12px 0 4px;font-weight:640}
summary{cursor:pointer;font-weight:680}details{margin-top:12px;overflow-wrap:anywhere}
footer{padding:2px 8px 14px}
@media(max-width:840px){header,section{padding:12px}dl,.filters{grid-template-columns:repeat(2,minmax(0,1fr))}
.filters label:last-child{grid-column:1/-1}dl div{padding:8px}}
</style>
</head><body><main>
<header><strong>Kraken spot · Historical simulation</strong>
<h1>Inventory sizing and trend filtering</h1>
<p id="intro"></p>
<dl id="totals"></dl>
<p>Each count requires the same settings in both periods and both fill models. A smaller loss can beat another rule. Previously inspected history cannot confirm a future edge.</p>
</header>
<noscript>Enable JavaScript to explore the embedded historical results offline.</noscript>
<section>
<div class="filters">
<label>Market<select id="market"></select></label>
<label>Period<select id="period"><option value="evaluation">Jan 2025 – Sep 2026</option><option value="development">Jan 2022 – Dec 2024</option></select></label>
<label>Fill model<select id="model"><option value="base">Base</option><option value="stress">Stress</option></select></label>
<label>Grid rule<select id="arm"></select></label>
<label>Heatmap metric<select id="metric"></select></label>
</div>
<div id="fixed" class="note"><b>● Fixed settings</b> · Spacing / target &nbsp;</div>
<div class="bar"><h2 id="title"></h2>
<span id="legend" class="note"><span id="low"></span><i id="scale"></i><span id="high"></span></span></div>
<p id="summary"></p>
<div class="scroll"><table id="grid" aria-labelledby="title" aria-describedby="keys"><thead></thead><tbody></tbody></table></div>
<p class="note" id="keys">Rows show bid spacing. Columns show sell targets. Pick a cell or use the arrow keys. Colors rescale for each view. Changes use percentage points (pp).</p>
</section>
<section>
<h2 id="choice"></h2><p id="cash"></p>
<div class="scroll"><table id="compare" aria-labelledby="choice">
<thead><tr><th>Grid rule</th><th>Equity</th><th>Return</th><th>vs original</th><th>vs hold</th><th>Drawdown</th>
<th>Fees</th><th>Fills</th><th>Fills/day</th><th>Cycles</th></tr></thead><tbody></tbody>
</table></div>
<p id="inventory"></p>
<p id="contrast"></p>
<p id="screen"></p>
<p id="reasons" aria-live="polite"></p>
<details open><summary>How to read the comparisons</summary>
<p>The original grid keeps a $250 reserve and uses three bid levels per asset. Inventory sizing reduces new bids as slots fill. The trend filter allows bids only when the prior close exceeds its 168-hour moving average. Both rules leave existing sells in place.</p>
<p>The standard screen requires fresh marks, positive returns above cash and matched hold after reducing open inventory values by 1%, at most 25% drawdown, at least 30 completed cycles, two positive calendar segments and a profitable majority of adjacent settings. All requirements apply under both models in each period.</p>
<p>The stricter test also requires the combined rule to beat both single changes in return with no higher drawdown, under both fill models. The original grid is an additional comparison. Interaction equals combined return minus the two individual returns plus the original return.</p>
</details>
</section>
<footer><p>Base fills require more than 5 basis points of price penetration. Stress requires more than 20 and limits fills to half an original leg. Both include volume caps and rolling maker fees. Hourly prices cannot prove queue position or fills.</p>
<details><summary>Input checksums · SHA-256</summary><div id="digests"></div></details></footer>
</main>
<script type="module">
const d=__DATA__;
const el=id=>document.getElementById(id);
const market=el("market"),period=el("period"),model=el("model"),arm=el("arm"),metric=el("metric");
const names={reference:"Original",inventory:"Inventory",trend:"Trend",combined:"Combined"};
const title=u=>({majors:"BTC + ETH + SOL",broad:"All nine coins"}[u]||u+"/USD");
const num=(v,n=2)=>v.toLocaleString("en-US",{maximumFractionDigits:n,minimumFractionDigits:n});
const usd=(v,n=2)=>v.toLocaleString("en-US",{style:"currency",currency:"USD",minimumFractionDigits:n,maximumFractionDigits:n});
const pct=v=>num(v)+"%",pp=v=>num(v)+" pp",step=v=>(v/100)+"%";
const tone=x=>x>0?"up":x<0?"down":"";
const metrics=[
 ["Absolute return",r=>r.return_pct,"%",true],
 ["Change from original", (r,c)=>r.return_pct-c.reference.return_pct," pp",true],
 ["Excess over hold",r=>r.return_pct-r.hold_pct," pp",true],
 ["Interaction across four rules",(_,c)=>c.interaction," pp",true],
 ["Maximum drawdown",r=>r.max_drawdown_pct,"%",false,true],
 ["Fees paid",r=>r.fees_usd,"$",false,true],
 ["Fills per day",r=>r.fills_per_day,""],
 ["Open profit or loss",r=>r.unrealized_usd,"$",true]
];
function node(parent,name,text,cls=""){
 const n=document.createElement(name);
 if(text!=null)n.textContent=text;
 n.className=cls;
 parent.append(n);
 return n;
}
const cells=d.spacings.flatMap(g=>d.targets.map(s=>[g,s]));
const count=d.markets.length*cells.length;
el("intro").textContent=num(count,0)+" settings × 4 rules × 4 scenarios · "+num(d.count,0)+" accounts including cash and hold · "+num(d.fills,0)+" simulated fills";
for(const [value,label] of [
 [d.all.paired.dominates_singles,"Combined beats each single rule with no higher drawdown"],
 [d.all.arms.combined.positive,"Combined makes money after fees"],
 [d.all.combined_intersections.positive.dominates_singles,"Combined clears the first two tests together"],
 [d.passes.passes,"Combined passes the standard screen"]
]){
 const div=node(el("totals"),"div");
 node(div,"dt",label);
 node(div,"dd",value+" / "+num(count,0));
}
for (const [file,sha] of Object.entries(d.hashes)) node(el("digests"),"p",file+" · "+sha);
d.markets.forEach(u=>market.add(new Option(title(u),u)));
d.arms.forEach(a=>arm.add(new Option(names[a],a)));
metrics.forEach(([name],i)=>metric.add(new Option(name,i)));
market.value="BCH"; arm.value="combined";
const grid=el("grid"),headers=node(grid.tHead,"tr"),buttons=[];
node(headers,"th","Bid ↓ Sell →");
d.targets.forEach(s=>node(headers,"th",step(s)).scope="col");
let active=0,batch=[];
for(const g of d.spacings){
 const tr=node(grid.tBodies[0],"tr");
 node(tr,"th",step(g)).scope="row";
 for(const s of d.targets){
   const b=node(node(tr,"td"),"button"),i=buttons.length;
   b.onclick=()=>select(i);
   b.onkeydown=e=>{
     const n=d.targets.length,x=i%n;
     const next={ArrowRight:x===n-1?i:i+1,ArrowLeft:x?i-1:i,ArrowDown:i+n,ArrowUp:i-n,Home:i-x,End:i-x+n-1}[e.key];
     if(next==null)return;
     e.preventDefault();
     if(buttons[next]){select(next);buttons[next].focus()}
   };
   buttons.push(b);
 }
}
const find=(g,s)=>cells.findIndex(([x,y])=>x===g&&y===s);
for(const [u,g,s] of d.fixed){
 const jump=node(el("fixed"),"button",u+" · "+step(g)+" / "+step(s));
 jump.onclick=()=>{market.value=u;draw(find(g,s));buttons[active].focus()};
}
const gates={fresh:"stale mark",gain:"cash",hold:"hold",drawdown:"drawdown",cycles:"cycle count",years:"positive years",neighbors:"adjacent settings"};
function select(i){
 buttons[active].setAttribute("aria-pressed","false");
 buttons[active].tabIndex=-1;
 active=i;
 const b=buttons[i],box=grid.parentElement;
 b.setAttribute("aria-pressed","true");
 b.tabIndex=0;
 const x=b.getBoundingClientRect(),frame=box.getBoundingClientRect();
 if(x.left<frame.left+94||x.right>frame.right)box.scrollLeft+=x.left-frame.left-frame.width/2+x.width/2;
 const c=batch[i],r=c[arm.value],[g,s]=cells[i];
 el("choice").textContent=title(market.value)+" · "+step(g)+" spacing · "+step(s)+" sell target";
 el("cash").textContent="Cash $2,500.00 · Matched hold "+pct(r.hold_pct)+" · Equity includes unsold coins at the closing mark.";
 const table=el("compare").tBodies[0];
 table.replaceChildren();
 for(const key of d.arms){
   const a=c[key],tr=node(table,"tr",null,key===arm.value?"selected":"");
   node(tr,"th",names[key]).scope="row";
   node(tr,"td",usd(a.equity_usd));
   node(tr,"td",pct(a.return_pct),tone(a.return_pct));
   for(const control of [c.reference.return_pct,a.hold_pct]){
     const delta=a.return_pct-control;
     node(tr,"td",pp(delta),tone(delta));
   }
   for(const value of [pct(a.max_drawdown_pct),usd(a.fees_usd),num(a.fills,0),num(a.fills_per_day,3),num(a.cycles,0)])node(tr,"td",value);
 }
 el("inventory").textContent=names[arm.value]+" · Realized P&L "+usd(r.realized_usd)+" · Open P&L "+usd(r.unrealized_usd)+
    " · Equity after inventory discount "+usd(r.haircut_usd)+" · Peak fee tier "+r.peak_tier;
 const better=c.reference.return_pct<c.combined.return_pct;
 el("contrast").textContent="Interaction "+pp(c.interaction)+" · Combined "+pct(c.combined.return_pct)+
    (better&&c.combined.return_pct<0?" (a smaller loss than the original grid)":"")+
    " · "+(c.singles?"Beats both single rules without higher drawdown.":"Does not beat both single rules without higher drawdown.")+
    (c.singles?(c.all?" Also clears that test against the original.":" Falls short against the original."):"");
 const reasons=d.failures[[period.value,c.id,arm.value].join("/")];
 el("screen").textContent=names[arm.value]+" · "+(reasons?"Failed":"Passed")+" the standard screen for this period across both models";
 el("reasons").textContent=["base","stress"].map(m=>{
    const missed=reasons.split(",").filter(q=>q.startsWith(m+"_")).map(q=>gates[q.split("_")[1]]);
    return (m==="base"?"Base":"Stress")+" missed "+(missed.length?missed.join(", "):"no checks");
 }).join(" · ");
}
function draw(i){
 const u=market.value,periodKey=period.value+"/"+model.value+"/";
 batch=cells.map(([g,s])=>{
   const id=u+"-g"+g+"-s"+s;
   const [values,interaction,singles,all]=d.groups[periodKey+id];
   const cell={id,interaction,singles,all};
   d.arms.forEach((a,n)=>cell[a]=Object.fromEntries(d.fields.map((k,j)=>[k,values[n][j]])));
   return cell;
 });
 metric.options[1].disabled=arm.value==="reference";
 if(metric.selectedOptions[0].disabled)metric.value="0";
 const [name,measure,unit,signed,risk]=metrics[metric.value];
 const values=batch.map(c=>measure(c[arm.value],c)),max=Math.max(...values.map(Math.abs));
 const format=(v,short=false)=>unit==="$"?usd(v,short?0:2):num(v,short&&Math.abs(v)>=1?1:2)+unit;
 const color=x=>{
    const end=x<0||risk?[248,168,128]:signed?[99,203,183]:[133,186,235];
    return "rgb("+end.map(a=>Math.round(246+(a-246)*Math.abs(x))).join(",")+")";
 };
 el("low").textContent=format(signed&&max?-max:0);
 el("high").textContent=format(max);
 el("scale").style.background=max?"linear-gradient(to right,"+(signed?color(-1)+",":"")+color(0)+","+color(1)+")":color(0);
 el("title").textContent=title(u)+" · "+(metric.value==="3"?"":names[arm.value]+" · ")+name;
 const subset=batch.map(c=>c[arm.value]);
 const gains=subset.filter(r=>r.return_pct>0).length;
 const above=batch.filter(c=>c[arm.value].return_pct>c.reference.return_pct).length;
 el("summary").textContent=names[arm.value]+" · "+gains+" of 96 gained after fees. "+
    (arm.value==="reference"?"":above+" beat the original grid. ")+subset.filter(r=>r.return_pct>Math.max(r.hold_pct,0)).length+" beat both cash and holding.";
 buttons.forEach((b,n)=>{
    const v=values[n],[g,s]=cells[n];
    const marked=d.fixed.some(([a,y,x])=>a===u&&y===g&&x===s);
    b.classList.toggle("fixed",marked);
    b.tabIndex=-1;
    b.setAttribute("aria-pressed","false");
    b.textContent=format(v,true);
    b.style.background=color(max?v/max:0);
    b.title=step(g)+" spacing, "+step(s)+" target, "+name+" "+format(v)+(marked?", fixed setting":"");
    b.setAttribute("aria-label",b.title);
 });
 select(i);
}
for(const c of [period,market,model,arm,metric])c.onchange=()=>draw(active);
draw(find(100,100));
</script>
</body></html>
"""


if __name__ == "__main__":
    main()
