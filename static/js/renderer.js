/* V2. Общий шаблон SVG задаёт геометрию, градиенты и шрифты. На клиенте
   сцена сохраняется между кадрами, включая привязки жестов и пультов.
   Остальные типы проходят через обычную замену целой группы. */
var V2_TYPES = ['switch','value','dimmer','light','thermostat','scene','scenes','curtain','roller'];
function v2Kind(el){
  return el && el.nodeType === 1 && V2_TYPES.indexOf(el.getAttribute('data-art')) >= 0;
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
function v2SameControl(a,b){
  if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName || a.namespaceURI !== b.namespaceURI) return false;
  if (a.nodeType !== 1) return true;
  var keys=['data-art','data-kind','data-i','data-topic','data-pad','data-expand','data-zone','data-href','data-chart'];
  for (var i=0;i<keys.length;i++) if (a.getAttribute(keys[i]) !== b.getAttribute(keys[i])) return false;
  return true;
}
function v2Paint(dst,src){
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
