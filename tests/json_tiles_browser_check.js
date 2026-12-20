/* Дымовая проверка в реальном Chromium (headless): страница V2 с json=1
   строит простые плитки из JSON, сложные остаются на SVG. Запуск:
   node tests/json_tiles_browser_check.js [base] */
'use strict';
const {chromium} = require('playwright');
const assert = require('assert');

(async () => {
  const base = process.argv[2] || 'http://127.0.0.1:8847';
  const browser = await chromium.launch();
  const page = await browser.newPage({viewport: {width: 900, height: 900}});
  await page.goto(base + '/pilot.html?renderer=v2', {waitUntil: 'load', timeout: 30000});
  await page.waitForSelector('svg g[data-art="switch"]', {timeout: 15000});
  await page.waitForTimeout(1500);

  const report = await page.evaluate(() => {
    const out = {json: [], svg: []};
    document.querySelectorAll('svg g[data-art]').forEach(g => {
      const kind = g.getAttribute('data-art');
      if (g.getAttribute('data-v2mode') === 'json') out.json.push(kind);
      else out.svg.push(kind);
    });
    // Переключение языка: статические подписи и <html lang> меняются живьём.
    const back = document.getElementById('back');
    const back0 = back ? back.textContent : '';
    let backRu = '', backEn = '';
    if (typeof langSet === 'function') {
      langSet('ru'); backRu = back ? back.textContent : '';
      langSet('en'); backEn = back ? back.textContent : '';
    }
    const langAttr = document.documentElement.getAttribute('lang');
    const stats = (typeof v2JsonStats !== 'undefined') ? v2JsonStats : null;
    return {json: out.json, svg: out.svg, back0: back0, backRu: backRu,
            backEn: backEn, langAttr: langAttr, stats: stats};
  });

  // Простые плитки строятся из JSON, сложные остаются на SVG.
  assert(report.json.indexOf('switch') >= 0, 'switch должен строиться из JSON');
  assert(report.json.indexOf('value') >= 0, 'value должен строиться из JSON');
  assert(report.svg.indexOf('dimmer') >= 0, 'dimmer должен остаться на SVG');
  assert(report.json.indexOf('dimmer') < 0, 'dimmer не должен быть JSON');
  // Смена языка на живом узле: <html lang> и статическая подпись меняются.
  assert.strictEqual(report.langAttr, 'en', 'html lang не переключился');
  assert.strictEqual(report.backRu, 'Панели', 'RU не применился: "' + report.backRu + '"');
  assert.strictEqual(report.backEn, 'Panels', 'EN не применился: "' + report.backEn + '"');
  // Диагностика насчитала создание.
  assert(report.stats && report.stats.create >= 1, 'v2JsonStats.create должен быть > 0');

  await page.screenshot({path: '/tmp/wbpanel-json-tiles.png', fullPage: false});
  console.log('OK json_tiles chromium: JSON ' + report.json.join(',')
    + ' | SVG ' + report.svg.join(',') + ' | back "' + report.backRu + '" / "'
    + report.backEn + '" | create=' + report.stats.create);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
