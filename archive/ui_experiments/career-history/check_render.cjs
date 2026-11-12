const {chromium}=require('C:/Users/renzo/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');const {pathToFileURL}=require('url');const assert=require('assert');
(async()=>{const b=await chromium.launch({channel:'msedge',headless:true});const p=await b.newPage({viewport:{width:1366,height:900}});const errors=[];p.on('pageerror',e=>errors.push(e.message));
await p.goto(pathToFileURL(__dirname+'/history.html').href+'#world-history');
const panels=await p.locator('.year-history-grid').first().locator(':scope>section').evaluateAll(a=>a.map(e=>({x:e.offsetLeft,y:e.offsetTop,h:e.offsetHeight,w:e.offsetWidth})));assert.equal(panels.length,4);assert(panels.every(e=>e.h===320));assert.equal(panels[0].y,panels[1].y);assert.equal(panels[2].y,panels[3].y);assert(panels[2].y>panels[0].y);
assert(await p.locator('.year-history-grid .table-scroll').first().evaluate(e=>{e.scrollTop=100;return e.scrollTop>0;}));
await p.screenshot({path:__dirname+'/history.png',fullPage:true});
await p.goto(pathToFileURL(__dirname+'/profile.html').href);assert.equal(await p.locator('.career-history-grid>section').count(),4);await p.screenshot({path:__dirname+'/profile.png',fullPage:true});
await p.setViewportSize({width:375,height:850});assert(!(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth)));assert.deepEqual(errors,[]);await b.close();console.log('Yearly 2×2 panels have equal heights and scroll; archived career profile shows four series without browser errors.');})().catch(e=>{console.error(e);process.exit(1)});
