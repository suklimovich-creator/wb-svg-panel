# wb-svg-panel

[Локальный HTTPS для микрофона и администрирования](docs/EXTENSIONS.md#локальный-https)

Веб-панель умного дома для [Wiren Board](https://wirenboard.com). Откройте её на телефоне или настенном планшете, настройте комнаты и управляйте светом, шторами, климатом и сценами. Отдельная прошивка [esp32-panel](https://github.com/suklimovich-creator/esp32-panel) получает раскладку с того же контроллера.

[Установка](#установка) · [Переход с 1.x](docs/MIGRATIONS.md) · [Пример дома](docs/examples/home-v4.yaml) · [Проверка и откат](docs/ACCEPTANCE.md)

![Панель](docs/screenshot.png)

## Как устроена панель

- **Библиотека.** Настройте устройство один раз. На разных панелях можно менять подпись и размер его плитки.
- **Комнаты и экраны.** Укажите, где расположено устройство и какую панель открывает конкретный планшет. На сборной панели можно показывать сразу несколько комнат.
- **Редактор.** Разместите плитки в браузере или откройте YAML. Правки сохраняются в черновике, доступны проверка, публикация и история.
- **V2.** Контроллер читает MQTT, получает историю из `wb-mqtt-db` и передаёт SVG и данные JSON. Браузер обновляет плитки и пульты. V1 остаётся доступным в меню.
- **[Экраны и OTA](docs/FIRMWARE.md#экраны-и-ota).** Связь и версии ESP32, пробные обновления и ночное окно.
- **[Расширения](docs/EXTENSIONS.md).** Настройка Voice и MCP с телефона. [Выгрузка журналов служб](docs/EXTENSIONS.md#журналы-служб). [Настройки Haier, TV и Tuya](docs/EXTENSIONS.md#настройки-мостов). [Установка и обновление мостов](docs/EXTENSIONS.md#пакеты-мостов). [Запуск, остановка и перезапуск](docs/EXTENSIONS.md#управление-службами) установленных служб Haier, Tuya, TV и go2rtc.
- **Голос и текст.** [Микрофон на выбранных панелях](docs/EDITOR_VOICE_DESIGN.md#voice-23), ввод команды, уточнение устройства и подтверждение.
- **MCP.** [Вход с телефона и ПК, ключ администратора и токен клиента](docs/mcp/WB7.md#вход-с-телефона-и-компьютера). [Настройка и ограничения доступа](docs/mcp/CONTRACT.md).

Версия приложения 2.5, схема YAML 4 и формат раскладки ESP32 1 имеют независимую нумерацию. Обновление приложения сохраняет конфигурацию. Для перехода на схему 4 предусмотрена отдельная операция.

## Что нужно

* контроллер Wiren Board (проверено на WB7, Debian 11, Python 3.9+);
* `wb-mqtt-db` для графиков — он есть в прошивке из коробки;
* около 40 МБ на `/mnt/data`.

Всё, что рисует панель, берётся из MQTT. Устройства сторонних интеграций
(Sprut.hub, Zigbee2MQTT) работают, если публикуются в тот же брокер.

## Установка

Код должен лежать на `/mnt/data` — единственном разделе, который переживает
обновление прошивки.

```sh
ssh root@wirenboard-xxxxxxxx.local
apt update && apt install -y git
mkdir -p /mnt/data && cd /mnt/data
git clone https://github.com/suklimovich-creator/wb-svg-panel.git
cd wb-svg-panel
test -e config.yaml || cp docs/examples/home-v4.yaml config.yaml
# замените каналы demo/... своими, проверьте настройки доступа

sh install.sh
```

`install.sh` ставит зависимости, systemd-юнит и конфиг nginx. Он идемпотентен:
его же запускают после обновления прошивки. Подробности — [docs/INSTALL.md](docs/INSTALL.md).

## Минимальный безопасный пример

В этом примере управление выключено. Замените `demo/K1` на канал своего выключателя. При необходимости разрешите управление в конкретной панели после настройки доступа.

```yaml
schema: 4
interactive: false
rooms:
  kitchen: Кухня
elements:
  light-001: {type: switch, title: Подсветка, channel: demo/K1}
panels:
  kitchen:
    title: Кухня
    room: kitchen
    tiles:
      - element: light-001
```

[Пример с двумя комнатами, чипом и экранами](docs/examples/home-v4.yaml) · [Примеры отдельных типов плиток](config.example.yaml)

Панель, которая умеет включать свет, не должна быть открыта всей сети:
`install.sh` уже ограничивает `/panel/` правилом `satisfy any` (подсеть **или**
пароль). Задайте пароль и поправьте подсеть:

```sh
printf "panel:$(openssl passwd -apr1)\n" > /etc/nginx/panel.passwd
chmod 640 /etc/nginx/panel.passwd
chown root:www-data /etc/nginx/panel.passwd
systemctl reload nginx
```

Полный справочник конфигурации — [docs/CONFIG.md](docs/CONFIG.md).

## Запуск и проверка

Демон стартует сам (systemd-юнит `wb-svg-panel`). Проверьте результат:

* панель: `http://wirenboard-xxxxxxxx.local/panel/`;
* каналы для конфига: `http://<контроллер>.local/panel/channels`;
* состояние демона: `/panel/healthz`.

## Обновление

```sh
cd /mnt/data/wb-svg-panel
sh update.sh --check   # что нового
sh update.sh           # до последнего релиза
python3 tools/check_panels.py
```

`config.yaml` обновление не трогает. Восстановление после прошивки —
[docs/INSTALL.md](docs/INSTALL.md).

## Диагностика

```sh
python3 diag.py             # файлы, зависимости, MQTT, база истории, конфиг
sh check-history.sh         # почему пустые графики
journalctl -u wb-svg-panel -f
```

Подробнее — [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Документация

| Нужно | Документ |
|---|---|
| установка, обновление, восстановление после прошивки | [docs/INSTALL.md](docs/INSTALL.md) |
| конфигурация: панели, плитки, шторы, активности, доступ | [docs/CONFIG.md](docs/CONFIG.md) |
| адреса HTTP API, V2/JSON, язык, MCP | [docs/API.md](docs/API.md) |
| редактор, библиотека, размещения, резервирование и откат | [docs/EDITOR.md](docs/EDITOR.md) |
| пример схемы 4, проверка WB7, V2, ESP32 и откат | [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) |
| переход со старых конфигов | [docs/MIGRATIONS.md](docs/MIGRATIONS.md) |
| публикация прошивок esp32-panel | [docs/FIRMWARE.md](docs/FIRMWARE.md) |
| разработка и стенд графика | [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) |
| типы плиток | [docs/ELEMENTS_INVENTORY.md](docs/ELEMENTS_INVENTORY.md) |
| устройства и камеры | [docs/DEVICES.md](docs/DEVICES.md) |
| MCP и голос | [docs/mcp/CONCEPT.md](docs/mcp/CONCEPT.md), [docs/ROADMAP.md](docs/ROADMAP.md) |
| план разработки | [docs/ROADMAP.md](docs/ROADMAP.md) |
| история версий | [CHANGELOG.md](CHANGELOG.md) |

См. также встроенную справку на контроллере: `/panel/docs`.

## Лицензия

Собственный код проекта — по [Apache License 2.0](LICENSE). Сведения об
авторстве и сторонних компонентах — [NOTICE](NOTICE) и
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Встроенная библиотека
`py_http_mcp_server` сохраняет [лицензию MIT](vendor/py_http_mcp_server/LICENSE);
ранее выпущенные под MIT версии панели сохраняют прежние условия.

Проект создан для собственного умного дома и открыт для всех. Если он вам
пригодился, автор будет благодарен за упоминание Станислава Климовича или
ссылку на [оригинальный репозиторий](https://github.com/suklimovich-creator/wb-svg-panel).

Проект не связан с компанией Wiren Board и не поддерживается ею.
