const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const {chromium} = require("playwright");

async function verify({origin, username, password, thread, second, review}) {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage({viewport: {width: 1300, height: 970}});
    page.setDefaultTimeout(8500);
    const errors = [];
    page.on("pageerror", error => errors.push(error.name));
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
    const reviewMode = async () => {
      await page.waitForSelector("#review-mode:not([hidden])", {state: "attached"});
      await page.selectOption("#quiz-mode", "review");
      await page.click("#quiz-next");
    };
    await select(second);
    await reviewMode();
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
