// Геометрия после тиков и принадлежность списка активной секции.
const {chromium}=require('playwright'), fs=require('fs'), assert=require('assert');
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
  };showActivity(true);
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
 // Высота 130 из prepare() для пустого списка/одной строки: «+» виден
 // целиком, лишней вертикальной прокрутки нет.
 await p.evaluate(()=>showActivity(true,false,130));
 const plusFits=await p.evaluate(()=>{
  const l=document.getElementById('actlist'),a=l.querySelector('.aadd');
  return l.scrollHeight<=l.clientHeight+1 && a.getBoundingClientRect().bottom<=l.getBoundingClientRect().bottom+1;
 });
 assert(plusFits,'plus is clipped or creates an unnecessary scrollbar');
 // Раскрытая строка в короткой области должна быть видна вместе с кромкой.
 await p.evaluate(()=>showActivity(true,false,74));
 await p.locator('#actlist .arow').click();
 const rowState=await p.evaluate(()=>{
  const l=document.getElementById('actlist'),r=l.querySelector('.arow.exp');
  return {scroll:l.scrollHeight,client:l.clientHeight,top:l.scrollTop,
          visible:!!r && l.scrollHeight>l.clientHeight && r.getBoundingClientRect().bottom<=l.getBoundingClientRect().bottom+1,
          rowBottom:r&&r.getBoundingClientRect().bottom,listBottom:l.getBoundingClientRect().bottom};
 });
 assert(rowState.visible,'expanded row is clipped by the list viewport: '+JSON.stringify(rowState));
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
  document.getElementById('host').addEventListener('pointerup',e=>{
   const z=e.target.closest('[data-clock-block]');if(z)window.zoneBubbles[z.getAttribute('data-clock-block').indexOf('weather')===0?'weather':'clock']++;
  });
  const fire=sel=>{const e=document.querySelector(sel);e.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,clientX:5,clientY:5}));e.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,clientX:5,clientY:5}));};
  fire('#host .weather');if(window.zoneBubbles.weather!==1)throw new Error('weather zone is intercepted as clock');
  fire('#host [data-clock-block="clock-half"] text');if(window.zoneBubbles.clock!==0)throw new Error('clock zone is not intercepted');
  if(window.picker!==0)throw new Error('running timer should expand instead of opening picker');
 });
 assert.strictEqual(await p.locator('#host .act-rim').count(),1);
 assert.strictEqual(await p.locator('.sv-inline .act-rim').count(),1);
 assert((await p.locator('.sv-inline [data-clock-date]').textContent()).includes('Чай'));
 console.log('activity_browser_check: OK (ticks, accordion/tabs, expand+scroll, plus, clock/weather, saver clocks)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
