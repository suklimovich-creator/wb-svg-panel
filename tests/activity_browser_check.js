// Геометрия после тиков и принадлежность списка активной секции.
const {chromium}=require('playwright'), fs=require('fs'), assert=require('assert');
const {spawn}=require('child_process'), os=require('os'), path=require('path');
const ROOT=process.env.REPO_ROOT||path.join(__dirname,'..');

async function realPanel(browser){
 // Настоящий сервер и настоящий SVG: упрощённый DOM выше не воспроизводил
 // масштаб viewBox→CSS, кэш панели и последующий click после pointerup.
 const port=+(process.env.ACTIVITY_PORT||8897), base='http://127.0.0.1:'+port+'/';
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'wb-activity-')), conf=path.join(dir,'clock.yaml');
 const yaml=fs.readFileSync(path.join(ROOT,'tests/fixtures/clock.yaml'),'utf8')
  .replace('screens:\n','interactive: true\nscreensaver: {after: 5m, panel: clock}\nscreens:\n');
 fs.writeFileSync(conf,yaml);
 const child=spawn('python3',['tools/visual/serve.py',String(port),conf],{cwd:ROOT,stdio:'ignore'});
 const p=await browser.newPage({viewport:{width:390,height:844}});
 try {
  let up=false;
  for(let i=0;i<60;i++){
   try {up=(await fetch(base+'healthz')).ok;}catch(e){}
   if(up)break;await new Promise(r=>setTimeout(r,250));
  }
  assert(up,'real activity server did not start');
  if(process.env.NO_RESIZE_OBSERVER) await p.addInitScript(()=>{window.ResizeObserver=undefined;});
  await p.goto(base+'clock.html');
  await p.waitForSelector('#host [data-section="activities"]');
  await p.locator('#host [data-section="activities"]').click();
  await p.waitForSelector('#actlist.open');
  async function geometry(items){
   await p.waitForFunction(n=>document.querySelectorAll('#actlist .arow').length===n,items);
   await p.waitForFunction(()=>{const a=document.querySelector('[data-act-area]');return a&&Math.abs(a.getBoundingClientRect().height-window.actPanelHeight())<=1;},null,{timeout:5000});
   const g=await p.evaluate(()=>{const l=document.getElementById('actlist'),a=l.querySelector('.aadd');
    return {client:l.clientHeight,scroll:l.scrollHeight,plus:a.getBoundingClientRect().bottom<=l.getBoundingClientRect().bottom+1};});
   assert(g.plus,'real SVG clips the plus button');assert(g.scroll<=g.client+1,'real SVG adds unnecessary scrollbar: '+JSON.stringify(g));
  }
  async function expandedFit(oldHeight){
   await p.waitForFunction(h=>{const a=document.querySelector('[data-act-area]');return a&&+a.getAttribute('height')>h;},oldHeight,{timeout:5000});
   await p.waitForFunction(()=>{const l=document.getElementById('actlist'),a=l&&l.querySelector('.aadd');
    return l&&a&&l.scrollHeight<=l.clientHeight+1&&a.getBoundingClientRect().bottom<=l.getBoundingClientRect().bottom+1;},null,{timeout:5000});
  }
  async function layoutState(){
   return p.evaluate(()=>{const l=document.getElementById('actlist'),a=document.querySelector('[data-act-area]'),
    next=document.querySelector('#host [data-section]:not([data-section="activities"])');
    return {area:+a.getAttribute('height'),css:window.actPanelHeight(),listBottom:l.getBoundingClientRect().bottom,
      nextTop:next&&next.getBoundingClientRect().top,scroll:l.scrollHeight,client:l.clientHeight};});
  }
  await geometry(0);
  await p.locator('#host [data-clock-block^="clock"] [data-clock-time]').first().click();
  await p.waitForSelector('#ov .tset');await p.waitForTimeout(250);
  assert.strictEqual(await p.locator('#ov .card svg').count(),0,'click after pointerup opened forecast over timer setup');
  await p.evaluate(()=>closeOv());
  async function post(url,body){await p.evaluate(async data=>{const r=await fetch(data.url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data.body)});if(!r.ok)throw new Error('HTTP '+r.status);},{url:url,body:body});}
  await post('api/timer',{name:'Чай',duration:300});await geometry(1);
  // Позднее изменение метрик уже открытой строки без новой ревизии MQTT.
  const single=(await layoutState()).area;
  const metrics=await p.addStyleTag({content:'#actlist .arow.timer{padding-bottom:32.5px}'});
  await expandedFit(single);
  await metrics.evaluate(el=>el.remove());
  await geometry(1);
  await post('api/timer',{name:'Паста',duration:300});await geometry(2);
  // Раскрытая строка должна увеличить SVG и сдвинуть следующий раздел,
  // а не прокручиваться внутри прежнего data-act-area.
  const compact=await layoutState(), firstTimer=p.locator('#actlist .arow.timer').first();
  await firstTimer.click();await p.waitForSelector('#actlist .arow.timer.exp');
  await expandedFit(compact.area);
  const grown=await layoutState();
  assert(grown.css>compact.css&&grown.nextTop>compact.nextTop+20,'expanded timer did not move the next section: '+JSON.stringify({compact:compact,grown:grown}));
  assert(grown.listBottom<=grown.nextTop+1,'expanded list overlaps the next section: '+JSON.stringify(grown));
  await p.waitForTimeout(1100);assert.deepStrictEqual(await layoutState(),grown,'panel height keeps growing after SVG responses');
  await firstTimer.click();await p.waitForFunction(()=>!document.querySelector('#actlist .arow.exp'));
  await geometry(2);const returned=await layoutState();
  assert(Math.abs(returned.nextTop-compact.nextTop)<=2,'collapsed timer did not restore the next section position');
  // Оба варианта с панели пользователя: идущий и завершившийся таймер.
  await post('api/timer',{name:'Короткий',duration:2});await geometry(3);
  const triple=(await layoutState()).area;
  const short=p.locator('#actlist .arow.timer').filter({hasText:'Короткий'}),shortId=await short.getAttribute('data-id');
  await short.click();await p.waitForSelector('.arow.timer.exp');await expandedFit(triple);
  await p.waitForSelector('.arow.timer.done.exp');await expandedFit(triple);
  await post('api/timer/'+shortId,{op:'stop'});await geometry(2);
  // Длинный текст и кадр камеры заранее серверу неизвестны. Картинка
  // загружается настоящим событием load, после которого высота пересчитывается.
  await p.route('**/cam/**',route=>route.fulfill({status:200,contentType:'image/png',
   body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64')}));
  await post('api/activity',{id:'leak',severity:'alarm',title:'Протечка в ванной комнате',
   text:'Длинное сообщение о срабатывании датчика протечки: необходимо перекрыть воду и проверить соединение',
   source:'Датчик на полу возле стиральной машины',camera:'front'});
  await p.waitForSelector('#actlist .arow[data-id="leak"].exp .cam');
  await p.waitForFunction(()=>{const c=document.querySelector('#actlist .cam');return c&&c.complete&&c.naturalWidth>0;});
  await expandedFit(compact.area);const camera=await layoutState();
  assert(camera.listBottom<=camera.nextTop+1,'camera notification overlaps the next section: '+JSON.stringify(camera));
  assert(camera.scroll<=camera.client+1,'camera notification adds an internal scrollbar');
  await p.evaluate(()=>saverShow());await p.waitForSelector('#saver .sv-inline [data-clock-time]');
  await p.waitForSelector('#saver .sv-inline .act-rim .rim-fg');
  await p.waitForSelector('#saver .sv-alert.alarm');await p.waitForSelector('#saver .sv-tchip');
  const saver=await p.evaluate(()=>{const ae=document.querySelector('#saver .sv-act'),band=document.querySelector('#saver [data-sv-head]'),
    tile=document.querySelector('#saver [data-kind="clock"]'),fg=document.querySelector('#saver .act-rim .rim-fg'),
    ar=ae.getBoundingClientRect(),br=band.getBoundingClientRect(),tr=tile.getBoundingClientRect();
   return {alarm:!!ae.querySelector('.sv-alert.alarm'),chip:!!ae.querySelector('.sv-tchip'),
    stroke:getComputedStyle(fg).stroke,inside:ar.top>=br.top-1&&ar.bottom<=br.bottom+1,clear:ar.bottom<=tr.top+1};});
  assert(saver.alarm&&saver.chip,'saver header lacks alarm or timer');
  assert.strictEqual(saver.stroke,'rgb(56, 198, 180)','saver timer rim is not visible');
  assert(saver.inside&&saver.clear,'saver activity line overlaps tiles: '+JSON.stringify(saver));
  if(process.env.ACTIVITY_SCREENSHOT)await p.screenshot({path:process.env.ACTIVITY_SCREENSHOT});
  console.log('activity_browser_check: OK (real SVG: scaled heights, expanded/collapsed auto-height, done timer, camera, cache, clock click, visible rim, saver header)');
 } finally {await p.close();child.kill();fs.rmSync(dir,{recursive:true,force:true});}
}

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM || undefined,args:['--no-sandbox']});
 try {
 const p=await browser.newPage({viewport:{width:390,height:844}});
 await p.setContent('<style>'+fs.readFileSync('static/panel.css','utf8')+'</style><div id="host"></div>');
 await p.evaluate(()=>{
  window.NAME='test';window.PAGE_BG={};window.DARK_THEME={};
  window.setInterval=f=>{window.tickActivity=f;};
  let first=true;
  window.fetch=()=>first?(first=false,Promise.resolve({ok:true,json:()=>Promise.resolve({rev:1,now:Date.now()/1000,max:'none',count:0,items:[{id:'t1',kind:'timer',name:'Чай',duration:300,end:Date.now()/1000+300}]})})):new Promise(()=>{});
  window.showActivity=(open,tab=false,height=320)=>{
   document.getElementById('host').innerHTML='<svg viewBox="0 0 390 500"><g data-section="activities" data-folded="'+(open?'0':'1')+'" '+(tab?'data-tab="1"':'')+'><rect width="360" height="24"/></g>'+(open?'<rect data-act-area="1" x="10" y="40" width="360" height="'+height+'"/>':'')+'</svg>';
   document.getElementById('host').dispatchEvent(new Event('panelbound'));
  };
  window.refresh=()=>showActivity(true,false,Math.ceil(window.actPanelHeight()*390/document.getElementById('host').clientWidth));
  showActivity(true);
 });
 await p.addScriptTag({path:'static/js/activity.js'});
 await p.waitForSelector('#actlist .arow');
 const box=()=>p.locator('#actlist .arow').boundingBox();
 const before=await box();assert(before.height<120);
 await p.evaluate(()=>{for(let i=0;i<120;i++)tickActivity();});
 assert.deepStrictEqual(await box(),before);
 for(const tab of [false,true]){
  await p.evaluate(t=>showActivity(false,t),tab);assert(!(await p.locator('#actlist').isVisible()));
  await p.evaluate(t=>showActivity(true,t),tab);assert(await p.locator('#actlist .add').isVisible());
  await p.locator('#actlist .arow').click();assert(await p.locator('#actlist .acts').isVisible());
  await p.evaluate(()=>tickActivity());assert((await box()).height<180);
  await p.locator('#actlist .arow').click();
 }
 // Достаточная высота для одной строки в этом SVG без серверного vw:
 // «+» виден целиком, лишней вертикальной прокрутки нет. Точный перевод
 // CSS→viewBox при четырёх колонках проверяется ниже на настоящем сервере.
 await p.evaluate(()=>showActivity(true,false,130));
 const plusState=await p.evaluate(()=>{
  const l=document.getElementById('actlist'),a=l.querySelector('.aadd');
  return {client:l.clientHeight,scroll:l.scrollHeight,listBottom:l.getBoundingClientRect().bottom,
          plusBottom:a.getBoundingClientRect().bottom,width:l.getBoundingClientRect().width};
 });
 const plusFits=plusState.scroll<=plusState.client+1&&plusState.plusBottom<=plusState.listBottom+1;
 assert(plusFits,'plus is clipped or creates an unnecessary scrollbar: '+JSON.stringify(plusState));
 // Раскрытая строка сама запрашивает большую область; ручная прокрутка
 // больше не является способом показать её кнопки.
 await p.evaluate(()=>showActivity(true,false,74));
 await p.locator('#actlist .arow').click();
 const rowState=await p.evaluate(()=>{
  const l=document.getElementById('actlist'),r=l.querySelector('.arow.exp');
  return {scroll:l.scrollHeight,client:l.clientHeight,top:l.scrollTop,css:window.actPanelHeight(),
          kids:[].map.call(l.children,function(k){return {top:k.offsetTop,height:k.offsetHeight,bottom:k.getBoundingClientRect().bottom};}),
          visible:!!r && l.scrollHeight<=l.clientHeight+1 && r.getBoundingClientRect().bottom<=l.getBoundingClientRect().bottom+1,
          rowBottom:r&&r.getBoundingClientRect().bottom,listBottom:l.getBoundingClientRect().bottom};
 });
 assert(rowState.visible,'expanded row did not resize the list viewport: '+JSON.stringify(rowState));
 // В составной плитке только clock-* перехватывает касание для таймера;
 // weather-* сохраняет обычный обработчик прогноза. Та же кромка рисуется
 // и в inline SVG заставки.
 await p.evaluate(()=>{
  window.picker=0;window.openOv=()=>{window.picker++;};window.closeOv=()=>{};
  const svg='<svg viewBox="0 0 200 100"><g data-main="1"><g class="tile"><rect width="200" height="100" rx="14"/><g data-clock-block="clock-half"><text data-clock-time="1">12:00</text><text data-clock-date="1">дата</text></g><g data-clock-block="weather-half"><text class="weather">погода</text></g></g></g></svg>';
  document.getElementById('host').innerHTML=svg;
  const saver=document.createElement('div');saver.innerHTML='<div class="sv-inline">'+svg+'</div>';document.body.appendChild(saver);
  window.saverEl=saver;window.saverOn=true;tickActivity();
  window.zoneBubbles={weather:0,clock:0};
  window.zoneClicks={weather:0,clock:0};
  document.getElementById('host').addEventListener('pointerup',e=>{
   const z=e.target.closest('[data-clock-block]');if(z)window.zoneBubbles[z.getAttribute('data-clock-block').indexOf('weather')===0?'weather':'clock']++;
  });
  document.getElementById('host').addEventListener('click',e=>{
   const z=e.target.closest('[data-clock-block]');if(z)window.zoneClicks[z.getAttribute('data-clock-block').indexOf('weather')===0?'weather':'clock']++;
  });
  const fire=sel=>{const e=document.querySelector(sel);e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,clientX:5,clientY:5}));e.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,clientX:5,clientY:5}));e.dispatchEvent(new MouseEvent('click',{bubbles:true}));};
  fire('#host .weather');if(window.zoneBubbles.weather!==1||window.zoneClicks.weather!==1)throw new Error('weather zone is intercepted as clock');
  fire('#host [data-clock-block="clock-half"] text');if(window.zoneBubbles.clock!==0||window.zoneClicks.clock!==0)throw new Error('clock pointerup/click reaches forecast handler');
  if(window.picker!==0)throw new Error('running timer should expand instead of opening picker');
 });
 assert.strictEqual(await p.locator('#host .act-rim').count(),1);
 assert.strictEqual(await p.locator('.sv-inline .act-rim').count(),1);
 assert((await p.locator('.sv-inline [data-clock-date]').textContent()).includes('Чай'));
 await realPanel(browser);
 console.log('activity_browser_check: OK (ticks, accordion/tabs, expand+auto-height, plus, clock/weather, saver clocks)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
