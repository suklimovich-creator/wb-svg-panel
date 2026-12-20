#!/usr/bin/env node
/*
 * tests/v2_125_perf_bench.js — тестовый стенд переключения вкладок V2 (задача V2-125-PERF).
 *
 * Сравнивает опубликованную 1.122.0 с будущей 1.125.0: воспроизводит РЕАЛЬНЫЙ
 * путь события «палец → видимая вкладка» через Playwright touchscreen.tap по
 * координатам видимой вкладки, а не встроенный автотест «10 переходов»
 * (который зовёт toggleSection напрямую). Замеры — синтетический ввод.
 *
 * Запуск одной командой из корня репозитория:
 *
 *     node tests/v2_125_perf_bench.js                    # smoke: ~8 переходов на сценарий
 *     RUNS=100 node tests/v2_125_perf_bench.js           # длинный прогон, ≥100 переходов
 *     SMOKE=1 LEGACY=1 node tests/v2_125_perf_bench.js   # эмуляция FF68 (без PointerEvent)
 *     TABCACHE=0 node tests/v2_125_perf_bench.js         # без предзагрузки вкладок
 *     OUT=result.json node tests/v2_125_perf_bench.js    # машиночитаемый JSON в файл
 *
 * Зависимости:
 *   - Node.js и Playwright (npm install playwright); браузер Chromium, путь
 *     задаётся CHROMIUM=... (иначе ищется автоматически).
 *   - Python с Flask/Jinja2/PyYAML/paho-mqtt для локального тестового сервера
 *     tools/visual/serve.py; путь задаётся PYTHON=... (иначе python3).
 *   - Сервер стартует на свободном порту (или PORT=...), читает
 *     tests/fixtures/v2_125_perf.yaml с --history (графики). Обращений к
 *     реальному WB7/MQTT/камерам нет: команды складываются в журнал /_log.
 *
 * Вывод: краткая таблица в stdout и, при OUT=путь.json, машиночитаемый JSON.
 * Логи/снимки/профили/результаты замеров в git НЕ коммитятся.
 */
'use strict';
const {chromium} = require('playwright');
const {spawn} = require('child_process');
const net = require('net');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const PORT = Number(process.env.PORT || 0);
const PYTHON = process.env.PYTHON || 'python3';
const CONFIG = process.env.CONFIG || 'tests/fixtures/v2_125_perf.yaml';
const RUNS = Number(process.env.RUNS || (process.env.SMOKE === '0' ? 100 : 8));
const LEGACY = !!process.env.LEGACY;
const TABCACHE = process.env.TABCACHE || '1';
const OUT = process.env.OUT || null;
const CHROMIUM = process.env.CHROMIUM || findChromium();

const MARKERS = {
  light:  '[data-main="1"] [data-title="Свет A"]',
  heat:   '[data-main="1"] [data-title="Свет B"]',
  graphs: '[data-main="1"] g[data-art="chart"]'
};

function findChromium() {
  const candidates = [
    '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome',
    '/usr/bin/chromium', '/usr/bin/chromium-browser',
    '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable'
  ];
  for (const c of candidates) if (fs.existsSync(c)) return c;
  return undefined;
}

function freePort() {
  return new Promise(res => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); });
  });
}

function pct(a) {
  if (!a || !a.length) return {p50: null, p95: null, max: null, n: 0};
  const b = a.slice().sort((x, y) => x - y);
  const q = i => b[Math.min(b.length - 1, Math.floor(b.length * i))];
  return {p50: q(0.5), p95: q(0.95), max: b[b.length - 1], n: a.length};
}

/* Суммарные RSS и CPU-тики группы процессов по /proc (Linux). */
function procSnapshot(pattern) {
  let rssKB = 0, ticks = 0, pids = 0;
  try {
    const dirs = fs.readdirSync('/proc').filter(d => /^\d+$/.test(d));
    for (const pid of dirs) {
      let comm = '';
      try { comm = fs.readFileSync(`/proc/${pid}/comm`, 'utf8').trim(); } catch (e) { continue; }
      if (!new RegExp('^' + pattern + '$').test(comm)) continue;
      pids++;
      try {
        const status = fs.readFileSync(`/proc/${pid}/status`, 'utf8');
        const m = status.match(/VmRSS:\s+(\d+)\s*kB/);
        if (m) rssKB += Number(m[1]);
        const stat = fs.readFileSync(`/proc/${pid}/stat`, 'utf8').split(' ');
        const n = stat.length; // comm может содержать пробелы; utime/stime с конца
        ticks += Number(stat[n - 37]) + Number(stat[n - 36]);
      } catch (e) {}
    }
  } catch (e) {}
  return {rssKB, ticks, pids};
}

/* Инструментация замеров — инжектируется в страницу ПОСЛЕ загрузки продукта,
 * ничего в product-коде не меняет. Фиксирует фазы на performance.now:
 *   t0 (tap), handlerAt (вход в toggleSection), contentAt (появление маркера
 *   содержимого), raf2At (второй rAF — приближение), waitGoneAt (снятие
 *   притушения = фоновое подтверждение свежих данных). */
const PROBE = `(function(){
  if (window.__pp) return;
  var pp = window.__pp = {rec: null, records: []};
  var origToggle = window.toggleSection;
  window.toggleSection = function(node, test){
    var t = performance.now();
    if (pp.rec && pp.rec.handlerAt == null) {
      pp.rec.handlerAt = t;
      pp.rec.section = node && node.getAttribute('data-section');
      requestAnimationFrame(function(){ requestAnimationFrame(function(){
        if (pp.rec && pp.rec.raf2At == null) pp.rec.raf2At = performance.now();
      }); });
    }
    return origToggle.apply(this, arguments);
  };
  var dock = document.getElementById('tabdock');
  if (dock) ['pointerdown','touchstart'].forEach(function(ev){
    dock.addEventListener(ev, function(){ if (pp.rec && pp.rec.t0 == null) pp.rec.t0 = performance.now(); }, true);
  });
  var mo = pp.mo = new MutationObserver(function(){
    var t = performance.now();
    if (!pp.rec) return;
    if (pp.rec.marker && pp.rec.contentAt == null) {
      try { if (document.querySelector(pp.rec.marker)) pp.rec.contentAt = t; } catch(e){}
    }
    var host = document.getElementById('host');
    if (host) {
      var has = host.classList.contains('wait');
      if (has) pp.rec.hadWait = true;
      else if (pp.rec.hadWait && pp.rec.waitGoneAt == null) pp.rec.waitGoneAt = t;
    }
  });
  mo.observe(document.getElementById('host'), {childList:true, subtree:true, attributes:true});
})()`;

async function waitFor(page, fn, arg, timeout) {
  try { await page.waitForFunction(fn, arg, {timeout}); return true; } catch (e) { return false; }
}

/* Один переход: установить цель, тапнуть по координатам видимой вкладки,
 * дождаться смены содержимого, забрать запись фаз. Возвращает запись или null. */
async function doTap(page, section, opts) {
  opts = opts || {};
  // «холодный» вход: чистим svgCache/readyTabs перед тапом, чтобы повторить
  // первый вход вкладки без предзагрузки (иначе prefetchTabs прогревает всё).
  if (opts.cold) await page.evaluate(() => {
    svgCache = {}; cacheKeys = []; readyTabs = []; readyCount = 0; preparing = [];
  });
  const box = await page.evaluate(s => {
    const el = document.querySelector('#tabdock [data-tab="1"][data-section="' + s + '"]');
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  }, section);
  if (!box) return null;
  const before = await page.evaluate(() => ({hits: perfS.hits, ready: perfS.readyHits,
    dom: host.getElementsByTagName('*').length}));
  await page.evaluate(marker => { __pp.rec = {marker: marker}; }, MARKERS[section]);
  await page.touchscreen.tap(box.x, box.y);
  const ok = await waitFor(page, () => window.__pp.rec && window.__pp.rec.contentAt != null,
    null, opts.timeout || 4000);
  await page.waitForTimeout(60); // дать perfTabDone/счётчикам отработать
  const rec = await page.evaluate(() => {
    const r = __pp.rec || {}; __pp.rec = null; if (r.marker) __pp.records.push(r); return r;
  });
  const after = await page.evaluate(() => ({hits: perfS.hits, ready: perfS.readyHits,
    dom: host.getElementsByTagName('*').length}));
  if (!rec.marker) return null;
  rec.target = section;
  rec.lost = !ok;
  rec.cached = after.hits > before.hits;
  rec.ready = after.ready > before.ready;
  rec.domDelta = after.dom - before.dom;
  const t0 = rec.t0 != null ? rec.t0 : 0;
  rec.total = rec.contentAt != null && rec.contentAt >= 0 ? rec.contentAt - t0 : null;
  rec.tapHandler = rec.handlerAt != null ? rec.handlerAt - t0 : null;
  rec.handlerContent = rec.contentAt != null && rec.contentAt >= 0 && rec.handlerAt != null
    ? rec.contentAt - rec.handlerAt : null;
  rec.handlerRaf2 = rec.raf2At != null && rec.handlerAt != null ? rec.raf2At - rec.handlerAt : null;
  rec.handlerConfirm = rec.waitGoneAt != null && rec.handlerAt != null ? rec.waitGoneAt - rec.handlerAt : null;
  return rec;
}

async function loadPanel(browser, port, tabcache, extra) {
  const page = await browser.newPage({viewport:{width:393,height:852}, hasTouch:true, isMobile:true});
  if (LEGACY) await page.addInitScript(() => Object.defineProperty(window, 'PointerEvent', {value: undefined}));
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const q = '?renderer=v2&perf=1&tabcache=' + tabcache + (extra || '');
  await page.goto('http://127.0.0.1:' + port + '/perf.html' + q, {waitUntil: 'domcontentloaded'});
  await page.waitForSelector('#tabdock [data-tab="1"][data-folded="0"]', {timeout: 15000});
  await page.evaluate(PROBE);
  return {page, errors};
}

async function scenario(browser, port, name, sequence, tabcache) {
  const {page, errors} = await loadPanel(browser, port, tabcache, null);
  const records = [];
  for (const target of sequence) {
    const r = await doTap(page, target, {});
    if (r) records.push(r);
    await page.waitForTimeout(120);
  }
  let builtin = null;
  try {
    await page.locator('#perf .run').click();
    await page.waitForFunction(() => !perfRun && perfSeries.length === 10, null, {timeout: 16000});
    builtin = await page.evaluate(() => ({
      series: perfSeries.slice(), tabs: perfS.tabs.slice(), tabWait: perfS.tabWait.slice()
    }));
  } catch (e) {}
  const summary = await page.evaluate(() => ({
    renderer: CONTROLS.renderer, fast: fastTabs(), hits: perfS.hits, readyHits: perfS.readyHits,
    cacheKeys: cacheKeys.length, nodes: host.getElementsByTagName('*').length,
    changes: perfS.changes, bytes: perfS.bytes, total: perfS.total, packets: perfS.packets,
    cpuPeriod: perfPeriod, cpuTime: perfCpuTime, cpuPeak: perfPeak,
    rssSum: perfRss, rssMax: perfMaxRss, rssSamples: perfSamples,
    apply: perfS.apply.slice(), parse: perfS.parse.slice(), dom: perfS.dom.slice(),
    paint: perfS.paint.slice(), beforeTap: perfS.beforeTap.slice(), press: perfS.press.slice(),
    touchFrame: perfS.touchFrame.slice()
  }));
  const log = await (await fetch('http://127.0.0.1:' + port + '/_log')).json();
  await page.close();
  const ok = records.filter(r => !r.lost);
  const phase = k => pct(ok.map(r => r[k]).filter(v => v != null && v >= 0));
  return {name, sequence: sequence.length, lost: records.length - ok.length, attempts: records.length,
    phase: {tap_handler: phase('tapHandler'), handler_content: phase('handlerContent'),
      handler_raf2: phase('handlerRaf2'), handler_confirm: phase('handlerConfirm'),
      total: phase('total')},
    cached: ok.filter(r => r.cached).length, ready: ok.filter(r => r.ready).length,
    builtin: builtin ? {n: builtin.series.length, ms: pct(builtin.series),
      productTabs: builtin.tabs.length ? pct(builtin.tabs) : null} : null,
    summary, commandLog: log.length, errors};
}

async function netChecks(browser, port) {
  const results = {};
  const page = await browser.newPage({viewport:{width:393,height:852}, hasTouch:true, isMobile:true});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('http://127.0.0.1:' + port + '/perf.html?renderer=v2&perf=1&tabcache=0',
    {waitUntil: 'domcontentloaded'});
  await page.waitForSelector('#tabdock [data-tab="1"][data-folded="0"]', {timeout: 15000});
  await page.evaluate(PROBE);

  const boxFor = s => page.evaluate(s => {
    const el = document.querySelector('#tabdock [data-tab="1"][data-section="' + s + '"]');
    const r = el.getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  }, s);

  // 1) искусственная задержка ответа: холодная вкладка показывает wait, затем свежий ответ.
  let delayMs = 0;
  await page.route('**/*.svg*', async route => {
    if (route.request().url().indexOf('/perf.svg') >= 0 && delayMs)
      await new Promise(r => setTimeout(r, delayMs));
    await route.continue();
  });
  delayMs = 600;
  const gbox = await boxFor('graphs');
  await page.touchscreen.tap(gbox.x, gbox.y);
  await page.waitForTimeout(300);
  results.delayWaitSeen = await page.evaluate(() => host.classList.contains('wait'));
  await page.waitForTimeout(1400);
  results.delay = await page.evaluate(() => ({
    waitSeen: host.classList.contains('wait'),
    graphsShown: !!host.querySelector('[data-main="1"] g[data-art="chart"]'),
    active: (document.querySelector('#tabdock [data-tab="1"][data-folded="0"]')||{}).dataset.section
  }));
  delayMs = 0;
  await page.unroute('**/*.svg*');
  await page.waitForTimeout(300);

  // 2) обрыв и восстановление.
  let drop = false;
  await page.route('**/*.svg*', async route => {
    if (drop && route.request().url().indexOf('/perf.svg') >= 0) await route.abort();
    else await route.continue();
  });
  drop = true;
  await page.evaluate(() => { try { restartPoll(); refresh(true); } catch(e){} });
  const offlineSeen = await waitFor(page,
    () => document.body.classList.contains('panel-offline'), null, 8000);
  drop = false;
  const recT0 = Date.now();
  // Панель сама восстанавливается после одного цикла ждущего запроса
  // (~refresh секунд); ждём с запасом и фиксируем время.
  const recovered = await waitFor(page,
    () => !document.body.classList.contains('panel-offline'), null, 25000);
  results.drop = {
    offlineSeen,
    recovered,
    recoverySec: recovered ? Math.round((Date.now() - recT0) / 100) / 10 : null,
    active: await page.evaluate(() =>
      (document.querySelector('#tabdock [data-tab="1"][data-folded="0"]')||{}).dataset.section)
  };
  await page.unroute('**/*.svg*');
  await page.waitForTimeout(600);

  // 3) поздний ответ не откатывает к прежней вкладке.
  const hold = new Map();
  await page.route('**/*.svg*', async route => {
    const url = route.request().url();
    if (url.indexOf('/perf.svg') >= 0 && url.indexOf('open=heat') >= 0) {
      await new Promise(resolve => hold.set(url, resolve));
      hold.delete(url);
    }
    await route.continue();
  });
  const hbox = await boxFor('heat');
  const lbox = await boxFor('light');
  await page.touchscreen.tap(hbox.x, hbox.y);   // heat: холодная, ответ держим
  await page.waitForTimeout(300);
  await page.touchscreen.tap(lbox.x, lbox.y);   // light: тёплая, из кэша
  await page.waitForTimeout(500);
  for (const [, resolve] of hold) resolve();    // отпускаем поздний ответ heat
  hold.clear();
  await page.waitForTimeout(1200);
  results.late = await page.evaluate(() => ({
    active: (document.querySelector('#tabdock [data-tab="1"][data-folded="0"]')||{}).dataset.section,
    showsLight: !!host.querySelector('[data-main="1"] [data-title="Свет A"]'),
    showsHeat: !!host.querySelector('[data-main="1"] [data-title="Свет B"]')
  }));
  await page.unroute('**/*.svg*');

  results.commandLog = (await (await fetch('http://127.0.0.1:' + port + '/_log')).json()).length;
  results.errors = errors;
  await page.close();
  return results;
}

(async function () {
  const port = PORT || await freePort();
  const url = 'http://127.0.0.1:' + port + '/';
  const server = spawn(PYTHON, ['tools/visual/serve.py', String(port), CONFIG, '--history'],
    {cwd: ROOT, stdio: 'ignore'});
  console.log('Сервер: ' + PYTHON + ' на :' + port + ' · конфиг ' + CONFIG +
    ' · chromium ' + (CHROMIUM || '(playwright по умолчанию)') +
    ' · legacy=' + LEGACY + ' · tabcache=' + TABCACHE + ' · runs=' + RUNS);
  let browser = null;
  try {
    for (let i = 0; i < 80; i++) {
      try { if ((await fetch(url + 'healthz')).ok) break; } catch (e) {}
      await new Promise(r => setTimeout(r, 100));
    }
    browser = await chromium.launch({executablePath: CHROMIUM});
    const cpu0 = procSnapshot('chrome.*');

    const pair = ['heat', 'light'];
    const seq = ['heat', 'graphs', 'light'];
    for (let i = 0; i < RUNS; i++) seq.push(pair[i % 2]);
    seq.push('graphs', 'heat', 'light', 'graphs', 'heat', 'light');

    const t0 = Date.now();
    const s = await scenario(browser, port,
      (LEGACY ? 'legacy' : 'chromium') + ' tabcache=' + TABCACHE, seq, TABCACHE);
    const elapsed = (Date.now() - t0) / 1000;

    // холодные входы: кэш очищается перед каждым тапом (имитация первого входа
    // вкладки без предзагрузки); короткие light/heat + тяжёлая graphs.
    const cp = await loadPanel(browser, port, TABCACHE, null);
    const cold = [];
    for (const target of ['heat', 'graphs', 'light', 'graphs', 'heat', 'graphs']) {
      const r = await doTap(cp.page, target, {timeout: 8000, cold: true});
      if (r) cold.push(r);
      await cp.page.waitForTimeout(250);
    }
    const coldShort = cold.filter(r => (r.target === 'heat' || r.target === 'light') && !r.lost);
    const coldGraph = cold.filter(r => r.target === 'graphs' && !r.lost);
    const cPhase = (rs, k) => pct(rs.map(r => r[k]).filter(v => v != null && v >= 0));
    await cp.page.close();

    const cpu1 = procSnapshot('chrome.*');
    const net = await netChecks(browser, port);

    const result = {
      meta: {base: process.env.BASE_SHA || fs.readFileSync(path.join(ROOT, 'wbpanel', '__init__.py'), 'utf8').match(/__version__ = "([^"]+)"/)[1],
        platform: process.platform + '/' + (process.arch || ''),
        node: process.version, legacy: LEGACY, tabcache: TABCACHE, runs: RUNS,
        chromium: CHROMIUM || 'default', port, startedAt: new Date().toISOString()},
      scenario: s,
      cold: {
        short: {n: coldShort.length, tap_handler: cPhase(coldShort, 'tapHandler'),
          handler_content: cPhase(coldShort, 'handlerContent'),
          handler_raf2: cPhase(coldShort, 'handlerRaf2'),
          handler_confirm: cPhase(coldShort, 'handlerConfirm'),
          total: cPhase(coldShort, 'total')},
        graphs: {n: coldGraph.length, tap_handler: cPhase(coldGraph, 'tapHandler'),
          handler_content: cPhase(coldGraph, 'handlerContent'),
          handler_raf2: cPhase(coldGraph, 'handlerRaf2'),
          handler_confirm: cPhase(coldGraph, 'handlerConfirm'),
          total: cPhase(coldGraph, 'total')},
        errors: cp.errors
      },
      net,
      clientProc: {rssKB: cpu1.rssKB, rssStartKB: cpu0.rssKB, chromiumPids: cpu1.pids,
        elapsedSec: elapsed}
    };
    console.log(JSON.stringify(result, null, 2));
    if (OUT) fs.writeFileSync(OUT, JSON.stringify(result, null, 2));
  } finally {
    if (browser) await browser.close().catch(() => {});
    server.kill();
    await new Promise(r => setTimeout(r, 300));
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
