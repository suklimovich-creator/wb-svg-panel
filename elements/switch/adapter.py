# -*- coding: utf-8 -*-
"""
Тонкий адаптер switch к текущему runtime (пилот EL-2).

Единственный потребитель - ветка kind == "switch" в
wbpanel/web_screen.py::screen_tile: ядро уже привязало роли к топикам
(web_screen._t/_c от роли value), адаптеру остаётся только состав полей
ESP JSON. Сам диспетчер по типам остаётся в web_screen.py.
"""

from . import metadata


def esp_tile(conf, state, cmd, title, w):
    """
    Плитка экрана для выключателя; None - плитка на экран не уходит.

    state - MQTT-топик состояния, cmd - топик команды (None, когда роль
    не пишется: readonly у WB или raw без явного command_topic). Поле
    invert добавляется, только когда оно включено в конфиге.
    """
    out = {"type": metadata.ESP["type"], "title": title, "w": w,
           "state": state, "cmd": cmd}
    if conf.get("invert"):
        out["invert"] = True
    return out if out["state"] else None
