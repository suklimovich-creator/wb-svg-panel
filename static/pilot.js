(function(){
  'use strict';
  var back = new URL(location.href), name = document.body.getAttribute('data-name');
  back.searchParams.delete('renderer');
  document.getElementById('return').href = back.href;
  function fallback(reason){
    back.searchParams.set('fallback', reason);
    location.replace(back.href);
  }
  function node(parent, tag, attrs, text){
    var el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.keys(attrs).forEach(function(k){ el.setAttribute(k, attrs[k]); });
    if (text !== undefined) el.textContent = text;
    parent.appendChild(el);
    return el;
  }
  function tile(svg, t){
    var w = t.w * 94 - 10, h = t.h * 94 - 10, compact = h < 100;
    var g = node(svg,'g',{'data-kind':t.type, transform:'translate('+(t.x*94+5)+' '+(t.y*94+5)+')'});
    var state = t.state, label, title, on = state.power && state.power.value;
    var accent = '#ffc66a', ink = '#f1f5fb', muted = '#aebed3';
    if (t.type === 'switch') {
      title = 'Свет';
      label = on === null ? '—' : (on ? 'Вкл' : 'Выкл');
    } else if (t.type === 'value') {
      title = 'Датчик';
      label = state.value.value === null ? '—' : String(state.value.value).replace('.',',') + (t.unit ? ' '+t.unit : '');
    } else if (t.type === 'dimmer') {
      title = 'Яркость';
      var level = state.brightness.value;
      label = level === null ? '—' : Math.round(level)+' %';
      if (on === false && w > 160) label += ' · выкл';
    } else throw Error('unsupported');
    g.setAttribute('data-reading',label);
    node(g,'title',{},(t.title || title)+' · '+label);
    node(g,'rect',{width:w,height:h,rx:Math.min(20,h/4),fill:on?'#373332':'#242e3e'});
    var pad = w < 100 ? 8 : 15, top = compact ? 21 : 30;
    function caption(text,y,size,color){
      var el = node(g,'text',{x:pad,y:y,fill:color,'font-size':size,'font-weight':550},text);
      if (text.length * size * 0.63 > w-2*pad) {
        el.setAttribute('textLength',w-2*pad);
        el.setAttribute('lengthAdjust','spacingAndGlyphs');
      }
    }
    caption(t.title || title,top,w<100?12:16,muted);
    caption(label,compact?51:h-29,compact?21:32,on?accent:ink);
    if (t.type === 'switch' && !compact) {
      node(g,'rect',{x:pad,y:54,width:56,height:30,rx:15,fill:on?accent:'#47566b'});
      if (on !== null) node(g,'circle',{cx:pad+(on?41:15),cy:69,r:11,fill:on?'#252527':ink});
    }
    if (t.type === 'dimmer') {
      node(g,'rect',{x:pad,y:h-16,width:w-2*pad,height:6,rx:3,fill:'#47566b'});
      if (level !== null) node(g,'rect',{x:pad,y:h-16,width:(w-2*pad)*level/100,height:6,rx:3,fill:accent});
    }
  }
  function draw(data){
    if (data.version !== 2 || data.panel !== name || !data.columns) throw Error('version');
    var fragment = document.createDocumentFragment(), count = 0;
    data.sections.forEach(function(s){
      s.blocks.forEach(function(b){
        if (!b.tiles.length) return;
        var svg = node(fragment,'svg',{viewBox:'0 0 '+(data.columns*94)+' '+(b.rows*94)});
        b.tiles.forEach(function(t){ tile(svg,t); count++; });
      });
    });
    if (!count) throw Error('empty');
    var grid = document.getElementById('grid');
    grid.textContent = '';
    grid.appendChild(fragment);
    document.getElementById('status').textContent = 'Обновлено в '+new Date().toLocaleTimeString();
  }
  function refresh(){
    var req = new XMLHttpRequest();
    req.open('GET','api/v2/panels/'+encodeURIComponent(name));
    req.timeout = 8000;
    req.onerror = req.ontimeout = function(){ fallback('api'); };
    req.onload = function(){
      try {
        if (req.status !== 200) throw Error('api');
        draw(JSON.parse(req.responseText));
      } catch (e) { fallback(e.message === 'unsupported' ? 'type' : 'api'); return; }
      setTimeout(refresh, Number(document.body.getAttribute('data-interval')));
    };
    req.send();
  }
  refresh();
}());
