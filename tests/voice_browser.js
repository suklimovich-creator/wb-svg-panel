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
    // Exercise the real panel menu and sheet with a synthetic control endpoint.
    const chat=await b.newPage({viewport:{width:472,height:1024},hasTouch:true,isMobile:true});
    chat.setDefaultTimeout(5500);
    const plans=[],sent=[];
    await chat.route('**/api/voice/panels/home/**',async route=>{
      const req=route.request(),op=new URL(req.url()).pathname.split('/').pop();
      if(op==='catalog'){
        const data=await (await route.fetch()).json();
        data.mode='control';data.panel_access=true;data.recognition='text';
        data.groups=[{room:'living',name:'свет',aliases:[],ids:['library:lamp']},
                     {room:'kitchen',name:'свет',aliases:[],ids:['inline:home:d']}];
        data.panel_room='living';
        data.groups.push({room:'living',name:'шторы',aliases:[],ids:[]});
        data.elements.push({...data.elements.find(e=>e.id==='library:lamp'),id:'library:extra',title:'Второй'});
        data.groups[0].ids.push('library:extra');
        return route.fulfill({json:data});
      }
      if(op==='plan'){
        plans.push(req.postDataJSON().actions);
        return route.fulfill({json:{plan_id:String(plans.length),seconds:30}});
      }
      assert.equal(op,'execute');sent.push(req.postDataJSON().plan_id);
      await route.fulfill({json:{status:'sent'}});
    });
    await chat.goto(base+'home.html?renderer=v2&lang=ru');
    const frame=chat.frameLocator('#voice-sheet iframe');
    const submit=async text=>{
      await frame.locator('#phrase').fill(text);
      await frame.locator('#go').tap();
    };
    const done=()=>frame.locator('#result').filter({hasText:'Команда отправлена'}).waitFor();
    await chat.waitForSelector('#host svg');
    assert(await chat.locator('#voice-mic').evaluate(b=>{
      const ink=getComputedStyle(b).color;
      return getComputedStyle(b.querySelector('rect')).fill===ink&&getComputedStyle(b.querySelector('path')).stroke===ink;
    }));
    await chat.tap('#voice-mic');
    await frame.locator('#go:enabled').waitFor();
    const rect=await chat.locator('#voice-sheet').boundingBox();
    assert.equal(rect.x,0);assert.equal(rect.width,472);
    await submit('Включи подсветку в гостиной');await done();
    await submit('Выключи свет');
    const confirm=frame.locator('#result button:visible');
    await confirm.waitFor();
    assert.equal(await confirm.count(),1);
    assert.deepEqual(sent,['1']);assert.equal(plans[1].length,2);
    await confirm.tap();await done();
    await chat.tap('#voice-sheet > button');
    await chat.locator('[data-nav="menu"]').first().tap();
    await chat.tap('[data-voice-single="ask"]');
    await chat.tap('[data-voice-group="now"]');
    await chat.reload();
    await chat.tap('#voice-mic');
    await frame.locator('#go:enabled').waitFor();
    await submit('Включи подсветку в гостиной');await confirm.waitFor();
    assert.deepEqual(sent,['1','2']);
    await confirm.tap();await done();
    await submit('Выключи свет');await done();
    assert.equal(plans[3].length,2);
    await submit('Выключи свет во всем доме');await confirm.waitFor();
    assert.deepEqual(sent,['1','2','3','4']);
    await chat.close();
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
    assert.strictEqual(await p.locator('#past .mine').count(),1);
    assert((await p.innerText('#past')).includes('Яркость'));
    assert.strictEqual(await p.innerText('#mine'),'Включи свет');
    assert.strictEqual(await p.inputValue('#phrase'),'');
    await p.locator('#result button').last().tap();
    assert((await p.innerText('#result')).includes('Стол'));
    await p.fill('#phrase','Не включай свет');
    assert.strictEqual(await p.innerText('#result'),'');
    assert.deepStrictEqual(requests,Array(2).fill(['GET',base+'api/voice/panels/home/catalog',null]));
    assert.deepStrictEqual(await(await fetch(base+'_log')).json(),[]);
    assert.deepStrictEqual(errors,[]);
    await p.addInitScript(()=>{
      window.SpeechRecognition=class {
        start(){window.recording=this;window.starts=(window.starts||0)+1;}
        stop(){this.onend();}
        abort(){this.aborted=true;}
      };
      window.speechSynthesis.speak=u=>{window.spoken=u.text;};
    });
    for(const renderer of ['v1','v2']){
      await p.goto(base+'home.html?renderer='+renderer+'&lang=ru');
      const mic=p.locator('#voice-mic');
      assert.strictEqual(await p.evaluate(()=>window.starts||0),0);
      await mic.tap();
      const f=p.frameLocator('#voice-sheet iframe');
      await f.locator('#listen').waitFor();
      await p.locator('#voice-sheet').evaluate(el=>Promise.all(el.getAnimations().map(anim=>anim.finished)));
      const box=await p.locator('#voice-sheet').boundingBox();
      assert(box.width<=390 && box.height<400 && Math.abs(box.y+box.height-844)<2);
      assert(await f.locator('body').evaluate(body=>body.scrollWidth<=window.innerWidth));
      assert(await f.locator('#diagnostics').isHidden());
      await p.evaluate(()=>localStorage.setItem('wb-voice-debug','1'));
      await f.locator('#speak').check();
      await p.evaluate(()=>localStorage.removeItem('wb-voice-debug'));
      await f.locator('#diagnostics').waitFor({state:'hidden'});
      const listen=f.locator('#listen');
      await p.waitForFunction(()=>window.recording);
      assert.strictEqual(await p.evaluate(()=>window.starts),1);
      await p.evaluate(()=>{
        const rec=window.recording;
        rec.onstart();rec.onaudiostart();
        if(rec.lang!=='ru-RU')throw Error('wrong language');
        const result=[{transcript:'Включи свет'}];result.isFinal=true;
        rec.onresult({results:[result]});rec.onresult({results:[result]});
        if(rec.aborted)throw Error('abort after success');
        rec.onend();
        if(rec.aborted)throw Error('abort on end');
      });
      await f.getByText('Уточните устройство').first().waitFor();
      assert.strictEqual(await f.locator('#result button').count(),2);
      assert.strictEqual(await listen.evaluate(()=>window.spoken),'Уточните устройство');
      await listen.tap();
      assert.strictEqual(await f.locator('#past .mine').count(),1);
      assert.strictEqual(await f.locator('#past button,#past input').count(),0);
      await p.evaluate(()=>{window.recording.onerror({error:'not-allowed'});window.recording.onend();});
      assert((await f.locator('#notice').innerText()).includes('Нет доступа'));
      await listen.tap();
      await p.evaluate(()=>{window.recording.onerror({error:'network'});window.recording.onend();});
      assert((await f.locator('#notice').innerText()).includes('по сети'));
      await listen.tap();
      await p.evaluate(()=>{
        const rec=window.recording;
        rec.onresult({results:[Object.assign([{transcript:'Включи свет'}],{isFinal:false})]});
        rec.stop=()=>{rec.onerror({error:'aborted'});rec.onend();};
      });
      await listen.tap();
      assert.strictEqual(await f.locator('#phrase').inputValue(),'Включи свет');
      assert((await f.locator('#notice').innerText()).includes('Черновик'));
      assert.strictEqual(await f.locator('#result button').count(),0);
      await listen.tap();
      await p.evaluate(()=>{
        const rec=window.recording;
        rec.onresult({results:[[{transcript:'Включи свет'}]]});
        rec.onerror({error:'aborted'});
        rec.onend();
      });
      assert((await f.locator('#notice').innerText()).includes('Проверьте текст'));
      assert.strictEqual(await f.locator('#result button').count(),0);
      await listen.tap();await listen.tap();
      assert.strictEqual(await listen.getAttribute('aria-pressed'),'false');
      await f.locator('#phrase').fill('Закрой шторы в спальне');
      await f.locator('#go').tap();
      await f.locator('#result article').waitFor();
      await p.locator('#voice-sheet > button').tap();
      await mic.waitFor();
      assert.strictEqual(p.url(),base+'home.html?renderer='+renderer+'&lang=ru');
    }
    // Stand-in for the WebKit failure after a first successful command.
    const ios=await b.newPage({viewport:{width:375,height:812},hasTouch:true,isMobile:true,
      userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 27_2 like Mac OS X) AppleWebKit/605.1.15 Version/27.2 Mobile Safari/604.1'});
    ios.setDefaultTimeout(5000);
    ios.on('pageerror',err=>errors.push(err.message));
    await ios.addInitScript(()=>{
      window.starts=0;
      window.SpeechRecognition=undefined;
      window.webkitSpeechRecognition=class {
        start(){
          window.starts++;
          this.onstart();this.onaudiostart();
          if(!window.primed&&window.starts>1)return;
          window.primed=false;
          this.onspeechstart();
          setTimeout(()=>{
            this.onresult({results:[Object.assign([{transcript:'Включи свет'}],{isFinal:true})]});
            this.onend();
          },80);
        }
        stop(){throw Error('unexpected stop');}
        abort(){window.aborts=(window.aborts||0)+1;}
      };
      window.speechSynthesis.speak=u=>{
        if(u.volume!==0||u.text==='Говорите')throw Error('unexpected spoken reply');
        window.nextCue=u;
      };
    });
    await ios.goto(base+'home.html?renderer=v2&lang=ru');
    await ios.locator('[data-nav="menu"]').first().tap();
    await ios.locator('#navmenu [data-voice-debug="1"]').tap();
    await ios.locator('[data-nav="menu"]').first().tap();
    await ios.locator('#voice-mic').tap();
    const sheet=ios.frameLocator('#voice-sheet iframe');
    const listenAgain=sheet.locator('#listen');
    const mode=sheet.locator('#voice-cue');
    assert.strictEqual(await mode.inputValue(),'tone');
    // Use real Web Audio and verify that no synthesized reply was queued.
    await sheet.locator('#result').filter({hasText:'Уточните устройство'}).waitFor();
    assert.strictEqual(await listenAgain.evaluate(()=>!!window.nextCue),false);
    assert.strictEqual(await ios.evaluate(()=>window.starts),1);
    await listenAgain.evaluate(()=>{window.parent.primed=true;});
    await listenAgain.tap();
    await ios.waitForFunction(()=>window.starts===2);
    await sheet.locator('#result').filter({hasText:'Уточните устройство'}).waitFor();
    const history=await listenAgain.evaluate(()=>JSON.parse(localStorage.getItem('wb-voice-timing')));
    assert(history[0].includes('tone-suspended')&&history[0].includes('output-suspended'));
    assert(!JSON.stringify(history).includes('Включи свет'));
    await mode.selectOption('silent');
    assert(!(await sheet.locator('#speak').isChecked()));
    for(let i=2;i<5;i++){
      await listenAgain.tap();
      await sheet.getByText('Подготовка…').waitFor();
      assert.strictEqual(await ios.evaluate(()=>window.starts),i);
      await listenAgain.evaluate(()=>{
        window.parent.primed=true;
        window.nextCue.onend();
        window.nextCue.onend();
      });
      await sheet.locator('#result').filter({hasText:'Уточните устройство'}).waitFor();
      assert.strictEqual(await sheet.locator('#result button').count(),2);
      assert.strictEqual(await ios.evaluate(()=>window.starts),i+1);
    }
    await listenAgain.tap();
    await listenAgain.tap();
    await listenAgain.evaluate(()=>window.nextCue.onend());
    assert.strictEqual(await ios.evaluate(()=>window.starts),5);
    // A stalled speech engine must not block listening or trigger a second start.
    await listenAgain.tap();
    await sheet.getByText('Слушаю…',{exact:true}).waitFor();
    assert.strictEqual(await ios.evaluate(()=>window.starts),6);
    await listenAgain.evaluate(()=>window.nextCue.onend());
    assert.strictEqual(await ios.evaluate(()=>window.starts),6);
    assert.strictEqual(await ios.evaluate(()=>window.aborts||0),0);
    await sheet.locator('#dictate').waitFor({timeout:7500});
    const rows=await listenAgain.evaluate(()=>JSON.parse(localStorage.getItem('wb-voice-timing')));
    assert.strictEqual(rows.length,4);
    assert(rows[0].includes('silent-timeout')&&rows[0].includes('waiting-for-speech'));
    await sheet.locator('#dictate').tap();
    assert.strictEqual(await ios.evaluate(()=>window.aborts),1);
    assert(await sheet.locator('#phrase').evaluate(el=>el===document.activeElement));
    await mode.selectOption('off');
    await listenAgain.tap();
    assert.strictEqual(await ios.evaluate(()=>window.starts),7);
    await ios.close();
    await p.addInitScript(()=>{window.SpeechRecognition=window.webkitSpeechRecognition=undefined;});
    await p.goto(base+'voice/home');
    await p.getByText('Доступные устройства · 5').waitFor();
    assert(await p.locator('#listen').isHidden());
    await p.fill('#phrase','Включи свет');
    await p.tap('#go');
    await p.getByText('Уточните устройство').first().waitFor();
    await p.goto(base+'copy.html');
    assert.strictEqual(await p.locator('#voice-mic').count(),0);
    assert.deepStrictEqual(errors,[]);
    assert.deepStrictEqual(await(await fetch(base+'_log')).json(),[]);
    console.log('VOICE mobile preview OK');
  } finally {server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
