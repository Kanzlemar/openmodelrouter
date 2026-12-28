// Set PLAYWRIGHT_MODULE, REACT_UMD, REACT_DOM_UMD and CHROMIUM to local installations. Data is invented.
import assert from 'node:assert/strict';
import {readFileSync,mkdirSync} from 'node:fs';
import {open,run} from '../../hermes-omr-decide/tests-ui/lib.mjs';

const captures=process.env.TMPDIR+'/omr-v2-captures';
mkdirSync(captures,{recursive:true});
const invented={enabled:true,since:'2026-01-12T09:00:00Z',periods:{
  day:{buffered:12,queries:3,tokens_avoided:81234,cost_avoided_usd:0.41,unpriced:0},
  week:{buffered:1287,queries:214,tokens_avoided:9412000,cost_avoided_usd:47.9,unpriced:2}}};
const nothing={buffered:null,queries:null,tokens_avoided:null,cost_avoided_usd:null,unpriced:null};
const page_=(options={})=>open({plugin:'omr-v2',dist:new URL('../dashboard/dist',import.meta.url).href,query:'',fixtures:{buffer:invented},...options});
const answer=(json,status)=>(method)=>method==='GET'?{json,status}:undefined;
const flip=page=>page.getByRole('switch',{name:'Mettre de côté les gros résultats d’outils'});
const figure=(page,period,label)=>page.locator('.omr-v2-period',{hasText:period}).locator('.omr-figure',{hasText:label});
const on='Un gros résultat entre résumé dans la discussion. Le reste est gardé et le modèle peut le relire.';
const off='Chaque résultat d’outil entre en entier dans la discussion.';
const text=async locator=>(await locator.textContent()).replace(/[\u00a0\u202f]/g,' ');

async function layout(page,width) {
  const found=await page.evaluate(()=>({
    overflow:document.documentElement.scrollWidth-window.innerWidth,
    broken:[...document.querySelectorAll('.omr-figure strong')].filter(e=>e.getClientRects().length!==1||e.scrollWidth>e.parentElement.clientWidth).length,
    misaligned:[...document.querySelectorAll('.omr-v2-figures')].flatMap(g=>[...g.querySelectorAll('strong')].map(e=>[e.parentElement.getBoundingClientRect().top,e.getBoundingClientRect().top])).filter(([card,value],_,all)=>all.some(([c,v])=>Math.abs(c-card)<1&&Math.abs(v-value)>2)).length,
    columns:new Set([...document.querySelector('.omr-v2-figures').children].map(e=>Math.round(e.getBoundingClientRect().left))).size,
    small:[...document.querySelectorAll('button,summary')].filter(e=>e.getBoundingClientRect().height<44).map(e=>e.textContent)}));
  assert.deepEqual(found,{overflow:0,broken:0,misaligned:0,columns:width<700?2:4,small:[]});
}

await run([['figures, details and captures at 1280 and 390, light and dark',async()=>{
  for(const width of [1280,390]) for(const theme of ['light','dark']) {
    const {page,errors}=await page_({width,theme,hasTouch:width===390});
    await flip(page).waitFor();
    assert.match(await text(figure(page,'24 dernières heures','Résultats mis de côté')),/12$/);
    assert.match(await text(figure(page,'24 dernières heures','Tokens évités')),/81,2 k/);
    assert.match(await text(figure(page,'24 dernières heures','Coût évité')),/0,41 \$estimation, tarif API$/);
    assert.match(await text(figure(page,'7 derniers jours','Coût évité')),/sans 2 résultats au prix inconnu/);
    assert.match(await text(figure(page,'7 derniers jours','Relectures')),/214fois où le modèle a relu le reste/);
    assert.equal(await page.locator('.omr-figure button, button.omr-figure').count(),0);
    assert.equal(await page.locator('details').getAttribute('open'),null);
    await layout(page,width);
    await page.screenshot({path:`${captures}/${width}-${theme}.png`,fullPage:true});
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute('role')),'switch');
    assert.notEqual(await flip(page).evaluate(e=>getComputedStyle(e).outlineStyle),'none');
    await page.getByText('Comment c’est calculé').click();
    assert.match(await text(page.locator('details')),/8 000 pour une lecture de fichier.*Mesuré depuis le 12\/01\./s);
    await layout(page,width);
    await page.screenshot({path:`${captures}/${width}-${theme}-details.png`,fullPage:true});
    assert.deepEqual(errors,[]); await page.close();
  }
}],['a missing figure is « non mesuré », a negative one stays negative',async()=>{
  const json={enabled:true,since:null,periods:{day:nothing,week:{buffered:0,queries:41,tokens_avoided:-5300,cost_avoided_usd:-0.07,unpriced:1}}};
  for(const width of [1280,390]) {
    const {page,errors}=await page_({width,respond:answer(json)});
    await flip(page).waitFor();
    assert.equal(await page.locator('.omr-v2-period').first().locator('strong',{hasText:'non mesuré'}).count(),4);
    assert.match(await text(figure(page,'7 derniers jours','Résultats mis de côté')),/0$/);
    assert.match(await text(figure(page,'7 derniers jours','Tokens évités')),/-5,3 k/);
    assert.match(await text(figure(page,'7 derniers jours','Coût évité')),/-0,07 \$.*sans 1 résultat au prix inconnu/);
    assert.equal(await page.getByText(/Mesuré depuis/).count(),0);
    await layout(page,width);
    await page.screenshot({path:`${captures}/${width}-unmeasured.png`,fullPage:true});
    assert.deepEqual(errors,[]); await page.close();
  }
}],['the switch acts at once and posts the new state',async()=>{
  let enabled=true, release;
  const {page,errors,requests}=await page_({respond:async(method,name,url,body)=>{
    if(method==='POST') { await new Promise(done=>release=done); enabled=body.enabled; }
    return {json:{...invented,enabled}};
  }});
  await page.getByText(on).waitFor();
  await flip(page).click();
  await page.getByText(off).waitFor();
  assert.equal(await flip(page).getAttribute('aria-checked'),'false');
  assert.ok(await flip(page).isDisabled());
  release();
  await page.waitForFunction(()=>!document.querySelector('[role=switch]').disabled);
  assert.deepEqual(requests.filter(r=>r.method==='POST').map(r=>[r.name,r.body]),[['buffer',{enabled:false}]]);
  await page.screenshot({path:`${captures}/1280-off.png`,fullPage:true});
  assert.deepEqual(errors,[]); await page.close();
}],['a failed save is rolled back and explained',async()=>{
  const {page,errors}=await page_({respond:method=>method==='POST'?{status:409,json:{detail:'Réglage verrouillé par un autre processus.'}}:undefined});
  await flip(page).click();
  assert.equal(await text(page.getByRole('alert')),'Réglage verrouillé par un autre processus.');
  assert.equal(await flip(page).getAttribute('aria-checked'),'true');
  assert.ok(await page.getByText(on).count()); assert.ok(!await flip(page).isDisabled());
  assert.deepEqual(errors,[]); await page.close();
}],['a delayed answer shows a pulsing placeholder, also with reduced motion',async()=>{
  for(const width of [1280,390]) {
    let release; const wait=new Promise(done=>release=done);
    const {page,errors}=await page_({width,respond:async()=>{await wait;}});
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.getByRole('status',{name:'Chargement'}).waitFor();
    assert.equal(await page.locator('.omr-v2-tile').count(),8);
    assert.ok(await page.evaluate(()=>document.getAnimations().filter(a=>a.animationName==='omr-v2-pulse'&&a.playState==='running').length)>8);
    await page.screenshot({path:`${captures}/${width}-loading.png`,fullPage:true});
    release(); await flip(page).waitFor();
    assert.equal(await page.getByRole('status',{name:'Chargement'}).count(),0);
    assert.deepEqual(errors,[]); await page.close();
  }
}],['404, other failure and retry',async()=>{
  for(const [status,message] of [[404,'Cette page s’affichera au prochain redémarrage de Hermes.'],[500,'Impossible de lire les données.']]) {
    let fail=true;
    const {page,errors}=await page_({respond:()=>fail?{status,json:{detail:'x'}}:undefined});
    await page.getByText(message).waitFor();
    assert.equal(await page.getByRole('switch').count(),0);
    fail=false; await page.getByRole('button',{name:'Réessayer'}).click();
    await flip(page).waitFor();
    assert.equal(await page.getByRole('alert').count(),0);
    assert.deepEqual(errors,[]); await page.close();
  }
}],['refresh every 60 s while visible, keeping old figures on failure',async()=>{
  let fail=false;
  const {page,errors,requests}=await page_({respond:()=>fail?{status:500,json:{detail:'x'}}:undefined});
  await page.clock.install(); await page.reload(); await flip(page).waitFor();
  const reads=requests.length;
  await page.evaluate(()=>Object.defineProperty(document,'hidden',{configurable:true,get:()=>true}));
  await page.clock.runFor(61000); assert.equal(requests.length,reads);
  await page.evaluate(()=>Object.defineProperty(document,'hidden',{configurable:true,get:()=>false}));
  fail=true; await page.clock.runFor(60000);
  await page.getByText('Impossible de lire les données.').waitFor();
  assert.equal(requests.length,reads+1); assert.equal(await page.getByRole('switch').count(),1);
  assert.deepEqual(errors,[]); await page.close();
}],['desktop bundle registers page and nav and reads its own API',async()=>{
  const source=readFileSync(new URL('../desktop/plugin.js',import.meta.url),'utf8');
  assert.deepEqual([...source.matchAll(/^import .* from '([^']+)';$/gm)].map(m=>m[1]),['@hermes/plugin-sdk','react']);
  const {page,errors}=await page_();
  await page.route('http://omr.test/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/desktop-test') return route.fulfill({contentType:'text/html',body:`<!doctype html><html><head><meta charset="utf-8"><script src="/react.js"></script><script src="/react-dom.js"></script><script type="importmap">{"imports":{"react":"/react-module.js","@hermes/plugin-sdk":"/sdk.js"}}</script></head><body><div id="root"></div><script type="module">
      import plugin from '/plugin.js';
      window.entries=[]; window.calls=[];
      const ctx={rest:async(path,options)=>{window.calls.push([path,options]);return {...${JSON.stringify(invented)},...options.body}},onDispose(){},register(entry){entries.push(entry)},registerMany(values){entries.push(...values)}};
      plugin.register(ctx); window.identity=[plugin.id,plugin.name];
      ReactDOM.createRoot(document.getElementById('root')).render(entries.find(x=>x.id==='page').render());
      </script></body></html>`});
    if(path==='/plugin.js') return route.fulfill({contentType:'text/javascript',body:source});
    if(path==='/react-module.js') return route.fulfill({contentType:'text/javascript',body:'export const {createElement,useState,useEffect,useRef,useMemo,useId}=window.React;'});
    if(path==='/sdk.js') return route.fulfill({contentType:'text/javascript',body:"export const ROUTES_AREA='routes',SIDEBAR_NAV_AREA='nav';"});
    return route.fallback();
  });
  await page.goto('http://omr.test/desktop-test');
  await flip(page).click(); await page.getByText(off).waitFor();
  assert.deepEqual(await page.evaluate(()=>window.identity),['omr-v2','OMR']);
  assert.deepEqual(await page.evaluate(()=>window.entries.map(x=>[x.id,x.area,x.data.path,x.data.label??x.title])),[['page','routes','/omr-v2','OMR'],['nav','nav','/omr-v2','OMR']]);
  assert.deepEqual(await page.evaluate(()=>[window.entries[1].order,window.entries[1].data.codicon]),[41,'pulse']);
  assert.deepEqual(await page.evaluate(()=>window.calls),[['/buffer',{}],['/buffer',{method:'POST',body:{enabled:false}}]]);
  assert.equal(await page.locator('style[data-plugin="omr-v2"]').count(),1);
  assert.deepEqual(errors,[]); await page.close();
}]]);
