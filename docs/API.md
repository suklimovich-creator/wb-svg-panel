# HTTP API

Адреса демона (на WB — с префиксом `/panel/`) и текущее состояние V2,
JSON-рендера, выбора языка и MCP.

## Адреса

| Адрес | Что отдаёт |
|---|---|
| `/panel/` | список панелей с живыми превью |
| `/panel/<имя>.svg` | панель картинкой |
| `/panel/<имя>.html` | обёртка с автообновлением и нажатиями — для планшета |
| `/panel/channels` | все каналы контроллера, чтобы искать имена для конфига |
| `/panel/docs` | подробный справочник по типам плиток |
| `/panel/healthz` | состояние демона |
| `/panel/stats` | счётчики нагрузки (смотреть через `tools/watch-load.py`) |
| `/panel/diagnostics` | отчёты о замерах (журнал `data/diagnostics.json`, последние 20) |
| `/panel/check` | проверка конфига |
| `/panel/themes` | темы |
| `/panel/integrations/mcp` | диагностика MCP |
| `/panel/api/v2/panels/<имя>` | снимок панели V2 в JSON 2.1 |
| `/panel/voice/<имя>` | проекция панели для голоса (режим `preview`) |
| `/panel/cam/<имя>.jpg` | статичный снимок камеры |
| `/panel/api/screen/<имя>` | раскладка для esp32-panel: `cols`, обычные `w`/`h` и секции-заставки `screensaver: 30s` (с 1.76); пульт света, набор сцен и типы `tv`, `leak`, `weather`, `today` (с 1.77, esp32-panel 0.10+), `clock` (с 1.77.3; отрисовка и режимы `view` — esp32-panel 0.11.8+); `swipe: true` у панели разрешает листание вкладок (с 1.77.2, esp32-panel 0.11.7+); декларативные чипы `status` для корня, страниц и заставки (с 1.87.2, esp32-panel 0.12.9+) |
| `/panel/api/screen/<имя>/theme` | палитра темы экрана по ролям: `mode`, `revision` (ETag, 304), `palette` (с 1.78, esp32-panel 0.12+; [SCREEN_THEME.md](SCREEN_THEME.md)) |
| `/panel/api/screen/<имя>/chart/<n>` | история графика для esp32-panel 0.7+ |
| `/panel/api/screen/<имя>/screensaver/chart/<n>` | история графика заставки (с 1.76) |
| `/panel/api/screen/<имя>/today/<n>` | дела и события плитки `today`/`agenda` (с 1.77) |
| `/panel/api/screen/<имя>/screensaver/today/<n>` | то же для заставки (с 1.77) |
| `/panel/cam/<имя>.mjpeg?width=480&fps=5` | уменьшенный MJPEG для экрана ESP32-S3 (с 1.75) |
| `/panel/fw/firmware.json` | `latest` и список опубликованных прошивок esp32-panel (с 1.77.5) |
| `/panel/fw/esp32-panel-X.Y.Z.bin` | неизменяемый файл прошивки конкретной версии (с 1.77.5) |
| `/panel/api/activity` | активности: уведомления и таймеры в общем порядке, `max`, `count`, `rev`; `?since=<rev>&wait=20` — долгий опрос; POST — новое уведомление (с 1.96, esp32-panel 0.13+) |
| `/panel/api/activity/<id>` | POST `{"op": "dismiss"}`, `{"op": "snooze", "min": 5}`, `{"op": "action", "n": 0}` (с 1.96) |
| `/panel/api/timer`, `/panel/api/timer/<id>` | POST `{"name", "duration"}` — новый таймер; `{"op": "pause" \| "resume" \| "add" \| "stop", "sec"}` (с 1.96) |

Страница `.html` — это PWA: на телефоне её можно добавить на домашний экран,
и она откроется без адресной строки, как приложение.

## V2, JSON, язык и MCP

Панель существует в двух отображениях: классический серверный SVG (V1) и
браузерный JSON-рендер (V2). V2 включён по умолчанию; снимок панели —
`GET /panel/api/v2/panels/<имя>` в формате JSON 2.1 (`schema: "wb.panel"`,
`renderer: "svg"`, `version: 2`).

С 1.122.0 простые плитки (`switch`, `value`, `header`, `leak`, `link`, `scene`)
браузер строит из JSON: страница V2 добавляет к SVG-запросу `json=1`, и сервер
кладёт данные в атрибут `data-v2json`. Серверный SVG остаётся внутри как
запасной вариант — без данных, без адаптера или при ошибке плитка выглядит как
прежде. Диммер, лента, климат, шторы и их пульты также используют JSON. Для команд служит POST `/api/v2/panels/<name>/action`. Подробности —
в [PANEL_CONTRACT.md](PANEL_CONTRACT.md).

Язык — русский и английский. Приоритет: параметр `lang` в адресе, выбор в
меню, `lang` из конфигурации панели, язык браузера, русский. Переключение
живое, без перезагрузки.

Отчёты о работе — страница `/panel/diagnostics` (ссылка «Отчёты» на главной;
журнал `data/diagnostics.json`, последние 20 записей), счётчики нагрузки —
`/panel/stats`, состояние демона — `/panel/healthz`.

MCP выключен по умолчанию. Включение и выключение — `sh update.sh --enable-mcp`
/ `--disable-mcp` (проверка — `--check-mcp`), либо `python3 tools/manage_mcp.py
enable|disable|check`. Сервер работает локально на `127.0.0.1:8099` со своим
токеном, через встроенный модуль `vendor/py_http_mcp_server` (MIT); SDK-клиент
на контроллер не ставится. См. [mcp/CONCEPT.md](mcp/CONCEPT.md).

Голосовое управление не готово: есть только проекция панели для просмотра
(`/panel/voice/<имя>`, режим `preview`) — пути исполнения команд нет.
