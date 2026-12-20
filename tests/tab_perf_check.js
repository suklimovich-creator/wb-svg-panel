// PORT=8891 CHROMIUM=/path/to/chrome TABS=100 node tests/tab_perf_check.js
const {chromium} = require('playwright');
const {spawn} = require('child_process');
const assert = require('assert');
(async function(){
  const port = Number(process.env.PORT || 8891), url = 'http://127.0.0.1:'+port+'/';
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
  const server = spawn('python3',['tools/visual/serve.py',String(port)], {stdio:'ignore'});
  try {
    const p = await browser.newPage({viewport:{width:393,height:852},hasTouch:true,isMobile:true});
    const errors = [];
    if (process.env.LEGACY) await p.addInitScript(()=>Object.defineProperty(window,"PointerEvent",{value:undefined}));
    p.on('pageerror', e => errors.push(e.message));
    for(let i=0;i<60;i++){
      try { if((await fetch(url+'healthz')).ok) break; } catch (_) {}
      await p.waitForTimeout(100);
    }
    const fast = process.env.TABCACHE !== '0';
    const english = !!process.env.LEGACY;
    await p.goto(url+'tabs.html?renderer=v2&perf=1&tabcache='+(fast?'1':'0')+(english?'&lang=en':'&lang=ru'));
    await p.waitForSelector('#tabdock [data-tab="1"][data-folded="1"]');
    await p.waitForTimeout(1500);
    const n = Number(process.env.TABS || 30), times = [], sizes = {};
    for(let i=0;i<n;i++){
      const target = await p.evaluate(() => document.querySelector('#tabdock [data-tab="1"][data-folded="1"]').dataset.section);
      const start = Date.now();
      await p.locator('#tabdock [data-tab="1"][data-section="'+target+'"]').first().tap({timeout:3000});
      await p.waitForFunction(k => !perfTab && document.querySelector('#tabdock [data-tab="1"][data-folded="0"]').dataset.section === k, target,{timeout:4000});
      times.push(Date.now()-start);
      assert.strictEqual(await p.locator('#host svg > [data-main="1"]').count(),1);
      sizes[target] = await p.evaluate(() => host.getElementsByTagName('*').length);
      await p.waitForTimeout(180);
    }
    const result = await p.evaluate(() => ({renderer:CONTROLS.renderer, hits:perfS.hits,
      fast:fastTabs(), ready:perfS.readyHits, nodes:readyCount, parse:perfStat(perfS.parse),
      fromDOM:perfStat(perfS.prepared), fromText:perfStat(perfS.cached), dom:perfStat(perfS.dom),
      ms:perfStat(perfS.tabs), process:perfWB, cache:cacheKeys.length, taps:perfS.taps}));
    console.log({...result,n,sizes,medianTouch:times.sort((a,b)=>a-b)[Math.floor(n/2)]});
    assert.deepStrictEqual(errors,[]);
    assert(result.renderer==='v2' && result.hits && result.cache<=16 && result.taps>=n);
    assert(result.fast === fast && result.nodes <= 4000);
    if(n>=6) assert(fast ? result.ready>0 : result.ready===0);
    const initial = await p.evaluate(()=>[OPENED,localStorage.getItem(FOLD_KEY+':open')]);
    await p.locator('#perf .run').click();
    await p.waitForFunction(()=>!perfRun && perfSeries.length===10,null,{timeout:16000});
    assert.deepStrictEqual(await p.evaluate(()=>[OPENED,localStorage.getItem(FOLD_KEY+':open')]),initial);
    assert.strictEqual((await (await fetch(url+'_log')).json()).length,0);
    const report = await p.evaluate(() => {
      let copied = '';
      Object.defineProperty(navigator,'clipboard',{value:{writeText(t){copied=t;return Promise.resolve();}}});
      perfRender();
      perfBox.querySelector('.copy').click();
      return copied;
    });
    if(fast) {
      // Новое состояние под прежним ключом не должно вернуть старый DOM.
      assert(await p.evaluate(()=>{
        const entry=readyTabs[0];
        if(!entry) return false;
        remember(entry.q,entry.svg+' ');
        return !readyTabs.includes(entry) && readyCount===readyTabs.reduce((a,t)=>a+t.count,0);
      }));
    }
    assert(report.includes('v2') && report.includes('Разбор SVG') && report.includes('байт'));
    await p.locator('#perf .save').click();
    await p.getByText(english?'Saved to WB':'Сохранено на WB',{exact:true}).waitFor({timeout:5000});
    const phone = await browser.newPage({viewport:{width:375,height:720}});
    await phone.goto(url+'diagnostics');
    await phone.locator('article summary').first().click();
    assert((await phone.locator('article pre').first().innerText()).includes('Автотест'));
    await phone.locator('.dup > summary').click();
    await phone.locator('#scan').click();
    await phone.locator('#download:visible').waitFor({timeout:10000});
    const save=phone.waitForEvent('download');
    await phone.locator('#download').click();
    const file=await save;
    assert.strictEqual(file.suggestedFilename(),'device-duplicates.json');
    const dupReport=JSON.parse(require('fs').readFileSync(await file.path(),'utf8'));
    assert(dupReport.summary.panels>0 && !dupReport.channel_map && !dupReport.config);
    assert(await phone.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await phone.close();
    if(process.platform==='linux') assert(result.process.includes('RSS'));
    if (process.env.LEGACY) {
      assert.strictEqual(result.taps,n);
      assert(await p.evaluate(()=>{
        const tab=host.ownerDocument.querySelector('#tabdock [data-tab="1"][data-folded="1"]');
        const point=x=>({clientX:x,clientY:20,identifier:1});
        const emit=(type,x)=>{
          const e=new Event(type,{bubbles:true,cancelable:true});
          e.changedTouches=[point(x)];
          e.touches=type==='touchend'?[]:e.changedTouches;
          tab.dispatchEvent(e);
        };
        const before=perfS.taps;
        emit('touchstart',10);emit('touchmove',50);emit('touchend',10);
        tab.dispatchEvent(new MouseEvent('click',{detail:1}));
        return before===perfS.taps && perfS.press.length>0;
      }));
      assert.deepStrictEqual(errors,[]);
      return;
    }
    // No motion event between press and release. A tap must not replace a drag.
    let originalTopics;
    for(const renderer of ['v1','v2']){
      await p.goto(url+'misc.html?renderer='+renderer);
      await p.waitForSelector('#host [data-pad="curtain"]',{state:'attached'});
      await p.waitForTimeout(500);
      const n0 = (await (await fetch(url+'_log')).json()).length;
      const topics = await p.evaluate(() => {
        DRAG_MODE = '1'; LIVE_MODE = '0'; tdMarks();
        return ['curtain','roller'].map(kind=>{
          const el = host.querySelector('[data-pad="'+kind+'"]');
          el.setAttribute('data-pos','0.5');
          const r = tdRect(el), x = r.left + r.width*.3, y = r.top + r.height*.5;
          if(kind==='roller') el.setAttribute('data-position-inverted','1');
          el.dispatchEvent(new PointerEvent('pointerdown',{clientX:x,clientY:y,bubbles:true}));
          el.dispatchEvent(new PointerEvent('pointerup',{clientX:x-16,clientY:y-24,bubbles:true}));
          return el.dataset.topic;
        });
      });
      await p.waitForTimeout(400);
      const sent = (await (await fetch(url+'_log')).json()).slice(n0);
      assert.strictEqual(sent.length,2,JSON.stringify(sent));
      if (renderer === "v1") originalTopics = topics;
      else assert(topics.every(t=>t.startsWith("@v2/")), JSON.stringify(topics));
      const values = originalTopics.map(t=>Number(sent.find(row=>row[0]===t)[1]));
      assert(values[0]>50 && values[0]<100 && values[1]<50 && values[1]>0,JSON.stringify(sent));
      console.log(renderer, 'cover drag', values);
    }
    assert.deepStrictEqual(errors,[]);
  } finally {server.kill();await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
