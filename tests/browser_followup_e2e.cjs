"use strict";

const assert = require("node:assert/strict");
const {registerAndCreateThread} = require("./browser_auth.cjs");
const {chromium} = require(process.argv[2] || "playwright");

async function main() {
  const browser = await chromium.launch({headless: true, executablePath: process.argv[3] || undefined});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", err => errors.push(err.message));
    await page.goto(process.argv[4]);
    await registerAndCreateThread(page);
    await page.click("#tab-quiz");
    await page.selectOption("#quiz-mode", "diagnostic");
    await page.selectOption("#diagnostic-domains", [{index: 0}, {index: 1}]);
    await page.click("#diagnostic-start");
    const seen = new Set();
    for (let i = 0; i < 12; ++i) {
      await page.waitForSelector("#q-options .option:not(.locked), #diagnostic-followup:visible");
      if (await page.isVisible("#diagnostic-followup")) break;
      const stem = await page.innerText("#q-stem");
      seen.add(stem);
      // The demo swaps the correct option for the second scenario.
      const choice = i < 4 && stem.includes("情景2") ? 1 : 0;
      await page.locator("#q-options .option:not(.locked)").nth(choice).click();
      await page.waitForFunction(old => document.querySelector("#q-stem").innerText !== old
        || document.querySelector("#diagnostic-followup").offsetWidth > 0, stem);
    }
    const followup = page.waitForResponse(r => r.url().endsWith("/followup"));
    await page.click("#diagnostic-followup");
    const response = await followup;
    assert.equal(response.headers()["cache-control"], "no-store");
    const {question} = await response.json();
    assert(!("answer" in question || "analysis" in question));
    await page.locator("#q-calibration").filter({hasText: "复核练习"}).waitFor();
    assert.equal(await page.inputValue("#quiz-mode"), "weak");
    assert(!seen.has(await page.innerText("#q-stem")));
    const receipt = page.waitForResponse(r => r.url().endsWith("/quiz/answer"));
    await page.locator("#q-options .option:not(.locked)").first().click();
    assert.equal((await receipt).status(), 200);
    await page.waitForSelector("#q-feedback");
    const next = await page.request.get(response.url());
    assert.equal(next.status(), 200);
    assert.notEqual((await next.json()).question?.id, question.id);
    assert.deepEqual(errors, []);
    console.log("PASS diagnostic to fresh practice", seen.size);
  } finally {
    await browser.close();
  }
}

main().catch(err => { console.error(err); process.exitCode = 1; });
