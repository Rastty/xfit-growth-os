const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const URL='https://xfit.cz/xfit-os-syrovatkovy-protein-porovnani/';
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  for(const width of [375,1280]){
   const page=await browser.newPage({viewport:{width,height:900}});
   await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
   await page.goto(URL,{waitUntil:'domcontentloaded',timeout:60000});
   const comparison=page.locator('#xfit-whey-compare');
   await comparison.waitFor({state:'visible',timeout:15000});
   const cards=page.locator('article.xfit-product-card');
   const choices=comparison.locator('a[data-xfit-whey-compare]');
   const count=await cards.count();
   assert.ok(count>=2&&count<=6);
   assert.equal(await choices.count(),count);
   assert.ok(await comparison.evaluate(el=>el.classList.contains('google-anno-skip')));
   const parseMoney=t=>Number(t.replace(/[^\d,]/gu,'').replace(',','.'));
   const min=await comparison.locator('[data-xfit-whey-checkout-min]').textContent();
   const values=(await choices.locator('[data-xfit-whey-checkout]').allTextContents()).map(t=>parseMoney(t.split(': ')[1]));
   assert.equal(parseMoney(min),Math.min(...values));
   const winner=await comparison.locator('[data-xfit-whey-lowest-checkout] a').getAttribute('href');
   assert.equal(values[Number(winner.split('-').pop())-1],Math.min(...values));
   assert.equal(await page.locator(winner).count(),1);
   assert.equal(await comparison.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
   for(let i=0;i<count;i++){
    const c=cards.nth(i),a=choices.nth(i);
    assert.equal(await a.getAttribute('href'),'#'+await c.getAttribute('id'));
    const normal=t=>t.replace(/\s+/gu,' ').trim();
    const title=normal(await c.locator('h3').textContent());
    const summaryTitle=normal(await a.locator('strong').first().textContent());
    const renderedEqual=(await a.innerText()).includes((await c.locator('h3').innerText()).trim());
    assert.equal(summaryTitle,title,'Exact normalized title differs');
    if(!renderedEqual) console.log(JSON.stringify({state:'RENDERED_TITLE_DIFFERS_BUT_DOM_MATCHES',width,index:i+1}));
    assert.ok(normal(await a.textContent()).includes('/ 100 g prášku'));
    const summary=await a.locator('span').first().textContent();
    const m=summary.match(/(\d+) g · (.+) Kč za balení/u);
    assert.ok(m);
    const mass=Number(m[1]),price=parseMoney(m[2]),packs=Math.ceil(900/mass);
    assert.equal(values[i],Math.round(price*packs*100)/100);
    assert.equal(parseMoney((await a.locator('[data-xfit-whey-consumed]').textContent()).split(': ')[1]),Math.round(price*900/mass*100)/100);
    assert.equal(parseMoney((await a.locator('[data-xfit-whey-portion]').textContent()).split(': ')[1]),Math.round(price*30/mass*100)/100);
    assert.equal(await a.locator('[data-xfit-whey-packs]').textContent(),'Balení: '+packs+' · zůstane '+(packs*mass-900)+' g');
    assert.equal(await c.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(const link of [a,c.locator('a[rel~="sponsored"]')]){
     const b=await link.boundingBox();
     assert.ok(b&&b.height>=44&&b.x>=-1&&b.x+b.width<=width+1,'invalid geometry');
    }
   }
   await choices.first().click();
   assert.equal(new global.URL(page.url()).hash,'#xfit-offer-1');
   console.log(JSON.stringify({state:'WHEY_COMPARISON_LIVE_VERIFIED',width,cards:count,checkout_model_verified:true,merchant_clicks:0}));
   await page.close();
  }
 }finally{await browser.close()}
})().catch(err=>{console.error('WHEY_COMPARISON_QA_FAILED: '+err.name+' '+String(err.message||'').slice(0,200));process.exitCode=2});
