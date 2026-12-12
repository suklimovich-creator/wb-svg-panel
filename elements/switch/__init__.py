# -*- coding: utf-8 -*-
"""
Пакет элемента switch (пилот EL-2): метаданные и тонкий адаптер.

Подключение явное и детерминированное, без регистрации и сканирования:

- wbpanel/tiles_basic.py наполняет класс Switch метаданными отсюда
  (editor_bindings, editor_properties, roles); prepare() и zones()
  остаются в том же классе, REGISTRY["switch"] - тот же объект;
- wbpanel/web_screen.py вызывает adapter.esp_tile из прежней ветки
  screen_tile.

Откат - удаление каталога elements/switch/ и возврат прежних строк в
tiles_basic.py, web_screen.py и editor_tile_fields.py; миграций конфигов
нет.
"""

from . import adapter, metadata  # noqa: F401
