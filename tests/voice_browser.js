const {chromium} = require('playwright');
const {spawn} = require('child_process');
const assert = require('assert');
(async () => {
  const b = await chromium.launch({executablePath:process.env.CHROMIUM});
  const base = 'http://127.0.0.1:8876/';
  const server = spawn('python3',['tests/voice_check.py','--serve'],{stdio:'inherit'});
  try {
    for(let i=0;i<60;i++){
      try {if((await fetch(base+'_log')).ok)break;} catch(e) {}
      await new Promise(r=>setTimeout(r,150));
    }
    const p = await b.newPage({viewport:{width:390,height:844},hasTouch:true});
    p.setDefaultTimeout(4500);
    const errors = [], requests = [];
    p.on('pageerror',e=>errors.push(e.message));
    await p.goto(base+'voice/home');
    await p.getByText('Доступные устройства · 5').waitFor();
    p.on('request',r=>requests.push([r.method(),r.url(),r.postData()]));
    for (const [phrase, result] of [['Сделай подсветку в гостиной на 40 процентов','Яркость — 40 %'],
                                   ['Включи свет','Уточните устройство']]) {
      await p.fill('#phrase',phrase);
      await p.tap('#go');
      await p.waitForFunction(s=>document.getElementById('result').textContent.includes(s),result);
    }
    assert.strictEqual(await p.locator('#result button').count(),2);
    await p.locator('#result button').last().tap();
    assert((await p.innerText('#result')).includes('Стол'));
    await p.fill('#phrase','Не включай свет');
    assert.strictEqual(await p.innerText('#result'),'');
    assert.deepStrictEqual(requests,Array(2).fill(['GET',base+'api/voice/panels/home/catalog',null]));
    assert.deepStrictEqual(await(await fetch(base+'_log')).json(),[]);
    assert.deepStrictEqual(errors,[]);
    console.log('VOICE mobile preview OK');
  } finally {server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
