const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
(async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM});
 const port=8878,base='http://127.0.0.1:'+port+'/';
 const server=spawn('python3',['tools/visual/serve.py',String(port),'tests/fixtures/editor/managed.yaml'],{stdio:'ignore'});
 try{
  for(let i=0;i<50;i++){
   try{if((await fetch(base+'healthz')).ok)break;}catch(e){}
   await new Promise(r=>setTimeout(r,150));
  }
  const p=await b.newPage({viewport:{width:320,height:720},hasTouch:true});
  p.setDefaultTimeout(5000);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('dialog',d=>d.accept());
  await p.goto(base+'editor/summary');
  await p.tap('#yaml-open');
  const area=p.locator('#yaml-text');
  await area.waitFor();
  const raw=await area.inputValue();
  assert(raw.includes('!include panels.yaml'));
  assert(await p.locator('#yaml-paint .key').count()>0);
  assert(!await p.locator('#yaml-file option[value="secrets.yaml"]').count());
  await area.fill(raw+'voice: [');
  await p.tap('#yaml-apply');
  await p.waitForSelector('#yaml-lines .bad');
  assert.strictEqual(await area.inputValue(),raw+'voice: [');
  await area.fill(raw+'voice:');
  await area.press('End');
  await area.press('Enter');
  assert((await area.inputValue()).endsWith('voice:\n  '));
  await area.fill(raw+'voice:\n  mode: preview\n  panels: [room]\n');
  await p.tap('#yaml-compare');
  assert((await p.innerText('#yaml-diff')).includes('+ voice:'));
  assert(await p.evaluate(()=>document.querySelector('#yaml-sheet').scrollWidth<=innerWidth));
  await p.tap('#yaml-apply');
  await p.waitForSelector('#yaml-sheet',{state:'hidden'});
  await p.tap('#yaml-open');
  await area.waitFor();
  assert((await area.inputValue()).includes('mode: preview'));
  await p.selectOption('#yaml-file','panels.yaml');
  await p.waitForFunction(()=>document.querySelector('#yaml-text').value.includes('Комната'));
  await area.fill((await area.inputValue()).replace('Комната','Столовая'));
  await p.tap('#yaml-apply');
  await p.waitForSelector('#yaml-sheet',{state:'hidden'});
  assert((await p.textContent('#panels')).includes('Столовая'));
  await p.tap('#check');
  await p.waitForFunction(()=>document.querySelector('#details').textContent.includes('Изменён YAML'));
  assert.deepStrictEqual(errors,[]);
  console.log('YAML mobile OK');
 } finally {server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
