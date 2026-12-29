const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {navigatePublicGet} = require('../scripts/xfit_mobile_navigation.cjs');
const URL = 'https://xfit.cz/xfit-os-arasidova-a-orechova-masla/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-nut_butter-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 2 && links.length <= 9);
    const nav=page.locator('#xfit-butter-category-nav-v2');
    const expected=await nav.locator('[data-xfit-butter-kind]').allTextContents();
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await navigatePublicGet(page,URL,{timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    const cards = page.locator('article.xfit-product-card[id^="xfit-butter-offer-"]');
    assert.equal(await cards.count(),links.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    const overviews = page.locator('section[id^="xfit-butter-compare-"]');
    assert.ok(await overviews.count()>=1 && await overviews.count()<=3);
    assert.equal(await nav.count(),1);
    const categoryTiles=nav.locator('[data-xfit-butter-kind]');
    const clean=t=>t.replace(/\s+/gu,' ').trim();
    assert.deepEqual((await categoryTiles.allTextContents()).map(clean),expected.map(clean));
    assert.equal(await categoryTiles.count(),await overviews.count());
    assert.equal(await nav.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(let i=0;i<await categoryTiles.count();i++){
      const tile=categoryTiles.nth(i);
      const target=page.locator(await tile.getAttribute('href'));
      assert.equal(await target.count(),1);
      const box=await tile.boundingBox();
      assert.ok(box && box.height>=44 && box.x>=-1 && box.x+box.width<=376);
      const moneyValue=t=>Number(t.replace(/[^\d,]/gu,'').replace(',','.'));
      const packs=await target.locator('[data-xfit-compare-pack]').allTextContents();
      const packValues=packs.map(t=>moneyValue(t.split('·')[1].split('za balení')[0]));
      const units=await target.locator('[data-xfit-compare-unit]').allTextContents();
      const unitValues=units.map(t=>moneyValue(t.split('/')[0]));
      const checkoutValues=(await target.locator('[data-xfit-butter-checkout]').allTextContents()).map(t=>moneyValue(t.split(':')[1]));
      assert.equal(moneyValue(await tile.locator('[data-xfit-butter-checkout-nav]').textContent()),Math.min(...checkoutValues));
      assert.equal(moneyValue(await target.locator('[data-xfit-butter-checkout-min]').textContent()),Math.min(...checkoutValues));
      const winner=await target.locator('[data-xfit-butter-best-checkout] a').getAttribute('href');
      const index=(await target.locator('a[data-xfit-butter-compare]').evaluateAll(xs=>xs.map(a=>a.getAttribute('href')))).indexOf(winner);
      assert.ok(index>=0&&checkoutValues[index]===Math.min(...checkoutValues));
      assert.equal(moneyValue(await tile.locator('[data-xfit-butter-pack-min]').textContent()),Math.min(...packValues));
      assert.equal(moneyValue(await tile.locator('[data-xfit-butter-unit-min]').textContent()),Math.min(...unitValues));
    }
    const choices=overviews.locator('a[data-xfit-butter-compare]');
    assert.equal(await choices.count(),links.length);
    const normal=t=>t.replace(/\s+/gu,' ').trim();
    for(let i=0;i<await overviews.count();i++) assert.equal(await overviews.nth(i).evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(let i=0;i<links.length;i++){
      const c=cards.nth(i);
      const choice=choices.nth(i);
      assert.equal(await choice.getAttribute('href'),'#'+await c.getAttribute('id'));
      assert.equal(await choice.getAttribute('data-google-vignette'),'false');
      assert.equal(normal(await choice.locator('[data-xfit-compare-title]').textContent()),normal(await c.locator('h3').textContent()));
      const pack=normal(await c.locator('p strong').first().textContent());
      const unit=normal(await c.locator('p strong').nth(1).textContent());
      assert.ok(normal(await choice.locator('[data-xfit-compare-pack]').textContent()).includes(pack+' za balení'));
      assert.equal(normal(await choice.locator('[data-xfit-compare-unit]').textContent()),unit+' / 100 g výrobku');
      const rawPack=await choice.locator('[data-xfit-compare-pack]').textContent();
      const mass=Number(rawPack.split('g')[0].trim());
      const moneyValue=t=>Number(t.replace(/[^\d,]/gu,'').replace(',','.'));
      const price=moneyValue(rawPack.split('·')[1].split('za balení')[0]);
      const count=Math.ceil(300/mass);
      assert.ok(mass>0&&price>0);
      assert.ok(Math.abs(moneyValue((await choice.locator('[data-xfit-butter-checkout]').textContent()).split(':')[1])-price*count)<0.011);
      assert.equal(normal(await choice.locator('[data-xfit-butter-packs]').textContent()),'Balení: '+count+' · zůstane '+(count*mass-300)+' g');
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
    await page.screenshot({path:'reports/browser-qa/nut-butter-'+phase+'.png'});
    console.log(JSON.stringify({state:'NUT_BUTTER_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,category_price_nav_verified:true,whole_pack_checkout_verified:true,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(error=>{console.error('NUT_BUTTER_MOBILE_QA_FAILED: '+error.name+' '+String(error.message||'').slice(0,120));process.exitCode=2;});
