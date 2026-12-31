// Проверка страницы в настоящем браузере (с 1.46): сам поднимает тестовый
// сервер (tools/visual/serve.py) на выдуманных приборах и проходит то, чем
// пользуются руками: страницы без ошибок JS, окна, пульт фанкойла,
// выключатель, меню шестерёнки, окно «Сегодня», обновление без головы,
// «облегчённо», замер ?perf=1.
//
//   npm i --no-save playwright && node tests/browser_check.js
//
// Браузер - тот, что знает Playwright, или путь в переменной CHROMIUM.
// Порт сервера - переменная PORT (по умолчанию 8899).
const {chromium} = require('playwright');
const {spawn} = require('child_process');
const path = require('path');
const http = require('http');

const ROOT = path.join(__dirname, '..');
const PORT = +(process.env.PORT || 8899);
const BASE = 'http://127.0.0.1:' + PORT + '/';
let failed = 0;

function ok(name, cond, extra) {
  if (!cond) failed++;
  console.log((cond ? 'ok   ' : 'FAIL ') + name + (extra ? '  ' + extra : ''));
}
function get(url) {
  return new Promise(res => {
    http.get(url, r => { let b = ''; r.on('data', d => b += d); r.on('end', () => res({status: r.statusCode, body: b})); })
      .on('error', () => res({status: 0, body: ''}));
  });
}
async function waitServer() {
  for (let i = 0; i < 60; i++) {
    const r = await get(BASE + 'healthz');
    if (r.status === 200) return true;
    await new Promise(r => setTimeout(r, 250));
  }
  return false;
}
async function log() { return JSON.parse((await get(BASE + '_log')).body || '[]'); }

async function editorFlow(browser) {
  const port = PORT + 1;
  const base = 'http://127.0.0.1:' + port + '/';
  const fixture = path.join(ROOT, 'tests/fixtures/editor/managed.yaml');
  const child = spawn('python3', [path.join(ROOT, 'tools/visual/serve.py'), String(port), fixture],
                      {cwd: ROOT, stdio: 'ignore'});
  const context = await browser.newContext({viewport: {width: 1200, height: 850}});
  try {
    for (let i = 0; i < 60 && (await get(base + 'healthz')).status !== 200; i++) {
      await new Promise(resolve => setTimeout(resolve, 200));
    }
    const p = await context.newPage();
    const errors = [];
    p.on('pageerror', e => errors.push(e.message));
    p.on('dialog', dialog => dialog.accept());
    await p.goto(base);
    let rejectDraft = true;
    await p.route('**/api/editor/drafts', route => {
      if (!rejectDraft) return route.continue();
      rejectDraft = false;
      return route.fulfill({status: 403, json: {error: {
        code: 'origin', message: 'Редактор не смог подтвердить адрес страницы.'
      }}});
    });
    await p.getByRole('link', {name: 'Редактор панелей'}).click();
    const retry = p.getByRole('button', {name: 'Повторить загрузку редактора'});
    await retry.waitFor();
    ok('редактор: подсказка о доступе', (await p.locator('#status').innerText()).includes('адрес страницы'));
    const [draft] = await Promise.all([
      p.waitForResponse(r => r.url() === base + 'api/editor/drafts' && r.request().method() === 'POST'),
      retry.click()
    ]);
    if (draft.status() !== 201) {
      throw new Error('Повторное создание черновика: HTTP ' + draft.status() + ', ожидался 201');
    }
    const createdDraft = await draft.json();
    await p.click('#library-link');
    await p.waitForURL(url => url.pathname === '/editor/library');
    await p.locator('#workspace').waitFor();
    ok('библиотека: переход сохраняет черновик', await p.evaluate(id =>
      JSON.parse(sessionStorage.getItem('wb-editor:shared')).id === id, createdDraft.draft_id));
    await p.fill('#library-search', 'dimmer');
    ok('библиотека: поиск по типу', await p.locator('#library-list [data-element]').count() === 2
       && await p.locator('#library-list [data-element="light"]').isVisible());
    await p.fill('#library-search', 'нет-такого-элемента');
    ok('библиотека: пустой результат', await p.locator('#library-empty').isVisible()
       && await p.locator('#library-list [data-element]').count() === 0);
    await p.fill('#library-search', 'Подсветка');
    await p.locator('#library-list [data-element="light"]').click();
    const command = p.locator('#property-fields [name=command_topic_brightness]');
    ok('библиотека: топик команды изначально свёрнут', await command.isHidden());
    await p.locator('#advanced-properties > summary').click();
    ok('библиотека: топик команды доступен после раскрытия', await command.isVisible());
    await p.locator('#advanced-properties > summary').click();
    await p.locator('#property-guide summary').click();
    ok('библиотека: пример для диммера', (await p.locator('#guide-example').innerText()).includes('wb-mdm3_119/Channel 1'));
    await p.fill('#property-fields [name=channel_brightness]', 'dm/Edited level');
    const [edited] = await Promise.all([
      p.waitForResponse(r => r.url().endsWith('/operation') && r.request().method() === 'POST'),
      p.click('#save-properties')
    ]);
    ok('библиотека: поле яркости диммера в черновике', edited.ok() &&
       (await edited.json()).library.find(e => e.id === 'light').properties
         .some(f => f.key === 'channel_brightness' && f.value === 'dm/Edited level'));
    await p.waitForFunction(() => document.querySelector('#property-preview').naturalWidth > 0);
    ok('библиотека: предпросмотр и затронутые панели', (await p.locator('#element-usage').innerText()).includes('room'));
    await p.click('#editor-link');
    await p.waitForURL(url => url.pathname === '/editor');
    await p.locator('#workspace').waitFor();
    ok('библиотека: возврат к тому же черновику', await p.evaluate(id =>
      JSON.parse(sessionStorage.getItem('wb-editor:shared')).id === id, createdDraft.draft_id));
    await p.locator('#structure summary').click();
    await p.fill('#create-panel [name=key]', 'new-room');
    await p.fill('#create-panel [name=caption]', 'Новая комната');
    await p.click('#create-panel button');
    await p.waitForFunction(() => document.querySelector('#panels').value === 'new-room');
    await p.fill('#create-section [name=caption]', 'Сцены');
    await p.click('#create-section button');
    await p.waitForFunction(() => document.querySelector('#sections option:checked').textContent === 'Сцены');
    await p.fill('#assign-screen [name=screen]', 'wall-esp');
    await p.click('#assign-screen button');
    await p.waitForFunction(() => document.querySelector('#screen-list').textContent.includes('wall-esp'));
    await p.click('#remove-section');
    await p.waitForFunction(() => document.querySelector('#remove-section').disabled && document.querySelector('#sections').options.length === 1);
    await p.selectOption('#panels', 'room');
    await p.fill('#assign-screen [name=screen]', 'wall-esp');
    await p.click('#assign-screen button');
    await p.waitForFunction(() => document.querySelector('#screen-list').textContent.includes('wall-esp'));
    await p.selectOption('#panels', 'new-room');
    await p.click('#remove-panel');
    await p.waitForFunction(() => !document.querySelector('#panels option[value="new-room"]'));
    ok('редактор: панели, разделы и переназначение ESP32', await p.locator('#panels').inputValue() === 'room');
    await p.locator('#structure summary').click();
    await p.selectOption('#panels', 'summary');
    await p.selectOption('#sections', '1');
    ok('редактор: импортированный раздел', (await p.locator('#sources').innerText()).includes('room')
       && await p.locator('#library').isHidden());
    const slowPreview = '**/preview/summary.svg*';
    let attempts = 0;
    await p.route(slowPreview, async route => {
      attempts++;
      await new Promise(resolve => setTimeout(resolve, 13000));
      await route.fulfill({status: 422, json: {error: {code: 'protected_output', message: 'SVG скрыт'}}});
    });
    await p.click('.preview-options summary');
    await p.locator('#cols').fill('2');
    await p.locator('#cols').dispatchEvent('change');
    await p.locator('#layout .layout-grid > div').first().waitFor();
    await p.locator('#refresh-preview').waitFor();
    ok('редактор: медленный SVG, список плиток и отдельный повтор', attempts === 1
       && await p.locator('#refresh-preview').isVisible());
    await p.unroute(slowPreview);
    await p.locator('#sources a').click();
    await p.fill('#search', 'Выключатель без канала');
    await p.selectOption('#elements', 'invalid_switch');
    await p.click('#add');
    await p.waitForFunction(() => document.querySelectorAll('#instances li').length === 4);
    await p.locator('#instances li [aria-pressed]').last().click();
    await p.click('#check');
    await p.locator('#instances .invalid').waitFor();
    ok('редактор: ошибка кандидата и плитки', (await p.locator('#instance-error').innerText()).includes('У плитки неполные или неверные настройки'));
    await p.click('#remove');
    await p.waitForFunction(() => document.querySelectorAll('#instances li').length === 3);
    await p.fill('#search', 'Дополнительная подсветка');
    await p.selectOption('#elements', 'extra_light');
    await p.click('#add');
    await p.waitForFunction(() => document.querySelectorAll('#instances li').length === 4);
    const added = await p.locator('#instances li').last().getAttribute('data-instance');
    await p.locator('#instances li [aria-pressed]').first().click();
    await p.locator('#instances li').last().locator('[data-direction=up]').click();
    await p.waitForFunction(text => document.querySelectorAll('#instances li')[2].dataset.instance === text, added);
    await p.locator('#instances li').nth(2).locator('[data-direction=down]').click();
    await p.waitForFunction(id => document.querySelectorAll('#instances li')[3].dataset.instance === id, added);
    ok('редактор: обе стрелки перемещают свою плитку', await p.locator('#instances li').last().locator('[data-direction=down]').isDisabled());
    await p.locator('#instances li [aria-pressed]').last().click();
    await p.evaluate(() => { window.savedList = document.querySelector('#instances'); window.savedForm = document.querySelector('#width'); window.savedRow = document.querySelector('#instances li:last-child'); });
    await p.fill('#width', '1.5');
    await p.fill('#height', '1.5');
    await p.fill('#title', 'Browser LED');
    await p.locator('#placement button[type=submit]').click();

    await p.waitForFunction(() => document.querySelector('#status').textContent.includes('Сохранено'));
    ok('редактор: название сохраняет DOM списка и формы', await p.evaluate(() => window.savedList === document.querySelector('#instances') && window.savedRow === document.querySelector('#instances li:last-child') && window.savedForm === document.querySelector('#width')));

    await p.waitForFunction(() => {
      const img = document.getElementById('preview-image');
      return !img.hidden && img.naturalWidth > 0 && decodeURIComponent(img.src).includes('Browser LED');
    });
    ok('редактор: размеры и название в кандидате', !(await get(base + 'room.svg')).body.includes('Browser LED'));
    await p.fill('#width', '2');
    const previousImage = await p.locator('#preview-image').getAttribute('src');
    await p.locator('#placement button[type=submit]').click();
    await p.waitForFunction(src => document.querySelector('#preview-image').src !== src, previousImage);
    ok('редактор: размер обновляет SVG', await p.locator('#preview-image').isVisible());

    await p.click('#pad');
    await p.waitForFunction(() => document.getElementById('pad-image').naturalWidth > 0);
    let mainPreviews = 0;
    p.on('request', request => { if (request.url().includes('/preview/')) mainPreviews++; });
    await p.click('#pad'); // close
    await p.click('#pad'); // only the pad request
    await p.waitForFunction(() => document.querySelector('#pad-status').textContent === '');
    ok('редактор: пульт не перестраивает панель', mainPreviews === 0);
    if (!await p.isVisible('#panel-settings')) await p.click('#structure summary');
    await p.click('#panel-settings');
    await p.fill('#setting-title', 'Room settings');
    await p.fill('#setting-cols', '2');
    await p.selectOption('#setting-hidden', 'true');
    await p.selectOption('#setting-saver_mode', 'on');
    await p.fill('#setting-saver_after', '2m');
    await p.selectOption('#setting-saver_panel', 'utility');
    // The save status can render before Playwright sees the asynchronous preview request.
    await Promise.all([
      p.waitForResponse(r => r.url().includes('/preview/') && r.ok()),
      p.locator('#settings-form button[type=submit]').click()
    ]);
    await p.waitForFunction(() => document.querySelector('#status').textContent.includes('Сохранено'));
    ok('редактор: настройки панели обновляют SVG', mainPreviews === 1 && (await p.locator('#panels option:checked').innerText()).includes('Room settings'));
    await p.setViewportSize({width: 390, height: 844});
    ok('редактор: превью перед списком', await p.evaluate(() => {
      return document.querySelector('.preview').offsetTop < document.querySelector('.components').offsetTop &&


            getComputedStyle(document.querySelector('#actions')).position === 'static' &&
            document.documentElement.scrollWidth <= innerWidth && document.querySelector('[data-direction=up]').offsetWidth >= 42;
    }));
    const selectedRow = p.locator('#instances li [aria-pressed]').last();
    await selectedRow.scrollIntoViewIfNeeded();

    await selectedRow.click();
    ok('выбор без перекрытия', !await p.isVisible('#inspector'));
    const edit = p.locator('#instances li:last-child .row-placement');
    await edit.scrollIntoViewIfNeeded();
    const scrollBefore = await p.evaluate(() => window.pageYOffset);
    await edit.click();
    ok('редактор: свойства снизу на телефоне', await p.locator('#inspector').getAttribute('aria-modal') === 'true'
       && await p.locator('#placement').isVisible());
    await p.fill('#width', '2.5');
    await p.fill('#title', 'Mobile LED');
    const srcBefore = await p.locator('#preview-image').getAttribute('src');
    await p.locator('#placement button[type=submit]').click();
    await p.waitForFunction(() => document.querySelector('#edit-status').textContent.includes('Сохранено'));
    await p.waitForFunction(src => document.querySelector('#preview-image').src !== src, srcBefore);
    ok('редактор: обновление мобильного превью', mainPreviews === 2
       && decodeURIComponent(await p.locator('#preview-image').getAttribute('src')).includes('Mobile LED')
       && await p.locator('#width').inputValue() === '2.5'
       && await p.evaluate(() => window.savedForm === document.querySelector('#width')));
    await p.keyboard.press('Escape');
        ok('редактор: закрытие возвращает прокрутку и фокус', await p.evaluate(y => Math.abs(window.pageYOffset - y) < 2 && document.activeElement === document.querySelector('#instances li:last-child .row-placement'), scrollBefore));
    const resumePath = base + 'api/editor/drafts/' + createdDraft.draft_id;
    const [resumed] = await Promise.all([p.waitForResponse(r => r.url() === resumePath), p.reload()]);
    await p.locator('#instances [aria-pressed=true]').waitFor();
    ok('редактор: вкладка восстановила черновик и выбор', resumed.ok()
       && await p.locator('#panels').inputValue() === 'room'
       && (await p.locator('#instances [aria-pressed=true]').innerText()).includes('Mobile LED'));
    if (!await p.isVisible('#panel-settings')) await p.click('#structure summary');
    await p.click('#panel-settings');
    ok('редактор: сохранённые настройки доступны повторно', await p.locator('#setting-cols').inputValue() === '2'
       && await p.locator('#setting-saver_after').inputValue() === '2m');
    await p.click('#close-inspector');
    await p.selectOption('#panels', 'summary');
    await p.selectOption('#sections', '0');
    await p.click('#section-settings');
    await p.fill('#setting-title', 'Night view');
    await p.selectOption('#setting-saver_mode', 'on');
    await p.fill('#setting-saver_after', '30s');
    await p.locator('#settings-form button[type=submit]').click();
    await p.waitForFunction(() => document.querySelector('#edit-status').textContent.includes('Сохранено'));
    await p.click('#close-inspector');
    await p.selectOption('#panels', 'room');
    await p.route('**/publish', async route => {
      const response = await route.fetch();
      if (response.status() !== 200) throw new Error('Публикация: HTTP ' + response.status());
      await route.abort('failed');
    });
    await p.click('#publish');
    await p.waitForFunction(() => document.getElementById('status').textContent.includes('Опубликовано'));
    ok('редактор: публикация', (await get(base + 'room.svg?theme=dark')).body.includes('Mobile LED'));
    await p.waitForFunction(() => document.getElementById('status').textContent.includes('Можно продолжать'));
    ok('редактор: продолжение после потери ответа', await p.locator('#panels').inputValue() === 'room'
       && await p.locator('#publish').isDisabled());
    const other = await context.newPage();
    other.on('dialog', dialog => dialog.accept());
    await other.goto(base + 'editor/room');
    await other.click('#history');
    await other.getByRole('button', {name: 'Откатить к этой ревизии'}).click();
    await other.waitForFunction(() => document.getElementById('status').textContent.includes('Откат выполнен'));
    const deletes = other.getByRole('button', {name: 'Удалить ревизию'});
    await deletes.first().waitFor();
    const snapshots = await deletes.count();
    await deletes.first().click();
    await other.waitForFunction(count => Array.from(document.querySelectorAll('#details button')).filter(b => b.textContent === 'Удалить ревизию').length === count - 1, snapshots);
    await p.click('#check');
    await p.waitForFunction(() => document.getElementById('status').textContent.includes('Активная конфигурация изменилась'));
    ok('редактор: откат и конфликт черновика', !(await get(base + 'room.svg?theme=dark')).body.includes('Browser LED')
       && errors.length === 0, errors.join(' | '));
  } finally {
    await context.close();
    child.kill();
  }
}

(async () => {
  const srv = spawn('python3', [path.join(ROOT, 'tools/visual/serve.py'), String(PORT)],
                    {cwd: ROOT, stdio: ['ignore', 'ignore', 'pipe']});
  let srvErr = '';
  srv.stderr.on('data', d => { srvErr += d; });
  if (!(await waitServer())) { console.log('сервер не поднялся\n' + srvErr.slice(-2000)); process.exit(1); }

  const opts = {args: ['--no-sandbox']};
  if (process.env.CHROMIUM) opts.executablePath = process.env.CHROMIUM;
  const br = await chromium.launch(opts);
  async function page(url, setup) {
    const ctx = await br.newContext({viewport: {width: 390, height: 844}});
    const p = await ctx.newPage();
    p.errors = [];
    p.on('pageerror', e => p.errors.push(e.message));
    p.on('console', m => { if (m.type() === 'error') p.errors.push(m.text()); });
    if (setup) await p.addInitScript(setup);
    await p.goto(BASE + url);
    await p.waitForTimeout(1500);
    return p;
  }
  async function tap(p, sel) {
    const el = await p.$(sel);
    if (!el) return false;
    const b = await el.boundingBox();
    await p.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
    return true;
  }

  try {
    // 1. страницы и темы - без ошибок JS
    for (const u of ['gal.html', 'misc.html', 'obj.html', 'day.html', 'tint.html', 'fcs.html',
                     'clim.html', 'acc.html', '_demo.html', 'themes', 'check', 'docs',
                     'gal.html?theme=glass', 'gal.html?theme=noir-dark', 'gal.html?theme=neumo',
                     'gal.html?theme=glass-day']) {
      const p = await page(u);
      ok('страница ' + u, p.errors.length === 0, p.errors.slice(0, 2).join(' | '));
      await p.context().close();
    }

    // 2. окна и пульты всех видов открываются и закрываются
    for (const u of ['obj.html', 'misc.html', 'gal.html', 'clim.html']) {
      const p = await page(u);
      const kinds = await p.evaluate(() => {
        const seen = {}, out = [];
        document.querySelectorAll('#host [data-pad]').forEach((n, i) => {
          const k = n.getAttribute('data-pad'); if (!seen[k]) { seen[k] = 1; out.push([k, i]); }
        });
        return out;
      });
      for (const [k, i] of kinds) {
        await p.evaluate(i => openPad(document.querySelectorAll('#host [data-pad]')[i]), i);
        await p.waitForTimeout(500);
        const open = await p.evaluate(() => document.getElementById('ov').classList.contains('open'));
        await p.evaluate(() => closeOv());
        await p.waitForTimeout(300);
        // камеры в тестовом наборе нет - её кадр отвечает ошибкой, это не сбой страницы
        const errs = p.errors.filter(e => !/Failed to load resource/.test(e));
        ok('окно ' + k + ' (' + u + ')', open && errs.length === 0, errs.slice(0, 1).join(''));
      }
      await p.context().close();
    }

    // 3. выключатель: нажатие уходит в брокер, плитка переключается
    {
      const p = await page('misc.html');
      const before = await p.evaluate(() => document.querySelector('[data-kind="switch"]').getAttribute('data-state'));
      await tap(p, '[data-kind="switch"]');
      await p.waitForTimeout(2000);
      const after = await p.evaluate(() => document.querySelector('[data-kind="switch"]').getAttribute('data-state'));
      const sent = await log();
      ok('выключатель', before !== after && sent.some(s => s[0].indexOf('/devices/sw/controls/') === 0),
         before + ' -> ' + after);
      // обновление после нажатия пришло без головы
      const lean = await p.evaluate(() => !!(HEAD && HEAD.mark));
      ok('голова панели запомнена', lean);
      await p.context().close();
    }

    // 4. пульт фанкойла: клавиша скорости уходит командой
    {
      const p = await page('gal.html');
      await p.evaluate(() => expand(document.querySelector('[data-kind="fancoil"]')));
      await p.waitForTimeout(1500);
      const n0 = (await log()).length;
      const key = await p.$('#ov [data-z="key"]');
      if (key) {
        const keys = await p.$$('#ov [data-z="key"]');
        const b = await keys[keys.length - 2].boundingBox();
        await p.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
        await p.waitForTimeout(800);
      }
      const sent = (await log()).slice(n0);
      ok('пульт фанкойла', !!key && sent.some(s => /fan\/on$/.test(s[0])), JSON.stringify(sent));
      await p.context().close();
    }

    // 5. меню шестерёнки: колонки, закрытие нажатием мимо, «назад»
    {
      const p = await page('gal.html');
      await tap(p, '[data-nav="menu"]');
      await p.waitForTimeout(300);
      const opened = await p.evaluate(() => document.getElementById('navmenu').classList.contains('open'));
      await p.click('#navmenu [data-v="3"]');
      await p.waitForTimeout(1200);
      const cols = await p.evaluate(() => COLS);
      await p.mouse.click(200, 842);   // ниже меню: с 1.57 оно до самого низа
      await p.waitForTimeout(300);
      const closed = await p.evaluate(() => !document.getElementById('navmenu').classList.contains('open'));
      ok('шестерёнка', opened && cols === '3' && closed, 'cols=' + cols);
      // нажатие мимо меню на полсекунды гасит касания - как на планшете
      await p.waitForTimeout(600);
      await tap(p, '[data-nav="back"]');
      await p.waitForTimeout(800);
      ok('кнопка «назад»', /\/(\?|$)/.test(p.url().replace(BASE, '/')), p.url());
      await p.context().close();
    }

    // 6. окно «Сегодня»: галочка отмечает пункт списка
    {
      const p = await page('day.html');
      await p.evaluate(() => openPad(document.querySelector('[data-pad="today"]')));
      await p.waitForTimeout(1200);
      const boxes = await p.evaluate(() => document.querySelectorAll('#ov .lst').length);
      const n0 = await p.evaluate(() => document.querySelectorAll('#ov .lrow:not(.done)').length);
      await p.click('#ov .lrow .lchk');
      await p.waitForTimeout(1200);
      const n1 = await p.evaluate(() => document.querySelectorAll('#ov .lrow:not(.done)').length);
      ok('окно «Сегодня»', boxes === 2 && n1 === n0 - 1, boxes + ' блока, пунктов ' + n0 + ' -> ' + n1);
      await p.context().close();
    }

    // 7. облегчённо: адрес с lite=1, у стекла нет отсвета, анимации стоят
    {
      const p = await page('gal.html?theme=glass', () => { try { localStorage.setItem('wb-panel-lite', '1'); } catch (e) {} });
      const st = await p.evaluate(() => ({q: Q(), glare: !!document.querySelector('#host [data-glare]'),
        paused: document.querySelector('#host svg').animationsPaused()}));
      ok('облегчённо', /lite=1/.test(st.q) && !st.glare && st.paused, JSON.stringify(st));
      await p.context().close();
    }

    // 9. раздел свернули - части главной группы сводятся без полной замены,
    //    и на экране ровно то, что прислал сервер
    {
      // Сравниваем с исходным русским SVG, включая заголовок уведомлений.
      const p = await page('acc.html?lang=ru&renderer=v1');
      await p.evaluate(() => { MODE = 'list'; saveFold(); refresh(true); });
      await p.waitForTimeout(1500);
      const before = await p.evaluate(() => ({merged: perfMerged, n: document.querySelectorAll('#host [data-main] > *').length}));
      await p.evaluate(() => toggleSection(document.querySelector('[data-section]')));
      await p.waitForTimeout(1800);
      const st = await p.evaluate(() => fetch(svgUrl(Q()).replace(/have=[^&]*&/, ''), {cache: 'no-store'})
        .then(r => r.text()).then(t => {
          // часы живые: минута может смениться между ответами
          const live = a => a.filter(x => !/class="(clock|h1-sub date)"/.test(x));
          const fresh = live(partsOf(mainOf(parseSvg(t))));
          const root = parseSvg(t), cur = document.querySelector('#host svg');
          const shown = live(partsOf(mainOf(cur)));
          return {merged: perfMerged, n: shown.length, same: fresh.join('') === shown.join('')
            && root.getAttribute('viewBox') === cur.getAttribute('viewBox')
            && root.getAttribute('height') === cur.getAttribute('height')};
        }));
      // голова не поменялась: следующий ответ - без неё, с новой высотой
      const lean = await p.evaluate(() => fetch(svgUrl(Q()), {cache: 'no-store'}).then(r =>
        ({lean: r.headers.get('X-Panel-Lean'), h: r.headers.get('X-Panel-Height'),
          shown: document.querySelector('#host svg').getAttribute('height')})));
      st.lean = lean.lean === '1' && lean.h === lean.shown;
      st.text = await p.evaluate(() => TEXT_PARTS && HTML_PARTS);
      ok('свёртка раздела без полной замены', st.merged > before.merged && st.same && st.lean && st.text && st.n !== before.n,
         JSON.stringify([before, st]));
      await p.evaluate(() => { MODE = ''; FOLDED = []; saveFold(); });
      await p.context().close();
    }

    // 11. вкладки сверху: «назад» и шестерёнка в приколотой полосе (1.50)
    {
      const p = await page('tabs.html');
      const st = await p.evaluate(() => ({
        back: !!document.querySelector('#tabdock [data-nav="back"]'),
        head: document.querySelectorAll('#host [data-nav]').length,
        hidden: !!document.querySelector('#host [data-tabbar] [data-nav="menu"]')}));
      await tap(p, '#tabdock [data-nav="menu"]');
      await p.waitForTimeout(400);
      st.menu = await p.evaluate(() => document.getElementById('navmenu').classList.contains('open'));
      ok('кнопки в ряду вкладок', st.back && st.menu && st.head === 2 && st.hidden, JSON.stringify(st));
      await p.context().close();
    }

    // 12. своя картинка обоев стекла (1.50): фон страницы и линза
    {
      const p = await page('gal.html?theme=glass');
      const st = await p.evaluate(() => {
        const pw = document.getElementById('pagewall'), img = document.querySelector('#host [data-wall] image');
        return {page: pw ? /url\(.*wall\//.test(pw.style.background) : false,
                lens: !!img, size: img ? +img.getAttribute('height') : 0};
      });
      const r = await p.evaluate(() => fetch(document.querySelector('#host svg').getAttribute('data-wall-img'))
        .then(r => r.status + ' ' + r.headers.get('content-type')));
      ok('обои своей картинкой', st.page && st.lens && st.size > 100 && r === '200 image/jpeg', JSON.stringify(st) + ' ' + r);
      await p.context().close();
    }

    // 13. жесты на плитках (с 1.53 - как в пульте; термостат с 1.59 - лучом):
    //     диммер вверх - ярче, термостат - поворот ручки по кругу,
    //     кондиционер - шкала за пальцем (влево - теплее), шар вбок - теплота
    {
      const p = await page('gal.html', () => { try { localStorage.setItem('wb-panel-drag', '1'); } catch (e) {} });
      // path(k, b) - точка пальца на шаге k из 8 по рамке плитки b
      async function swipe(sel, path) {
        const el = await p.$(sel);
        await el.scrollIntoViewIfNeeded();
        const b = await el.boundingBox();
        const s0 = path(0, b);
        await p.mouse.move(s0[0], s0[1]); await p.mouse.down();
        for (let k = 1; k <= 8; k++) { const q = path(k, b); await p.mouse.move(q[0], q[1]); await p.waitForTimeout(40); }
        // живая плитка (1.52): рисунок самой плитки идёт за пальцем, без плашки
        const lt = await p.evaluate(() => !!(press && press.drag && press.drag.lt));
        await p.mouse.up(); await p.waitForTimeout(900);
        return lt;
      }
      const line = (dx, dy) => (k, b) => [b.x + b.width / 2 + dx * k / 8, b.y + b.height / 2 + dy * k / 8];
      // по кругу ручки термостата по часовой: от верха на 40°
      const knob = (k, b) => {
        const cx = b.x + b.width / 2, cy = b.y + b.height * 0.585, r = 0.33 * b.width;
        const a = (-90 + 40 * k / 8) * Math.PI / 180;
        return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
      };
      const n0 = (await log()).length;
      const st = await p.evaluate(() => {
        const q = s => document.querySelector(s);
        return {cls: document.documentElement.className, ta: getComputedStyle(q('#host')).touchAction,
          lvl: +q('[data-kind="dimmer"]').getAttribute('data-level'),
          tgt: +q('[data-kind="thermostat"]').getAttribute('data-target'),
          ac: +q('[data-kind="ac"]').getAttribute('data-ac-now'),
          acTopic: q('[data-kind="ac"]').getAttribute('data-ac-target'),
          tempTopic: q('[data-kind="light"]').getAttribute('data-temp')};
      });
      st.live = [await swipe('[data-kind="dimmer"]', line(0, -70)),
                 await swipe('[data-kind="thermostat"]', knob),
                 await swipe('[data-kind="ac"]', line(-70, 0)),
                 await swipe('[data-kind="light"]', line(60, 0))];
      // 1.59: термостат - луч от оси к пальцу и есть уставка (18° при шкале
      // 14..30 - четверть дуги от начала, 148° + 61°); колесо кондиционера
      // под пальцем - плавно (raw не по шагу)
      const ray = (k, b) => {
        const cx = b.x + b.width / 2, cy = b.y + b.height * 0.585, r = 0.33 * b.width * k / 8;
        const a = (148 + 244 * (18 - 14) / 16) * Math.PI / 180;
        return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
      };
      await swipe('[data-kind="thermostat"]', ray);
      {
        const el = await p.$('[data-kind="ac"]'), b = await el.boundingBox();
        await p.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await p.mouse.down();
        for (let k = 1; k <= 5; k++) { await p.mouse.move(b.x + b.width / 2 - 7 * k, b.y + b.height / 2); await p.waitForTimeout(30); }
        st.acRaw = await p.evaluate(() => press && press.drag ? press.drag.m.raw : null);
        await p.mouse.up(); await p.waitForTimeout(900);
      }
      const sent = (await log()).slice(n0);
      const val = topic => sent.filter(s => s[0] === topic).map(s => +s[1]);
      const bright = sent.filter(s => /Channel 1\/on$/.test(s[0])).map(s => +s[1]);
      st.bright = bright; st.tgt2 = val('th/tgt/on'); st.ac2 = val(st.acTopic.startsWith('@v2/') ? '/devices/ac_cool/controls/target_temp/on' : st.acTopic);
      st.temp2 = val(st.tempTopic.startsWith('@v2/') ? '/devices/led/controls/CCT1 Temperature/on' : st.tempTopic);
      st.toggled = sent.some(s => s[0] === '/devices/dm/controls/K1/on' && s[1] === '0');
      ok('жесты на плитках', /tdrag/.test(st.cls) && st.ta === 'none'
         && bright.length && bright[bright.length - 1] > st.lvl * 100
         && st.tgt2.length === 2 && st.tgt2[0] > st.tgt && st.tgt2[1] === 18
         && st.ac2.length >= 1 && st.ac2[0] > st.ac
         && typeof st.acRaw === 'number' && Math.abs(st.acRaw - Math.round(st.acRaw * 2) / 2) > 0.01
         && st.temp2.length === 1 && !st.toggled && st.live.every(Boolean), JSON.stringify(st));
      // 1.59: окно не закрывается запоздалым касанием по фону сразу после
      // открытия (старый планшет); идущий жест держит обновления и дольше 10 с
      const guard = await p.evaluate(async () => {
        openPad(document.querySelector('[data-kind="thermostat"]'));
        ov.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
        ov.dispatchEvent(new MouseEvent('click', {bubbles: true}));
        const stays = ov.classList.contains('open');
        await new Promise(r => setTimeout(r, 600));
        ov.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
        ov.dispatchEvent(new MouseEvent('click', {bubbles: true}));
        const closes = !ov.classList.contains('open');
        const keep = [fingerDown, lastDown, press, fingerMoveAt]; fingerMoveAt = 0;
        fingerDown = true; lastDown = Date.now() - 20000; press = {drag: {}};
        const held = fingerHeld(); press = null; const lost = !fingerHeld();
        fingerDown = keep[0]; lastDown = keep[1]; press = keep[2]; fingerMoveAt = keep[3];
        return {stays, closes, held, lost};
      });
      ok('окно и долгий жест', guard.stays && guard.closes && guard.held && guard.lost, JSON.stringify(guard));
      await p.context().close();
    }

    // 14. ручки шлют сразу (1.51): пульт диммера - значения и по дороге
    {
      const p = await page('gal.html', () => { try { localStorage.setItem('wb-panel-live', '1'); } catch (e) {} });
      await p.evaluate(() => openPad(document.querySelector('[data-kind="dimmer"]')));
      await p.waitForTimeout(800);
      const n0 = (await log()).length;
      const b = await (await p.$('#lvl')).boundingBox();
      const x = b.x + b.width / 2, y = b.y + b.height * 0.2;
      await p.mouse.move(x, y); await p.mouse.down();
      // вниз - темнее: по дороге уходят убывающие значения
      for (let k = 1; k <= 12; k++) { await p.mouse.move(x, y + k * 14); await p.waitForTimeout(120); }
      const during = (await log()).slice(n0).filter(s => /Channel 1\/on$/.test(s[0])).length;
      await p.mouse.up(); await p.waitForTimeout(800);
      const all = (await log()).slice(n0).filter(s => /Channel 1\/on$/.test(s[0])).map(s => +s[1]);
      ok('ручки шлют сразу', during >= 2 && all[0] > all[all.length - 1]
         && all[all.length - 1] === Math.min.apply(null, all), JSON.stringify({during, all}));
      await p.context().close();
    }

    // 10. пока листают, обновление ждёт и догоняет после (1.48)
    {
      const p = await page('gal.html');
      const st = await p.evaluate(() => new Promise(done => {
        const svg = shownSvg.replace(/(class="clock"[^>]*>)[^<]*/, '$1 99:99');
        lastScroll = Date.now();
        applySvg(svg, ++reqSeq);
        const during = shownSvg === svg;
        setTimeout(() => done({during, after: shownSvg === svg,
          clock: (document.querySelector('#host .clock') || {}).textContent}), 900);
      }));
      ok('обновление после прокрутки', !st.during && st.after && /99:99/.test(st.clock), JSON.stringify(st));
      await p.context().close();
    }

    // 8. замер ?perf=1
    {
      const p = await page('gal.html?perf=1');
      await p.mouse.wheel(0, 400);
      await p.waitForTimeout(800);
      const txt = await p.evaluate(() => (document.getElementById('perf') || {}).textContent || '');
      ok('замер ?perf=1', /обновление/.test(txt) && /прокрутка/.test(txt));
      await p.context().close();
    }

    // 9. бездействие (1.57): окно закрывается само, заставка с обоями;
    // касание заставки только снимает её - плитка под ней не нажимается
    {
      const p = await page('gal.html', () => {
        try { localStorage.setItem('wb-panel-padclose', '2'); localStorage.setItem('wb-panel-saver', '0'); } catch(e) {}
      });
      const sw = await p.evaluate(() => {
        const n = document.querySelector('#host [data-kind="switch"]'), r = n.getBoundingClientRect();
        return [r.x + r.width / 2, r.y + r.height / 2, n.getAttribute('data-state')];
      });
      await tap(p, '#host [data-kind="thermostat"]');
      await p.waitForTimeout(600);
      const opened = await p.evaluate(() => ov.classList.contains('open'));
      await p.waitForTimeout(3200);
      const closed = await p.evaluate(() => !ov.classList.contains('open'));
      await p.evaluate(() => saverShow());
      await p.waitForTimeout(500);
      await p.waitForTimeout(1200);
      const sv = await p.evaluate(() => {
        const s = document.getElementById('saver'), i = s.querySelector('.sv-panel');
        return {on: s.className, bg: getComputedStyle(s).backgroundImage,
                img: i ? i.naturalWidth : 0,
                inline: !!s.querySelector('.sv-inline svg'), hidden: !!i && i.style.display === 'none'};
      });
      // 1.58: картинки внутри панели заставки (кадр камеры) - data:-адресом,
      // ширина - как у панели (cols), выбор устройства не включает
      // заставку там, где её нет в конфиге
      const extra = await p.evaluate(async () => {
        const src = getComputedStyle(document.getElementById('saver')).backgroundImage.replace(/^url\("?|"?\)$/g, '');
        const svg = await saverInline('<svg><image href="' + src + '" x="0"/></svg>');
        const keep = CONTROLS.saver; CONTROLS.saver = 0; SAVER_MODE = '60';
        const off = saverSec(); CONTROLS.saver = keep; SAVER_MODE = '0';
        // Панель разметкой можно вставить и затем полностью убрать.
        const r = await fetch(encodeURIComponent(CONTROLS.saver_panel) + '.svg?inline=1');
        const shown = saverMarkup(await r.text()), n = document.querySelectorAll('#saver .sv-inline svg').length;
        saverMarkup(null);
        return {data: /href="data:image\/jpeg;base64,/.test(svg), cols: saverCols(), off: off,
                markup: shown && n === 1 && !document.querySelector('#saver .sv-inline')};
      });
      sv.extra = extra;
      await p.mouse.click(sw[0], sw[1]);
      await p.waitForTimeout(900);
      const after = await p.evaluate(() => ({on: document.getElementById('saver').className,
        st: document.querySelector('#host [data-kind="switch"]').getAttribute('data-state')}));
      // 1.97.6: основной показ — inline SVG, поэтому живая кромка и таймер
      // доступны в DOM; прежний <img> скрыт и остаётся только запасным путём.
      ok('бездействие: окно и заставка', opened && closed && /shown/.test(sv.on) && /wall\/[0-9a-f]{12}-s\.jpg/.test(sv.bg)
         && sv.inline && sv.hidden && !/on/.test(after.on) && after.st === sw[2]
         && extra.data && +extra.cols > 0 && extra.off === 0 && extra.markup,
         JSON.stringify({opened, closed, sv, after, before: sw[2]}));
      await p.context().close();
    }
    await editorFlow(br);
  } catch (e) {
    failed++;
    console.log('FAIL исключение: ' + (e && e.stack || e));
  }
  await br.close();
  srv.kill();
  console.log(failed ? 'не прошло: ' + failed : 'браузерные проверки пройдены');
  process.exit(failed ? 1 : 0);
})();
