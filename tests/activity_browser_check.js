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
  window.showActivity=(open,tab=false)=>{
   document.getElementById('host').innerHTML='<svg viewBox="0 0 390 500"><g data-section="activities" data-folded="'+(open?'0':'1')+'" '+(tab?'data-tab="1"':'')+'><rect width="360" height="24"/></g>'+(open?'<rect data-act-area="1" x="10" y="40" width="360" height="320"/>':'')+'</svg>';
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
 console.log('activity_browser_check: OK (120 ticks, accordion/tabs, expand, plus)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
