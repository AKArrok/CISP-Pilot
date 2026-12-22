/* Uses the existing authenticated request path. Results never survive a thread switch. */
window.courseTrends = (() => {
  const byId = id => document.getElementById("trend-" + id);
  const panel = document.getElementById("trends");
  let active, request, controller, days = 7;
  const accuracy = (correct, count) => count ? (100 * correct / count).toFixed(1) + "%" : "—";
  const node = (type, text) => {
    const el = document.createElement(type);
    el.textContent = text;
    return el;
  };

  function clear() {
    controller?.abort();
    byId("content").hidden = byId("retry").hidden = true;
    for (const id of ["numbers", "chart", "domains", "day", "status"]) byId(id).replaceChildren();
    for (const button of byId("periods").children) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.days) === days));
    }
  }

  function render({daily, domains}) {
    const total = daily.reduce((sum, row) => sum + row.attempts, 0);
    const correct = daily.reduce((sum, row) => sum + row.correct, 0);
    const peak = Math.max(...daily.map(row => row.attempts));
    byId("status").textContent = total ? "" : "这段时间还没有计入画像的作答。";
    if (!total) return;
    for (const [title, value] of [["作答次数", total], ["正确率", accuracy(correct, total)],
        ["练习天数", daily.filter(row => row.attempts).length + " / " + days]]) {
      const block = document.createElement("div");
      block.append(node("dt", title), node("dd", value));
      byId("numbers").append(block);
    }
    const chart = byId("chart");
    chart.dataset.days = days;
    let selected;
    function step(delta) {
      chart.children[selected + delta]?.onclick();
    }
    byId("prev").onclick = () => step(-1);
    byId("next").onclick = () => step(1);
    for (const [index, day] of daily.entries()) {
      const {date, attempts, correct} = day;
      const text = date + "　作答 " + attempts + " 次，答对 " + correct + " 次，正确率 " + accuracy(correct, attempts);
      const bar = document.createElement("button");
      bar.type = "button";
      bar.title = text;
      bar.setAttribute("aria-label", text);
      const label = days === 7 || [0, 9, 19, 29].includes(index) ? date.slice(5).replace("-", "/") : "";
      const tower = document.createElement("span");
      for (const count of [correct, attempts - correct]) {
        const seg = document.createElement("i");
        seg.style.height = (count * 100 / peak) + "%";
        tower.append(seg);
      }
      bar.append(tower, node("small", label));
      bar.onclick = bar.onfocus = () => {
        selected = index;
        byId("prev").disabled = index === 0;
        byId("next").disabled = index === daily.length - 1;
        byId("day").replaceChildren(node("span", date), node("span", text.slice(date.length).trim()));
        for (const b of chart.children) b.setAttribute("aria-pressed", String(b === bar));
      };
      chart.append(bar);
    }
    chart.lastElementChild.onclick();
    for (const domain of domains) {
      const row = document.createElement("div");
      const track = document.createElement("span");
      const fill = document.createElement("i");
      fill.style.width = (100 * domain.correct / domain.attempts) + "%";
      track.append(fill);
      row.append(node("b", domain.name), track,
          node("span", "答错 " + (domain.attempts - domain.correct) + " / " + domain.attempts),
          node("strong", accuracy(domain.correct, domain.attempts)));
      byId("domains").append(row);
    }
    byId("content").hidden = false;
  }

  async function refresh() {
    if (!active) return;
    clear();
    const current = controller = new AbortController();
    byId("status").textContent = "正在读取练习记录…";
    try {
      const res = await request("/api/stats/trend?" + new URLSearchParams({thread_id: active, days}),
        {cache: "no-store", signal: current.signal});
      if (!res.ok) throw new Error();
      const data = await res.json();
      if (!current.signal.aborted) render(data);
    } catch {
      if (current.signal.aborted) return;
      byId("status").textContent = "趋势暂时不可用，仍可继续练习。";
      byId("retry").hidden = false;
    }
  }

  for (const button of byId("periods").children) button.onclick = () => {
    days = Number(button.dataset.days);
    void refresh();
  };
  byId("retry").onclick = refresh;
  return {
    connect(id, fetcher) {
      active = id;
      request = fetcher;
      panel.hidden = false;
      void refresh();
    },
    refresh,
    reset() {
      active = request = null;
      panel.hidden = true;
      days = 7;
      clear();
    },
  };
})();
