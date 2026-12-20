/* node tests/json_tiles_browser_check.js [base] against tools/visual/serve.py with pilot.yaml */
'use strict';
const {chromium} = require('playwright');
const assert = require('assert');
(async () => {
  const base = process.argv[2] || 'http://127.0.0.1:8847';
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM});
  try {
    const page = await browser.newPage({viewport: {width: 900, height: 900}});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    for (const renderer of ['v1', 'v2']) {
      await page.goto(base + '/pilot.html?renderer=' + renderer);
      await page.waitForSelector('#host [data-art="switch"]', {timeout: 10000});
      assert(await page.evaluate(() => {
        const svg = document.querySelector('#host svg');
        langSet('en');
        const ok = document.documentElement.lang === 'en' && svg.isConnected;
        langSet('ru');
        return ok && svg.isConnected && document.documentElement.lang === 'ru';
      }), renderer + ' language switch lost SVG');
    }
    const result = await page.evaluate(async () => {
      const types = [], pads = [];
      for (const path of ['pilot','devices','other','equipment','tile/equipment/0','tile/equipment/2',
                          'tile/devices/0','tile/devices/1','tile/devices/2','tile/pilot/2','tile/other/0']) {
        const text = await (await fetch(path + '.svg?json=1&theme=autumn' +
          (path.startsWith('tile/equipment') ? '&view=pad' : ''))).text();
        const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
        for (const src of doc.querySelectorAll('[data-v2json]')) {
          const p = jsonParse(src.getAttribute('data-v2json'));
          if (p.type === 'switch') {
            p.offline = true;
            src.setAttribute('data-v2json', JSON.stringify(p));
          }
          if (path === 'pilot' && p.type === 'dimmer') {
            p.on = true;
            p.level = 0.6;
            p.w = p.h;
            src.setAttribute('data-v2json', JSON.stringify(p));
            const art = v2Create(src);
            const glow = art.querySelector('rect[fill*="dglow"]');
            const clip = glow && glow.parentNode.getAttribute('clip-path');
            if (!clip || !doc.getElementById(clip.slice(5, -1))) throw Error('missing dimmer clip ' + clip);
          }
          const dest = v2Create(src);
          if (dest.getAttribute('data-v2mode') !== 'json' || !dest.childElementCount ||
              (p.type === 'switch' && !dest._v2dot)) throw Error(path + '/' + p.type);
          (path.startsWith('tile/') ? pads : types).push(p.type);
        }
      }
      return {types, pads};
    });
    for (const kind of ['dimmer','light','thermostat','ac','fancoil','curtain','roller']) {
      assert(result.types.includes(kind) && result.pads.includes(kind), kind + JSON.stringify(result));
    }
    for (const kind of ['switch','value','scene']) assert(result.types.includes(kind), kind);
    assert.deepStrictEqual(errors, []);
    console.log('OK', result);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
