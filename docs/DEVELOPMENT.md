# Разработка

Ноутбук — единственное место, где меняется код; контроллеры только тянут.
Файл `config.yaml` в `.gitignore`: у каждого дома он свой, `git pull` его не
трогает.

## Где что лежит

Внешность лежит в `templates/`: каркас страницы — `panel.svg.j2` (разметка,
секции, заголовки), вид каждой плитки — подшаблоны `templates/tiles/*.j2`
(`_base.j2`, `basic.j2`, `devices.j2`, `chart.j2`, `forecast.j2`, `ac.j2`).
Клиентская логика — в `static/js/` (`core.js`, `renderer.js`, `update.js`,
`press.js`, `gestures.js`, `live-tiles.js`, `json-tiles.js`, `lang.js` и др.).
Python считает числа и геометрию, в шаблоны не лезет. Хотите другой вид плитки —
правите шаблон и жмёте F5, рестарт не нужен.

Устройство панели в целом — [ARCHITECTURE.md](ARCHITECTURE.md).

## Проверки

Перед коммитом полезно прогнать `sh check-secrets.sh` — он ищет попавшие в
файлы имена контроллеров, облачные адреса, идентификаторы Sprut.hub и пароли.

CI проверяет совместимость с Python 3.9 (в прошивках на Debian 11 он ещё 3.9,
и синтаксис новее туда не поедет), синтаксис YAML и шелл-скрипты.

## Стенд графика для esp32-panel

Без контроллера, MQTT и SQLite:

```sh
python3 tools/esp32-chart-demo.py --out /tmp/esp32-chart
python3 tools/esp32-chart-demo.py --serve --port 8080  # настоящий HTTP API
python3 tests/screen_chart_check.py                    # проверка графиков
python3 tests/screen_saver_check.py                    # проверка заставки
python3 tests/firmware_check.py                        # публикация и раздача OTA
```

Первый вариант пишет `layout.json`, `history.json` и `values.txt`; скрипт печатает
команды симулятора для снимков плитки и полноэкранного графика. В демо — три
кривые по 90 точек. История отдаётся отдельно от раскладки, поэтому новые точки
не вызывают перезапуск ESP32.

## Новые типы плиток

Issues и pull requests приветствуются. Особенно интересны новые типы плиток —
тип регистрируется декоратором `@tile` в `wbpanel/tiles*.py`, шаблон кладётся в
`templates/tiles/`, а данные готовит пакет `wbpanel/` (`panel.py` — лишь тонкая
обёртка над `wbpanel.web.main`).
