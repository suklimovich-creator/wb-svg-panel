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
  await p.waitForSelector('#host [data-nav="menu"]');
  assert(!p.url().includes('renderer=v2'));
  await p.route('**/api/v2/panels/pilot',r=>r.fulfill({status:503,body:'offline'}));
  await p.goto(base+'pilot.html?renderer=v2');
  await p.waitForSelector('#host [data-nav="menu"]');
  assert(!p.url().includes('renderer=v2'));
  assert.deepStrictEqual(errors,[]);
  console.log('OK V2');
 } finally {child.kill();if(browser)await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
