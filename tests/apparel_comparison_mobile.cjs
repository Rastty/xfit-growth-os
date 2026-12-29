const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {navigatePublicGet} = require('../scripts/xfit_mobile_navigation.cjs');
const URL = 'https://xfit.cz/xfit-os-fitness-obleceni-nabidky/';
async function main() {
  const phase = process.argv[2];
  assert.ok(['preview','live'].includes(phase));
  const doc = JSON.parse(fs.readFileSync('reports/private-apparel-comparison.json','utf8'));
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:375,height:812},deviceScaleFactor:1});
    await page.setContent('<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'+doc.content+'</body></html>');
    const links = await page.locator('article.xfit-product-card a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.ok(links.length >= 3 && links.length <= 27);
    const sizeSelector = 'details[id^="xfit-size-picker-"] li[data-xfit-size] a[rel~="sponsored"]';
    const sizeLinks = await page.locator(sizeSelector).evaluateAll(els=>els.map(a=>a.href));
    assert.ok(sizeLinks.length>=3 && sizeLinks.length<=117);
    const groupIds = await page.locator('h2[id^="xfit-apparel-"]').evaluateAll(els=>els.map(e=>e.id));
    const navSelector='nav[aria-label="Výběr oblečení"]';
    const categorySelector=navSelector+' a[data-xfit-apparel-category]';
    const expectedNav=await page.locator(categorySelector).evaluateAll(els=>els.map(a=>[a.getAttribute('href'),a.querySelector('[data-xfit-category-price]').textContent,a.querySelector('[data-xfit-category-sizes]').textContent]));
    assert.equal(expectedNav.length,groupIds.length);
    const indexSelector='#xfit-apparel-size-index a[data-xfit-size-index-choice]';
    const expectedIndex=await page.locator(indexSelector).evaluateAll(els=>els.map(a=>[a.dataset.xfitSizeIndexChoice,a.getAttribute('href'),a.querySelector('strong').textContent]));
    assert.equal(expectedIndex.length,sizeLinks.length);
    const expectedJoggers=await page.locator('#xfit-apparel-joggers').count();
    const expectedBra = await page.locator('#xfit-apparel-bra').count();
    const expectedTop = await page.locator('#xfit-apparel-top').count();
    if(phase === 'live'){
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await navigatePublicGet(page,URL,{timeout:45000});
      assert.equal(new global.URL(page.url()).pathname, new global.URL(URL).pathname);
    }
    assert.deepEqual(await page.locator('h2[id^="xfit-apparel-"]').evaluateAll(els=>els.map(e=>e.id)),groupIds);
    const nav=page.locator(navSelector);
    assert.equal(await nav.count(),1);
    assert.ok(await nav.evaluate(el=>el.classList.contains('google-anno-skip')));
    const moneyValue=t=>Number(t.replace(/[^\d,]/gu,'').replace(',','.'));
    assert.equal(await nav.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    assert.deepEqual(await page.locator(categorySelector).evaluateAll(els=>els.map(a=>[a.getAttribute('href'),a.querySelector('[data-xfit-category-price]').textContent,a.querySelector('[data-xfit-category-sizes]').textContent])),expectedNav);
    for(const choice of await page.locator(categorySelector).all()){
      const href=await choice.getAttribute('href');
      assert.ok(groupIds.includes(href.slice(1)));
      assert.equal(await page.locator(href).count(),1);
      assert.equal(await choice.getAttribute('data-google-vignette'),'false');
      const box=await choice.boundingBox();
      assert.ok(box && box.height>=44 && box.x>=-1 && box.x+box.width<=376,'category geometry');
      const kind=href.slice('#xfit-apparel-'.length);
      const sizes=await page.locator('#xfit-size-picker-'+kind+' li[data-xfit-size]').evaluateAll(els=>els.map(e=>e.dataset.xfitSize));
      const sizeText=await choice.locator('[data-xfit-category-sizes]').textContent();
      assert.equal(sizeText,'Velikosti: '+sizes.join(', '));
      const labels=['shirt','hoodie','men-shorts','joggers'].includes(kind)?'Pánské oblečení':kind==='leggings'?'Fitness legíny':'Dámské oblečení';
      assert.equal(await choice.locator('xpath=ancestor::div[@role="group"]').getAttribute('aria-label'),labels);
      const values=(await page.locator('#xfit-size-picker-'+kind+' li[data-xfit-size] > strong').allTextContents()).map(t=>moneyValue(t.split('·')[1]));
      const range=(await choice.locator('[data-xfit-size-range] strong').textContent()).split(' – ').map(moneyValue);
      assert.equal(range[0],Math.min(...values));
      assert.equal(range[range.length-1],Math.max(...values));
      assert.equal(await choice.locator('[data-xfit-size-count]').textContent(),sizes.length+' různých označení');
    }
    assert.equal(await page.locator('#xfit-apparel-bra').count(),expectedBra);
    assert.equal(await page.locator('#xfit-apparel-top').count(),expectedTop);
    if(expectedBra){assert.equal(await page.locator('a[href="https://xfit.cz/jak-na-vyber-podprsenky/"]').count(),1);}
    const index=page.locator('#xfit-apparel-size-index');
    assert.equal(await index.count(),1);
    assert.deepEqual(await page.locator(indexSelector).evaluateAll(els=>els.map(a=>[a.dataset.xfitSizeIndexChoice,a.getAttribute('href'),a.querySelector('strong').textContent])),expectedIndex);
    assert.equal(await index.evaluate(el=>el.open),false);
    await index.locator('summary').click();
    assert.equal(await index.evaluate(el=>el.open),true);
    assert.equal(await index.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    for(const choice of await page.locator(indexSelector).all()){
      const [kind,size]=(await choice.getAttribute('data-xfit-size-index-choice')).split(':');
      const href=await choice.getAttribute('href');
      assert.equal(href,'#xfit-size-choice-'+kind+'-'+size);
      const target=page.locator(href);
      assert.equal(await target.count(),1);
      assert.equal(await target.getAttribute('data-xfit-size'),size);
      assert.equal(await choice.getAttribute('data-google-vignette'),'false');
      assert.equal(moneyValue(await choice.locator('strong').textContent()),moneyValue((await target.locator('strong').first().textContent()).split('·')[1]));
      const box=await choice.boundingBox();
      assert.ok(box&&box.height>=44&&box.x>=-1&&box.x+box.width<=376);
    }
    const firstChoice=page.locator(indexSelector).first();
    const target=page.locator(await firstChoice.getAttribute('href'));
    await firstChoice.click();
    await target.waitFor({state:'visible',timeout:5000});
    const picker=target.locator('xpath=ancestor::details');
    assert.equal(await picker.evaluate(el=>el.open),true,'Size jump must reveal collapsed target');
    await picker.locator('summary').click();
    await index.locator('summary').click();
    assert.equal(await index.evaluate(el=>el.open),false);
    if(expectedJoggers){
      assert.equal(await page.locator('a[href="https://xfit.cz/panske-fitness-teplaky-jake-jsou-dulezite-funkce-a-vlastnosti/"]').count(),1);
    }
    const cards = page.locator('article.xfit-product-card[id^="xfit-apparel-offer-"]');
    assert.equal(await cards.count(),links.length);
    assert.equal(await page.locator('.xfit-apparel-card-grid.google-anno-skip').count(),groupIds.length);
    const actual = await cards.locator('a[rel~="sponsored"]').evaluateAll(els=>els.map(a=>a.href));
    assert.equal(JSON.stringify(actual),JSON.stringify(links),'CTA destinations differ');
    for(let i=0;i<links.length;i++){
      const c=cards.nth(i);
      const a=c.locator('a[rel~="sponsored"]');
      const box=await a.boundingBox();
      assert.ok(box && box.height>=44 && box.x>=-1 && box.x+box.width<=376,'CTA geometry');
      const overflow=await c.evaluate(el=>el.scrollWidth>el.clientWidth+2);
      assert.equal(overflow,false,'Card horizontal overflow');
    }
    assert.deepEqual(await page.locator(sizeSelector).evaluateAll(els=>els.map(a=>a.href)),sizeLinks);
    const pickers=page.locator('details[id^="xfit-size-picker-"]');
    for (const picker of await pickers.all()) {
      assert.ok(await picker.evaluate(el=>el.classList.contains('google-anno-skip')));
      const summary=picker.locator('summary');
      assert.ok(await summary.isVisible());
      await summary.click();
      assert.equal(await picker.evaluate(el=>el.open),true);
      for(const link of await picker.locator('li[data-xfit-size] a').all()){
        assert.ok(await link.isVisible());
        const box=await link.boundingBox();
        assert.ok(box && box.height>=44 && box.x>=-1 && box.x+box.width<=376);
      }
      assert.equal(await picker.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
      await summary.click();
    }
    if(phase==='live'){
      const guide=page.locator('#xfit-apparel-fit-guide-v1');
      assert.equal(await guide.count(),1,'editorial guide missing');
      assert.ok(await guide.locator('h2').count()>=5,'editorial headings missing');
      assert.ok((await guide.innerText()).split(/\s+/).length>=650,'editorial guide truncated');
      assert.equal(await guide.evaluate(el=>el.scrollWidth>el.clientWidth+2),false,'editorial guide overflow');
      console.log('APPAREL_EDITORIAL_MOBILE_LIVE_VERIFIED');
    }
    fs.mkdirSync('reports/browser-qa',{recursive:true});
    await cards.first().scrollIntoViewIfNeeded();
    await page.screenshot({path:'reports/browser-qa/apparel-'+phase+'.png'});
    console.log(JSON.stringify({state:'APPAREL_MOBILE_'+phase.toUpperCase()+'_VERIFIED',cards:links.length,size_choices:sizeLinks.length,size_price_range_verified:true,size_first_index_verified:true,decision_ad_intent_exclusion_verified:true,bra_section:expectedBra,top_section:expectedTop,groups:groupIds,width:375,clicked_merchant_links:0}));
  } finally {await browser.close();}
}
main().catch(err=>{console.error('APPAREL_MOBILE_QA_FAILED: '+(err?.name==='AssertionError'?(err.message||'').split('\n')[0].slice(0,120):(err?.name||'unknown')+': '+String(err?.message||'').split('\n').slice(0,3).join(' ').slice(0,240)));process.exitCode=2;});
