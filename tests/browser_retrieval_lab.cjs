const assert = require("node:assert/strict");
const {pathToFileURL}=require("node:url");
const {chromium}=require(process.env.CISP_PLAYWRIGHT_MODULE||"playwright");

async function main(){
  const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH});
  try{
    const page=await browser.newPage();
    const errors=[];
    page.on("pageerror",e=>errors.push(String(e)));
    page.on("request",r=>{if(!r.url().startsWith("file:"))errors.push(r.url())});
    for(const width of [1300,390]){
      await page.setViewportSize({width,height:930});
      await page.goto(pathToFileURL("docs/engineering-delivery/retrieval-lab-20261220/lab.html").href);
      if(process.env.QA_SCREENSHOT_DIR)await page.screenshot({path:process.env.QA_SCREENSHOT_DIR+"/retrieval-"+width+".png"});
      await page.getByText("员工",{exact:true}).first().click();
      assert.equal(await page.locator("#bars .row").first().getAttribute("data-source"),"at-2");
      await page.locator("#reset").click();
      await page.locator("#weak").click();
      assert.equal(await page.locator("#pick option").count(),5);
      await page.locator("#next").click();
      await page.locator("#back").click();
      assert.equal(await page.inputValue("#pick"),"15");
      await page.locator("#weak").click();
      const count=await page.evaluate(()=>{
        const rows=JSON.parse(document.getElementById("dataset").textContent).rows;
        const pick=document.querySelector("#pick");
        const order=()=>Array.from(document.querySelectorAll("#bars .row"),r=>r.dataset.source).join(",");
        let n=0;
        rows.forEach((row,i)=>{
          pick.value=String(i);
          pick.dispatchEvent(new Event("change"));
          if(row.base.join(",")!==order())throw new Error("Baseline mismatch "+i);
          const buttons=[...document.querySelectorAll("#tokens button:enabled:not(#reset)")];
          for(const button of buttons){
            button.click();
            if(row.masks[button.textContent].join(",")!==order())throw new Error("Mask mismatch "+i);
            if(document.documentElement.scrollWidth>innerWidth)throw new Error("Overflow "+i);
            n++;button.click();
          }
          for(const button of buttons)button.click();
          if(order())throw new Error("Empty case "+i);
          document.getElementById("reset").click();
          if(row.base.join(",")!==order())throw new Error("Reset "+i);
        });
        return n;
      });
      assert.equal(count,205);
    }
    assert.deepEqual(errors,[]);
    console.log("32 questions and 205 masks verified at both widths");
  }finally{await browser.close()}
}
main().catch(err=>{console.error(err);process.exitCode=1});
