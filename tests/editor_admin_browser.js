const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
const key=require('crypto').randomBytes(32).toString('hex');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM});
 const port=8884,base='http://127.0.0.1:'+port+'/';
 const server=spawn('python3',['tools/visual/serve.py',String(port),'tests/fixtures/editor/managed.yaml'],
    {stdio:'ignore',env:{...process.env,WB_MCP_ADMIN:key}});
 try{
  for(let i=0;i<50;i++){
   try{if((await fetch(base+'healthz')).ok)break;}catch(e){}
   await new Promise(r=>setTimeout(r,150));
  }
  const p=await b.newPage({viewport:{width:320,height:720},hasTouch:true});
  p.setDefaultTimeout(4500);
  const errors=[];
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.message);});
  let accept=false;
  p.on('dialog',d=>accept?d.accept():d.dismiss());
  await p.goto(base+'editor/summary');
  const menu=p.locator('#yaml-menu summary');
  for(const width of [320,390,768,1200]){
   await p.setViewportSize({width,height:720});
   assert.equal(await p.locator('.editor-nav > *').count(),6);
   await menu.tap();
   assert(await p.locator('.yaml-choices').evaluate(el=>{
    const rect=el.getBoundingClientRect();
    return rect.left>=0 && rect.right<=innerWidth && el.scrollWidth<=el.clientWidth;
   }));
   await p.keyboard.press('Escape');
   assert(!await p.isVisible('.admin-link'));
  }
  await p.setViewportSize({width:320,height:720});
  await menu.tap();
  await p.tap('.admin-link');
  await p.fill('#admin-key',key);
  await p.tap('#admin-login');
  await p.tap('#yaml-open');
  const area=p.locator('#yaml-text');
  await area.waitFor();
  assert(await p.locator('#admin-publish').evaluate(el=>el.getBoundingClientRect().right<=320));
  const raw=await area.inputValue();
  assert(raw.includes('!include panels.yaml')&&!raw.includes('__WB_LOCKED'));
  await area.fill(raw+'\nmqtt:\n  host: localhost\n  port: 1884\n');
  await p.selectOption('#yaml-file','secrets.yaml');
  assert.equal(await p.inputValue('#yaml-file'),'config.yaml');
  accept=true;
  await p.selectOption('#yaml-file','secrets.yaml');
  await p.waitForFunction(()=>document.querySelector('#yaml-text').value.includes('test-editor-token-abc'));
  await p.selectOption('#yaml-file','config.yaml');
  await p.waitForFunction(()=>document.querySelector('#yaml-text').value.includes('port: 1884'));
  await p.tap('#yaml-apply');
  await p.waitForSelector('#admin-publish:enabled');
  assert((await p.textContent('#yaml-note')).includes('mqtt'));
  await p.tap('#admin-publish');
  await area.waitFor({state:'hidden'});
  assert.equal(await area.inputValue(),'');
  await p.tap('#yaml-open');
  await area.waitFor();
  assert((await area.inputValue()).includes('port: 1884'));
  await p.tap('#yaml-close');
  await p.tap('#admin-logout');
  await p.waitForSelector('#admin-key');
  assert(!await p.evaluate(()=>document.body.textContent.includes('test-editor-token-abc')));
  assert.deepStrictEqual(errors,[]);
  console.log('Admin mobile, secret confirmation, MQTT and publication OK');
 }finally{server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
