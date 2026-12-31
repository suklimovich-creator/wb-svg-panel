const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM});
 const port=8881,base='http://127.0.0.1:'+port+'/';
 const server=spawn('python3',['tools/visual/serve.py',String(port),'tests/fixtures/editor/managed.yaml'],{stdio:'ignore'});
 try{
  for(let i=0;i<50;i++){
   try{if((await fetch(base+'healthz')).ok)break;}catch(e){}
   await new Promise(r=>setTimeout(r,150));
  }
  const p=await b.newPage({viewport:{width:375,height:812},isMobile:true,hasTouch:true});
  p.setDefaultTimeout(4500);
  const cdp=await p.context().newCDPSession(p);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('dialog',d=>d.accept());
  await p.goto(base+'editor/summary');
  await p.waitForSelector('#preview-image:visible');
  await p.tap('.preview-options summary');
  await p.selectOption('#preview-renderer','v2');
  await p.waitForFunction(()=>v2JsonStats.create>0 &&
    !decodeURIComponent(document.querySelector('#preview-image').src).includes('data-art='));
  assert.equal(await p.inputValue('#preview-renderer'),'v2');
  assert.equal(await p.evaluate(()=>v2JsonStats.fallback),0);
  assert(!await p.evaluate(()=>/data-(topic|kind|v2json|pad)=/.test(
    decodeURIComponent(document.querySelector('#preview-image').src))));
  await p.tap('#map-edit');
  const first=p.locator('[data-placement="inline_1"]'), second=p.locator('[data-placement="inline_2"]');
  await first.tap();
  assert(!await p.isVisible('#inspector'));
  assert(!await p.isVisible('#map-to'));
  assert(await p.isVisible('#map-properties'));
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  async function drag(from,to,cancel) {
    await p.locator('#map-frame').evaluate(el=>el.scrollIntoView({block:'center'}));
    const a=await from.boundingBox(), z=await to.boundingBox();
    const send=(type,t)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[
      {x:(a.x+a.width/2)*(1-t)+(z.x+z.width/2)*t,y:(a.y+a.height/2)*(1-t)+(z.y+z.height/2)*t}]});
    await send('touchStart',0);
    for(let i=1;i<=5;i++)await send('touchMove',i/5);
    if(cancel){
      await cdp.send('Input.dispatchTouchEvent',{type:'touchCancel',touchPoints:[]});
      await p.waitForSelector('.dragging',{state:'detached'});
      return;
    }
    const result=p.waitForResponse(r=>r.url().includes('/operation?result=panel'));
    await send('touchEnd',1);
    const reply=await result;
    assert(reply.ok(),await reply.text());
  }
  await drag(first,second,true);
  assert(await p.locator('#instances li:first-child[data-instance="inline_1"]').count());
  await drag(first,second);
  await p.waitForSelector('#instances li:first-child[data-instance="inline_2"]');
  await p.waitForSelector('.region.picked');
  await drag(p.locator('.handle[aria-label="Перенос"]'),second);
  await p.waitForSelector('#instances li:first-child[data-instance="inline_1"]');
  await p.waitForSelector('.region.picked');
  assert.strictEqual(await p.evaluate(()=>String(window.getSelection())),'');
  // Let the browser finish the touch sequence before the next tap.
  await p.waitForTimeout(450);
  await p.tap('#map-transfer');
  await p.waitForSelector('#map-to');
  await p.tap('#map-properties');
  await p.waitForSelector('#inspector.open');
  await p.tap('#close-inspector');
  await p.tap('#instances li:first-child button:first-child');
  assert(!await p.isVisible('#inspector'));
  await p.tap('#library-link');
  await p.tap('#yaml-menu summary');
  await p.tap('#yaml-open');
  await p.waitForSelector('#yaml-text');
  await p.selectOption('#yaml-file','panels.yaml');
  await p.waitForFunction(()=>document.querySelector('#yaml-text').value.includes('Комната'));
  const t=p.locator('#yaml-text');
  await t.fill((await t.inputValue()).replace('Комната','Зал'));
  await p.tap('#yaml-apply');
  await p.waitForSelector('#yaml-sheet',{state:'hidden'});
  await p.tap('#editor-link');
  await p.waitForFunction(()=>document.querySelector('#panels').textContent.includes('Зал'));
  assert.deepStrictEqual(errors,[]);
  assert.deepStrictEqual(await(await fetch(base+'_log')).json(),[]);
  console.log('Mobile drag twice + library YAML OK');
 }finally{server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
