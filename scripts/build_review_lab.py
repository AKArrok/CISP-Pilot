"""Embed the synthetic Java scheduling export in a self-contained, offline comparison."""

import argparse
import json
from pathlib import Path


PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>CISP Pilot · 复习排程实验</title>
<style>
*{box-sizing:border-box}
:root{--ink:#152f3c;--muted:#526977;--line:#cfdbdc;--green:#006e60;--pale:#e1f4ed}
body{margin:0;background:#f4f6f4;color:var(--ink);font:15px/1.55 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1020px;margin:auto;padding:22px 26px 38px}
header,.flex,nav,.selector,.days{display:flex;gap:12px;align-items:center;justify-content:space-between}
header{padding-bottom:13px;border-bottom:1px solid var(--line);font-size:13px}
header b{font-size:16px;letter-spacing:.4px}
header b:before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;background:var(--green);margin-right:8px}
header span{color:var(--green);font-weight:600}
h1{font-size:clamp(25px,4vw,37px);margin:22px 0 3px;line-height:1.32}
p{margin:6px 0;color:var(--muted)}
nav{justify-content:flex-start;gap:7px;margin:22px 0 12px;flex-wrap:wrap}
button,summary,input{cursor:pointer}
button{border:1px solid var(--line);border-radius:8px;background:white;color:var(--ink);font:inherit;font-weight:550;min-height:38px;padding:7px 17px}
button[aria-pressed=true]{color:white;background:var(--ink);border-color:var(--ink)}
button:hover{border-color:var(--green)}
button:disabled{opacity:.4;cursor:default}
button:focus-visible,summary:focus-visible,input:focus-visible{outline:3px solid #1a7f98;outline-offset:2px}
article{border:1px solid var(--line);border-radius:16px;overflow:hidden;background:white}
.overview{padding:18px 22px;background:#163747;color:white}
.overview p{color:#d7e7e9;font-size:14px;margin:0 0 12px}
dl{display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:12px;margin:0}
dt{font-size:13px;color:#dcf2ef}
dd{font-size:clamp(20px,3vw,30px);line-height:1.45;font-weight:600;margin:3px 0 0}
dd em{color:#8ff0c8;font-style:normal}
.view{padding:16px 22px 20px}
.selector{padding-bottom:14px;border-bottom:1px solid var(--line);gap:16px}
.selector b{white-space:nowrap}
.selector button{padding:1px 10px;font-size:19px;width:38px}
input{flex:1;min-width:30px;accent-color:var(--green)}
h2{font-size:16px;margin:0}
.flex{margin:14px 0 8px}
.flex span{font-size:13px;color:var(--muted)}
.row{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}
.card{border-radius:9px;background:#f0f3f6;padding:10px 12px;font-size:13px}
.card b{display:block;font-size:17px}
.card small{display:block;color:var(--muted);font-size:12px;margin:3px 0 7px}
.card i{display:block;height:5px;border-radius:5px;background:#557083;margin-top:7px;width:var(--amount)}
.card.fresh{background:var(--pale);color:#065f55}
.fresh i{background:var(--green)}
#summary{font-size:14px;margin:15px 0 0}
details{margin:18px 0 0;padding:13px 18px;border:1px solid var(--line);border-radius:10px;background:white}
summary{font-weight:650}
table{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px}
td,th{padding:9px 2px;text-align:right;border-bottom:1px solid var(--line)}
td:first-child,th:first-child{text-align:left}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;line-height:1.6;background:#eff4f5;padding:10px}
footer{margin-top:16px;font-size:13px;color:var(--muted)}
@media(max-width:650px){
main{padding:14px 10px 24px}body{font-size:14px}header b{font-size:14px}header span{font-size:11px}
.overview,.view,details{padding:12px 10px}
nav{display:grid;grid-template-columns:1fr 1fr;margin-top:14px}
button{padding:6px}dl{gap:6px}dt{font-size:11px}dd{font-size:17px}
.row{gap:4px}.card{padding:9px 2px;font-size:11px;text-align:center}.card b{font-size:13px}
.card small{font-size:10px}.selector{gap:7px}.selector b,.flex span{font-size:12px}table{font-size:12px}
}
</style>
<main>
<header><b>CISP Pilot</b><span>Java 21 &nbsp; / &nbsp; MySQL 8 &nbsp; · &nbsp; 离线实验</span></header>
<h1>五道复习题，先做哪一道？</h1>
<p>对比优先清理最早到期的卡片和分散复习不同知识域。切换积压情况，再拖动滑块查看同一批卡片的两种排序。</p>
<nav aria-label="积压情况">
<button data-case="skew">集中积压</button><button data-case="uniform">均匀分布</button>
<button data-case="sparse">少量到期</button><button data-case="one">单一知识域</button>
</nav>
<article>
<div class="overview">
<p id="scenario"></p>
<dl>
<div><dt>平均覆盖域数</dt><dd><span id="old"></span> → <em id="mix"></em></dd></div>
<div><dt>平均保留原题</dt><dd id="kept"></dd></div>
<div><dt>逾期时长差</dt><dd id="gap"></dd></div>
</dl>
</div>
<div class="view">
<div class="selector">
<b id="position"></b><button id="prev" aria-label="前一组">‹</button>
<input aria-label="切换合成线程" id="sample" type="range" min="1" max="40" value="1">
<button id="next" aria-label="后一组">›</button>
</div>
<div class="flex"><h2>最早到期</h2><span id="a"></span></div>
<div class="row" id="fifo"></div>
<div class="flex"><h2>按域轮换</h2><span id="b"></span></div>
<div class="row" id="balanced"></div>
<p id="summary" aria-live="polite"></p>
</div>
</article>
<details>
<summary>MySQL 如何找出到期卡片？</summary>
<p>先按线程和到期时间筛选，再用 ROW_NUMBER() 按域排序。每域只需保留前五名，Java 就能还原两种策略的首批五题。</p>
<table><thead><tr><th>到期比例</th><th>索引访问行数</th><th>SQL P95 (ms)</th></tr></thead><tbody id="plans"></tbody></table>
<p>同一临时库中先隐藏再启用复合索引。每个条件预热后测 30 次。以下为卡片表的实际执行计划片段。</p>
<pre id="explain"></pre>
</details>
<footer>160 个合成线程 · 每线程 500 张卡 · 每个场景 40 个线程。绿色标出新入选的题，横条越长表示逾期越久，单位为小时。上方差值取两种首批的平均逾期时长之差，不代表真实等待时间或学习效果。</footer>
</main>
<script>
const data=__PAYLOAD__;
const $=id=>document.getElementById(id);
const notes={
skew:"80% 的卡片来自同一域，每个线程有 250 张到期。",
uniform:"从 10 个域等概率抽取，每个线程有 250 张到期。",
sparse:"从 10 个域等概率抽取，每个线程只有 25 张到期。",
one:"卡片都属于一个域，两种策略应给出相同的前五题。"
};
let mode="skew";
function draw(){
  const index=Number($("sample").value)-1, rows=data.cases[mode], r=rows[index];
  $("position").textContent="线程 "+(index+1)+" / "+rows.length;
  $("prev").disabled=index===0;
  $("next").disabled=index===rows.length-1;
  for(const key of ["fifo","balanced"]){
    const nodes=r[key].map(([id,domain,hours])=>{
      const box=document.createElement("div");
      box.className="card"+(r.fifo.some(x=>x[0]===id)?"":" fresh");
      const tag=document.createElement("b");
      tag.textContent="域 "+String(Number(domain.slice(2))+1).padStart(2,"0");
      const number=document.createElement("small");
      number.textContent="题 "+id.slice(-3);
      const bar=document.createElement("i");
      bar.style.setProperty("--amount",(100*hours/720)+"%");
      box.append(tag,number,hours+" h",bar);
      return box;
    });
    $(key).replaceChildren(...nodes);
  }
  $("a").textContent="覆盖 "+r.fifo_domains+" 个域";
  $("b").textContent="覆盖 "+r.plan_domains+" 个域";
  $("summary").textContent=r.retained===5?"本组没有换题。两种策略都保留最早到期的一题。":
    "本组保留 "+r.retained+" 道原题，另选 "+(5-r.retained)+" 道。按域轮换选中的题平均少逾期 "+r.due_gap_hours+" 小时。";
}
function choose(key){
  mode=key;
  for(const b of document.querySelectorAll("nav button")) b.setAttribute("aria-pressed",String(b.dataset.case===key));
  const rows=data.cases[key];
  const avg=field=>(rows.reduce((sum,r)=>sum+r[field],0)/rows.length+1e-9).toFixed(2);
  $("scenario").textContent=notes[key]+" 以下为 40 组平均值。";
  $("old").textContent=avg("fifo_domains");
  $("mix").textContent=avg("plan_domains");
  $("kept").textContent=avg("retained")+" / 5";
  $("gap").textContent=avg("due_gap_hours")+" h";
  draw();
}
for(const button of document.querySelectorAll("nav button")) button.onclick=()=>choose(button.dataset.case);
$("sample").oninput=draw;
$("prev").onclick=()=>{$("sample").stepDown();draw();};
$("next").onclick=()=>{$("sample").stepUp();draw();};
for(const key of ["sparse","uniform"]){
  const label=key==="sparse"?"5%":"50%";
  const cases=["INVISIBLE","VISIBLE"].map(s=>data[s][key]);
  const lines=cases.map(m=>m.plan.find(line=>line.includes(" on c using ")).trim());
  const row=document.createElement("tr");
  for(const text of [label,lines.map(l=>l.match(/actual time=.*?rows=(\d+)/)[1]).join(" → "),
      cases.map(c=>c.p95.toFixed(3)).join(" → ")]){
    const cell=document.createElement("td");cell.textContent=text;row.append(cell);
  }
  $("plans").append(row);
  $("explain").textContent+=label+" · 隐藏索引 / 可见索引\n"+lines.join("\n")+"\n\n";
}
choose(mode);
</script></html>
"""


def build(source):
    export = json.loads(source.read_text("utf8"))
    for rows in export["cases"].values():
        if len(rows) != 40 or any(len(r[k]) != 5 for r in rows for k in ("balanced", "fifo")):
            raise ValueError("Incomplete review export")
    payload = json.dumps(export, separators=(",", ":")).replace("<", "\\u003c")
    return PAGE.replace("__PAYLOAD__", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(build(args.source))
