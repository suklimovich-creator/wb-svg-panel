// Run against tools/visual/serve.py with the default mock, on an isolated port.
const {chromium}=require('playwright');
const assert=require('assert');
(async()=>{
  const base=process.argv[2]||'http://127.0.0.1:8858';
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    const page=await browser.newPage({hasTouch:true});
    await page.addInitScript(()=>Object.defineProperty(window,'PointerEvent',{value:undefined}));
    await page.goto(base+'/misc.html?renderer=v2');
    await page.waitForSelector('#host [data-pad="roller"]');
    for(const kind of ['roller','curtain']){
      const count=(await (await fetch(base+'/_log')).json()).length;
      await page.evaluate(kind=>{
        DRAG_MODE='1'; LIVE_MODE='0'; tdMarks();
        const el=host.querySelector('[data-pad="'+kind+'"]');
        el.setAttribute('data-pos','1');
        el.removeAttribute('data-position-inverted');
        const r=tdRect(el),x=r.left+r.width*.8,y=r.top+r.height*.4;
        for(const sign of [1,-1]){
          for(const name of ['touchstart','touchmove','touchend']){
            const d=name==='touchstart'?0:sign*32;
            const pt={identifier:1,clientX:x-(kind==='curtain'?d:0),clientY:y+(kind==='roller'?d:0)};
            const ev=new Event(name,{bubbles:true,cancelable:true});
            ev.changedTouches=[pt]; ev.touches=name==='touchend'?[]:[pt];
            el.dispatchEvent(ev);
          }
        }
      },kind);
      await page.waitForTimeout(330);
      const log=(await (await fetch(base+'/_log')).json()).slice(count);
      console.log(kind,log);
      assert(log.length===2 && +log[0][1]<100 && +log[1][1]===100);
    }
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
