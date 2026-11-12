const {chromium}=require('C:/Users/renzo/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {pathToFileURL}=require('url');const assert=require('assert');
(async()=>{const browser=await chromium.launch({channel:'msedge',headless:true});const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
for(const width of [1366,1024,375]){
await page.setViewportSize({width,height:900});
await page.goto(pathToFileURL(__dirname+'/drivers.html').href);
assert.equal(await page.locator('.lookup-preview dt[title="Short Intermediate"]').innerText(),'Short inter.');
assert(await page.locator('.lookup-preview dt').evaluateAll(items=>items.every(e=>e.scrollWidth<=e.clientWidth&&e.getBoundingClientRect().height<=17)));
const widths=await page.locator('.lookup-preview dl>div').evaluateAll(items=>items.map(e=>e.getBoundingClientRect().width));assert(Math.max(...widths)-Math.min(...widths)<1);
await page.goto(pathToFileURL(__dirname+'/market.html').href);
assert.equal(await page.locator('#grades .grade[title="Short Intermediate"]').count(),1);
assert(await page.locator('#grades .grade').evaluateAll(items=>items.every(e=>e.scrollWidth<=e.clientWidth)));
}
assert.deepEqual(errors,[]);console.log('Spotlight labels fit, columns have equal widths, and both pages work at 1366, 1024 and 375 pixels.');await browser.close();})().catch(e=>{console.error(e);process.exit(1)});
