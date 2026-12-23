/* One server snapshot powers every capacity comparison. No answers or card IDs are sent here. */
window.reviewOutlook = (() => {
  const byId = name => document.getElementById("outlook-" + name);
  const panel = document.getElementById("review-outlook");
  let current, controller;
  const node = (type, text) => {
    const el = document.createElement(type);
    el.textContent = text;
    return el;
  };

  function reset() {
    controller?.abort();
    controller = current = null;
    panel.hidden = byId("body").hidden = true;
    for (const id of ["status", "count", "options", "result", "chart", "detail", "advice"]) {
      byId(id).replaceChildren();
    }
  }

  function draw(data) {
    const {dueNow, arrivals, start, projections, minimumDaily, limitingDay} = data;
    const date = day => {
      const d = new Date(Date.parse(start + "T00:00:00Z") + day * 86400000);
      return (d.getUTCMonth() + 1) + "/" + d.getUTCDate();
    };
    const future = arrivals.reduce((a, b) => a + b, 0);
    if (!dueNow && !future) {
      byId("status").textContent = "未来七天暂无到期卡片。";
      return;
    }
    byId("status").textContent = "";
    byId("count").textContent = "当前到期 " + dueNow + " 题 · 七天内另有 " + future + " 题到期";
    const offset = Math.round((Date.parse(limitingDay) - Date.parse(start)) / 86400000);
    const tail = arrivals.slice(offset).reduce((a, b) => a + b, offset ? 0 : dueNow);
    const reason = offset === 6 ? "有 " + tail + " 题到最后一天才能做。" :
      offset ? "从 " + date(offset) + " 起还有 " + tail + " 题陆续到期，只剩 " + (7 - offset) + " 天可做。" :
      "七天共需完成 " + tail + " 题。";
    byId("advice").textContent = "要在 " + date(6) + " 当天结束前清空，每天至少留出 " +
      minimumDaily + " 题的时间。" + reason;
    let selected = 0;
    const options = byId("options"), chart = byId("chart");
    const scale = Math.max(...projections.flatMap(p => arrivals.map((n, i) =>
      n + (i ? p.remaining[i - 1] : dueNow))));
    function render(p) {
      for (const btn of options.children) btn.setAttribute("aria-pressed", String(+btn.textContent === p.capacity));
      const left = p.remaining[6];
      byId("result").textContent = left ? "第 7 天结束还剩 " + left + " 题" : "七天内可以清空";
      function select(i) {
        selected = i;
        for (const [index, btn] of [...chart.children].entries()) btn.setAttribute("aria-pressed", String(index === i));
        byId("detail").textContent = chart.children[i].getAttribute("aria-label");
      }
      chart.replaceChildren(...arrivals.map((newDue, i) => {
        const carry = i ? p.remaining[i - 1] : dueNow;
        const total = carry + newDue, done = total - p.remaining[i];
        const btn = document.createElement("button");
        btn.type = "button";
        btn.setAttribute("aria-label", date(i) + (i ? " 结转 " : " 已到期 ") + carry +
          " · 新到期 " + newDue + " · 完成 " + done + " · 剩余 " + p.remaining[i]);
        const bar = document.createElement("span");
        bar.className = "outlook-bar";
        bar.style.setProperty("--done", 100 * done / scale + "%");
        bar.style.setProperty("--left", 100 * p.remaining[i] / scale + "%");
        btn.append(node("b", total), bar, node("small", i ? date(i) : "今天"));
        btn.onclick = () => select(i);
        return btn;
      }));
      select(selected);
    }
    options.replaceChildren(...projections.map(p => {
      const btn = node("button", p.capacity);
      btn.type = "button";
      if (p.capacity === minimumDaily) btn.title = "七天清空所需的最低日容量";
      btn.onclick = () => render(p);
      return btn;
    }));
    render(projections.find(p => p.capacity === 5));
    byId("body").hidden = false;
  }

  async function load(thread) {
    reset();
    if (!thread) return;
    current = thread;
    const active = controller = new AbortController();
    panel.hidden = false;
    byId("status").textContent = "正在统计七天复习量…";
    try {
      const params = new URLSearchParams({thread_id: thread});
      const data = await responsePayload(await apiFetch("/api/review/outlook?" + params,
        {signal: active.signal, cache: "no-store"}));
      if (active === controller) draw(data);
    } catch {
      if (active === controller) byId("status").textContent = "暂时无法预估，可刷新重试。当前复习不受影响。";
    }
  }
  byId("refresh").onclick = () => load(current);
  return {load, reset};
})();
