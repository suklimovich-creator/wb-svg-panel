# -*- coding: utf-8 -*-
"""
Метаданные элемента switch (пилот EL-2).

Единый источник специфических сведений типа: роли, подписи и контролы
редактора, ссылка на общий SVG-макрос и описание ESP-представления.
Общие определения (роль value, Bound, Zone, контракт Tile, правила MQTT)
сюда не копируются - они остаются общими в wbpanel.

Исполняемого поведения здесь нет: prepare() и zones() живут в
wbpanel/tiles_basic.py, REGISTRY["switch"] по-прежнему тот же класс.
"""

#: Тип плитки в wbpanel.registry.REGISTRY.
KIND = "switch"

#: Роли каналов из общего каталога wbpanel/roles.py: value - writable и
#: required, поле конфига channel, явная команда - command_topic.
ROLES = ("value",)

#: Bindings редактора: подписи канала состояния и топика команды.
#: Доступны через прежний класс: wbpanel.tiles_basic.Switch.editor_bindings.
EDITOR_BINDINGS = {
    "channel": "Канал состояния (устройство/канал)",
    "command_topic": "Топик команды (пусто — автоматически)",
}

#: Специфические поля формы свойств редактора: (подпись, контрол[, ...]).
#: Порядок ключей - порядок полей в форме. Общие поля (title, w, h, ...)
#: и поля роли (channel, command_topic) добавляет
#: wbpanel/editor_bindings.py::properties(); до EL-2 эта таблица
#: дублировалась записью FIELDS["switch"] в wbpanel/editor_tile_fields.py.
EDITOR_PROPERTIES = {
    "command_on": ("Команда включения", "text"),
    "command_off": ("Команда выключения", "text"),
    "invert": ("Инверсия", "boolean"),
    "look": ("Оформление", "text"),
    "badge": ("Метка", "text"),
    "on_text": ("Подпись при включении", "text"),
    "off_text": ("Подпись при выключении", "text"),
}

#: Макрос в диспетчере templates/panel.svg.j2, который рисует плитку.
SVG_TEMPLATE = "basic.tile_switch"

#: ESP-представление (/api/screen/<имя>). Состав полей собирает
#: elements/switch/adapter.py::esp_tile - его вызывает ветка
#: wbpanel/web_screen.py::screen_tile; топики state/cmd выводит ядро
#: из роли value, пакет про источники и MQTT не знает.
ESP = {
    "type": "switch",
    # Роли, из которых ядро выводит топики state и cmd.
    "state_role": "value",
    "command_role": "value",
    # Без топика состояния плитка на экран не уходит (screen_tile -> None).
    "skip_without_state": True,
    # Необязательные поля: invert добавляется только при conf["invert"].
    "optional": ("invert",),
}

STATES = {"power": ("value", "power")}
ACTIONS = {"set_power": ("value", "on", "boolean")}
