/* wb-svg-panel: простые плитки из JSON (V2-10, первая часть, 1.122.0).
   Сервер рисует панель как раньше, но группам простых плиток добавляет
   data-v2json - те же данные, что получает SVG-шаблон. Адаптеры ниже
   строят плитку из этого JSON на клиенте: та же геометрия, те же классы,
   градиенты и заготовки документа. Дочерний серверный SVG остаётся
   запасным вариантом: нет адаптера, данных или он отказал - плитка
   выглядит как прежде. Обновления точечные: узел группы и обработчики
   живут, меняются только тексты, классы и атрибуты состояния.
   Подключается после renderer.js, до update.js. ES5, без модулей. */
var v2JsonStats = {create: 0, update: 0, rebuild: 0, fallback: 0, reasons: {}, ms: 0};
function jsonPerf(){ return (typeof PERF !== 'undefined' && PERF) ? Date.now() : 0; }
function jsonTime(t0){ if (t0) v2JsonStats.ms += Date.now() - t0; }
function jsonFallback(why){
  v2JsonStats.fallback++;
  v2JsonStats.reasons[why] = (v2JsonStats.reasons[why] || 0) + 1;
}
function jsonParse(raw){
  if (!raw) return null;
  try {
    var p = JSON.parse(raw);
    return p && p.v === 1 && typeof p.type === 'string' && p.w > 0 && p.h > 0 ? p : null;
  } catch(e) { return null; }
}

/* ---------- мелкие строители SVG ---------- */
var JNS = 'http://www.w3.org/2000/svg';
function jEl(name, attrs, parent){
  var n = document.createElementNS(JNS, name);
  if (attrs) for (var k in attrs) if (attrs[k] !== null && attrs[k] !== undefined)
    n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}
function jText(parent, x, y, cls, text, extra){
  var attrs = {x: x, y: y, 'class': cls};
  if (extra) for (var k in extra) attrs[k] = extra[k];
  var n = jEl('text', attrs, parent);
  n.textContent = text === null || text === undefined ? '' : String(text);
  return n;
}
var jsonUidCache = '';
function jsonUid(node){
  if (jsonUidCache) return jsonUidCache;
  var doc = node && node.ownerDocument ? node.ownerDocument : document;
  var clips = doc.querySelectorAll('clipPath[id]');
  for (var i = 0; i < clips.length; i++) {
    var id = clips[i].getAttribute('id') || '', at = id.indexOf('clip');
    if (at > 0) { jsonUidCache = id.slice(0, at); return jsonUidCache; }
  }
  return 'p-';
}
function jGrad(uid, name){ return 'url(#' + uid + name + ')'; }
function jUse(parent, uid, kind, name, x, y, w, h){
  var n = jEl('use', {x: x, y: y, width: w, height: h}, parent);
  var ref = '#' + uid + kind + name;
  n.setAttribute('href', ref);
  n.setAttributeNS('http://www.w3.org/1999/xlink', 'xlink:href', ref);
  return n;
}
function jNum(v){ return Math.round(v * 10) / 10; }

/* Отсвет и неоморфизм - по форме темы, которую сервер положил в JSON. */
function jSheen(p, uid, parent, on){
  if (!p.form || !p.form.sheen) return null;
  return jEl('rect', {x: 1.5, y: 1.5, width: p.w - 3, height: p.h - 3,
                      rx: Math.max((p.rx || 0) - 0.5, 0),
                      fill: jGrad(uid, on ? 'sheen-on' : 'sheen'), 'class': 'sheen'}, parent);
}
function jPlate(p, uid, parent, refs){
  var neu = p.form && p.form.depth === 'neumo';
  refs.plate = jEl('rect', {x: 1, y: 1, width: p.w - 2, height: p.h - 2,
                            rx: p.rx, 'class': 'plate' + (p.on ? ' on' : '')}, parent);
  if (neu && p.on) {
    refs.neuIn = jEl('rect', {x: 1, y: 1, width: p.w - 2, height: p.h - 2, rx: p.rx,
                              fill: jGrad(uid, 'neu-in'), 'class': 'neu-in'}, parent);
  }
  if (neu) {
    refs.neuEdge = jEl('rect', {x: 1.6, y: 1.6, width: p.w - 3.2, height: p.h - 3.2,
                                rx: Math.max((p.rx || 0) - 0.6, 0), fill: 'none',
                                stroke: jGrad(uid, p.on ? 'neu-edge-in' : 'neu-edge'),
                                'stroke-width': 1.2}, parent);
  }
  refs.sheen = jSheen(p, uid, parent, p.on);
}
function jPlateUpdate(p, uid, refs){
  if (refs.plate) refs.plate.setAttribute('class', 'plate' + (p.on ? ' on' : ''));
  if (refs.sheen) refs.sheen.setAttribute('fill', jGrad(uid, p.on ? 'sheen-on' : 'sheen'));
  if (refs.neuEdge) refs.neuEdge.setAttribute('stroke', jGrad(uid, p.on ? 'neu-edge-in' : 'neu-edge'));
  // Включённая утопленная подложка появляется и пропадает редко: проще
  // пересоздать содержимое, чем держать лишний узел у всех плиток.
  if (p.form && p.form.depth === 'neumo' && !!p.on !== !!refs.neuIn) return false;
  return true;
}
function jIconC(p, uid, parent, name, size){
  if (p.compact)
    return jUse(parent, uid, 'ic-', name, (p.w - size) / 2, 14, size, size);
  if (p.h < 117)
    return jUse(parent, uid, 'ic-', name, 16, (p.h - size - 3) / 2, size + 3, size + 3);
  var sz = jNum((size + 3) * (p.fs || 1));
  return jUse(parent, uid, 'ic-', name, 18, 17, sz, sz);
}
function jTitleLines(p, parent, x, y, cls){
  var lines = p.title_lines || [p.title];
  for (var i = 0; i < lines.length; i++)
    jText(parent, x, y - (lines.length - 1 - i) * 17, cls, lines[i]);
}
/* Подпись плитки. Структура строк зависит только от статических полей,
   поэтому при обновлении меняется текст, а не разметка. */
function jCaption(p, parent, status, refs){
  if (p.compact) {
    jText(parent, p.w / 2, p.h - 13, 'name-s', p.title_s || p.title, {'text-anchor': 'middle'});
    return;
  }
  if (p.h < 117) {
    var lx = p.low_x || 56;
    var shown = status && (p.show_status || p.always_status) ? status : '';
    var sub = p.low_value ? p.low_value + (shown ? ' · ' + shown : '') : shown;
    var lines = p.title_low || [p.title];
    var n = lines.length + (sub ? 1 : 0);
    var y0 = p.h / 2 + 5 - (n - 1) * 17 / 2;
    for (var i = 0; i < lines.length; i++)
      jText(parent, lx, y0 + i * 17, 'name', lines[i]);
    if (sub) refs.status = jText(parent, lx, y0 + lines.length * 17 - 1, 'status', sub);
    return;
  }
  if (status && (p.show_status || p.always_status)) {
    jTitleLines(p, parent, 20, p.h - 40, 'name');
    refs.status = jText(parent, 20, p.h - 18, 'status', status);
  } else {
    jTitleLines(p, parent, 20, p.h - 20, 'name');
  }
}
function jCaptionUpdate(p, status, refs){
  if (!refs.status) return;
  var text = status;
  if (p.h < 117 && !p.compact) {
    var shown = status && (p.show_status || p.always_status) ? status : '';
    text = p.low_value ? p.low_value + (shown ? ' · ' + shown : '') : shown;
  }
  refs.status.textContent = text;
}
/* Точка «нет данных» / «протухло»: единственный необязательный узел,
   появляется и пропадает без пересоздания плитки. */
function jDot(node, p){
  var want = p.offline ? 'dot-off' : p.stale ? 'dot-warn' : '';
  var dot = node._v2dot;
  if (!want) {
    if (dot && dot.parentNode) dot.parentNode.removeChild(dot);
    if (node) node._v2dot = null;
    return;
  }
  if (!dot) { dot = jEl('circle', {}, node); node._v2dot = dot; }
  dot.setAttribute('cx', p.compact ? p.w - 12 : p.w - 20);
  dot.setAttribute('cy', p.compact ? 12 : p.h - 22);
  dot.setAttribute('r', p.compact ? 3 : 3.5);
  dot.setAttribute('class', want);
}
function jZones(p, parent){
  var zones = p.zones || [];
  for (var i = 0; i < zones.length; i++)
    jEl('rect', {x: zones[i].x, y: zones[i].y, width: zones[i].w, height: zones[i].h,
                 fill: 'transparent', 'data-zone': zones[i].name}, parent);
}

/* ---------- органы управления ---------- */
function jSoftRect(p, uid, parent, x, y, w, h, r, dy){
  var depth = p.form ? p.form.depth : 'soft';
  if (depth === 'neumo') {
    var o = jNum(dy * 0.9 + 1), gs = [3.0, 1.8, 0.6];
    for (var i = 0; i < gs.length; i++) {
      var g = gs[i];
      jEl('rect', {x: jNum(x - g - o), y: jNum(y - g - o), width: jNum(w + 2 * g),
                   height: jNum(h + 2 * g), rx: jNum(r + g), 'class': 'key-hl', opacity: '.3'}, parent);
      jEl('rect', {x: jNum(x - g + o), y: jNum(y - g + o), width: jNum(w + 2 * g),
                   height: jNum(h + 2 * g), rx: jNum(r + g), 'class': 'key-sh', opacity: '.16'}, parent);
    }
  } else if (depth !== 'flat') {
    var gs2 = [3.0, 1.8, 0.6];
    for (var j = 0; j < gs2.length; j++) {
      var g2 = gs2[j];
      jEl('rect', {x: jNum(x - g2), y: jNum(y + dy - g2 * 0.5), width: jNum(w + 2 * g2),
                   height: jNum(h + 2 * g2), rx: jNum(r + g2), 'class': 'key-sh', opacity: '.07'}, parent);
    }
  }
}
function jSoftRound(p, uid, parent, cx, cy, r, dy){
  var depth = p.form ? p.form.depth : 'soft';
  if (depth === 'neumo') {
    var o = jNum(dy * 1.3 + 1.5);
    jEl('circle', {cx: jNum(cx - o), cy: jNum(cy - o), r: jNum(r * 1.14), fill: jGrad(uid, 'sphhl')}, parent);
    jEl('circle', {cx: jNum(cx + o), cy: jNum(cy + o), r: jNum(r * 1.14), fill: jGrad(uid, 'sphsh')}, parent);
  } else if (depth !== 'flat') {
    jEl('circle', {cx: cx, cy: jNum(cy + dy), r: jNum(r * 1.16), fill: jGrad(uid, 'sphsh')}, parent);
  }
}
/* Диод-ночник: у включённого гаснет, у выключенного светится. */
function jDiode(uid, parent, d, lit, horiz, refs){
  jEl('rect', {x: d.x - 2, y: d.y - 2, width: d.w + 4, height: d.h + 4, rx: 3.6, 'class': 'led-frame'}, parent);
  refs.halo = jEl('ellipse', {cx: d.x + d.w / 2, cy: d.y + d.h / 2,
                              rx: d.w / 2 + 9, ry: d.h / 2 + 9, fill: jGrad(uid, 'halo')}, parent);
  refs.main = jEl('rect', {x: d.x, y: d.y, width: d.w, height: d.h, rx: 3}, parent);
  jDiodeUpdate(uid, refs, lit, horiz);
  if (horiz)
    jEl('rect', {x: d.x + 1.2, y: d.y + 3, width: 1.6, height: d.h > 10 ? d.h - 8 : 2,
                 rx: '.8', 'class': 'led-gloss'}, parent);
  else
    jEl('rect', {x: d.x + 3, y: d.y + 1.2, width: d.w > 10 ? d.w - 8 : 2, height: 1.6,
                 rx: '.8', 'class': 'led-gloss'}, parent);
}
function jDiodeUpdate(uid, refs, lit, horiz){
  if (refs.halo) refs.halo.style.display = lit ? '' : 'none';
  if (!refs.main) return;
  if (lit) {
    refs.main.removeAttribute('class');
    refs.main.setAttribute('fill', jGrad(uid, horiz ? 'ledh' : 'led'));
  } else {
    refs.main.removeAttribute('fill');
    refs.main.setAttribute('class', 'led-off');
  }
}
function jRocker(p, uid, parent, refs){
  var k = p.key, r = k.kw > 50 ? 16 : 11;
  var g = jEl('g', {'class': 'rocker' + (p.on ? ' on' : '')}, parent);
  refs.rocker = g;
  jSoftRect(p, uid, g, k.kx, k.ky, k.kw, k.kh, r, 2.5);
  jEl('rect', {x: k.kx, y: k.ky, width: k.kw, height: k.kh, rx: r, 'class': 'key'}, g);
  var bevel = p.form ? p.form.bevel : 'round';
  if (bevel === 'sharp') {
    jEl('rect', {x: k.kx, y: k.ky, width: k.kw, height: k.kh, rx: r, fill: jGrad(uid, 'bev')}, g);
    jEl('rect', {x: k.kx + 3, y: k.ky + 3, width: k.kw - 6, height: k.kh - 6, rx: r - 2.5,
                 'class': 'key kface'}, g);
  }
  if (bevel !== 'none') {
    var ins = bevel === 'sharp' ? 3 : 0;
    refs.keyGrad = jEl('rect', {x: k.kx + ins, y: k.ky + ins, width: k.kw - 2 * ins,
                                height: k.kh - 2 * ins, rx: r - ins * 0.8,
                                fill: jGrad(uid, (k.horiz ? 'keyh' : 'key') + (p.on ? '-on' : '-off'))}, g);
  }
  if (k.horiz)
    jEl('line', {x1: k.kx + k.kw / 2, y1: k.ky + 8, x2: k.kx + k.kw / 2, y2: k.ky + k.kh - 8,
                 'class': 'key-split'}, g);
  else
    jEl('line', {x1: k.kx + 8, y1: k.ky + k.kh / 2, x2: k.kx + k.kw - 8, y2: k.ky + k.kh / 2,
                 'class': 'key-split'}, g);
  refs.diode = {};
  if (k.led) jDiode(uid, g, k.led, !p.on, k.horiz, refs.diode);
}
function jToggle(p, parent, refs){
  var g = jEl('g', {transform: 'translate(18,' + ((p.h < 117 && !p.compact) ? (p.h - 20) / 2 : 20) + ')'}, parent);
  refs.toggleRect = jEl('rect', {x: 0, y: 0, width: 34, height: 20, rx: 10, fill: 'none',
                                 stroke: p.on ? 'var(--active)' : 'var(--stroke)',
                                 'stroke-width': 2.2}, g);
  refs.toggleKnob = jEl('circle', {cx: p.on ? 23 : 11, cy: 10, r: 6.2,
                                   fill: p.on ? 'var(--active)' : 'var(--stroke)'}, g);
}
function jToggleUpdate(p, refs){
  if (!refs.toggleRect) return;
  refs.toggleRect.setAttribute('stroke', p.on ? 'var(--active)' : 'var(--stroke)');
  refs.toggleKnob.setAttribute('cx', p.on ? 23 : 11);
  refs.toggleKnob.setAttribute('fill', p.on ? 'var(--active)' : 'var(--stroke)');
}

/* ---------- подписи состояний на языке страницы ---------- */
function jsonSensors(n){
  if (typeof LANG !== 'undefined' && LANG === 'en') return n + (n === 1 ? ' sensor' : ' sensors');
  var d = n % 10, h = n % 100;
  var w = (d === 1 && h !== 11) ? 'датчик'
        : (d >= 2 && d <= 4 && (h < 10 || h >= 20)) ? 'датчика' : 'датчиков';
  return n + ' ' + w;
}
function switchStatus(p){
  if (p.unavailable) return '—';
  if (p.on) return p.on_text !== undefined && p.on_text !== null ? p.on_text : v2Text('tile_on', 'Вкл');
  return p.off_text !== undefined && p.off_text !== null ? p.off_text : v2Text('tile_off', 'Выкл');
}
function valueText(p, compact){
  var v = String(p.value), u = String(p.unit || '');
  if (compact) return v + (u && u.length > 1 ? ' ' + u : u);
  return v + ' ' + u;
}
function leakStatus(p){
  var st = p.state || {}, wet = st.wet || [];
  if (wet.length && p.count === 1) return v2Text('leak', 'Протечка');
  if (wet.length) return v2Text('leak', 'Протечка') + ': ' + wet.join(', ');
  if (st.latched) return v2Text('dry', 'Сухо') + ' · ' + v2Text('reset_ask', 'сбросьте');
  if (st.rows && !st.known) return v2Text('no_data', 'нет данных');
  var w = st.water;
  if (st.known && w) {
    var ws = w.s === 'open' ? v2Text('water_open', 'вода открыта')
           : w.s === 'closed' ? v2Text('water_closed', 'вода перекрыта')
           : v2Text('water_some', 'перекрыта') + ': ' + (w.names || []).join(', ');
    return v2Text('dry', 'Сухо') + ' · ' + ws;
  }
  if (p.count > 1) return v2Text('dry', 'Сухо') + ' · ' + jsonSensors(p.count);
  return v2Text('dry', 'Сухо');
}
function leakStatusShort(p){
  var st = p.state || {};
  if ((st.wet || []).length) return v2Text('leak', 'Протечка');
  if (st.latched) return v2Text('reset_short', 'Сбросьте');
  if (st.rows && !st.known) return v2Text('no_data_short', 'Нет данных');
  return v2Text('dry', 'Сухо');
}

/* ---------- плитки ---------- */
function artSwitch(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate(p, uid, art, refs);
  if (p.key) {
    jRocker(p, uid, art, refs);
  } else if (p.icon === 'toggle' && !p.compact) {
    jToggle(p, art, refs);
  } else {
    jIconC(p, uid, art, p.icon !== 'toggle' ? p.icon : 'power', 24);
  }
  if (!p.key && p.badge && !p.compact && p.h >= 117)
    jText(art, p.w - 20, 41, 'badge', p.badge, {'text-anchor': 'end'});
  jCaption(p, art, switchStatus(p), refs);
  art._v2refs = refs;
  return art;
}
function updateSwitch(node, p){
  var refs = node._v2refs, uid = jsonUid();
  if (!jPlateUpdate(p, uid, refs)) return false;
  if (refs.rocker) {
    refs.rocker.setAttribute('class', 'rocker' + (p.on ? ' on' : ''));
    if (refs.keyGrad)
      refs.keyGrad.setAttribute('fill', jGrad(uid, (p.key.horiz ? 'keyh' : 'key') + (p.on ? '-on' : '-off')));
    jDiodeUpdate(uid, refs.diode, !p.on, p.key.horiz);
  }
  jToggleUpdate(p, refs);
  jCaptionUpdate(p, switchStatus(p), refs);
  jDot(node, p);
  return true;
}
function artValue(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate(p, uid, art, refs);
  if (p.compact) {
    refs.value = jText(art, p.w / 2, jNum(p.h / 2 + 2), 'badge', valueText(p, true),
                       {'text-anchor': 'middle', style: 'font-size:' + jNum(18 * (p.fs || 1)) + 'px'});
  } else {
    jIconC(p, uid, art, p.icon, 24);
    refs.value = jText(art, p.w - 20, 41, 'badge', valueText(p), {'text-anchor': 'end'});
  }
  jCaption(p, art, p.status || '', refs);
  art._v2refs = refs;
  return art;
}
function updateValue(node, p){
  var refs = node._v2refs;
  if (!jPlateUpdate(p, jsonUid(), refs)) return false;
  refs.value.textContent = valueText(p, p.compact);
  jDot(node, p);
  return true;
}
function artLink(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate(p, uid, art, refs);
  jIconC(p, uid, art, p.icon, 26);
  if (!p.compact) jUse(art, uid, 'ic-', 'next', p.w - 44, 18, 24, 24);
  jCaption(p, art, p.status || '', refs);
  art._v2refs = refs;
  return art;
}
function artScene(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate(p, uid, art, refs);
  if (p.compact)
    jUse(art, uid, 'ic-', p.icon, p.w / 2 - 15, p.h / 2 - 22, 30, 30);
  else
    jUse(art, uid, 'ic-', p.icon, p.w / 2 - 23, p.h / 2 - 32, 46, 46);
  jCaption(p, art, p.status || '', refs);
  art._v2refs = refs;
  return art;
}
function updateStatic(node, p){
  if (!jPlateUpdate(p, jsonUid(), node._v2refs)) return false;
  jDot(node, p);
  return true;
}
/* Чип строки состояния заголовка. Геометрия и ширина - в подписи
   структуры: меняется только текст числа. */
function jChip(uid, parent, c, refs){
  var name = c.icon + (c.icon === 'co2' || c.icon === 'voc' ? '-s' : '');
  var pad_l = c.value ? 10 : 7;
  var width = c.w || (pad_l + 26 + (c.value ? 6 + String(c.value).length * 8.5 + 12 : 7));
  var ink = c.alarm ? '#FFFFFF' : c.active ? 'var(--active-ink)' : 'var(--stroke)';
  var knock = c.alarm ? '#C4553B' : c.active ? 'var(--active-soft)' : 'var(--tile)';
  var g = jEl('g', {color: ink}, parent);
  if (c.chart) {
    g.setAttribute('data-chart', c.chart);
    g.setAttribute('data-chart-title', c.chart_title || '');
    g.setAttribute('data-unit', c.unit || '');
  }
  if (c.attrs) for (var a in c.attrs) g.setAttribute(a, c.attrs[a]);
  jEl('rect', {'class': 'chip' + (c.active ? ' on' : '') + (c.alarm ? ' alarm' : ''),
               x: 0.75, y: 0.75, width: width - 1.5, height: 34.5, rx: 10}, g);
  var inner = jEl('g', {transform: 'translate(' + pad_l + ',5)'}, g);
  jUse(inner, uid, 'ic-', name, 0, 0, 26, 26);
  if (c.badge) {
    var s = 26 / 24.0;
    jEl('circle', {fill: knock, stroke: 'none', cx: 18.1 * s, cy: 17.4 * s, r: 5.4 * s}, inner);
    var bg = jEl('g', c.badge_color ? {color: c.badge_color} : {}, inner);
    jUse(bg, uid, 'bg-', c.badge, 12.1 * s, 11.4 * s, 12 * s, 12 * s);
  }
  if (c.value) {
    var attrs = {'text-anchor': 'end'};
    if (c.alarm) { attrs.fill = '#FFFFFF'; attrs.style = 'fill:#FFFFFF'; }
    refs.push(jText(g, width - 12, 23, 'chip-val', c.value, attrs));
  } else refs.push(null);
}
function artHeader(p){
  var art = jEl('g'), refs = {chips: []};
  if (!p.plain) jPlate(p, jsonUid(), art, refs);
  jText(art, p.plain ? 6 : 18, p.h / 2 + 7, 'h2', p.title);
  var chips = p.chips || [];
  for (var i = 0; i < chips.length; i++) {
    var g = jEl('g', {transform: 'translate(' + chips[i].x + ',' + chips[i].y + ')'}, art);
    jChip(jsonUid(), g, chips[i], refs.chips);
  }
  art._v2refs = refs;
  return art;
}
function updateHeader(node, p){
  var refs = node._v2refs, chips = p.chips || [];
  for (var i = 0; i < chips.length; i++)
    if (refs.chips[i]) refs.chips[i].textContent = chips[i].value;
  jDot(node, p);
  return true;
}
/* Протечка: шайба на полу, лужа с кругами при тревоге, список датчиков. */
function jPuck(p, uid, parent, cx, cy, r, wet){
  var g = jEl('g', {'class': 'puck' + (wet ? ' wet' : '')}, parent);
  if (!wet) jSoftRound(p, uid, g, cx, cy + r * 0.2, r * 0.9, 2);
  jEl('ellipse', {cx: cx, cy: cy + r * 0.22, rx: r, ry: jNum(r * 0.42), 'class': 'puck-side'}, g);
  jEl('ellipse', {cx: cx, cy: cy, rx: r, ry: jNum(r * 0.4), 'class': 'puck-top'}, g);
  jEl('ellipse', {cx: cx - r * 0.25, cy: cy - r * 0.12, rx: r * 0.45, ry: jNum(r * 0.1), 'class': 'puck-hl'}, g);
  var led = jEl('circle', {cx: cx, cy: cy, r: jNum(r * 0.13), 'class': 'puck-led'}, g);
  if (wet) jEl('animate', {attributeName: 'opacity', values: '1;.2;1', dur: '1s', repeatCount: 'indefinite'}, led);
}
function artLeak(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jEl('rect', {x: 1, y: 1, width: p.w - 2, height: p.h - 2, rx: p.rx,
               'class': 'plate' + (p.alarm ? ' alarm' : '')}, art);
  if (!p.alarm) jSheen(p, uid, art, false);
  var g = jEl('g', p.alarm ? {'class': 'onlight'} : {}, art);
  if (p.alarm) {
    if (!p.compact && p.h >= 117) {
      jEl('ellipse', {cx: 38, cy: 44, rx: 30, ry: 8, 'class': 'puddle'}, g);
      for (var d = 0; d < 2; d++) {
        var rip = jEl('ellipse', {cx: 38, cy: 44, rx: 22, ry: 6, 'class': 'ripple'}, g);
        jEl('animate', {attributeName: 'rx', values: '20;40', dur: '2.4s', begin: (d * 1.2) + 's', repeatCount: 'indefinite'}, rip);
        jEl('animate', {attributeName: 'ry', values: '5;11', dur: '2.4s', begin: (d * 1.2) + 's', repeatCount: 'indefinite'}, rip);
        jEl('animate', {attributeName: 'opacity', values: '.7;0', dur: '2.4s', begin: (d * 1.2) + 's', repeatCount: 'indefinite'}, rip);
      }
      jPuck(p, uid, g, 38, 34, 19, true);
    } else {
      var ix, iy, isz;
      if (p.compact) { ix = (p.w - 24) / 2; iy = 14; isz = 24; }
      else if (p.h < 117) { ix = 16; iy = (p.h - 27) / 2; isz = 27; }
      else { ix = 18; iy = 17; isz = 27; }
      var drop = jEl('g', {transform: 'translate(' + ix + ',' + iy + ') scale(' + (isz / 24) + ')'}, g);
      jEl('path', {d: 'M12 3.2s5.4 6 5.4 9.5a5.4 5.4 0 1 1-10.8 0C6.6 9.2 12 3.2 12 3.2z',
                   fill: '#FFFFFF', stroke: '#FFFFFF', 'stroke-width': 1.8, 'stroke-linejoin': 'round'}, drop);
      jEl('animate', {attributeName: 'opacity', values: '1;.25;1', dur: '1.4s', repeatCount: 'indefinite'}, drop);
    }
  } else {
    if (!p.compact && p.h >= 117) jPuck(p, uid, g, 38, 34, 19, false);
    else jIconC(p, uid, g, p.icon, 24);
  }
  if (p.alarm && p.wet && p.count > 1 && !p.compact && p.h >= 117 && !(p.rows || []).length)
    jText(g, p.w - 20, 41, 'badge', p.wet, {'text-anchor': 'end'});
  var rows = p.rows || [];
  for (var i = 0; i < rows.length; i++) {
    var c = rows[i];
    if (c.more) {
      jText(g, c.x, c.y, 'lk-more', c.more, {'font-size': c.size});
    } else {
      jEl('ellipse', {cx: c.cx, cy: c.cy, rx: c.r * 1.3, ry: c.r * 0.72, 'class': 'lk-' + c.state}, g);
      jText(g, c.tx, c.y, 'lk' + (c.state === 'wet' ? ' wet' : ''), c.text, {'font-size': c.size});
    }
  }
  if (p.compact) {
    refs.statusS = jText(g, p.w / 2, p.h - 13, 'name-s', leakStatusShort(p), {'text-anchor': 'middle'});
  } else {
    jCaption(p, g, leakStatus(p), refs);
  }
  art._v2refs = refs;
  return art;
}
function updateLeak(node, p){
  var refs = node._v2refs;
  if (refs.statusS) refs.statusS.textContent = leakStatusShort(p);
  jCaptionUpdate(p, leakStatus(p), refs);
  jDot(node, p);
  return true;
}

/* ---------- структурные подписи: что требует пересоздания ---------- */
var JSON_DYNAMIC = {
  'switch': {on: 1, offline: 1, stale: 1, unavailable: 1},
  value: {value: 1, unit: 1, offline: 1, stale: 1},
  header: {offline: 1, stale: 1},
  leak: {offline: 1, stale: 1, state: 1},
  link: {offline: 1, stale: 1},
  scene: {offline: 1, stale: 1},
  dimmer: {on: 1, level: 1, short: 1, status: 1, offline: 1, stale: 1},
  light: {on: 1, dot_x: 1, dot_y: 1, short: 1, short_min: 1, status: 1, offline: 1, stale: 1},
  thermostat: {target_num: 1, target_value: 1, current_value: 1, current: 1,
               status: 1, enabled: 1, on: 1, cooling: 1, state: 1, offline: 1, stale: 1}
};
function jsonSig(p){
  var dyn = JSON_DYNAMIC[p.type] || {}, parts = [];
  for (var k in p) {
    if (dyn[k] || k === 'slot' || k === 'v') continue;
    if (p.type === 'header' && k === 'chips') {
      var cs = [];
      for (var i = 0; i < p.chips.length; i++) {
        var c = p.chips[i], cc = {};
        for (var ck in c) if (ck !== 'value') cc[ck] = c[ck];
        cs.push(cc);
      }
      parts.push(k + JSON.stringify(cs));
      continue;
    }
    parts.push(k + JSON.stringify(p[k]));
  }
  return parts.sort().join('|');
}
// Diagnostic rollback, e.g. ?svgtypes=chart,forecast. Never change the command path.
var svgTypes = (function(){
  var m = typeof location !== 'undefined' && /[?&]svgtypes=([a-z,%0-9]+)/i.exec(location.search);
  return m ? m[1].replace(/%2c/ig, ',').split(',') : [];
})();
function jsonAdapter(p){
  if (p && svgTypes.indexOf(p.type)!==-1) return null;
  var a = p && v2Adapters[p.type];
  if (a && p.model) return controlAdapter;
  return a && a.input === 'json' ? a : null;
}
function jsonMake(p){
  var adapter = jsonAdapter(p);
  if (!adapter) return null;
  var art = adapter.create(p, v2Contract());
  if (!art) return null;
  art._v2sig = jsonSig(p);
  return art;
}
/* Перенос содержимого в группу плитки. Сама группа, её data-атрибуты и
   обработчики не трогаются. bind нужен только новым детям при замене в
   живом документе; при создании целую плитку привязывает вызывающий. */
function jsonReplace(node, art, rebind){
  while (node.firstChild) node.removeChild(node.firstChild);
  node._v2dot = null;
  var added = [];
  while (art.firstChild) {
    var child = art.firstChild;
    node.appendChild(child);
    added.push(child);
  }
  node._v2refs = art._v2refs;
  node._v2sig = art._v2sig;
  if (rebind && typeof bind === 'function')
    for (var i = 0; i < added.length; i++) bind(added[i], true);
}
function sceneBindings(p, src, art){
  if (p.type !== 'scenes') return true;
  var old = src.querySelectorAll('.skey'), fresh = art.querySelectorAll('.skey');
  if (old.length !== fresh.length) return false;
  for (var i=0; i<old.length; i++) {
    var keys = ['data-topic','data-on','data-off','data-state','data-kind'];
    for (var j=0; j<keys.length; j++){
      var k=keys[j];
      if (old[i].hasAttribute(k)) fresh[i].setAttribute(k,old[i].getAttribute(k));
      else fresh[i].removeAttribute(k);
    }
  }
  return true;
}
function jsonUpgrade(node, rebind, source){
  var p = jsonParse(node.getAttribute('data-v2json'));
  if (!p) { jsonFallback('data'); return false; }
  var art;
  try { art = jsonMake(p); } catch(e) { art = null; }
  if (!art) { jsonFallback('create'); return false; }
  if (!sceneBindings(p,source || node,art)) return false;
  jsonReplace(node, art, rebind);
  if (p.type !== 'header') jDot(node,p);
  node._v2json = p;
  node.setAttribute('data-v2mode', 'json');
  return true;
}
/* Адаптер кадра SVG: группа с data-v2json строится из JSON, без него -
   обычный серверный SVG. */
var v2JsonDom = {
  create: function(src){
    var node = document.importNode(src, true), t0 = jsonPerf();
    if (jsonUpgrade(node, false)) v2JsonStats.create++;
    else if (node.hasAttribute('data-local')) throw Error('V2 tile');
    jsonTime(t0);
    return node;
  },
  update: function(dst, src){
    var t0 = jsonPerf();
    var p = jsonParse(src.getAttribute('data-v2json')), adapter = jsonAdapter(p);
    if (!adapter) {
      if (src.hasAttribute('data-local')) throw Error('V2 adapter');
      dst._v2json = null;
      dst.removeAttribute('data-v2mode');
      v2Paint(dst, src);
      jsonTime(t0);
      return true;
    }
    var was = dst._v2json;
    v2Attrs(dst, src);
    if (was && was.type === p.type && (was.model && p.model || dst._v2sig === jsonSig(p))) {
      var ok = false;
      try { ok = adapter.update(dst, p, v2Contract(), src); } catch(e) { ok = false; }
      if (ok) {
        dst._v2json = p;
        dst.setAttribute('data-v2mode', 'json');
        v2JsonStats.update++;
        jsonTime(t0);
        return true;
      }
    }
    if (jsonUpgrade(dst, true, src)) { v2JsonStats.rebuild++; jsonTime(t0); return true; }
    if (src.hasAttribute('data-local')) throw Error('V2 update');
    dst._v2json = null;
    v2Paint(dst, src);
    jsonTime(t0);
    return true;
  }
};
/* Смена языка: подписи состояний пересобираются из словаря на месте.
   Узлы и обработчики сохраняются, пересоздание только при смене
   структуры (уже выбранный язык не меняет её). */
function jsonTilesLang(root){
  if (!root || !root.querySelectorAll) return;
  var nodes = root.querySelectorAll('[data-v2mode="json"]');
  for (var i = 0; i < nodes.length; i++) {
    var n = nodes[i], p = n._v2json, adapter = jsonAdapter(p);
    if (!adapter) continue;
    var ok = false;
    try { ok = adapter.update(n, p, v2Contract()); } catch(e) { ok = false; }
    if (!ok) jsonUpgrade(n, true);
  }
}
/* ---------- интерактивные плитки из данных (V2-13, 1.123.0) ----------
   Геометрия колеса диммера, шара ленты и ручки термостата считается здесь
   теми же формулами, что на сервере (skeuo.py/ac_disk.py): в data-v2json
   приходят только значения и шкалы. Структура внутренних узлов повторяет
   серверную, чтобы жесты (gestures.js) и живая плитка (live-tiles.js)
   работали без изменений. Команды и зоны - на внешней группе <g data-art>,
   дети их не несут. */

function jDegPt(cx, cy, r, deg){ var a = deg * Math.PI / 180; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; }
function jArc(cx, cy, r, d0, d1){
  if (d1 - d0 < 0.35) return '';
  var p0 = jDegPt(cx, cy, r, d0), p1 = jDegPt(cx, cy, r, d1);
  return 'M ' + jNum(p0[0]) + ',' + jNum(p0[1]) + ' A ' + jNum(r) + ',' + jNum(r)
       + ' 0 ' + (d1 - d0 > 180 ? 1 : 0) + ' 1 ' + jNum(p1[0]) + ',' + jNum(p1[1]);
}
function jGear(cx, cy, r, fs, edge){
  var tw = 7 * fs, tth = 6 * fs;
  if (edge === 'smooth') {
    var rr = r - tth * 0.2;
    return 'M' + jNum(cx - rr) + ',' + jNum(cy) + 'a' + jNum(rr) + ',' + jNum(rr) + ' 0 1 0 ' + jNum(2 * rr) + ',0a' + jNum(rr) + ',' + jNum(rr) + ' 0 1 0 ' + jNum(-2 * rr) + ',0z';
  }
  var pts = [], i, f;
  if (edge === 'knurl') {
    var outer = r - tth * 0.2, deep = 1.8 * fs;
    var n2 = Math.max(36, Math.round(2 * Math.PI * outer / (4.4 * fs)));
    for (i = 0; i < 2 * n2; i++) {
      var a2 = Math.PI * i / n2, rad2 = outer - (i % 2 ? deep : 0);
      pts.push(jNum(cx + rad2 * Math.cos(a2)) + ',' + jNum(cy + rad2 * Math.sin(a2)));
    }
    return 'M ' + pts.join(' L ') + ' Z';
  }
  var n = Math.max(18, Math.round(2 * Math.PI * r / (16 * fs)));
  var hw = tw / 2 / r;
  for (var k = 0; k < n; k++) {
    var a0 = 2 * Math.PI * k / n;
    pts.push(jNum(cx + r * Math.cos(a0 - hw)) + ',' + jNum(cy + r * Math.sin(a0 - hw)));
    for (f = 0; f < 9; f++) {
      var ff = Math.PI * f / 8, x = -tw / 2 * Math.cos(ff);
      var rad = (r - tth + tw / 2) - (tw / 2) * Math.sin(ff), aa = a0 + x / rad;
      pts.push(jNum(cx + rad * Math.cos(aa)) + ',' + jNum(cy + rad * Math.sin(aa)));
    }
    pts.push(jNum(cx + r * Math.cos(a0 + hw)) + ',' + jNum(cy + r * Math.sin(a0 + hw)));
    var am = a0 + Math.PI / n;
    pts.push(jNum(cx + r * Math.cos(am)) + ',' + jNum(cy + r * Math.sin(am)));
  }
  return 'M ' + pts.join(' L ') + ' Z';
}

/* ---------- диммер ---------- */
function jRollerLayout(w, h){
  if (w >= h * 1.6) {
    var kw = 0.36 * w, kh = 0.49 * h, kx = 0.064 * w, ky = 0.165 * h;
    return {kind: 'wide', kx: kx, ky: ky, kw: kw, kh: kh,
            bar: {x: kx, y: ky + kh + 10, w: kw, h: 4, horiz: true},
            led: {x: w - 26, y: 13}, text_x: kx + kw + 16};
  }
  if (h < 140) {
    var kw2 = 0.45 * w, kh2 = 0.57 * h, gap = 9;
    return {kind: 'small', kx: (w - (kw2 + gap + 4)) / 2, ky: 0.105 * h, kw: kw2, kh: kh2,
            bar: {x: (w - (kw2 + gap + 4)) / 2 + kw2 + gap, y: 0.105 * h, w: 4, h: kh2, horiz: false},
            led: null};
  }
  var kw3 = (h >= 1.6 * w ? 0.49 : 0.32) * w, kh3 = 0.56 * h, gap3 = 12;
  return {kind: 'tall', kx: (w - (kw3 + gap3 + 4)) / 2, ky: 0.157 * h, kw: kw3, kh: kh3,
          bar: {x: (w - (kw3 + gap3 + 4)) / 2 + kw3 + gap3, y: 0.157 * h, w: 4, h: kh3, horiz: false},
          led: {x: (w - (kw3 + gap3 + 4)) / 2 + kw3 / 2, y: 0.157 * h / 2}};
}
function jRibs(x, y, w, h, level, horiz){
  var length = horiz ? w : h, step = 15 / Math.max(length, 10), n = Math.floor(1.6 / step) + 1;
  var phase = (level * 9) % 1, ribs = [];
  for (var k = -n; k <= n; k++) {
    var th = (k + phase) * step;
    if (Math.abs(th) > 1.52) continue;
    var t = Math.sin(th) * 0.5 + 0.5, wgt = Math.cos(th);
    var r = {w: Math.round((0.6 + 2.6 * wgt) * 100) / 100,
             op: Math.round((0.25 + 0.5 * wgt) * 100) / 100,
             hop: Math.round((0.10 * wgt) * 100) / 100, hw: Math.round((0.6 * wgt) * 100) / 100};
    if (horiz) { var p = x + t * w; r.x1 = r.x2 = jNum(p); r.y1 = jNum(y + 3); r.y2 = jNum(y + h - 3); r.hx = jNum(p + 1.6 * wgt); }
    else { var p2 = y + t * h; r.y1 = r.y2 = jNum(p2); r.x1 = jNum(x + 3); r.x2 = jNum(x + w - 3); r.hy = jNum(p2 + 1.6 * wgt); }
    ribs.push(r);
  }
  return ribs;
}
function jRibsBuild(g, lay, level, horiz, refs){
  var i, ribs = jRibs(lay.kx, lay.ky, lay.kw, lay.kh, level, horiz);
  for (i = 0; i < refs.ribs.length; i++)
    if (refs.ribs[i].parentNode) refs.ribs[i].parentNode.removeChild(refs.ribs[i]);
  refs.ribs = [];
  for (i = 0; i < ribs.length; i++) {
    var r = ribs[i];
    var l1 = jEl('line', {x1: r.x1, y1: r.y1, x2: r.x2, y2: r.y2, 'class': 'rib', 'stroke-width': r.w, opacity: r.op}, null);
    var l2 = jEl('line', {x1: r.x1, y1: r.y1, x2: r.x2, y2: r.y2, 'class': 'rib-hi', 'stroke-width': r.hw, opacity: r.hop}, null);
    if (horiz) { l2.setAttribute('x1', r.hx); l2.setAttribute('x2', r.hx); }
    else { l2.setAttribute('y1', r.hy); l2.setAttribute('y2', r.hy); }
    if (refs.cyl) { g.insertBefore(l1, refs.cyl); g.insertBefore(l2, refs.cyl); }
    else { g.appendChild(l1); g.appendChild(l2); }
    refs.ribs.push(l1, l2);
  }
}
function jRoller(p, uid, parent, refs){
  var lay = jRollerLayout(p.w, p.h), horiz = lay.kind === 'wide';
  refs.bar = lay.bar; refs.h = p.h; refs.ribs = [];
  var g = jEl('g', {'class': 'roller' + (p.on ? ' on' : '')}, parent);
  refs.roller = g;
  jEl('rect', {x: jNum(lay.kx - 4), y: jNum(lay.ky - 4), width: jNum(lay.kw + 8), height: jNum(lay.kh + 8), rx: 5, 'class': 'slot'}, g);
  refs.drum = jEl('rect', {x: jNum(lay.kx), y: jNum(lay.ky), width: jNum(lay.kw), height: jNum(lay.kh), rx: 2, 'class': 'drum'}, g);
  jRibsBuild(g, lay, p.level, horiz, refs);
  refs.cyl = jEl('rect', {x: jNum(lay.kx), y: jNum(lay.ky), width: jNum(lay.kw), height: jNum(lay.kh), rx: 2, fill: jGrad(uid, horiz ? 'cylh' : 'cyl')}, g);
  if (lay.bar.horiz) {
    jEl('rect', {x: jNum(lay.bar.x), y: jNum(lay.bar.y), width: jNum(lay.bar.w), height: 4, rx: 2, 'class': 'lvl-track'}, g);
    refs.lvl = jEl('rect', {x: jNum(lay.bar.x), y: jNum(lay.bar.y), width: jNum(lay.bar.w * p.level), height: 4, rx: 2, 'class': 'lvl'}, g);
  } else {
    jEl('rect', {x: jNum(lay.bar.x), y: jNum(lay.bar.y), width: 4, height: jNum(lay.bar.h), rx: 2, 'class': 'lvl-track'}, g);
    refs.lvl = jEl('rect', {x: jNum(lay.bar.x), y: jNum(lay.bar.y + lay.bar.h * (1 - p.level)), width: 4, height: jNum(lay.bar.h * p.level), rx: 2, 'class': 'lvl'}, g);
  }
  if (lay.led) { refs.diode = {}; jDiode(uid, g, {x: lay.led.x - 13, y: lay.led.y - 3.25, w: 26, h: 6.5}, !p.on, false, refs.diode); }
  refs.lay = lay; refs.horiz = horiz;
  return g;
}
function dimmerStatus(p){
  if (p.unavailable) return '—';
  if (p.on) return v2Text('tile_on', 'Вкл');
  return v2Text('tile_off', 'Выкл');
}
// Резервируем место для «100 %» справа от диода, выше механизма.
// У низкой плитки значение уже входит в подпись.
function jBrightness(p, art, refs){
  if (p.compact || p.h < 117) return;
  var label = p.type === 'light' && p.w < 260 ? p.short_min : p.short;
  var size = Math.min(16, (p.w / 2 - 26) / 3.6);
  if (p.w >= 260) size = Math.min(16, (p.w / 2 - 26) / Math.max(4, (label || '').length * 0.7));
  refs.brightness = jText(art, p.w - 8, 20, 'badge', label || '',
    {'text-anchor': 'end', style: 'font-size:' + jNum(size) + 'px'});
}
function artDimmer(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate(p, uid, art, refs);
  if (p.look === 'classic') {
    jEl('rect', {x: 0, y: jNum(p.h * (1 - p.fill)), width: p.w, height: jNum(p.h * p.fill), fill: p.color, opacity: '.55'}, art);
    jEl('rect', {x: 0, y: jNum(p.h * (1 - p.fill) - 1), width: p.w, height: 2, fill: p.color, opacity: '.9'}, art);
    jEl('rect', {x: 1, y: 1, width: p.w - 2, height: p.h - 2, rx: p.rx, 'class': 'rim' + (p.on ? ' on' : '')}, art);
    jIconC(p, uid, art, p.icon || 'bulb', 24);
    jCaption(p, art, dimmerStatus(p), refs);
    art._v2refs = refs;
    return art;
  }
  if (p.on) {
    var glowLayer = jEl('g', {'clip-path': jGrad(uid, 'clip' + p.slot.slice(1))}, art);
    refs.glow = jEl('rect', {x: 0, y: jNum(p.h * (1 - p.level) * 0.6), width: p.w, height: p.h,
                             fill: jGrad(uid, 'dglow'), opacity: jNum(0.35 + 0.65 * p.level)}, glowLayer);
  }
  jRoller(p, uid, art, refs);
  if (p.compact && p.on && p.short) jText(art, p.w / 2, p.h - 31, 'status', p.short, {'text-anchor': 'middle'});
  jBrightness(p, art, refs);
  jCaption(p, art, dimmerStatus(p), refs);
  art._v2refs = refs;
  return art;
}
function updateDimmer(node, p){
  var refs = node._v2refs, uid = jsonUid();
  if (!jPlateUpdate(p, uid, refs)) return false;
  if (p.look === 'classic') return true;
  if (refs.roller) refs.roller.setAttribute('class', 'roller' + (p.on ? ' on' : ''));
  if (refs.diode && refs.diode.main) jDiodeUpdate(uid, refs.diode, !p.on, false);
  jRibsBuild(refs.roller, refs.lay, p.level, refs.horiz, refs);
  if (refs.bar.horiz) refs.lvl.setAttribute('width', jNum(refs.bar.w * p.level));
  else { refs.lvl.setAttribute('y', jNum(refs.bar.y + refs.bar.h * (1 - p.level))); refs.lvl.setAttribute('height', jNum(refs.bar.h * p.level)); }
  if (refs.glow) {
    refs.glow.setAttribute('y', jNum(p.h * (1 - p.level) * 0.6));
    refs.glow.setAttribute('opacity', jNum(0.35 + 0.65 * p.level));
  }
  if (refs.brightness) refs.brightness.textContent = p.short || '';
  jCaptionUpdate(p, dimmerStatus(p), refs);
  jDot(node, p);
  return true;
}

/* ---------- лента (шар и классическое поле) ---------- */
function jHex(c){ c = (c || '#888888').replace('#', ''); return [0, 2, 4].map(function(i){ return parseInt(c.substr(i, 2), 16); }); }
function jMix(a, b, f){ return a.map(function(v, i){ return v + (b[i] - v) * f; }); }
function jCss(a){ return '#' + a.map(function(v){ var s = Math.round(Math.max(0, Math.min(255, v))).toString(16); return s.length < 2 ? '0' + s : s; }).join('').toUpperCase(); }
function jLightHue(t, cold, warm){
  var C = jHex(cold), W = jHex(warm), MID = [0xEC, 0xE6, 0xDC];
  return t < 0.5 ? jMix(C, MID, t * 2) : jMix(MID, W, (t - 0.5) * 2);
}
var JSPHERE_GEO = {};
function jSphereGeo(F){
  if (JSPHERE_GEO[F]) return JSPHERE_GEO[F];
  var p = (1 + Math.sqrt(5)) / 2;
  var I = [[-1,p,0],[1,p,0],[-1,-p,0],[1,-p,0],[0,-1,p],[0,1,p],[0,-1,-p],[0,1,-p],[p,0,-1],[p,0,1],[-p,0,-1],[-p,0,1]];
  var T = [[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]];
  function nrm(v){ var n = Math.sqrt(v[0]*v[0]+v[1]*v[1]+v[2]*v[2]); return [v[0]/n, v[1]/n, v[2]/n]; }
  var V = [], key = {}, tris = [];
  function vid(v){ v = nrm(v); var k = v.map(function(x){ return x.toFixed(5); }).join(','); if (key[k] === undefined){ key[k] = V.length; V.push(v); } return key[k]; }
  T.forEach(function(t){
    var A = I[t[0]], B = I[t[1]], C = I[t[2]], g = [], i, j;
    for (i = 0; i <= F; i++){ g.push([]); for (j = 0; j <= F - i; j++)
      g[i].push(vid([0,1,2].map(function(k){ return A[k] + (B[k]-A[k])*i/F + (C[k]-A[k])*j/F; }))); }
    for (i = 0; i < F; i++) for (j = 0; j < F - i; j++){
      tris.push([g[i][j], g[i+1][j], g[i][j+1]]);
      if (j < F - i - 1) tris.push([g[i+1][j], g[i+1][j+1], g[i][j+1]]);
    }
  });
  var C = tris.map(function(t){ return nrm([0,1,2].map(function(k){ return V[t[0]][k] + V[t[1]][k] + V[t[2]][k]; })); });
  var adj = V.map(function(){ return []; });
  tris.forEach(function(t, k){ t.forEach(function(v){ adj[v].push(k); }); });
  var cells = V.map(function(d, vi){
    var u = Math.abs(d[0]) < .9 ? [1,0,0] : [0,1,0];
    var e1 = nrm([d[1]*u[2]-d[2]*u[1], d[2]*u[0]-d[0]*u[2], d[0]*u[1]-d[1]*u[0]]);
    var e2 = [d[1]*e1[2]-d[2]*e1[1], d[2]*e1[0]-d[0]*e1[2], d[0]*e1[1]-d[1]*e1[0]];
    function a(k){ var c = C[k]; return Math.atan2(c[0]*e2[0]+c[1]*e2[1]+c[2]*e2[2], c[0]*e1[0]+c[1]*e1[1]+c[2]*e1[2]); }
    return {c: vi, ring: adj[vi].slice().sort(function(x, y){ return a(x) - a(y); })};
  });
  JSPHERE_GEO[F] = {V: V, C: C, cells: cells};
  return JSPHERE_GEO[F];
}
function jSphereSeams(cx, cy, r, yaw, pitch, freq){
  var G = jSphereGeo(freq), cy1 = Math.cos(yaw), sy1 = Math.sin(yaw), cx1 = Math.cos(pitch), sx1 = Math.sin(pitch);
  function P(v){ var x = v[0]*cy1 + v[2]*sy1, z = -v[0]*sy1 + v[2]*cy1, y = v[1]; return [x, y*cx1 - z*sx1, y*sx1 + z*cx1]; }
  var pc = G.C.map(P), out = [];
  G.cells.forEach(function(cell){
    if (P(G.V[cell.c])[2] < 0.03) return;
    for (var k = 0; k < cell.ring.length; k++) if (pc[cell.ring[k]][2] < 0) return;
    var s = cell.ring.map(function(i){ return (cx + pc[i][0]*r).toFixed(1) + ',' + (cy - pc[i][1]*r).toFixed(1); });
    out.push('M' + s.join('L') + 'z');
  });
  return out.join(' ');
}
function jSphereLayout(w, h){
  var r, R, cx, cy, led, text_x, kind;
  if (w >= h * 1.6) { kind = 'wide'; r = h / 2 - 17; R = r + Math.max(6, r * 0.18); cx = 8 + R + 2; cy = h / 2; led = {x: w - 26, y: 13}; text_x = cx + R + 10; }
  else if (h < 140) { kind = 'small'; r = Math.min(w / 2 - 14, (h - 22) / 2 - 10); R = r + Math.max(5, r * 0.18); cx = w / 2; cy = 8 + (h - 30) / 2; led = null; text_x = null; }
  else if (w >= h * 0.8) { kind = 'square'; r = Math.min(w, h) * 0.27; R = r + Math.max(7, r * 0.16); cx = w / 2; cy = h * 0.45; led = {x: w / 2, y: 14}; text_x = null; }
  else { kind = 'tall'; var top = 26, bottom = h - 40; r = Math.min(w / 2 - 14, (bottom - top) / 2 - 10); R = r + Math.max(6, r * 0.18); cx = w / 2; cy = (top + bottom) / 2; led = {x: w / 2, y: 13}; text_x = null; }
  return {kind: kind, cx: cx, cy: cy, r: r, R: R, led: led, text_x: text_x};
}
function jArcDeg(cx, cy, r, d0, d1, sweep){
  if (Math.abs(d1 - d0) < 0.5) return '';
  var p0 = jDegPt(cx, cy, r, d0), p1 = jDegPt(cx, cy, r, d1);
  return 'M ' + jNum(p0[0]) + ',' + jNum(p0[1]) + ' A ' + jNum(r) + ',' + jNum(r) + ' 0 '
       + (Math.abs(d1 - d0) > 180 ? 1 : 0) + ' ' + (sweep ? 1 : 0) + ' ' + jNum(p1[0]) + ',' + jNum(p1[1]);
}
function jSphereIsLight(){
  try { return typeof DARK_THEME === 'object' && typeof rootTheme === 'function' && !DARK_THEME[rootTheme()]; }
  catch (e) { return false; }
}
function jSphere(p, uid, parent, refs, level, temp){
  var lay = jSphereLayout(p.w, p.h), lt = jSphereIsLight();
  var DARK = lt ? [92, 94, 102] : [20, 21, 24], BASE = lt ? [206, 207, 212] : [46, 47, 52];
  var hue = jLightHue(temp, p.cold, p.warm);
  var lv = p.on ? level : 0;
  var col = p.on ? jMix(DARK, hue, 0.18 + 0.82 * level) : jMix(BASE, hue, lt ? 0.6 : 0.4);
  var yaw = (temp - 0.5) * 3.2, pitch = -(level - 0.5) * 2.6;
  var freq = Math.max(3, Math.min(8, Math.round(lay.r / 11)));
  var sw = Math.max(2, lay.r * 0.06);
  var c0 = jCss(jMix(col, [255,255,255], 0.25 * lv)), c1 = jCss(jMix(col, DARK, 0.25)), c2 = jCss(jMix(col, DARK, lt ? 0.6 : 0.78));
  var seam = jCss(jMix(col, DARK, 0.5));
  var ids = {sb: 'jsb-' + p.slot, sh: 'jsh-' + p.slot};
  var defs = jEl('defs', {}, parent);
  var gsb = jEl('radialGradient', {id: ids.sb, cx: '.34', cy: '.32', r: '.72'}, defs);
  jEl('stop', {offset: '0', 'stop-color': c0}, gsb);
  jEl('stop', {offset: '.6', 'stop-color': c1}, gsb);
  jEl('stop', {offset: '1', 'stop-color': c2}, gsb);
  var gsh = jEl('radialGradient', {id: ids.sh, cx: '.5', cy: '.5', r: '.5'}, defs);
  jEl('stop', {offset: '.45', 'stop-color': jCss(hue), 'stop-opacity': jNum(0.5 * lv)}, gsh);
  jEl('stop', {offset: '1', 'stop-color': jCss(hue), 'stop-opacity': '0'}, gsh);
  var g = jEl('g', {'class': 'sphere' + (p.on ? ' on' : '')}, parent);
  refs.sphere = g; refs.gsb = gsb; refs.gsh = gsh;
  if (p.on) jEl('circle', {cx: jNum(lay.cx), cy: jNum(lay.cy), r: jNum(lay.r * (1.45 + 0.5 * lv)), fill: 'url(#' + ids.sh + ')'}, g);
  jEl('circle', {cx: jNum(lay.cx), cy: jNum(lay.cy + lay.r * 0.07), r: jNum(lay.r * 1.16), fill: jGrad(uid, 'sphsh')}, g);
  refs.body = jEl('circle', {cx: jNum(lay.cx), cy: jNum(lay.cy), r: jNum(lay.r), fill: 'url(#' + ids.sb + ')'}, g);
  refs.seams = jEl('path', {d: jSphereSeams(lay.cx, lay.cy, lay.r, yaw, pitch, freq), fill: 'none', stroke: seam,
                            'stroke-opacity': p.on ? 0.45 : 0.3, 'stroke-width': jNum(Math.max(0.5, lay.r / 160)), 'stroke-linejoin': 'round'}, g);
  jEl('circle', {cx: jNum(lay.cx), cy: jNum(lay.cy), r: jNum(lay.r), fill: jGrad(uid, 'sprim')}, g);
  jEl('circle', {cx: jNum(lay.cx), cy: jNum(lay.cy), r: jNum(lay.r), fill: jGrad(uid, 'spec')}, g);
  jEl('circle', {cx: jNum(lay.cx), cy: jNum(lay.cy), r: jNum(lay.r), fill: 'none', stroke: '#FFFFFF', 'stroke-opacity': '.14'}, g);
  var B0 = 165, B1 = 255, T0 = 140, T1 = 40;
  jEl('path', {d: jArcDeg(lay.cx, lay.cy, lay.R, B0, B1, true), 'class': 'lvl-track sph-arc', 'stroke-width': jNum(sw)}, g);
  if (p.on && level > 0) jEl('path', {d: jArcDeg(lay.cx, lay.cy, lay.R, B0, B0 + (B1 - B0) * level, true), 'class': 'sph-fill', 'stroke-width': jNum(sw)}, g);
  var n = lay.r < 30 ? 14 : 22;
  for (var i = 0; i < n; i++) {
    var f = i / (n - 1), dp = jDegPt(lay.cx, lay.cy, lay.R, T0 - (T0 - T1) * f);
    jEl('circle', {cx: jNum(dp[0]), cy: jNum(dp[1]), r: jNum(sw * 0.62), fill: jCss(jLightHue(f, p.cold, p.warm)), opacity: p.on ? '.95' : '.8'}, g);
  }
  var kb = jDegPt(lay.cx, lay.cy, lay.R, B0 + (B1 - B0) * level), kt = jDegPt(lay.cx, lay.cy, lay.R, T0 - (T0 - T1) * temp);
  refs.knobB = jEl('circle', {cx: jNum(kb[0]), cy: jNum(kb[1]), r: jNum(sw * 1.55), 'class': 'sph-knob'}, g);
  refs.knobT = jEl('circle', {cx: jNum(kt[0]), cy: jNum(kt[1]), r: jNum(sw * 1.55), 'class': 'sph-knob'}, g);
  if (lay.led) { refs.diode = {}; jDiode(uid, g, {x: lay.led.x - 13, y: lay.led.y - 3.25, w: 26, h: 6.5}, !p.on, false, refs.diode); }
  refs.lay = lay; refs.hue = hue; refs.dark = DARK; refs.base = BASE; refs.sw = sw; refs.lt = lt;
  return g;
}
function jSpherePaint(p, refs){
  var level = p.dot_y === undefined ? 0 : (1 - p.dot_y), temp = p.dot_x === undefined ? 0.5 : p.dot_x;
  var lay = refs.lay, lv = p.on ? level : 0, lt = refs.lt;
  var hue = jLightHue(temp, p.cold, p.warm);
  var col = p.on ? jMix(refs.dark, hue, 0.18 + 0.82 * level) : jMix(refs.base, hue, lt ? 0.6 : 0.4);
  var stops = refs.gsb.querySelectorAll('stop');
  if (stops.length === 3) {
    stops[0].setAttribute('stop-color', jCss(jMix(col, [255,255,255], 0.25 * lv)));
    stops[1].setAttribute('stop-color', jCss(jMix(col, refs.dark, 0.25)));
    stops[2].setAttribute('stop-color', jCss(jMix(col, refs.dark, lt ? 0.6 : 0.78)));
  }
  var hstops = refs.gsh.querySelectorAll('stop');
  for (var h = 0; h < hstops.length; h++) hstops[h].setAttribute('stop-color', jCss(hue));
  if (hstops.length) hstops[0].setAttribute('stop-opacity', jNum(0.5 * lv));
  if (refs.sphere) refs.sphere.setAttribute('class', 'sphere' + (p.on ? ' on' : ''));
  refs.seams.setAttribute('stroke', jCss(jMix(col, refs.dark, 0.5)));
  refs.seams.setAttribute('stroke-opacity', p.on ? 0.45 : 0.3);
  var yaw = (temp - 0.5) * 3.2, pitch = -(level - 0.5) * 2.6;
  refs.seams.setAttribute('d', jSphereSeams(lay.cx, lay.cy, lay.r, yaw, pitch, Math.max(3, Math.min(8, Math.round(lay.r / 11)))));
  var B0 = 165, B1 = 255, T0 = 140, T1 = 40;
  var kb = jDegPt(lay.cx, lay.cy, lay.R, B0 + (B1 - B0) * level), kt = jDegPt(lay.cx, lay.cy, lay.R, T0 - (T0 - T1) * temp);
  if (refs.knobB) { refs.knobB.setAttribute('cx', jNum(kb[0])); refs.knobB.setAttribute('cy', jNum(kb[1])); }
  if (refs.knobT) { refs.knobT.setAttribute('cx', jNum(kt[0])); refs.knobT.setAttribute('cy', jNum(kt[1])); }
  if (refs.diode && refs.diode.main) jDiodeUpdate('', refs.diode, !p.on, false);
  if (refs.brightness) refs.brightness.textContent = (p.w < 260 ? p.short_min : p.short) || '';
  jCaptionUpdate(p, p.status || '', refs);
}
function artLight(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate(p, uid, art, refs);
  if (p.look !== 'classic') {
    var level = p.dot_y === undefined ? 0 : (1 - p.dot_y), temp = p.dot_x === undefined ? 0.5 : p.dot_x;
    jSphere(p, uid, art, refs, level, temp);
    jBrightness(p, art, refs);
    jCaption(p, art, p.status || '', refs);
  } else {
    var gid = 'jsc-' + p.slot;
    var defs = jEl('defs', {}, art);
    var lg = jEl('linearGradient', {id: gid, x1: '0', y1: '0', x2: '1', y2: '0'}, defs);
    jEl('stop', {offset: '0', 'stop-color': p.cold}, lg);
    jEl('stop', {offset: '1', 'stop-color': p.warm}, lg);
    jEl('rect', {width: p.w, height: p.h, fill: 'url(#' + gid + ')', opacity: p.on ? '1' : '.34'}, art);
    jEl('rect', {width: p.w, height: p.h, fill: jGrad(uid, 'dim'), opacity: p.on ? '1' : '.55'}, art);
    if (p.has_dot && p.dot_x !== undefined && p.dot_y !== undefined) {
      var dx = 16 + p.dot_x * (p.w - 32), dy = 16 + p.dot_y * (p.h - 32);
      jEl('line', {x1: jNum(dx), y1: 0, x2: jNum(dx), y2: p.h, stroke: '#FFF', 'stroke-width': 1, opacity: '.26'}, art);
      jEl('line', {x1: 0, y1: jNum(dy), x2: p.w, y2: jNum(dy), stroke: '#FFF', 'stroke-width': 1, opacity: '.26'}, art);
      var dg = jEl('g', {opacity: p.on ? '1' : '.55'}, art);
      jEl('circle', {cx: jNum(dx), cy: jNum(dy), r: 9.5, fill: p.color, stroke: '#FFF', 'stroke-width': 2.6}, dg);
      jEl('circle', {cx: jNum(dx), cy: jNum(dy), r: 9.5, fill: 'none', stroke: '#000', 'stroke-width': 1, opacity: '.22'}, dg);
    }
    jEl('rect', {x: 1, y: 1, width: p.w - 2, height: p.h - 2, rx: p.rx, 'class': 'rim' + (p.on ? ' on' : '')}, art);
    jIconC(p, uid, art, p.icon || 'strip', 25);
    if (!p.compact && p.h >= 117) {
      var label = p.w >= 260 ? p.short : p.short_min;
      if (label) jText(art, p.w - 20, 41, 'badge', label, {'text-anchor': 'end'});
    }
    jCaption(p, art, p.status || '', refs);
  }
  art._v2refs = refs;
  return art;
}
function updateLight(node, p){
  var refs = node._v2refs, uid = jsonUid();
  if (!jPlateUpdate(p, uid, refs)) return false;
  if (p.look === 'classic') return true;
  jSpherePaint(p, refs);
  jDot(node, p);
  return true;
}

/* ---------- термостат ---------- */
function jKnob(p, uid, parent, refs){
  var w = p.w, h = p.h, m = Math.min(w, h);
  var cx = w / 2, cy = h * 0.585, ra = 0.33 * m, rk = ra - 0.093 * m, tw = Math.max(4, 0.025 * m);
  var lo = p.scale_min, hi = p.scale_max, span = Math.max(hi - lo, 1e-6);
  function deg(v){ var f = (v - lo) / span; return 148 + Math.max(0, Math.min(1, f)) * 244; }
  var g = jEl('g', {'class': 'knob ' + (p.state || 'idle')}, parent);
  refs.knob = g; refs.geo = {cx: cx, cy: cy, ra: ra, rk: rk, tw: tw, lo: lo, hi: hi, span: span, m: m, numSize: Math.max(16, 0.114 * m)};
  var lab = Math.max(7, 0.034 * m), t0 = Math.ceil(lo), n2 = Math.floor(hi) - t0, every = n2 <= 40 ? 4 : 8;
  for (var v = t0; v <= Math.floor(hi); v++) {
    var a = deg(v), major = (v - t0) % every === 0;
    var p1 = jDegPt(cx, cy, ra + 0.025 * m, a), p2 = jDegPt(cx, cy, ra + (major ? 0.057 : 0.043) * m, a);
    jEl('line', {x1: jNum(p1[0]), y1: jNum(p1[1]), x2: jNum(p2[0]), y2: jNum(p2[1]),
                 'class': 'kt' + (major ? ' mj' : ''), 'stroke-width': jNum(major ? Math.max(1.5, 0.006 * m) : Math.max(1, 0.0036 * m))}, g);
    if (major) {
      var lp = jDegPt(cx, cy, ra + 0.025 * m + 0.071 * m + lab * 0.2, a);
      if (lp[1] - lab * 0.7 < 27) continue;
      var lt = jEl('text', {x: jNum(lp[0]), y: jNum(lp[1] + lab * 0.36), 'font-size': jNum(lab), 'text-anchor': 'middle', 'class': 'kl'}, g);
      lt.textContent = String(v);
    }
  }
  jEl('path', {d: jArc(cx, cy, ra, 148, 148 + 244), 'class': 'ktrack', 'stroke-width': jNum(tw)}, g);
  if (p.target_value !== null && p.target_value !== undefined) {
    var at = deg(p.target_value);
    refs.kfill = jEl('path', {d: jArc(cx, cy, ra, 148, at), 'class': 'kfill', 'stroke-width': jNum(tw)}, g);
    var dp = jDegPt(cx, cy, ra, at);
    refs.kdot = jEl('circle', {cx: jNum(dp[0]), cy: jNum(dp[1]), r: jNum(Math.max(4, 0.023 * m)), 'class': 'kdot', 'stroke-width': jNum(Math.max(1.5, 0.007 * m))}, g);
    var q1 = jDegPt(cx, cy, rk - 0.043 * m, at), q2 = jDegPt(cx, cy, rk - 0.011 * m, at);
    refs.kptr = jEl('line', {x1: jNum(q1[0]), y1: jNum(q1[1]), x2: jNum(q2[0]), y2: jNum(q2[1]), 'class': 'kptr', 'stroke-width': jNum(Math.max(2, 0.013 * m))}, g);
  }
  if (p.current_value !== null && p.current_value !== undefined) {
    var ac = deg(p.current_value);
    var c1 = jDegPt(cx, cy, ra - 0.025 * m, ac), c2 = jDegPt(cx, cy, ra + 0.061 * m, ac);
    jEl('line', {x1: jNum(c1[0]), y1: jNum(c1[1]), x2: jNum(c2[0]), y2: jNum(c2[1]), 'class': 'kcur-h', 'stroke-width': jNum(Math.max(4.5, 0.025 * m))}, g);
    jEl('line', {x1: jNum(c1[0]), y1: jNum(c1[1]), x2: jNum(c2[0]), y2: jNum(c2[1]), 'class': 'kcur', 'stroke-width': jNum(Math.max(2, 0.0114 * m))}, g);
  }
  jSoftRound(p, uid, g, cx, cy, rk, Math.max(2, 0.014 * m));
  var gid = uid + 'jsg-' + p.slot;
  var defs = jEl('defs', {}, g);
  jEl('path', {id: gid, d: jGear(cx, cy, rk, Math.max(0.5, 0.8 * m / 280), (p.form ? p.form.edge : 'teeth'))}, defs);
  function jUseG(fill){ var u = jEl('use', {}, g); u.setAttribute('href', '#' + gid); u.setAttributeNS('http://www.w3.org/1999/xlink', 'xlink:href', '#' + gid); if (fill) u.setAttribute('fill', fill); return u; }
  var u1 = jUseG(null); u1.setAttribute('class', 'kgear');
  var bevel = p.form ? p.form.bevel : 'round';
  if (bevel === 'round') jUseG(jGrad(uid, 'gl'));
  else if (bevel === 'sharp') { jUseG(jGrad(uid, 'bev')); jEl('circle', {cx: jNum(cx), cy: jNum(cy), r: jNum(rk * 0.8), 'class': 'kgear kface'}, g); }
  var numSize = Math.max(16, 0.114 * m);
  refs.knum = jEl('text', {x: jNum(cx), y: jNum(cy + numSize * 0.3), 'font-size': jNum(numSize), 'text-anchor': 'middle', 'class': 'knum'}, g);
  refs.knum.textContent = p.target_num || '--';
  refs.kdeg = jEl('text', {x: jNum(cx + (p.deg_dx || numSize * 0.3)), y: jNum(cy - numSize * 0.36), 'font-size': jNum(p.deg_size || Math.max(8, 0.046 * m)), 'class': 'knum kdeg'}, g);
  refs.kdeg.textContent = '°';
  refs.ksub = null;
  if (p.current) {
    var subSize = Math.max(8, 0.0375 * m);
    refs.ksub = jEl('text', {x: jNum(cx), y: jNum(cy + numSize * 0.3 + subSize * 1.45), 'font-size': jNum(subSize), 'text-anchor': 'middle', 'class': 'ksub'}, g);
    refs.ksub.textContent = v2Text('current_label','сейчас ') + p.current;
  }
  var tag = jEl('text', {x: jNum(w / 2), y: 20, 'class': 'tag', 'text-anchor': 'middle'}, parent);
  tag.textContent = String(p.title || '').toUpperCase();
  refs.mode = jEl('text', {x: jNum(w / 2), y: jNum(h - 16), 'class': 'dial-mode knob-mode ' + (p.state || 'idle'), 'text-anchor': 'middle'}, parent);
  refs.mode.textContent = p.status || '';
  return g;
}
function jKnobPaint(p, refs){
  var geo = refs.geo;
  function deg(v){ var f = (v - geo.lo) / geo.span; return 148 + Math.max(0, Math.min(1, f)) * 244; }
  if (refs.knob) refs.knob.setAttribute('class', 'knob ' + (p.state || 'idle'));
  if (p.target_value !== null && p.target_value !== undefined) {
    var at = deg(p.target_value);
    if (refs.kfill) refs.kfill.setAttribute('d', jArc(geo.cx, geo.cy, geo.ra, 148, at));
    if (refs.kdot) { var dp = jDegPt(geo.cx, geo.cy, geo.ra, at); refs.kdot.setAttribute('cx', jNum(dp[0])); refs.kdot.setAttribute('cy', jNum(dp[1])); }
    if (refs.kptr) { var q1 = jDegPt(geo.cx, geo.cy, geo.rk - 0.043 * geo.m, at), q2 = jDegPt(geo.cx, geo.cy, geo.rk - 0.011 * geo.m, at); refs.kptr.setAttribute('x1', jNum(q1[0])); refs.kptr.setAttribute('y1', jNum(q1[1])); refs.kptr.setAttribute('x2', jNum(q2[0])); refs.kptr.setAttribute('y2', jNum(q2[1])); }
  }
  if (refs.knum) refs.knum.textContent = p.target_num || '--';
  if (refs.kdeg) refs.kdeg.setAttribute('x', jNum(geo.cx + (p.deg_dx || geo.numSize * 0.3)));
  if (refs.ksub && p.current) refs.ksub.textContent = v2Text('current_label','сейчас ') + p.current;
  if (refs.mode) { refs.mode.textContent = p.status || ''; refs.mode.setAttribute('class', 'dial-mode knob-mode ' + (p.state || 'idle')); }
}
function artThermostat(p){
  var uid = jsonUid(), art = jEl('g'), refs = {};
  jPlate({w: p.w, h: p.h, rx: p.rx, compact: p.compact, on: false, form: p.form}, uid, art, refs);
  if (!p.compact && p.target_value !== null && p.target_value !== undefined) {
    jKnob(p, uid, art, refs);
  } else {
    jIconC(p, uid, art, p.icon || 'heat', 24);
    if (p.current && !p.compact) jText(art, p.w - 20, 41, 'badge', p.current, {'text-anchor': 'end'});
    if (!p.compact) jText(art, 20, p.h - 62, 'big', (p.target_num !== '--' ? p.target_num + '°' : '--'), {opacity: p.enabled === false ? '.5' : null});
    jCaption(p, art, p.status || '', refs);
  }
  art._v2refs = refs;
  return art;
}
function updateThermostat(node, p){
  var refs = node._v2refs, uid = jsonUid();
  if (!jPlateUpdate({w: p.w, h: p.h, rx: p.rx, compact: p.compact, on: false, form: p.form}, uid, refs)) return false;
  if (refs.knob) jKnobPaint(p, refs);
  jCaptionUpdate(p, p.status || '', refs);
  jDot(node, p);
  return true;
}

// The same trusted graphics macros drive both rendering paths. Only the
// presentation model crosses the wire. Keep the outer command node intact.
// Only generated fields are localized. Never walk free-form titles, events or tasks.
function localizedModel(p){
  if (!p.data_rev || typeof v2Lang !== 'function' || v2Lang() !== 'en') return p;
  var result = JSON.parse(JSON.stringify(p)), m = result.model;
  var words = {
    'пн':'Mon','вт':'Tue','ср':'Wed','чт':'Thu','пт':'Fri','сб':'Sat','вс':'Sun',
    'сегодня':'Today','завтра':'Tomorrow','вчера':'Yesterday',
    'мм':'mm','км/ч':'km/h','ч':'h','мин':'min','дождь через':'rain in',
    'норма':'normal','приемлемо':'fair','душно':'stuffy','проветрить':'ventilate'
  };
  var months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
  'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(' ').forEach(function(v,i){
    words[v]=words[v.slice(0,3)]=months[i];
  });
  words['май']='May'; words['сен']='Sep';
  function local(s){
    return typeof s !== 'string' ? s : s.replace(/дождь через|км\/ч|[а-яё]+/gi,function(x){
      return words[x.toLowerCase()] || x;
    });
  }
  if (p.type === 'clock' || p.type === 'forecast') {
    m.clock_date=local(m.clock_date);
    m.extra=local(m.extra);
    (m.days||[]).forEach(function(d){d.label=local(d.label);d.precip=local(d.precip);});
    (m.clock_fill||[]).forEach(function(r){
      if (r.role==='date'||r.role==='extra'||r.role==='metric') r.text=local(r.text);
    });
  }
  if (p.type === 'agenda' || p.type === 'today'){
    m.date=local(m.date); m.wd=local(m.wd);
    (m.events||m.rows||[]).forEach(function(r){
      if (r.kind==='day'||r.kind==='date') r.text=local(r.text);
      if (r.time==='весь день') r.time='All day';
    });
  }
  if (p.type === 'chart') (m.series||[]).forEach(function(s){
    s.unit=local(s.unit); s.word=local(s.word);
  });
  if (p.type === 'scenes' && !m.title) m.title='Scenes';
  if (p.type === 'list' && !m.status) m.status='Empty';
  if (p.type === 'valve' || p.type === 'tv'){
    var states={'Открыт':'Open','Закрыт':'Closed','Перекрыт':'Closed','Включён':'On','Выключен':'Off'};
    if (Object.prototype.hasOwnProperty.call(states,m.status)) m.status=states[m.status];
  }
  return result;
}
function controlArt(p){
  if (!p.model || !(p.model.w > 0 && p.model.h > 0) || typeof controlMarkup !== 'function') return null;
  if (p.type==='camera' && p.model.src && !/^cam\/[a-zA-Z0-9._%~-]+\.jpg\?t=\d+$/.test(p.model.src)) return null;
  var markup = controlMarkup(localizedModel(p));
  if (!markup || /\bNaN\b/.test(markup)) return null;
  var doc = new DOMParser().parseFromString('<g xmlns="'+JNS+'" xmlns:xlink="http://www.w3.org/1999/xlink">'+markup+'</g>','image/svg+xml');
  if (doc.documentElement.localName !== 'g' || doc.querySelector('parsererror')) return null;
  var art = document.importNode(doc.documentElement,true);
  if (typeof v2Lang === 'function' && v2Lang() === 'en') {
    var labels=art.querySelectorAll('text.acw-word,text.acd-now,text.fcp-dim,text.fcp-word,text.fcp-klab,text.dial-mode,text.knob-sub,text.tag,text.status');
    var terms={'КЛИМАТ':'CLIMATE','ФАНКОЙЛ':'FAN COIL','ТЕРМОСТАТ':'THERMOSTAT','холод':'cool',
      'тепло':'heat','нагрев':'heating','авто':'auto','А':'A','обдув':'fan','осушка':'dry',
      'Нет данных':'No data','Не греет':'Idle','Греет':'Heating','Выключен':'Off','Включён':'On',
      'выкл':'off','вкл':'on','Закрыто':'Closed','Открыто':'Open','пусто':'empty',
      'не задано поле camera':'Camera not configured'};
    for(var k=0;k<labels.length;k++){
      var el=labels[k], original=el.textContent;
      if (el.childElementCount) continue;
      var translated=Object.prototype.hasOwnProperty.call(terms,original) ? terms[original] :
        original.replace(/^сейчас(?= |$)/,'now').replace(/^Открыто (?=\d)/,'Open ');
      if(translated!==original) el.textContent=translated;
    }
  }
  if (p.data_rev && typeof v2Lang === 'function' && v2Lang() === 'en') {
    var more = art.querySelectorAll('.li-more');
    for (var i=0;i<more.length;i++) more[i].textContent=more[i].textContent.replace(/^ещё (\d+)…$/, '$1 more…');
    if (p.type==='chart' && (!p.model.series || !p.model.series.length || !p.model.series[0].geom)){
      var empty = art.querySelector('text.status');
      if (empty && empty.textContent==='нет истории') empty.textContent='No history';
    }
  }
  jZones(p,art);
  return art;
}
// Do not parse paths or rebind controls for a new reading on unchanged curves.
function chartReading(node,p){
  var was=node._v2json;
  if (!was || !p.data_rev || was.data_rev!==p.data_rev || was.uid!==p.uid ||
      was.scale!==p.scale || was.dark!==p.dark || was.slot!==p.slot ||
      JSON.stringify(was.form)!==JSON.stringify(p.form)) return false;
  var rows=localizedModel(p).model.series;
  var labels=node.querySelectorAll('text.badge,text.badge2'), words=node.querySelectorAll('text.zword');
  if (!rows || rows.length!==labels.length) return false;
  for (var i=0,j=0;i<rows.length;i++){
    var s=rows[i], label=labels[i], tail=label.lastChild;
    if (!tail || tail.nodeType!==3) return false;
    var value=(s.prefix?' ':'')+s.value+' '+s.unit;
    if (tail.nodeValue!==value) tail.nodeValue=value;
    if (s.word && s.has_value && !p.model.compact){
      if (!words[j]) return false;
      words[j].setAttribute('x',s.word_x);
      words[j++].textContent=s.word;
    }
  }
  jDot(node,p);
  return true;
}
var controlAdapter = {
  input:'json',create:controlArt,
  update:function(node,p,contract,source){
    if (p.type==='chart' && chartReading(node,p)) return true;
    var art = controlArt(p);
    if (art && !sceneBindings(p,source || node,art)) return false;
    if (!art) return false;
    var copy = node.cloneNode(false);
    while (art.firstChild) copy.appendChild(art.firstChild);
    jDot(copy,p);
    v2Paint(node,copy);
    node._v2dot = node.querySelector('.dot-off,.dot-warn');
    return true;
  }
};
function padJsonQuery(){
  return CONTROLS.renderer === 'v2' && CONTROLS.json ? '&json=1' : '';
}
function padRender(card,svg){
  card.innerHTML = svg;
  if (!padJsonQuery()) return;
  var node = card.querySelector('[data-art][data-v2json]');
  if (node) jsonUpgrade(node,false);
}

if (typeof v2Register === 'function') {
  v2Register('switch', {input: 'json', create: artSwitch, update: updateSwitch});
  v2Register('value', {input: 'json', create: artValue, update: updateValue});
  v2Register('header', {input: 'json', create: artHeader, update: updateHeader});
  v2Register('leak', {input: 'json', create: artLeak, update: updateLeak});
  v2Register('link', {input: 'json', create: artLink, update: updateStatic});
  v2Register('scene', {input: 'json', create: artScene, update: updateStatic});
  ['ac', 'fancoil', 'curtain', 'roller', 'chart', 'forecast', 'clock', 'camera', 'scenes', 'list', 'agenda', 'today', 'valve', 'tv'].forEach(function(kind){v2Register(kind,controlAdapter);});
  v2Register('dimmer', {input: 'json', create: artDimmer, update: updateDimmer});
  v2Register('light', {input: 'json', create: artLight, update: updateLight});
  v2Register('thermostat', {input: 'json', create: artThermostat, update: updateThermostat});
}
