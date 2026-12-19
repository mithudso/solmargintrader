"""Offline interactive comparisons for the six Kraken follow-up experiments."""

from __future__ import annotations

import json

# Store each observation once. The browser needs just one 8 by 12 slice at a time.
_VALUES = [
    "return_pct",
    "hold_pct",
    "delta_pp",
    "max_drawdown_pct",
    "fees_usd",
    "realized_usd",
    "unrealized_usd",
    "fills_per_day",
    "cycles",
    "equity_usd",
    "full_hours",
    "trapped_usd",
    "inventory_usd",
    "peak_tier",
    "hold_usd",
]


def render(rows: list[dict]) -> str:
    """Group matched observations for instant lookups in a standalone local file."""
    spacings = sorted({r["spacing_bp"] for r in rows})
    targets = sorted({r["target_bp"] for r in rows})
    groups: dict[str, list] = {}
    for row in rows:
        key = "/".join(row[k] for k in ("window", "model", "universe", "variant"))
        if key not in groups:
            groups[key] = [None] * (len(spacings) * len(targets))
        i = spacings.index(row["spacing_bp"]) * len(targets) + targets.index(
            row["target_bp"]
        )
        if groups[key][i] is not None:
            raise ValueError(f"duplicate follow-up cell {key} at {i}")
        groups[key][i] = [row[k] for k in _VALUES]
    if not groups or any(None in group for group in groups.values()):
        raise ValueError("incomplete follow-up heatmap")
    payload = json.dumps(
        [spacings, targets, _VALUES, groups], allow_nan=False, separators=(",", ":")
    )
    return _HTML.replace("__OBSERVATIONS__", payload.replace("<", r"\u003c"))


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Kraken spot · Six grid experiments</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#edf2f6;font:15px/1.4 system-ui,sans-serif;color:#143349;font-variant-numeric:tabular-nums}
main{max-width:1380px;margin:auto;padding:clamp(10px,2.8vw,36px)}
h1,h2,p,dl,dd{margin:0}h1{font-size:clamp(26px,3vw,36px);letter-spacing:-.04em}h2{font-size:18px}
header{padding:20px 24px;border-radius:16px 16px 0 0;background:#113348;color:#fff}
header strong{font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#8be4d7}
header p{color:#d6e6ef}
section,.panel{margin-top:14px;border:1px solid #cddbe2;background:#fff;border-radius:16px;padding:18px}
.panel{margin:0;border-radius:0 0 16px 16px}
label,dt,.note,th,footer{font-size:13px;color:#455e70}label{font-weight:650}
button,select{font:inherit;color:inherit;cursor:pointer;background:white;border-radius:7px}
button{border:none;padding:0}select{display:block;margin-top:4px;color:#123349;border:1px solid #a9bac5;width:100%;padding:8px 6px}
select:disabled{opacity:1;background:#f0f5f8;cursor:default}
:focus-visible{outline:3px solid #4530be;outline-offset:2px}
.filters,dl{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}
.filters{grid-template-columns:1.3fr 1.1fr 1.05fr .75fr 1.2fr}
#rule{margin-top:12px}
.flex{display:flex;gap:6px 20px;align-items:center;justify-content:space-between;flex-wrap:wrap}
#legend{display:flex;gap:7px;align-items:center}
#band{width:94px;height:10px;border-radius:5px}
.scroll{overflow-x:auto;padding:5px 2px;margin:4px -4px;scroll-padding-inline-start:110px}
table{width:100%;border-spacing:4px;text-align:center;min-width:990px}
#map{table-layout:fixed}
th:first-child{position:sticky;left:0;background:white;z-index:1}
td{padding:0}
#map button{width:100%;height:40px;position:relative;font-size:13px;font-weight:630}
button[aria-pressed=true],#map button:hover{box-shadow:inset 0 0 0 3px #143249}
#map button[data-origin]:after{position:absolute;right:3px;top:3px;content:"";width:8px;height:8px;border-radius:100%;background:#511e9c}
#prior{padding:10px 0 0;color:#47218e}
#prior button{padding:5px 8px;margin:3px 4px;border:1px solid #b9a3d8;font-size:13px}
dl{margin:12px 0}dl div{padding:9px 12px;background:#eef4f7;border-radius:9px}
dd{font-size:19px;font-weight:670;overflow-wrap:anywhere}
#exposure{padding:9px 12px;color:#79421a;background:#fff2d8;border-radius:8px;margin-bottom:12px}
#compare{border-spacing:0;text-align:right;font-size:14px;min-width:940px}
#compare td,#compare th{padding:6px;border-bottom:1px solid #dfe8ed}
#compare th:first-child{text-align:left}#compare button{padding:4px 8px;background:#eaf1f5;color:#123c52}
#compare tr.current>*{background:#e7f7f4}
.up{color:#04624f}.down{color:#a23917}
footer{padding:15px 5px}
@media(max-width:840px){.filters,dl{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
section,.panel{padding:12px}dd{font-size:17px}.filters label:first-child{grid-column:1/-1}}
</style>
</head>
<body>
<main>
<header><strong>Kraken spot · Historical simulation</strong>
<h1>Six grid experiments</h1>
<p>$2,500 per account · Maker-only orders · Descriptive comparisons on previously studied periods</p></header>
<noscript>This offline report needs JavaScript to display its embedded observations.</noscript>
<div class="panel">
<div class="filters">
<label>Experiment<select id="variant"></select></label>
<label>USD market<select id="market"></select></label>
<label>Period<select id="period"><option value="evaluation">Jan 2025 – Sep 2026</option>
<option value="development">Jan 2022 – Dec 2024</option></select></label>
<label>Fill model<select id="model"><option value="base">Base</option><option value="stress">Stress</option></select></label>
<label>Heatmap metric<select id="metric"></select></label>
</div>
<p id="rule"></p><p id="basis" class="note"></p>
</div>
<section>
<div class="flex"><h2 id="heading"></h2>
<span id="legend" class="note"><span id="low"></span><i id="band"></i><span id="high"></span></span></div>
<p id="summary"></p>
<div class="scroll">
<table id="map" aria-labelledby="heading" aria-describedby="keys"><thead></thead><tbody></tbody></table>
</div>
<p id="keys" class="note">Rows show bid spacing. Columns show sell targets. Choose a cell or use the arrow keys. Color intensity scales to this view.</p>
<div id="prior" hidden><b>● Earlier settings by source</b></div>
</section>
<section>
<h2 id="selection"></h2>
<dl id="stats" aria-live="polite" aria-atomic="true"></dl>
<p id="exposure"></p>
<h2>Same spacing and target across experiments</h2>
<p class="note" id="scope"></p>
<div class="scroll"><table id="compare" aria-label="Matched grid and hold returns">
<thead><tr><th>Choose a treatment</th><th>Reserve</th><th>Return</th><th>Change</th><th>Hold</th><th>Over hold</th>
<th>Drawdown</th><th>Fees</th><th>Fills/day</th><th>Cycles</th></tr></thead>
<tbody></tbody></table></div>
<p class="note">Change and excess over hold are in percentage points (pp). Hold uses the same market, reserve, period and fill model as its row. Cash earns zero.</p>
</section>
<footer>Open inventory is marked at the closing price. No forced sale is assumed. Each model estimates fills from hourly candles, which cannot establish queue priority.
The five earlier settings were selected after examining historical returns. These comparisons cannot establish future profitability.</footer>
</main>
<script type="module">
const [spacings,targets,fields,groups]=__OBSERVATIONS__;
const el=id=>document.getElementById(id);
const variant=el("variant"), market=el("market"), period=el("period"), model=el("model"), metric=el("metric");
const experiments={
 reference:["Original grid","Three fixed bid levels per asset with 10% of starting cash in reserve."],
 inventory:["1 · Inventory sizing","Use two thirds of the available bid budget with one occupied slot and one third with two."],
 trend:["2 · Trend filter","Allow new bids only when the last close is above the mean of the last 168 hourly closes."],
 volatility:["3 · Volatility spacing","Set the gap using 1.5 times the standard deviation of 24 hourly returns, bounded by the selected spacing and three times that spacing."],
 pool:["4 · Residual pooling","Free slots by moving subminimum lots into a shared sale pool per coin. Their cost continues to count against bid capacity."],
 cash20:["5 · 20% reserve"],cash40:["5 · 40% reserve"],cash60:["5 · 60% reserve"],cash80:["5 · 80% reserve"],
 specialist:["6 · BCH + LINK","Split one account equally across BCH and LINK. Dots identify five settings from the earlier single-coin study."]
};
const prior=[[25,500,"BCH"],[150,500,"BCH"],[200,125,"BCH"],[200,150,"BCH"],[200,300,"LINK"]];
const metrics=[
 ["Return",r=>r.return_pct,"%",true],
 ["Change from reference",r=>r.delta_pp," pp",true],
 ["Excess over hold",r=>r.return_pct-r.hold_pct," pp",true],
 ["Maximum drawdown",r=>r.max_drawdown_pct,"%",false,true],
 ["Fees",r=>r.fees_usd,"$",false,true],
 ["Unrealized P&L",r=>r.unrealized_usd,"$",true],
 ["Cost held over 30 days",r=>r.trapped_usd,"$",false,true],
 ["Fills per day",r=>r.fills_per_day,""],
 ["Completed cycles",r=>r.cycles,"×"],
 ["Hours with all slots full",r=>r.full_hours," h",false,true]
];
const num=(v,n=2)=>v.toLocaleString("en-US",{maximumFractionDigits:n,minimumFractionDigits:n});
const cash=(v,n=2)=>v.toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:n,minimumFractionDigits:n});
const pct=v=>num(v)+"%", pp=v=>num(v)+" pp", gap=v=>(v/100)+"%";
const duo="specialist";
const reserve=v=>v.startsWith("cash")?Number(v.slice(4)):10;
const title=u=>({duo:"BCH + LINK",broad:"Nine coins",majors:"BTC + ETH + SOL"}[u]||u+"/USD");
const label=i=>gap(spacings[Math.floor(i/targets.length)])+" / "+gap(targets[i%targets.length]);
const origin=i=>prior.find(([g,s])=>spacings.indexOf(g)*targets.length+targets.indexOf(s)===i)?.[2];
const tone=x=>x>0?"up":x<0?"down":"";
function node(parent,name,text,cls=""){
 const child=document.createElement(name);
 if(text!=null) child.textContent=text;
 child.className=cls;
 parent.append(child);
 return child;
}
function get(v,u,i){
 const a=groups[[period.value,model.value,u,v].join("/")][i];
 return Object.fromEntries(fields.map((key,j)=>[key,a[j]]));
}
const grid=el("map"), head=node(grid.tHead,"tr");
node(head,"th","Bid ↓ Sell →");
targets.forEach(x=>node(head,"th",gap(x)).scope="col");
const buttons=[];
for(const y of spacings){
 const tr=node(grid.tBodies[0],"tr");
 node(tr,"th",gap(y)).scope="row";
 for(const x of targets){
   const i=buttons.length, b=node(node(tr,"td"),"button");
   b.onclick=()=>select(i);
   b.onkeydown=e=>{
     const n=targets.length,col=i%n;
     const j={ArrowRight:col<n-1?i+1:i,ArrowLeft:col?i-1:i,ArrowDown:i+n,ArrowUp:i-n,Home:i-col,End:i-col+n-1}[e.key];
     if(j==null) return;
     e.preventDefault();
     if(buttons[j]){select(j);buttons[j].focus()}
   };
   buttons.push(b);
 }
}
for(const [v,[name]] of Object.entries(experiments)) variant.add(new Option(name,v));
for(const u of ["BTC","ETH","SOL","ADA","BCH","DOT","LINK","LTC","XRP","majors","broad","duo"])
 market.add(new Option(title(u),u));
metrics.forEach(([name],i)=>metric.add(new Option(name,i)));
variant.value="inventory";
market.value="BCH";
metric.value="1";
let current=spacings.indexOf(100)*targets.length+targets.indexOf(100), previous=market.value, slice=[];
for(const [g,s,coin] of prior){
 const i=spacings.indexOf(g)*targets.length+targets.indexOf(s);
 node(el("prior"),"button",coin+" · "+label(i)).onclick=()=>{select(i);buttons[i].focus()};
}
function select(i){
 const v=variant.value,u=market.value,r=slice[i];
 buttons[current].setAttribute("aria-pressed","false");
 buttons[current].tabIndex=-1;
 current=i;
 const b=buttons[i];
 b.tabIndex=0;
 b.setAttribute("aria-pressed","true");
 const cell=b.getBoundingClientRect(),frame=grid.parentElement.getBoundingClientRect();
 if(cell.left<frame.left+94||cell.right>frame.right) grid.parentElement.scrollLeft+=cell.left-frame.left-frame.width/2+cell.width/2;
 const base=v===duo?(get("reference","BCH",i).return_pct+get("reference","LINK",i).return_pct)/2:get("reference",u,i).return_pct;
 el("selection").textContent=title(u)+" · "+label(i)+" spacing / target"+(v===duo&&origin(i)?" · Prior "+origin(i)+" setting":"");
 const stats=el("stats");
 stats.replaceChildren();
 for(const [key,val,sign] of [
   ["Ending equity",cash(r.equity_usd)],["Return",pct(r.return_pct),r.return_pct],
   [v===duo?"Mean reference":"Original grid",pct(base)],["Change",pp(r.delta_pp),r.delta_pp],
   ["Matched hold",cash(r.hold_usd)],["Inventory at close",cash(r.inventory_usd)],
   ["Held over 30 days",cash(r.trapped_usd)],["All slots full",num(r.full_hours,0)+" h"],
   ["Highest fee tier",String(r.peak_tier)],["Drawdown",pct(r.max_drawdown_pct)]
 ]){
   const box=node(stats,"div");
   node(box,"dt",key);
   node(box,"dd",val,tone(sign));
 }
 el("exposure").textContent="Realized P&L "+cash(r.realized_usd)+" · Open P&L "+cash(r.unrealized_usd)+
   " · Fees paid "+cash(r.fees_usd)+" · "+num(r.fills_per_day,3)+" fills/day · "+num(r.cycles,0)+" completed cycles";
 el("scope").textContent=v===duo?"Compare the two-coin account with its separate single-coin grids at these parameters.":
   "The first nine rows use "+title(u)+". The final row always uses BCH + LINK and their own two-coin reference.";
 const table=el("compare").tBodies[0];
 table.replaceChildren();
 const options=v===duo?[["reference","BCH"],["reference","LINK"],[duo,"duo"]]:
   Object.keys(experiments).map(key=>[key,key===duo?"duo":u]);
 for(const [key,coin] of options){
   const row=get(key,coin,i),active=key===v;
   const tr=node(table,"tr",null,active?"current":"");
   const button=node(node(tr,"th"),"button",v===duo&&key!==duo?coin+" grid":experiments[key][0]);
   button.setAttribute("aria-pressed",String(active));
   button.onclick=()=>{
     if(key!==duo) previous=coin;
     variant.value=key;
     draw();
     buttons[current].focus();
   };
   node(tr,"td",reserve(key)+"%");
   node(tr,"td",pct(row.return_pct),tone(row.return_pct));
   node(tr,"td",key==="reference"?"—":pp(row.delta_pp),tone(row.delta_pp));
   node(tr,"td",pct(row.hold_pct));
   const excess=row.return_pct-row.hold_pct;
   node(tr,"td",pp(excess),tone(excess));
   for(const val of [pct(row.max_drawdown_pct),cash(row.fees_usd),num(row.fills_per_day,3),num(row.cycles,0)]) node(tr,"td",val);
 }
}
function draw(){
 const v=variant.value,pair=v===duo;
 if(!pair&&market.value!=="duo") previous=market.value;
 market.value=pair?"duo":previous;
 const u=market.value;
 el("prior").hidden=!pair;
 metric.options[1].disabled=v==="reference";
 if(metric.selectedOptions[0].disabled) metric.value="0";
 const [name,f,unit,signed,risk]=metrics[metric.value];
 slice=buttons.map((_,i)=>get(v,u,i));
 const values=slice.map(f),max=Math.max(...values.map(Math.abs));
 function format(x,short=false){
   if(unit==="$") return cash(x,short?0:2);
   if(unit==="×"||unit===" h") return num(x,0)+(unit==="×"?"":unit);
   return num(x,short&&Math.abs(x)>=1?1:2)+unit;
 }
 function color(x){
   const end=x<0||risk?[247,167,132]:signed?[103,205,183]:[130,185,237];
   return "rgb("+end.map(a=>Math.round(246+(a-246)*Math.abs(x))).join(",")+")";
 }
 el("heading").textContent=name+" · "+title(u);
 el("low").textContent=format(signed&&max?-max:0);
 el("high").textContent=format(max);
 el("band").style.background=max?"linear-gradient(to right,"+(signed?color(-1)+",":"")+color(0)+","+color(1)+")":color(0);
 el("rule").textContent=experiments[v][1]||"Set aside "+cash(reserve(v)*25,0)+" and allocate the remaining "+cash(2500-reserve(v)*25,0)+" to the grid and its matched hold control.";
 el("basis").textContent=(model.value==="base"?"Base · More than 5 bp through each limit, up to a full leg. ":"Stress · More than 20 bp through, up to half an original leg. ")+
   (pair?"Change uses the mean return of separate BCH and LINK grids.":"Change uses the original 10% reserve grid on the same market.")+
   (u==="broad"?" Basket includes BTC, ETH, SOL, ADA, BCH, DOT, LINK, LTC and XRP.":"");
 const improved=slice.filter(r=>r.delta_pp>0).length,beat=slice.filter(r=>r.return_pct>Math.max(0,r.hold_pct)).length;
 el("summary").textContent=(v==="reference"?"":improved+" of "+slice.length+" improved on the reference. ")+beat+" of "+slice.length+" beat cash and matched hold at the close.";
 buttons.forEach((b,i)=>{
   const source=pair&&origin(i);
   if(source) b.dataset.origin=source;
   else delete b.dataset.origin;
   b.textContent=format(values[i],true);
   b.title=label(i)+" spacing / target · "+name+" "+format(values[i])+(source?" · Earlier "+source+" setting":"");
   b.setAttribute("aria-label",b.title);
   b.setAttribute("aria-pressed","false");
   b.tabIndex=-1;
   b.style.background=color(max?values[i]/max:0);
 });
 select(current);
}
market.onchange=()=>{
 if(market.value==="duo") variant.value=duo;
 else if(variant.value===duo) variant.value="reference";
 draw();
};
for(const control of [variant,period,model,metric]) control.onchange=draw;
draw();
</script>
</body></html>
"""
