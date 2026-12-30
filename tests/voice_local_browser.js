const {chromium}=require('playwright');
const {spawn}=require('child_process');
const assert=require('assert');
(async()=>{
  const b=await chromium.launch({executablePath:process.env.CHROMIUM,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']});
  const server=spawn('python3',['tests/voice_check.py','--serve','--vosk'],{stdio:'inherit'});
  const base='http://127.0.0.1:8876/';
  try{
    for(let i=0;i<60;i++){
      try{if((await fetch(base+'_log')).ok)break;}catch(e){}
      await new Promise(r=>setTimeout(r,150));
    }
    const p=await b.newPage({viewport:{width:390,height:844}});
    const real=!!process.env.TEST_VOSK_DIR,errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,200));});
    if(!real)await p.addInitScript(()=>{
      window.passes=[];window.answers=['[unk]','включи подсветку в гостиной','включи подсветку в гостиной'];
      window.Vosk={Model:class {
        on(k,f){if(k==='load')setTimeout(()=>f({result:true}),0);}
        KaldiRecognizer=class {
          constructor(rate,grammar){this.g=grammar;}
          on(k,f){this[k]=f;}
          acceptWaveformFloat(a){passes.push([this.g,a.length,a[100]]);}
          retrieveFinalResult(){setTimeout(()=>this.result({result:{text:answers.shift()}}),10);}
          remove(){}
        };
      }};
    });
    await p.goto(base+'voice/home');
    await p.waitForSelector('#local-settings');
    await p.click('#local-settings summary');
    await p.fill('#local-extra','лампа у дивана');
    assert.equal(await p.inputValue('#local-reuse'),'off');
    await p.reload();
    assert.equal(await p.inputValue('#local-extra'),'лампа у дивана');
    async function record(){
      await p.click('#listen');
      await p.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Слушаю'),null,{timeout:5000});
      await p.waitForTimeout(600);
      await p.click('#listen');
      await p.waitForFunction(()=>!document.querySelector('#go').disabled,null,{timeout:60000});
      console.log(await p.textContent('#notice'));
    }
    await record();
    if(real){
      assert((await p.textContent('#voice-timing')).includes('Vosk · свободная речь'));
      assert((await p.textContent('#notice')).includes('разобрать фразу'));
    }else{
      assert.equal(await p.innerText('#mine'),'включи подсветку в гостиной');
      const [a,c]=await p.evaluate(()=>passes);
      assert(a[0].includes('лампа у дивана')&&a[0].includes('ванна')&&a[0].includes('люстра'));
      assert(!c[0]);assert.deepStrictEqual(a.slice(1),c.slice(1));
      assert.equal(await p.inputValue('#phrase'),'');
      await p.waitForSelector('#result article');
      await record();
      await p.waitForSelector('#result article');
      assert.equal(await p.evaluate(()=>passes.length),3);
      await p.click('#listen');await p.fill('#phrase','отмена');
      assert.equal(await p.getAttribute('#listen','aria-pressed'),'false');
    }
    {
      await p.addInitScript(()=>{
        const media=navigator.mediaDevices,get=media.getUserMedia.bind(media);
        window.calls=0;
        media.getUserMedia=async opts=>{
          window.calls++;
          const s=await get(opts);
          window.track=s.getAudioTracks()[0];
          return s;
        };
      });
      await p.goto(base+'home.html?renderer=v2&lang=ru');
      await p.evaluate(()=>localStorage.setItem('wb-voice-debug','1'));
      await p.click('#voice-mic');
      const first=p.frameLocator('#voice-sheet iframe');
      await first.getByText(/Слушаю… Нажмите/).first().waitFor({timeout:8000});
      await p.waitForTimeout(500);
      await first.locator('#listen').click();
      await p.waitForFunction(()=>window.track.readyState==='ended');
      await first.locator('#local-settings summary').click();
      await first.locator('#local-reuse').selectOption('minute');
      await p.click('#voice-sheet > button');
      await p.evaluate(()=>{window.calls=0;if(window.answers)window.answers.push('включи подсветку в гостиной');});
      for(let i=0;i<2;i++){
        await p.click('#voice-mic');
        const sheet=p.frameLocator('#voice-sheet iframe');
        await sheet.getByText(/Слушаю… Нажмите/).first().waitFor({timeout:8000});
        await sheet.locator('#listen').evaluate(button=>new Promise((resolve,reject)=>{
          const until=Date.now()+2500;
          function check(){
            if(parseFloat(button.style.getPropertyValue('--level'))>0)return resolve();
            if(Date.now()>until)return reject(new Error('no audio meter'));
            requestAnimationFrame(check);
          }
          check();
        }));
        await p.waitForTimeout(600);
        await sheet.locator('#listen').click();
        if(real)await sheet.locator('#notice').filter({hasText:'разобрать фразу'}).waitFor({timeout:30000});
        else await sheet.locator('#result article').waitFor({timeout:5000});
        assert.equal(await p.evaluate(()=>window.track.enabled),false);
        await p.click('#voice-sheet > button');
      }
    }
    assert.equal(await p.evaluate(()=>window.calls),1);
    await p.evaluate(()=>window.dispatchEvent(new Event('pagehide')));
    assert.equal(await p.evaluate(()=>window.track.readyState),'ended');
    assert.deepStrictEqual(errors,[]);
    assert.deepStrictEqual(await(await fetch(base+'_log')).json(),[]);
    console.log('Local Voice OK');
  }finally{server.kill();await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
