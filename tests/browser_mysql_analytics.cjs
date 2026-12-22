const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const {chromium} = require("playwright");

async function verify({origin, username, password, thread, second}) {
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
