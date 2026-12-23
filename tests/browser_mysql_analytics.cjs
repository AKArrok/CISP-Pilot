const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const {chromium} = require("playwright");

async function verify({origin, username, password, thread, second, review, outlook}) {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try {
    const context = await browser.newContext({viewport: {width: 1300, height: 970}});
    const page = await context.newPage();
    page.setDefaultTimeout(8500);
    const errors = [];
    page.on("pageerror", error => {
      errors.push(error.name);
      console.error("Client error", error.name, error.stack?.match(/\w+\.js[^:]*:\d+:\d+/)?.[0]);
    });
    const panel = page.locator("#trends");
    const select = value => page.selectOption("#thread-select", value);
    const switchTo = n => page.click('#trend-periods [data-days="' + n + '"]');
    const bars = n => page.waitForFunction(count =>
      document.querySelectorAll("#trend-chart button").length === count, n);
    async function snapshot(name) {
      assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth &&
        el.getBoundingClientRect().right <= innerWidth));
      const dir = process.env.QA_SCREENSHOT_DIR;
      if (dir) await panel.screenshot({path: path.join(dir, name + ".png")});
    }

    await page.goto(origin);
    await page.waitForSelector("#auth-username:enabled", {state: "visible"}).catch(async error => {
      console.error("Login readiness", await page.locator("#auth-status").textContent());
      throw error;
    });
    await page.fill("#auth-username", username);
    await page.fill("#auth-password", password);
    await page.click("#auth-login");
    await select(thread);
    await page.click("#tab-quiz");
    await bars(7);
    await page.click("#trend-chart button:first-child");
    assert.equal(await page.getAttribute("#trend-chart button:first-child", "aria-pressed"), "true");
    await snapshot("desktop");
    await switchTo(30);
    await bars(30);
    await page.setViewportSize({width: 390, height: 844});
    assert.ok(await page.isDisabled("#trend-next"));
    await page.click("#trend-prev");
    assert.equal(await page.getAttribute("#trend-chart button:nth-child(29)", "aria-pressed"), "true");
    await page.click("#trend-next");
    assert.ok(await page.isDisabled("#trend-next"));
    await snapshot("mobile");

    const url = "**/api/stats/trend?*";
    let release, received;
    const pending = new Promise(resolve => { received = resolve; });
    const gate = new Promise(resolve => { release = resolve; });
    await page.route(url, async route => {
      const response = await route.fetch();
      received();
      await gate;
      await route.fulfill({response}).catch(() => {});
    }, {times: 1});
    await switchTo(7);
    await pending;
    await select(second);
    await page.getByText("这段时间还没有计入画像的作答。").waitFor();
    release();
    await page.waitForTimeout(250);
    assert.equal(await page.locator("#trend-chart button").count(), 0);

    await page.route(url, route => route.fulfill({status: 503}), {times: 1});
    await select(thread);
    await page.click("#trend-retry");
    await bars(7);
    await select(outlook);
    const forecast = page.locator("#review-outlook");
    const forecastUrl = "**/api/review/outlook?*";
    let requests = 0;
    page.on("request", req => { if (req.url().includes("/api/review/outlook?")) requests++; });
    await page.route(forecastUrl, route => route.fulfill({status: 503}), {times: 1});
    await page.waitForSelector("#review-mode:not([hidden])", {state: "attached"});
    await page.selectOption("#quiz-mode", "review");
    await page.getByText("暂时无法预估", {exact: false}).waitFor();
    assert.ok(await page.isEnabled("#quiz-next"));
    await page.click("#outlook-refresh");
    await page.waitForSelector("#outlook-chart button");
    assert.equal(await page.innerText("#outlook-result"), "第 7 天结束还剩 9 题");
    await page.click("#outlook-chart button:last-child");
    assert.match(await page.innerText("#outlook-detail"), /新到期 14/);
    for (const width of [320, 390, 1300]) {
      await page.setViewportSize({width, height: 950});
      assert.ok(await forecast.evaluate(el => el.scrollWidth <= el.clientWidth &&
        el.getBoundingClientRect().right <= innerWidth));
      if (process.env.QA_OUTLOOK_DIR) {
        await forecast.screenshot({path: path.join(process.env.QA_OUTLOOK_DIR, width + ".png")});
      }
    }
    await page.locator("#outlook-options").getByRole("button", {name: "14", exact: true}).click();
    assert.equal(await page.innerText("#outlook-result"), "七天内可以清空");
    assert.equal(requests, 2);

    // Commit in Spring but withhold the first response. A retry must carry the original key.
    let firstChange;
    await page.route("**/api/review/goal", async route => {
      firstChange = route.request().postDataJSON();
      const saved = await route.fetch();
      assert.equal(saved.status(), 200);
      assert.deepEqual(await saved.json(), {version: 1, capacity: 14});
      await route.fulfill({status: 503, contentType: "application/json", body: "{}"});
    }, {times: 1});
    await page.click("#outlook-save");
    await page.getByRole("button", {name: "重试原提交", exact: true}).waitFor();
    const retried = page.waitForResponse(r => r.url().endsWith("/api/review/goal"));
    await page.click("#outlook-save");
    const duplicate = await retried;
    assert.deepEqual(duplicate.request().postDataJSON(), firstChange);
    assert.deepEqual(await duplicate.json(), {version: 1, capacity: 14});
    await page.getByText("已保存 · 每天 14 题").waitFor();
    await page.click("#outlook-refresh");
    await page.getByText("已保存 · 每天 14 题").waitFor();
    assert.equal(await page.innerText("#outlook-options [aria-pressed=true]"), "14");
    const otherTab = await context.newPage();
    otherTab.setDefaultTimeout(8500);
    await otherTab.goto(origin);
    await otherTab.selectOption("#thread-select", outlook);
    await otherTab.click("#tab-quiz");
    await otherTab.waitForSelector("#review-mode:not([hidden])", {state: "attached"});
    await otherTab.selectOption("#quiz-mode", "review");
    await otherTab.getByText("已保存 · 每天 14 题").waitFor();
    await otherTab.locator("#outlook-options").getByRole("button", {name: "10", exact: true}).click();
    await otherTab.click("#outlook-save");
    await otherTab.getByText("已保存 · 每天 10 题").waitFor();
    await otherTab.close();
    await page.locator("#outlook-options").getByRole("button", {name: "20", exact: true}).click();
    const stale = page.waitForResponse(r => r.url().endsWith("/api/review/goal"));
    await page.click("#outlook-save");
    assert.equal((await stale).status(), 409);
    await page.getByText("目标已在别处修改", {exact:false}).waitFor();
    assert.equal(await page.innerText("#outlook-options [aria-pressed=true]"), "10");
    for (const width of [320, 390, 1300]) {
      await page.setViewportSize({width, height: 940});
      assert.ok(await forecast.evaluate(el => el.scrollWidth <= el.clientWidth));
      if (process.env.QA_GOAL_DIR) {
        await forecast.screenshot({path: path.join(process.env.QA_GOAL_DIR, width + ".png")});
      }
    }
    await page.click("#outlook-default");
    await page.getByText("已恢复默认。").waitFor();
    assert.equal(await page.innerText("#outlook-options [aria-pressed=true]"), "5");
    await page.route("**/api/review/goal/history?*", route => route.fulfill({status: 503}), {times: 1});
    await page.click("#goal-log summary");
    await page.getByText("记录暂时不可用。").waitFor();
    await page.click("#goal-more");
    await page.getByText("已显示全部记录。").waitFor();
    assert.equal(await page.locator("#goal-versions li").count(), 3);
    await page.getByRole("button", {name:"恢复第 1 版，每天 14 题"}).click();
    await page.getByText("已保存 · 每天 14 题").waitFor();
    for (const target of ["20", "5"]) {
      await page.locator("#outlook-options").getByRole("button", {name:target, exact:true}).click();
      await page.click("#outlook-save");
      await page.getByText("已保存 · 每天 " + target + " 题").waitFor();
    }
    await page.click("#goal-log summary");
    await page.waitForSelector("#goal-more:not([hidden])");
    assert.equal(await page.locator("#goal-versions li").count(), 5);
    await page.click("#goal-more");
    await page.getByText("已显示全部记录。").waitFor();
    const versions = await page.locator("#goal-versions small").allTextContents();
    assert.deepEqual(versions.map(v => Number(v.split(" ")[1])), [6,5,4,3,2,1]);
    assert.equal(await page.locator("#goal-versions li b").nth(2).innerText(), "每天 14 题");
    for (const width of [320, 390, 1300]) {
      await page.setViewportSize({width, height: 940});
      assert.ok(await forecast.evaluate(el => el.scrollWidth <= el.clientWidth));
      if (process.env.QA_GOAL_DIR) {
        await forecast.screenshot({path: path.join(process.env.QA_GOAL_DIR, "history-" + width + ".png")});
      }
    }
    console.log("PASS goal history retry, append-only restore and paging");
    console.log("PASS goal lost receipt, second tab conflict, reload, reset");
    let delivered, resume;
    const captured = new Promise(resolve => { delivered = resolve; });
    const barrier = new Promise(resolve => { resume = resolve; });
    await page.route(forecastUrl, async route => {
      const response = await route.fetch();
      delivered();
      await barrier;
      await route.fulfill({response}).catch(() => {});
    }, {times: 1});
    await page.click("#outlook-refresh");
    await captured;
    await select(second);
    resume();
    assert.ok(await forecast.isHidden());
    assert.equal(await page.innerText("#outlook-saved"), "");
    assert.equal(await page.locator("#goal-versions li").count(), 0);
    const reviewMode = async () => {
      await page.waitForSelector("#review-mode:not([hidden])", {state: "attached"});
      await page.selectOption("#quiz-mode", "review");
      await page.click("#quiz-next");
    };
    await page.waitForSelector("#review-mode:not([hidden])", {state: "attached"});
    await page.selectOption("#quiz-mode", "review");
    await page.getByText("未来七天暂无到期卡片。").waitFor();
    assert.equal(await page.locator("#outlook-chart button").count(), 0);
    await page.click("#quiz-next");
    await page.getByText("当前没有可复习的到期题。", {exact: false}).waitFor();
    await select(review);
    await page.waitForSelector("#review-mode:not([hidden])", {state: "attached"});
    await page.selectOption("#quiz-mode", "review");
    await page.selectOption("#review-order", "oldest");
    const oldest = page.waitForResponse(res => res.url().includes("/api/review/plan?") && res.url().includes("order=oldest"));
    await page.click("#quiz-next");
    assert.equal((await (await oldest).json())[1].id, "demo-q-01-2");
    await page.waitForSelector("#review-steps li[aria-current]");
    assert.ok(await page.isDisabled("#review-order"));
    await page.selectOption("#quiz-mode", "random");
    assert.ok(await page.isHidden("#quiz-question"));
    await page.selectOption("#quiz-mode", "review");
    await page.selectOption("#review-order", "mixed");
    assert.match(await page.innerText("#review-note"), /24 小时/);
    const mixed = page.waitForResponse(res => res.url().includes("/api/review/plan?") && res.url().includes("order=mixed"));
    await page.click("#quiz-next");
    assert.deepEqual((await (await mixed).json()).map(c => c.id),
      ["demo-q-01-1","demo-q-01-2","demo-q-02-1","demo-q-02-2","demo-q-03-1"]);
    await page.waitForSelector("#review-steps li[aria-current]");
    await page.selectOption("#quiz-mode", "random");
    await page.selectOption("#quiz-mode", "review");
    await page.selectOption("#review-order", "balanced");
    // A late plan must not overwrite an ordinary quiz after a mode switch.
    let releasePlan;
    const waitPlan = new Promise(resolve => { releasePlan = resolve; });
    const planRequested = page.waitForRequest("**/api/review/plan?*");
    await page.route("**/api/review/plan?*", async route => {
      const response = await route.fetch();
      await waitPlan;
      await route.fulfill({response});
    }, {times: 1});
    const delayed = page.waitForResponse("**/api/review/plan?*");
    await page.click("#quiz-next");
    await planRequested;
    await page.selectOption("#quiz-mode", "random");
    releasePlan();
    await delayed;
    assert.ok(await page.isHidden("#review-strip"));
    assert.ok(await page.isHidden("#quiz-question"));
    await page.route("**/api/review/plan?*", route => route.fulfill({status: 503}), {times: 1});
    await reviewMode();
    await page.getByText("复习计划暂时不可用", {exact: false}).waitFor();
    await page.click("#quiz-next");
    const dir = process.env.QA_SCREENSHOT_DIR;
    for (let i = 0; i < 5; i++) {
      await page.waitForSelector("#review-steps li[aria-current]");
      assert.equal(await page.locator("#review-steps li[aria-current]").innerText(), String(i+1));
      assert.ok(await page.isDisabled("#quiz-next"));
      assert.ok(await page.isHidden("#q-feedback"));
      if (i === 1) {
        for (const width of [390, 1300]) {
          await page.setViewportSize({width, height: 1000});
          const controls = page.locator(".quiz-controls");
          assert.ok(await controls.evaluate(el => el.scrollWidth <= el.clientWidth));
          if (dir) {
            await controls.scrollIntoViewIfNeeded();
            const box = await controls.boundingBox();
            const quiz = await page.locator("#quiz-question").boundingBox();
            const scroll = await page.evaluate(() => window.scrollY);
            await page.screenshot({path: path.join(dir, "plan-" + width + ".png"),
              clip: {x: box.x, y: box.y + scroll, width: box.width, height: quiz.y + quiz.height - box.y}});
          }
        }
      }
      if (i === 0) {
        await page.route("**/quiz/answer", route => route.fulfill({
          status: 503, contentType: "application/json", body: "{}"
        }), {times: 1});
        await page.locator("#q-options .option").first().click();
        await page.getByText("判分失败", {exact: false}).waitFor();
        assert.ok(await page.isDisabled("#quiz-next"));
      }
      await page.locator("#q-options .option").nth(i === 4 ? 1 : 0).click();
      await page.waitForSelector("#q-feedback:not(.hidden)");
      assert.ok(await page.isEnabled("#quiz-next"));
      if (i < 4) await page.click("#quiz-next");
    }
    assert.equal(await page.innerText("#review-title"), "本轮完成");
    assert.ok(await page.isEnabled("#review-order"));
    assert.equal(await page.innerText("#review-score"), "已答对 5 题");
    await page.click("#quiz-next");
    await page.waitForSelector("#review-steps li[aria-current]");
    // Send an older timestamp through the real endpoint, then verify clean recovery.
    await page.route("**/quiz/answer", route => {
      const data = route.request().postDataJSON();
      assert.ok(Number.isFinite(data.expected_due));
      return route.continue({postData: JSON.stringify({...data, expected_due: data.expected_due - 1})});
    }, {times: 1});
    const rejected = page.waitForResponse(r => r.url().endsWith("/quiz/answer"));
    await page.locator("#q-options .option").first().click();
    assert.equal((await rejected).status(), 409);
    await page.getByText("复习卡已更新", {exact: false}).waitFor();
    assert.ok(await page.isHidden("#quiz-question"));
    assert.ok(await page.isHidden("#q-feedback"));
    assert.equal(await page.innerText("#review-score"), "");
    await page.click("#quiz-next");
    await page.waitForSelector("#review-steps li[aria-current]");
    await select(second);
    assert.ok(await page.isHidden("#review-strip"));
    assert.equal(await page.locator("#review-steps li").count(), 0);
    await page.click("#auth-logout");
    await panel.waitFor({state: "hidden"});
    assert.equal(await page.locator("#trend-chart button").count(), 0);
    assert.deepEqual(errors, []);
    console.log("PASS desktop/mobile, periods, stale response, empty thread, retry, logout");
  } finally {
    await browser.close();
  }
}

verify(JSON.parse(fs.readFileSync(0, "utf8"))).catch(error => {
  console.error(error.stack.split("Call log:")[0]);
  process.exitCode = 1;
});
