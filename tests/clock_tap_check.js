// Clock and forecast must remain distinct on both modern and touch-only tablets.
const assert = require('assert');
const {chromium} = require('playwright');
const {spawn} = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
(async () => {
  const temp=fs.mkdtempSync(path.join(os.tmpdir(),'clock-tap-'));
  const conf=path.join(temp,'clock.yaml'), port=process.env.CLOCK_PORT||8867;
  fs.writeFileSync(conf,'interactive: true\n'+fs.readFileSync('tests/fixtures/clock.yaml','utf8'));
  const server=spawn('python3',['tools/visual/serve.py',String(port),conf],{stdio:'ignore'});
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    const base='http://127.0.0.1:'+port+'/';
    for(let i=0;i<60;i++){
      try{if((await fetch(base+'healthz')).ok)break;}catch(e){}
      await new Promise(r=>setTimeout(r,150));
    }
    for(const renderer of ['v2','v1']) for(const legacy of [true,false]){
      const page=await browser.newPage({hasTouch:true,viewport:{width:720,height:960}});
      if(legacy)await page.addInitScript(()=>{
        Object.defineProperty(window,'PointerEvent',{value:undefined});
        ['pointerdown','pointerup','pointermove'].forEach(n=>window.addEventListener(n,e=>e.stopPropagation(),true));
      });
      await page.goto(base+'clock.html?renderer='+renderer+(legacy?'&lang=en':'&lang=ru'));
      const tile=page.locator('#host [data-art="clock"]').first();
      await tile.waitFor({timeout:5000});
      await tile.locator('[data-clock-time]').first().tap();
      await page.waitForTimeout(500);
      const timer=await page.locator('#ov .tset').count();
      assert.strictEqual(await page.locator('#ov .tset .start').innerText().then(s=>s.split(' · ')[0]),legacy?'Start':'Старт');
      await page.evaluate(()=>closeOv());
      await page.waitForTimeout(450);
      await tile.locator('[data-clock-temp]').first().tap();
      await page.waitForTimeout(600);
      const forecast=await page.locator('#ov .card svg').count();
      const clocks=await page.locator('#ov [data-clock-layout]').count();
      console.log({renderer,legacy,timer,forecast,clocks});
      assert(timer===1 && forecast===1 && clocks===0);
      await page.locator("#ov .cbtn").filter({hasText:"7d"}).tap();
      await page.waitForTimeout(450);
      assert.strictEqual(await page.locator("#ov .card svg").count(),1);
      assert.strictEqual(await page.locator("#ov [data-clock-layout]").count(),0);
      await page.close();
    }
  } finally {server.kill();await browser.close();fs.rmSync(temp,{recursive:true,force:true});}
})().catch(e=>{console.error(e);process.exitCode=1;});
