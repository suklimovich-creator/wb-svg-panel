# Проверка на Wiren Board 7 · wb-2609 · панель 1.102.0

## V2 без MCP

После установки версии 1.102.0 в корневой config.yaml добавьте или измените
параметр `v2_enabled: true`. Обновите открытую страницу панели. В шестерёнке
выберите «Отображение панели» → «V2 · просмотр». Для панели без заголовка
откройте её обычный адрес с `?renderer=v2`, например `/panel/home.html?renderer=v2`.

Начните с панели, содержащей только switch, value и dimmer. Сравните с V1
положение плиток, температуру, состояние света и уровень яркости. Измените свет
с другого устройства и дождитесь интервала http.refresh (по умолчанию 10 с).
Нажатия в V2 не отправляют команды. Это отдельное оформление для проверки
данных без пультов, шапки уведомлений, вкладок, заставки и выбора темы.
«Вернуться в V1» убирает параметр из URL. Ошибка API или неподдерживаемый тип
возвращают V1 автоматически. Глобальный выбор режима не сохраняется.

## MCP на том же контроллере

Выполняйте от root. Пути ниже для штатного wb-svg-panel.service.
Проверьте версию Python, которую использует сервис. Номер прошивки сам по себе
её не гарантирует. На Python 3.9 работают V1 и просмотр V2. Даже при
`mcp_enabled: true` сервер MCP пропускается до импорта SDK. На Python 3.9
не выполняйте установку MCP ниже и не меняйте системный интерпретатор.
Для MCP нужен Python 3.10 или новее. Создание venv не повышает версию Python.

```sh
cat /etc/os-release
/usr/bin/python3 -V
dpkg --print-architecture
df -h /mnt/data
systemctl show -p ExecStart wb-svg-panel
```

Используйте установленную панель с её штатными зависимостями. Окружение
создаётся отдельно от репозитория. При ошибке любой команды остановитесь
до изменения сервиса. На ARMv7 системный cryptography позволяет обойтись
без локальной сборки cffi. Ключ --only-binary исключает компиляцию на WB.

```sh
cd /mnt/data/wb-svg-panel
apt-get update
apt-get install --no-install-recommends python3-venv python3-cryptography python3-cffi-backend
/usr/bin/python3 -m venv --system-site-packages /mnt/data/wb-panel-env
PY=/mnt/data/wb-panel-env/bin/python
"$PY" -m pip install --only-binary=:all: -r requirements-mcp.txt
"$PY" -c 'import mcp, uvicorn, flask, waitress, paho.mqtt.client, yaml, jinja2'
"$PY" tests/mcp_transport_check.py
```

Последняя проверка использует выдуманные устройства и временный порт.
Успех — OK MCP-7. Для подключения к действующей панели задайте в корне YAML
`mcp_enabled: true`. Стандартный порт 8099 можно изменить полем mcp_port.
Порт доступен только на 127.0.0.1. Создайте локальный токен вне репозитория.
Не передавайте его в чат и не добавляйте в адрес.

```sh
umask 077
test -e /etc/wb-panel-mcp.env || /usr/bin/python3 -c 'import secrets; print("WB_MCP_TOKEN="+secrets.token_urlsafe(32))' > /etc/wb-panel-mcp.env
mkdir -p /etc/systemd/system/wb-svg-panel.service.d
cat > /etc/systemd/system/wb-svg-panel.service.d/90-mcp.conf <<'UNIT'
[Service]
EnvironmentFile=/etc/wb-panel-mcp.env
ExecStart=
ExecStart=/mnt/data/wb-panel-env/bin/python /mnt/data/wb-svg-panel/panel.py
UNIT
systemctl daemon-reload
systemctl restart wb-svg-panel
systemctl is-active wb-svg-panel
(set -a; . /etc/wb-panel-mcp.env; /mnt/data/wb-panel-env/bin/python tools/mcp_check.py)
```

Проверка работающего сервиса ожидает 401 без токена и читает каталог и
состояния через SDK. Если изменили порт, передайте WB_MCP_PORT при запуске
проверки. При ошибке проверьте `journalctl -u wb-svg-panel -n 40`.
Клиенту нужен Streamable HTTP, адрес `http://127.0.0.1:8099/mcp` и заголовок
Authorization со значением Bearer и токеном через пробел. Для удалённого клиента
примените SSH-туннель с машины клиента, подставив адрес контроллера.

```sh
ssh -N -L 127.0.0.1:8099:127.0.0.1:8099 root@АДРЕС_WB
```

По умолчанию доступны list_rooms, find_elements и get_states. Нулевое число
элементов при успешном соединении возможно у старого YAML без стабильных ID.
См. [контракт](CONTRACT.md). Если нужны реальные команды, добавьте отдельную
строку WB_MCP_WRITE=1 в /etc/wb-panel-mcp.env и перезапустите сервис. Доступ
получит каждый обладатель токена в рамках интерактивных размещений.
После изменения флага запуска или токена также нужен перезапуск.

## Откат

Выключите mcp_enabled и v2_enabled. Уберите только созданный выше файл
90-mcp.conf, выполните systemctl daemon-reload и systemctl restart wb-svg-panel.
Проверьте штатный ExecStart. Для полного отката кода верните комплект 1.101.0.
Миграции пользовательских данных нет. После обновления дистрибутива проверьте
окружение повторно, поскольку оно использует системный Python.
