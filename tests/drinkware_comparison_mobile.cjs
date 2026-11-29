const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const URL = 'https://xfit.cz/xfit-os-sejkry-a-sportovni-lahve/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-drinkware-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 3 && links.length <= 8);
    const purpose=page.locator('#xfit-drink-purpose-nav-v1');
    const expectedPurpose=await purpose.locator('[data-xfit-drink-purpose]').allTextContents();
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await page.goto(URL,{waitUntil:'domcontentloaded',timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    assert.equal(await purpose.count(),1);
    const normalize=t=>t.replace(/\s+/gu,' ').trim();
    assert.deepEqual((await purpose.locator('[data-xfit-drink-purpose]').allTextContents()).map(normalize),expectedPurpose.map(normalize));
    for(const id of ['shaker','bottle']){
      const tile=purpose.locator('[data-xfit-drink-purpose="'+id+'"]');
      const box=await tile.boundingBox();
      assert.ok(box && box.height>=44 && box.x>=-1 && box.x+box.width<=376);
      assert.equal(await page.locator(await tile.getAttribute('href')).count(),1);
    }
    assert.equal(await page.locator('#xfit-drink-total-cost').count(),1);
    assert.equal(await purpose.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    const cards = page.locator('article.xfit-product-card[id^="xfit-drink-offer-"]');
    assert.equal(await cards.count(),links.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    const overviews = page.locator('section[id^="xfit-drink-compare-"]');
    assert.equal(await overviews.count(),2);
    const choices=overviews.locator('a[data-xfit-drink-compare]');
    assert.equal(await choices.count(),links.length);
    const normal=t=>t.replace(/\s+/gu,' ').trim();
    for(let i=0;i<2;i++) assert.equal(await overviews.nth(i).evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(let i=0;i<links.length;i++){
      const c=cards.nth(i);
      const choice=choices.nth(i);
      assert.equal(await choice.getAttribute('href'),'#'+await c.getAttribute('id'));
      assert.equal(await choice.getAttribute('data-google-vignette'),'false');
      assert.equal(normal(await choice.locator('[data-xfit-compare-title]').textContent()),normal(await c.locator('h3').textContent()));
      const price=normal(await c.locator('p strong').first().textContent()).replace(/^Cena nabídky:\s*/u,'');
      assert.equal(normal(await choice.locator('strong').nth(1).textContent()),price);
      const tap=await choice.boundingBox();
      assert.ok(tap && tap.height>=44 && tap.x>=-1 && tap.x+tap.width<=376,'Overview geometry');
      const a=c.locator('a[rel~="sponsored"]');
      const box=await a.boundingBox();
      assert.ok(box && box.height>=44 && box.x>=-1 && box.x+box.width<=376,'CTA geometry');
      const overflow=await c.evaluate(el=>el.scrollWidth>el.clientWidth+2);
      assert.equal(overflow,false,'Card horizontal overflow');
    }
    fs.mkdirSync('reports/browser-qa',{recursive:true});
    await cards.first().scrollIntoViewIfNeeded();
    await page.screenshot({path:'reports/browser-qa/drinkware-'+phase+'.png'});
    console.log(JSON.stringify({state:'DRINKWARE_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,purpose_nav_verified:true,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(error=>{console.error('DRINKWARE_MOBILE_QA_FAILED: '+error.name+' '+String(error.message||'').slice(0,100));process.exitCode=2;});
