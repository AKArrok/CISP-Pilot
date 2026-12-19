const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const {readFileSync} = require("node:fs");
const {chromium} = require(process.env.CISP_PLAYWRIGHT_MODULE || "playwright");
const dir = "docs/engineering-delivery/diagnostic-coverage-20261220/";
const rounds = ["curves","confirm"].map(k=>JSON.parse(readFileSync(dir+k+".json","utf8")));

async function run() {
  const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", err => errors.push(err.message));
    page.on("request", req => { if (!req.url().startsWith("file:")) errors.push("remote resource"); });
    for (const width of [1300, 390]) {
      await page.setViewportSize({width,height:930});
      await page.goto(pathToFileURL(dir+"diagnostic.html").href);
      if(process.env.QA_SCREENSHOT_DIR) await page.screenshot({path:process.env.QA_SCREENSHOT_DIR+"/diagnostic-"+width+".png"});
      for(const [index,round] of rounds.entries()){
        await page.locator("#round button").nth(index).click();
        for (const [key,g] of Object.entries(round.groups)){
          await page.locator("#noise button").nth(Number(g.noisy)).click();
          await page.locator("#wrong button").nth(g.wrong).click();
          assert.equal(await page.locator(".row").count(),10);
          const rows=await page.locator(".row .values b").allTextContents();
          const expected=g.budget.opportunities.flatMap((n,j)=>[g.budget,g.permuted].map(x=>(100*x.covered[j]/n).toFixed(2)+"%"));
          assert.deepEqual(rows,expected,key);
          await page.locator(".row").nth(8).click();
          assert.ok((await page.innerText("#counts")).includes(g.permuted.covered[8]+" / "+g.permuted.opportunities[8]));
          for(let cap=6;cap<=12;cap++){
            await page.locator("#cap").fill(String(cap));
            assert.equal(await page.locator("#amount").textContent(),String(cap));
            const values=await page.locator("#table .data:not(.head)").allTextContents();
            const policies=Object.values(g).filter(x=>x.curve);
            assert.equal(values.length,policies.length);
            policies.forEach(({curve},i)=>{
              const row=curve[cap-6];
              for(const value of [(row.recall*100).toFixed(2)+"%",(row.false_positive_rate*100).toFixed(2)+"%",row.brier.toFixed(4),row.ece.toFixed(4),row.questions.toFixed(2)]){
                assert.ok(values[i].includes(value),key+" #"+cap+" expected "+value);
              }
            });
          }
          assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
        }
      }
    }
    assert.deepEqual(errors,[]);
    console.log("Offline diagnostic comparison passed on desktop and mobile");
  } finally {
    await browser.close();
  }
}

run().catch(err=>{ console.error(err); process.exitCode=1; });
