/* V2-10: адаптеры JSON-плиток в jsdom - создание из JSON, точечное
   обновление без пересоздания узла, fallback на серверный SVG, смешанная
   панель, несколько экземпляров, языки RU/EN и смена языка на живом узле.
   Запуск: node tests/json_tiles_check.js */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const {JSDOM} = require('jsdom');

const ROOT = path.join(__dirname, '..');
const dom = new JSDOM('<!doctype html><html><head></head><body><div id="host">'
  + '<svg id="panel" xmlns="http://www.w3.org/2000/svg">'
  + '<defs><clipPath id="p-clip0"><rect/></clipPath></defs></svg></div></body></html>',
  {url: 'http://localhost/panel/demo.html'});
const w = dom.window;

// Глобалы страницы для скриптов панели (как в tests/client_grid_check.py).
const ctx = {
  window: w, document: w.document, Event: w.Event, navigator: w.navigator,
  location: w.location, localStorage: w.localStorage,
  sessionStorage: w.sessionStorage, console: console, COLS: ''
};
ctx.globalThis = ctx;
vm.createContext(ctx);

ctx.CONTROLS = {
  renderer: 'v2', json: true, lang: 'ru',
  languages: {
    ru: {tile_on: 'Вкл', tile_off: 'Выкл', dry: 'Сухо', leak: 'Протечка',
         reset_ask: 'сбросьте', no_data: 'нет данных', water_open: 'вода открыта',
         water_closed: 'вода перекрыта', water_some: 'перекрыта', loading: 'загрузка…',
         panels: 'Панели', language: 'Язык', lang_auto: 'Автоматически'},
    en: {tile_on: 'On', tile_off: 'Off', dry: 'Dry', leak: 'Leak',
         reset_ask: 'reset', no_data: 'no data', water_open: 'water on',
         water_closed: 'water off', water_some: 'off', loading: 'Loading…',
         panels: 'Panels', language: 'Language', lang_auto: 'Automatic'}
  },
  contract: {schema: 'wb.panel', version: '2.1', unit: 0.5, renderer: 'svg',
             messages: {tile_on: 'Вкл', save: 'Сохранить на WB'}}
};

for (const f of ['static/js/renderer.js', 'static/js/lang.js', 'static/js/json-tiles.js'])
  vm.runInContext(fs.readFileSync(path.join(ROOT, f), 'utf8'), ctx, {filename: f});

// В jsdom нет PointerEvent - как на Firefox 68 / старом планшете.
assert.strictEqual(ctx.window.PointerEvent, undefined, 'ожидался jsdom без PointerEvent');

const SVG_NS = 'http://www.w3.org/2000/svg';
const FORM = {depth: 'soft', bevel: 'round', sheen: false};
function payload(kind, extra) {
  return Object.assign({v: 1, type: kind, slot: 't0', w: 170, h: 170, rx: 24,
    compact: false, title: 'T', fs: 1, form: FORM}, extra || {});
}
function group(kind, rawPayload, withJson) {
  const g = w.document.createElementNS(SVG_NS, 'g');
  g.setAttribute('data-art', kind);
  if (withJson) g.setAttribute('data-v2json', JSON.stringify(rawPayload));
  const fb = w.document.createElementNS(SVG_NS, 'rect');
  fb.setAttribute('class', 'server-fallback');
  g.appendChild(fb);
  return g;
}

// 1) Реальное создание простых плиток из JSON: серверный fallback заменяется.
const cases = {
  switch: payload('switch', {on: false, icon: 'toggle', show_status: true}),
  value: payload('value', {value: '23.5', unit: '°C', icon: 'thermo'}),
  header: payload('header', {plain: true, chips: [{icon: 'temp', x: 0, y: 0, w: 90, value: '22'}]}),
  leak: payload('leak', {alarm: false, icon: 'drop', wet: 0, count: 1, always_status: true,
                         state: {wet: [], latched: false, known: 1, rows: 0, water: null}}),
  link: payload('link', {icon: 'door'}),
  scene: payload('scene', {icon: 'power'})
};
for (const kind in cases) {
  const node = ctx.v2Create(group(kind, cases[kind], true));
  assert.strictEqual(node.getAttribute('data-v2mode'), 'json', kind + ': не обновлён из JSON');
  assert.strictEqual(node.querySelectorAll('.server-fallback').length, 0,
    kind + ': серверный fallback должен быть заменён');
  assert(node.querySelector('.plate, .h2, .puck, .name, .name-s'), kind + ': нет арта');
}

// 2) Обновление состояния без пересоздания узла.
{
  const dst = ctx.v2Create(group('switch', payload('switch',
    {on: false, icon: 'toggle', show_status: true}), true));
  const statusEl = dst.querySelector('.status');
  const beforeText = statusEl ? statusEl.textContent : '';
  const src2 = group('switch', payload('switch',
    {on: true, icon: 'toggle', show_status: true}), true);
  const ret = ctx.v2Update(dst, src2);
  assert.strictEqual(ret, true, 'v2Update должен обновить на месте');
  assert(dst.querySelector('.plate').getAttribute('class').indexOf('on') >= 0,
    'подложка не включилась');
  assert.strictEqual(statusEl, dst.querySelector('.status'), 'узел статуса должен быть тем же');
  assert.notStrictEqual(beforeText, dst.querySelector('.status').textContent,
    'текст состояния не изменился');
  assert.strictEqual(dst.querySelector('.status').textContent, 'Вкл');
  // Смена значения value - тоже на месте, без замены узла.
  const v = ctx.v2Create(group('value', payload('value', {value: '23.5', unit: '°C', icon: 'thermo'}), true));
  const v2 = group('value', payload('value', {value: '24.0', unit: '°C', icon: 'thermo'}), true);
  const vplate = v.querySelector('.plate');
  assert.strictEqual(ctx.v2Update(v, v2), true);
  assert.strictEqual(v.querySelector('.plate'), vplate, 'value: узел должен быть тот же');
}

// 3) SVG fallback: без data-v2json, сложный тип, битые данные.
{
  const no = ctx.v2Create(group('switch', null, false));
  assert.strictEqual(no.querySelectorAll('.server-fallback').length, 1, 'без данных - SVG');
  assert.strictEqual(no.getAttribute('data-v2mode'), null);
  const dim = ctx.v2Create(group('dimmer', null, true));
  assert.strictEqual(dim.querySelectorAll('.server-fallback').length, 1, 'сложный тип - SVG');
  const bad = ctx.v2Create((function(){ const g = group('switch', null, false);
    g.setAttribute('data-v2json', 'не json'); return g; })());
  assert.strictEqual(bad.querySelectorAll('.server-fallback').length, 1, 'битый JSON - SVG');
}

// 4) Несколько экземпляров одного типа независимы.
{
  const a = ctx.v2Create(group('switch', payload('switch', {on: false, icon: 'toggle', show_status: true}), true));
  const b = ctx.v2Create(group('switch', payload('switch', {on: false, icon: 'toggle', show_status: true}), true));
  ctx.v2Update(a, group('switch', payload('switch', {on: true, icon: 'toggle', show_status: true}), true));
  assert(a.querySelector('.plate').getAttribute('class').indexOf('on') >= 0);
  assert(b.querySelector('.plate').getAttribute('class').indexOf('on') < 0,
    'вторая плитка не должна измениться');
}

// 5) Нет двойных команд: арт не раздаёт data-topic/data-kind на детей.
{
  const n = ctx.v2Create(group('switch', payload('switch', {on: false, icon: 'toggle'}), true));
  assert.strictEqual(n.querySelectorAll('[data-topic],[data-kind]').length, 0,
    'дети не должны нести командные атрибуты');
}

// 6) Смешанная панель SVG + JSON в одном кадре.
{
  const svg = w.document.getElementById('panel');
  const sw = ctx.v2Create(group('switch', payload('switch', {on: false, icon: 'toggle'}), true));
  const th = ctx.v2Create(group('thermostat', null, false));
  svg.appendChild(sw); svg.appendChild(th);
  assert.strictEqual(sw.getAttribute('data-v2mode'), 'json');
  assert.strictEqual(th.querySelectorAll('.server-fallback').length, 1);
}

// 7-11) Языки: RU/EN, смена на живом узле, неизвестный язык, сохранение.
{
  assert.strictEqual(ctx.LANG, 'ru');
  assert.strictEqual(ctx.v2Text('tile_on', 'Вкл'), 'Вкл');
  const svg = w.document.getElementById('panel');
  const sw = ctx.v2Create(group('switch', payload('switch', {on: false, icon: 'toggle', show_status: true}), true));
  svg.appendChild(sw);
  const statusEl = sw.querySelector('.status');
  assert(statusEl, 'должна быть строка состояния');
  assert.strictEqual(statusEl.textContent, 'Выкл');
  const sameNode = sw;
  ctx.langSet('en');
  assert.strictEqual(ctx.LANG, 'en');
  assert.strictEqual(ctx.v2Text('tile_on', 'Вкл'), 'On');
  assert.strictEqual(sw.querySelector('.status').textContent, 'Off', 'текст плитки не переведён');
  assert.strictEqual(sw, sameNode, 'узел не должен пересоздаваться при смене языка');
  assert.strictEqual(ctx.localStorage.getItem('wb-panel-lang'), 'en', 'выбор не сохранён');
  ctx.langSet('de');   // неизвестный язык -> русский
  assert.strictEqual(ctx.LANG, 'ru');
  assert.strictEqual(sw.querySelector('.status').textContent, 'Выкл');
}

// Протечка: статусы с кранами и счётчиком собираются на языке страницы.
{
  const p = payload('leak', {alarm: false, icon: 'drop', wet: 0, count: 3, always_status: true,
    state: {wet: [], latched: false, known: 3, rows: 0, water: {s: 'open'}}});
  const n = ctx.v2Create(group('leak', p, true));
  assert(n.querySelector('.status').textContent.indexOf('Сухо') >= 0);
  assert(n.querySelector('.status').textContent.indexOf('вода открыта') >= 0);
}

// 12) Интерактивные плитки (dimmer/light/thermostat) строятся из JSON.
{
  const d = ctx.v2Create(group('dimmer', payload('dimmer',
    {on: true, level: 0.4, short: '40 %'}), true));
  assert.strictEqual(d.getAttribute('data-v2mode'), 'json', 'dimmer: не из JSON');
  assert.strictEqual(d.querySelectorAll('.server-fallback').length, 0, 'dimmer: fallback не заменён');
  assert(d.querySelector('.plate'), 'dimmer: нет подложки');
  assert(d.querySelector('.roller'), 'dimmer: нет колеса');
  assert(d.querySelector('.drum'), 'dimmer: нет барабана');
  assert(d.querySelector('.lvl') && d.querySelector('.lvl-track'), 'dimmer: нет шкалы');
  assert(d.querySelectorAll('.rib').length > 0, 'dimmer: нет рёбер колеса');
  assert.strictEqual(d.querySelectorAll('[data-topic],[data-kind]').length, 0,
    'dimmer: дети не должны нести команды');
}
{
  const l = ctx.v2Create(group('light', payload('light',
    {on: true, dot_x: 0.6, dot_y: 0.3, cold: '#56AAFF', warm: '#FF9337'}), true));
  assert.strictEqual(l.getAttribute('data-v2mode'), 'json', 'light: не из JSON');
  assert(l.querySelector('.sphere'), 'light: нет шара');
  assert(l.querySelector('.sph-arc'), 'light: нет шкалы');
  assert.strictEqual(l.querySelectorAll('.sph-knob').length, 2, 'light: нет двух ручек');
  assert.strictEqual(l.querySelectorAll('[data-topic],[data-kind]').length, 0,
    'light: дети не должны нести команды');
}
{
  const t = ctx.v2Create(group('thermostat', payload('thermostat',
    {target_num: '22.5', target_value: 22.5, current_value: 21.4, current: '21.4°',
     status: 'Греет', state: 'heat', scale_min: 14, scale_max: 30, deg_dx: 18, deg_size: 9}), true));
  assert.strictEqual(t.getAttribute('data-v2mode'), 'json', 'thermostat: не из JSON');
  assert(t.querySelector('.knob'), 'thermostat: нет ручки');
  assert(t.querySelector('.ktrack'), 'thermostat: нет дорожки');
  assert(t.querySelector('.kfill'), 'thermostat: нет заливки');
  assert(t.querySelector('.knum'), 'thermostat: нет числа');
  assert(t.querySelectorAll('.kl').length > 0, 'thermostat: нет подписей шкалы');
  assert.strictEqual(t.querySelectorAll('[data-topic],[data-kind]').length, 0,
    'thermostat: дети не должны нести команды');
}
{
  const led = pct => group('light', payload('light', {on:true, dot_x:0.6, dot_y:1-pct/100,
    cold:'#56AAFF', warm:'#FF9337', short_min:pct+' %', short:pct+' % · 3000 K'}), true);
  const n = ctx.v2Create(led(40));
  assert.strictEqual(n.querySelector('.badge').textContent, '40 %');
  assert(ctx.v2Update(n, led(100)));
  assert.strictEqual(n.querySelector('.badge').textContent, '100 %');
}
// 13) Точечное обновление интерактивных плиток без пересоздания узла.
{
  const d = ctx.v2Create(group('dimmer', payload('dimmer', {on: false, level: 0.2, short: '20 %'}), true));
  const drum = d.querySelector('.drum');
  assert(+d.querySelector('.badge').getAttribute('y') < d._v2refs.lay.ky - 4);
  assert.strictEqual(ctx.v2Update(d, group('dimmer',
    payload('dimmer', {on: true, level: 0.8, short: '80 %'}), true)), true);
  assert.strictEqual(d.querySelector('.badge').textContent, '80 %');
  assert.strictEqual(d.querySelector('.drum'), drum, 'dimmer: узел пересоздан');
  assert(d.querySelector('.plate').getAttribute('class').indexOf('on') >= 0, 'dimmer: не включился');
}
{
  const t = ctx.v2Create(group('thermostat', payload('thermostat',
    {target_num: '22.5', target_value: 22.5, current_value: 21.4, current: '21.4°',
     status: 'Греет', state: 'heat', scale_min: 14, scale_max: 30}), true));
  const knum = t.querySelector('.knum');
  assert.strictEqual(ctx.v2Update(t, group('thermostat', payload('thermostat',
    {target_num: '23.0', target_value: 23.0, current_value: 21.4, current: '21.4°',
     status: 'Греет', state: 'heat', scale_min: 14, scale_max: 30}), true)), true);
  assert.strictEqual(t.querySelector('.knum'), knum, 'thermostat: узел пересоздан');
  assert.strictEqual(knum.textContent, '23.0', 'thermostat: число не обновилось');
}
// 14) Без модели сохраняется исходный SVG.
{
  for (const k of ['curtain', 'roller', 'ac', 'fancoil']) {
    const n = ctx.v2Create(group(k, null, false));
    assert.strictEqual(n.querySelectorAll('.server-fallback').length, 1, k + ': должен остаться SVG');
  }
}

console.log('OK json_tiles jsdom: создание из JSON, точечное обновление, fallback, '
  + 'смешанная панель, языки и смена языка без пересоздания');
