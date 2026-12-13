(function(){
  'use strict';
  var back = new URL(location.href), name = document.body.getAttribute('data-name');
  var params = new URL(location.href).searchParams;
  var theme = params.get('v2theme') || params.get('theme') || document.body.getAttribute('data-theme');
  var cols = params.get('v2cols') || params.get('cols');
  var palette = JSON.parse(document.body.getAttribute('data-themes'));
  var colors = palette.filter(function(t){return t.name === theme;})[0];
  var dark = !colors || colors.dark;
  var accent = colors ? colors.acc : '#ffc66a', ink = dark ? '#f1f5fb' : '#212631';
  var muted = dark ? '#bbc6d6' : '#515765', track = dark ? '#47566b' : '#d4dae1';
  if (colors) document.body.style.backgroundColor = colors.bg;
  document.body.style.color = ink;
  var kinds = ['switch','value','dimmer','light','thermostat','scene','scenes','curtain','roller'];
  back.searchParams.delete('renderer');
  back.searchParams.delete('v2theme');
  back.searchParams.delete('v2cols');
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
    var cover = t.type === 'roller' || t.type === 'curtain';
    if (t.type === 'switch') {
      title = 'Свет';
      label = on === null ? '—' : (on ? 'Вкл' : 'Выкл');
    } else if (t.type === 'value') {
      title = 'Датчик';
      label = state.value.value === null ? '—' : String(state.value.value).replace('.',',') + (t.unit ? ' '+t.unit : '');
    } else if (t.type === 'dimmer' || t.type === 'light') {
      title = 'Яркость';
      var level = state.brightness.value;
      label = level === null ? '—' : Math.round(level)+' %';
      if (on === false && w > 160) label += ' · выкл';
    } else if (cover) {
      title = t.type === 'roller' ? 'Римская штора' : 'Штора';
      var position = state.position.value;
      label = position === null ? '—' : Math.round(position)+' %';
    } else if (t.type === 'thermostat') {
      title = 'Термостат';
      var current = state.current.value, target = state.target.value;
      label = current === null ? '—' : String(current).replace('.',',')+' °C';
      if (target !== null) label += ' → '+String(target).replace('.',',')+' °C';
    } else {
      title = t.type === 'scene' ? 'Сцена' : 'Сцены';
      label = title;
    }
    g.setAttribute('data-reading',label);
    node(g,'title',{},(t.title || title)+' · '+label);
    node(g,'rect',{width:w,height:h,rx:Math.min(20,h/4),fill:dark?'#242e3e':'#ffffff',stroke:on?accent:'none','stroke-width':2});
    var pad = w < 60 ? 4 : w < 100 ? 8 : 15, top = h < 60 ? 13 : compact ? 21 : 30;
    function caption(text,y,size,color){
      var el = node(g,'text',{x:pad,y:y,fill:color,'font-size':size,'font-weight':550},text);
      if (text.length * size * 0.63 > w-2*pad) {
        el.setAttribute('textLength',w-2*pad);
        el.setAttribute('lengthAdjust','spacingAndGlyphs');
      }
    }
    caption(t.title || title,top,h<60?10:w<100?12:16,muted);
    caption(label,h<60?29:compact?51:h-29,h<60?12:compact?21:32,ink);
    if ((t.type === 'scene' || t.type === 'scenes') && h >= 150) {
      [0,1,2].forEach(function(i){
        node(g,'rect',{x:pad,y:54+i*18,width:(w-2*pad)*[0.8,0.55,0.68][i],height:8,rx:4,fill:i===0?accent:track});
      });
    }
    if (cover && position !== null && h >= 84) {
      var open = Math.min(1,Math.max(0,position/100));
      var y = compact ? 61 : 42, height = compact ? 12 : h-118, width = w-2*pad;
      node(g,'rect',{x:pad,y:y,width:width,height:height,rx:4,fill:track});
      if (t.type === 'roller') {
        node(g,'rect',{x:pad,y:y,width:width,height:height*(1-open),rx:3,fill:accent});
      } else {
        var side = width*(1-open)/2;
        [pad,w-pad-side].forEach(function(x){
          node(g,'rect',{x:x,y:y,width:side,height:height,rx:3,fill:accent});
        });
      }
    }
    if (t.type === 'light' && !compact && state.color_temperature.value !== null) {
      caption(Math.round(state.color_temperature.value)+' K',61,16,muted);
    }
    if (t.type === 'switch' && h >= 150 && w >= 74) {
      node(g,'rect',{x:pad,y:54,width:56,height:30,rx:15,fill:on?accent:track});
      if (on !== null) node(g,'circle',{cx:pad+(on?41:15),cy:69,r:11,fill:on?'#252527':ink});
    }
    if (level !== undefined && h >= 84) {
      node(g,'rect',{x:pad,y:h-16,width:w-2*pad,height:6,rx:3,fill:track});
      if (level !== null) node(g,'rect',{x:pad,y:h-16,width:(w-2*pad)*level/100,height:6,rx:3,fill:accent});
    }
  }
  // Для остальных типов берём обычную плитку как изолированное изображение.
  // Не вставляем полученную разметку и обработчики в DOM панели.
  var pending = [], active = 0, cycle = 0;
  function pump(){
    while (active < 3 && pending.length) pending.shift()();
  }
  function preview(svg,t){
    var w = t.w*94-10, h = t.h*94-10;
    var g = node(svg,'g',{'data-kind':t.type,'data-preview':t.index,
      transform:'translate('+(t.x*94+5)+' '+(t.y*94+5)+')'});
    var label = t.title || t.type;
    node(g,'title',{},label);
    node(g,'rect',{width:w,height:h,rx:14,fill:dark?'#242e3e':'#ffffff'});
    var msg = node(g,'text',{x:w/2,y:h/2,'text-anchor':'middle',fill:muted,'font-size':14},'…');
    var scale = Math.max(2,240/w,200/h);
    var url = 'tile/'+encodeURIComponent(name)+'/'+t.index+'.svg?view=v2&w='+Math.round(w*scale)+
      '&h='+Math.round(h*scale)+'&theme='+encodeURIComponent(theme || '');
    var old = document.querySelector('#grid [data-preview="'+t.index+'"] image[data-ready]');
    if (old && old.getAttribute('data-src') === url && old.parentNode.getAttribute('data-kind') === t.type) {
      g.appendChild(old);
    }
    pending.push(function(){
      active++;
      var image = node(g,'image',{width:w,height:h,'data-src':url});
      var timer = setTimeout(function(){finish(false);},10000);
      function finish(ok){
        if (!timer) return;
        clearTimeout(timer);
        timer = null;
        image.onload = image.onerror = null;
        if (ok) {
          image.setAttribute('data-ready','1');
          if (old && old.parentNode === g) g.removeChild(old);
        } else {
          g.removeChild(image);
          if (old && old.parentNode === g) g.removeChild(old);
          msg.textContent = label.slice(0,Math.max(1,Math.floor(w/10)));
          node(g,'text',{x:w/2,y:h/2+15,'text-anchor':'middle',fill:muted,'font-size':11},'Нет данных');
          g.setAttribute('data-error','1');
        }
        active--;
        pump();
      }
      image.onload = function(){finish(true);};
      image.onerror = function(){finish(false);};
      image.setAttributeNS('http://www.w3.org/1999/xlink','href',url+'&t='+cycle);
    });
  }
  function draw(data){
    if (data.version !== 2 || data.panel !== name || !data.columns) throw Error('version');
    var fragment = document.createDocumentFragment(), count = 0;
    var previews = 0;
    cycle = Date.now();
    document.querySelector('h1').textContent = data.title || name;
    data.sections.forEach(function(s,index){
      if (s.title || data.sections.length > 1) {
        var heading = document.createElement('h2');
        heading.textContent = s.title || 'Раздел '+(index+1);
        fragment.appendChild(heading);
      }
      s.blocks.forEach(function(b){
        if (!b.tiles.length) return;
        var svg = node(fragment,'svg',{viewBox:'0 0 '+(data.columns*94)+' '+(b.rows*94)});
        b.tiles.forEach(function(t){
          if (t.supported && kinds.indexOf(t.type)>=0) tile(svg,t);
          else {
            if (typeof t.index !== 'number') throw Error('version');
            preview(svg,t);
            previews++;
          }
          count++;
        });
      });
    });
    if (!count) throw Error('empty');
    var grid = document.getElementById('grid');
    grid.textContent = '';
    grid.appendChild(fragment);
    pump();
    document.getElementById('status').textContent = (previews ? 'Плиток SVG · '+previews+' · ' : '')+'Обновлено в '+new Date().toLocaleTimeString('ru-RU');
  }
  function refresh(){
    if (active || pending.length) { setTimeout(refresh,500); return; }
    var req = new XMLHttpRequest();
    req.open('GET','api/v2/panels/'+encodeURIComponent(name)+(/^[2-9]$/.test(cols)?'?cols='+cols:''));
    req.timeout = 8000;
    req.ontimeout = function(){ fallback('timeout'); };
    req.onerror = function(){ fallback('api'); };
    req.onload = function(){
      try {
        if (req.status !== 200) throw Error('api');
        draw(JSON.parse(req.responseText));
      } catch (e) { fallback(['type','empty','version','api'].indexOf(e.message)>=0 ? e.message : 'render'); return; }
      setTimeout(refresh, Number(document.body.getAttribute('data-interval')));
    };
    req.send();
  }
  refresh();
}());
