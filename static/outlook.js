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
    panel.hidden = byId("body").hidden = byId("goal").hidden = true;
    byId("save").onclick = byId("default").onclick = null;
    const log = document.getElementById("goal-log");
    log.ontoggle = document.getElementById("goal-more").onclick = null;
    log.open = false;
    log.hidden = true;
    document.getElementById("goal-versions").replaceChildren();
    document.getElementById("goal-log-status").textContent = "";
    for (const id of ["status", "count", "options", "result", "chart", "detail", "advice", "saved", "feedback"]) {
      byId(id).replaceChildren();
    }
  }

  function historyControls(goal, active, save) {
    if (!goal.version) return;
    const log = document.getElementById("goal-log");
    const list = document.getElementById("goal-versions");
    const status = document.getElementById("goal-log-status");
    const more = document.getElementById("goal-more");
    let before = null, busy = false;
    log.hidden = false;
    more.hidden = true;
    const format = new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hour12: false
    });
    async function readPage() {
      if (busy || controller !== active) return;
      busy = true;
      more.hidden = true;
      status.textContent = "正在读取记录…";
      const params = new URLSearchParams({thread_id: current});
      if (before) params.set("before", before);
      try {
        const page = await responsePayload(await apiFetch("/api/review/goal/history?" + params,
          {signal: active.signal, cache: "no-store"}));
        if (controller !== active) return;
        if (!before && page.items[0]?.version !== goal.version) {
          status.textContent = "目标已更新，请刷新预估后查看记录。";
          return;
        }
        for (const item of page.items) {
          const row = document.createElement("li");
          const text = item.capacity ? "每天 " + item.capacity + " 题" : "默认题量";
          row.append(node("b", text), node("small", "第 " + item.version + " 版 · " + format.format(item.changedAt * 1000)));
          if (item.version === goal.version || item.capacity === goal.capacity) {
            row.append(node("span", item.version === goal.version ? "当前版本" : "与当前相同"));
          } else {
            const restore = node("button", "恢复此版");
            restore.type = "button";
            restore.setAttribute("aria-label", "恢复第 " + item.version + " 版，" + text);
            restore.onclick = () => save(item.capacity);
            row.append(restore);
          }
          list.append(row);
        }
        before = page.nextBefore;
        more.hidden = before == null;
        more.textContent = "加载更早记录";
        status.textContent = before ? "" : "已显示全部记录。";
      } catch {
        if (controller !== active) return;
        status.textContent = "记录暂时不可用。";
        more.textContent = "重试加载";
        more.hidden = false;
      } finally {
        busy = false;
      }
    }
    log.ontoggle = () => { if (log.open && !list.childElementCount) void readPage(); };
    more.onclick = readPage;
  }

  function goalControls(goal, message) {
    if (!goal) return () => {};
    const active = controller, submit = byId("save"), clear = byId("default");
    const feedback = byId("feedback");
    byId("goal").hidden = false;
    byId("saved").textContent = goal.capacity ? "已保存 · 每天 " + goal.capacity + " 题" : "尚未设置每日目标";
    feedback.textContent = message;
    let selection, pending, busy = false;
    function update() {
      clear.hidden = !goal.capacity || !!pending;
      submit.disabled = busy || (!pending && selection === goal.capacity);
      submit.textContent = busy ? "正在保存…" : pending ? "重试原提交" :
        selection === goal.capacity ? "已保存" : "保存每天 " + selection + " 题";
      for (const btn of byId("options").children) btn.disabled = !!pending;
      for (const btn of document.querySelectorAll("#goal-versions button")) btn.disabled = !!pending;
    }
    async function save(capacity) {
      if (busy || active !== controller || (!pending && capacity === goal.capacity)) return;
      pending ||= {thread_id: current, submissionId: crypto.randomUUID(),
        expectedVersion: goal.version, capacity};
      busy = true;
      update();
      feedback.textContent = "";
      try {
        const response = await apiFetch("/api/review/goal", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify(pending), signal: active.signal
        });
        if (active !== controller) return;
        if (response.status === 409) {
          await load(current, "目标已在别处修改，已刷新。请确认后再保存。");
          return;
        }
        const receipt = await responsePayload(response);
        if (active !== controller) return;
        await load(current, receipt.capacity ? "已保存，以下为当前计划。" : "已恢复默认。");
      } catch {
        if (active !== controller) return;
        feedback.textContent = "未能确认保存结果。可重试原提交，或刷新检查最新目标。";
        busy = false;
        update();
      }
    }
    submit.onclick = () => save(selection);
    clear.onclick = () => save(0);
    historyControls(goal, active, capacity => { if (!pending) void save(capacity); });
    return n => { selection = n; update(); };
  }

  function draw(data, message) {
    const {dueNow, arrivals, start, projections, minimumDaily, limitingDay} = data;
    const date = day => {
      const d = new Date(Date.parse(start + "T00:00:00Z") + day * 86400000);
      return (d.getUTCMonth() + 1) + "/" + d.getUTCDate();
    };
    const future = arrivals.reduce((a, b) => a + b, 0);
    const empty = !dueNow && !future;
    byId("status").textContent = empty ? "未来七天暂无到期卡片。" : "";
    if (empty && !data.goal?.version) return;
    byId("count").textContent = "当前到期 " + dueNow + " 题 · 七天内另有 " + future + " 题到期";
    if (empty) {
      byId("advice").textContent = "";
    } else {
      const offset = Math.round((Date.parse(limitingDay) - Date.parse(start)) / 86400000);
      const tail = arrivals.slice(offset).reduce((a, b) => a + b, offset ? 0 : dueNow);
      const reason = offset === 6 ? "有 " + tail + " 题到最后一天才能做。" :
        offset ? "从 " + date(offset) + " 起还有 " + tail + " 题陆续到期，只剩 " + (7 - offset) + " 天可做。" :
        "七天共需完成 " + tail + " 题。";
      byId("advice").textContent = "要在 " + date(6) + " 当天结束前清空，每天至少留出 " +
        minimumDaily + " 题的时间。" + reason;
    }
    let selected = 0;
    const options = byId("options"), chart = byId("chart");
    const selectCapacity = goalControls(data.goal, message);
    const scale = Math.max(1, ...projections.flatMap(p => arrivals.map((n, i) =>
      n + (i ? p.remaining[i - 1] : dueNow))));
    function render(p) {
      selectCapacity(p.capacity);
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
    render(projections.find(p => p.capacity === (data.goal?.capacity || 5)));
    byId("body").hidden = false;
  }

  async function load(thread, message = "") {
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
      if (active === controller) draw(data, message);
    } catch {
      if (active === controller) byId("status").textContent = "暂时无法预估，可刷新重试。当前复习不受影响。";
    }
  }
  byId("refresh").onclick = () => load(current);
  return {load, reset};
})();
