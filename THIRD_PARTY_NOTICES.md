# Сторонние компоненты wb-svg-panel

[Apache License 2.0](LICENSE) применяется к собственному коду проекта.
Авторство и ссылка на оригинал приведены в [NOTICE](NOTICE).

## Встроенный модуль py-http-mcp-server 0.1.0

Copyright (c) 2026 Keerthi RB

[Исходный проект](https://github.com/keerukee/py-http-mcp-server) ·
[Версия, источник и контрольные суммы](vendor/py_http_mcp_server/UPSTREAM.json) ·
[Полный текст MIT](vendor/py_http_mcp_server/LICENSE)

Копия в `vendor/py_http_mcp_server/` сохраняет лицензию MIT. При передаче
модуля или его существенных частей сохраняйте оригинальный файл лицензии
вместе с уведомлением об авторских правах.

## Окружение контроллера

Flask, Jinja2, PyYAML, paho-mqtt, Pillow и другие внешние пакеты устанавливаются
отдельно. Их версии зависят от окружения. При распространении образа контроллера,
контейнера или комплекта с пакетами проверьте фактический состав поставки,
приложите соответствующие лицензии и выполните условия каждого компонента.
Уведомления для прошивки экрана ведутся в
[esp32-panel](https://github.com/suklimovich-creator/esp32-panel/blob/main/THIRD_PARTY_NOTICES.md).

## Дополнительный стенд Vosk

Устанавливается отдельно по запросу администратора. Бинарные файлы в репозиторий не входят.

- [vosk-browser 0.0.8](https://github.com/ccoreilly/vosk-browser) ·
  [пакет npm](https://www.npmjs.com/package/vosk-browser/v/0.0.8) · Apache-2.0.
  В браузер передаётся исходный файл dist/vosk.js из пакета, без изменений.
- [vosk-model-small-ru-0.22](https://alphacephei.com/vosk/models) · Alpha Cephei · Apache-2.0.
  Исходный ZIP перепаковывается в tar.gz с каталогом model/ для загрузчика WebAssembly.
  Содержимое модели и её README сохраняется.

[Текст Apache License 2.0](LICENSE). Адреса и контрольные суммы исходных пакетов
закреплены в wbpanel/vosk_lab.py.
