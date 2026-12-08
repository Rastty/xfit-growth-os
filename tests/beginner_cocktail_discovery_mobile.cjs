const {chromium}=require('playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const URL='https://xfit.cz/xfit-os-doplnky-pro-zacatecniky/';
const routes=['https://xfit.cz/jaky-typ-proteinu-si-vybrat-pro-pripravu-proteinovych-snacku-a-napoju/','https://xfit.cz/proteinove-koktejly/','https://xfit.cz/xfit-os-snidane-instantni-kase-porovnani/','https://xfit.cz/xfit-os-arasidova-a-orechova-masla/','https://xfit.cz/xfit-os-orechy-a-seminka-porovnani/','https://xfit.cz/xfit-os-sypane-caje-porovnani/','https://xfit.cz/xfit-os-oleje-ve-spreji-porovnani/','https://xfit.cz/xfit-os-koreni-na-vareni-porovnani/','https://xfit.cz/xfit-os-maltodextrin-dextroza-sacharidy-porovnani/','https://xfit.cz/xfit-os-erythritol-xylitol-sladidla-na-peceni/','https://xfit.cz/xfit-os-mandlova-kokosova-mouka-porovnani/','https://xfit.cz/xfit-os-sejkry-a-sportovni-lahve/','https://xfit.cz/xfit-os-fitness-obleceni-nabidky/'];
(async()=>{
  const phase=process.argv[2];assert.ok(['preview','live'].includes(phase));
  const browser=await chromium.launch({headless:true});
  try {
    for (const width of [375,768,1280]){
    const page=await browser.newPage({viewport:{width,height:812}});
    if(phase==='preview'){
      await page.setContent('<meta name="viewport" content="width=device-width, initial-scale=1">'+fs.readFileSync('reports/beginner-cocktail-discovery-preview.html','utf8'));
    }else{
      await page.setExtraHTTPHeaders({'Cache-Control':'no-cache','Pragma':'no-cache'});
      await page.goto(URL,{waitUntil:'domcontentloaded',timeout:45000});
      assert.equal(page.url(),URL);
    }
    const original=page.locator('section[data-xfit-choice-version="four-lanes-20261127"]');
    assert.equal(await original.count(),1);
    assert.equal(await original.locator('a').count(),6);
    assert.ok((await original.locator('a').first().textContent()).includes('bez nákupu'));
    const normalize=t=>t.replace(/\s+/gu,' ').trim();
    const nav=page.locator('#xfit-dalsi-nabidky-20261127');
    assert.equal(await nav.count(),1);
    const actual=await nav.locator('a').evaluateAll(xs=>xs.map(a=>a.getAttribute('href')));
    if(JSON.stringify(actual)!==JSON.stringify(routes)){
      console.log(JSON.stringify({state:'COCKTAIL_DISCOVERY_HUB_DOM_MISMATCH',width,expected:routes.length,actual:actual.length,unexpected:actual.map((href,i)=>({i,expectedIndex:routes.indexOf(href),kind:href?.startsWith('https://xfit.cz/')?'first_party':'other'}))}));
    }
    assert.deepEqual(actual,routes);
    assert.ok(await nav.evaluate(el=>el.classList.contains('google-anno-skip')));
    for(const a of await nav.locator('a').all()){
      const box=await a.boundingBox();
      assert.ok(box&&box.height>=44&&box.x>=-1&&box.x+box.width<=width+1);
    }
    assert.equal(await nav.evaluate(el=>el.scrollWidth>el.clientWidth+2),false);
    assert.equal(normalize(await nav.locator('h2').textContent()),'Fitness jídlo, snídaně a svačiny');
    assert.deepEqual((await nav.locator('h3').allTextContents()).map(normalize),['Snídaně a svačiny','Vaření, pečení a sportovní sacharidy','Praktické pomůcky a oblečení']);
    assert.equal(await nav.locator('[data-xfit-budget-hub="20261207"]').count(),1);
    assert.ok(normalize(await nav.locator('a').nth(2).textContent()).includes('nákup alespoň 1,5 kg'));
    assert.ok(normalize(await nav.locator('a').nth(4).textContent()).includes('nákup alespoň 300 g'));
    assert.ok(normalize(await nav.locator('a').nth(8).textContent()).includes('nákup alespoň 1 kg'));
    for(const [path,label] of [
      ['proteinove-koktejly/','6 receptů · příprava a rozpočet více porcí'],
      ['xfit-os-arasidova-a-orechova-masla/','nákup alespoň 300 g'],
      ['xfit-os-oleje-ve-spreji-porovnani/','nákup alespoň 150 ml'],
      ['xfit-os-fitness-obleceni-nabidky/','Výběr podle velikosti napříč typy'],
      ['xfit-os-sypane-caje-porovnani/','nákup alespoň 100 g'],
      ['xfit-os-koreni-na-vareni-porovnani/','nákup alespoň 50 g'],
      ['xfit-os-mandlova-kokosova-mouka-porovnani/','nákup alespoň 500 g'],
      ['xfit-os-erythritol-xylitol-sladidla-na-peceni/','nákup alespoň 500 g výrobku']
    ]){
      const a=nav.locator('a[href="https://xfit.cz/'+path+'"]');
      assert.equal(await a.count(),1);
      assert.ok(normalize(await a.textContent()).includes(label));
    }
    await nav.locator('a').first().focus();
    assert.equal(await nav.locator('a').first().evaluate(a=>document.activeElement===a),true);
    fs.mkdirSync('reports/browser-qa',{recursive:true});
    await nav.scrollIntoViewIfNeeded();
    await page.screenshot({path:'reports/browser-qa/beginner-cocktail-discovery-'+phase+'-'+width+'.png'});
    console.log(JSON.stringify({state:'COCKTAIL_DISCOVERY_HUB_MOBILE_'+phase.toUpperCase()+'_VERIFIED',width,choices:19,merchant_clicks:0}));
    await page.close();
    }
  }finally{await browser.close();}
})().catch(e=>{console.error('COCKTAIL_DISCOVERY_HUB_MOBILE_QA_FAILED '+e.name+': '+String(e.message||'').slice(0,200));process.exitCode=2;});
