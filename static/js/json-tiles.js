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
  scene: {offline: 1, stale: 1}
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
function jsonAdapter(p){
  var a = p && v2Adapters[p.type];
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
function jsonUpgrade(node, rebind){
  var p = jsonParse(node.getAttribute('data-v2json'));
  if (!p) { jsonFallback('data'); return false; }
  var art;
  try { art = jsonMake(p); } catch(e) { art = null; }
  if (!art) { jsonFallback('create'); return false; }
  jsonReplace(node, art, rebind);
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
    jsonTime(t0);
    return node;
  },
  update: function(dst, src){
    var t0 = jsonPerf();
    var p = jsonParse(src.getAttribute('data-v2json')), adapter = jsonAdapter(p);
    if (!adapter) {
      dst._v2json = null;
      dst.removeAttribute('data-v2mode');
      v2Paint(dst, src);
      jsonTime(t0);
      return true;
    }
    var was = dst._v2json;
    v2Attrs(dst, src);
    if (was && was.type === p.type && dst._v2sig === jsonSig(p)) {
      var ok = false;
      try { ok = adapter.update(dst, p, v2Contract()); } catch(e) { ok = false; }
      if (ok) {
        dst._v2json = p;
        dst.setAttribute('data-v2mode', 'json');
        v2JsonStats.update++;
        jsonTime(t0);
        return true;
      }
    }
    if (jsonUpgrade(dst, true)) { v2JsonStats.rebuild++; jsonTime(t0); return true; }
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
if (typeof v2Register === 'function') {
  v2Register('switch', {input: 'json', create: artSwitch, update: updateSwitch});
  v2Register('value', {input: 'json', create: artValue, update: updateValue});
  v2Register('header', {input: 'json', create: artHeader, update: updateHeader});
  v2Register('leak', {input: 'json', create: artLeak, update: updateLeak});
  v2Register('link', {input: 'json', create: artLink, update: updateStatic});
  v2Register('scene', {input: 'json', create: artScene, update: updateStatic});
}
