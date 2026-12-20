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

import hashlib
import json
import re

from . import palette

#: Типы, которые страница умеет строить из JSON (V2-10, первая часть,
#: 1.122.0; dimmer/light/thermostat добавлены в 1.123.0 — V2-13).
JSON_TYPES = ("switch", "value", "header", "leak", "link", "scene",
              "dimmer", "light", "thermostat", "curtain", "roller", "ac", "fancoil")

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


# ------------------------------------------------------------- интерактивные
# 1.123.0 (V2-13): dimmer/light/thermostat строятся из семантических данных.
# В data-v2json кладутся значения и шкалы, а не готовая разметка: геометрию
# колеса, шара и ручки считает браузер теми же формулами, что сервер
# (skeuo.py), поэтому вид совпадает, а данные не дублируют SVG-пути.
# Командные атрибуты (data-topic/data-pad/data-zone/…) остаются на внешней
# группе <g data-art> из серверного SVG — управление идёт прежним путём
# через /api/publish, в JSON топиков нет.

def _dimmer(tile, conf):
    # Прежняя заливка (look: classic) заморожена и остаётся на SVG.
    if conf.get("look") == "classic":
        return None
    out = _common(tile, conf)
    out["on"] = bool(tile.get("on"))
    out["level"] = round(float(tile.get("level") or 0.0), 4)
    if tile.get("short"):
        out["short"] = tile["short"]
    if tile.get("status"):
        out["status"] = tile["status"]
    return out


def _light(tile, conf):
    # Классическое поле (look: classic) заморожено и остаётся на SVG.
    if conf.get("look") == "classic":
        return None
    out = _common(tile, conf)
    out["on"] = bool(tile.get("on"))
    out["cold"] = str(tile.get("cold") or "#56AAFF")
    out["warm"] = str(tile.get("warm") or "#FF9337")
    if tile.get("dot_x") is not None:
        out["dot_x"] = round(float(tile["dot_x"]), 4)
    if tile.get("dot_y") is not None:
        out["dot_y"] = round(float(tile["dot_y"]), 4)
    out["has_dot"] = bool(tile.get("has_dot"))
    if tile.get("short"):
        out["short"] = tile["short"]
    if tile.get("short_min"):
        out["short_min"] = tile["short_min"]
    if tile.get("status"):
        out["status"] = tile["status"]
    return out


def _thermostat(tile, conf):
    # Классический циферблат (look: classic) заморожен и остаётся на SVG.
    if conf.get("look") == "classic":
        return None
    out = _common(tile, conf)
    out["on"] = bool(tile.get("on"))
    out["enabled"] = tile.get("enabled")
    out["cooling"] = bool(tile.get("cooling"))
    out["target_num"] = str(tile.get("target_num") or "--")
    out["target_value"] = tile.get("target_value")
    out["current_value"] = tile.get("current_value")
    out["current"] = str(tile.get("current") or "")
    out["status"] = str(tile.get("status") or "")
    out["scale_min"] = float(conf.get("scale_min", 14))
    out["scale_max"] = float(conf.get("scale_max", 30))
    out["deg_dx"] = tile.get("deg_dx")
    out["deg_size"] = tile.get("deg_size")
    # Ручка: off - выключен, heat - греет, idle - включён и не греет.
    out["state"] = ("off" if tile.get("enabled") is False
                    else ("heat" if tile.get("on") else "idle"))
    return out


_BUILDERS = {"switch": _switch, "value": _value, "header": _header,
             "leak": _leak, "link": _link, "scene": _scene,
             "dimmer": _dimmer, "light": _light, "thermostat": _thermostat}


# Only presentation fields consumed by templates/tiles. Never forward the
# entire tile, its configuration, binding attributes or raw MQTT snapshots.
_CONTROL_FIELDS = """
    always_status arc cold color compact cooling corners current deg_dx dial
    disk dot_x dot_y drape enabled fill goal h has_dot i icon knob left_open
    level louver louver_h low_value low_x on open pad panel right_open roll
    roman rows rx screen short short_min show_status side sky sphere status
    target target_num title title_lines title_low title_s w warm wheel
""".split()


_DATA_TYPES = frozenset("chart forecast clock camera scenes list agenda today valve tv".split())
_DATA_FIELDS = _CONTROL_FIELDS + """
app ball bands bars box clock_date clock_fill clock_fill_split clock_half_desc_fit
clock_half_extra_fit clock_half_icon_x clock_half_temp_fit clock_half_temp_x
clock_half_time_fit clock_layout clock_low_desc_fit clock_low_extra_fit
clock_low_temp_fit clock_low_time_fit clock_metrics clock_mode clock_square_desc_fit
clock_square_temp_fit clock_square_time_fit clock_time closed compact_agenda compact_list
compact_today count date day days desc div_y events extra forecast_desc_fit
forecast_extra_fit geom grid_labels head hlines icon_now icon_set icons key label_color
legend line_w low_sub low_title marks more more_e more_e_y more_t more_t_y more_y
now_temp range_label rules scale_note series sheet show_span size skeys src
stale_forecast subtitle tasks tasks_empty text_x ticks time_labels times title_dx tvk
view water_color wd weather_desc hide_chart_icon
""".split()


def _presentation(tile):
    # Only the display fields read by the trusted macros. Scene commands stay
    # on the original buttons and camera credentials stay behind the proxy.
    model = {k: tile[k] for k in _DATA_FIELDS if k in tile}
    if tile["kind"] != "camera":
        model.pop("src", None)
    if tile["kind"] != "scenes":
        model.pop("skeys", None)
    else:
        model["skeys"] = [{k: row[k] for k in
                           "x y w h title icon glow dots isize font".split() if k in row}
                          for row in tile.get("skeys", [])]
    if tile["kind"] == "camera" and model.get("src"):
        if not re.fullmatch(r"cam/[A-Za-z0-9._%~-]+\.jpg[?]t=[0-9]+", model["src"]):
            model["src"] = ""
    return model


def _control(tile, conf):
    out = _common(tile, conf)
    theme = conf.get("theme") or "light"
    out["dark"] = palette.is_dark(theme)
    out["form"]["shadow"] = palette.info(theme).get("shadow")
    out["model"] = {key: tile[key] for key in _CONTROL_FIELDS if key in tile}
    if tile["kind"] in _DATA_TYPES:
        out["model"] = _presentation(tile)
        static = out["model"]
        if tile["kind"] == "chart":
            # A latest reading can change without changing the historical curve.
            static = dict(static, series=[
                {k: v for k, v in row.items() if k not in ("value", "word_x")}
                for row in static.get("series", [])])
        encoded = json.dumps(static, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        out["data_rev"] = hashlib.sha256(encoded.encode()).hexdigest()[:16]
    out["uid"] = conf.get("_svg_uid", "p-")
    out["scale"] = conf.get("_svg_scale", 1)
    return out


def payload(tile, conf):
    """JSON для data-v2json или None, если тип не перенесён на клиент."""
    kind = tile.get("kind")
    builder = _BUILDERS.get(kind)
    if kind in _DATA_TYPES or kind in ("curtain", "roller", "ac", "fancoil") or (
            kind in ("thermostat", "light", "dimmer") and
            (tile.get("compact") or (kind == "thermostat" and tile.get("target_value") is None and tile.get("knob")) or conf.get("look") == "classic"
             or conf.get("_svg_uid", "p-") != "p-")):
        builder = _control
    if builder is None:
        return None
    data = builder(tile, conf)
    if data is None:
        return None
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def attribute(tile, conf):
    """Атрибут data-v2json для шаблона: JSON, экранированный для XML.

    Кавычки JSON двойные, поэтому разделитель атрибута - одинарная
    кавычка; одинарные кавычки в тексте превращаем в &#39;.
    """
    try:
        raw = payload(tile, conf)
    except (TypeError, ValueError, OverflowError):
        # A non-JSON extension field must not take down the SVG frame.
        return ""
    if raw is None:
        return ""
    raw = (raw.replace("&", "&amp;").replace("<", "&lt;")
              .replace(">", "&gt;").replace("'", "&#39;"))
    return " data-v2json='%s'" % raw
