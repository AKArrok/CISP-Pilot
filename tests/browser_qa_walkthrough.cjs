const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const {chromium} = require(process.env.CISP_PLAYWRIGHT_MODULE || "playwright");

async function run() {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", err => errors.push(err.message));
    page.on("request", req => { if (!req.url().startsWith("file:")) errors.push("remote resource"); });
    for (const width of [1300, 390]) {
      await page.setViewportSize({width, height: 930});
      await page.goto(pathToFileURL("docs/engineering-delivery/qa-splits-20261219/walkthrough.html").href);
      assert.equal(await page.locator("#matrix button").count(), 100);
      assert.equal(await page.locator("#matrix .loss").count(), 3);
      assert.match(await page.innerText("#item"), /40/);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (process.env.QA_SCREENSHOT_DIR)
        await page.screenshot({path:process.env.QA_SCREENSHOT_DIR + "/walk-" + width + ".png", fullPage:true});
      for (const [i,n] of [100,23,3,7,5].entries()) {
        await page.locator("#filters button").nth(i).click();
        assert.equal(await page.locator("#matrix button:not(.dim)").count(), n);
      }
      await page.locator("#matrix button").nth(96).click();
      assert.match(await page.innerText("#item"), /97/);
      await page.locator("#matrix button").nth(24).click();
      assert.match(await page.innerText("#note"), /拦截/);
      await page.getByText("热读优先").click();
      assert.match(await page.innerText("#charts"), /34.40 ms/);
    }
    assert.deepEqual(errors, []);
    console.log("100 rows, all filters, timing tabs, offline and both widths passed");
  } finally { await browser.close(); }
}
run().catch(err => { console.error(err); process.exitCode = 1; });
