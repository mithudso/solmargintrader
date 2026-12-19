"""Self-contained heatmaps and marked-account comparisons for the Kraken grid replay."""

from __future__ import annotations

import json

# Restrict the export to display fields. Daily series and the audit trail stay separate.
_FIELDS = [
    "window",
    "universe",
    "strategy",
    "model",
    "spacing_bp",
    "target_bp",
    "equity_usd",
    "haircut_usd",
    "max_drawdown_pct",
    "cycles",
    "fills_per_day",
    "fees_usd",
    "cash_usd",
    "open_cost_usd",
    "inventory_usd",
    "realized_usd",
    "unrealized_usd",
    "trapped_usd",
    "oldest_hours",
    "fills",
    "partials",
    "rejections",
    "turnover_usd",
    "days_two_fills",
    "quantity_fill_pct",
    "full_hours",
    "underwater_hours",
    "cycles_per_day",
    "markout_bp",
    "stale_end",
]


def render(rows: list[dict], shortlist: list[str]) -> str:
    """Embed the completed study and its frozen development picks, with no fetches."""
    payload = json.dumps(
        [_FIELDS, [[row[k] for k in _FIELDS] for row in rows], shortlist],
        allow_nan=False,
        separators=(",", ":"),
    )
    return _PAGE.replace("__REPLAY__", payload.replace("<", r"\u003c"))


_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Kraken spot · Maker grid replay</title>
<style>
*{box-sizing:border-box}
body{margin:0;color:#162f42;background:#edf2f5;font:15px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1330px;margin:auto;padding:clamp(12px,3vw,40px)}
h1,h2,p,dl,dd{margin:0}h1{font-size:clamp(26px,4vw,40px);letter-spacing:-.04em}h2{font-size:19px}
header{background:#102f43;color:#fff;padding:22px clamp(16px,3vw,32px);border-radius:20px 20px 0 0}
header p{color:#d9eaf1}header strong{letter-spacing:.14em;text-transform:uppercase;font-size:12px;color:#87e7d2}
section,.filters{padding:20px;background:white;border:1px solid #d5dfe5;border-radius:16px;margin-top:16px}
.filters{border-radius:0 0 16px 16px;margin-top:0}
.selects,.stats,.details{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}
label,small,.note,dt,th{color:#476071;font-size:13px}label{font-weight:650}
select,button{color:inherit;background:white;font:inherit;cursor:pointer}
select{margin-top:5px;border-radius:8px;padding:9px 7px;border:1px solid #acbcc8;width:100%;color:#162f42;font-size:14px}
:focus-visible{outline:3px solid #4141c8;outline-offset:2px}
#context{margin-top:12px}.stats{margin-top:18px}
.stats div{padding:12px 14px;border-radius:10px;background:#f1f5f8}
.stats dd{font-size:clamp(18px,2.2vw,26px);font-weight:700;letter-spacing:-.03em}
.positive{color:#00634f}.negative{color:#a32e10}.warn{color:#824209;background:#fff3d9;padding:8px 12px;border-radius:9px}
.bar{display:flex;gap:8px 20px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.scroll{overflow-x:auto;margin:10px -5px;padding:5px;scroll-padding-inline-start:100px}
table{border-spacing:4px;width:100%;min-width:930px;table-layout:fixed}
th{font-weight:650}th:first-child{background:white;position:sticky;left:0;z-index:1}
td{padding:0}td button{border:0;border-radius:7px;width:100%;height:45px;font-size:13px;font-weight:630}
td button:hover{box-shadow:inset 0 0 0 2px #466481}
td button[aria-pressed=true]{box-shadow:inset 0 0 0 3px #102f43}
.legend{display:inline-flex;align-items:center;gap:8px}
#ramp:not([hidden]){width:96px;height:11px;display:inline-block;border-radius:4px}
#tag{font-size:13px;font-weight:650;color:#145260}
.details{margin:20px 0 10px;gap:15px 28px}
.details div{border-top:1px solid #d5dfe5;padding-top:6px}
.details dd{font-weight:620;font-size:16px}
#inventory{margin-top:14px}
#picks button{border-radius:6px;padding:2px 8px;background:#1d495f;border:1px solid #72c4bc;margin:6px 6px 0 0}
#picks button:focus-visible{outline-color:white}
footer{padding:18px 8px 0}
@media(max-width:850px){
 .selects,.stats,.details{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
 section,.filters{padding:14px}.stats div{padding:8px}.stats dd{font-size:17px}
}
@media(max-width:450px){.selects{grid-template-columns:1fr}section{padding:12px}dd{overflow-wrap:anywhere}}
</style>
</head>
<body><main>
<header>
<strong>Kraken spot &nbsp; / &nbsp; Historical simulation</strong>
<h1>Maker grid replay</h1>
<p>$2,500 starting cash · $250 reserve · Three bids per asset · Hourly post-only orders</p>
<p id="picks"></p>
</header>
<noscript>Enable JavaScript to explore the embedded results offline.</noscript>
<div class="filters">
<div class="selects">
<label>Period<select id="period">
<option value="evaluation">Jan 2025 – Sep 2026</option><option value="development">Jan 2022 – Dec 2024</option>
</select></label>
<label>Market or equal basket<select id="market"></select></label>
<label>Execution model<select id="model">
<option value="base">Base</option><option value="stress">Stress</option><option value="optimistic">Optimistic</option>
</select></label>
<label>Heatmap metric<select id="metric"></select></label>
</div>
<p class="note" id="context"></p>
</div>
<section>
<div class="bar"><h2 id="heading"></h2><span class="legend note"><span id="low"></span><i id="ramp"></i><span id="high"></span></span></div>
<p id="summary"></p>
<div class="scroll">
<table aria-labelledby="heading" aria-describedby="keys"><thead></thead><tbody></tbody></table>
</div>
<div class="bar note"><span id="keys">Choose a cell or use the arrow keys. Rows show bid spacing. Columns show sell targets.</span>
<span>Colors rescale within each view.</span></div>
</section>
<section aria-labelledby="selected">
<div class="bar"><h2 id="selected"></h2><span id="tag"></span></div>
<dl class="stats" aria-live="polite" aria-atomic="true"></dl>
<p class="warn" id="inventory"></p>
<dl class="details"></dl>
<p class="note">Open coins are valued at the last close. The haircut reduces that mark by 1% without a sale.
Both the grid and matched buy-and-hold account pay modeled maker fees. Returns cover the full period.</p>
</section>
<footer class="note">Cash earns zero. The simulation applies the December 18, 2026 Kraken Pro fee schedule to both periods.
Kraken+ does not waive order-book fees. Hourly candles cannot establish queue priority or guarantee a fill.
Both periods have been studied previously. Only settings frozen after development can count toward the evaluation.</footer>
</main>
<script type="module">
const [keys,data,picks]=__REPLAY__;
const rows=data.map(values=>Object.fromEntries(keys.map((key,i)=>[key,values[i]])));
const el=id=>document.getElementById(id);
const period=el("period"),market=el("market"),model=el("model"),metric=el("metric");
const fixed=(x,n=2)=>x.toLocaleString("en-US",{minimumFractionDigits:n,maximumFractionDigits:n});
const usd=x=>x.toLocaleString("en-US",{style:"currency",currency:"USD"});
const pct=x=>fixed(x)+"%", points=x=>fixed(x)+" pp", bp=x=>fixed(x)+" bp";
const count=x=>fixed(x,0), rate=x=>fixed(x,3), hours=x=>count(x)+" h";
const show=(x,f)=>x==null?"—":f(x);
const leg=b=>b/100+"%";
const gridId=r=>r.universe+"-g"+r.spacing_bp+"-s"+r.target_bp;
const nameOf=u=>({majors:"BTC + ETH + SOL",broad:"Nine primary coins",ZEC:"ZEC/USD · sensitivity"}[u]||u+"/USD");
const explain={
 base:"Beyond the limit by more than 5 bp · Up to 100% of each leg · 1% of hourly volume",
 stress:"Beyond the limit by more than 20 bp · Up to 50% of each original leg · 0.1% of hourly volume",
 optimistic:"Strictly through the limit · Up to 100% of each leg · 1% of hourly volume · Diagnostic only"
};
let cash,hold,selected,buttons;
const ret=r=>100*(r.equity_usd/cash-1);
const excess=r=>r.stale_end||hold.stale_end?null:100*(r.equity_usd-hold.equity_usd)/cash;
function compact(v,format){
 if(v==null) return "—";
 if(format===usd) return v.toLocaleString("en-US",{style:"currency",currency:"USD",maximumFractionDigits:0});
 if(format===count) return count(v);
 const suffix=format===pct?"%":format===points?" pp":format===bp?" bp":"";
 return fixed(v,Math.abs(v)<1?2:1)+suffix;
}
const metrics=[
 ["Net return",ret,pct,"signed"],
 ["Excess over hold",excess,points,"signed"],
 ["Return after haircut",r=>100*(r.haircut_usd/cash-1),pct,"signed"],
 ["Maximum drawdown",r=>r.max_drawdown_pct,pct,"risk"],
 ["Open profit or loss",r=>r.unrealized_usd,usd,"signed"],
 ["Fees paid",r=>r.fees_usd,usd,"risk"],
 ["Cost held over 30 days",r=>r.trapped_usd,usd,"risk"],
 ["Fills per day",r=>r.fills_per_day,rate],
 ["Cycles per day",r=>r.cycles_per_day,rate],
 ["Days with 2+ fills",r=>r.days_two_fills,count],
 ["Quantity filled",r=>r.quantity_fill_pct,pct],
 ["One-hour markout",r=>r.markout_bp,bp,"signed"]
];
metrics.forEach(([label],i)=>metric.add(new Option(label,i)));
const universes=[...new Set(rows.filter(r=>r.strategy==="grid").map(r=>r.universe))];
universes.forEach(u=>market.add(new Option(nameOf(u),u)));
const initial=rows.find(r=>r.strategy==="grid"&&gridId(r)===picks[0]);
market.value=initial?.universe??(universes.includes("majors")?"majors":universes[0]);
let spacing=initial?.spacing_bp??100,target=initial?.target_bp??100;
function node(parent,tag,text){
 const child=document.createElement(tag);
 if(text!=null) child.textContent=text;
 parent.append(child);
 return child;
}
function facts(selector,items){
 const list=document.querySelector(selector);
 list.replaceChildren();
 for(const [label,value,format,sign] of items){
   const item=node(list,"div");
   node(item,"dt",label);
   const output=node(item,"dd",show(value,format));
   if(sign && value) output.className=value>0?"positive":"negative";
 }
}
function detail(r,button){
 if(selected){
   selected.tabIndex=-1;
   selected.setAttribute("aria-pressed","false");
 }
 selected=button;
 selected.tabIndex=0;
 selected.setAttribute("aria-pressed","true");
 spacing=r.spacing_bp;
 target=r.target_bp;
 const diagnostic=r.model==="optimistic"||r.universe==="ZEC";
 const frozen=picks.includes(gridId(r));
 el("tag").textContent=diagnostic?"Diagnostic only":frozen?"Frozen development pick":
    r.window==="evaluation"?"Diagnostic only · outside the shortlist":"Development grid";
 el("selected").textContent=nameOf(r.universe)+" · "+leg(spacing)+" spacing / "+leg(target)+" target";
 facts(".stats",[
   ["Ending equity",r.equity_usd,usd],["Net return",ret(r),pct,true],
   ["Matched hold return",hold.stale_end?null:ret(hold),pct,true],
   ["Excess over hold",excess(r),points,true]
 ]);
 el("inventory").textContent=(r.stale_end?"Stale final mark. ":"")+usd(r.inventory_usd)+
   " of ending equity remains in coins. Realized P&L "+usd(r.realized_usd)+
   " · Open P&L "+usd(r.unrealized_usd)+" · Equity after haircut "+usd(r.haircut_usd)+".";
 facts(".details",[
   ["Ending cash",r.cash_usd,usd],["Open cost basis",r.open_cost_usd,usd],
   ["Cost held over 30 days",r.trapped_usd,usd],["Oldest open lot",r.oldest_hours,hours],
   ["Maximum drawdown",r.max_drawdown_pct,pct],["Time underwater",r.underwater_hours,hours],
   ["All slots full",r.full_hours,hours],["Net gain vs. cash",r.equity_usd-cash,usd,true],
   ["Fees paid",r.fees_usd,usd],["Executed volume",r.turnover_usd,usd],
   ["Effective fee",r.turnover_usd?10000*r.fees_usd/r.turnover_usd:null,bp],
   ["One-hour markout",r.markout_bp,bp,true],
   ["Fills",r.fills,count],["Partial fills",r.partials,count],["Rejected orders",r.rejections,count],
   ["Quantity filled",r.quantity_fill_pct,pct],["Completed cycles",r.cycles,count],
   ["Cycles per day",r.cycles_per_day,rate],["Fills per day",r.fills_per_day,rate],
   ["Days with 2+ fills",r.days_two_fills,count]
 ]);
}
function draw(){
 const batch=rows.filter(r=>r.window===period.value&&r.universe===market.value&&r.model===model.value);
 const grid=batch.filter(r=>r.strategy==="grid");
 cash=rows.find(r=>r.window===period.value&&r.strategy==="cash").equity_usd;
 hold=batch.find(r=>r.strategy==="hold");
 const [label,value,format,mode]=metrics[metric.value];
 el("heading").textContent=label+" · "+nameOf(market.value);
 const stale=hold.stale_end||grid.some(r=>r.stale_end);
 const beats=grid.filter(r=>r.equity_usd>cash&&excess(r)>0).length;
 el("summary").textContent=stale?"Stale closing mark. Comparisons suppressed.":
   beats+" of "+grid.length+" settings beat both cash and holding at the closing mark.";
 el("context").textContent=explain[model.value]+(market.value==="ZEC"?" · ZEC has 1,188 missing hours across both periods.":
   market.value==="broad"?" · BTC, ETH, SOL, ADA, BCH, DOT, LINK, LTC and XRP":"");
 const samples=grid.map(value).filter(v=>v!=null);
 const scale=Math.max(0,...samples.map(Math.abs));
 const signed=mode==="signed";
 const color=x=>{
   const end=x<0||mode==="risk"?[246,159,111]:signed?[85,204,179]:[132,186,235];
   const rgb=end.map(v=>Math.round(245+(v-245)*Math.abs(x)));
   return "rgb("+rgb.join(",")+")";
 };
 el("low").textContent=samples.length?format(signed&&scale?-scale:0):"Unavailable";
 el("high").textContent=samples.length?format(scale):"";
 el("ramp").hidden=!scale;
 el("ramp").style.background="linear-gradient(to right,"+(signed?color(-1)+",":"")+color(0)+","+color(1)+")";
 const axis=key=>[...new Set(grid.map(r=>r[key]))].sort((a,b)=>a-b);
 const xs=axis("target_bp"),ys=axis("spacing_bp");
 const head=document.querySelector("thead"),body=document.querySelector("tbody");
 head.replaceChildren();
 body.replaceChildren();
 const titles=node(head,"tr");
 node(titles,"th","Bid ↓ Sell →");
 xs.forEach(x=>node(titles,"th",leg(x)).scope="col");
 buttons=ys.map((y,i)=>{
   const tr=node(body,"tr");
   node(tr,"th",leg(y)).scope="row";
   return xs.map((x,j)=>{
     const r=grid.find(row=>row.spacing_bp===y&&row.target_bp===x);
     const v=value(r);
     const b=node(node(tr,"td"),"button",compact(v,format));
     b.style.background=color(v==null||!scale?0:v/scale);
     b.tabIndex=-1;
     b.setAttribute("aria-pressed","false");
     b.title=leg(y)+" bid spacing, "+leg(x)+" sell target, "+label+" "+show(v,format);
     b.setAttribute("aria-label",b.title);
     b.onclick=()=>detail(r,b);
     b.onkeydown=e=>{
       const move={ArrowLeft:[i,j-1],ArrowRight:[i,j+1],ArrowUp:[i-1,j],ArrowDown:[i+1,j],
                   Home:[i,0],End:[i,xs.length-1]}[e.key];
       if(!move) return;
       e.preventDefault();
       const next=buttons[move[0]]?.[move[1]];
       if(next){next.click();next.focus()}
     };
     return b;
   });
 });
 buttons[Math.max(0,ys.indexOf(spacing))][Math.max(0,xs.indexOf(target))].click();
 const area=document.querySelector(".scroll");
 const cell=selected.getBoundingClientRect(),frame=area.getBoundingClientRect();
 if(cell.left<frame.left+90||cell.right>frame.right){
   area.scrollLeft+=cell.left-frame.left-frame.width/2+cell.width/2;
 }
}
el("picks").textContent=picks.length?"Frozen development shortlist  ":
  "No setting cleared the development screen. All later results are diagnostic.";
for(const id of picks){
 const row=rows.find(r=>r.strategy==="grid"&&gridId(r)===id);
 const jump=node(el("picks"),"button",nameOf(row.universe)+" · "+leg(row.spacing_bp)+" / "+leg(row.target_bp));
 jump.onclick=()=>{
    market.value=row.universe;
    spacing=row.spacing_bp;
    target=row.target_bp;
    draw();
    selected.focus();
 };
}
for(const control of [period,market,model,metric]) control.onchange=draw;
draw();
</script>
</body>
</html>
"""
