/* V2. Общий шаблон SVG задаёт геометрию, градиенты и шрифты. На клиенте
   сцена сохраняется между кадрами, включая привязки жестов и пультов.
   Тип задаёт реестр сервера через data-art. Вложенные кнопки и зоны
   не являются самостоятельными плитками. */
// Major 2 is additive. Unknown or absent metadata keeps the SVG adapter.
function v2Contract(c){
  if (!arguments.length) c = typeof CONTROLS !== 'undefined' && CONTROLS.contract;
  return c && c.schema === 'wb.panel' && /^2[.][0-9]+$/.test(c.version) &&
    c.unit === 0.5 && c.renderer === 'svg' ? c : null;
}
function v2Text(key, fallback){
  // Живой словарь страницы (LANG, 1.122.0) важнее словаря из контракта:
  // там оба языка, и переключение не требует перезагрузки.
  var d = typeof v2LangDict === 'function' ? v2LangDict() : null;
  if (d && typeof d[key] === 'string') return d[key];
  var c = v2Contract(), words = c && c.messages;
  return words && typeof words[key] === 'string' ? words[key] : fallback;
}
var v2Adapters = Object.create(null);
function v2Register(kind, adapter){
  if (!kind || v2Adapters[kind] || !adapter || typeof adapter.create !== 'function' ||
      typeof adapter.update !== 'function') throw Error('Invalid V2 renderer');
  v2Adapters[kind] = adapter;
}
function v2Adapter(node){
  var adapter = v2Kind(node) && v2Adapters[node.getAttribute('data-art')];
  if (adapter && adapter.input === 'json') {
    // JSON-плитка в SVG-кадре (V2-10): данные лежат в data-v2json.
    // Нет данных или нет адаптера домена - обычный серверный SVG.
    if (node.getAttribute('data-v2json') && typeof v2JsonDom !== 'undefined') return v2JsonDom;
    return v2Svg;
  }
  return adapter && adapter.input !== 'json' ? adapter : v2Svg;
}
// Только явно зарегистрированные типы. null оставляет плитку на SVG.
function v2JsonTile(snapshot, tile, previous){
  var c = snapshot && snapshot.version === 2 && v2Contract(snapshot.contract);
  var adapter = tile && v2Adapters[tile.type];
  if (!c || !adapter || adapter.input !== 'json' || !tile.supported ||
      typeof tile.slot !== 'string' || !tile.state || !tile.actions) return null;
  var binding = [snapshot.panel, snapshot.revision, tile.slot, tile.type, tile.id].join('|');
  if (previous && previous._v2Binding === binding && adapter.update(previous,tile,c)) return previous;
  var node = adapter.create(tile,c);
  if (node) node._v2Binding = binding;
  return node || null;
}
var v2Svg = {
  create:function(src){ return document.importNode(src,true); },
  update:function(dst,src){ v2Paint(dst,src); return true; }
};
function v2Supported(){
  try {
    var probe = document.createElementNS('http://www.w3.org/2000/svg','g');
    probe.setAttributeNS(null,'data-ok','1');
    return !!(window.DOMParser && window.XMLSerializer && document.importNode &&
      probe.hasAttributeNS(null,'data-ok') && probe.removeAttributeNS);
  } catch (e) { return false; }
}
if (typeof CONTROLS !== 'undefined' && CONTROLS.renderer === 'v2' && !v2Supported()) {
  CONTROLS.renderer = 'v1';
  var v2Warning = document.createElement('div');
  v2Warning.textContent = 'Открыта V1. В этом браузере нет нужных функций SVG для V2.';
  v2Warning.style.cssText = 'position:fixed;bottom:10%;left:5%;right:5%;z-index:9999;background:#242e3e;color:white;padding:12px';
  document.body.appendChild(v2Warning);
  setTimeout(function(){ if (v2Warning.parentNode) v2Warning.parentNode.removeChild(v2Warning); },6500);
}
function v2Kind(el){
  return !!(el && el.nodeType === 1 && el.localName === 'g' && el.getAttribute('data-art'));
}
function v2Attrs(dst, src){
  var i, a;
  for (i = dst.attributes.length-1; i >= 0; i--) {
    a = dst.attributes[i];
    if (!src.hasAttributeNS(a.namespaceURI,a.localName)) dst.removeAttributeNS(a.namespaceURI,a.localName);
  }
  for (i = 0; i < src.attributes.length; i++) {
    a = src.attributes[i];
    if (dst.getAttributeNS(a.namespaceURI,a.localName) !== a.value)
      dst.setAttributeNS(a.namespaceURI,a.name,a.value);
  }
}
function v2Create(src){
  // Перенос всего поддерева за один вызов, без JS-цикла по атрибутам SVG.
  return v2Adapter(src).create(src);
}
function v2Panel(root, ctx){
  var group = root.querySelector('[data-main="1"]'), svg = document.importNode(root,false);
  for (var c=root.firstChild; c; c=c.nextSibling) {
    if (c !== group) svg.appendChild(document.importNode(c,true));
    else {
      var main = svg.appendChild(document.importNode(c,false));
      for (var n=c.firstChild; n; n=n.nextSibling)
        main.appendChild(v2Kind(n) ? v2Create(n) : document.importNode(n,true));
    }
  }
  if (ctx && ctx.interactive === false) {
    var nodes = svg.querySelectorAll('*');
    for (var i=0; i<nodes.length; i++) {
      var attrs = nodes[i].attributes;
      for (var j=attrs.length-1; j>=0; j--) {
        if (/^data-/.test(attrs[j].name)) nodes[i].removeAttribute(attrs[j].name);
      }
    }
  }
  return svg;
}
/* При смене топика или типа зоны нужна новая привязка. Не переносим
   обработчики со старого устройства на новое. */
var V2_ZONES = ['data-kind','data-topic','data-pad','data-expand','data-zone','data-href','data-chart'];
var V2_BINDINGS = V2_ZONES.concat(['data-art','data-i','data-list','data-tv-base','data-reset',
  'data-ac-target','data-ac-mode','data-ac-fan','data-bright','data-temp','data-stop','data-mode-topic']);
function v2SameControl(a,b){
  if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName || a.namespaceURI !== b.namespaceURI) return false;
  if (a.nodeType !== 1) return true;
  var keys = a.hasAttribute('data-art') ? V2_BINDINGS : V2_ZONES;
  if (a.hasAttribute('data-art') !== b.hasAttribute('data-art')) return false;
  for (var i=0;i<keys.length;i++) if (a.getAttribute(keys[i]) !== b.getAttribute(keys[i])) return false;
  return true;
}
function v2Paint(dst,src){
  // У графиков и прогноза большие группы линий, у часов меняется лишь текст.
  if (dst.isEqualNode && dst.isEqualNode(src)) return;
  if (src.nodeType !== 1) {
    if (dst.nodeValue !== src.nodeValue) dst.nodeValue=src.nodeValue;
    return;
  }
  v2Attrs(dst,src);
  var old=dst.firstChild;
  for (var c=src.firstChild; c; c=c.nextSibling) {
    var next=old && old.nextSibling;
    if (old && v2SameControl(old,c)) v2Paint(old,c);
    else {
      var child=v2Create(c);
      if (old) dst.replaceChild(child,old); else dst.appendChild(child);
      if (child.nodeType === 1) bind(child,true);
    }
    old=next;
  }
  while (old) { var following=old.nextSibling; dst.removeChild(old); old=following; }
}
function v2Update(dst,src){
  if (!v2Kind(src) || !v2SameControl(dst,src)) return false;
  return v2Adapter(src).update(dst,src);
}

/* Сетка в полуячейках. Сначала закреплённые плитки, затем свободные.
   Раскладка выполняется один раз на ширину, в исходном порядке плиток. */
function v2Layout(block, cols){
  var demoted = [], placed, rows, used, i, t, w, x, y, floor, flow, k, gap, changed;
  function free(x,y,w,h){
    if (x + w > cols) return false;
    var mask = ((1 << w)-1) << x;
    for (var j=y;j<y+h;j++) if (used[j] & mask) return false;
    return true;
  }
  function take(i,x,y,w,h){
    placed[i] = y*32+x;
    var mask = ((1 << w)-1) << x;
    for (var j=y;j<y+h;j++) used[j] = used[j] | mask;
    rows = Math.max(rows,y+h);
  }
  for (var pass=0;pass<=block.length;pass++) {
    used=[];placed=[];flow=[];rows=0;floor=0;
    for (i=0;i<block.length;i++) {
      t=block[i];w=Math.min(t[0],cols);y=t[2];x=t[3];
      if (demoted[i] || y<0 || y>=2048 || !free(x,y,w,t[1])) flow.push(i);
      else take(i,x,y,w,t[1]);
    }
    for (k=0;k<flow.length;k++) {
      i=flow[k];t=block[i];w=Math.min(t[0],cols);
      if (t[4]) floor=rows;
      search: for (y=floor;y<=rows;y++) {
        for (x=0;x<=cols-w;x++) if (free(x,y,w,t[1])) {
          take(i,x,y,w,t[1]);break search;
        }
      }
    }
    for (gap=0;gap<rows && used[gap];gap++) {}
    if (gap===rows) break;
    changed=false;
    for (i=0;i<block.length;i++) {
      if (!demoted[i] && block[i][2]>=0 && (placed[i]>>5)>gap) {
        demoted[i]=true;changed=true;
      }
    }
    if (!changed) break;
  }
  return placed;
}
var v2Grids = {};
function v2Grid(){
  var c=v2Contract(), plan=c ? c.grid : CONTROLS.grid;
  if (CONTROLS.renderer!=='v2' || !plan || !window.btoa) return null;
  var cols=COLS ? Math.min(12,Math.max(1,+COLS))*2 : plan.cols;
  if (!(cols>0 && cols<=24)) return null;
  if (!v2Grids[cols] || v2Grids[cols].id !== plan.id) {
    var bytes='';
    plan.blocks.forEach(function(block){
      v2Layout(block,cols).forEach(function(n){
        bytes+=String.fromCharCode(n>>8,n&255);
      });
    });
    v2Grids[cols]={id:plan.id,body:plan.id+'.'+btoa(bytes),ref:''};
  }
  return v2Grids[cols];
}
