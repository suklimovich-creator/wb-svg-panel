const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
const base='http://127.0.0.1:8878/';
(async()=>{
  const server=spawn('python3',['tests/extensions_check.py','--serve'],{stdio:'inherit'});
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    let key;
    for(let i=0;i<60;i++){
      try {const response=await fetch(base+'_fixture');if(response.ok){key=await response.text();break;}}catch(ignore){}
      await new Promise(resolve=>setTimeout(resolve,150));
    }
    assert(key);
    const p=await browser.newPage({viewport:{width:375,height:812},isMobile:true,hasTouch:true});
    const errors=[];
    p.on('pageerror',err=>errors.push(err.message));
    p.on('dialog',d=>d.accept());
    p.setDefaultTimeout(7500);
    await p.goto(base);
    await p.getByText('Расширения',{exact:true}).tap();
    await p.waitForSelector('#admin');
    assert(!(await p.content()).includes(key));
    await p.fill('#admin',key);
    await p.tap('#signin button');
    await p.tap('#voice-toggle');
    await p.waitForSelector('#services .row');
    assert.strictEqual(await p.locator('#services .row').count(),4);
    await p.selectOption('#voice-mode','preview');
    await p.locator('#panels .row').first().locator('input').first().check();
    await p.locator('#devices input').first().check();
    await p.tap('#save');
    await p.getByText('Опубликовано.',{exact:false}).waitFor();
    await p.tap('#issue');
    await p.waitForSelector('#issued');
    assert((await p.inputValue('#issued')).length>32);
    await p.tap('#hide');
    await p.selectOption('#voice-mode','control');
    await p.tap('#save');
    await p.waitForFunction(()=>document.querySelector('#voice-state').textContent==='Управление');
    await p.reload();
    await p.waitForSelector('#access-screen');
    await p.tap('#access-screen summary');
    await p.locator('#scope input').first().check();
    await p.tap('#pair');
    await p.waitForFunction(()=>document.querySelector('#pair-result').textContent.includes('Готово'));
    await p.selectOption('#access','read');
    await p.tap('#mcp button[type=submit],#mcp button:not([type])');
    await p.waitForSelector('#client-key');
    await p.tap('#test');
    await p.waitForFunction(()=>document.querySelector('#mcp-result').textContent.includes('Каталог доступен'));
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
    await p.selectOption('#access','off');
    await p.tap('#mcp button:not([type])');
    await p.waitForFunction(()=>document.querySelector('#mcp-state').textContent==='Отключён');
    await p.tap('#exit');
    await p.waitForSelector('#admin');
    await p.goto(base+'voice/home');
    await p.waitForFunction(()=>document.querySelector('#explain').textContent.includes('авторизован'));
    await p.fill('#phrase','Включи свет');
    await p.tap('#go');
    await p.waitForSelector('#result button');
    assert.strictEqual(await p.locator('#result input').count(),0);
    await p.goto(base+'home.html');
    await p.waitForSelector('#voice-mic');
    assert.deepStrictEqual(errors,[]);
    console.log('Extensions mobile: login, discovery, preview, key, control, MCP on/test/off OK');
  }finally{await browser.close();server.kill();}
})().catch(err=>{console.error(err);process.exitCode=1;});
