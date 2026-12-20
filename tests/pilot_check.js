const {chromium}=require('playwright'), {spawn}=require('child_process'), assert=require('assert');
const port=8877, base='http://127.0.0.1:'+port+'/';
(async()=>{
 const child=spawn('python3',['tools/visual/serve.py',String(port),'tests/fixtures/pilot.yaml'],{stdio:'ignore'});
 let browser;
 try {
  browser=await chromium.launch({executablePath:process.env.CHROMIUM || undefined,args:['--no-sandbox']});
  for(let i=0;i<60;i++){
   try{ if((await fetch(base+'healthz')).ok)break; } catch(e){}
   await new Promise(r=>setTimeout(r,200));
  }
  const p=await browser.newPage({viewport:{width:390,height:844}});
  p.setDefaultTimeout(6000);
  const errors=[];
  p.on('pageerror',e=>errors.push(String(e)));
  await p.goto(base);
  await p.click('a[href="integrations/mcp"]');
  await p.waitForSelector("h1");
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await p.goto(base+'pilot.html');
  await p.waitForSelector('#host [data-art="switch"][data-v2mode="json"]');
  assert(await p.evaluate(()=>localFrames()));
  await p.goto(base+'pilot.html?renderer=v1');
  await p.click('[data-nav="menu"]');
  await p.waitForSelector('#navmenu [data-renderer="v2"]');
  for (const [width,height] of [[390,844],[844,390],[320,520],[390,844]]){
    await p.setViewportSize({width,height});
    await p.waitForFunction(()=>{
      const m=document.querySelector('#navmenu'),r=m.getBoundingClientRect();
      m.scrollTop=m.scrollHeight;
      return r.height>0 && r.bottom<=innerHeight && r.right<=innerWidth &&
        m.querySelector('.mlink').getBoundingClientRect().bottom<=r.bottom;
    });
  }
  await p.click('#navmenu [data-renderer="v2"]');
  await p.waitForURL(/renderer=v2/);
  await p.waitForSelector('#host [data-art="switch"]');
  assert(await p.evaluate(()=>CONTROLS.renderer==='v2'));
  await p.click('[data-nav="menu"]');
  await p.click('#navmenu [data-renderer="v1"]');
  await p.waitForURL(base+'pilot.html?renderer=v1');
  await p.reload();
  assert.strictEqual(await p.evaluate(()=>CONTROLS.renderer),'v1');
  const kinds=new Set(), localKinds=new Set();
  for(const [name,theme] of [['pilot','light'],['devices','autumn'],['other','dark'],['unsupported','light'],['combined','graphite'],['equipment','autumn'],['planner','light']]){
    const url=base+name+'.html?theme='+theme;
    // Одинаковый ответ сервера исключает смену минуты на часах между кадрами.
    const svg=await (await fetch(base+name+'.svg?nav=1&theme='+theme)).text();
    await p.route('**/'+name+'.svg*',r=>r.fulfill({contentType:'image/svg+xml',body:svg}));
    let original;
    for(const mode of ['v1','v2']){
      await p.goto(url+(mode==='v2'?'&renderer=v2&frames=0':'&renderer=v1'));
      await p.waitForSelector('#host [data-art]');
      await p.evaluate(()=>document.fonts.ready);
      assert.strictEqual(await p.evaluate(()=>CONTROLS.renderer),mode);
      const tiles=await p.locator('#host [data-art]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-art')));
      tiles.forEach(t=>kinds.add(t));
      if(mode==='v2'){
        const failures=await p.evaluate(()=>Array.from(document.querySelectorAll('#host [data-art]')).filter(tile=>{
          const before=tile.cloneNode(true), copy=v2Create(tile);
          const fresh=before.cloneNode(true);
          fresh.setAttribute('opacity','0.75');
          const line=document.createElementNS(SVG_NS,'text');
          line.textContent='обновление';
          fresh.appendChild(line);
          const first=copy.firstChild;
          if(!v2Update(copy,fresh) || !copy.isEqualNode(fresh) || first!==copy.firstChild) return true;
          if(!v2Update(copy,before) || !copy.isEqualNode(before)) return true;
          fresh.setAttribute('data-topic','changed');
          return v2Update(copy,fresh);
        }).map(tile=>tile.getAttribute('data-art')));
        assert.deepStrictEqual(failures,[]);
      }
      // CSS и SMIL имеют разные часы. Фиксируем одну фазу вращения и пульсации.
      await p.locator('#host > svg').first().evaluate(svg=>{
        svg.pauseAnimations();
        svg.setCurrentTime(0.35);
      });
      const shot=await p.locator('#host').screenshot({animations:'disabled',style:'#cols{visibility:hidden!important}',path:'/tmp/'+name+'-'+mode+'.png'});
      if(mode==='v1') original=shot;
      else if (!original.equals(shot)) {
        // Chromium иногда округляет канал цвета сглаженного текста на единицу.
        require('child_process').execFileSync('python3',['-c',[
          'from PIL import Image,ImageChops',
          'import sys',
          'a,b=[Image.open("/tmp/"+sys.argv[1]+"-"+v+".png").convert("RGB") for v in ("v1","v2")]',
          'assert a.size == b.size',
          'assert max(hi for lo,hi in ImageChops.difference(a,b).getextrema()) <= 1'
        ].join('\n'),name]);
      }
    }
    await p.unroute('**/'+name+'.svg*');
    await p.goto(url+'&renderer=v2');
    await p.waitForSelector('#host [data-art]');
    const compact=await p.evaluate(()=>Array.from(host.querySelectorAll('[data-art]')).map(el=>[
      el.dataset.art,el.dataset.local,el.dataset.v2mode,el.childElementCount
    ]));
    for (const [type,local,mode,count] of compact) {
      assert(local==='1' && mode==='json' && count>0, name+' '+type+' compact');
      localKinds.add(type);
    }
    if (name==='devices') {
      const status=await p.evaluate(()=>{
        function labels(){return ['[data-section="activities"] .h2','[data-art="curtain"] .status','[data-art="curtain"] .name'].map(s=>host.querySelector(s).textContent);}
        langSet('ru'); const ru=labels();
        langSet('en'); const en=labels();
        langSet('ru'); return {ru,en,again:labels()};
      });
      assert.deepStrictEqual(status.ru,status.again);
      assert.strictEqual(status.en[0],'Notifications');
      assert(status.en[1].startsWith('Open ') && status.ru[1].startsWith('Открыто '));
      assert.strictEqual(status.en[2],status.ru[2]);
    }
    console.log('Совпадают',name,theme);
  }
  for(const type of ['switch','dimmer','light','curtain','roller','scene','scenes','thermostat','value','clock','forecast','chart','header','camera','ac','fancoil','tv','list','today','agenda','link','leak','valve']) assert(kinds.has(type),type);
  assert.deepStrictEqual(localKinds,kinds);
  assert.deepStrictEqual(await (await fetch(base+'_log')).json(),[]);
  await p.goto(base+'pilot.html?renderer=v2&perf=1');
  await p.waitForSelector('#host [data-art="switch"]');
  await p.waitForTimeout(650);
  await p.evaluate(()=>{
    window.beforeSwitch=document.querySelector('[data-art="switch"]');
    window.beforeSensor=document.querySelector('[data-art="value"]');
  });
  await p.click('#host [data-art="switch"]');
  await p.waitForFunction(()=>document.querySelector('[data-art="switch"]').getAttribute('data-state')==='0');
  await p.waitForTimeout(1300);
  assert.deepStrictEqual(await (await fetch(base+'_log')).json(),[['/devices/sw/controls/K1/on','0']]);
  await p.waitForFunction(()=>perfS.deltas>0);
  assert(await p.evaluate(()=>beforeSwitch.isConnected && beforeSensor.isConnected));
  await p.locator('#host [data-art="dimmer"]').hover();
  await p.mouse.down();await p.waitForTimeout(780);await p.mouse.up();
  await p.waitForFunction(()=>getComputedStyle(document.getElementById('ov')).display!=='none');
  await p.goto(base+'equipment.html?renderer=v2');
  await p.waitForSelector('#host [data-art="fancoil"]');
  await p.evaluate(()=>expand(document.querySelector('#host [data-art="fancoil"]')));
  const keys=p.locator('#ov [data-z="key"]');
  await keys.first().waitFor();
  await p.waitForTimeout(700);
  await keys.nth((await keys.count())-2).click();
  await p.waitForTimeout(800);
  const sent=await (await fetch(base+'_log')).json();
  assert.strictEqual(sent.length,2);
  assert.strictEqual(sent[1][0],'/devices/fc/controls/fan/on');
  // A damaged packet retries without a base, then reopens V2 in compatibility mode.
  await p.route('**/pilot.svg*',route=>route.request().url().includes('frame=1&') ?
    route.fulfill({contentType:'application/json',body:'{}'}) : route.continue());
  await p.goto(base+'pilot.html?renderer=v2');
  await p.waitForURL(/frames=0/);
  await p.waitForSelector('#host [data-art="switch"][data-v2mode="json"]');
  assert(await p.evaluate(()=>!localFrames() && CONTROLS.renderer==='v2'));
  await p.unroute('**/pilot.svg*');
  await p.route('**/renderer.js?*',async route=>{
    const response=await route.fetch();
    const body=(await response.text()).replace('function v2Supported(){','function v2Supported(){ return false;');
    await route.fulfill({response,body});
  });
  await p.goto(base+'pilot.html?renderer=v2');
  await p.waitForSelector('#host [data-art="switch"]');
  assert.strictEqual(await p.evaluate(()=>CONTROLS.renderer),'v1');
  assert.strictEqual((await (await fetch(base+'_log')).json()).length,2);
  assert.deepStrictEqual(errors,[]);
  console.log('OK V2');
 } finally {child.kill();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
