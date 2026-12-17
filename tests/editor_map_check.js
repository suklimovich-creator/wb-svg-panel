const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM});
 const port=8875,base='http://127.0.0.1:'+port+'/';
 const server=spawn('python3',['tools/visual/serve.py',String(port),'tests/fixtures/editor/managed.yaml'],{stdio:'ignore'});
 try{
  for(let i=0;i<50;i++){
   try{if((await fetch(base+'healthz')).ok)break;}catch(e){}
   await new Promise(r=>setTimeout(r,150));
  }
  const p=await b.newPage({viewport:{width:1250,height:900}});
  p.setDefaultTimeout(4500);
  const errors=[];
  p.on('pageerror',e=>{errors.push(e.message);console.log(e.message);});
  p.on('dialog',d=>d.accept());
  p.on('response',r=>{if(r.status()>=400)console.log(r.status(),r.url().split('/').pop());});
  await p.goto(base+'editor/summary');
  await p.check('#map-edit');
  const first=p.locator('[data-placement="inline_1"]');
  await first.click();
  const h=p.locator('#map-layer [aria-label="Размер"]');
  const a=await h.boundingBox();
  await p.mouse.move(a.x+22,a.y+22);
  await p.mouse.down();
  await p.mouse.move(a.x+100,a.y+22,{steps:5});
  const result=p.waitForResponse(r=>r.url().endsWith('/operation'));
  await p.mouse.up();
  const reply=await result;
  assert(reply.ok(),await reply.text());
  await first.waitFor();
  await p.click('#draft-undo');
  await first.waitFor();
  await p.check('#map-multi');
  await first.click();
  await p.locator('[data-placement="inline_2"]').click();
  assert.strictEqual(await p.locator('.region.picked').count(),2);
  assert.deepStrictEqual(errors,[]);
  assert.deepStrictEqual(await(await fetch(base+'_log')).json(),[]);
  console.log('graphical editor OK');
 }finally{server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
