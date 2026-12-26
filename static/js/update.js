/* wb-svg-panel: обновление панели: запросы, голова, точечная замена, ждущий запрос, запуск.
   Часть скриптов страницы панели (templates/wrapper.html), с 1.45 -
   отдельными файлами. Порядок подключения важен: это обычные скрипты
   с общими глобальными именами, без модулей и сборки (старые планшеты).
   Код, который выполняется сразу при загрузке, может звать только
   функции из этого и предыдущих файлов - проверяет tests/js_check.py. */
/* ---------- обновление ---------- */
/* Ответы приходят не в том порядке, в каком ушли запросы. Фоновое
   обновление и запрос после нажатия на заголовок идут параллельно, и если
   фоновое ушло до нажатия со старой свёрткой, а вернулось после, оно
   перерисовывало панель обратно. Поэтому у каждого запроса номер, и ответ
   старее показанного выбрасывается, а ответ на запрос с другой свёрткой
   или числом колонок - тоже. */
var startupScrollDone = false;
var reqSeq = 0, shownSeq = 0, pendingSvg = null, inflight = 0, lastReqAt = 0;

/* Последние картинки по состоянию свёртки: повторно раскрытый раздел
   показывается из памяти мгновенно, а свежие данные догоняют. Держим
   немного - это по одной на раздел гармошки плюс пара вариантов колонок. */
var svgCache = {}, cacheKeys = [], CACHE_MAX = 16;
// V2: готовим только неизменяемые исходные фрагменты. Живые узлы с жестами,
// временной позицией штор и оптимистическими значениями не сохраняем.
var tabPrepare = !/[?&]tabcache=0(?:&|$)/.test(location.search);
var readyTabs = [], readyCount = 0, preparing = [], prepareTimer = false;
function fastTabs(){
  return tabPrepare && CONTROLS.renderer === 'v2' && SECT_MODE === 'tabs' && TEXT_PARTS && !!XP;
}
function forgetTab(q){
  for (var i = 0; i < readyTabs.length; i++) {
    if (readyTabs[i].q !== q) continue;
    readyCount -= readyTabs[i].count;
    readyTabs.splice(i, 1);
    break;
  }
}
function queueTab(q){
  if (!fastTabs() || !svgCache[q] || preparing.indexOf(q) >= 0) return;
  preparing.push(q);
  if (preparing.length > 4) preparing.shift();
  scheduleTab();
}
function scheduleTab(){
  if (prepareTimer || !preparing.length) return;
  prepareTimer = true;
  if (window.requestIdleCallback) window.requestIdleCallback(prepareTab);
  else setTimeout(prepareTab, 100);
}
function prepareTab(){
  prepareTimer = false;
  if (!fastTabs() || document.hidden || panelBlocked) { preparing = []; return; }
  if (fingerHeld() || scrolling()) {
    prepareTimer = true;
    setTimeout(prepareTab, 300);
    return;
  }
  var q = preparing.shift(), hit = svgCache[q];
  scheduleTab();
  if (!hit || q === Q() || hit.svg.length > 500000 || hit.svg.indexOf('data-art="camera"') >= 0) return;
  for (var i = 0; i < readyTabs.length; i++) if (readyTabs[i].q === q) return;
  // XML в отдельном документе не запускает загрузку картинок и камер.
  var at = hit.svg.indexOf(MAIN_MARK);
  if (at <= 0) return;
  var strs = splitMain(hit.svg, at);
  if (!strs || !strs.length) return;
  var nodes = parseParts(strs, null);
  if (!nodes) return;
  var n = nodes[0].ownerDocument.getElementsByTagName('*').length;
  if (n > 4000) return;
  // Каждый подготовленный узел используется один раз. В кэш после
  // показа никогда не возвращается DOM с изменениями пользователя.
  var group = document.createElementNS(SVG_NS, 'g');
  group.setAttribute('data-main','1');
  for (var j = 0; j < nodes.length; j++) {
    try { nodes[j] = v2Create(nodes[j]); }
    catch (e) { return; } // Основной показ сам включит резервный режим.
    group.appendChild(nodes[j]);
    bind(nodes[j], true);
  }
  n = group.getElementsByTagName('*').length;
  if (n > 4000) return;
  while (readyTabs.length >= 3 || readyCount + n > 4000) forgetTab(readyTabs[0].q);
  readyCount += n;
  readyTabs.push({q:q, svg:hit.svg, strs:strs, group:group, count:n});
}
function remember(q, svg, frame){
  if (svgCache[q] && svgCache[q].svg !== svg) forgetTab(q);
  var i = cacheKeys.indexOf(q);
  if (i >= 0) cacheKeys.splice(i,1);
  cacheKeys.push(q);
  svgCache[q] = {svg:svg, at:Date.now(), frame:frame};
  var chars = 0;
  for (i=0;i<cacheKeys.length;i++) chars += svgCache[cacheKeys[i]].svg.length;
  while (cacheKeys.length > CACHE_MAX || (cacheKeys.length > 1 && chars > 2000000)) {
    var first = cacheKeys.shift();
    chars -= svgCache[first].svg.length;
    forgetTab(first);
    delete svgCache[first];
  }
}

/* ---------- точечная замена ----------
   В документ попадают только те плитки, что изменились. Остальные узлы
   остаются прежними - с их обработчиками, нажатием, которое сейчас идёт,
   и ссылками, которые держат пульты. Раньше innerHTML менял всю панель:
   полторы сотни килобайт разметки и обработчики заново на каждую плитку
   раз в десять секунд.

   Сравниваются дети главной группы: заголовки разделов, чипы, плитки,
   часы в шапке - каждый своей строкой. Голова (стили, заготовки, ширина) -
   отдельно: поменялась она - панель заменяется целиком.

   С 1.48 строки частей режутся прямо из текста ответа, без разбора всей
   картинки: на старом планшете разбор 380 КБ разметки и сборка строк
   обратно стоили полсекунды на каждом обновлении. Разбираются только
   изменившиеся части - одним маленьким документом. */
var XP = window.DOMParser ? new DOMParser() : null;
var XS = window.XMLSerializer ? new XMLSerializer() : null;
var shownHead = null, shownParts = null, shownSvg = null, patchWhy = '', perfMerged = 0;
/* Части - куски текста ответа (TEXT_PARTS) или, если резка однажды не
   сошлась с разбором браузера, сериализованные узлы, как до 1.48. */
var TEXT_PARTS = true;
var SVG_NS = 'http://www.w3.org/2000/svg';
var PART_OPEN = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">';
/* Плитки с мгновенным откликом: индекс -> до какого времени не трогать.
   Пока прибор не ответил, сервер присылает плитку в прежнем виде, и без
   этого рамка мигнула бы обратно на первом же ответе. */
var holds = {}, HOLD_MS = 8000;

function kids(node){
  var out = [];
  for (var c = node.firstChild; c; c = c.nextSibling)
    if (c.nodeType === 1) out.push(c);
  return out;
}
function nextEl(n){
  for (n = n.nextSibling; n && n.nodeType !== 1; n = n.nextSibling) {}
  return n;
}
function mainOf(svgEl){
  var k = kids(svgEl);
  return k.length ? k[k.length - 1] : null;
}
function headOf(svgEl){
  var k = kids(svgEl), s = '';
  for (var i = 0; i < k.length - 1; i++) s += XS.serializeToString(k[i]);
  var a = ['width', 'class', 'style'];
  for (var j = 0; j < a.length; j++) s += '|' + (svgEl.getAttribute(a[j]) || '');
  return s;
}
/* Голова без высоты корня (1.47): свернули раздел - панель стала ниже, но
   стили и заготовки те же, и менять её целиком незачем. Высоту новой
   картинки patch() переносит на показанную. */
function headKey(raw){
  return raw.replace(/<svg\b[^>]*>/, function(tag){
    return tag.replace(/ height="[^"]*"/, '').replace(/ viewBox="[^"]*"/, '');
  });
}
/* Высота и viewBox новой картинки - на показанную. */
function sizeTo(cur, h, vb){
  if (h !== null && cur.getAttribute('height') !== h) cur.setAttribute('height', h);
  if (vb !== null && cur.getAttribute('viewBox') !== vb) cur.setAttribute('viewBox', vb);
}
function sizeOfHead(headRaw){
  var tag = (headRaw.match(/<svg\b[^>]*>/) || [''])[0];
  var h = tag.match(/ height="([^"]*)"/), vb = tag.match(/ viewBox="([^"]*)"/);
  return {h: h ? h[1] : null, vb: vb ? vb[1] : null};
}
function partsOf(g){
  var k = kids(g), out = [];
  for (var i = 0; i < k.length; i++) out.push(XS.serializeToString(k[i]));
  return out;
}
/* Дети главной группы - кусками текста. Разметку пишет наш шаблон:
   угловые скобки в значениях атрибутов экранированы, поэтому хватает
   поиска «<» и «>». null - что-то непонятное, тогда разбираем целиком. */
function splitMain(t, at){
  var i = t.indexOf('>', at) + 1, depth = 0, start = 0, out = [];
  if (i <= 0) return null;
  for (;;) {
    var lt = t.indexOf('<', i);
    if (lt < 0) return null;
    var c = t.charAt(lt + 1);
    if (c === '!') {
      var close = t.substr(lt, 4) === '<!--' ? '-->' : t.substr(lt, 9) === '<![CDATA[' ? ']]>' : null;
      if (!close) return null;
      var ce = t.indexOf(close, lt);
      if (ce < 0) return null;
      i = ce + close.length;
      continue;
    }
    var gt = t.indexOf('>', lt);
    if (gt < 0) return null;
    if (c === '/') {
      if (depth === 0) return out;            // </g> главной группы
      if (--depth === 0) out.push(t.slice(start, gt + 1));
    } else if (c === '?') {
      return null;
    } else if (t.charAt(gt - 1) === '/') {
      if (depth === 0) out.push(t.slice(lt, gt + 1));
    } else {
      if (depth === 0) start = lt;
      depth++;
    }
    i = gt + 1;
  }
}
/* Несколько частей - одним маленьким документом. Сначала разбором HTML
   прямо в контексте главной группы (createContextualFragment, 1.48): узлы
   сразу в этом документе, копировать их importNode не нужно - вдвое
   быстрее. Не вышло (старый браузер, не те узлы) - разбором XML. */
var HTML_PARTS = !!(document.createRange && window.Range && Range.prototype.createContextualFragment);
function parseParts(list, cg){
  if (!list.length) return [];
  if (HTML_PARTS && cg) {
    try {
      var r = document.createRange();
      r.selectNodeContents(cg);
      var got = kids(r.createContextualFragment(list.join('')));
      if (got.length === list.length && got[0].namespaceURI === SVG_NS) { got.local = true; return got; }
    } catch (e) {}
    HTML_PARTS = false;
  }
  var doc = XP.parseFromString(PART_OPEN + list.join('') + '</svg>', 'image/svg+xml');
  if (!doc || !doc.documentElement || doc.getElementsByTagName('parsererror').length) return null;
  var k = kids(doc.documentElement);
  return k.length === list.length ? k : null;
}
function parseSvg(svg){
  if (!XP || !XS) return null;
  var doc = XP.parseFromString(svg, 'image/svg+xml');
  if (!doc || !doc.documentElement || doc.getElementsByTagName('parsererror').length)
    return null;
  return doc.documentElement;
}
function hold(node){
  var g = host.querySelector('svg') ? mainOf(host.querySelector('svg')) : null;
  if (!g) return;
  var k = kids(g);
  for (var n = node; n && n !== g; n = n.parentNode) {
    var i = k.indexOf(n);
    if (i >= 0) {
      var until = holds[i] = Date.now() + HOLD_MS;
      // При неизменном факте long poll может больше не прислать кадр.
      if (/^(roller|curtain)$/.test(node.getAttribute('data-pad'))) {
        setTimeout(function(){
          if (host.contains(node) && holds[i] === until) redraw(node);
        }, HOLD_MS + 1);
      }
      return;
    }
  }
}

/* Вернуть часть к тому, что знает сервер (1.53): страница сама
   перерисовала плитку (живая плитка), а жест отменили. Строку части
   забываем - следующий ответ заменит её, даже если он тот же. */
function redraw(node){
  var g = host.querySelector('svg') ? mainOf(host.querySelector('svg')) : null;
  if (!g || !shownParts) return;
  var k = kids(g);
  for (var n = node; n && n !== g; n = n.parentNode) {
    var i = k.indexOf(n);
    if (i >= 0) { shownParts[i] = ''; delete holds[i]; shownSvg = null; refresh(true); return; }
  }
}

/* Свести новые части (strs) с показанными. Одинаковые узлы остаются на
   месте, новые вставляются, пропавшие удаляются. Число частей то же -
   сравниваем по местам; другое (раздел свернули, чип появился, 1.47) -
   ищем совпадение недалеко вперёд: порядок почти всегда тот же.
   Плитку с мгновенным откликом, которую прибор так и не подтвердил,
   возвращаем к тому, что знает сервер. nodesFor(индексы) - узлы для
   новых частей; null - не вышло, нужна полная замена. */
var MERGE_LOOK = 12;
function sync(strs, nodesFor, cg){
  var ck = kids(cg), now = Date.now(), plan = [], need = [], j = 0;
  var same = strs.length === ck.length;
  for (var i = 0; i < strs.length; i++) {
    var at = -1;
    if (same) {
      if (strs[i] === shownParts[i] && !(holds[i] && holds[i] <= now)) at = i;
    } else {
      for (var m = j; m < Math.min(ck.length, j + MERGE_LOOK); m++)
        if (shownParts[m] === strs[i] && !(holds[m] && holds[m] <= now)) { at = m; break; }
      if (at >= 0) j = at + 1;
    }
    plan.push(at);
    if (at < 0) need.push(i);
  }
  if (!need.length && same) { shownParts = strs; return true; }
  var fresh = nodesFor(need);
  if (!fresh) return false;
  if (CONTROLS.renderer === 'v2' && same) {
    var replacements = [];
    replacements.local = fresh.local;
    for (var v = 0; v < need.length; v++) {
      var index = need[v];
      if (v2Update(ck[index], fresh[v])) {
        plan[index] = index;
        delete holds[index];
      } else replacements.push(fresh[v]);
    }
    fresh = replacements;
  }
  var kept = {}, newHolds = {}, f = 0, added = [];
  for (var p = 0; p < plan.length; p++) if (plan[p] >= 0) kept[plan[p]] = true;
  for (var r = 0; r < ck.length; r++) if (!kept[r]) cg.removeChild(ck[r]);
  var cursor = kids(cg)[0] || null;
  for (var q = 0; q < plan.length; q++) {
    if (plan[q] >= 0) {
      if (holds[plan[q]]) newHolds[q] = holds[plan[q]];
      cursor = nextEl(ck[plan[q]]);
    } else {
      var next = fresh[f++];
      // createContextualFragment уже дал локальный SVG. Не копируем его повторно.
      var adapter = CONTROLS.renderer === 'v2' ? v2Adapter(next) : null;
      var node = adapter && adapter !== v2Svg ? adapter.create(next) :
        (fresh.local ? next : document.importNode(next, true));
      cg.insertBefore(node, cursor);
      added.push(node);
    }
  }
  shownParts = strs;
  holds = newHolds;
  if (!same) perfMerged++;
  for (var b = 0; b < added.length; b++) bind(added[b], true);
  if (added.length) bindPanel();
  return true;
}

/* Без разбора всей картинки - по тексту (1.48). false - не вышло. */
function patchText(svg, at, headRaw, switching){
  var cur = host.querySelector('svg');
  patchWhy = !cur || !shownParts ? 'первая' : '';
  if (patchWhy) return false;
  if (headKey(headRaw) !== shownHead) { patchWhy = 'голова'; return false; }
  var cg = mainOf(cur);
  if (!cg) { patchWhy = 'нет группы'; return false; }
  if (kids(cg).length !== shownParts.length) { patchWhy = 'раскладка'; return false; }
  var prepared = null, tp = PERF ? perfNow() : 0;
  if (switching && fastTabs() && svg !== shownSvg && cg.attributes.length === 1 &&
      cg.getAttribute('data-main') === '1') {
    for (var z = 0; z < readyTabs.length; z++)
      if (readyTabs[z].svg === svg) { prepared = readyTabs[z]; break; }
  }
  var strs = prepared ? prepared.strs : splitMain(svg, at);
  if (PERF) perfParse += perfNow() - tp;
  if (!strs) { patchWhy = 'не разрезать'; return false; }
  if (prepared) {
    // Только переход из кэша. Обратная связь от устройств продолжает
    // обновлять отдельные узлы. Активные жесты сюда не допускаются.
    forgetTab(prepared.q);
    cur.replaceChild(prepared.group,cg);
    shownParts = strs;
    holds = {};
    var dims = sizeOfHead(headRaw);
    sizeTo(cur,dims.h,dims.vb);
    bindPanel();
    if (PERF && perfTab) perfTab.ready = true;
    return true;
  }
  var ok = sync(strs, function(need){
    var start = PERF ? perfNow() : 0, list = [];
    for (var i = 0; i < need.length; i++) list.push(strs[need[i]]);
    var nodes = parseParts(list, cg);
    if (PERF) perfParse += perfNow() - start;
    return nodes;
  }, cg);
  if (!ok) { patchWhy = 'не разобрать часть'; return false; }
  var sz = sizeOfHead(headRaw);
  sizeTo(cur, sz.h, sz.vb);
  return true;
}

/* По разобранной картинке - когда резка текста не годится. */
function patch(root, headRaw){
  var cur = host.querySelector('svg');
  patchWhy = !cur ? 'первая' : !root ? 'не разобрать' : !shownParts ? 'первая' : '';
  if (patchWhy) return false;
  // Голову сравниваем исходным текстом, а не разобранной и собранной
  // заново: 60 КБ стилей сериализовались на каждом обновлении (1.45).
  var head = headKey(headRaw || headOf(root));
  if (head !== shownHead) { patchWhy = 'голова'; return false; }
  var ng = mainOf(root), cg = mainOf(cur);
  if (!ng || !cg) { patchWhy = 'нет группы'; return false; }
  if (kids(cg).length !== shownParts.length) { patchWhy = 'раскладка'; return false; }
  var nk = kids(ng), strs = [];
  for (var i = 0; i < nk.length; i++) strs.push(XS.serializeToString(nk[i]));
  sync(strs, function(need){
    var out = [];
    for (var n = 0; n < need.length; n++) out.push(nk[need[n]]);
    return out;
  }, cg);
  sizeTo(cur, root.getAttribute('height'), root.getAttribute('viewBox'));
  return true;
}

function full(svg, root, headRaw, at){
  if (root) {
    shownHead = headKey(headRaw || headOf(root));
    var g = mainOf(root), strs = TEXT_PARTS && at > 0 ? splitMain(svg, at) : null;
    // Резка текста должна давать те же части, что и разбор браузера;
    // не сошлось хоть раз - дальше по-старому, через разбор.
    if (strs && strs.length !== kids(g).length) strs = null;
    if (!strs) TEXT_PARTS = false;
    shownParts = strs || partsOf(g);
    holds = {};
    var node = CONTROLS.renderer === 'v2' ? v2Panel(root) : document.importNode(root, true);
    while (host.firstChild) host.removeChild(host.firstChild);
    host.appendChild(node);
  } else {
    // Разобрать как XML не вышло - вставляем по-старому, без точечных
    // замен в дальнейшем, пока не придёт разбираемая картинка.
    if (localFrames()) throw Error('V2 XML');
    shownHead = shownParts = null;
    host.innerHTML = svg;
  }
  bind();
}

/* Пока панель листают, обновление ждёт (1.48): на старом планшете
   вставка посреди прокрутки - лишний рывок. */
var SCROLL_QUIET = 400;
function scrolling(){ return Date.now() - lastScroll < SCROLL_QUIET; }

function applySvg(svg, seq, fresh){
  if (CONTROLS.renderer !== 'v2') return paintPanel(svg,seq,fresh);
  try { return paintPanel(svg,seq,fresh); }
  catch (error) {
    // Только повторный показ. Не повторяем запросы управления.
    var back = new URL(location.href);
    if (localFrames()) {
      back.searchParams.set('renderer','v2');
      back.searchParams.set('frames','0');
    } else back.searchParams.set('renderer','v1');
    back.searchParams.set('fallback','render');
    location.replace(back.href);
  }
}
function paintPanel(svg, seq, fresh){
  if (panelIncompatible || seq < shownSeq || seq < connectionSeq) return;
  if (fingerHeld() || scrolling()) {
    if (!pendingSvg || seq > pendingSvg.seq) pendingSvg = {svg: svg, seq: seq, fresh: fresh};
    if (!fingerHeld()) setTimeout(flushPending, SCROLL_QUIET + 50);
    return;
  }
  pendingSvg = null;
  // Ровно та же картинка - разбирать и сравнивать нечего (если нет плиток,
  // ждущих подтверждения прибора: их надо вернуть к серверному виду).
  var holding = false;
  for (var h in holds) if (holds.hasOwnProperty(h)) { holding = true; break; }
  if (svg === shownSvg && !holding && host.querySelector('svg')) {
    shownSeq = seq;
    if (PERF) perfTabDone(seq, 0);
    if (fresh) connectionState('', seq);
    if (fresh && SECT_MODE === 'tabs' && !warmLayout) warmTabs(svg);
    host.classList.remove('wait'); err.style.display = 'none';
    return;
  }
  var t0 = PERF ? perfNow() : 0;
  if (PERF) perfBeginDom();
  var at = svg.indexOf(MAIN_MARK), headRaw = at > 0 ? svg.slice(0, at) : null;
  var root = null, patched = false;
  if (TEXT_PARTS && headRaw && XP) patched = patchText(svg, at, headRaw, !fresh && !holding);
  if (!patched) {
    var parseStart = PERF ? perfNow() : 0;
    root = parseSvg(svg);
    if (PERF) perfParse += perfNow() - parseStart;
    // Текст не разрезался или часть не разобралась - дальше через разбор
    // всей картинки. Другая голова или раскладка - сразу целиком.
    var cut = patchWhy === 'не разрезать' || patchWhy === 'не разобрать часть';
    if (cut) TEXT_PARTS = false;
    if (cut || !TEXT_PARTS || !headRaw) patched = patch(root, headRaw);
    if (!patched) {
      if (!root || root.localName !== 'svg') throw new Error('Некорректная панель');
      full(svg, root, headRaw, at);
    }
  }
  shownSeq = seq;
  shownSvg = svg;
  if (fresh) connectionState('', seq);
  document.body.classList.remove('panel-starting');
  if (!DEMO && !layoutWidth) navScale();
  if (!startupScrollDone) {
    startupScrollDone = true;
    try {
      var savedY = sessionStorage.getItem('wb-panel-scroll:' + NAME);
      sessionStorage.removeItem('wb-panel-scroll:' + NAME);
      if (savedY !== null) window.scrollTo(0, +savedY || 0);
    } catch(e) {}
  }
  // Облегчённо: вращение вентиляторов и круги на воде стоят на месте.
  var shown = host.querySelector('svg');
  if (LITE && shown && shown.pauseAnimations) shown.pauseAnimations();
  pageBg(root);
  dockBar(patched && fastTabs());
  host.dispatchEvent(new Event('panelbound'));
  if (SECT_MODE === 'tabs' && fresh) warmTabs(svg);
  glassScroll();
  if (PERF) {
    var elapsed = perfNow() - t0;
    perfEndDom(elapsed); perfApply(elapsed, patched, svg.length); perfTabDone(seq, elapsed);
  }
  if (!DEMO) setTimeout(navScale, 0);
  host.classList.remove('wait');
  err.style.display = 'none';
  if (AUTO_PAD) {
    var want = AUTO_PAD; AUTO_PAD = '';
    setTimeout(function(){
      var n = host.querySelector('[data-pad="' + want + '"]');
      if (n) openPad(n);
    }, 60);
  }
}
function flushPending(){
  if (!pendingSvg || fingerHeld()) return;
  if (scrolling()) { setTimeout(flushPending, SCROLL_QUIET + 50); return; }
  var p = pendingSvg; pendingSvg = null;
  applySvg(p.svg, p.seq, p.fresh);
}

/* Версия состояния, которую видела страница. Её отдаёт сервер в
   X-Panel-Version, и ждущий запрос держится открытым, пока она не
   изменится. Нет заголовка - старый сервер, работаем опросом. */
var VER = null, LIVE = true;
var connectionReason = '', connectionSeq = 0;
var connectionLabel = null;
function connLabel(){
  if (connectionReason === 'auth') return v2Text('auth', 'Требуется вход');
  if (connectionReason) return v2Text('conn_stale', 'Нет связи · данные устарели');
  if (panelIncompatible) return v2Text('incompatible', 'Для управления обновите панель');
  if (appReload) return v2Text('update_available', 'Доступна новая версия панели');
  return '';
}
function connectionState(reason, seq){
  if (seq && seq < connectionSeq) return;
  if (seq) connectionSeq = seq;
  connectionReason = reason || '';
  var blocked = !!connectionReason || panelIncompatible;
  if (blocked && !panelBlocked) {
    commandEpoch++;
    if (localFrames()) resetFrames();
  }
  panelBlocked = blocked;
  document.body.classList.toggle('panel-offline', blocked);
  var box = document.getElementById('connection');
  var label = connLabel();
  var stateKey = label + '|' + appReload;
  if (connectionLabel === stateKey) return;
  connectionLabel = stateKey;
  box.textContent = label;
  box.style.display = (blocked || appReload) ? 'block' : 'none';
  if (appReload || connectionReason === 'auth') {
    var button = document.createElement('button');
    button.textContent = appReload ? v2Text('reload_panel', 'Обновить панель') : v2Text('login', 'Войти');
    button.onclick = function(){
      try { sessionStorage.setItem('wb-panel-scroll:' + NAME, String(window.pageYOffset || 0)); } catch(e) {}
      location.reload();
    };
    box.appendChild(button);
  }
}
function responseError(r){
  var e = new Error('HTTP ' + r.status);
  e.auth = r.status === 401 || r.status === 403 || r.redirected;
  return e;
}
function connectionError(e, seq){
  if (e && e.app) return;
  if (e && e.invalidFrame && ++badFrames >= 2 && localFrames()) {
    // Повторный отказ даже без базы: перезагрузка без нового транспорта.
    var back = new URL(location.href);
    back.searchParams.set('frames','0');
    location.replace(back.href);
  }
  connectionState(e && e.auth ? 'auth' : 'stale', seq);
  host.classList.remove('wait');
}
function checkApp(r){
  var get = function(name){ return r.headers && r.headers.get ? r.headers.get(name) : null; };
  var protocol = get('X-Panel-Protocol'), client = get('X-Panel-Client'), app = get('X-Panel-App');
  // A legacy server cannot declare compatibility: require an explicit update.
  panelIncompatible = protocol ? protocol !== PROTOCOL : !!(app && APP && app !== APP);
  appReload = panelIncompatible || !!(client && client !== CLIENT);
  connectionState(connectionReason);
  if (panelIncompatible) {
    var e = new Error('Несовместимая версия панели'); e.app = true; throw e;
  }
}
function noteVersion(r){
  checkApp(r);
  var v = r.headers && r.headers.get ? r.headers.get('X-Panel-Version') : null;
  if (v === null || v === undefined || v === '') { LIVE = false; return; }
  VER = parseInt(v, 10);
}
function completeSvg(t){
  if (!/^\s*(?:<\?xml[^>]*>\s*)?<svg\b/.test(t) || !/<\/svg>\s*$/.test(t))
    throw new Error('Неполная панель');
  return t;
}
var lastFrame = null, blockMark = '<g data-art="';
// Один запрос владеет своей базой, в том числе при переходе A → B → A.
// Разбор ответа не меняет ни видимую версию, ни кэш другой вкладки.
var frameEpoch = 0, acceptedFrame = 0, frameSession = '', badFrames = 0;
function localFrames(){
  return CONTROLS.renderer === 'v2' && CONTROLS.json && CONTROLS.frames;
}
function resetFrames(){
  frameEpoch++;
  HEAD = lastFrame = VER = pendingSvg = null;
  svgCache = {}; cacheKeys = []; readyTabs = []; preparing = []; readyCount = 0;
  warmLayout = '';
}
function frameRequest(q){
  var hit = svgCache[q], old = hit && hit.frame;
  return {q:q, epoch:frameEpoch, generation:tabGeneration, head:HEAD,
          old:old, key:old && old.mark === (HEAD && HEAD.mark) ? old.key : null};
}
function outdated(req, seq){
  return localFrames() && (req.epoch !== frameEpoch || req.generation !== tabGeneration ||
    req.q !== Q() || seq < acceptedFrame || seq < connectionSeq);
}
function acceptFrame(req, seq){
  if (!localFrames()) return;
  noteVersion(req.response);
  if (req.frame) {
    if (frameSession && frameSession !== req.frame.session) {
      resetFrames();
      commandEpoch++;
    }
    frameSession = req.frame.session;
    HEAD = req.frame.head;
    badFrames = 0;
  }
  acceptedFrame = seq;
}
function decodePanel(text, r, req){
  var start = PERF ? perfNow() : 0, p = JSON.parse(text), old = req.old;
  var mark = r.headers.get('X-Panel-Head'), height = r.headers.get('X-Panel-Height');
  var head = p.head ? {mark:mark, text:p.head} : req.head;
  var full = p.kind === 'snapshot';
  if (p.v !== 1 || p.panel !== NAME || !p.session || !p.frame || !p.revision || !head || !mark ||
      head.mark !== mark || (!full && (['update','keepalive'].indexOf(p.kind)<0 ||
      !old || !req.key || req.key !== p.base || old.revision !== p.revision)))
    throw Error('Нет базы JSON');
  var parts = p.parts || (!full && old.parts), order = p.order || (!full && old.order);
  if (!Array.isArray(order) || !Array.isArray(parts) || parts.length !== order.length+1 ||
      !p.changes || (!full && p.order && p.order.join(',') !== old.order.join(',')))
    throw Error('Раскладка JSON');
  var slots = Object.create(null), body = [parts[0]], n = 0;
  for (var i=0; i<order.length; i++) {
    var k = order[i], item = p.changes[k];
    if (!/^t[0-9]+$/.test(k) || slots[k]) throw Error('Позиция JSON');
    if (item) {
      if (!item[1] || item[1].slot !== k || item[1].v !== 1 ||
          item[0].indexOf('<g data-art="'+item[1].type+'" ') !== 0) throw Error('Плитка JSON');
      slots[k] = item[0]+" data-v2json='"+JSON.stringify(item[1]).replace(/&/g,'&amp;')
        .replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/'/g,'&#39;')+"'>";
      n++;
    } else if (!full && old.slots[k]) slots[k] = old.slots[k];
    else throw Error('Пропущена плитка JSON');
    body.push(slots[k],parts[i+1]);
  }
  if (n !== Object.keys(p.changes).length) throw Error('Лишняя плитка JSON');
  var svg = completeSvg((height ? withHeight(head.text,height) : head.text)+body.join(''));
  req.frame = {key:p.frame, session:p.session, mark:mark, head:head, revision:p.revision,
               parts:parts, order:order, slots:slots};
  if (PERF) {
    if (!full) perfS.deltas++;
    perfAdd(perfS.decode,perfNow()-start);
  }
  return svg;
}
function frameBase(){
  if (localFrames()) return frameRequest(Q());
  return CONTROLS.renderer === 'v2' && HEAD ? lastFrame : null;
}
function svgUrl(q, extra, base){
  // have= - отпечаток головы (стили и заготовки), что уже есть у страницы:
  // совпадёт - сервер пришлёт только главную группу (1.45)
  // JSON artwork and slot-bound control references travel together.
  return NAME + '.svg' + q + (q ? '&' : '?') + (extra || '') + (PERF ? 'perf=1&' : '')
       + (CONTROLS.renderer === 'v2' ? (CONTROLS.json ? 'json=1&actions=1&' : '') + 'delta=1&' + (localFrames() ? 'frame=1&' : '') + (base && base.key ? 'base='+base.key+'&' : '') : '')
       + (HEAD ? 'have=' + HEAD.mark + '&' : '') + 't=' + Date.now();
}
/* Голова панели - всё до главной группы: корень, <style>, <defs>. Две
   трети картинки, а меняется она только с темой, колонками и раскладкой.
   Помним последнюю; сервер, увидев её отпечаток, шлёт ответ без неё. */
var HEAD = null, MAIN_MARK = '<g data-main="1"';
/* Отпечаток головы - без высоты (1.47): та же голова у панели другой
   высоты. Высоту сервер присылает отдельно, она ставится в корень. */
function withHeight(text, h){
  return text.replace(/<svg\b[^>]*>/, function(tag){
    return tag.replace(/ height="[^"]*"/, ' height="' + h + '"')
              .replace(/ viewBox="(\S+ \S+ \S+) [^"]*"/, ' viewBox="$1 ' + h + '"');
  });
}
function unpackFrame(t, key, base){
  if (!base || base.key !== key) throw new Error('Нет исходного кадра');
  return JSON.parse(t).map(function(x){
    if (typeof x === 'string') return x;
    if (typeof x !== 'number' || typeof base.blocks[x] !== 'string') throw new Error('Блок кадра');
    return base.blocks[x];
  }).join(blockMark);
}
function takeSvg(r, base, background){
  var bodyAt = PERF ? perfNow() : 0;
  return r.text().then(function(t){
    if (PERF && !background) perfAdd(perfS.read,perfNow()-bodyAt);
    if (PERF) perfNet(t, r.headers && r.headers.get && r.headers.get('X-Panel-Lean') === '1', background);
    if (localFrames()) {
      try { return decodePanel(t,r,base); }
      catch (bad) { bad.invalidFrame = true; throw bad; }
    }
    if (background) {
      // Не заменяем голову и кадр видимой вкладки данными фоновой.
      if (r.headers.get('X-Panel-Lean') === '1') {
        if (!base || base.mark !== r.headers.get('X-Panel-Head')) throw new Error('Вкладка');
        var height = r.headers.get('X-Panel-Height');
        t = (height ? withHeight(base.text,height) : base.text) + t;
      }
      return completeSvg(t);
    }

    var mark = r.headers && r.headers.get ? r.headers.get('X-Panel-Head') : null;
    var frame = mark && r.headers.get('X-Panel-Frame');
    var delta = mark && r.headers.get('X-Panel-Delta');
    if (PERF && delta) perfS.deltas++;
    if (r.headers && r.headers.get && r.headers.get('X-Panel-Lean') === '1') {
      if (HEAD && HEAD.mark === mark) {
        var h = r.headers.get('X-Panel-Height');
        if (delta) {
          var decodeAt = PERF ? perfNow() : 0;
          t = unpackFrame(t, delta, base);
          if (PERF) perfAdd(perfS.decode, perfNow() - decodeAt);
        }
        var full = completeSvg((h ? withHeight(HEAD.text, h) : HEAD.text) + t);
        lastFrame = frame ? {key:frame, blocks:t.split(blockMark)} : null;
        return full;
      }
      HEAD = null;
      throw new Error('нет головы панели');
    }
    completeSvg(t);
    var at = mark ? t.indexOf(MAIN_MARK) : -1;
    if (at > 0) HEAD = {mark: mark, text: t.slice(0, at)};
    lastFrame = at > 0 && frame ? {key:frame, blocks:t.slice(at).split(blockMark)} : null;
    return t;
  }).catch(function(error){
    if (!localFrames() && !background && CONTROLS.renderer === 'v2') { HEAD = lastFrame = VER = null; }
    throw error;
  });
}

/* Разовый запрос: после нажатий, смены свёртки, закрытия окна.
   force нужен пультам: пока открыт оверлей, автообновление стоит, но
   пульт термостата сам следит за прибором и переспрашивает осознанно. */
function panelRequest(url, opts, read, timeout, controller){
  controller = controller || (window.AbortController ? new AbortController() : null);
  if (controller) opts.signal = controller.signal;
  var grid = url.indexOf('delta=1&')>=0 ? v2Grid() : null;
  if (grid) opts.headers = {'X-Panel-Grid':grid.ref || grid.body};
  return new Promise(function(resolve, reject){
    var finished = false;
    var timer = setTimeout(function(){
      finished = true;
      if (controller) controller.abort();
      reject(new Error('Время ожидания истекло'));
    }, timeout);
    fetch(url, opts).then(function(r){
      if (finished) throw new Error('Запрос устарел');
      if (!r.ok || r.redirected) throw responseError(r);
      if (grid && r.status===200) grid.ref=r.headers.get('X-Panel-Grid') || '';
      return read(r);
    }).then(function(value){
      if (finished) return;
      finished = true; clearTimeout(timer); resolve(value);
    }, function(e){
      if (finished) return;
      finished = true; clearTimeout(timer); reject(e);
    });
  });
}
function refresh(force){
  if(panelIncompatible || (paused && !force)) return;
  var q = Q(), seq = ++reqSeq, settled = false, started = PERF ? perfNow() : 0;
  function settle(){ if(!settled){ settled = true; inflight--; } }
  inflight++; lastReqAt = Date.now();
  var baseFrame = frameBase();
  panelRequest(svgUrl(q, null, baseFrame), {cache:'no-store'}, function(r){
      if (PERF) perfAdd(perfS.download,perfNow()-started);
      if (localFrames()) baseFrame.response = r;
      else noteVersion(r);
      perfHost(r); return takeSvg(r, baseFrame);
    }, 15000)
    .then(function(svg){
      settle();
      if(svg.indexOf('<svg')<0) throw new Error('пустой ответ');
      if (outdated(baseFrame,seq)) return;
      acceptFrame(baseFrame,seq);
      remember(q, svg, baseFrame && baseFrame.frame);
      // Пока запрос шёл, свёртку или колонки поменяли - картинка уже не та.
      if(q !== Q()) return;
      applySvg(svg, seq, true);
      // Первая загрузка: гармошку страница узнаёт только из разметки, и
      // первый запрос ушёл без раскрытого раздела. Переспрашиваем сразу.
      if(q !== Q()) refresh(true);
    })
    .catch(function(e){
      settle();
      if (outdated(baseFrame,seq)) return;
      connectionError(e, seq);
      // Притушенную панель не оставляем: свежего не будет, а старое
      // лучше, чем ничего.
      if(q === Q()) host.classList.remove('wait');
      if(host.querySelector('svg')) return;
      host.textContent = v2Text('waiting', 'Ожидание соединения…');
      document.body.classList.remove('panel-starting');
    });
}

/* ---------- ждущий запрос ----------
   Один запрос всегда открыт: сервер отвечает, как только на панели
   что-то поменялось, а без изменений - через refresh секунд, как раньше
   ходил таймер. Ответ - вся панель, но в документ попадают только
   изменившиеся плитки.

   Ответ пришёл подозрительно быстро - сервер не стал ждать (занято или
   изменения сыплются подряд). Тогда следующий запрос через секунду, а не
   сразу: иначе страница крутилась бы в цикле и грела контроллер. */
var pollTimer = null, pollAbort = null, pollBusy = false, pollFails = 0;
var nextTabPoll = 0;
function schedule(ms){
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, Math.max(ms,nextTabPoll-Date.now()));
}
function poll(){
  if (nextTabPoll > Date.now()) { schedule(0); return; }
  if (pollBusy || STILL || panelIncompatible) return;
  if (document.hidden) return;          // продолжим, когда вкладку покажут
  if (!LIVE) { if (!paused) refresh(); schedule(EVERY); return; }
  pollBusy = true;
  var q = Q(), t0 = Date.now(), seq = ++reqSeq;
  var ctl = window.AbortController ? new AbortController() : null;
  pollAbort = ctl;
  var opts = {cache:'no-store'};
  if (ctl) opts.signal = ctl.signal;
  var baseFrame = frameBase();
  panelRequest(svgUrl(q, VER !== null ? 'since=' + VER + '&' : '', baseFrame), opts, function(r){
      if (localFrames()) baseFrame.response = r;
      else noteVersion(r);
      perfHost(r);
      // 204 - на сервере нет места для ждущих (открыто много экранов).
      // Картинка у нас и так текущая: спросим снова чуть позже.
      return r.status === 204 ? null : takeSvg(r, baseFrame);
    }, Math.max(EVERY + 15000, 45000), ctl)
    .then(function(svg){
      pollBusy = false; pollAbort = null; pollFails = 0;
      if (outdated(baseFrame,seq)) { schedule(0); return; }
      acceptFrame(baseFrame,seq);
      if (svg === null) {
        if (panelBlocked) refresh(true);
        schedule(q !== Q() ? 0 : 2000); return;
      }
      if (svg.indexOf('<svg') >= 0) {
        remember(q, svg, baseFrame && baseFrame.frame);
        // Панель обновляется и под открытым окном: замена точечная и
        // ничего не ломает под пальцем, а пульты (термостат) читают
        // прибор прямо с неё.
        // Номер - на момент ответа, а не запроса: ждущий запрос уходит
        // раньше всех, а приносит самое свежее. С номером запроса его
        // ответ проигрывал бы разовому, ушедшему позже, и изменение
        // терялось бы до следующего таймаута.
        if (q === Q() && seq >= connectionSeq) {
          seq = ++reqSeq; applySvg(svg, seq, true);
        }
      }
      if (q !== Q()) { schedule(0); return; }
      schedule(Date.now() - t0 < 300 ? 1000 : 0);
    })
    .catch(function(e){
      pollBusy = false; pollAbort = null;
      if (outdated(baseFrame,seq) || (e && e.name === 'AbortError')) { schedule(0); return; }
      connectionError(e, seq);
      pollFails += 1;
      // Контроллер перезагружается или сеть пропала: не долбим, а
      // отступаем, но не дольше обычного шага обновления.
      schedule(Math.min(EVERY, 1000 * pollFails));
    });
}
/* Свёртку или колонки поменяли - ждущий запрос несёт старый адрес.
   Обрываем его и открываем новый, иначе следующее изменение пришло бы
   только после его таймаута. */
function restartPoll(){
  if (pollAbort) { try { pollAbort.abort(); } catch(e) {} }
  else schedule(0);
}
/* Совместимость: прежний тик раз в EVERY. Теперь им служит ждущий
   запрос, а функция осталась для тех, кто её зовёт. */
function tick(){
  if (inflight > 0 && Date.now() - lastReqAt < 15000) return;
  refresh();
}
/* Экран не должен гаснуть.
   Сперва пробуем штатный способ, он есть в свежих браузерах. Если его нет -
   заводим беззвучное зацикленное видео: пока что-то воспроизводится, Android
   держит экран включённым. Приём старый, работает и на Android 5. */
var wakeLock = null;
function keepAwake(){
  if (navigator.wakeLock && navigator.wakeLock.request) {
    navigator.wakeLock.request('screen').then(function(l){
      wakeLock = l;
      l.addEventListener('release', function(){ wakeLock = null; });
    }).catch(function(){ videoAwake(); });
  } else {
    videoAwake();
  }
}
function videoAwake(){
  if (document.getElementById('nosleep')) return;
  var v = document.createElement('video');
  v.id = 'nosleep';
  v.setAttribute('playsinline', ''); v.setAttribute('muted', '');
  v.setAttribute('loop', ''); v.muted = true; v.loop = true;
  v.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0;pointer-events:none';
  // односекундный чёрный кадр, меньше килобайта
  v.src = 'data:video/mp4;base64,AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAAIZnJlZQAAAr1tZGF0AAACrgYF//+q3EXpvebZSLeWLNgg2SPu73gyNjQgLSBjb3JlIDE0OCByMjY0MyA1YzY1NzA0IC0gSC4yNjQvTVBFRy00IEFWQyBjb2RlYyAtIENvcHlsZWZ0IDIwMDMtMjAxNSAtIGh0dHA6Ly93d3cudmlkZW9sYW4ub3JnL3gyNjQuaHRtbAAAAAFliIQA';
  document.body.appendChild(v);
  var p = v.play();
  if (p && p.catch) p.catch(function(){ /* нужен жест пользователя */ });
  // если браузер потребовал жест - запустим при первом касании
  document.addEventListener('touchstart', function once(){
    var retry = v.play();
    if (retry && retry.catch) retry.catch(function(){});
    document.removeEventListener('touchstart', once);
  });
}
keepAwake();
var resumeTimer = null;
function resumePanel(){
  clearTimeout(resumeTimer);
  resumeTimer = setTimeout(function(){
    if (!document.hidden) { refresh(true); restartPoll(); }
  }, 0);
}
document.addEventListener('visibilitychange', function(){
  if (!document.hidden && !wakeLock) keepAwake();
  // Вкладку спрятали - ждущий запрос не держим, поток на контроллере
  // нужнее. Показали - сразу свежая картинка и снова ждём.
  if (document.hidden) {
    fingerDown = false;
    tdTwo = null;
    if (press) {
      clearTimeout(press.timer);
      tdAbort(press, press.node);
      press = null;
    }
    if (pollAbort) { try { pollAbort.abort(); } catch(e) {} }
    clearTimeout(pollTimer);
  } else {
    resumePanel();
  }
});

/* Полный экран по двойному касанию - на случай, если страница открыта
   обычной вкладкой, а не с главного экрана. */
document.addEventListener('dblclick', function(){
  var el = document.documentElement;
  var fn = el.requestFullscreen || el.webkitRequestFullscreen ||
           el.webkitRequestFullScreen || el.mozRequestFullScreen;
  if (fn) fn.call(el);
});

document.addEventListener('click', function(e){
  if (!panelBlocked || !e.target.closest) return;
  if (e.target.closest('#host,#tabdock,#navmenu') ||
      (e.target.closest('#ov') && !e.target.closest('#ov .close'))) {
    e.preventDefault(); e.stopImmediatePropagation();
  }
}, true);
window.addEventListener('offline', function(){ connectionError(null, ++reqSeq); });
window.addEventListener('online', function(){ refresh(true); restartPoll(); });
window.addEventListener('pageshow', function(e){ if (e.persisted) resumePanel(); });
drawCols();
refresh();
// Ждущий запрос - чуть позже первой картинки: она приходит без версии, а
// с версией он и ждёт по-настоящему.
schedule(800);

/* ---------- вкладки заранее (1.68) ----------
   На старом планшете вкладка открывалась за полсекунды-секунду, и почти
   всё это время уходило на ожидание ответа сервера (замер ?perf=1): панель
   стоит, кажется, что нажатие не прошло, - нажимают второй раз. Теперь
   страница сама, по одной и не спеша, запрашивает закрытые вкладки и
   держит их в svgCache: нажатие показывает вкладку сразу, свежие данные
   догоняют. В V2 часть ответов разбираем в фоне. Обход раз в PREFETCH_MS, пока страница на экране. */
var PREFETCH_MS = 90000, prefetchBusy = false;
var warmLayout = '', warmTimer;
function tabQuery(key){
  var keep = OPENED;
  OPENED = key;
  try { return Q(); } finally { OPENED = keep; }
}
function warmTabs(svg){
  var layout = tabQuery(''), active = host.querySelector('[data-tab="1"][data-folded="0"]');
  if (!OPENED && active) remember(tabQuery(active.getAttribute('data-section')), svg, svgCache[Q()] && svgCache[Q()].frame);
  if (warmLayout === layout) return;
  warmLayout = layout;
  clearTimeout(warmTimer);
  warmTimer = setTimeout(prefetchTabs, 180);
}
function prefetchTabs(){
  if (panelBlocked || prefetchBusy || SECT_MODE !== 'tabs' || STILL) return;
  if (typeof saverOn !== 'undefined' && saverOn) return;
  if (document.hidden || ov.classList.contains('open')) return;
  var nodes = host.querySelectorAll('[data-tab="1"][data-section]'), keys = [];
  for (var i = 0; i < nodes.length; i++) {
    var k = nodes[i].getAttribute('data-section');
    if (k && k !== OPENED && nodes[i].getAttribute('data-folded') === '1' && keys.indexOf(k) < 0)
      keys.push(k);
  }
  if (keys[0] === 'activities') keys.push(keys.shift());
  var epoch = frameEpoch;
  prefetchBusy = true;
  (function next(){
    var key = keys.shift();
    if (epoch !== frameEpoch || !key || SECT_MODE !== 'tabs' || panelBlocked || document.hidden ||
        (typeof saverOn !== 'undefined' && saverOn)) { prefetchBusy = false; return; }
    if (key === OPENED) { next(); return; }
    var q = tabQuery(key), head = localFrames() ? frameRequest(q) : HEAD;
    var hit = svgCache[q];
    if (hit && Date.now() - hit.at < PREFETCH_MS / 2) { next(); return; }
    panelRequest(svgUrl(q,null,localFrames() ? head : null), {cache:'no-store'}, function(r){ return takeSvg(r,head,true); }, 10000)
      .then(function(svg){ if (epoch === frameEpoch && svgCache[q] === hit && q !== Q() &&
          (!localFrames() || head.frame.session === frameSession)) {
        remember(q, svg, head && head.frame); queueTab(q);
      } })
      .then(null, function(){})
      .then(function(){ setTimeout(next, 150); });
  })();
}

setInterval(prefetchTabs, PREFETCH_MS);
