/* V2. Общий шаблон SVG задаёт геометрию, градиенты и шрифты. На клиенте
   сцена сохраняется между кадрами, включая привязки жестов и пультов.
   Тип задаёт реестр сервера через data-art. Вложенные кнопки и зоны
   не являются самостоятельными плитками. */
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
  if (src.nodeType !== 1) return document.importNode(src,true);
  var dst = document.createElementNS(src.namespaceURI,src.nodeName);
  v2Attrs(dst,src);
  for (var c=src.firstChild; c; c=c.nextSibling) dst.appendChild(v2Create(c));
  return dst;
}
function v2Panel(root){
  var group = mainOf(root), svg = document.importNode(root,false);
  for (var c=root.firstChild; c; c=c.nextSibling) {
    if (c !== group) svg.appendChild(document.importNode(c,true));
    else {
      var main = svg.appendChild(document.importNode(c,false));
      for (var n=c.firstChild; n; n=n.nextSibling)
        main.appendChild(v2Kind(n) ? v2Create(n) : document.importNode(n,true));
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
  v2Paint(dst,src);
  return true;
}
