# wb-svg-panel

Панели умного дома для контроллеров [Wiren Board](https://wirenboard.com):
демон на Python передаёт SVG и данные JSON по HTTP. В режиме V2 браузер строит интерактивные плитки и пульты из этих данных. Панель открывается в
браузере, на планшете на стене, на телефоне, в киоск-режиме — везде, где есть
адрес контроллера.

<!-- Замените на свой скриншот: положите файл в docs/screenshot.png -->
![Панель](docs/screenshot.png)

Один процесс держит подписку на MQTT, хранит состояние в памяти, тянет историю
для графиков из `wb-mqtt-db` и отдаёт панели по адресу `/panel/` — рядом со
штатной вебмордой, не заменяя её.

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
cp config.example.yaml config.yaml   # правим под свои устройства
sh install.sh
```

`install.sh` ставит зависимости, systemd-юнит и конфиг nginx. Он идемпотентен:
его же запускают после обновления прошивки. Подробности — [docs/INSTALL.md](docs/INSTALL.md).

## Минимальный безопасный пример

Панель с одной плиткой-светом в `config.yaml`:

```yaml
panels:
  livingroom:
    title: "Гостиная"
    cols: 4
    interactive: true
    tiles:
      - type: light
        title: "Лента у окна"
        channel_switch: "wb-led_42/CCT1"
        channel_brightness: "wb-led_42/CCT1 Brightness"
```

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
