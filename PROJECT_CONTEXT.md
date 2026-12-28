# PROJECT_CONTEXT.md — контекст проекта wb-svg-panel

Краткий контекст для агента. Подробности — в README.md и docs/*.md; здесь
только выводы и ссылки, без дублирования.

## Назначение
SVG-панели умного дома для контроллеров Wiren Board. Один Python-процесс
(пакет `wbpanel/`) подписывается на MQTT, держит состояние в памяти, тянет
историю для графиков и отдаёт панели по HTTP (SVG и HTML-обёртки). Это
«интерфейс для домашних»: комнаты, плитки, графики, погода — живёт рядом со
штатной вебмордой на `/panel/`, не заменяет её.

## Платформа и стек
- Контроллер Wiren Board (WB7, Debian 11, Python 3.9+), ~40 МБ на /mnt/data.
- Python; шаблоны Jinja2 (.j2); данные — MQTT; история — wb-mqtt-db (SQLite).
- Веб-фреймворк Flask (подтверждено: web.py импортирует flask).
- Манифеста зависимостей (requirements.txt/pyproject.toml/setup.py) в корне нет —
  пакеты ставит install.sh.

## Каталоги и роли
- wbpanel/ — вся логика сервера: const, config, state (MQTT), history, geometry,
  tiles* (данные плиток), assemble, render, web (маршруты); editor_* — редактор.
- Ключевые файлы: tiles_devicewide.py (forecast/chart/clock/ac), tiles_basic.py
  (switch/light/термостат), web_screen.py (раскладка /panel/api/screen/<имя>),
  web_tiles.py (плитка крупно /tile/<n>/<i>.svg), assemble.py (сборка SVG);
  templates/tiles/forecast.j2 (прогноз), static/js/pads-light.js (полноэкранный expand).
- templates/ — SVG/Jinja2-шаблоны (panel.svg.j2, editor.html, library.html,
  themes.html, wrapper.html).
- static/ — js/, editor.css, panel.css.
- docs/ — ARCHITECTURE.md, PANEL_EDITOR_ARCHITECTURE.md, INSTALL.md, DEVICES.md,
  SCREEN_THEME.md, ROADMAP.md, screenshot.png.
- tests/ — проверки *_check.py / *_check.js (общего test-runner'а не нашёл).
- tools/ — диагностика (diag.py, probe-*), конвертеры конфига, firmware_publish.py,
  esp32-chart-demo.py (стенд графика).
- themes/ — пример темы (_example.yaml); extras/ — weather.js; .github/workflows/ — CI.

## Точки входа
- panel.py — тонкая обёртка `from wbpanel.web import main`.
- wb-svg-panel.service — systemd-юнит.
- install.sh — установка зависимостей, юнита, конфигов nginx (идемпотентен).

## Ссылки
- README.md — короткая точка входа (назначение, установка, быстрый старт, карта ссылок).
- docs/ARCHITECTURE.md — устройство панели (раскладка, контракт плитки, зоны, типы).
- docs/PANEL_EDITOR_ARCHITECTURE.md — архитектура структурного редактора
  (контракты 1.80/1.81, миграция, черновики/история, MQTT discovery).
- docs/INSTALL.md — установка; docs/DEVICES.md — типы устройств;
  docs/SCREEN_THEME.md — тема экрана esp32-panel; docs/ROADMAP.md — план
  (не считать доказательством реализации).
- docs/CONFIG.md — конфигурация (панели, плитки, шторы, активности, доступ);
  docs/API.md — адреса и V2/JSON/язык/MCP; docs/EDITOR.md — редактор, библиотека,
  размещения, откат; docs/MIGRATIONS.md — переход со старых конфигов;
  docs/TROUBLESHOOTING.md — диагностика; docs/FIRMWARE.md — прошивки esp32-panel;
  docs/DEVELOPMENT.md — разработка и стенд графика.
- AGENTS.md / AGENTS.local.md отсутствуют.

- docs/mcp/ — MCP: CONCEPT.md (концепт), CONTRACT.md (действия v1 и панель V2),
  WB7.md (проверка на контроллере). MCP реализовано (1.101–1.103): Streamable HTTP
  через встроенный `vendor/py_http_mcp_server` (MIT) на 127.0.0.1:8099, по умолчанию
  выключено; включение/выключение — `sh update.sh --enable-mcp` / `--disable-mcp` /
  `--check-mcp` (или `tools/manage_mcp.py`). SDK-клиент (`requirements-mcp.txt`) —
  только для CI, на контроллере не ставится.
- YAML 4 · Правила комнат в docs/DEVICE_MIGRATION.md и wbpanel/rooms.py. Ссылки и чипы в wbpanel/references.py, проверка tests/references_check.py. Схемы 2, 3 и старые конфиги читаются без миграции.
- V2: снимок панели в JSON 2.1 (`panel_contract.py`: VERSION="2.1",
  schema="wb.panel", renderer="svg"); V1 и V2 сосуществуют (`v2_enabled` по умолчанию
  true). В 1.125.0 страница V2 и её превью в редакторе используют общие
  адаптеры 23 типов. WB готовит геометрию, оболочку SVG и модели плиток.
  `panel_frames.py` передаёт снимок или изменения по позициям. Локальный
  кэш вкладок живёт в памяти страницы. Откат передачи через `frames=0`.
- Голос и текст — разбор в браузере, план и отправка через wbpanel/voice_control.py.
  В preview нет отправки, panel использует права панели и список устройств,
  control требует отдельной авторизации. См. docs/EXTENSIONS.md.
- docs/ELEMENTS_INVENTORY.md — инвентаризация 23 типов REGISTRY и карта
  YAML → resolved element → SVG/MQTT/ESP JSON (этап EL-1). Сверка полноты:
  tools/element_inventory.py --check-doc; поведенческие контракты:
  tests/element_contract_check.py (оба в CI).

## Версия и релиз
Текущая: 2.12.0. Источник — `__version__` в wbpanel/__init__.py,
сверяется с первой записью CHANGELOG.md. Релиз: поднять `__version__`, дописать
CHANGELOG.md, commit+push в main; тег v<версия> ставит CI (.github/workflows/tag.yml)
после пуша (если тега ещё нет), update.sh на контроллере обновляется по тегам.
Сборки нет (Python-пакет); публикация — tools/make-upload.sh. Перед коммитом —
sh check-secrets.sh.

## Команды (документированы; в контейнере НЕ выполнялись)
Установка: git clone <repo> && cp config.example.yaml config.yaml && sh install.sh
Обновление: git pull && systemctl restart wb-svg-panel  # рестарт только после правок panel.py
Стенд графика esp32-panel без контроллера (README «Разработка»):
  python3 tools/esp32-chart-demo.py --out /tmp/esp32-chart
  python3 tools/esp32-chart-demo.py --serve --port 8080
  python3 tests/screen_chart_check.py
  python3 tests/screen_saver_check.py
  python3 tests/firmware_check.py
Перед коммитом: sh check-secrets.sh.

## Среда (контейнер)
Hermes — в Linux-контейнере Docker Desktop на Windows. C:\dev\wb-svg-panel
подключён как /projects/wb-svg-panel; изменения файлов сразу видны в Windows.
Программы и службы Windows-хоста из контейнера недоступны. Наличие зависимостей
(Python-пакеты, MQTT-брокер) в контейнере не проверено.

## Неизвестное
- Полный список зависимостей (ставит install.sh; явного манифеста нет).
- Общий способ прогона всех тестов (runner не найден; только отдельные *_check.*).
- config.example.yaml прочитан по структуре (первые 60 строк); секреты — в secrets.yaml.
- Полный текст ARCHITECTURE.md, PANEL_EDITOR_ARCHITECTURE.md и части README
  («Конфиг», «Шторы», «Управление и доступ», миграции 1.86+) не читались.
- docs.html не читался — есть Markdown-аналоги.

## Правила дальнейшей работы
- Перед задачей читать этот контекст и применимые инструкции проекта.
- Искать точечно по именам и содержимому; не перечитывать весь проект.
- После задачи добавлять только проверенные устойчивые факты; устаревшее
  исправлять; не вести бесконечный журнал работ.
- Не сохранять секреты, полные логи и большие фрагменты кода.
- Разрешено самостоятельно создавать локальные git-коммиты после завершения
  задачи: до изменений проверять ветку и status, коммитить только свои
  изменения (не чужие и не ранее существовавшие, в т.ч. из staging), не
  добавлять ключи, пароли, секреты, логи и артефакты сборки; в ответе сообщать
  hash и выполненные проверки. Push, теги и релиз — только по явной команде;
  историю не переписывать.
- Не отменять существующие пользовательские изменения.
- Не переносить правила проекта esp32-panel на этот проект автоматически.
