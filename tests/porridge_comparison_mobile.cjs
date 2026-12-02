const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const URL = 'https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-porridge-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 2 && links.length <= 21);
    const expectedNav=await page.locator('#xfit-porridge-nav [data-xfit-porridge-kind]').allTextContents();
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await page.goto(URL,{waitUntil:'domcontentloaded',timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    const nav=page.locator('#xfit-porridge-nav');
    assert.equal(await nav.count(),1);
    assert.equal(await nav.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(const a of await nav.locator('a').all()){
      const box=await a.boundingBox();
      assert.ok(box&&box.height>=44&&box.x>=-1&&box.x+box.width<=376);
      assert.equal(await page.locator(await a.getAttribute('href')).count(),1);
    }
    const cards = page.locator('article.xfit-product-card[id^="xfit-porridge-offer-"]');
    assert.equal(await cards.count(),links.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    const overviews = page.locator('section[id^="xfit-porridge-compare-"]');
    assert.ok(await overviews.count()>=1 && await overviews.count()<=7);
    const tiles=nav.locator('[data-xfit-porridge-kind]');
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
    }
    const choices=overviews.locator('a[data-xfit-porridge-compare]');
    assert.equal(await choices.count(),links.length);
    const normal=t=>t.replace(/\s+/gu,' ').trim();
    for(const overview of await overviews.all()){
      assert.equal(await overview.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
      const groupChoices=await overview.locator('a[data-xfit-porridge-compare]').all();
      const amounts=[];
      for(const choice of groupChoices){
        const raw=normal(await choice.locator('[data-xfit-compare-pack]').textContent());
        const mass=Number(raw.split('g')[0].replace(/\s/g,''));
        const price=moneyValue(raw.split('·')[1].split('za balení')[0]);
        const packs=Math.ceil(1500/mass);
        const checkout=moneyValue((await choice.locator('[data-xfit-porridge-checkout]').textContent()).split(':')[1]);
        assert.ok(Math.abs(checkout-packs*price)<0.011);
        assert.equal(normal(await choice.locator('[data-xfit-porridge-packs]').textContent()),'Balení: '+packs+' · zůstane '+(packs*mass-1500)+' g');
        amounts.push({checkout,href:await choice.getAttribute('href')});
      }
      const best=overview.locator('[data-xfit-porridge-best-checkout]');
      assert.equal(await best.count(),1);
      const min=Math.min(...amounts.map(x=>x.checkout));
      assert.equal(moneyValue(await best.locator('[data-xfit-porridge-checkout-min]').textContent()),min);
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
      assert.ok(normal(await c.locator('p').filter({hasText:'Modelová porce 50 g:'}).textContent()).includes('Modelová porce '+portion));
      const rawPack=normal(await choice.locator('[data-xfit-compare-pack]').textContent());
      const mass=Number(rawPack.split('g')[0].replace(/\s/g,''));
      const monthly=moneyValue((await choice.locator('[data-xfit-compare-month]').textContent()).split(':')[1]);
      assert.ok(Math.abs(monthly-moneyValue(pack)*1500/mass)<0.011);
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
    await page.screenshot({path:'reports/browser-qa/porridge-'+phase+'.png'});
    console.log(JSON.stringify({state:'PORRIDGE_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,category_price_nav_verified:true,monthly_cost_verified:true,whole_pack_checkout_verified:true,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(error=>{console.error('PORRIDGE_MOBILE_QA_FAILED: '+error.name+': '+String(error.message||'').split('\n')[0].slice(0,120));process.exitCode=2;});
