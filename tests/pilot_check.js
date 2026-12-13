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
  await p.waitForURL(base+'pilot.html');
  const kinds=new Set();
  for(const [name,theme] of [['pilot','light'],['devices','autumn'],['other','dark'],['unsupported','light'],['combined','graphite']]){
    const url=base+name+'.html?theme='+theme;
    // Одинаковый ответ сервера исключает смену минуты на часах между кадрами.
    const svg=await (await fetch(base+name+'.svg?nav=1&theme='+theme)).text();
    await p.route('**/'+name+'.svg*',r=>r.fulfill({contentType:'image/svg+xml',body:svg}));
    let original;
    for(const mode of ['v1','v2']){
      await p.goto(url+(mode==='v2'?'&renderer=v2':''));
      await p.waitForSelector('#host [data-art]');
      await p.evaluate(()=>document.fonts.ready);
      assert.strictEqual(await p.evaluate(()=>CONTROLS.renderer),mode);
      const tiles=await p.locator('#host [data-art]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-art')));
      tiles.forEach(t=>kinds.add(t));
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
    console.log('Совпадают',name,theme);
  }
  for(const type of ['switch','dimmer','light','curtain','roller','scene','scenes','thermostat','value']) assert(kinds.has(type),type);
  assert.deepStrictEqual(await (await fetch(base+'_log')).json(),[]);
  await p.goto(base+'pilot.html?renderer=v2');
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
  assert(await p.evaluate(()=>beforeSwitch.isConnected && beforeSensor.isConnected));
  await p.locator('#host [data-art="dimmer"]').hover();
  await p.mouse.down();await p.waitForTimeout(780);await p.mouse.up();
  await p.waitForFunction(()=>getComputedStyle(document.getElementById('ov')).display!=='none');
  assert.deepStrictEqual(errors,[]);
  console.log('OK V2');
 } finally {child.kill();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
