const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {navigatePublicGet} = require('../scripts/xfit_mobile_navigation.cjs');
const URL = 'https://xfit.cz/xfit-os-maltodextrin-dextroza-sacharidy-porovnani/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-carbohydrate-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 2 && links.length <= 9);
    const expectedNav=await page.locator('#xfit-carbohydrate-nav [data-xfit-carbohydrate-kind]').allTextContents();
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await navigatePublicGet(page,URL,{timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    const nav=page.locator('#xfit-carbohydrate-nav');
    assert.equal(await nav.count(),1);
    assert.ok(await nav.evaluate(el=>el.classList.contains('google-anno-skip')));
    for(const id of ['#xfit-carb-short','#xfit-carb-endurance'])assert.equal(await page.locator(id).count(),1);
    assert.equal(await nav.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(const a of await nav.locator('a').all()){
      const box=await a.boundingBox();
      assert.ok(box&&box.height>=44&&box.x>=-1&&box.x+box.width<=376);
      assert.equal(await page.locator(await a.getAttribute('href')).count(),1);
    }
    const cards = page.locator('article.xfit-product-card[id^="xfit-carbohydrate-offer-"]');
    assert.equal(await cards.count(),links.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    const overviews = page.locator('section[id^="xfit-carbohydrate-compare-"]');
    assert.ok(await overviews.count()>=1 && await overviews.count()<=3);
    const tiles=nav.locator('[data-xfit-carbohydrate-kind]');
    const clean=t=>t.replace(/\s+/gu,' ').trim();
    assert.deepEqual((await tiles.allTextContents()).map(clean),expectedNav.map(clean));
    assert.equal(await tiles.count(),await overviews.count());
    const moneyValue=t=>Number(t.replace(/[^\d,]/gu,'').replace(',','.'));
    for(const tile of await tiles.all()){
      const target=page.locator(await tile.getAttribute('href'));
      const packs=(await target.locator('[data-xfit-compare-pack]').allTextContents()).map(t=>moneyValue(t.split('·')[1].split('za balení')[0]));
      const units=(await target.locator('[data-xfit-compare-unit]').allTextContents()).map(t=>moneyValue(t.split('/')[0]));
      const portions=(await target.locator('[data-xfit-compare-portion]').allTextContents()).map(t=>moneyValue(t.split(':')[1]));
      assert.equal(moneyValue(await tile.locator('[data-xfit-pack-min]').textContent()),Math.min(...packs));
      assert.equal(moneyValue(await tile.locator('[data-xfit-unit-min]').textContent()),Math.min(...units));
      assert.equal(moneyValue(await tile.locator('[data-xfit-portion-min]').textContent()),Math.min(...portions));
      const costs=(await target.locator('[data-xfit-carb-checkout]').allTextContents()).map(t=>moneyValue(t.split(': ')[1]));
      assert.equal(moneyValue(await tile.locator('[data-xfit-checkout-nav-min]').textContent()),Math.min(...costs));
      assert.equal(moneyValue(await target.locator('[data-xfit-carb-checkout-min]').textContent()),Math.min(...costs));
      const winner=await target.locator('[data-xfit-carb-best-checkout] a').getAttribute('href');
      const matching=target.locator('a[data-xfit-carbohydrate-compare][href="'+winner+'"]');
      assert.equal(await matching.count(),1);
      assert.equal(moneyValue((await matching.locator('[data-xfit-carb-checkout]').textContent()).split(': ')[1]),Math.min(...costs));
    }
    const choices=overviews.locator('a[data-xfit-carbohydrate-compare]');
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
      const portion=normal(await choice.locator('[data-xfit-compare-portion]').textContent());
      assert.ok(normal(await c.locator('p').filter({hasText:'Model 30 g:'}).textContent()).includes('Model '+portion));
      const rawPack=normal(await choice.locator('[data-xfit-compare-pack]').textContent());
      const mass=Number(rawPack.split('g')[0].replace(/\s/g,''));
      const monthly=moneyValue((await choice.locator('[data-xfit-compare-month]').textContent()).split(':')[1]);
      assert.ok(Math.abs(monthly-moneyValue(pack)*300/mass)<0.011);
      const n=Math.ceil(1000/mass);
      assert.ok(Math.abs(moneyValue((await choice.locator('[data-xfit-carb-checkout]').textContent()).split(': ')[1])-moneyValue(pack)*n)<0.011);
      assert.equal(await choice.locator('[data-xfit-carb-packs]').textContent(),'Balení: '+n+' · zůstane '+(n*mass-1000)+' g');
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
    await page.screenshot({path:'reports/browser-qa/carbohydrate-'+phase+'.png'});
    console.log(JSON.stringify({state:'CARBOHYDRATE_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,category_price_nav_verified:true,model_cost_verified:true,whole_pack_checkout_verified:true,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(error=>{console.error('CARBOHYDRATE_MOBILE_QA_FAILED: '+error.name+': '+String(error.message||'').split('\n')[0].slice(0,120));process.exitCode=2;});
