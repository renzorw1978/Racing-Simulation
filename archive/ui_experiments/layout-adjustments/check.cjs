const {chromium}=require('C:/Users/renzo/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {pathToFileURL}=require('url');const assert=require('assert');
(async()=>{const browser=await chromium.launch({channel:'msedge',headless:true});const page=await browser.newPage({viewport:{width:1366,height:900}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
const open=n=>page.goto(pathToFileURL(__dirname+'/'+n+'.html').href);
await open('recap');const heights=await page.locator('.offseason-recap>section').evaluateAll(a=>a.map(e=>e.getBoundingClientRect().height));assert(heights.every(h=>Math.abs(h-290)<1));
assert(await page.locator('.offseason-recap .table-scroll').first().evaluate(e=>{e.scrollTop=100;return e.scrollTop>0&&e.scrollHeight>e.clientHeight}));
await open('career');const slot=await page.locator('.save-name-group input[name=slot]').boundingBox(),box=await page.locator('[name=overwrite]').boundingBox();assert(box.y>=slot.y+slot.height);
await page.screenshot({path:__dirname+'/career.png',fullPage:true});
await open('expansion');const launch=await page.locator('.action-expansion>button').boundingBox(),form=await page.locator('.action-expansion').boundingBox(),number=await page.locator('[name=number]').boundingBox();assert(launch.y>=number.y+number.height);assert(Math.abs(launch.x+launch.width-form.x-form.width)<2);
await page.screenshot({path:__dirname+'/expansion.png',fullPage:true});
await open('cars');const buy=await page.locator('.action-car>button').boundingBox(),car=await page.locator('.action-car input[name=number]').boundingBox();assert(Math.abs(buy.y+buy.height-car.y-car.height)<2);
for(const n of ['career','recap','cars','expansion']){await open(n);await page.setViewportSize({width:375,height:850});assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)),n);}
assert.deepEqual(errors,[]);console.log('Equal report heights, independent scrolling, checkbox below save name, right-aligned launch, aligned car purchase and mobile layouts verified.');await browser.close();})().catch(e=>{console.error(e);process.exitCode=1});
