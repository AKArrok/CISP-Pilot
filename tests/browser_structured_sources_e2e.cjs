"use strict";
const assert = require("node:assert/strict");
const { chromium } = require(process.argv[2] || "playwright");

async function main() {
  const browser = await chromium.launch({ headless: true,
    ...(process.argv[3] ? { executablePath: process.argv[3] } : {}) });
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const source = "https://raw.githubusercontent.com/usnistgov/oscal-content/pinned/catalog.json";
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    const payload = path === "/api/ready" ? { status: "ready" } :
      path === "/api/auth/me" ? { user: { id: "a", username: "test" }, csrf_token: "csrf-test" } :
      path === "/api/threads" ? [{ id: "thread-test" }] :
      path === "/api/diagnostics" ? { items: [], has_more: false, next_offset: null } : [];
    await route.fulfill({ contentType: "application/json", body: JSON.stringify(payload) });
  });
  let mode = "unreferenced";
  let replay;
  await page.route("**/chat/stream", async route => {
    const contexts = [{ source: "课件", page: 7 },
      { source: "NIST", page: null, locator: "cp-9", source_url: source },
      { source: "NIST", page: null, locator: "ac-8", source_url: source },
      { source: "<img src=x onerror=alert(1)>", page: null, locator: "at-2", source_url: "javascript:alert(1)" }];
    contexts.push({source: "课程《原文》", page: 55}, {source: "课件", page: 7});
    const content = {
      unreferenced: "结构化来源演示。",
      cited: "回答 [资料5][资料2][资料6][资料1]。\n\n【出处】[资料5]《课程《原文》》第55页；[资料2]《NIST》定位【cp-9】；[资料6]《课件》第7页；[资料1]《课件》第7页",
      invalid: "回答 [资料5]。\n【出处】[资料5]《课程《原文》》第7页",
      broken: "部分回答 [资料1]",
      rejected: "进度占位",
    }[mode];
    const answer = replay?.answer ?? content;
    const rows = [{ type: "contexts", contexts: replay?.sources ?? contexts }, { type: "token", content: answer.slice(0, 7) },
      {type: "token", content: answer.slice(7)}, mode === "broken" ?
        {type: "error", message: "中断"} : { type: "done" }];
    if (mode === "rejected")
      rows.splice(1, 3, {type:"progress", content:"进度占位"},
        {type:"error", code:"course_selection_rejected", message:"已拦截回答。"});
    if (mode === "cited") rows.splice(3, 0, {type:"trace", excerpt_only:true});
    await route.fulfill({ contentType: "text/event-stream",
      body: rows.map(row => `data: ${JSON.stringify(row)}\n\n`).join("") });
  });
  try {
    await page.goto(process.argv[4] || "http://127.0.0.1:9530");
    await page.locator("#thread-select").selectOption("thread-test");
    await page.waitForFunction(() => !chatHistoryLoading && !document.getElementById("chat-send").disabled);
    await page.locator("#chat-input").fill("系统备份和访问告知有哪些来源？");
    await page.locator("#chat-send").click();
    await page.waitForFunction(() => !document.getElementById("chat-send").disabled);
    const links = page.locator("#chat-history a");
    assert.equal(await links.count(), 4);
    assert.match(await links.nth(0).getAttribute("href"), /page=7#page=7/);
    assert.equal(await links.nth(1).innerText(), "《NIST》定位【cp-9】 ↗");
    assert.equal(await links.nth(2).innerText(), "《NIST》定位【ac-8】 ↗");
    assert.equal(await links.nth(1).getAttribute("href"), source);
    assert.equal(await links.nth(3).getAttribute("href"), null);
    assert.equal(await page.locator("#chat-history img").count(), 0);
    const bubble = page.locator("#chat-history .bubble.bot").last();
    async function ask(next) {
      mode = next;
      await page.locator("#chat-input").fill("查询出处");
      await page.locator("#chat-send").click();
      await page.waitForFunction(() => !document.getElementById("chat-send").disabled);
    }
    await ask("cited");
    const cited = bubble.locator(".ctx a");
    assert.match(await cited.first().getAttribute("href"), /page=55#page=55/);
    assert.equal(await cited.count(), 4);
    assert.equal(await cited.nth(1).getAttribute("href"), source);
    assert.match(await bubble.locator(".ctx").last().innerText(), /资料5.*资料2.*资料6.*资料1/);
    assert.match(await bubble.locator("[role=status]").innerText(), /可能未完整回答/);
    await ask("rejected");
    assert.equal(await bubble.innerText(), "已拦截回答。");
    await ask("invalid");
    assert.match(await bubble.innerText(), /检索候选/);
    assert.doesNotMatch(await bubble.locator(".ctx").innerText(), /【出处】/);
    await ask("broken");
    assert.match(await bubble.innerText(), /连接出错/);
    assert.equal(await bubble.locator(".ctx a").count(), 0);
    if (process.env.CISP_CITATION_REPLAY) {
      mode = "replay";
      const packets = JSON.parse(require("node:fs").readFileSync(process.env.CISP_CITATION_REPLAY, "utf8"));
      const report = {n: packets.length, oldMissingAnswers: 0, oldMissingLinks: 0,
        oldUncitedAnswers: 0, mismatchedAnswers: []};
      for (const packet of packets) {
        replay = packet;
        await page.evaluate(async () => {
          document.getElementById("chat-input").value = "引用回放";
          await sendChat();
        });
        const keys = packet.sources.map(c => JSON.stringify([c.source, c.page]));
        const actual = new Set(packet.expected.map(n => keys[n - 1]));
        const old = [...new Set(keys)].slice(0, 4);
        const missing = [...actual].filter(k => !old.includes(k)).length;
        report.oldMissingAnswers += Number(missing > 0);
        report.oldMissingLinks += missing;
        report.oldUncitedAnswers += Number(old.some(k => !actual.has(k)));
        const links = await bubble.locator(".ctx a").evaluateAll(items => items.map(a => {
          const url = new URL(a.href);
          return JSON.stringify([url.searchParams.get("source"), Number(url.searchParams.get("page"))]);
        }));
        if (JSON.stringify(links) !== JSON.stringify(packet.expected.map(n => keys[n - 1])))
          report.mismatchedAnswers.push(packet.index);
      }
      console.log(JSON.stringify(report));
      assert.deepEqual(report.mismatchedAnswers, []);
    }
    assert.deepEqual(errors, []);
    if (process.env.CISP_SOURCE_SCREENSHOT) await page.screenshot({ path: process.env.CISP_SOURCE_SCREENSHOT, fullPage: true });
    console.log("structured sources browser passed: PDF, distinct controls, safe links and escaped text; mocked HTTP protocol");
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
