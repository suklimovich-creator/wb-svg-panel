/* wb-svg-panel: язык страницы (LANG-2…5, 1.122.0).
   Выбор в меню шестерёнки: автоматически / русский / English. Запоминается
   на этом устройстве. Приоритет: параметр lang в адресе, явный выбор,
   язык конфигурации, язык браузера, русский. Оба словаря приходят в
   CONTROLS.languages - переключение живое, без перезагрузки: статические
   подписи (data-i18n), меню, соединение и JSON-плитки читают словарь
   заново. Сложные SVG-плитки переводятся на сервере позже (ROADMAP).
   Подключается после core.js, до renderer.js: v2Text() в renderer.js
   спрашивает активный словарь через v2LangDict(). */
var LANG_STORE = 'wb-panel-lang';
function langNorm(v){
  if (!v) return '';
  v = String(v).toLowerCase().split('-')[0];
  var dicts = (typeof CONTROLS !== 'undefined' && CONTROLS.languages) || {};
  return dicts[v] ? v : '';
}
/* Сырой выбор устройства: '' - автоматически. Параметр в адресе имеет
   приоритет, но не запоминается: ссылку с lang=en можно показать кому
   угодно, не меняя настройку планшета. */
var LANG_URL = (function(){
  var m = location.search.match(/[?&]lang=([\w-]+)/i);
  return m ? langNorm(m[1]) : '';
})();
var LANG_CHOICE = (function(){
  try { return langNorm(localStorage.getItem(LANG_STORE)); } catch(e) { return ''; }
})();
function v2Lang(){
  if (LANG_URL) return LANG_URL;
  if (LANG_CHOICE) return LANG_CHOICE;
  var conf = typeof CONTROLS !== 'undefined' ? langNorm(CONTROLS.lang) : '';
  if (conf) return conf;
  var nav = langNorm(navigator.language || navigator.userLanguage || '');
  return nav || 'ru';
}
var LANG = v2Lang();
function v2LangDict(){
  var dicts = (typeof CONTROLS !== 'undefined' && CONTROLS.languages) || {};
  return dicts[LANG] || dicts.ru || null;
}
/* Статические подписи обёртки: <... data-i18n="panels">. Русский текст
   остаётся в разметке запасным вариантом для старых браузеров. */
function langStatics(){
  var nodes = document.querySelectorAll('[data-i18n]');
  for (var i = 0; i < nodes.length; i++) {
    if (nodes[i].id === 'host' && nodes[i].querySelector('svg')) continue;
    var key = nodes[i].getAttribute('data-i18n');
    if (!nodes[i]._i18nRu) nodes[i]._i18nRu = nodes[i].textContent;
    nodes[i].textContent = v2Text(key, nodes[i]._i18nRu);
  }
  if (document.documentElement) document.documentElement.setAttribute('lang', LANG);
}
function langSet(choice){
  LANG_CHOICE = langNorm(choice);
  try {
    if (LANG_CHOICE) localStorage.setItem(LANG_STORE, LANG_CHOICE);
    else localStorage.removeItem(LANG_STORE);
  } catch(e) {}
  LANG = v2Lang();
  langApply();
}
function langApply(){
  langStatics();
  // Меню и шапка собираются из словаря при отрисовке.
  if (typeof drawCols === 'function') drawCols();
  if (typeof menuOpen !== 'undefined' && menuOpen && typeof drawMenu === 'function') drawMenu();
  if (typeof connectionState === 'function' && typeof connectionReason !== 'undefined')
    connectionState(connectionReason);
  // JSON-плитки: подписи состояний пересобираются из словаря на месте,
  // узлы и обработчики сохраняются. Подготовленные вкладки - тоже, чтобы
  // в кэше не осталось другого языка.
  if (typeof jsonTilesLang === 'function') {
    jsonTilesLang(document);
    if (typeof readyTabs !== 'undefined')
      for (var i = 0; i < readyTabs.length; i++) jsonTilesLang(readyTabs[i].group);
  }
}
langStatics();
