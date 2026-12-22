"""Pack the real panel with verified synthetic response and benchmark snapshots for offline use."""

import argparse
from html import escape
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]


def build(folder):
    static = ROOT / "static"
    template = (static / "index.html").read_text("utf8")
    start = template.index('<section id="trends"')
    panel = template[start : template.index("</section>", start) + len("</section>")]
    css = (static / "trends.css").read_text("utf8")
    script = (static / "trends.js").read_text("utf8")
    snapshots = json.loads((folder / "aggregates.json").read_text("utf8"))
    benchmark = json.loads((folder / "mysql-bulk.json").read_text("utf8"))
    comparisons = []
    for days in ("7", "30"):
        rows = []
        plans = []
        for label, key in [("原有索引", "before"), ("新增联合索引", "after")]:
            sample = benchmark[key][days]
            rows.append(
                f'<tr><th scope="row">{label}</th><td>{sample["p50_ms"]:.2f}</td>'
                f"<td>{sample['p95_ms']:.2f}</td></tr>"
            )
            plans.append(f"<h3>{label}</h3><pre>" + escape("\n".join(sample["plan"])) + "</pre>")
        comparisons.append(f"""
        <section id="sql-{days}" hidden>
          <h2>近 {days} 天的聚合查询</h2>
          <table><thead><tr><th>MySQL 8</th><th>P50 · ms</th><th>P95 · ms</th></tr></thead>
          <tbody>{"".join(rows)}</tbody></table>
          <details><summary>展开 EXPLAIN ANALYZE 执行计划</summary>{"".join(plans)}</details>
        </section>""")
    before, after = [median(benchmark[key]["insert_1000_ns"]) / 1e6 for key in ["before", "after"]]
    payload = json.dumps(snapshots, ensure_ascii=False).replace("<", "\\u003c")
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>CISP Pilot · 从练习记录到查询计划</title>
<style>
:root {{ --primary:#1a5fb4; --bg:#f4f6f9; --border:#d8dee4; }}
* {{ box-sizing:border-box; margin:0; padding:0; }}
body {{ margin:auto; max-width:860px; padding:26px 16px; background:var(--bg); color:#192e48; font-family:system-ui,sans-serif; }}
.card {{ background:white; border:1px solid var(--border); border-radius:10px; padding:16px; }}
h1 {{ margin:7px 0; font-size:clamp(22px,4vw,30px); }}
h2 {{ font-size:18px; }} h3 {{ margin:12px 0; font-size:15px; }}
p {{ font-size:14px; line-height:1.75; color:#485b72; }}
table {{ border-collapse:collapse; width:100%; margin:14px 0; font-variant-numeric:tabular-nums; font-size:14px; }}
th, td {{ border-bottom:1px solid #dde6ef; text-align:right; padding:9px 0; }}
th:first-child {{ text-align:left; }} tbody tr:last-child {{ color:#116d64; }}
summary {{ color:var(--primary); cursor:pointer; font-size:14px; margin:14px 0; }}
pre {{ overflow-wrap:anywhere; white-space:pre-wrap; font-size:12px; padding:12px; background:#eff4fa; }}
{css}
</style>
<main>
<b style="color:#1a5fb4">CISP Pilot · Java 21 / Spring Boot / MySQL 8</b>
<h1>从练习记录到查询计划</h1>
<p>切换周期，查看合成账号的作答分布和下方对应的数据库实验。页面离线回放已验证的接口数据，不连接服务。</p>
{panel}
<article class="card">
{"".join(comparisons)}
<p>查询数据来自另一组 6 万条合成作答。单连接预热后测量 30 次，建索引前后返回结果一致。批插 1,000 条的中位耗时从 {before:.2f} 增至 {after:.2f} ms，未计事务提交。以上均为本机 SQL 测量。</p>
</article></main>
<script>
{script}
const snapshots = {payload};
window.courseTrends.connect("synthetic", async url => {{
  const days = new URL(url, location.href).searchParams.get("days");
  for (const period of ["7","30"]) document.getElementById("sql-" + period).hidden = period !== days;
  return {{ok:true, json: async () => snapshots[days]}};
}});
</script></html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf8", newline="\n") as out:
        out.write(build(args.folder))
