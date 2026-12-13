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
  await p.waitForSelector('[data-renderer="v2"]');
  for (const [width,height] of [[390,844],[844,390],[320,520],[390,844]]){
    await p.setViewportSize({width,height});
    await p.waitForFunction(()=>{
      const m=document.querySelector('#navmenu'),r=m.getBoundingClientRect();
      m.scrollTop=m.scrollHeight;
      return r.height>0 && r.bottom<=innerHeight && r.right<=innerWidth &&
        m.querySelector('.mlink').getBoundingClientRect().bottom<=r.bottom;
    });
  }
  await p.evaluate(()=>closeMenu());
  const v1=await p.locator('#host').innerText();
  await p.screenshot({path:'/tmp/pilot-v1.png'});
  await p.click('[data-nav="menu"]');
  await p.click('[data-renderer="v2"]');
  await p.waitForSelector('[data-kind="dimmer"]');
  await p.screenshot({path:'/tmp/pilot-v2.png'});
  const values=await p.locator('[data-reading]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-reading')));
  assert(v1.includes('22.4 °C') && v1.includes('Лента') && v1.includes('Свет'));
  await p.waitForTimeout(2200);
  assert.strictEqual(await p.locator('[data-reading]').count(),3);
  assert.deepStrictEqual(values,['Вкл','22,4 °C','70 %']);
  await p.click('[data-kind="switch"]');
  assert.deepStrictEqual(await (await fetch(base+'_log')).json(),[]);
  await p.click('#return');
  await p.waitForSelector('#host [data-nav="menu"]');
  await p.goto(base+'other.html?renderer=v2');
  await p.waitForSelector('[data-kind="thermostat"]');
  await p.goto(base+'devices.html?renderer=v2&theme=light&cols=3');
  await p.waitForSelector('[data-kind="scenes"]');
  assert.deepStrictEqual(await p.locator('h2').allTextContents(),['Окна','Свет']);
  assert.strictEqual(await p.locator('h1').innerText(),'Устройства');
  assert.strictEqual(await p.locator('[data-kind]').count(),5);
  assert.strictEqual(await p.locator('[data-kind="roller"]').getAttribute('data-reading'),'60 %');
  assert.strictEqual(await p.locator('[data-kind="curtain"]').getAttribute('data-reading'),'40 %');
  assert((await p.locator('svg').first().getAttribute('viewBox')).startsWith('0 0 564 '));
  await p.screenshot({path:'/tmp/dev104.png'});
  await p.goto(base+'unsupported.html?renderer=v2');
  await p.waitForSelector('[data-kind="clock"] image[data-ready]');
  await p.waitForSelector('[data-kind="forecast"] image[data-ready]');
  for (const kind of ["chart","header","camera"]) await p.waitForSelector('[data-kind="'+kind+'"] image[data-ready]');
  assert.strictEqual(await p.locator('[data-kind="switch"]').count(),1);
  assert.strictEqual(await p.locator('[data-kind="clock"]').getAttribute('data-preview'),'1');
  assert(p.url().includes('renderer=v2'));
  await p.goto(base+"combined.html?renderer=v2");
  await p.waitForSelector('[data-kind="clock"][data-preview="5"] image[data-ready]');
  await p.goto(base+"unsupported.html?renderer=v2");
  await p.waitForSelector('[data-kind="forecast"] image[data-ready]');
  await p.route('**/tile/unsupported/2.svg*',r=>r.fulfill({status:503,body:'offline'}));
  await p.waitForSelector('[data-kind="forecast"][data-error]');
  assert.strictEqual(await p.locator('[data-kind="clock"] image[data-ready]').count(),1);
  assert(p.url().includes('renderer=v2'));
  assert.deepStrictEqual(await (await fetch(base+'_log')).json(),[]);
  await p.route('**/api/v2/panels/pilot*',r=>r.fulfill({status:503,body:'offline'}));
  await p.goto(base+'pilot.html?renderer=v2');
  await p.waitForSelector('#host [data-nav="menu"]');
  assert(!p.url().includes('renderer=v2'));
  await p.waitForSelector('[role=status]:has-text("получить данные V2")');
  assert.deepStrictEqual(errors,[]);
  console.log('OK V2');
 } finally {child.kill();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
