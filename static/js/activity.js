/* Активности (с 1.97): уведомления и таймеры — первым разделом панели.
   Источник правды - демон (/api/activity); страница только показывает
   список и шлёт действия по id. Порядок приходит готовым: события по
   времени появления, ниже таймеры, самый скоро заканчивающийся - последним.

   Заголовок «Активности» и место под список рисует панель (SVG): раздел
   сворачивается и раскрывается тем же механизмом, что и остальные. Страница
   поверх кладёт бейдж/чип/«+» на заголовок раздела, а сам список — на
   зарезервированную область (data-act-area). warning и alarm дают строку
   сверху страницы; alarm, кроме того, сам раскрывает раздел и свою строку.
   Отдельного экрана тревоги нет: камера и кнопки - в раскрытой строке. */
(function(){
function tr(ru, en){ return typeof LANG !== 'undefined' && LANG === 'en' ? en : ru; }
var A = {rev: 0, items: [], max: 'none', count: 0, skew: 0};
var expanded = '', seen = {}, first = true, scrollTo = '';
var list, head, strip, actHeight = 0;

function p2(n){ return (n < 10 ? '0' : '') + n; }
function esc(s){ return String(s == null ? '' : s).replace(/[&<>\"]/g, function(c){
  return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;'}[c]; }); }
function now(){ return Date.now() / 1000 + A.skew; }
function hm(t){ var d = new Date(t * 1000); return d.getHours() + ':' + p2(d.getMinutes()); }
function hms(t){ var d = new Date(t * 1000); return p2(d.getHours()) + ':' + p2(d.getMinutes()) + ':' + p2(d.getSeconds()); }
function left(t){
  if (t.done) return 0;
  return t.paused_left != null ? t.paused_left : Math.max(0, t.end - now());
}
function fmtLeft(s){
  s = Math.max(0, Math.ceil(s));
  var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), c = s % 60;
  return h ? h + ':' + p2(m) + ':' + p2(c) : m + ':' + p2(c);
}
function fmtDur(s){
  var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), c = s % 60;
  if (h) return h + tr(' ч', ' h') + (m ? ' ' + m + tr(' мин', ' min') : '');
  if (m) return m + tr(' мин', ' min') + (c ? ' ' + c + tr(' с', ' s') : '');
  return c + tr(' с', ' s');
}
function snoozed(i){ return !!i.snoozed_until && i.snoozed_until > now(); }
function isAlarm(i){ return i.kind === 'timer' ? i.done : i.severity === 'alarm'; }
function isAttn(i){ return !snoozed(i) && (isAlarm(i) || i.severity === 'warning'); }
function running(){
  return A.items.filter(function(i){ return i.kind === 'timer' && !i.done; })
    .sort(function(a, b){ return left(a) - left(b); });
}
/* Ближайший идущий таймер - наружу (1.97.5): заставка показывает его
   остаток под часами (idle.js, saverTick). Данные те же, что у чипа. */
window.actNextTimer = function(){
  var all = running(), t = all[0];
  return t ? {left: left(t), name: t.name || tr('Таймер', 'Timer'), more: all.length - 1} : null;
};
/* Тревоги для заставки (1.97.6): самая важная строка warning/alarm и
   число остальных — тем же отбором, что верхняя полоса страницы. */
window.actAlarms = function(){
  var att = A.items.filter(isAttn).sort(function(a, b){ return (b.t || 0) - (a.t || 0); });
  if (!att.length) return null;
  var al = att.filter(isAlarm)[0], top = al || att[0];
  return {alarm: !!al,
          text: top.kind === 'timer' ? tr('Время вышло: ', 'Time’s up: ') + (top.name || tr('таймер', 'timer')) : top.title,
          detail: top.kind === 'timer' ? '' : (top.text || ''),
          more: att.length - 1};
};

/* Раздел «Уведомления» в панели: его рисует сервер, страница лишь читает
   состояние свёртки и (по тревоге) просит раскрыть. */
function sectionEl(){
  var host = document.getElementById('host');
  return (host && host.querySelector('[data-section="activities"]')) ||
    document.querySelector('#tabdock [data-section="activities"]');
}
function isOpen(){
  var sec = sectionEl();
  var host = document.getElementById('host');
  return !!host && !!host.querySelector('[data-act-area]') &&
    (!sec || sec.getAttribute('data-folded') !== '1');
}
function openSection(){
  var sec = sectionEl();
  if (sec && sec.getAttribute('data-folded') === '1' && typeof toggleSection === 'function')
    toggleSection(sec);
}

/* Кромка: скруглённый прямоугольник от середины верха по часовой,
   убывает вместе с остатком. Та же форма у чипа, строки и плитки часов. */
function rimPath(w, h, r, sw){
  var i = sw / 2 + .5; r = Math.max(2, Math.min(r - i, h / 2 - i));
  return 'M' + w / 2 + ' ' + i + 'H' + (w - i - r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (w - i) + ' ' + (i + r) +
    'V' + (h - i - r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (w - i - r) + ' ' + (h - i) +
    'H' + (i + r) + 'A' + r + ' ' + r + ' 0 0 1 ' + i + ' ' + (h - i - r) +
    'V' + (i + r) + 'A' + r + ' ' + r + ' 0 0 1 ' + (i + r) + ' ' + i + 'Z';
}
function rimSvg(w, h, r, f, sw, done){
  var d = rimPath(w, h, r, sw);
  // Цвет и fill задаём и атрибутами: стили встроенного SVG не должны
  // случайно перекрыть кромку на заставке в старом браузере.
  return '<path d="' + d + '" class="rim-bg' + (done ? ' done' : '') + '" fill="none" stroke="' +
    (done ? '#E5484D' : 'rgba(127,135,150,.25)') + '" stroke-width="' + sw + '"/>' +
    (f > .001 ? '<path d="' + d + '" class="rim-fg" fill="none" stroke="#38C6B4" stroke-linecap="round" stroke-width="' + sw +
      '" pathLength="1000" stroke-dasharray="' + (f * 1000).toFixed(1) + ' 1000" stroke-dashoffset="0"/>' : '');
}
function drawRims(root){
  if (!root) return;
  [].forEach.call(root.querySelectorAll('svg[data-rim]'), function(svg){
    var t = byId(svg.getAttribute('data-rim')); if (!t) return;
    // clientWidth/Height, а не offset* (1.97.5): у строки в светлой теме
    // есть рамка border 1px, и offset* её включают, а абсолютный svg
    // размером 100% - нет. viewBox получался на 2px больше элемента, и
    // кромка «плыла» относительно строки. Округление - от субпиксельной
    // ряби обводки при перерисовке каждую секунду.
    var w = Math.round(svg.parentNode.clientWidth), h = Math.round(svg.parentNode.clientHeight);
    if (!w || !h) return;
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    svg.innerHTML = rimSvg(w, h, +svg.getAttribute('data-r') || 12,
      t.duration ? Math.min(1, left(t) / t.duration) : 0, 3, t.done);
  });
}
function byId(id){ for (var k = 0; k < A.items.length; k++) if (A.items[k].id === id) return A.items[k]; return null; }

/* ---------- сеть ---------- */
function post(url, body){
  return fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
                     body: JSON.stringify(body || {})})
    .then(function(r){ return r.json().then(function(j){ if (!r.ok) throw new Error(j.error || r.status); return j; }); })
    .then(apply)
    .catch(function(e){ if (typeof flash === 'function') flash(tr('Активности: ', 'Notifications: ') + e.message); });
}
function poll(){
  fetch('api/activity?since=' + A.rev + '&wait=20&t=' + Date.now(), {cache: 'no-store'})
    .then(function(r){ return r.ok ? r.json() : null; })
    .then(function(j){ if (j) apply(j); setTimeout(poll, j ? 50 : 5000); })
    .catch(function(){ setTimeout(poll, 5000); });
}
function apply(j){
  A.skew = j.now - Date.now() / 1000;
  A.rev = j.rev; A.items = j.items || []; A.max = j.max; A.count = j.count;
  // Новая тревога раскрывает раздел и свою строку; уже виденные (в том числе
  // до перезагрузки страницы) - нет, иначе закрыть её нельзя.
  A.items.forEach(function(i){
    var key = i.id + ':' + (i.kind === 'timer' ? (i.done ? 'done' : 'run') : i.t);
    if (!seen[key] && !first && isAttn(i) && isAlarm(i)) {
      openSection(); expanded = i.id; scrollTo = i.id; beep();
    }
    seen[key] = 1;
  });
  first = false;
  render();
}

var AC = null;
function beep(){
  try {
    AC = AC || new (window.AudioContext || window.webkitAudioContext)();
    [0, .35, .7].forEach(function(dt){
      var o = AC.createOscillator(), g = AC.createGain();
      o.frequency.value = 880; o.connect(g); g.connect(AC.destination);
      g.gain.setValueAtTime(.15, AC.currentTime + dt);
      g.gain.exponentialRampToValueAtTime(.001, AC.currentTime + dt + .25);
      o.start(AC.currentTime + dt); o.stop(AC.currentTime + dt + .26);
    });
  } catch(e) {}
}

/* ---------- отрисовка ---------- */
var SW_IC = '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="13.5" r="7.5"/><path d="M12 13.5V9.5M10 2.5h4M18.5 6.5l1.5-1.5"/></svg>';
var BELL = '<svg viewBox="0 0 24 24" fill="#fff"><path d="M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22Zm7-6v-5a7 7 0 0 0-5.5-6.84V3.5a1.5 1.5 0 0 0-3 0v.66A7 7 0 0 0 5 11v5l-2 2v1h18v-1l-2-2Z"/></svg>';
function btn(label, act, id, extra, cls){
  return '<button class="abtn' + (cls ? ' ' + cls : '') + '" data-a="' + act + '" data-id="' + esc(id) + '"' + (extra || '') + '>' + label + '</button>';
}
function timerTx(i){
  if (i.done) return fmtDur(i.duration) + tr(' · закончился в ', ' · ended at ') + hm(i.end);
  if (i.paused_left != null) return tr('пауза · из ', 'paused · of ') + fmtDur(i.duration);
  return tr('из ', 'of ') + fmtDur(i.duration) + tr(' · до ', ' · until ') + hm(i.end);
}
function rowHtml(i){
  var exp = expanded === i.id, acts = '';
  if (i.kind === 'timer') {
    if (exp && i.done) acts = btn(tr('+1 мин', '+1 min'), 't-add', i.id, ' data-sec="60"') + btn(tr('+5 мин', '+5 min'), 't-add', i.id, ' data-sec="300"') + btn(tr('Стоп', 'Stop'), 't-stop', i.id, '', 'pri');
    else if (exp) acts = (i.paused_left != null ? btn(tr('Продолжить', 'Resume'), 't-resume', i.id) : btn(tr('Пауза', 'Pause'), 't-pause', i.id)) +
      btn(tr('+1 мин', '+1 min'), 't-add', i.id, ' data-sec="60"') + btn(tr('Стоп', 'Stop'), 't-stop', i.id, '', 'pri');
    return '<div class="arow timer' + (i.done ? ' done' : '') + (exp ? ' exp' : '') + '" data-a="row" data-id="' + esc(i.id) + '">' +
      '<svg class="rowrim" data-rim="' + esc(i.id) + '" data-r="14"></svg><div class="ic timer">' + SW_IC + '</div>' +
      '<div class="tt">' + esc(i.name || tr('Таймер', 'Timer')) + (i.done ? tr(' — время вышло', ' — time’s up') : '') + '</div>' +
      '<div class="rem" data-rem="' + esc(i.id) + '">' + fmtLeft(left(i)) + '</div>' +
      '<div class="tx" data-tx="' + esc(i.id) + '">' + timerTx(i) + '</div>' +
      (acts ? '<div class="acts">' + acts + '</div>' : '') + '</div>';
  }
  var sz = snoozed(i);
  if (exp) {
    (i.actions || []).forEach(function(a, n){ acts += btn(esc(a.label), 'action', i.id, ' data-n="' + n + '"', 'mq'); });
    if (sz) acts += btn(tr('Вернуть', 'Restore'), 'snooze', i.id, ' data-min="0"');
    else if (i.severity !== 'info') acts += btn(tr('Отложить 5 мин', 'Snooze 5 min'), 'snooze', i.id, ' data-min="5"') + btn(tr('30 мин', '30 min'), 'snooze', i.id, ' data-min="30"');
    acts += btn(tr('Закрыть', 'Dismiss'), 'dismiss', i.id, '', 'pri');
  }
  var cam = exp && i.snapshot ? '<img class="cam" src="' + esc(i.snapshot.replace(/^\//, '')) + '?t=' + Math.floor(Date.now() / 5000) + '" alt="' + tr('Кадр камеры', 'Camera frame') + '">' : '';
  var ic = i.severity === 'info' ? 'i' : i.severity === 'warning' ? '!' : BELL;
  return '<div class="arow ' + i.severity + (exp ? ' exp' : '') + (sz ? ' snz' : '') + '" data-a="row" data-id="' + esc(i.id) + '">' +
    '<div class="ic ' + i.severity + '">' + ic + '</div><div class="tt">' + esc(i.title) + '</div>' +
    '<div class="tm">' + (sz ? tr('отложено до ', 'snoozed until ') + hm(i.snoozed_until) : hms(i.t)) + '</div>' +
    '<div class="tx">' + esc(i.text) + '</div>' + cam +
    (exp && i.source ? '<div class="src">' + esc(i.source) + '</div>' : '') +
    (acts ? '<div class="acts">' + acts + '</div>' : '') +
    (i.severity === 'info' && !exp ? '<button class="x" data-a="dismiss" data-id="' + esc(i.id) + '" aria-label="' + tr('Закрыть', 'Dismiss') + '">×</button>' : '') + '</div>';
}
function chipHtml(){
  var t = running(); if (!t.length) return '';
  return '<span class="tchip" data-a="t-row" data-id="' + esc(t[0].id) + '"><svg data-rim="' + esc(t[0].id) + '" data-r="11"></svg>' +
    '<span data-rem="' + esc(t[0].id) + '">' + fmtLeft(left(t[0])) + '</span>' +
    (t.length > 1 ? '<span class="more">+' + (t.length - 1) + '</span>' : '') + '</span>';
}
function themeLt(){
  // Тема известна только после первой картинки панели - сверяемся каждый тик.
  var th = typeof rootTheme === 'function' ? rootTheme() : '';
  var lt = !!PAGE_BG[th] && !DARK_THEME[th];
  if (list) list.classList.toggle('lt', lt);
  if (head) head.classList.toggle('lt', lt);
}
function position(){
  // Оверлеи — дети обёртки #actwrap (position:relative), координаты считаются
  // от неё как разница getBoundingClientRect: не зависят от прокрутки и от
  // того, кто прокручивается (окно или тело), поэтому на iOS/PWA не съезжают.
  var host = document.getElementById('host'); if (!host) return;
  var wrap = host.parentNode;
  var sec = host.querySelector('[data-section="activities"]');
  var area = host.querySelector('[data-act-area]');
  if (sec && sec.getAttribute('data-tab') && !area) {
    if (head) head.style.display = 'none';
    if (list) list.classList.remove('open');
    return;
  }
  var w = wrap.getBoundingClientRect();
  // Бейдж/чип — поверх заголовка раздела. Во вкладках заголовка нет,
  // а на маленькой вкладке им не место.
  if (head && sec && !sec.getAttribute('data-tab')) {
    var r = sec.getBoundingClientRect();
    head.style.left = (r.left - w.left) + 'px';
    head.style.top = (r.top - w.top) + 'px';
    head.style.width = r.width + 'px';
    head.style.height = r.height + 'px';
    head.style.display = '';
  } else if (head) {
    head.style.display = 'none';
  }
  if (list) list.classList.toggle('open', isOpen());
  if (list && area && isOpen()) {
    var a = area.getBoundingClientRect();
    list.style.left = (a.left - w.left) + 'px';
    list.style.top = (a.top - w.top) + 'px';
    list.style.width = a.width + 'px';
    list.style.height = a.height + 'px';
  }
}

/* Фактическая высота нужна серверу: SVG владеет раскладкой и должен сдвинуть
   следующие разделы, а не обрезать HTML-список. Расстояние от начала первой строки
   до конца кнопки учитывает дробные пиксели и фактические отступы.
   Прокрутка сдвигает обе границы одинаково. */
function measureHeight(){
  if (!list || !isOpen() || !list.firstElementChild) return 0;
  var top = list.firstElementChild.getBoundingClientRect().top;
  var bottom = list.lastElementChild.getBoundingClientRect().bottom;
  return Math.min(4000, Math.ceil(bottom - top + 2));
}
var rowObserver;
function syncHeight(){
  var h = measureHeight();
  if (h === actHeight) return;
  actHeight = h;
  // Только смена фактической высоты требует нового SVG. Секундный тик
  // таймера сюда не попадает, а panelbound после ответа завершается без
  // нового запроса, потому что измеренная высота уже совпадает с actHeight.
  if (h && typeof refresh === 'function') refresh(true);
}
window.actPanelHeight = function(){ return actHeight; };

function render(){
  if (!list || !head) return;
  var open = isOpen();
  head.innerHTML = '<span class="badge sev-' + A.max + '">' + A.count + '</span>' +
    chipHtml();
  list.classList.toggle('open', open);
  if (rowObserver) rowObserver.disconnect();
  list.innerHTML = open ? (A.items.length ? A.items.map(rowHtml).join('') : '<div class="empty">' + tr('Нет уведомлений', 'No notifications') + '</div>') +
    '<div class="aadd"><button class="add" data-a="new" aria-label="' + tr('Новый таймер', 'New timer') + '">+</button></div>' : '';
  themeLt();
  position();
  renderStrip();
  drawRims(head); drawRims(list);
  clockTiles();
  if (scrollTo && open) {
    var row = list.querySelector('.arow[data-id="' + scrollTo + '"]');
    if (row && row.scrollIntoView) row.scrollIntoView({block: 'center', behavior: 'smooth'});
    scrollTo = '';
  }
  // В старом Firefox нет aspect-ratio: высота камеры появляется только после
  // загрузки кадра. Это отдельное изменение содержимого, а не повод для
  // периодической перерисовки всей панели.
  [].forEach.call(list.querySelectorAll('.cam'), function(cam){
    cam.addEventListener('load', syncHeight);
    if (cam.complete) setTimeout(syncHeight, 0);
  });
  if (open && window.ResizeObserver) {
    if (!rowObserver) rowObserver = new ResizeObserver(syncHeight);
    [].forEach.call(list.children, function(row){ rowObserver.observe(row, {box: 'border-box'}); });
  }
  syncHeight();
}
function renderStrip(){
  var att = A.items.filter(isAttn).sort(function(a, b){ return (b.t || 0) - (a.t || 0); });
  var al = att.filter(isAlarm)[0], top = al || att[0];
  document.documentElement.classList.toggle('act-strip', !!top);
  if (!top) { strip.className = ''; strip.innerHTML = ''; return; }
  strip.className = 'on ' + (al ? 'alarm' : 'warn');
  strip.setAttribute('data-id', top.id);
  var title = top.kind === 'timer' ? tr('Время вышло: ', 'Time’s up: ') + (top.name || tr('таймер', 'timer')) : top.title;
  strip.innerHTML = '<span class="s-ic">' + (al ? '!!' : '!') + '</span><span class="s-t">' + esc(title) +
    (top.text && top.kind !== 'timer' ? ' — ' + esc(top.text) : '') + '</span>' +
    (att.length > 1 ? '<span class="s-n">+' + (att.length - 1) + '</span>' : '') + '<span class="s-go">›</span>';
}
function tick(){
  if (!list) return;
  [].forEach.call(list.querySelectorAll('[data-rem]'), function(e){
    var t = byId(e.getAttribute('data-rem')); if (t) e.textContent = fmtLeft(left(t));
  });
  if (head) [].forEach.call(head.querySelectorAll('[data-rem]'), function(e){
    var t = byId(e.getAttribute('data-rem')); if (t) e.textContent = fmtLeft(left(t));
  });
  themeLt();
  position();   // панель могла перерисоваться (свёртка, вкладки)
  if (!window.ResizeObserver && isOpen()) syncHeight();
  drawRims(head); drawRims(list);
  clockTiles();
  // Таймер вышел по часам страницы раньше, чем пришла ревизия, - спросим сами.
  if (running().some(function(t){ return t.paused_left == null && t.end <= now(); })) {
    fetch('api/activity?t=' + Date.now(), {cache: 'no-store'}).then(function(r){ return r.json(); }).then(apply).catch(function(){});
  }
}

/* Плитка часов: кромка ближайшего таймера и «M:SS · Имя» вместо даты.
   Картинку панели страница меняет целиком, поэтому кромка дорисовывается
   каждую секунду поверх текущей. */
function tileOf(node){
  while (node && node.parentNode && !(node.parentNode.getAttribute && node.parentNode.getAttribute('data-main'))) node = node.parentNode;
  return node && node.parentNode ? node : null;
}
function clockTiles(){
  var host = document.getElementById('host'); if (!host) return;
  var t = running()[0], NS = 'http://www.w3.org/2000/svg';
  // С 1.97.6 — и на заставке: она показывает панель разметкой (idle.js),
  // поэтому кромка и остаток таймера дорисовываются и на её плитках часов.
  var roots = [host];
  if (typeof saverOn !== 'undefined' && saverOn &&
      typeof saverEl !== 'undefined' && saverEl) {
    var inl = saverEl.querySelector('.sv-inline');
    if (inl) roots.push(inl);
  }
  roots.forEach(function(root){
    [].forEach.call(root.querySelectorAll('[data-clock-time]'), function(tm){
      var g = tileOf(tm); if (!g) return;
      var rim = g.querySelector('.act-rim');
      var date = g.querySelector('[data-clock-date]');
      if (date && !date.hasAttribute('data-orig')) date.setAttribute('data-orig', date.textContent);
      if (!t) {
        if (rim) rim.parentNode.removeChild(rim);
        if (date) date.textContent = date.getAttribute('data-orig');
        return;
      }
      var bg = g.querySelector('rect'); if (!bg) return;
      var w = +bg.getAttribute('width') || 0, h = +bg.getAttribute('height') || 0, r = +bg.getAttribute('rx') || 18;
      if (!rim) { rim = document.createElementNS(NS, 'g'); rim.setAttribute('class', 'act-rim'); rim.setAttribute('pointer-events', 'none'); g.appendChild(rim); }
      rim.innerHTML = rimSvg(w, h, r, t.duration ? Math.min(1, left(t) / t.duration) : 0, 4, false);
      if (date) date.textContent = fmtLeft(left(t)) + (t.name ? ' · ' + t.name : '');
    });
  });
}
// idle.js вызывает ту же отрисовку сразу после замены inline SVG заставки:
// до ближайшего секундного тика рамка не должна исчезать.
window.actClockTiles = clockTiles;

/* ---------- установка таймера: барабаны ---------- */
var PRESETS = [60, 180, 300, 600, 900, 1200, 1800, 3600];
var NAMES = ['Чай', 'Яйца', 'Паста', 'Духовка', 'Стирка'];
function drum(n, unit, val){
  var col = document.createElement('div'); col.className = 'drum';
  var h = '<div class="dpad"></div>';
  for (var k = 0; k < n; k++) h += '<div class="dit">' + (unit === 'ч' ? k : p2(k)) + '</div>';
  col.innerHTML = '<div class="dsc">' + h + '<div class="dpad"></div></div><div class="dun">' + tr(unit, n === 24 ? 'h' : (unit === 'мин' ? 'min' : 's')) + '</div>';
  var sc = col.firstChild;
  col.get = function(){ return Math.max(0, Math.min(n - 1, Math.round(sc.scrollTop / 44))); };
  col.set = function(v, smooth){ sc.scrollTo ? sc.scrollTo({top: v * 44, behavior: smooth ? 'smooth' : 'auto'}) : (sc.scrollTop = v * 44); };
  setTimeout(function(){ col.set(val); }, 0);
  return col;
}
function openSetup(){
  if (typeof openOv !== 'function') return;
  var wrap = document.createElement('div'); wrap.className = 'tset';
  var drums = document.createElement('div'); drums.className = 'drums';
  var dh = drum(24, 'ч', 0), dm = drum(60, 'мин', 5), ds = drum(60, 'с', 0);
  drums.appendChild(dh); drums.appendChild(dm); drums.appendChild(ds);
  var side = document.createElement('div'); side.className = 'tside';
  var name = '';
  side.innerHTML = '<div class="pres">' + PRESETS.map(function(s){
    return '<button data-s="' + s + '">' + (s < 3600 ? s / 60 + tr(' мин', ' min') : tr('1 ч', '1 h')) + '</button>'; }).join('') + '</div>' +
    '<button class="start">' + tr('Старт', 'Start') + '</button>';
  var names = document.createElement('div'); names.className = 'tnames';
  names.innerHTML = tr(NAMES, ['Tea','Eggs','Pasta','Oven','Laundry']).map(function(n){ return '<button data-n="' + n + '">' + n + '</button>'; }).join('');
  var body = document.createElement('div'); body.className = 'tbody';
  body.appendChild(drums); body.appendChild(side);
  wrap.appendChild(body); wrap.appendChild(names);
  function sec(){ return dh.get() * 3600 + dm.get() * 60 + ds.get(); }
  var start = side.querySelector('.start');
  function upd(){ var s = sec(); start.textContent = tr('Старт · ', 'Start · ') + fmtLeft(s); start.disabled = !s; }
  [dh, dm, ds].forEach(function(d){ d.firstChild.addEventListener('scroll', function(){ clearTimeout(d.t); d.t = setTimeout(upd, 80); }); });
  side.querySelector('.pres').addEventListener('click', function(e){
    var s = +(e.target.getAttribute && e.target.getAttribute('data-s')); if (!s) return;
    dh.set(Math.floor(s / 3600), true); dm.set(Math.floor(s % 3600 / 60), true); ds.set(s % 60, true);
    setTimeout(upd, 350);
  });
  names.addEventListener('click', function(e){
    var n = e.target.getAttribute && e.target.getAttribute('data-n'); if (!n) return;
    name = name === n ? '' : n;
    [].forEach.call(names.children, function(b){ b.classList.toggle('on', b.getAttribute('data-n') === name); });
  });
  start.addEventListener('click', function(){
    var s = sec(); if (!s) return;
    closeOv(); post('api/timer', {name: name, duration: s});
  });
  var ttl = document.createElement('div'); ttl.className = 'ttl'; ttl.textContent = tr('Новый таймер', 'New timer');
  openOv([ttl, wrap]);
  setTimeout(upd, 30);
}

/* ---------- нажатия ---------- */
function onClick(e){
  var b = e.target.closest ? e.target.closest('[data-a]') : null; if (!b) return;
  var a = b.getAttribute('data-a'), id = b.getAttribute('data-id');
  e.stopPropagation();
  switch (a) {
    case 'new': openSetup(); break;
    case 'row':
      expanded = expanded === id ? '' : id;
      render();
      break;
    case 't-row': openSection(); expanded = id; scrollTo = id; render(); break;
    case 'dismiss': post('api/activity/' + encodeURIComponent(id), {op: 'dismiss'}); break;
    case 'snooze': post('api/activity/' + encodeURIComponent(id), {op: 'snooze', min: +b.getAttribute('data-min')}); break;
    case 'action': post('api/activity/' + encodeURIComponent(id), {op: 'action', n: +b.getAttribute('data-n')}); break;
    case 't-add': post('api/timer/' + encodeURIComponent(id), {op: 'add', sec: +b.getAttribute('data-sec')}); break;
    case 't-pause': case 't-resume': case 't-stop':
      post('api/timer/' + encodeURIComponent(id), {op: a.slice(2)}); break;
  }
}

function init(){
  var host = document.getElementById('host'); if (!host || NAME === '_demo') return;
  // Обёртка даёт оверлеям контекст позиционирования: координаты считаются
  // от неё, а не от окна, поэтому прокрутка (окно или тело) их не сбивает.
  var wrap = document.createElement('div'); wrap.id = 'actwrap';
  host.parentNode.insertBefore(wrap, host);
  wrap.appendChild(host);
  head = document.createElement('div'); head.id = 'acthead';
  list = document.createElement('div'); list.id = 'actlist';
  wrap.appendChild(head);
  wrap.appendChild(list);
  strip = document.createElement('div'); strip.id = 'actstrip';
  document.body.appendChild(strip);
  head.addEventListener('click', onClick);
  document.addEventListener('panel-language', render);
  list.addEventListener('click', onClick);
  strip.addEventListener('click', function(){
    var id = strip.getAttribute('data-id'); openSection(); expanded = id; scrollTo = id; render();
  });
  // Сигнал после полной и точечной замены SVG, включая перенос вкладок.
  host.addEventListener('panelbound', function(){
    // На соседней вкладке нет списка и бейджа. Изменения самих уведомлений
    // по-прежнему идут через render(), включая полосу аварий и таймеры.
    var section = sectionEl();
    if (section && section.getAttribute('data-tab') && !isOpen() && !actHeight && !list.firstChild &&
        head.style.display === 'none') {
      clockTiles();
      return;
    }
    render();
  });
  window.addEventListener('resize', function(){ position(); syncHeight(); });
  // Касание часов ставит таймер (timer_picker - пока только барабаны);
  // остальная плитка часов открывает прогноз, как раньше.
  var down = null;
  function point(e){
    return e.changedTouches && e.changedTouches.length ? e.changedTouches[0] : e;
  }
  function inClock(e){
    if (!e.target.closest) return null;
    var block = e.target.closest('[data-clock-block]');
    if (block) return block.getAttribute('data-clock-block').indexOf('clock') === 0 ? block : null;
    // Между цифрами и датой событие попадает на подложку.
    var tile = e.target.closest('[data-art="clock"]');
    var layout = tile && tile.querySelector('[data-clock-layout]');
    if (!layout) return null;
    var mode = layout.getAttribute('data-clock-mode');
    if (mode !== 'clock_weather') return mode === 'clock' ? tile : null;
    var plate = tile.querySelector('rect.plate');
    if (!plate) return null;
    var r = plate.getBoundingClientRect(), pt = point(e), shape = layout.getAttribute('data-clock-layout');
    var limit = shape === 'tall' ? r.top + r.height / 2 + Math.min(r.width / 177, r.height / 255) * 42.5 : r.top + r.height / 2;
    var hit = shape === 'wide' || shape === 'low' ? pt.clientX < r.left + r.width / 2 : pt.clientY < limit;
    return hit ? tile : null;
  }
  function startClock(e){
    down = null;
    if (!inClock(e) || (e.touches && e.touches.length !== 1) || (e.pointerType === 'touch' && e.isPrimary === false)) return;
    var pt = point(e);
    e.stopPropagation();
    down = {x: pt.clientX, y: pt.clientY, t: Date.now(), id: pt.identifier, pointer: e.pointerId};
  }
  function endClock(e){
    var d = down, pt = point(e);
    down = null;
    if (!d || d.id !== pt.identifier || d.pointer !== e.pointerId) return;
    e.stopPropagation();
    if (e.changedTouches && e.cancelable) e.preventDefault();
    if (!inClock(e) || Math.abs(pt.clientX - d.x) > 10 || Math.abs(pt.clientY - d.y) > 10 || Date.now() - d.t > 700) return;
    var t = running()[0];
    if (t) { openSection(); expanded = t.id; scrollTo = t.id; render(); } else openSetup();
  }
  function cancelClock(){ down = null; }
  if (window.PointerEvent) {
    host.addEventListener('pointerdown', startClock, true);
    host.addEventListener('pointerup', endClock, true);
    host.addEventListener('pointercancel', cancelClock, true);
  } else {
    host.addEventListener('touchstart', startClock, true);
    host.addEventListener('touchend', endClock, {capture:true, passive:false});
    host.addEventListener('touchcancel', cancelClock, true);
    host.addEventListener('mousedown', startClock, true);
    host.addEventListener('mouseup', endClock, true);
  }
  // pointerup и click — разные события. Остановки первого недостаточно:
  // следом старый onclick плитки открывал прогноз поверх окна таймера.
  host.addEventListener('click', function(e){
    if (!inClock(e)) return;
    down = null;
    if (e.preventDefault) e.preventDefault();
    e.stopPropagation();
  }, true);
  render();
  poll();
  setInterval(tick, 1000);
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
