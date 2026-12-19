// Run on a synthetic two-question packet only.
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {chromium} = require(process.env.CISP_PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs/promises');

async function run() {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage({viewport:{width:1280, height:800}});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('request', r => { if (r.url().startsWith('http')) errors.push('network'); });
    await page.goto(pathToFileURL(process.argv[2]).href);
    assert.equal(await page.locator('#nav option').count(), 2);
    await page.click('#finish');
    assert.match(await page.textContent('#message'), /未完成项/);
    await page.selectOption('#nav', '0');
    await page.fill('#who', 'local-demo');
    await page.locator('#choices button').first().click();
    await page.fill('#search', '原始 证据');
    await page.locator('#results button').first().click();
    await page.fill('#note', '原文明确');
    assert.match(await page.textContent('#progress'), /1 \/ 2/);
    async function download(id) {
      const done = page.waitForEvent('download');
      await page.click(id);
      return fs.readFile(await (await done).path());
    }
    const draft = await download('#save');
    assert.equal(JSON.parse(draft).attested, false);
    await page.reload();
    await page.setInputFiles('#file', {name:'draft.json', mimeType:'application/json', buffer:draft});
    await page.waitForFunction(() => document.querySelector('#nav').value === '1');
    await page.setViewportSize({width:390, height:844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await page.getByText('资料不足 / 缺图', {exact:true}).click();
    await page.fill('#note', '题干缺图');
    await page.click('#finish');
    assert.match(await page.textContent('#message'), /代号/);
    await page.check('#attest');
    const result = JSON.parse(await download('#finish'));
    assert.equal(result.attested, true);
    assert.equal(result.rows.x.quote, '核实原始证据。');
    assert.equal(result.rows.y.decision, 'insufficient');
    assert.deepEqual(errors, []);
    console.log('offline, draft/import, incomplete, attestation, export and narrow viewport passed');
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode=1; });
