// Run with tools/visual/serve.py --history and the default showcase.
const {chromium}=require('playwright');
const assert=require('assert');
(async()=>{
  const base=process.argv[2]||'http://127.0.0.1:8846';
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
  try {
    const page=await browser.newPage();
    await page.goto(base+'/'+(process.argv[3] || 'misc')+'.html?renderer=v2');
    await page.waitForSelector('#host [data-art]');
    const report=await page.evaluate(async paths=>{
      LANG_CHOICE='ru'; LANG=v2Lang();
      const seen={},bad=[];
      for(const path of paths){
        const res=await fetch(path+'.svg?json=1&theme=autumn');
        if(!res.ok) throw Error(path+' '+res.status);
        const doc=new DOMParser().parseFromString(await res.text(),'image/svg+xml');
        for(const src of doc.querySelectorAll('[data-v2json]')){
          const p=jsonParse(src.getAttribute('data-v2json'));
          if(!p.data_rev)continue;
          seen[p.type]=(seen[p.type]||0)+1;
          try {
            const dest=v2Create(src);
            if(dest.getAttribute('data-v2mode')!=='json'){
              const code=controlMarkup(p);if(code.includes('NaN'))throw Error(code.match(/.{0,30}NaN.{0,30}/)[0]);
              throw Error('fallback');
            }
            if (p.type==='chart' && p.model.series[0].geom){
              const pathNode=dest.querySelector('path');
              const changed=src.cloneNode(true);
              p.model.series[0].value='919.5';
              changed.setAttribute('data-v2json',JSON.stringify(p));
              if (!v2Update(dest,changed) || !dest.textContent.includes('919.5') ||
                  !pathNode || pathNode!==dest.querySelector('path') || !v2Update(dest,src))
                throw Error('chart reading');
            }
            if (path==='data' && p.type==='clock'){
              LANG_CHOICE='en'; LANG=v2Lang();
              const en=localizedModel(p);
              if (!en.model.clock_date.includes('Oct') || !p.model.clock_date.includes('окт')) throw Error('date');
              LANG_CHOICE='ru'; LANG=v2Lang();
            }
            const signature=g=>Array.from(g.querySelectorAll('*')).map(t=>[t.localName,t.localName==='text'?t.textContent.trim().replace(/\s+/g,' '):'',t.getAttribute('data-topic'),t.getAttribute('data-on')].join(':'));
            const a=signature(src),b=signature(dest);
            const i=a.findIndex((v,j)=>v!==b[j]);
            if(i!==-1||a.length!==b.length)bad.push([path,p.type,a.length,b.length,a[i],b[i]]);
          }catch(e){bad.push([path,p.type,e.message]);}
        }
      }
      return {seen,bad};
    }, process.argv.slice(3).length?process.argv.slice(3):['misc','scn','gal','obj','day','tint']);
    console.log(JSON.stringify(report).slice(0,1200));
    assert(!report.bad.length && Object.keys(report.seen).length);
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
