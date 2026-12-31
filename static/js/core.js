/* wb-svg-panel: настройки страницы, колонки и тема, кнопки шапки и меню шестерёнки, замер ?perf=1, предохранители касаний.
   Часть скриптов страницы панели (templates/wrapper.html), с 1.45 -
   отдельными файлами. Порядок подключения важен: это обычные скрипты
   с общими глобальными именами, без модулей и сборки (старые планшеты).
   Код, который выполняется сразу при загрузке, может звать только
   функции из этого и предыдущих файлов - проверяет tests/js_check.py. */
/* NAME, EVERY, APP, appReload, THEME_LIST, INTERACTIVE - задаются в
   wrapper.html: их подставляет сервер. */
/* Витрина тем (/themes, с 1.28): та же страница на выдуманной панели.
   still=1 - миниатюра: без ожидания изменений и без шагов истории;
   pad=<вид> - сразу открыть пульт этого вида (xy, level, ac…). */
var DEMO = NAME === '_demo';
var STILL = DEMO && /[?&]still=1/.test(location.search);
var AUTO_PAD = DEMO ? ((location.search.match(/[?&]pad=([\w-]+)/) || [])[1] || '') : '';
/* Тему и колонки витрины выбирает страница /themes вокруг неё. */
if (DEMO) {
  document.getElementById('back').style.display = 'none';
  document.getElementById('cols').style.display = 'none';
  document.getElementById('host').style.paddingTop = '10px';
}

/* Запасной вход на 8080 не закрыт паролем: кто попал в домашнюю сеть, тот
   управляет светом и шторами. Годится, чтобы попробовать, но не как
   постоянный режим - поэтому и написано «тестовый». */
(function(){
  if (location.port !== '8080') return;
  var w = document.getElementById('warn8080');
  if (!w) return;
  w.innerHTML = '<b>Тестовый режим:</b> открыто через порт 8080, без пароля. ' +
                'Постоянный адрес — <a href="/panel/' + NAME + '.html">/panel/</a>';
  w.style.display = 'block';
  document.body.className += ' warned';
})();

/* Число колонок.
   Берём из адреса, иначе из памяти браузера, иначе оставляем как в конфиге.
   Запоминаем, чтобы при переходе на другую панель раскладка не сбрасывалась:
   у горизонтальных экранов это каждый раз раздражало. */
var STORE = 'wb-panel-cols';
function readCols(){
  var m = location.search.match(/[?&]cols=(\d+)/);
  if (m) return m[1];
  try { return localStorage.getItem(STORE) || ''; } catch(e) { return ''; }
}
var COLS = readCols();

/* Тема - тоже выбор устройства: на стене в коридоре тёмная, на телефоне
   светлая. Пусто - как в конфиге. Уезжает на сервер параметром theme,
   ему же отдаётся картинка раскрытой плитки и графика. */
var THEME_STORE = 'wb-panel-theme';
/* Темы приходят с сервера (с 1.24): [{name, title, dark, bg}] из данных
   тем - и меню, и цвет полей, и светлый ли пульт. Своей копии списка в
   скрипте больше нет. */
/* THEME_LIST - задаётся в wrapper.html (подставляет сервер) */
var THEMES = [['', 'как в конфиге']], PAGE_BG = {}, DARK_THEME = {}, THEME_INFO = {}, PAGE_WALL = {};
THEME_LIST.forEach(function(t){
  THEMES.push([t.name, t.title]); PAGE_BG[t.name] = t.bg; DARK_THEME[t.name] = !!t.dark;
  PAGE_WALL[t.name] = t.wall || '';
  THEME_INFO[t.name] = t;
});
var THEME = (function(){
  var m = location.search.match(/[?&]theme=([\w-]+)/);
  if (m) return m[1];
  try { return localStorage.getItem(THEME_STORE) || ''; } catch(e) { return ''; }
})();
function saveTheme(v){
  THEME = v;
  if (DEMO) return;          // выбор на витрине - не выбор этого устройства
  try { v ? localStorage.setItem(THEME_STORE, v) : localStorage.removeItem(THEME_STORE); } catch(e) {}
}
function themeQ(){ return THEME ? '&theme=' + THEME : ''; }
/* Поля страницы вокруг панели - в цвет низа её фона: у светлых тем
   чёрная рамка вокруг выглядела чужой. Тему узнаём по классу корня. */
var pageBgNow = '', pageWallNow = '';
/* Обои страницы: пятна темы или своя картинка (1.50) - её адрес и вуаль
   сервер кладёт в корень картинки (data-wall-img, data-wall-dim). */
function wallCss(root, name){
  var wall = PAGE_WALL[name] || '';
  var img = wall && root && root.getAttribute ? root.getAttribute('data-wall-img') : null;
  if (!img) return wall;
  var dim = root.getAttribute('data-wall-dim') || 'rgba(0,0,0,.3)';
  return 'linear-gradient(' + dim + ',' + dim + '), url(' + img + ') center / cover no-repeat, ' + (PAGE_BG[name] || '#101012');
}
function pageBg(root){
  root = root || host.querySelector('svg');
  var name = rootTheme(root);
  var voiceTheme=THEME_INFO[name]||{};
  if(CONTROLS.voice&&document.documentElement.style.setProperty){
    document.documentElement.style.setProperty('--voice-accent',voiceTheme.acc||'#075f66');
    document.documentElement.style.setProperty('--voice-ink',voiceTheme.micInk||voiceTheme.accInk||'#fff');
    document.documentElement.style.setProperty('--voice-edge',voiceTheme.dark?'#fff':'#111');
  }
  var bg = PAGE_BG[name], wall = wallCss(root, name);
  pageWallNow = wall;
  if (!bg || bg + wall === pageBgNow) return;
  pageBgNow = bg + wall;
  document.documentElement.style.background = bg;
  // Стекло (1.40): обои - неподвижный слой под страницей. Фон body
  // прозрачный, иначе он лёг бы поверх слоя.
  var pw = document.getElementById('pagewall');
  if (wall) {
    if (!pw) { pw = document.createElement('div'); pw.id = 'pagewall'; document.body.insertBefore(pw, document.body.firstChild); }
    pw.style.background = wall;
    document.body.style.background = 'transparent';
  } else {
    if (pw) pw.parentNode.removeChild(pw);
    document.body.style.background = bg;
  }
  glassScroll();
}
/* Отсвет стекла (1.40) - свет сверху экрана. Градиент в координатах
   картинки сдвигается на величину прокрутки: обои стоят, плитки едут под
   светом. Один атрибут на кадр. */
var glassRaf = 0;
function glassScroll(){
  var g = host.querySelector('[data-glare]'), svg = host.querySelector('svg');
  if (!g || !svg) return;
  var W = +(svg.getAttribute('viewBox') || '0 0 0 0').split(' ')[2] || 1;
  var r = svg.getBoundingClientRect(), k = (r.width || W) / W;
  g.setAttribute('gradientTransform', 'translate(0 ' + (-r.top / k).toFixed(1) + ')');
  // Обои в картинке (линза под стеклом, 1.42) - ровно окно браузера: пятна
  // под плиткой совпадают с неподвижным фоном страницы.
  var wall = host.querySelector('[data-wall]');
  if (wall) {
    var vw = document.documentElement.clientWidth || window.innerWidth, vh = window.innerHeight;
    var x = (-r.left / k).toFixed(1), y = (-r.top / k).toFixed(1);
    var w = (vw / k).toFixed(1), h = (vh / k).toFixed(1), rs = wall.querySelectorAll('rect,image');
    for (var i = 0; i < rs.length; i++) {
      rs[i].setAttribute('x', x); rs[i].setAttribute('y', y);
      rs[i].setAttribute('width', w); rs[i].setAttribute('height', h);
    }
  }
}
window.addEventListener('scroll', function(){
  if (glassRaf) return;
  glassRaf = (window.requestAnimationFrame || setTimeout)(function(){ glassRaf = 0; glassScroll(); });
}, {passive: true});
window.addEventListener('resize', glassScroll);

/* Кнопка «назад». Если пришли с другой панели по плитке-ссылке, вернуться
   логичнее туда, а не в общий список: человек проваливался в комнату,
   а не начинал обход заново. Имя панели передаётся параметром from.

   Запоминаем в переменной, а не только в href: fixBack() перебивает адрес
   кнопки, когда меняется число колонок, - и без этого возврат молча
   превращался в переход к списку панелей. */
var BACK_TO = (function(){
  var m = location.search.match(/[?&]from=([\w.-]+)/);
  return m ? m[1] : '';
})();
function saveCols(v){
  COLS = v;
  if (DEMO) return;
  try { v ? localStorage.setItem(STORE, v) : localStorage.removeItem(STORE); } catch(e) {}
}
/* Свёрнутые разделы. Список свой на каждом устройстве: на планшете в
   коридоре и на телефоне нужны разные комнаты. Хранится рядом с числом
   колонок и уезжает на сервер параметром - панель цельная картинка, и
   спрятать плитки на стороне браузера нельзя, останутся дыры. */
var FOLD_KEY = 'wb-panel-fold:' + NAME;
var FOLDED = (function(){
  // Активности (первый раздел панели) свёрнуты по умолчанию, чтобы
  // пустой список не съедал место: в режиме списка они в closed с
  // первого показа. Раскрываются нажатием, как любой раздел.
  try { return JSON.parse(localStorage.getItem(FOLD_KEY) || '["activities"]') || []; }
  catch(e) { return []; }
})();
var OPENED = (function(){
  try { return localStorage.getItem(FOLD_KEY + ':open') || ''; }
  catch(e) { return ''; }
})();
/* Вид разделов: list, accordion, tabs. SECT_MODE - что нарисовал сервер
   (узнаём из разметки), MODE - выбор этого устройства в меню (с 1.36):
   планшету на стене вкладки, телефону гармошка. Пусто - как в конфиге. */
var SECT_MODE = CONTROLS.section_mode || 'list', HAS_SECTIONS = false;
var MODE = (function(){
  try { return localStorage.getItem(FOLD_KEY + ':mode') || ''; }
  catch(e) { return ''; }
})();
var MODES = [['', 'как в конфиге'], ['list', 'списком'],
             ['accordion', 'гармошкой'], ['tabs', 'вкладками']];
/* Полоса вкладок у края окна. В картинке она стоит над шапкой или под
   плитками, а страница прикалывает её копию к верху или низу экрана - при
   прокрутке длинной комнаты вкладки остаются под пальцем. Сама полоса в
   картинке невидима и держит под копию место. */
var DOCK = '';
function dockBar(reuseSize){
  var bar = host.querySelector('[data-tabbar]');
  var dock = document.getElementById('tabdock');
  var cls = document.documentElement.classList;
  DOCK = bar ? bar.getAttribute('data-tabbar') : '';
  cls.toggle('dock-top', DOCK === 'top');
  cls.toggle('dock-bottom', DOCK === 'bottom');
  if (!bar) { if (dock) dock.parentNode.removeChild(dock); return; }
  var svg = host.querySelector('svg');
  var W = +(svg.getAttribute('viewBox') || '0 0 0 0').split(' ')[2];
  var y = +bar.getAttribute('data-bar-y'), h = +bar.getAttribute('data-bar-h');
  if (!dock) {
    dock = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    dock.id = 'tabdock';
    document.body.appendChild(dock);
  }
  // У вкладок ширина панели стабильна до resize. Не заставляем браузер
  // раскладывать весь новый SVG ради размеров закреплённой полосы.
  var cached = reuseSize === true && layoutWidth && dock._width && dock._layout === layoutWidth;
  var width = cached ? dock._width : (svg.getBoundingClientRect().width || W);
  var viewport = cached ? dock._viewport : (document.documentElement.clientWidth || window.innerWidth);
  dock._width = width; dock._layout = layoutWidth; dock._viewport = viewport;
  var signature = [width, viewport, W, y, h, svg.getAttribute('class'), svg.getAttribute('style')].join('|');
  if (dock._source === bar && dock._size === signature) return;
  dock._source = bar;
  dock._size = signature;
  dock.setAttribute('class', svg.getAttribute('class') || '');
  dock.setAttribute('style', svg.getAttribute('style') || '');
  dock.setAttribute('viewBox', '0 ' + y + ' ' + W + ' ' + h);
  dock.setAttribute('preserveAspectRatio', 'none');
  // Высота - в масштабе панели на странице: полоса той же толщины, что
  // была бы в картинке, а по ширине - от края до края окна.
  var k = width / W;
  dock.style.height = Math.round(h * k) + 'px';
  var copy = bar.cloneNode(true);
  copy.removeAttribute('data-tabbar');
  // Пилюли растягивать нельзя: полоса шире панели на поля страницы.
  // Ряд пересчитываем по центру окна в единицах картинки.
  var scaleX = viewport / width;
  var g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
  g.setAttribute('transform', 'translate(' + (W / 2) + ' 0) scale(' + (1 / scaleX) + ' 1) translate(' + (-W / 2) + ' 0)');
  var plates = copy.querySelectorAll('.tabbar,.tabbar-line');
  for (var i = 0; i < plates.length; i++) plates[i].parentNode.removeChild(plates[i]);
  for (var j = 0; j < plates.length; j++) copy.insertBefore(plates[j], copy.firstChild);
  var tabs = copy.querySelectorAll('[data-tab]');
  for (var t = 0; t < tabs.length; t++) g.appendChild(tabs[t]);
  copy.appendChild(g);
  // Кнопки страницы в ряду (1.50) - у краёв окна, круглые: «назад» сжимаем
  // к левому краю, шестерёнку - к правому.
  var navs = copy.querySelectorAll('[data-nav]');
  for (var v = 0; v < navs.length; v++) {
    var ax = navs[v].getAttribute('data-nav') === 'back' ? 0 : W;
    var ng = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    ng.setAttribute('transform', 'translate(' + ax + ' 0) scale(' + (1 / scaleX) + ' 1) translate(' + (-ax) + ' 0)');
    navs[v].parentNode.replaceChild(ng, navs[v]);
    ng.appendChild(navs[v]);
    navs[v].onclick = navTap;
  }
  while (dock.firstChild) dock.removeChild(dock.firstChild);
  dock.appendChild(copy);
  var btns = dock.querySelectorAll('[data-tab]');
  for (var n = 0; n < btns.length; n++) bindDockTab(btns[n]);
  document.documentElement.style.setProperty('--dock-h', dock.style.height);
}
var dockTouchUntil = 0;
function bindDockTab(btn){
  var start = null;
  function select(t0){
    var ok = tapOk(t0);
    perfTap(ok, t0);
    if (!ok) return;
    var at = PERF ? perfNow() : 0;
    if (PERF) perfAdd(perfS.beforeTap,Date.now()-t0);
    toggleSection(btn);
    if (PERF) {
      perfAdd(perfS.press, Date.now()-t0);
      if (window.requestAnimationFrame) requestAnimationFrame(function(){
        requestAnimationFrame(function(){
          perfAdd(perfS.touchFrame,perfNow()-at);
          perfDraw();
        });
      });
    }
  }
  btn.onclick = function(e){
    if (e && e.detail && Date.now() < dockTouchUntil) return;
    select(lastDown || Date.now());
  };
  // Firefox без PointerEvent может отложить синтетический click.
  if (window.PointerEvent) return;
  btn.addEventListener('touchstart',function(e){
    var t = e.touches[0];
    start = e.touches.length === 1 ? {x:t.clientX,y:t.clientY,id:t.identifier,at:Date.now()} : null;
  },false);
  function moved(t){
    return !t || !start || t.identifier !== start.id ||
      Math.abs(t.clientX-start.x)>12 || Math.abs(t.clientY-start.y)>12;
  }
  btn.addEventListener('touchmove',function(e){
    if (e.touches.length !== 1 || moved(e.touches[0])) start = null;
  },false);
  btn.addEventListener('touchcancel',function(){ start=null; },false);
  btn.addEventListener('touchend',function(e){
    var tap = start && !e.touches.length && !moved(e.changedTouches[0]) && Date.now()-start.at < 650;
    var point = start;
    start = null;
    dockTouchUntil = Date.now()+800;
    if (e.cancelable) e.preventDefault();
    if (tap) select(point.at);
  },{passive:false});
}
var chromeTimer = null;
function showChrome(){
  if (!tapOk()) return;
  var cls = document.documentElement.classList;
  cls.add('chrome-on');
  clearTimeout(chromeTimer);
  function hide(){
    // Пока открыт выбор колонок или темы - не прячем.
    if (colsOpen) { chromeTimer = setTimeout(hide, 2000); return; }
    cls.remove('chrome-on');
  }
  chromeTimer = setTimeout(hide, 6000);
}
function oneOpen(){ var m = MODE || SECT_MODE; return m === 'accordion' || m === 'tabs'; }

function saveFold(){
  try {
    localStorage.setItem(FOLD_KEY, JSON.stringify(FOLDED));
    localStorage.setItem(FOLD_KEY + ':open', OPENED);
    MODE ? localStorage.setItem(FOLD_KEY + ':mode', MODE)
         : localStorage.removeItem(FOLD_KEY + ':mode');
  } catch(e) {}
}

var tabGeneration = 0;
function toggleSection(node, test){
  if (!test && perfRun) perfStop();
  var key = node.getAttribute('data-section');
  if (!key) return;
  if (node.getAttribute('data-tab')) {
    // Вкладка: открытая остаётся открытой - пустого экрана под рядом
    // вкладок не бывает.
    if (node.getAttribute('data-folded') !== '1' &&
        (!OPENED || OPENED === key || !host.classList.contains('wait'))) return;
    // Отложенный при прокрутке кадр уже не соответствует выбранной комнате.
    pendingSvg = null;
    // Явное нажатие уже прошло tapOk. Не задерживаем его до конца SCROLL_QUIET.
    lastScroll = 0;
    if (fastTabs()) {
      var leaving = host.querySelector('[data-tab="1"][data-folded="0"]');
      if (leaving) {
        // При следующем входе высота HTML-списка ещё неизвестна.
        var oldQuery = tabQuery(leaving.getAttribute('data-section'));
        queueTab(oldQuery.replace(/&acth=[^&]*/, ''));
      }
    }
    OPENED = key;
  } else if (SECT_MODE === 'accordion') {
    // В гармошке раскрыт ровно один раздел. Нажатие на свёрнутый
    // раскрывает его, на раскрытый - сворачивает всё: список одних
    // заголовков это самый быстрый способ дойти до нужной комнаты.
    // Сервер понимает "-" как «свёрнуты все».
    OPENED = node.getAttribute('data-folded') === '1' ? key : '-';
  } else {
    var i = FOLDED.indexOf(key);
    if (i < 0) FOLDED.push(key); else FOLDED.splice(i, 1);
  }
  var generation = ++tabGeneration;
  if (!test) saveFold();
  // Это состояние свёртки уже видели - показываем его сразу, а свежие
  // данные догонят через долю секунды. Нет - притушиваем панель, чтобы
  // было видно, что нажатие принято, и ждём сервер.
  var hit = svgCache[Q()];
  perfTabStart(!!hit);
  if (hit) {
    applySvg(hit.svg, ++reqSeq);
    // Картинка могла пролежать долго - пусть остаётся притушенной, пока
    // не придёт свежая: старое значение не должно выглядеть текущим.
    if (Date.now() - hit.at > EVERY * 3) host.classList.add('wait');
  } else {
    host.classList.add('wait');
  }
  if (localFrames() && SECT_MODE === 'tabs' && LIVE && !STILL) {
    // Один свежий запрос после серии касаний. since относится к старой вкладке.
    VER = null;
    nextTabPoll = hit ? Date.now()+320 : 0;
    restartPoll();
    if (!hit && pollBusy && !pollAbort) refresh(true);
    return;
  }
  if (hit && fastTabs() && window.requestAnimationFrame) {
    // Даём браузеру вывести первый кадр до обработки повторного ответа.
    var target = Q(), resumed = false;
    function resume(){
      if (resumed || generation !== tabGeneration || target !== Q()) return;
      resumed = true;
      clearTimeout(timer);
      refresh(true);
      restartPoll();
    }
    var timer = setTimeout(resume,180);
    requestAnimationFrame(function(){ requestAnimationFrame(resume); });
  } else {
    refresh(true);
    restartPoll();
  }
}

function mobileWidth(){
  var w = document.getElementById('host').clientWidth;
  return !DEMO && w >= 200 && w <= 1024 ? w : 0;
}
var layoutWidth = mobileWidth();
function Q(){
  var parts = [];
  // кнопки страницы - в шапке картинки (1.44); витрине тем они не нужны
  if (!DEMO) parts.push('nav=' + (layoutWidth ? '1' : NAV_S));
  if (layoutWidth) parts.push('vw=' + layoutWidth);
  // Раскрытая строка активностей меняет высоту всей панели. Высоту знает
  // только HTML-список; включаем её в адрес и ключ кэша вместе со свёрткой.
  var acth = typeof window.actPanelHeight === 'function' ? window.actPanelHeight() : 0;
  if (acth && ((MODE || SECT_MODE) !== 'tabs' || OPENED === 'activities' || !OPENED)) parts.push('acth=' + acth);
  if (LITE) parts.push('lite=1');
  if (COLS) parts.push('cols=' + COLS);
  if (THEME) parts.push('theme=' + THEME);
  if (MODE) parts.push('mode=' + MODE);
  if (oneOpen()) {
    if (OPENED) parts.push('open=' + encodeURIComponent(OPENED));
  } else if (FOLDED.length) {
    parts.push('closed=' + FOLDED.map(encodeURIComponent).join(','));
  }
  return parts.length ? ('?' + parts.join('&')) : '';
}

/* Ссылка «назад» тоже должна нести выбранное число колонок: на широком
   экране незачем терять раскладку из-за перехода на соседнюю панель. */
function fixBack(){
  var b = document.getElementById('back');
  if (!b) return;
  if (BACK_TO) {
    b.href = BACK_TO + '.html' + Q();
    b.textContent = '← ' + decodeURIComponent(BACK_TO);
  } else {
    b.href = './' + Q();
  }
}

/* Выбор колонок свёрнут в одну кнопку «3 ▾»: полный ряд из девяти
   вариантов шириной в треть экрана закрывал шапку и чипы. Нажатие
   раскрывает ряд, выбор или пять секунд без выбора - сворачивают. */
var colsOpen = '', colsTimer = null;   // '' - свёрнуто, 'cols' или 'theme'
function themeName(v){
  for (var i = 0; i < THEMES.length; i++) if (THEMES[i][0] === v) return THEMES[i][1];
  return v;
}
function modeLabel(entry){
  if (entry[0] === 'list') return v2Text('mode_list', entry[1]);
  if (entry[0] === 'accordion') return v2Text('mode_accordion', entry[1]);
  if (entry[0] === 'tabs') return v2Text('mode_tabs', entry[1]);
  return v2Text('as_config', entry[1]);
}
function modeName(v){
  for (var i = 0; i < MODES.length; i++) if (MODES[i][0] === v) return modeLabel(MODES[i]);
  return v;
}
function changeRenderer(mode){
  if (mode === CONTROLS.renderer) { closeMenu(); return; }
  var url = new URL(location.href);
  ['fallback','kinds','v2theme','v2cols','renderer'].forEach(function(k){url.searchParams.delete(k);});
  url.searchParams.set('renderer',mode === 'v2' ? 'v2' : 'v1');
  location.assign(url.href);
}
function drawCols(){
  fixBack();
  var box = document.getElementById('cols'), html = '';
  if (!colsOpen) {
    html = '<b class="cur" data-open="cols">' + (COLS === '' ? v2Text('auto','авто') : COLS)
         + v2Text('col_abbr',' кол.') + ' ▾</b><b class="cur" data-open="theme">'
         + (THEME ? themeName(THEME) : v2Text('theme_word','тема')) + ' ▾</b>';
    // Вид разделов - только у панели с разделами.
    if (HAS_SECTIONS)
      html += '<b class="cur" data-open="mode">' + (MODE ? modeName(MODE) : v2Text('mode_word','вид')) + ' ▾</b>';
    if (CONTROLS.v2) html += '<b data-renderer="'+(CONTROLS.renderer==='v2'?'v1':'v2')+'">'+
      (CONTROLS.renderer==='v2'?v2Text('to_v1','В V1'):v2Text('to_v2','В V2'))+'</b>';
  } else if (colsOpen === 'mode') {
    for (var m = 0; m < MODES.length; m++) {
      html += '<b data-m="' + MODES[m][0] + '"' + (MODES[m][0] === MODE ? ' class="on"' : '')
            + '>' + modeLabel(MODES[m]) + '</b>';
    }
  } else if (colsOpen === 'cols') {
    var opts = ['', '2', '3', '4', '5', '6', '7', '8', '9'];
    for (var i = 0; i < opts.length; i++) {
      var v = opts[i];
      html += '<b data-v="' + v + '"' + (v === COLS ? ' class="on"' : '') + '>'
            + (v === '' ? v2Text('auto','авто') : v) + '</b>';
    }
  } else {
    for (var k = 0; k < THEMES.length; k++) {
      html += '<b data-t="' + THEMES[k][0] + '"' + (THEMES[k][0] === THEME ? ' class="on"' : '')
            + '>' + (THEMES[k][0] === '' ? v2Text('as_config','как в конфиге') : THEMES[k][1]) + '</b>';
    }
    // Все темы на всех плитках и пультах - страница /themes (с 1.28).
    html += '<b data-go="themes">' + v2Text('all_themes','все темы…') + '</b>';
  }
  box.innerHTML = html;
  var btns = box.getElementsByTagName('b');
  for (var j = 0; j < btns.length; j++) {
    btns[j].onclick = function(){
      clearTimeout(colsTimer);
      var open = this.getAttribute('data-open');
      if (open) {
        colsOpen = open; drawCols();
        colsTimer = setTimeout(function(){ colsOpen = ''; drawCols(); }, 5000);
        return;
      }
      colsOpen = '';
      if (this.hasAttribute('data-renderer')) return changeRenderer(this.getAttribute('data-renderer'));
      if (this.hasAttribute('data-go')) {
        location.href = 'themes' + (THEME ? '?theme=' + THEME : ''); return;
      }
      if (this.hasAttribute('data-t')) saveTheme(this.getAttribute('data-t'));
      else if (this.hasAttribute('data-m')) { MODE = this.getAttribute('data-m'); saveFold(); }
      else saveCols(this.getAttribute('data-v'));
      drawCols();
      refresh();
      restartPoll();
    };
  }
  box.className = 'touched';
  setTimeout(function(){ box.className = ''; }, 1800);
}
/* ---------- кнопки в шапке (1.44) ----------
   «Назад» - туда же, куда вела прежняя «← Панели» (с учётом from=).
   Шестерёнка открывает меню: колонки, тема, вид разделов. Выбор
   применяется сразу, меню остаётся открытым - видно, как стало; закрывает
   его шестерёнка или нажатие мимо. */
var menuOpen = false;
/* Во сколько раз крупнее кнопки шапки: картинка ужата под экран (панель
   на 4 колонки на телефоне - вдвое), а палец - нет. Считаем по последней
   картинке; поменялось - перезапросим. */
/* «Облегчённо» (1.45): выбор этого устройства - без теней, линзы и отсвета
   стекла, анимации на паузе. Для слабых планшетов. */
/* С 1.47 по умолчанию «авто»: слабое устройство - сразу облегчённо. На
   планшете с Android 5.1 и Firefox 68 тени панели на 4 колонки (два
   размытия на всю её высоту) давали 10 кадров в секунду при прокрутке и
   замирания на десятки секунд. Признаки слабого: нет PointerEvent (старый
   движок), Android до 8, памяти до 2 ГБ, ядер до 2. */
function weakDevice(){
  var ua = navigator.userAgent || '';
  if (!window.PointerEvent) return true;
  if (/Android [1-7][.;)]/.test(ua)) return true;
  if (navigator.deviceMemory && navigator.deviceMemory <= 2) return true;
  if (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 2) return true;
  return false;
}
var LITE_MODE = (function(){   // 'auto' | '0' | '1' - выбор этого устройства
  var arg = location.search.match(/[?&]lite=([01])(?:&|$)/);
  if (arg) return arg[1];
  try { return localStorage.getItem('wb-panel-lite') || 'auto'; } catch(e) { return 'auto'; }
})();
var LITE = LITE_MODE === '1' || (LITE_MODE === 'auto' && weakDevice());
function saveLite(mode){
  LITE_MODE = mode;
  LITE = mode === '1' || (mode === 'auto' && weakDevice());
  try { mode === 'auto' ? localStorage.removeItem('wb-panel-lite') : localStorage.setItem('wb-panel-lite', mode); } catch(e) {}
}
/* Ручки (1.51): отклик сразу и жесты на плитках. В конфиге - live_controls
   и tile_gestures (у панели или общие, CONTROLS из wrapper.html); в меню -
   выбор этого устройства поверх конфига: '' как в конфиге, '0' нет, '1' да. */
function readOpt(key){ try { return localStorage.getItem(key) || ''; } catch(e) { return ''; } }
function saveOpt(key, v){ try { v ? localStorage.setItem(key, v) : localStorage.removeItem(key); } catch(e) {} }
var LIVE_MODE = readOpt('wb-panel-live'), DRAG_MODE = readOpt('wb-panel-drag');
/* Бездействие (1.57): выбор устройства, секунды; '' - как в конфиге. */
var PADCLOSE_MODE = readOpt('wb-panel-padclose'), SAVER_MODE = readOpt('wb-panel-saver');
var profileSaver = location.search.match(/[?&]saver=(\d+)(?:&|$)/);
if (profileSaver) SAVER_MODE = profileSaver[1];
function secTxt(s){ s = +s || 0; return !s ? v2Text('disabled','нет') : s < 60 ? s + v2Text('s_abbr',' с') : Math.round(s / 60) + v2Text('min_abbr',' мин'); }
function liveOn(){ return LIVE_MODE === '1' || (LIVE_MODE === '' && !!CONTROLS.live); }
function dragOn(){ return !!INTERACTIVE && (DRAG_MODE === '1' || (DRAG_MODE === '' && !!CONTROLS.drag)); }
/* Отклик сразу: пока ведут ручку, значение уходит не чаще раза в LIVE_MS и
   не раньше, чем дошло предыдущее, - иначе очередь опроса у диммеров
   (wb-mqtt-serial) копит команды, и свет догоняет палец рывками. Последнее
   значение - по отпускании (end), строго после всех уже ушедших: ответы
   могли бы прийти не по порядку, и прибор остался бы на промежуточном. */
var LIVE_MS = 300;
/* live_interval в конфиге (1.52): подогнать под плавность диммера. */
function liveMs(){ var v = +CONTROLS.ms; return v >= 100 && v <= 2000 ? v : LIVE_MS; }
function liveSender(send, ms){
  var chain = Promise.resolve(), busy = false, last = 0;
  function run(fn){
    busy = true; last = Date.now();
    var epoch = commandEpoch;
    var p = chain.then(function(){
      if (panelBlocked || epoch !== commandEpoch) throw new Error('Команда отменена после потери связи');
      return (fn || send)();
    });
    chain = p.then(null, function(){}).then(function(){ busy = false; });
    return p;
  }
  return {
    tick: function(){
      if (liveOn() && !busy && Date.now() - last >= (ms || liveMs())) run().then(null, function(){});
    },
    // fn - своя последняя отправка вместо send (пульт шторы следит за приводом)
    end: function(fn){ return run(fn); }
  };
}
var NAV_S = (function(){ try { return localStorage.getItem('wb-panel-navs') || '1.0'; } catch(e) { return '1.0'; } })();
var navScaleAt = 0;
function navScale(){
  var width = mobileWidth();
  if (width !== layoutWidth) {
    layoutWidth = width;
    refresh(true);
    return;
  }
  if (width) return;
  var svg = host.querySelector('svg');
  if (!svg || !svg.getAttribute('viewBox')) return;
  var W = +svg.getAttribute('viewBox').split(' ')[2] || 0, shown = svg.getBoundingClientRect().width;
  if (!W || !shown) return;
  var k = Math.min(1.6, Math.max(1, W / shown));
  var want = (Math.round(k * 5) / 5).toFixed(1);
  if (want === NAV_S) return;
  // Не чаще раза в 10 с: на границе округления (полоса прокрутки, поворот)
  // масштаб мог бы прыгать туда-обратно, и каждая смена - новая картинка.
  if (Date.now() - navScaleAt < 10000 && Math.abs(want - NAV_S) < 0.3) return;
  navScaleAt = Date.now();
  NAV_S = want;
  try { localStorage.setItem('wb-panel-navs', want); } catch(e) {}
  refresh(true);
}
function navTap(e){
  if (!tapOk()) return;
  var what = this.getAttribute('data-nav');
  if (what === 'back') { fixBack(); location.href = document.getElementById('back').href; return; }
  if (what === 'menu') { menuOpen ? closeMenu() : openMenu(this); }
  if (e && e.stopPropagation) e.stopPropagation();
}
var menuAnchor;
function fitMenu(){
  if (!menuOpen) return;
  var m = document.getElementById('navmenu'), v = window.visualViewport;
  var height = v ? v.height : window.innerHeight, start = v ? v.offsetTop : 0;
  var r = menuAnchor && menuAnchor.getBoundingClientRect();
  var top = Math.max(start+8, Math.min(r && r.height ? r.bottom+8 : start+64, start+height-180));
  m.style.top = Math.round(top)+'px';
  m.style.maxHeight = Math.max(0, Math.floor(start+height-top-10))+'px';
  m.style.right = Math.max(8, Math.min(window.innerWidth-(r && r.width ? r.right : window.innerWidth),
    window.innerWidth-Math.min(320,window.innerWidth-24)-8))+'px';
}
window.addEventListener('resize', fitMenu);
if (window.visualViewport) {
  window.visualViewport.addEventListener('resize', fitMenu);
  window.visualViewport.addEventListener('scroll', fitMenu);
}
function openMenu(anchor){
  menuOpen = true;
  menuAnchor = anchor;
  var m = document.getElementById('navmenu');
  fitMenu();
  drawMenu();
  m.classList.add('open');
  m.scrollTop = 0;
}
function closeMenu(){
  menuAnchor = null;
  menuOpen = false;
  document.getElementById('navmenu').classList.remove('open');
}
function drawMenu(){
  var m = document.getElementById('navmenu');
  var th = rootTheme(), info = THEME_INFO[th] || {};
  m.classList.toggle('lt', !!PAGE_BG[th] && !DARK_THEME[th]);
  if (m.style.setProperty) {
    m.style.setProperty('--macc', info.acc || '#E09B2D');
    m.style.setProperty('--macc-ink', info.accInk || '#1B1B1F');
  }
  function row(cls, items, cur, attr){
    var h = '<div class="mrow' + (cls ? ' ' + cls : '') + '">';
    items.forEach(function(it){
      h += '<b ' + attr + '="' + it[0] + '"' + (it[0] === cur ? ' class="on"' : '') + '>' + it[1] + '</b>';
    });
    return h + '</div>';
  }
  var cols = [['', v2Text('auto','авто')]].concat(['2','3','4','5','6','7','8','9'].map(function(v){ return [v, v]; }));
  var voiceLink = CONTROLS.voice ? '<a class="mlink" href="voice/' + encodeURIComponent(NAME) + '">' + v2Text('voice_check','Голос и текст') + '</a>' : '';
  if (CONTROLS.voice && CONTROLS.tools!==false) voiceLink += '<div class="mh">' + (LANG==='en'?'Voice diagnostics':'Отладка голосового управления') + '</div>' +
    row('', [['', LANG==='en'?'Off':'Выкл'],['1', LANG==='en'?'On':'Вкл']],readOpt('wb-voice-debug'),'data-voice-debug');
  if (CONTROLS.voice) {
    var choices=[['now',LANG==='en'?'Immediately':'Сразу'],['ask',LANG==='en'?'Confirm':'С подтверждением']];
    ['single','group'].forEach(function(kind){
      var title=kind==='single'?(LANG==='en'?'Voice · one device':'Голос · одно устройство'):
        (LANG==='en'?'Voice · multiple devices':'Голос · несколько устройств');
      var selected=readOpt('wb-voice-'+kind+':'+encodeURIComponent(NAME))||(kind==='single'?'now':'ask');
      voiceLink+='<div class="mh">'+title+'</div>'+row('',choices,selected,'data-voice-'+kind);
    });
  }
  var html = voiceLink + '<div class="mh">' + v2Text('menu_cols','Плиток в ряд') + '</div>' + row('num', cols, COLS, 'data-v')
           + '<div class="mh">' + v2Text('theme','Тема') + '</div>' + row('', THEMES.map(function(t){ return [t[0], t[0] === '' ? v2Text('as_config','как в конфиге') : t[1]]; }), THEME, 'data-t');
  if (CONTROLS.v2) html += '<div class="mh">' + v2Text('renderer','Отображение панели') + '</div>' +
    row('', [['v1','V1'],['v2',INTERACTIVE ? v2Text('v2_control','V2 · управление') : v2Text('v2_view','V2 · просмотр')]], CONTROLS.renderer, 'data-renderer');
  if (HAS_SECTIONS) html += '<div class="mh">' + v2Text('sections','Разделы') + '</div>' + row('', MODES.map(function(m){ return [m[0], modeLabel(m)]; }), MODE, 'data-m');
  // Язык (LANG-2/3): выбор этого устройства, поверх автоопределения.
  html += '<div class="mh">' + v2Text('language','Язык') + '</div>'
        + row('', [['', v2Text('lang_auto','Автоматически')], ['ru','Русский'], ['en','English']],
              LANG_CHOICE, 'data-lang');
  html += '<div class="mh">' + v2Text('this_device','Это устройство') + '</div>'
        + row('', [['auto', v2Text('auto','авто') + (weakDevice() ? ' (' + v2Text('lite_weak','облегчённо') + ')' : '')],
                   ['0', v2Text('as_is','как есть')], ['1', v2Text('lite_weak','облегчённо')]], LITE_MODE, 'data-lite');
  if (INTERACTIVE) {
    html += '<div class="mh">' + v2Text('knobs','Ручки шлют') + '</div>'
          + row('', [['', v2Text('as_config','как в конфиге') + ' (' + (CONTROLS.live ? v2Text('immediately','сразу') : v2Text('on_release','по отпускании')) + ')'],
                     ['0', v2Text('on_release','по отпускании')], ['1', v2Text('immediately','сразу')]], LIVE_MODE, 'data-live')
          + '<div class="mh">' + v2Text('gestures','Жесты на плитках') + '</div>'
          + row('', [['', v2Text('as_config','как в конфиге') + ' (' + (CONTROLS.drag ? v2Text('enabled','есть') : v2Text('disabled','нет')) + ')'],
                     ['0', v2Text('disabled','нет')], ['1', v2Text('enabled','есть')]], DRAG_MODE, 'data-drag');
  }
  html += '<div class="mh">' + v2Text('pad_close','Окно на весь экран закрывается само') + '</div>'
        + row('', [['', v2Text('as_config','как в конфиге') + ' (' + secTxt(CONTROLS.pad_close) + ')'], ['0', v2Text('disabled','нет')],
                   ['30', '30' + v2Text('s_abbr',' с')], ['60', '1' + v2Text('min_abbr',' мин')], ['180', '3' + v2Text('min_abbr',' мин')]], PADCLOSE_MODE, 'data-padclose')
        + '<div class="mh">' + v2Text('saver','Заставка') + (+CONTROLS.saver > 0 ? '' : v2Text('saver_none',': у этой панели нет')) + '</div>'
        + (+CONTROLS.saver > 0
           ? row('', [['', v2Text('as_config','как в конфиге') + ' (' + secTxt(CONTROLS.saver) + ')'], ['0', v2Text('disabled','нет')],
                      ['60', '1' + v2Text('min_abbr',' мин')], ['300', '5' + v2Text('min_abbr',' мин')], ['900', '15' + v2Text('min_abbr',' мин')], ['now', v2Text('show_now','показать')]],
                 SAVER_MODE, 'data-saver')
           : '');
  if (CONTROLS.account && CONTROLS.account !== 'open') {
    html += '<a class="mlink" href="access">' + (CONTROLS.account==='admin'?
      (LANG==='en'?'Administrator · Sign out':'Администратор · Выйти'):
      (LANG==='en'?'Administrator login':'Войти как администратор')) + '</a>';
  }
  if (CONTROLS.tools!==false) html += '<a class="mlink" data-go="themes">' + v2Text('all_themes_page','все темы на витрине…') + '</a>';
  m.innerHTML = html;
  var btns = m.querySelectorAll('[data-voice-single],[data-voice-group],[data-voice-debug],[data-renderer],[data-v],[data-t],[data-m],[data-go],[data-lite],[data-live],[data-drag],[data-padclose],[data-saver],[data-lang]');
  for (var i = 0; i < btns.length; i++) btns[i].onclick = function(e){
    e.stopPropagation();
    if (this.hasAttribute('data-voice-single')||this.hasAttribute('data-voice-group')) {
      var kind=this.hasAttribute('data-voice-single')?'single':'group';
      saveOpt('wb-voice-'+kind+':'+encodeURIComponent(NAME),this.getAttribute('data-voice-'+kind));
      drawMenu();return;
    }
    if (this.hasAttribute('data-voice-debug')) {
      saveOpt('wb-voice-debug',this.getAttribute('data-voice-debug'));drawMenu();return;
    }
    if (this.hasAttribute('data-renderer')) return changeRenderer(this.getAttribute('data-renderer'));
    if (this.hasAttribute('data-go')) { location.href = 'themes' + (THEME ? '?theme=' + THEME : ''); return; }
    if (this.hasAttribute('data-t')) saveTheme(this.getAttribute('data-t'));
    else if (this.hasAttribute('data-m')) { MODE = this.getAttribute('data-m'); saveFold(); }
    else if (this.hasAttribute('data-lite')) saveLite(this.getAttribute('data-lite'));
    else if (this.hasAttribute('data-live')) { LIVE_MODE = this.getAttribute('data-live'); saveOpt('wb-panel-live', LIVE_MODE); drawMenu(); return; }
    else if (this.hasAttribute('data-drag')) { DRAG_MODE = this.getAttribute('data-drag'); saveOpt('wb-panel-drag', DRAG_MODE); tdMarks(); drawMenu(); return; }
    else if (this.hasAttribute('data-padclose')) { PADCLOSE_MODE = this.getAttribute('data-padclose'); saveOpt('wb-panel-padclose', PADCLOSE_MODE); drawMenu(); return; }
    else if (this.hasAttribute('data-lang')) { langSet(this.getAttribute('data-lang')); drawMenu(); return; }
    else if (this.hasAttribute('data-saver')) {
      if (this.getAttribute('data-saver') === 'now') { closeMenu(); saverShow(); return; }
      SAVER_MODE = this.getAttribute('data-saver'); saveOpt('wb-panel-saver', SAVER_MODE); drawMenu(); return;
    }
    else saveCols(this.getAttribute('data-v'));
    drawCols();
    drawMenu();
    refresh();
    restartPoll();
  };
}
// Нажатие мимо меню закрывает его (и не доходит до плитки под ним). Без
// PointerEvent (Firefox 68 на Android) - касанием и мышью.
function menuOutside(e){
  if (!menuOpen) return;
  var m = document.getElementById('navmenu');
  for (var n = e.target; n; n = n.parentNode) {
    if (n === m || (n.getAttribute && n.getAttribute('data-nav') === 'menu')) return;
  }
  closeMenu();
  e.preventDefault(); e.stopPropagation();
  shieldUntil = Date.now() + 350;
}
(window.PointerEvent ? ['pointerdown'] : ['touchstart', 'mousedown']).forEach(function(n){
  document.addEventListener(n, menuOutside, true);
});

/* ---------- замер (?perf=1, 1.45) ----------
   Для старого планшета: что браузер умеет, сколько весит обновление,
   сколько миллисекунд уходит на его разбор и вставку и как идёт прокрутка.
   Снимок экрана с этой плашкой - всё, что нужно для разбора. */
var PERF = CONTROLS.tools!==false && /[?&]perf=1(?:&|$)/.test(location.search);
var perfS = {beforeTap: [], press: [], touchFrame: [], apply: [], patched: 0, full: 0, bytes: 0, lean: 0, frames: [], why: {},
             parse: [], dom: [], paint: [], decode: [], read: [], download: [], prepared: [], cached: [], cold: [],
             total: 0, peak: 0, packets: 0, background: 0, readyHits: 0, changes: [0,0,0],
             tabs: [], tabWait: [], deltas: 0, hits: 0, taps: 0, missed: {}};
/* Вкладки (1.60, для п.9 и 20 бэклога): от нажатия до новой вкладки на
   экране - всего и из них ожидание ответа; нажатия, которые панель не
   приняла, и почему (защита после окна, прокрутка перед касанием). */
var perfTab = null, perfSample = null, perfWB = '', perfStart = Date.now();
var perfCpuTime = 0, perfPeriod = 0, perfPeak = 0, perfRss = 0, perfMaxRss = 0, perfSamples = 0;
function perfHost(r){
  if (!PERF || !r.headers || !r.headers.get) return;
  var raw = r.headers.get('X-Panel-Process');
  if (!raw) return;
  var a = raw.split(',').map(Number), prev = perfSample;
  if (a.length !== 3 || !a.every(isFinite) || (prev && a[0] <= prev[0])) return;
  if (prev && a[0] - prev[0] < 1) return;
  var cpu = prev && a[1] >= prev[1] ? ((a[1]-prev[1])*100/(a[0]-prev[0])).toFixed(1)+'%' : '…';
  if (prev && a[1] >= prev[1]) {
    perfPeriod += a[0]-prev[0];
    perfCpuTime += a[1]-prev[1];
    perfPeak = Math.max(perfPeak, 100*(a[1]-prev[1])/(a[0]-prev[0]));
  }
  perfRss += a[2]; perfMaxRss = Math.max(perfMaxRss,a[2]); perfSamples++;
  perfSample = a;
  perfWB = '\nПроцесс панели · CPU ' + cpu + ' · RSS ' + (a[2]/1024).toFixed(1) + ' МиБ';
  perfDraw();
}
function perfTabStart(cached){ if (PERF) perfTab = {t0: perfNow(), seq: reqSeq + 1, cached: cached}; }
function perfTabDone(seq, applyMs){
  if (!PERF || !perfTab || seq < perfTab.seq) return;
  var all = perfNow() - perfTab.t0;
  if (perfRun) perfSeries.push(all);
  if (perfTab.cached) perfS.hits++;
  if (perfTab.ready) perfS.readyHits++;
  perfAdd(perfTab.ready ? perfS.prepared : perfTab.cached ? perfS.cached : perfS.cold, all);
  perfS.tabs.push(all); perfS.tabWait.push(Math.max(0, all - applyMs));
  if (perfS.tabs.length > 30) { perfS.tabs.shift(); perfS.tabWait.shift(); }
  perfTab = null; perfDraw();
}
function perfTap(ok, t0){
  if (!PERF) return;
  perfS.taps++;
  if (!ok) {
    var why = (Date.now() < shieldUntil || t0 < shieldUntil) ? 'защита' : 'прокрутка';
    perfS.missed[why] = (perfS.missed[why] || 0) + 1;
  }
  perfDraw();
}
function perfNow(){ return window.performance && performance.now ? performance.now() : Date.now(); }
function perfApply(ms, patched, len){
  perfS.apply.push(ms); if (perfS.apply.length > 30) perfS.apply.shift();
  if (patched) perfS.patched++;
  else { perfS.full++; perfS.why[patchWhy || '?'] = (perfS.why[patchWhy || '?'] || 0) + 1; }
  perfDraw();
}
function perfWhyText(){
  var out = [];
  for (var k in perfS.why) if (perfS.why.hasOwnProperty(k)) out.push(k + ' ' + perfS.why[k]);
  return out.length ? ' (' + out.join(', ') + ')' : '';
}
function perfMissedText(){
  var out = [], n = 0;
  for (var k in perfS.missed) if (perfS.missed.hasOwnProperty(k)) { out.push(k + ' ' + perfS.missed[k]); n += perfS.missed[k]; }
  return n + (out.length ? ' (' + out.join(', ') + ')' : '');
}
function perfNet(text, lean, background){
  var len = window.Blob ? new Blob([text]).size : unescape(encodeURIComponent(text)).length;
  if (background) { perfS.background += len; return; }
  perfS.bytes = len; perfS.total += len; perfS.packets++;
  perfS.peak = Math.max(perfS.peak,len);
  if (lean) perfS.lean++;
}
function perfAdd(list, value){
  list.push(value);
  if (list.length > 30) list.shift();
}
var perfParse = 0, perfObserver = null;
function perfBeginDom(){
  perfParse = 0;
  if (!window.MutationObserver) return;
  if (!perfObserver) perfObserver = new MutationObserver(function(){});
  perfObserver.observe(host,{childList:true, attributes:true, characterData:true, subtree:true});
}
function perfEndDom(elapsed){
  perfAdd(perfS.parse,perfParse);
  perfAdd(perfS.dom,Math.max(0,elapsed-perfParse));
  if (perfObserver) {
    var changes = perfObserver.takeRecords();
    perfObserver.disconnect();
    for (var i=0;i<changes.length;i++) {
      var m = changes[i];
      perfS.changes[0] += m.addedNodes.length;
      perfS.changes[1] += m.removedNodes.length;
      if (m.type !== 'childList') perfS.changes[2]++;
    }
  }
  // Два rAF дают оценку задержки до следующего кадра, не время GPU.
  var start = perfNow();
  if (window.requestAnimationFrame && !document.hidden) requestAnimationFrame(function(){
    requestAnimationFrame(function(){
      if (!document.hidden) { perfAdd(perfS.paint,perfNow()-start); perfDraw(); }
    });
  });
}
function perfDetails(){
  var s = perfS;
  return '\nОбновления · медиана / максимум последних 30'
    + '\nДо заголовков (разовые запросы) ' + perfStat(s.download)
    + ' · чтение тела ' + perfStat(s.read) + ' · дельта JSON ' + perfStat(s.decode)
    + '\nНажатие → начало обработки ' + perfStat(s.beforeTap) + ' · до конца ' + perfStat(s.press) + ' · от входа в обработчик до 2-го кадра ' + perfStat(s.touchFrame)
    + '\nРазбор SVG ' + perfStat(s.parse) + ' · DOM и обработчики ' + perfStat(s.dom)
    + ' · после DOM до 2-го rAF ' + perfStat(s.paint)
    + '\nИзменения DOM за сеанс (+узлы / −узлы / атрибуты и текст) ' + s.changes.join(' / ')
    + '\nВкладки · подготовлено ' + s.readyHits + ' · время ' + perfStat(s.prepared)
    + ' · из текста ' + perfStat(s.cached) + ' · без кэша ' + perfStat(s.cold)
    + '\nТела ответов без сжатия, байт · среднее / максимум / сумма '
    + Math.round(s.total/Math.max(1,s.packets)) + ' / ' + s.peak + ' / ' + s.total + ' · фон ' + s.background
    + '\nWB среднее / пик · CPU ' + (perfPeriod ? (100*perfCpuTime/perfPeriod).toFixed(1)+' / '+perfPeak.toFixed(1)+'%' : '—')
    + ' · RSS ' + (perfSamples ? (perfRss/perfSamples/1024).toFixed(1)+' / '+(perfMaxRss/1024).toFixed(1)+' МиБ' : '—');
}
// Только заголовки, без имитации касаний по координатам и записи выбора.
var perfRun = null, perfSeries = [];
function perfStop(){
  if (!perfRun) return;
  clearTimeout(perfRun.timer);
  perfRun = null;
  perfBox.querySelector('.run').textContent = v2Text('test','10 переходов');
  perfDraw();
}
function perfTest(){
  if (perfRun) { perfStop(); return; }
  var current = host.querySelector('[data-tab="1"][data-folded="0"]');
  var next = host.querySelector('[data-tab="1"][data-folded="1"]');
  if (!current || !next || perfTab || host.classList.contains('wait')) return;
  perfSeries = [];
  var run = perfRun = {pair:[current.getAttribute('data-section'), next.getAttribute('data-section')], n:0};
  function advance(){
    if (run !== perfRun) return;
    if (document.hidden || panelBlocked || SECT_MODE !== 'tabs' || ov.classList.contains('open') ||
        (typeof saverOn !== 'undefined' && saverOn) || Date.now()-run.at > 12000) return perfStop();
    if (perfTab || fingerHeld() || host.classList.contains('wait')) {
      run.timer = setTimeout(advance,150);
      return;
    }
    var selected = host.querySelector('[data-tab="1"][data-folded="0"]');
    if (!selected || selected.getAttribute('data-section') !== run.pair[run.n%2] || run.n >= 10) return perfStop();
    var tabs = host.querySelectorAll('[data-tab="1"][data-folded="1"]');
    for (var i=0;i<tabs.length;i++) if (tabs[i].getAttribute('data-section') === run.pair[(run.n+1)%2]) {
      run.at = Date.now();
      perfBox.querySelector('.run').textContent = v2Text('stop','Стоп') + ' ' + (++run.n) + '/10';
      toggleSection(tabs[i],true);
      run.timer = setTimeout(advance,650);
      return;
    }
    perfStop();
  }
  run.at = Date.now();
  advance();
}
function perfReport(){
  perfRender();
  return perfBox.querySelector('.summary').textContent + perfDetails();
}
function perfSave(){
  var btn = this;
  if (perfRun) { btn.textContent = v2Text('wait','Дождитесь теста'); return; }
  function median(a){
    return a.length ? Math.round(a.slice().sort(function(x,y){ return x-y; })[Math.floor(a.length/2)]) : null;
  }
  var s = perfS, mode = fastTabs() ? 'V2 + DOM' : CONTROLS.renderer.toUpperCase();
  var data = {mode:mode, text:perfReport(), metrics:[
    perfSeries.length, median(perfSeries), median(s.tabs), median(s.apply), median(s.parse),
    median(s.dom), median(s.paint), s.packets ? Math.round(s.total/s.packets) : null,
    perfPeriod ? Math.round(100*perfCpuTime/perfPeriod) : null,
    perfSamples ? Math.round(perfRss/perfSamples/1024) : null
  ]};
  var xhr = new XMLHttpRequest();
  xhr.open('POST','api/diagnostics');
  xhr.timeout = 12000;
  xhr.setRequestHeader('Content-Type','application/json');
  xhr.setRequestHeader('X-WB-Editor','1');
  btn.disabled = true;
  btn.textContent = v2Text('saving','Сохранение…');
  xhr.onloadend = function(){
    btn.disabled = false;
    btn.textContent = xhr.status === 201 ? v2Text('saved','Сохранено на WB') : v2Text('retry','Ошибка · повторить');
    setTimeout(function(){ if (!btn.disabled) btn.textContent = v2Text('save','Сохранить на WB'); },3000);
  };
  xhr.send(JSON.stringify(data));
}
function perfCopy(){
  var report = perfReport();
  var button = this;
  function done(){ button.textContent = v2Text('copied','Скопировано'); setTimeout(function(){button.textContent=v2Text('copy','Копировать отчёт');},1800); }
  function legacy(){
    var field = document.createElement('textarea');
    field.value = report;
    field.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
    document.body.appendChild(field);
    field.select(); field.setSelectionRange(0,report.length);
    var copied = false;
    try { copied = document.execCommand('copy'); } catch(e) {}
    document.body.removeChild(field);
    if (copied) done(); else window.prompt(v2Text('manual','Скопируйте отчёт'),report);
  }
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(report).then(done,legacy);
  else legacy();
}
function perfStat(a){
  if (!a.length) return '—';
  var b = a.slice().sort(function(x, y){ return x - y; });
  return Math.round(b[Math.floor(b.length / 2)]) + ' / ' + Math.round(b[b.length - 1]) + ' мс';
}
function perfFeatures(){
  var out = [], d = document.createElement('div');
  out.push('PointerEvent ' + (window.PointerEvent ? 'да' : 'НЕТ'));
  var cssOk = window.CSS && CSS.supports;
  out.push('CSS-переменные ' + (cssOk && CSS.supports('--a', '0') ? 'да' : 'НЕТ'));
  out.push('blur фона ' + (cssOk && (CSS.supports('backdrop-filter', 'blur(2px)') ||
                                      CSS.supports('-webkit-backdrop-filter', 'blur(2px)')) ? 'да' : 'нет'));
  // gap у флекса: два квадрата по 1px с промежутком 1px - высота 3
  d.style.cssText = 'display:flex;flex-direction:column;gap:1px;position:absolute;visibility:hidden';
  d.appendChild(document.createElement('div')); d.appendChild(document.createElement('div'));
  d.firstChild.style.height = d.lastChild.style.height = '1px';
  document.body.appendChild(d);
  out.push('gap у флекса ' + (d.scrollHeight === 3 ? 'да' : 'НЕТ'));
  document.body.removeChild(d);
  out.push('SMIL ' + (document.createElementNS && typeof document.createElementNS(
    'http://www.w3.org/2000/svg', 'animate').beginElement === 'function' ? 'да' : 'НЕТ'));
  return out.join(' · ');
}
var perfBox = null, perfFeat = '';
var perfQueued = false;
function perfDraw(){
  if (!PERF || perfQueued) return;
  perfQueued = true;
  // Частые перезаписи длинного отчёта тормозят измеряемый кадр.
  setTimeout(function(){
    perfQueued = false;
    if (!perfBox || !perfBox.classList.contains('mini')) perfRender();
  }, 250);
}
function perfRender(){
  if (!perfBox) {
    perfBox = document.createElement('div'); perfBox.id = 'perf';
    perfBox.innerHTML = '<button type="button" class="save">Сохранить на WB</button> <a href="diagnostics">Отчёты</a> <button type="button" class="copy">Копировать отчёт</button> <button type="button" class="more">Подробнее</button> <button type="button" class="run">10 переходов</button> <button type="button" class="fold">Свернуть</button><div class="summary"></div><div class="details" hidden></div>';
    var buttons = ['save','reports','copy','more','test','fold'];
    var items = perfBox.querySelectorAll('button,a');
    for (var i=0;i<items.length;i++) items[i].textContent = v2Text(buttons[i],items[i].textContent);
    perfBox.querySelector('.run').onclick = perfTest;
    perfBox.querySelector('.save').onclick = perfSave;
    perfBox.querySelector('.copy').onclick = perfCopy;
    perfBox.querySelector('.more').onclick = function(){
      var d = perfBox.querySelector('.details');
      d.hidden = !d.hidden;
      this.textContent = d.hidden ? v2Text('more','Подробнее') : v2Text('less','Кратко');
    };
    perfBox.querySelector('.fold').onclick = function(){
      perfDraw();
      this.textContent = perfBox.classList.toggle('mini') ? v2Text('expand','Замеры') : v2Text('fold','Свернуть');
    };
    document.body.appendChild(perfBox);
    perfFeat = perfFeatures();
  }
  perfBox.querySelector('.run').hidden = SECT_MODE !== 'tabs';
  var ua = navigator.userAgent.replace(/^Mozilla\/5\.0 /, '');
  perfBox.querySelector('.summary').textContent = ua + '\n' + perfFeat
    + '\nверсия панели ' + APP + (LITE ? ' · облегчённо' + (LITE_MODE === 'auto' ? ' (авто)' : '') : '')
    + ' · тема ' + (rootTheme() || '?') + ' · ' + CONTROLS.renderer
    + (fastTabs() ? ' · подготовка вкладок' : '')
    + '\nобновление: разбор+вставка ' + perfStat(perfS.apply) + ' (медиана / худшее)'
    + '\n  точечно ' + perfS.patched + ' (со сдвигом ' + perfMerged + (TEXT_PARTS ? (HTML_PARTS ? '' : ', части XML') : ', через разбор') + '), целиком ' + perfS.full + perfWhyText()
    + ', без головы ' + perfS.lean + ', дельт ' + perfS.deltas
    + ', вкладок из кэша ' + perfS.hits
    + ', последнее ' + Math.round(perfS.bytes / 1024) + ' КБ'
    + '\nпрокрутка: кадр ' + perfStat(perfS.frames) + (perfS.frames.length ? '' : ' — полистайте панель')
    + '\nвкладка: ' + (perfS.tabs.length ? perfStat(perfS.tabs) + ', до обработки ' + perfStat(perfS.tabWait)
                                           : '— переключите вкладки')
    + (perfSeries.length ? '\nАвтотест · ' + perfSeries.length + '/10 · ' + perfStat(perfSeries) : '')
    + '\nнажатий по заголовкам ' + perfS.taps + ', не принято ' + perfMissedText() + perfWB
    + '\nСеанс ' + Math.floor((Date.now()-perfStart)/60000) + ' мин · DOM ' + host.getElementsByTagName('*').length;
  perfBox.querySelector('.details').textContent = perfDetails();
}
/* Кадры прокрутки: пока страницу листают, меряем промежутки между кадрами. */
var perfLast = 0, perfUntil = 0, perfRaf = false;
function perfFrame(t){
  if (perfLast) { perfS.frames.push(t - perfLast); if (perfS.frames.length > 120) perfS.frames.shift(); }
  perfLast = t;
  if (perfNow() < perfUntil) requestAnimationFrame(perfFrame);
  else { perfRaf = false; perfLast = 0; perfDraw(); }
}
if (PERF) {
  window.addEventListener('scroll', function(){
    perfUntil = perfNow() + 400;
    if (!perfRaf && window.requestAnimationFrame) { perfRaf = true; requestAnimationFrame(perfFrame); }
  }, {passive: true});
  setTimeout(perfDraw, 500);
}

/* INTERACTIVE - задаётся в wrapper.html (подставляет сервер) */
window.addEventListener('resize', function(){ if (DOCK) dockBar(); if (!DEMO) navScale(); });
var host = document.getElementById('host'), err = document.getElementById('err');
var ov = document.getElementById('ov');
var paused = false, press = null;

/* ---------- предохранители касаний ----------
   Плитки ловят нажатие парой pointerdown/pointerup, а не click, - так
   работает долгое нажатие. Обратная сторона: браузер не отсеивает за нас
   касания, которые нажатиями не были.

   Касание, остановившее инерционную прокрутку. Палец не двигался, порог
   сдвига не превышен, отмены не было - для плитки это обычное короткое
   нажатие, и выключатель щёлкал. Поэтому помним, когда страница или
   оверлей последний раз прокручивались: прокрутка перед касанием или во
   время него означает, что человек листал, а не нажимал.

   Касание сразу после закрытия оверлея. Окно закрылось, панель тут же
   снова принимает касания - и второе касание, или запоздалые события
   браузера от первого, уходят в плитку под пальцем. Поэтому пока окно
   открыто и ещё немного после, панель касаний не принимает вовсе. */
var SCROLL_GAP = 250, SHIELD_MS = 450;
var lastScroll = 0, lastDown = 0, shieldUntil = 0, fingerDown = false;
// Прокрутка не всплывает, поэтому слушаем на перехвате: так ловится и
// страница, и оверлей со своей полосой прокрутки.
document.addEventListener('scroll', function(){ lastScroll = Date.now(); },
                          {capture:true, passive:true});

/* Старые браузеры без PointerEvent (Android WebView до Chrome 55). Там
   плитки слушают и касания, и мышь, а браузер после каждого касания
   досылает «мышиные» mousedown/mouseup в ту же точку. Нажатие
   отрабатывало дважды: выключатель щёлкал туда и обратно, окно
   протечки или списка открывалось и тут же закрывалось - запоздалый
   mousedown приходился уже на фон окна. Мышиные события сразу после
   касания глушим здесь, на перехвате, раньше всех остальных
   обработчиков. click не трогаем: на нём живут кнопки окон. */
if (!window.PointerEvent) {
  var lastTouchAt = 0;
  ['touchstart', 'touchend', 'touchcancel'].forEach(function(n){
    document.addEventListener(n, function(){ lastTouchAt = Date.now(); }, true);
  });
  ['mousedown', 'mouseup', 'mousemove'].forEach(function(n){
    document.addEventListener(n, function(e){
      if (Date.now() - lastTouchAt < 800) {
        if (e.stopImmediatePropagation) e.stopImmediatePropagation();
        e.stopPropagation();
      }
    }, true);
  });
}

/* Можно ли считать касание, начатое в t0, нажатием. */
function tapOk(t0){
  t0 = t0 || lastDown || Date.now();
  if (Date.now() < shieldUntil || t0 < shieldUntil) return false;
  return lastScroll < t0 - SCROLL_GAP;
}

/* Палец на экране. Пока он там, разметку панели не подменяем: если
   замена приходится между касанием и отпусканием, элемент, на котором
   начали, исчезает, и нажатие пропадает целиком. Отсюда были «иногда не
   попадаю по заголовку». Отложенная картинка ставится сразу после
   отпускания - с небольшой задержкой, чтобы успел пройти click. */
function fingerOn(){ fingerDown = true; lastDown = Date.now(); }
function fingerOff(){
  fingerDown = false;
  if (pendingSvg) setTimeout(flushPending, 120);
}
if (window.PointerEvent) {
  document.addEventListener('pointerdown', fingerOn, true);
  document.addEventListener('pointerup', fingerOff, true);
  document.addEventListener('pointercancel', fingerOff, true);
} else {
  ['touchstart', 'mousedown'].forEach(function(e){
    document.addEventListener(e, fingerOn, true);
  });
  ['touchend', 'touchcancel', 'mouseup'].forEach(function(e){
    document.addEventListener(e, fingerOff, true);
  });
}
// Палец «на экране» дольше десяти секунд - значит, отпускание потерялось
// (ушли из окна, переключили приложение). Обновления не должны встать
// из-за этого навсегда. Но палец, который ещё двигается, - на месте: до
// 1.59 уставку вели по плитке дольше 10 с, обновление подменяло плитку
// серверной, и цифра слетала на прежнюю. Идущий жест держит тоже.
var fingerMoveAt = 0;
(window.PointerEvent ? ['pointermove'] : ['touchmove', 'mousemove']).forEach(function(n){
  document.addEventListener(n, function(){ if (fingerDown) fingerMoveAt = Date.now(); },
                            {capture: true, passive: true});
});
function fingerHeld(){
  if (!fingerDown) return false;
  if (typeof press !== 'undefined' && press && press.drag) return true;
  return Date.now() - Math.max(lastDown, fingerMoveAt) < 10000;
}

/* Координаты события.
   ВАЖНО про touchend: у него список touches ПУСТОЙ - палец уже оторван.
   Пустой TouchList при этом истинный, поэтому наивная проверка
   "ev.touches ? ev.touches[0] : ev" давала undefined и падала на .clientX.
   Из-за этого ползунки двигались, а значение не отправлялось: исключение
   происходило ровно в момент отпускания, до вызова pub(). */
function evPoint(ev){
  if(ev.touches && ev.touches.length) return ev.touches[0];
  if(ev.changedTouches && ev.changedTouches.length) return ev.changedTouches[0];
  return ev;
}

function flash(t){ err.textContent=t; err.style.display='block';
  setTimeout(function(){ err.style.display='none'; }, 2600); }

var panelBlocked = false, commandEpoch = 0;
function pub(topic, value){
  if (panelBlocked) return Promise.reject(new Error('Нет связи: управление недоступно'));
  var url = 'api/publish', body = {topic:topic, value:String(value)};
  var ref = /^@v2\/([^/]+)\/(t[0-9]+)\/([0-9a-f]{24})\/([a-z_]+)$/.exec(topic);
  if(ref){
    url = 'api/v2/panels/' + ref[1] + '/action';
    body = {slot:ref[2], revision:ref[3], action:ref[4], args:{value:String(value)}};
  }
  return fetch(url, {method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)
  }).then(function(r){
    if(!r.ok) return r.json().then(function(j){ throw new Error(j.error||r.status); });
  });
}

function brightnessRaw(node, fraction, maximum){
  var minimum = parseFloat(node.getAttribute('data-bright-min') || '0');
  return Math.round(minimum + fraction * (maximum - minimum));
}

if (CONTROLS.v2 && /[?&]fallback=(type|api|empty|version|timeout|render)(&|$)/.test(location.search)) {
  var noticeV2 = document.createElement('div');
  noticeV2.setAttribute('role','status');
  noticeV2.style.cssText = 'position:fixed;bottom:15px;left:5%;right:5%;z-index:200;background:#242e3e;color:white;padding:12px;border-radius:12px;text-align:center';
  var paramsV2 = new URL(location.href).searchParams;
  var kindsV2 = (paramsV2.get('kinds') || '').split(',').filter(function(k){return /^[a-z0-9_]{1,32}$/.test(k);});
  var reasonsV2 = {type:'V2 пока не поддерживает эти плитки — '+(kindsV2.slice(0,23).join(', ') || 'неизвестный тип'),
    api:'Не удалось получить данные V2', empty:'В панели нет плиток', version:'Версия данных несовместима с V2',
    timeout:'Сервер V2 не ответил за 8 секунд', render:'Не удалось отобразить данные V2'};
  noticeV2.textContent = 'Открыта V1. '+reasonsV2[paramsV2.get('fallback')]+'.';
  noticeV2.style.overflowWrap = 'anywhere';
  document.body.appendChild(noticeV2);
  setTimeout(function(){ noticeV2.remove(); }, 6500);
  var cleanV2 = new URL(location.href);
  cleanV2.searchParams.delete('fallback');
  cleanV2.searchParams.delete('kinds');
  history.replaceState(history.state, '', cleanV2.href);
}
