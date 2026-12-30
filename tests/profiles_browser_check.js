const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM});
 const port=8886,base='http://127.0.0.1:'+port+'/';
 const server=spawn('python3',['tools/visual/serve.py',String(port),'tests/fixtures/editor/profiles.yaml'],{stdio:'ignore'});
 try{
  for(let i=0;i<50;i++){
   try{if((await fetch(base+'healthz')).ok)break;}catch(e){}
   await new Promise(r=>setTimeout(r,150));
  }
  const p=await b.newPage({viewport:{width:375,height:812},isMobile:true,hasTouch:true});
  p.setDefaultTimeout(8000);
  const errors=[];
  p.on('pageerror',e=>{errors.push(e.message);console.log(e.message);});
  p.on('dialog',d=>d.accept());
  await p.goto(base+'screen-start');
  assert(await p.locator('a[href="extensions?register=1"]').isVisible());
  assert(!(await p.innerText('body')).includes('web-'));
  await p.goto(base+'editor/home');
  await p.tap('.editor-nav a[href$="view=rooms"]');
  await p.waitForSelector('#room-list button');
  assert.equal(await p.locator('#room-list button').count(),2);
  await p.tap('#create-room');
  await p.fill('#room-id','kitchen');
  await p.fill('#room-title','Kitchen');
  await p.tap('#room-form details summary');
  await p.fill('#room-groups',JSON.stringify({вечер:{include:['lamp'],aliases:['уют']}}));
  await p.tap('#room-form button:first-of-type');
  await p.waitForFunction(()=>document.querySelector('#room-menu option[value=kitchen]'));
  assert((await p.innerText('#room-list')).includes('Kitchen'));
  await p.tap('.editor-nav a[href$="view=screens"]');
  await p.tap('#create-screen');
  const id=await p.inputValue('#screen-id');
  assert(/^screen-\d{3,}$/.test(id));
  assert(await p.locator('#screen-id').isHidden());
  await p.fill('#screen-title','Test screen');
  await p.selectOption('#context-rooms','kitchen');
  await p.tap('#context-add');
  await p.selectOption('#context-rooms','a');
  await p.tap('#context-add');
  assert.equal(await p.inputValue('#screen-rooms'),'kitchen, a');
  await p.tap('#screen-form button:last-child');
  await p.waitForFunction(id=>Array.from(document.querySelector('#screen-menu').options).some(o=>o.value===id),id);
  await p.locator('#profile-list button').filter({hasText:'Test screen'}).tap();
  assert.equal(await p.inputValue('#screen-rooms'),'kitchen, a');
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await p.tap('#editor-link');
  await p.tap('.preview-options summary');
  await p.selectOption('#preview-size','360');
  assert.equal(await p.locator('#map-frame').evaluate(n=>n.style.width),'360px');
  await p.goto(base+'editor/library?element=mirror');
  await p.waitForSelector('input[name=ref]');
  assert.equal(await p.inputValue('input[name=ref]'),'air.value');
  assert(await p.locator('#available-readings option[value="air.value"]').count());
  assert.deepEqual(errors,[]);
  console.log('OK profiles mobile');
 }finally{server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
