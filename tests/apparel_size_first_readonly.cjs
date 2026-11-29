const { chromium }=require('playwright');
const assert=require('node:assert/strict');
const URL='https://xfit.cz/xfit-os-fitness-obleceni-nabidky/';
const expected=['shirt','hoodie','leggings','top','women-shirt','women-shorts','men-shorts','joggers','bra'];
const norm=s=>(s||'').replace(/\s+/gu,' ').trim();
const amount=s=>{const m=norm(s).match(/([\d\s]+,\d{2})\s*Kč/u);assert.ok(m,'Missing displayed CZK price');return Number(m[1].replace(/\s/g,'').replace(',','.'));};
let stage='startup';
(async()=>{const browser=await chromium.launch({headless:true});try{
 for(const width of [375,1280]){
  stage='load '+width;
  const page=await browser.newPage({viewport:{width,height:900}});
  page.setDefaultTimeout(15000);
  await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
  await page.goto(URL,{waitUntil:'domcontentloaded',timeout:45000});
  const nav=page.locator('nav[aria-label="Výběr oblečení"]');
  await nav.waitFor({state:'visible'});
  stage='category '+width;
  assert.equal(await nav.count(),1);
  assert.equal(await nav.evaluate(e=>e.scrollWidth>e.clientWidth+2),false);
  const choices=nav.locator('a[data-xfit-apparel-category]');
  assert.deepEqual(await choices.evaluateAll(es=>es.map(e=>e.dataset.xfitApparelCategory)),expected);
  assert.equal(await page.locator('article.xfit-product-card').count(),27);
  assert.equal(await page.locator('details[id^="xfit-size-picker-"] li[data-xfit-size]').count(),37);
  for(const kind of expected){
   stage='category '+kind+' '+width;
   const a=nav.locator('[data-xfit-apparel-category="'+kind+'"]');
   assert.equal(await a.getAttribute('href'),'#xfit-apparel-'+kind);
   assert.equal(await a.getAttribute('data-google-vignette'),'false');
   assert.equal(await page.locator('#xfit-apparel-'+kind).count(),1);
   const rect=await a.boundingBox();assert.ok(rect&&rect.height>=44&&rect.x>=-1&&rect.x+rect.width<=width+1,'category geometry');
   const picker=page.locator('#xfit-size-picker-'+kind);
   const items=picker.locator('li[data-xfit-size]');
   const sizes=await items.evaluateAll(es=>es.map(e=>e.dataset.xfitSize));
   assert.equal(norm(await a.locator('[data-xfit-category-sizes]').textContent()),'Velikosti: '+sizes.join(', '));
   const prices=await items.locator('strong').allTextContents();
   assert.equal(amount(await a.locator('[data-xfit-category-price]').textContent()),Math.min(...prices.map(amount)));
   stage='size picker '+kind+' '+width;
   const summary=picker.locator('summary');
   if(!await picker.evaluate(e=>e.open))await summary.click();
   assert.equal(await picker.evaluate(e=>e.open),true);
   assert.equal(await picker.evaluate(e=>e.scrollWidth>e.clientWidth+2),false);
   for(const link of await items.locator('a[rel~="sponsored"]').all()){
    const b=await link.boundingBox();assert.ok(b&&b.height>=44&&b.x>=-1&&b.x+b.width<=width+1,'size CTA geometry');
   }
   await summary.click();
   assert.equal(await picker.evaluate(e=>e.open),false);
  }
  stage='product geometry '+width;
  for(const card of await page.locator('article.xfit-product-card').all()){
   assert.equal(await card.evaluate(e=>e.scrollWidth>e.clientWidth+2),false);
   const b=await card.locator('a[rel~="sponsored"]').boundingBox();assert.ok(b&&b.height>=44&&b.x>=-1&&b.x+b.width<=width+1);
  }
  console.log(JSON.stringify({state:'APPAREL_SIZE_FIRST_PUBLIC_VERIFIED',width,categories:9,cards:27,size_choices:37,merchant_clicks:0,wordpress_writes:0}));
  await page.close();
 }
}finally{await browser.close()}})().catch(e=>{console.error('APPAREL_READONLY_FAILED '+stage+' '+e.name+' '+String(e.message).split('\n')[0].slice(0,200));process.exitCode=2});
