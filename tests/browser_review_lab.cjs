const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function verify() {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage({offline: true});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.on("request", req => {
      if (!req.url().startsWith("file:")) errors.push("Unexpected request");
    });
    for (const width of [320, 390, 1120]) {
      await page.setViewportSize({width, height: 900});
      await page.goto(pathToFileURL(process.argv[2]).href);
      await page.locator("details summary").click();
      assert.equal(await page.locator("#plans tr").count(), 2);
      await page.evaluate(() => {
        const el = id => document.getElementById(id);
        const check = (ok, info) => { if (!ok) throw new Error(info); };
        const fits = () => check(document.documentElement.scrollWidth <= innerWidth, "overflow");
        for (const tab of document.querySelectorAll("[data-case]")) {
          tab.click();
          for (let n = 1; n <= 40; n++) {
            el("sample").value = n;
            el("sample").dispatchEvent(new Event("input"));
            check(el("position").textContent === "线程 " + n + " / 40", "stale thread");
            check(document.querySelectorAll(".card").length === 15, "missing cards");
            for (let i = 0; i < 4; i++) {
              check(el("fifo").children[i].textContent === el("mixed").children[i].textContent, "first four");
            }
            fits();
          }
        }
        for (const share of [10, 80]) {
          for (const daily of [0, 3, 5, 7]) {
            el("share").value = share;
            el("daily").value = daily;
            el("daily").dispatchEvent(new Event("change"));
            const table = el("simulation");
            check(table.querySelectorAll("td").length === 9, "missing summaries");
            check(!table.textContent.includes("NaN"), "invalid metric");
            check(el("queue").textContent.includes("各剩 " + Math.max(0, 60 + (daily - 5) * 30) + " 题"), "backlog");
            fits();
          }
        }
      });
      await page.reload();
      await page.selectOption("#share", "10");
      const uniform = await page.innerText("#simulation");
      await page.selectOption("#share", "80");
      assert.notEqual(await page.innerText("#simulation"), uniform);
      if (process.argv[3]) await page.screenshot({path: process.argv[3] + width + ".png", fullPage: true});
      console.log("PASS offline", width, "160 queues, 8 arrival scenarios");
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
verify().catch(err => { console.error(err); process.exitCode = 1; });
