const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {navigatePublicGet} = require('../scripts/xfit_mobile_navigation.cjs');
const URL = 'https://xfit.cz/xfit-os-orechy-a-seminka-porovnani/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-nuts_seeds-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 2 && links.length <= 39);
    const expectedNav=await page.locator('#xfit-nuts-nav [data-xfit-nuts-kind]').allTextContents();
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await navigatePublicGet(page,URL,{timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    const nav=page.locator('#xfit-nuts-nav');
    assert.equal(await nav.count(),1);
    assert.equal(await nav.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(const a of await nav.locator('a').all()){
      const box=await a.boundingBox();
      assert.ok(box&&box.height>=44&&box.x>=-1&&box.x+box.width<=376);
      assert.equal(await page.locator(await a.getAttribute('href')).count(),1);
    }
    const cards = page.locator('article.xfit-product-card[id^="xfit-nuts-offer-"]');
    assert.equal(await cards.count(),links.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    const overviews = page.locator('section[id^="xfit-nuts-compare-"]');
    assert.ok(await overviews.count()>=1 && await overviews.count()<=13);
    const tiles=nav.locator('[data-xfit-nuts-kind]');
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
      const kind=await tile.getAttribute('data-xfit-nuts-kind');
      const seed=['chia','pumpkin','sunflower','hemp','flax'].includes(kind);
      assert.equal(await tile.locator('xpath=ancestor::div[@role="group"]').getAttribute('aria-label'),seed?'Semínka':'Ořechy a arašídy');
    }
    const choices=overviews.locator('a[data-xfit-nuts-compare]');
    assert.equal(await choices.count(),links.length);
    const normal=t=>t.replace(/\s+/gu,' ').trim();
    for(const overview of await overviews.all()){
      assert.equal(await overview.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
      const amounts=[];
      for(const choice of await overview.locator('a[data-xfit-nuts-compare]').all()){
        const raw=normal(await choice.locator('[data-xfit-compare-pack]').textContent());
        const mass=Number(raw.split('g')[0].replace(/\s/g,''));
        const price=moneyValue(raw.split('·')[1].split('za balení')[0]);
        const packs=Math.ceil(300/mass);
        const checkout=moneyValue((await choice.locator('[data-xfit-recipe-checkout]').textContent()).split(':')[1]);
        const consumed=moneyValue((await choice.locator('[data-xfit-recipe-consumption]').textContent()).split(':')[1]);
        assert.ok(Math.abs(checkout-packs*price)<0.011);
        assert.ok(Math.abs(consumed-300*price/mass)<0.011);
        assert.equal(normal(await choice.locator('[data-xfit-recipe-packs]').textContent()),'Balení: '+packs+' · zůstane '+(packs*mass-300)+' g');
        amounts.push({checkout,href:await choice.getAttribute('href')});
      }
      const best=overview.locator('[data-xfit-recipe-best]');
      assert.equal(await best.count(),1);
      const min=Math.min(...amounts.map(x=>x.checkout));
      assert.equal(moneyValue(await best.locator('[data-xfit-recipe-min]').textContent()),min);
      assert.ok(amounts.filter(x=>x.checkout===min).map(x=>x.href).includes(await best.locator('a').getAttribute('href')));
    }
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
      assert.ok(normal(await c.locator('p').filter({hasText:'Modelový přídavek 10 g:'}).textContent()).includes('Modelový přídavek '+portion));
      const rawPack=normal(await choice.locator('[data-xfit-compare-pack]').textContent());
      const mass=Number(rawPack.split('g')[0].replace(/\s/g,''));
      const yieldCount=Number((await choice.locator('[data-xfit-compare-yield]').textContent()).split(':')[1]);
      assert.equal(yieldCount,Math.floor(mass/10));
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
    await page.screenshot({path:'reports/browser-qa/nuts_seeds-'+phase+'.png'});
    console.log(JSON.stringify({state:'NUTS_SEEDS_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,category_price_nav_verified:true,recipe_yield_verified:true,whole_pack_checkout_verified:true,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(error=>{console.error('NUTS_SEEDS_MOBILE_QA_FAILED: '+error.name+': '+String(error.message||'').split('\n')[0].slice(0,120));process.exitCode=2;});
