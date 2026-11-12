const {chromium}=require('C:/Users/renzo/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {pathToFileURL}=require('url');const assert=require('assert');
(async()=>{
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1366,height:900}});
const errors=[];page.on('pageerror',e=>errors.push(e.message));
const open=name=>page.goto(pathToFileURL(__dirname+'/'+name+'.html').href);
for(const name of ['drivers','teams','results','career','home','offseason','season']){
 await open(name);await page.screenshot({path:__dirname+'/'+name+'.png',fullPage:true});
 assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)),'Overflow: '+name);
 if(['season','offseason'].includes(name))assert.equal(await page.locator('main details').count(),0);
}
await open('career');await page.selectOption('#mode','single_season');await page.check('#custom-points');
const finish=page.locator('[data-points-editor=finish]');
const count=await finish.locator('.points-cell').count();
await finish.locator('[data-add-position]').click();assert.equal(await finish.locator('.points-cell').count(),count+1);
await finish.locator('[data-remove-position]').click();assert.equal(await finish.locator('.points-cell').count(),count);
await finish.locator('input[type=number]').first().fill('51');await finish.locator('input[type=number]').first().dispatchEvent('input');
assert.equal((await page.locator('[name=finish_points]').inputValue()).split(',')[0],'51');
await finish.getByRole('button',{name:'Increase finish points for P1',exact:true}).click();
assert.equal((await page.locator('[name=finish_points]').inputValue()).split(',')[0],'52');
await page.uncheck('[name=stages]');assert.equal(await page.locator('[name=stage_points]').inputValue(),'');
await page.selectOption('#mode','manager');assert.equal(await page.locator('[name=finish_points]').inputValue(),'');
await page.selectOption('#mode','single_season');await page.check('[name=stages]');
await page.screenshot({path:__dirname+'/points-editor.png',fullPage:true});
await open('drivers');const first=await page.locator('.lookup-table tbody tr').first().locator('td').first().innerText();
await page.locator('[data-lookup-search]').fill(first);assert(await page.locator('.lookup-table tbody tr:visible').count()>0);
assert.equal(await page.locator('[data-lookup-name]').innerText(),first);
await page.locator('[data-lookup-search]').fill('no-such-driver-123');assert.equal(await page.locator('.lookup-table tbody tr:visible').count(),0);
await open('results');assert(await page.locator('td.finish-win').count()>0);assert(await page.locator('td.finish-empty').count()>0);
for(const name of ['drivers','teams','results','career','home','offseason','season']){await open(name);await page.setViewportSize({width:375,height:900});assert(!(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)),'Mobile overflow: '+name);}
assert.deepEqual(errors,[]);console.log('Seven routes render; points controls, search, finish colors, recap visibility and mobile overflow checks passed.');
await browser.close();
})().catch(e=>{console.error(e);process.exitCode=1});
