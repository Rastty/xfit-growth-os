const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {navigatePublicGet} = require('../scripts/xfit_mobile_navigation.cjs');
const URL = 'https://xfit.cz/xfit-os-rostlinne-proteiny-porovnani/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-plant-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 2 && links.length <= 6);
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await navigatePublicGet(page,URL,{timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    const cards = page.locator('article.xfit-product-card[id^="xfit-plant-offer-"]');
    assert.equal(await cards.count(),links.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    const overview = page.locator('#xfit-plant-compare');
    assert.ok(await overview.evaluate(el=>el.classList.contains('google-anno-skip')));
    assert.equal(await page.locator('.xfit-plant-card-grid.google-anno-skip').count(),1);
    const choices = overview.locator('a[data-xfit-plant-compare]');
    assert.equal(await choices.count(),links.length);
    const parseMoney=t=>Number(t.replace(/[^\d,]/gu,'').replace(',','.'));
    const winner=overview.locator('[data-xfit-plant-lowest-checkout]');
    assert.equal(await winner.count(),1);
    const checkoutValues=(await choices.locator('[data-xfit-plant-checkout]').allTextContents()).map(t=>parseMoney(t.split(': ')[1]));
    assert.equal(parseMoney(await winner.locator('[data-xfit-plant-checkout-min]').textContent()),Math.min(...checkoutValues));
    const winnerHref=await winner.locator('a').getAttribute('href');
    const winnerIndex=Number(winnerHref.split('-').pop())-1;
    assert.equal(checkoutValues[winnerIndex],Math.min(...checkoutValues));
    assert.equal(await page.locator(winnerHref).count(),1);
    assert.equal(await overview.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    const normal = text => text.replace(/\s+/gu,' ').trim();
    for(let i=0;i<links.length;i++){
      const c=cards.nth(i);
      const choice=choices.nth(i);
      assert.equal(await choice.getAttribute('href'),'#'+await c.getAttribute('id'));
      assert.equal(normal(await choice.locator('[data-xfit-compare-title]').textContent()),normal(await c.locator('h3').textContent()));
      assert.ok((await choice.textContent()).includes('/ 100 g prášku'));
      const packLine=normal(await c.locator('p').filter({hasText:'za balení'}).first().textContent());
      const mass=Number(packLine.split('za balení ')[1].replace(/[^\d]/g,''));
      const price=Number(packLine.split(' Kč')[0].replace(/\s/g,'').replace(',','.'));
      const val=async sel=>Number((await choice.locator(sel).textContent()).split(': ')[1].replace(/[^\d,]/g,'').replace(',','.'));
      const packs=Math.ceil(900/mass);
      assert.ok(Math.abs(await val('[data-xfit-plant-portion]')-price*30/mass)<0.011);
      assert.ok(Math.abs(await val('[data-xfit-plant-consumed]')-price*900/mass)<0.011);
      assert.ok(Math.abs(await val('[data-xfit-plant-checkout]')-price*packs)<0.011);
      assert.equal(normal(await choice.locator('[data-xfit-plant-packs]').textContent()),'Balení: '+packs+' · zůstane '+(packs*mass-900)+' g');
      assert.equal(await choice.getAttribute('data-google-vignette'),'false');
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
    await page.screenshot({path:'reports/browser-qa/plant-'+phase+'.png'});
    console.log(JSON.stringify({state:'PLANT_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,whole_pack_model_verified:true,decision_ad_intent_exclusion_verified:true,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(error=>{console.error('PLANT_MOBILE_QA_FAILED: '+error.name+': '+String(error.message||'').slice(0,200));process.exitCode=2;});
