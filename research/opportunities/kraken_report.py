"""Render a self-contained view from the same account model as the study."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path


def write_report(study: dict, simulate: Callable, path: Path) -> None:
    # Precompute the menu so the browser never implements its own fee model.
    paths = {}
    for rounds in (1, 2, 3, 5):
        for pct in (10, 25, 50, 100):
            for role in ("taker", "maker"):
                key = f"{rounds}x{pct}pct"
                path_rows = []
                for day in (1, 3, 7, 15, 30, 45, 60, 90):
                    row = simulate(rounds, pct / 100, role, day)
                    if (
                        day == 30
                        and round(row["end"], 6)
                        != study["flat_30_days"][key][role]["end"]
                    ):
                        raise ValueError("calculator drift")
                    path_rows.append(
                        [day, row["tier"], row["volume"], row["fees"], row["end"]]
                    )
                paths[f"{rounds}-{pct}-{role}"] = path_rows
    data = {
        "paths": paths,
        "schedule": study["schedule"],
        "primary": study["scenarios"]["evaluation"],
        "secondary": study["exploratory"]["evaluation"],
    }
    with path.open("x", encoding="utf-8") as out:
        out.write(
            HTML.replace(
                "STUDY_DATA", json.dumps(data, allow_nan=False).replace("<", r"\u003c")
            )
        )


HTML = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>What does a $2,500 Kraken account pay?</title>
<style>
*{box-sizing:border-box}body{background:#f3f4f8;color:#18192b;font:16px/1.5 -apple-system,BlinkMacSystemFont,Arial,sans-serif;margin:0;font-variant-numeric:tabular-nums}
main{width:min(100% - 32px,1010px);margin:40px auto 96px}
h1{font-size:clamp(34px,5vw,56px);letter-spacing:-.047em;line-height:1.06;max-width:760px;margin:18px 0}
h2{font-size:24px;letter-spacing:-.025em;margin:0 0 10px}p{max-width:80ch;color:#474961;margin:10px 0}
header>span{color:#5030a8;font-weight:700;font-size:13px;letter-spacing:.12em;text-transform:uppercase}
section{background:white;border:1px solid #dedfea;border-radius:22px;padding:clamp(16px,3vw,32px);margin-top:24px;box-shadow:0 6px 14px #23234b05}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:16px;margin:18px 0}
label{font-size:14px;font-weight:600}select{font:inherit;font-size:16px;padding:10px;width:100%;border-radius:10px;border:1px solid #8b8da6;color:#171a32;background:#fff;margin-top:4px;min-height:44px}
.kpi{color:white;background:#252140;padding:20px;border-radius:14px}
.kpi b{display:block;font-size:26px}.kpi span{color:#dcd8ff;font-size:14px}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;white-space:nowrap;text-align:right;font-size:15px}
th,td{padding:10px;border-bottom:1px solid #e1e2eb}th:first-child,td:first-child{text-align:left}
thead{font-size:13px;color:#545570}tr.focus{background:#efebff;color:#46249b;font-weight:600}
td.loss{color:#a2252b}td.gain{color:#00604d}td.bar{min-width:160px;background:linear-gradient(90deg,#fff0ea var(--width),transparent var(--width))}
small{display:block;color:#565773;font-size:14px;margin-top:12px}
a{color:#46249b;word-break:break-word}summary{cursor:pointer;color:#46249b;padding:12px 0;font-weight:600}
:focus-visible{outline:3px solid #5045df;outline-offset:2px}
@media(max-width:510px){main{margin-top:24px}.grid{grid-template-columns:1fr 1fr}.grid label:first-child{grid-column:span 2}.kpi{gap:12px;padding:14px}.kpi b{font-size:22px}td,th{padding:8px}}
</style>
<main>
<header><span>Paper study · 18 December 2026 · USD spot</span>
<h1>What does a $2,500 Kraken account pay?</h1>
<p>Kraken+ covers up to $10,000 of eligible app and web volume per month. Spreads still apply. Kraken Pro and API trades pay separate fees, starting here at 0.40% maker and 0.80% taker.</p></header>
<section>
<h2>Kraken Pro fee calculator</h2>
<p>Keep prices flat to isolate the cost of trading. Each round trip buys and sells once. As fees reduce cash, the next trade gets smaller.</p>
<div class="grid">
<label>Round trips each day<select id="rounds"><option>1</option><option>2</option><option selected>3</option><option>5</option></select></label>
<label>Equity per buy<select id="size"><option value="10">10%</option><option value="25" selected>25%</option><option value="50">50%</option><option value="100">100%</option></select></label>
<label>Fee assumption<select id="role"><option value="taker">Taker</option><option value="maker">Maker</option></select></label>
</div>
<div class="grid kpi" id="kpi" aria-live="polite"></div>
<div class="scroll" tabindex="0" role="region" aria-label="Account checkpoints"><table>
<thead><tr><th>Day</th><th>Trailing 30 days</th><th>Tier</th><th>Maker / taker</th><th>Fees to date</th><th>Cash left</th></tr></thead>
<tbody id="path"></tbody></table></div>
<small>Each tier applies to the next fill at that checkpoint. Both sides count. No previous volume, other balances, spread, price moves or slippage. A maker fill requires resting liquidity and may never happen. The simulation assumes full fills.</small>
<details><summary>Show all 17 Kraken Pro tiers</summary>
<div class="scroll" tabindex="0" role="region" aria-label="Spot schedule"><table><thead><tr><th>Tier</th><th>30-day spot volume</th><th>Or eligible assets</th><th>Maker / taker</th></tr></thead><tbody id="schedule"></tbody></table></div></details>
</section>
<section><h2>What happened on Kraken prices?</h2>
<p>January 1, 2025 through December 17, 2026 · BTC, ETH and SOL. Each rule starts independently at $2,500. All eight lost money with dynamic taker fees and 0.05% execution cost per side. Cash held its $2,500.</p>
<div class="scroll" tabindex="0" role="region" aria-label="Historical rules"><table>
<thead><tr><th>Rule</th><th>Fills</th><th>Fees</th><th>Drawdown</th><th>Final cash</th><th>Return</th></tr></thead>
<tbody id="primary"></tbody></table></div>
<small>Shelter ranked first in 2022–24. It held a resilient coin after a Bitcoin drop. It completed only five round trips in this later period. These results include liquidation. The calculator controls above apply only to the flat-price example.</small>
</section>
<section><h2>How much does the Kraken+ spread matter?</h2>
<p>Six follow-up rules on the same dates. The first two risk 2% of equity per buy three times daily. The others allow one new signal per month. The model starts a fresh $10,000 allowance on the first of each month. Actual quotes are unknown.</p>
<label>Assumed cost each way<select id="spread"><option value="10">0.10%</option><option value="25">0.25%</option><option value="50" selected>0.50%</option><option value="100">1.00%</option></select></label>
<div class="scroll" tabindex="0" role="region" aria-label="Subscription sensitivity"><table>
<thead><tr><th>Rule</th><th>Round trips</th><th>Pro taker</th><th>App return</th><th>App balance</th></tr></thead><tbody id="secondary"></tbody></table></div>
<small>These exploratory rules were developed after reviewing the first eight. The app model excludes existing subscription cost and assumes prefunded USD. No account information or live orders were used.</small>
</section>
<footer><p>Official terms</p>
<a href="https://www.kraken.com/pro/fees">https://www.kraken.com/pro/fees</a><br>
<a href="https://www.kraken.com/app/kraken-plus">https://www.kraken.com/app/kraken-plus</a></footer>
</main>
<script>
const data=STUDY_DATA;
const el=id=>document.getElementById(id);
const usd=n=>n.toLocaleString('en-US',{style:'currency',currency:'USD'});
const pct=x=>x.toFixed(2)+'%';
const fees=s=>pct(s.maker_bp/100)+' / '+pct(s.taker_bp/100);
const row=(cells,cls='')=>'<tr class="'+cls+'">'+cells.map(c=>'<td>'+c+'</td>').join('')+'</tr>';
function render(){
 const view=data.paths[[el('rounds').value,el('size').value,el('role').value].join('-')];
 const [,tier,,cost,left]=view[4];
 el('kpi').innerHTML=[['First buy budget',usd(2500*el('size').value/100)],['Day 30 tier',tier],['30-day fees',usd(cost)],['Cash at day 30',usd(left)]].map(([label,x])=>'<div><span>'+label+'</span><b>'+x+'</b></div>').join('');
 el('path').innerHTML=view.map(([day,level,volume,fee,cash])=>row([day,usd(volume),level,fees(data.schedule[level-1]),usd(fee),usd(cash)],day===30?'focus':'')).join('');
 el('schedule').innerHTML=data.schedule.map(s=>row([s.tier,usd(s.spot_usd),s.assets_usd?usd(s.assets_usd):'—',fees(s)],s.tier===tier?'focus':'')).join('');
}
function spread(){
 const values=data.secondary['app'+el('spread').value];
 const titles={small_chase:'Small chase',small_fade:'Small fade',flush:'Flush',staircase:'Staircase',repair:'Repair',catch_up:'Catch-up'};
 el('secondary').innerHTML=Object.entries(titles).map(([key,label])=>{
 const v=values[key];
 return row([label,v.trips,pct(data.secondary.pro[key].return_pct),pct(v.return_pct),usd(v.end??2500*(1+v.return_pct/100))]);
 }).join('');
}
const names={shelter:'Shelter',band:'Band',breadth:'Breadth',release:'Release',relay:'Relay',recoil:'Recoil',fade:'Fade',chase:'Chase'};
el('primary').innerHTML=Object.entries(names).map(([key,label])=>{
 const v=data.primary[key];
 return row([label,v.fills,usd(v.fees),pct(v.drawdown_pct),usd(v.end),pct(v.return_pct)]);
}).join('');
[...el('primary').rows].forEach(r=>{
 const cell=r.cells[5];
 cell.className='bar loss';
 cell.style.setProperty('--width',Math.abs(parseFloat(cell.textContent))+'%');
});
for(const id of ['rounds','size','role'])el(id).addEventListener('change',render);
el('spread').addEventListener('change',spread);
render(); spread();
</script></html>"""
