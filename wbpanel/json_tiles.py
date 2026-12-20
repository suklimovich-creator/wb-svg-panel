# -*- coding: utf-8 -*-
"""JSON-плитки V2: структурированные данные для клиентских адаптеров.

Простые плитки (переключатель, значение, заголовок, протечка, ссылка,
сцена) строятся в браузере из JSON: сервер добавляет группе
<g data-art="..."> атрибут data-v2json с данными плитки. Дочерний SVG
внутри группы по-прежнему рисуется сервером и служит запасным
вариантом: если адаптера нет или он отказал, плитка выглядит как
раньше. Публичный контракт /api/v2/panels и формат ESP32 не меняются.

Данные берутся из того же словаря плитки, что получает SVG-шаблон, -
клиент и сервер не могут разойтись в геометрии и подписях.
"""

import json
import re

from . import palette

#: Типы, которые страница умеет строить из JSON (V2-10, первая часть).
JSON_TYPES = ("switch", "value", "header", "leak", "link", "scene")

_ATTR_PAIR = re.compile(r'([\w-]+)="((?:[^"&]|&(?:amp|lt|gt|quot);)*)"')


def _unescape(text):
    return (text.replace("&quot;", '"').replace("&lt;", "<")
                .replace("&gt;", ">").replace("&amp;", "&"))


def _attrs_dict(raw):
    """Строка data-атрибутов чипа -> словарь для setAttribute в браузере."""
    if not raw:
        return None
    out = {}
    for name, value in _ATTR_PAIR.findall(raw):
        out[name] = _unescape(value)
    return out or None


def _common(tile, conf):
    out = {
        "v": 1,
        "type": tile["kind"],
        "slot": "t%d" % tile["i"],
        "w": tile["w"],
        "h": tile["h"],
        "rx": tile.get("rx"),
        "compact": bool(tile.get("compact")),
        "title": tile.get("title") or "",
        "fs": float(conf.get("fs", 1) or 1),
    }
    # Оформление темы нужно тем же макросам: глубина, фаска, отсвет.
    style = palette.info(conf.get("theme") or "light")
    out["form"] = {"depth": style["depth"],
                   "bevel": style.get("bevel"),
                   "sheen": bool(style.get("sheen"))}
    for key in ("title_lines", "title_low", "title_s", "low_x", "low_value"):
        value = tile.get(key)
        if value:
            out[key] = value
    for key in ("show_status", "always_status", "offline", "stale"):
        if tile.get(key):
            out[key] = True
    if tile.get("zones"):
        out["zones"] = tile["zones"]
    return out


def _switch(tile, conf):
    out = _common(tile, conf)
    out["on"] = bool(tile.get("on"))
    out["icon"] = tile.get("icon") or "toggle"
    if tile.get("unavailable"):
        out["unavailable"] = True
    # Свои подписи состояний - текст пользователя, словарь не трогаем.
    if conf.get("on_text") is not None:
        out["on_text"] = str(conf.get("on_text"))
    if conf.get("off_text") is not None:
        out["off_text"] = str(conf.get("off_text"))
    if tile.get("short"):
        out["badge"] = tile["short"]
    key = tile.get("key")
    if key:
        out["key"] = {k: key[k] for k in ("kx", "ky", "kw", "kh", "horiz")
                      if k in key}
        if key.get("led"):
            out["key"]["led"] = key["led"]
    return out


def _value(tile, conf):
    out = _common(tile, conf)
    out["value"] = str(tile.get("value") or "")
    out["unit"] = str(tile.get("unit") or "")
    out["icon"] = tile.get("icon") or "thermo"
    if tile.get("subtitle"):
        out["status"] = tile["subtitle"]
    return out


def _chip(chip):
    out = {"icon": chip.get("icon"), "x": chip.get("x"), "y": chip.get("y"),
           "w": chip.get("w")}
    for key in ("value", "badge", "chart", "chart_title", "unit",
                "badge_color"):
        if chip.get(key):
            out[key] = chip[key]
    for key in ("active", "alarm"):
        if chip.get(key):
            out[key] = True
    attrs = _attrs_dict(chip.get("attrs") or "")
    if attrs:
        out["attrs"] = attrs
    return out


def _header(tile, conf):
    out = _common(tile, conf)
    out["plain"] = bool(tile.get("plain", True))
    if tile.get("chips"):
        out["chips"] = [_chip(c) for c in tile["chips"]]
    return out


def _leak(tile, conf):
    out = _common(tile, conf)
    out["alarm"] = bool(tile.get("alarm"))
    out["icon"] = tile.get("icon") or "drop"
    out["wet"] = int(tile.get("wet") or 0)
    out["count"] = int(tile.get("count") or 0)
    # Структура для подписи на языке страницы: словарные слова собирает
    # браузер, имена датчиков остаются как задал пользователь.
    info = tile.get("i18n") or {}
    out["state"] = {"wet": list(info.get("wet") or []),
                    "latched": bool(info.get("latched")),
                    "known": int(info.get("known") or 0),
                    "rows": int(info.get("rows") or 0),
                    "water": info.get("water")}
    if tile.get("chips"):
        out["rows"] = [{k: c.get(k) for k in
                        ("cx", "cy", "r", "tx", "y", "size", "state", "text", "more", "x")}
                       for c in tile["chips"]]
    return out


def _link(tile, conf):
    out = _common(tile, conf)
    out["icon"] = tile.get("icon") or "door"
    if tile.get("status"):
        out["status"] = tile["status"]
    return out


def _scene(tile, conf):
    out = _common(tile, conf)
    out["icon"] = tile.get("icon") or "power"
    if tile.get("status"):
        out["status"] = tile["status"]
    return out


_BUILDERS = {"switch": _switch, "value": _value, "header": _header,
             "leak": _leak, "link": _link, "scene": _scene}


def payload(tile, conf):
    """JSON для data-v2json или None, если тип не перенесён на клиент."""
    builder = _BUILDERS.get(tile.get("kind"))
    if builder is None:
        return None
    return json.dumps(builder(tile, conf), ensure_ascii=False,
                      separators=(",", ":"))


def attribute(tile, conf):
    """Атрибут data-v2json для шаблона: JSON, экранированный для XML.

    Кавычки JSON двойные, поэтому разделитель атрибута - одинарная
    кавычка; одинарные кавычки в тексте превращаем в &#39;.
    """
    raw = payload(tile, conf)
    if raw is None:
        return ""
    raw = (raw.replace("&", "&amp;").replace("<", "&lt;")
              .replace(">", "&gt;").replace("'", "&#39;"))
    return " data-v2json='%s'" % raw
