# Инвентаризация элементов панели (EL-1)

Статус: EL-1 выполнен на базе main 2bcc9c3 (1.97.8); EL-2 выполнен для
`switch` в 1.99.0 (раздел 5). Это фиксация существующего поведения и
пилотного выделения метаданных одного типа, а не проект нового слоя.
Источник истины — код; документ сверяется с ним инструментом
`tools/element_inventory.py` и проверкой `tests/element_contract_check.py`
(обе запускаются в CI).

```
python3 tools/element_inventory.py          # сводка по живому REGISTRY
python3 tools/element_inventory.py --check-doc docs/ELEMENTS_INVENTORY.md
python3 tests/element_contract_check.py     # сквозные контракты
```

## 1. Числа и категории

**Runtime-типы: 23** — всё, что зарегистрировано в `REGISTRY`
(`wbpanel/registry.py`) декоратором `@tile` в восьми модулях `tiles_*.py`
(импортируются внизу `wbpanel/tiles.py`). Ролей в каталоге
(`wbpanel/roles.py`) — 17: value, current, target, state, mode, fan,
fan_state, stop, switch, bright, temp, progress, goal, alarm, reset, left,
right.

**Типы редактора: те же 23.** Редактор отдаёт странице
`element_types: sorted(REGISTRY)` (`wbpanel/editor_service.py`), то есть
библиотека не ограничена подмножеством. Формы свойств строятся из ролей и
классовых метаданных (`editor_bindings`, `editor_properties`) плюс
по-типовая таблица `FIELDS` в `wbpanel/editor_tile_fields.py` (21 запись;
`value` покрыт классовым `editor_properties`, `switch` — пакетом
`elements/switch/`, см. раздел 5). Историческое «22 типа
библиотеки» в ROADMAP относится к версии 1.89.0; сейчас редактор знает все
23, что фиксирует `tests/element_contract_check.py` (у каждого типа есть
форма свойств с общими полями; `header` единственный без переключателя
«Показывать на ESP32»).

**ESP JSON (`/api/screen/<имя>`): 23 типа четырёх видов** — перебор веток
`web_screen.screen_tile` (`wbpanel/web_screen.py`):

| Представление | Типы |
|---|---|
| своё (`switch`, `scene`, `scenes`, `dimmer`, `sensor`, `camera`, `chart`, `weather`, `clock`, `tv`, `leak`, `today`) | `switch`, `scene`, `scenes`, `dimmer`, `light` (→`dimmer` + `light: true`), `value` (→`sensor`), `camera`, `chart`, `forecast` (→`weather`), `clock`, `tv`, `leak`, `today`, `agenda` (→`today`) |
| `info` + пульт (`pad`) | `thermostat`, `fancoil`, `ac`, `curtain`, `roller` |
| заглушка `info` с note «на панели» | `link`, `list`, `valve` |
| не уходит на экран (`None`) | `header` |

**По природе данных:**

- *Устройства через MQTT:* `switch`, `value`, `scene`, `scenes`, `light`,
  `dimmer`, `curtain`, `roller`, `thermostat`, `fancoil`, `ac`, `tv`,
  `leak`, `valve`, `chart` (плюс история), `forecast`, `clock` (устройство
  погоды; время — локальные часы экрана/страницы).
- *Внутренние сервисы вместо MQTT:* `list` (файл `data/lists.json`,
  `wbpanel/lists.py`), `agenda` (iCal, `wbpanel/calendars.py`), `today`
  (списки + календари), `camera` (HTTP к камере, `wbpanel/cameras.py`).
- *Представления, а не устройства:* `header` (заголовок с чипами
  состояния), `link` (переход на панель).

**Наследование:** единственный случай — `clock` (`Clock`) наследует
`forecast` (`Forecast`): `zones()` и `channels()` унаследованы, `prepare()`
переопределён с вызовом `super()`. Все прочие типы наследуют только
`Tile`. Унаследованное помечается инвентаризатором как
`inherited:<Класс>`.

## 2. Сводная таблица типов

Колонки: роли (имена полей конфига выводятся через `fields`/`commands`
класса, см. блоки ниже), зоны нажатий, пульт (pad), ESP JSON, чтение MQTT
(`reads`), молчание-норма (`quiet`), шаблон. Детали и вычисляемые места —
в разделе 4 и в выводе инструмента.

| Тип | Класс (файл) | Роли | Зоны | Пульт | ESP | reads/quiet | SVG-макрос |
|---|---|---|---|---|---|---|---|
| `switch` | Switch (tiles_basic) | value | toggle/all | — | `switch` | +/− | basic.tile_switch |
| `value` | Value (tiles_basic) | value | — | — | `sensor` | +/− | basic.tile_value (умолчание) |
| `scene` | Scene (tiles_basic) | value | toggle/all | — | `scene` | +/− | basic.tile_scene |
| `scenes` | Scenes (tiles_basic) | — | — (клавиши — данные) | — | `scenes` | +/− | basic.tile_scenes |
| `header` | Header (tiles_basic) | — | — | — | нет (None) | −/− | basic.tile_header |
| `camera` | Camera (tiles_basic) | — | open/all→pad | cam | `camera` | −/− | basic.tile_camera |
| `link` | Link (tiles_basic) | — | — (href через pad) | href | заглушка | −/− | basic.tile_link |
| `light` | Light (tiles_devices) | switch, bright, temp | toggle/all, pad/long, bright/pad, temp/pad | xy | `dimmer`+light | +/− | devices.tile_light |
| `dimmer` | Dimmer (tiles_devices) | switch, bright | toggle/all, pad/long, bright/pad | level | `dimmer` | +/− | devices.tile_dimmer |
| `curtain` | Curtain (tiles_devices) | target, left, right, state, stop | open/all, pad/long, stop/button | curtain | `info`+pad | +/− | devices.tile_curtain |
| `roller` | Roller (tiles_devices) | target, goal, state, stop | open/all, pad/long, stop/button | roller | `info`+pad | +/− | devices.tile_roller |
| `thermostat` | Thermostat (tiles_devices) | current, target, state, mode | down/left, up/right, pad/center, mode/button | thermostat | `info`+pad | +/− | devices.tile_thermostat |
| `fancoil` | Fancoil (tiles_fancoil) | switch, mode, fan, fan_state, target, current, state | expand/all, pad/long, toggle/all | ac (свои наборы) | `info`+pad | +/− | devices.tile_fancoil |
| `chart` | Chart (tiles_devicewide) | — | expand/all | — | `chart` | +/− | chart.tile_chart |
| `forecast` | Forecast (tiles_devicewide) | — | expand/all | — | `weather` | +/− | forecast.tile_forecast |
| `clock` | Clock (tiles_devicewide) | — | expand/all (насл.) | — | `clock` | +/− | forecast.tile_clock |
| `ac` | Ac (tiles_devicewide) | — | toggle/all (по topic), pad/long | ac | `info`+pad | +/− | ac.tile_ac |
| `tv` | Tv (tiles_devicewide) | — | open/all→pad | tv | `tv` | +/− | basic.tile_tv / tile_switch |
| `list` | TodoList (tiles_lists) | — | open/all→pad | list | заглушка | −/− | basic.tile_list |
| `agenda` | Agenda (tiles_calendar) | — | open/all→pad | agenda | `today` | −/− | basic.tile_agenda |
| `today` | Today (tiles_today) | — | open/all→pad | today | `today` | −/− | basic.tile_today |
| `leak` | Leak (tiles_water) | alarm, reset | open/all→pad | leak | `leak` | +/quiet | basic.tile_leak |
| `valve` | Valve (tiles_water) | value, alarm | open/all→pad | valve | заглушка | +/quiet | basic.tile_valve |

Псевдо-тип `unknown` (неопознанная служба Sprut.hub) в REGISTRY не
зарегистрирован: `registry.build` собирает для него честную плитку
`value` с текстом проблемы, а `/check` перечисляет характеристики.

## 3. Сквозной путь элемента

```
config.yaml (+ !include, !secret, ${имя} из secrets.yaml)   wbpanel/yamlx.py
  → Config.reload → editor_model.resolve (schema 2/3:       wbpanel/config.py,
    elements: библиотека → экземпляры {id, element,           wbpanel/editor_model.py
    локальные w/h/title} разворачиваются в обычные плитки)
  → resolve_sections: from:, сборные панели, auto_header    wbpanel/assemble.py
  → resolve_type: явный type: либо guess_type по службе     wbpanel/registry.py
    Sprut.hub (AUTO_TYPES); неопознанное → unknown
  → cls.expand(conf) (valve подставляет каналы из water:)   класс типа
  → bind(): источник wb/raw/spruthub раскладывает роли      wbpanel/sources.py
    в Bound(key, command, meta); readonly в /meta у WB
    запрещает команду, у raw команда только явная
  → check() → prepare(ctx) → zones(ctx, data) → pad()       класс типа
  → assemble.build_tile: геометрия, тема, offline/stale     wbpanel/assemble.py
  → commands.build: зоны → data-*; белый список             wbpanel/commands.py
    /api/publish = ⋃ writable_of(плитка) (тот же bind)      wbpanel/web_api.py
  → panel.svg.j2: диспетчер t.kind → макрос плитки          templates/panel.svg.j2
  → редактор: properties() из ролей + FIELDS +              wbpanel/editor_bindings.py,
    editor_properties/editor_bindings класса                wbpanel/editor_tile_fields.py
  → web_screen.screen_tile: kind → ESP JSON                 wbpanel/web_screen.py
```

Где что живёт:

- **Единый источник истины** — классы типов на контракте `Tile` (роли,
  `prepare`/`zones`/`pad`, `fields`/`commands`, `channels()`/`writes()`,
  `expand()`) плюс каталог ролей и источники. Подписка MQTT
  (`channels_of`), белый список записи (`writable_of`) и проверка конфига
  (`check`) выводятся из ролей, а не дублируются.
- **Тонкие адаптеры:** `tiles.from_registry` (результат build → словарь
  шаблона), `commands.cmd_attrs` (команда → data-атрибуты),
  `web_screen.topic_of/_bound` (Bound → MQTT-топики экрана).
- **Дублирование знаний (наблюдения для EL-2):**
  1. `editor_tile_fields.FIELDS` — второй перечень полей типов после
     классовых `fields`/`commands`/`editor_properties`.
  2. `web_screen.screen_tile` — ручной перебор по именам типов (16 веток);
     топики он берёт из того же `bind()`, но состав полей JSON — отдельное
     знание о типе.
  3. `panel.svg.j2` — третий перебор имён типов (макросы); `value` там
     неявен (ветка `else`).
  4. `static/js/live-tiles.js` (`LIVE_TILE.*`) и `pads-*.js` — JS-копии
     геометрии и поведения пультов; зоны приезжают в `data-*`, но модель
     жестов живёт в JS.
- **Геометрия — не независимое ядро:** `prepare` читает `inner_w`,
  `inner_h`, `chart_h`, `fs`, которые подставляет `assemble.build_tile`;
  `registry.build` без них падает (`chart`: KeyError `inner_w`). Значит,
  будущий семантический слой нельзя строить как «вызвать prepare без
  геометрии» — нужна явная декларация зависимостей.
- **Безопасные точки разделения для EL-2:** граница `registry.build`
  (conf → data/zones/pad/bound/writable) и граница `commands.build`
  (zones → data-*) уже узкие и общие для всех типов; метаданные типа
  (роли, поля, команды, редакторские) можно собрать рядом с классом, не
  трогая вызывающих.

## 4. Поведение и особые случаи по группам

### Простые (tiles_basic.py)

- `switch` — роль `value` (writable, required). Поля: `channel`,
  `command_topic` (явный адрес сильнее выведенного), `invert` (переворачивает
  и состояние, и команду; инвертируется только известное значение),
  `command_on`/`command_off` (умолчания «1»/«0»), `on_text`/`off_text`,
  `badge`, `icon`, `look: classic`. Зона `toggle/all`. ESP: `switch` с
  `invert`; без привязки плитка пропускается (None).
- `value` — датчик. `unit`, `digits`; единицы и шаг берутся из /meta.
  Зон нет: writable-роль добавляет топик в белый список, но действие из
  этого не следует (зафиксировано проверкой; известная проблема MCP-4).
  ESP: `sensor` с `unit`, `digits`, `icon`.
- `scene` — как switch, но «не горит» и всегда пишет одно значение: форма
  (`true`/`1`) определяется по текущему значению канала, `command_on`
  перебивает. ESP: `scene` с `payload`; без команды пропускается.
- `scenes` — набор клавиш из `items:` (channel, title, icon, level,
  command_on). Каналы и записи — через `channels()`/`writes()` (ролей
  нет). ESP: одна плитка `scenes` (прошивки до 0.10 не показывают).
- `header` — `reads = False`: чипы из блока `status:`, каналы — через
  `channels()` (status_channels). На экран не уходит.
- `link` — `reads = False`; переход на панель (`panel`) или URL (`url`),
  `?from=` добавляется для кнопки «назад». Команда несёт только `href`,
  поэтому работает и на неинтерактивных панелях. ESP: заглушка.
- `camera` — `reads = False`; данные из `cameras:` (не MQTT). Без камеры —
  статус «нет камеры»/«не задано поле camera» прямо на плитке. Нажатие —
  пульт (поток/частые снимки). ESP: только относительные
  `snapshot`/`stream`; host/user/password наружу не уходят (проверяется).

### Устройства с управлением (tiles_devices.py, tiles_fancoil.py)

- `light` — роли switch/bright/temp с полями `channel_switch`,
  `channel_brightness`, `channel_temp` и командами `command_topic`,
  `command_topic_brightness`, `command_topic_temp`. `temp_unit:
  percent|kelvin`, `temp_min`/`temp_max`, `cold_color`/`warm_color`.
  Пульт `xy` (яркость × теплота). ESP: `dimmer` + `light: true` +
  temp-блок; `pad kind=light` (пределы, единицы, цвета краёв).
- `dimmer` — switch/bright; у диммера выключатель зовётся `channel`
  (fields/commands), яркость помнится у выключенного. Пульт `level`.
  ESP: `dimmer`, `pad kind=light` без temp.
- `curtain` — target/left/right/state/stop; `inverted`, `command_open`/
  `command_close` (100/0), `command_stop` («2»); небо за окном по
  `location`/`facing`/`weather`. Две створки независимы при left/right.
  ESP: `info`+pad (`_cover_pad`).
- `roller` — target/goal/state/stop; `goal` показывается только на ходу.
  ESP: `info`+pad.
- `thermostat` — current/target/state/mode; пределы `target_min`/
  `target_max` (иначе из /meta), визуальная шкала `scale_min`/`scale_max`,
  шаг из конфига → /meta → 0.5; разрядность из шага, `digits` сильнее.
  Зоны: down/left, up/right (значения считает сервер), pad/center,
  mode/button (`command_mode_on`/`command_mode_off`). ESP: `info`+pad
  (`_climate_pad`, power = mode).
- `fancoil` — switch/mode/fan/fan_state/target/current/state; таблицы
  `modes`/`fans`/`fan_states`; `view`, `spin`. ESP: `info`+pad со своими
  наборами кнопок.
- `ac`, `tv` — устройство целиком одним `device:`; каналы через
  `channels()` (AC_CONTROLS / power, state, online, current_app), записи
  через `writes()` (Ac.WRITES 9 контролов; tv — power/key/app/кнопки
  пульта/приложения). Зоны с `topic=`: роли у «части прибора» нет.
  ESP: ac → `info`+pad; tv → `tv` с пультом kind=tv.

### Данные и внутренние сервисы (tiles_devicewide.py, lists/calendar/today)

- `chart` — `series:` (channel, unit, digits, color, min/max, thresholds),
  `range`, `points`; единственный тип, которому нужна история
  (`ctx.series`). Зона `expand/all` (полный экран без записи).
  ESP: `chart`, точки — отдельно через `/api/screen/<имя>/chart/<n>`.
- `forecast` — одно устройство погоды (`device`, умолчание `weather`;
  `hours`, `period`); каналы через `forecast_channels`. ESP: `weather`
  (топики рядов, не значения).
- `clock` — наследует `forecast`; `view: clock|clock_weather|weather`,
  служебный `view=pad` отделён; `timer_picker` (1.96). Время — локальные
  часы, в JSON не входит.
- `list`, `agenda`, `today` — `reads = False`; источники — `lists.py`,
  `calendars.py`; `check()` сообщает про отсутствующие списки/календари.
  Пульты `list`/`agenda`/`today`. ESP: agenda и today — типом `today`,
  данные отдельно (`/today/<n>`); `list` — заглушка «на панели».

### Вода (tiles_water.py)

- `leak` — роли alarm/reset, `quiet = True`; датчики из раздела `water:`
  (`sensors:` по именам или старая запись каналами); `channels()` —
  датчики и краны (строка «Сухо · вода открыта»), `writes()` — сбросы
  модулей. `check()` требует датчики или alarm. ESP: `leak` со списком
  датчиков и адресами сброса.
- `valve` — роли value/alarm, `quiet = True`; `expand()` подставляет
  канал из `water.valves` по имени (`valve: cold`), поля плитки сильнее;
  `invert` для модулей с обратной логикой. Короткое нажатие — окно с
  одной кнопкой, записи по зонам нет (топик уезжает через pad).
  ESP: заглушка «на панели».

### Состояния и метки

- **unknown:** «нет данных» ≠ «выключено»: `switch` при пустом raw не
  инвертируется и не горит; плитка помечается `offline` (серый), команда
  остаётся доступной. Зафиксировано проверкой.
- **offline/stale:** `offline` = нет ни одного известного снимка или есть
  error (только для `reads`-типов); `stale` = все известные снимки старше
  `stale_after`, но не для `quiet`-типов (leak/valve).
- **readonly (WB /meta):** команда не выводится, зоны молчат, белый список
  пуст — зафиксировано проверкой.
- **raw MQTT:** команда только явная (`command_topic*`); без неё записи
  нет нигде — зафиксировано проверкой.
- **Sprut.hub:** роли раскладываются по типам характеристик
  (`SprutSource.BY_TYPE`), команда — `<топик>/set` при `write: true`;
  явные поля конфига сильнее авторазбора. `resolve_type` без `type:` —
  по `AUTO_TYPES` (порядок от определённого к менее).
- **Запись без чтения:** роль с явным `command_topic_…` и без канала даёт
  Bound с пустым key («стоп» шторы) — зафиксировано проверкой.

### Защита поведения

- Существующие: `tests/render_check.py` (SVG всех панелей showcase во
  всех темах + golden), `tests/screen_*_check.py` (ESP JSON: плитки,
  график, заставка, статусы, тема), `tests/editor_*_check.py` (библиотека,
  миграции, размещения, schema 2/3), `tests/routes_check.py`,
  `tests/browser_check.js`.
- Добавлено на EL-1: `tests/element_contract_check.py` — покрытие всех
  23 типов (зоны, белый список, пульт, ESP JSON), состояния
  (известное/unknown/offline/invert/readonly/raw/write-only), schema 2 и
  schema 3, метаданные редактора, SVG типов вне showcase, отсутствие
  секретов. Таблица CASES принудительно совпадает с REGISTRY.
- Пока не защищено (пробелы, осознанно не закрыты на EL-1): поведение
  пультов в браузере по `data-*` (покрыто частично browser_check.js),
  stale по замороженному времени (в тестах время остановлено), live-тiles
  и жесты (JS), `screen: false` на уровне типа, конфликт `col`/`row`.

## 5. Пилот EL-2: пакет `elements/switch/` (выполнен в 1.99.0)

Выбор между `value` и `switch` — оба минимальны; взят **`switch`**:

- `value` почти не трогает контракт: нет зон, нет команд, нет пульта —
  перенос докажет только сборку метаданных, а главный риск EL-2
  (равенство действий и белого списка) останется непроверенным.
- `switch` покрывает ключевой путь целиком: роль value → bind трёх
  источников → зона toggle → `commands.build` → data-атрибуты → белый
  список `/api/publish` → ESP `switch` (+`invert`) → формы редактора
  (FIELDS + классовые `editor_bindings`). При этом у него нет ни геометрии
  дуг/шкал, ни fullscreen-пульта, ни истории — поверхность мала.
- Риск регрессии низкий: один класс, один файл, без наследников.

### Что создано

```
elements/
├── __init__.py            # только пояснение: нет реестра и сканирования
└── switch/
    ├── __init__.py        # точка пакета: adapter + metadata
    ├── metadata.py        # KIND, ROLES, EDITOR_BINDINGS,
    │                      # EDITOR_PROPERTIES, SVG_TEMPLATE, ESP
    └── adapter.py         # esp_tile(): состав ESP JSON для ветки
                           # web_screen.screen_tile
```

В `metadata.py` — только специфические сведения типа: ссылка на общую роль
`value` (само определение роли остаётся в `wbpanel/roles.py`), подписи
bindings редактора, поля формы (`command_on`, `command_off`, `invert`,
`look`, `badge`, `on_text`, `off_text` — с прежними подписями и контролами,
в прежнем порядке), имя SVG-макроса `basic.tile_switch` и описание
ESP-представления. `prepare()` и `zones()` остаются в
`wbpanel/tiles_basic.py` — в пакете их нет, что фиксируется проверкой.

### Подключение (явное, без второго реестра)

- `wbpanel/tiles_basic.py`: класс `Switch` наполняется метаданными пакета
  (`editor_bindings = EDITOR_BINDINGS`, `editor_properties =
  EDITOR_PROPERTIES`, `roles = ROLES`) — `REGISTRY["switch"]` тот же
  объект, декоратор `@tile("switch")` прежний.
- Редактор: запись `FIELDS["switch"]` удалена, специфические поля формы
  поступают через классовый `editor_properties` в общей сборке
  `editor_bindings.properties()` — второго независимого описания нет.
- ESP: ветка `kind == "switch"` в `web_screen.screen_tile` остаётся на
  месте и делегирует состав JSON адаптеру `esp_tile(conf, state, cmd,
  title, w)`; топики state/cmd ядро по-прежнему выводит из роли `value`.

Равенство поведения доказано сравнением с baseline, снятым на main
(1.98.0) в том же окружении: SVG панели с вариантами `switch` (компактный,
широкий, `look: classic`, `badge`/`on_text`/`off_text`, `invert`, unknown,
readonly, raw) побайтово совпал; совпали `build`/`zones`/`data-*`, белый
список, форма редактора и ESP JSON. Постоянные проверки — блок
`check_switch_package` в `tests/element_contract_check.py`; инвентаризатор
показывает пакет и его ESP-описание.

Откат: удалить `elements/switch/` и вернуть прежние строки в
`wbpanel/tiles_basic.py` (классовые атрибуты), `wbpanel/web_screen.py`
(ветка switch), `wbpanel/editor_tile_fields.py` (запись FIELDS) — одним
revert коммита 1.99.0; поведение не меняется, миграций конфигов нет.

## 6. Известные проблемы (не исправляются на EL-1)

- **MCP-1…MCP-5** — по списку в ROADMAP: неизвестные состояния
  термостата/выключателя, проверка команд `/api/publish` без типа и
  диапазона, права raw-команд, writable-роль у `value` без действия,
  шкала яркости диммера (meta max / bright_max). Контрактная проверка
  фиксирует текущее поведение `value` как существующее, не объявляя его
  правильным.
- **`registry.build` зависит от геометрии** (`inner_w`/`chart_h`/`fs` от
  `assemble.build_tile`): без них `chart` падает с KeyError. Для EL-1 это
  задокументированное ограничение, а не дефект рендера (в проде поля
  всегда подставлены); учесть при выделении семантического ядра.
- **`/themes` 404** в общем browser_check.js — старая известная ошибка из
  техдолга, сюда не входит.
- **Золотые отпечатки в контейнере** расходятся с `tests/golden.json`
  (~500 отпечатков) и на pristine main — окружение (версии
  Jinja2/Pillow), а не регрессия этапа; см. вывод render_check --soft.
