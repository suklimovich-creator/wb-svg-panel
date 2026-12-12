# -*- coding: utf-8 -*-
"""
Сквозные characterization-проверки контрактов элементов (этап EL-1).

Фиксируют текущее поведение каждого типа REGISTRY на пути

    YAML → resolved element → build/zones → команды/data-* → MQTT allowed
    → ESP JSON (/api/screen/<имя>)

Производное поведение на этом этапе не меняется, поэтому проверка обязана
проходить и на pristine main, и на рабочей копии: она описывает то, что
есть, а не то, что планируется.

Покрытие - принудительное: таблица CASES обязана перечислять каждый тип
REGISTRY, иначе проверка падает. Новый тип молча забыть нельзя.

Без MQTT, сети и браузера: сервер поднимается в этом же процессе на
выдуманных приборах (tests/fixtures/env.py), время заморожено.

    python3 tests/element_contract_check.py
"""

import json
import os
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "fixtures"))
sys.path.insert(0, HERE)

import env  # noqa: E402  (tests/fixtures/env.py)
import render_check  # noqa: E402  (переиспользуем check_svg)

# --------------------------------------------------------------------------
# Таблица покрытия: каждый тип REGISTRY обязан иметь запись.
#
# conf       - представительный YAML-фрагмент плитки
# zones      - ожидаемые имена зон нажатий (порядок важен)
# writable   - ждём ли непустой белый список записи
# cmd        - ждём ли data-* команду (None - команды быть не должно,
#              даже если у роли есть writable-привязка)
# pad        - есть ли у типа свой пульт (registry.has_pad)
# esp        - ожидание ESP JSON: ("тип", pad?), "stub" - заглушка info с
#              note «на панели», "skip" - плитка не уходит на экран
# esp_conf   - экранная проверка требует config с разделом cameras
# --------------------------------------------------------------------------

CASES = {
    "switch": {
        "conf": {"type": "switch", "channel": "sw/K1"},
        "zones": ["toggle"], "writable": True, "cmd": True,
        "pad": False, "esp": ("switch", False),
    },
    "value": {
        "conf": {"type": "value", "channel": "msw/Temperature"},
        "zones": [], "writable": True,   # роль value writable - см. MCP-4:
        "cmd": None,                     # действия из этого не следует
        "pad": False, "esp": ("sensor", False),
    },
    "scene": {
        "conf": {"type": "scene", "channel": "lightingScenes/cinema"},
        "zones": ["toggle"], "writable": True, "cmd": True,
        "pad": False, "esp": ("scene", False),
    },
    "scenes": {
        "conf": {"type": "scenes", "w": 1.5, "h": 1.5, "items": [
            {"title": "Выкл. всё", "channel": "lightingScenes/off_all"},
            {"title": "Спать", "channel": "lightingScenes/bedtime"}]},
        "zones": [], "writable": True, "cmd": None,  # клавиши - данные, не зоны
        "pad": False, "esp": ("scenes", False),
    },
    "light": {
        "conf": {"type": "light", "channel_switch": "led/CCT1",
                 "channel_brightness": "led/CCT1 Brightness",
                 "channel_temp": "led/CCT1 Temperature",
                 "temp_unit": "percent"},
        "zones": ["toggle", "pad", "bright", "temp"],
        "writable": True, "cmd": True,
        "pad": True, "esp": ("dimmer", True),   # на экране лента - dimmer+light
    },
    "dimmer": {
        "conf": {"type": "dimmer", "channel": "dm/K1",
                 "channel_brightness": "dm/Channel 1"},
        "zones": ["toggle", "pad", "bright"],
        "writable": True, "cmd": True,
        "pad": True, "esp": ("dimmer", True),
    },
    "curtain": {
        "conf": {"type": "curtain", "channel": "cu/pos",
                 "channel_state": "cu/st"},
        "zones": ["open", "pad"], "writable": True, "cmd": True,
        "pad": True, "esp": ("info", True),
    },
    "roller": {
        "conf": {"type": "roller", "channel": "ro/pos",
                 "channel_state": "ro/st"},
        "zones": ["open", "pad"], "writable": True, "cmd": True,
        "pad": True, "esp": ("info", True),
    },
    "thermostat": {
        "conf": {"type": "thermostat", "channel_current": "th/cur",
                 "channel_target": "th/tgt", "channel_state": "th/st",
                 "channel_mode": "th/mode"},
        "zones": ["down", "up", "pad", "mode"],
        "writable": True, "cmd": True,
        "pad": True, "esp": ("info", True),
    },
    "fancoil": {
        "conf": {"type": "fancoil", "channel_switch": "fc/power",
                 "channel_mode": "fc/mode", "channel_fan": "fc/fan",
                 "channel_fan_state": "fc/fans", "channel_target": "fc/tgt",
                 "channel_current": "fc/cur", "channel_state": "fc/valve"},
        "zones": ["expand", "pad", "toggle"],
        "writable": True, "cmd": True,
        "pad": True, "esp": ("info", True),
    },
    "ac": {
        "conf": {"type": "ac", "device": "ac_cool"},
        "zones": ["toggle", "pad"], "writable": True, "cmd": True,
        "pad": True, "esp": ("info", True),
    },
    "tv": {
        "conf": {"type": "tv", "device": "tv_living",
                 "apps": [{"control": "app_kinopoisk", "title": "Кинопоиск"}]},
        "zones": ["open"], "writable": True, "cmd": True,  # cmd = чистый пульт
        "pad": True, "esp": ("tv", True),
    },
    "leak": {
        "conf": {"type": "leak", "sensors": ["bath"]},
        "zones": ["open"], "writable": True, "cmd": True,  # cmd = пульт сброса
        "pad": True, "esp": ("leak", True),
    },
    "valve": {
        "conf": {"type": "valve", "valve": "cold"},
        "zones": ["open"], "writable": True, "cmd": True,
        "pad": True, "esp": "stub",
    },
    "chart": {
        "conf": {"type": "chart",
                 "series": [{"channel": "msw/Temperature"}]},
        "zones": ["expand"], "writable": False, "cmd": True,
        "pad": False, "esp": ("chart", False),
        "geometry": True,     # prepare зависит от inner_w/chart_h
    },
    "forecast": {
        "conf": {"type": "forecast", "device": "weather"},
        "zones": ["expand"], "writable": False, "cmd": True,
        "pad": False, "esp": ("weather", False),
    },
    "clock": {
        "conf": {"type": "clock", "device": "weather"},
        "zones": ["expand"],   # унаследованы от Forecast
        "writable": False, "cmd": True,
        "pad": False, "esp": ("clock", False),
    },
    "camera": {
        "conf": {"type": "camera", "camera": "entry"},
        "zones": ["open"], "writable": False, "cmd": True,  # cmd = пульт камеры
        "pad": True, "esp": ("camera", False), "esp_conf": True,
    },
    "header": {
        "conf": {"type": "header", "title": "Комната"},
        "zones": [], "writable": False, "cmd": None,
        "pad": False, "esp": "skip",
    },
    "link": {
        "conf": {"type": "link", "panel": "misc"},
        "zones": [], "writable": False, "cmd": True,  # cmd несёт href
        "pad": True, "esp": "stub",
    },
    "list": {
        "conf": {"type": "list", "list": "shopping"},
        "zones": ["open"], "writable": False, "cmd": True,  # cmd = пульт списка
        "pad": True, "esp": "stub",
    },
    "agenda": {
        "conf": {"type": "agenda"},
        "zones": ["open"], "writable": False, "cmd": True,
        "pad": True, "esp": ("today", False),
    },
    "today": {
        "conf": {"type": "today", "list": "shopping"},
        "zones": ["open"], "writable": False, "cmd": True,
        "pad": True, "esp": ("today", False),
    },
}

#: Камера для экранной проверки: учётные данные наружу не уходят.
CAMERAS = {"entry": {"host": "192.0.2.10", "user": "camuser",
                     "password": "campass", "title": "Подъезд"}}


def check_types(web, cfg):
    from wbpanel import commands, registry, web_screen
    from wbpanel.registry import REGISTRY
    from wbpanel.state import state

    missing = sorted(set(REGISTRY) - set(CASES))
    extra = sorted(set(CASES) - set(REGISTRY))
    assert not missing, "в CASES нет типов REGISTRY: %s" % ", ".join(missing)
    assert not extra, "в CASES лишние типы: %s" % ", ".join(extra)

    config = dict(cfg.data)
    config["cameras"] = CAMERAS

    for kind in sorted(CASES):
        case = CASES[kind]
        conf = dict(case["conf"])
        if case.get("geometry"):
            # assemble.build_tile подставляет эти поля до prepare; графику
            # без них нечего рисовать (registry.build - не независимое от
            # геометрии ядро, см. docs/mcp/CONCEPT.md).
            conf.update(inner_w=354, inner_h=170, chart_h=170, fs=1.0,
                        theme="graphite")
        built = registry.build(conf, state, web.history)
        assert built["problem"] is None, \
            "%s: конфиг не собрался: %s" % (kind, built["problem"])
        assert built["kind"] == kind

        zones = [z.name for z in built["zones"]]
        assert zones == case["zones"], \
            "%s: зоны %s != %s" % (kind, zones, case["zones"])
        assert bool(built["writable"]) == case["writable"], \
            "%s: белый список записи %s" % (kind, sorted(built["writable"]))
        assert registry.has_pad(kind) == case["pad"], \
            "%s: has_pad %s != %s" % (kind, registry.has_pad(kind), case["pad"])

        cmd, _boxes = commands.build(built["zones"], built["bound"],
                                     built["data"], built["pad"], 170, 170)
        if case["cmd"] is None:
            assert cmd is None, \
                "%s: read-only тип получил команду %s" % (kind, cmd)
        else:
            assert cmd is not None, "%s: команда пропала" % kind

        esp = case["esp"]
        tile = web_screen.screen_tile(conf, 3, config if case.get("esp_conf")
                                      else config)
        if esp == "skip":
            assert tile is None, "%s: плитка не должна уходить на экран" % kind
        elif esp == "stub":
            assert tile and tile["type"] == "info" and tile.get("note"), \
                "%s: ждали заглушку info, пришло %s" % (kind, tile)
            assert "pad" not in tile, "%s: у заглушки не должно быть пульта" % kind
        else:
            want_type, want_pad = esp
            assert tile and tile["type"] == want_type, \
                "%s: ESP type %s != %s" % (
                    kind, tile and tile.get("type"), want_type)
            assert bool(tile.get("pad")) == want_pad, \
                "%s: ESP pad %s" % (kind, tile.get("pad"))
    print("ок: %d типов - зоны, белый список, пульт, ESP JSON" % len(CASES))


def check_states(web):
    """Представительные состояния: известное, unknown, offline, invert,
    readonly, raw без адреса команды, роль только на запись."""
    from wbpanel import assemble, commands, registry
    from wbpanel.state import state
    panel = {"interactive": True, "theme": "graphite"}

    # известное значение: канал sw/K1 = 1
    built = registry.build({"type": "switch", "channel": "sw/K1"}, state)
    assert built["data"]["on"] is True
    assert built["zones"][0].write == {"on": "1", "off": "0"}

    # invert: переворачивается и состояние, и команда
    built = registry.build({"type": "switch", "channel": "sw/K1",
                            "invert": True}, state)
    assert built["data"]["on"] is False
    assert built["zones"][0].write == {"on": "0", "off": "1"}

    # unknown: нет данных - не «включено», плитка offline, но команда
    # остаётся (нажать можно и на мёртвый канал - прибор оживёт)
    built = registry.build({"type": "switch", "channel": "sw/NONE"}, state)
    assert built["data"]["on"] is False
    tile = assemble.build_tile({"type": "switch", "channel": "sw/NONE"},
                               0, 0, 0, 170, 170, panel, state,
                               web.history, True)
    assert tile["offline"] is True
    assert tile["cmd"]["topic"] == "/devices/sw/controls/NONE/on"

    # тип, не читающий MQTT, не бывает offline
    tile = assemble.build_tile({"type": "link", "panel": "misc"},
                               0, 0, 0, 170, 170, panel, state,
                               web.history, True)
    assert tile["offline"] is False

    # readonly в /meta канала WB: команды нет, и нажатие молчит
    state.meta["sw/K2"] = {"readonly": "true"}
    built = registry.build({"type": "switch", "channel": "sw/K2"}, state)
    assert not built["writable"]
    cmd, _ = commands.build(built["zones"], built["bound"], built["data"],
                            built["pad"], 170, 170)
    assert cmd is None

    # raw MQTT: адрес команды не угадывается
    built = registry.build({"type": "switch", "channel": "home/relay/1"},
                           state)
    assert not built["writable"]
    built = registry.build({"type": "switch", "channel": "home/relay/1",
                            "command_topic": "home/relay/1/set"}, state)
    assert built["writable"] == {"home/relay/1/set"}

    # роль только на запись: у «стоп» шторы нет канала состояния
    built = registry.build({"type": "curtain", "channel": "cu/pos",
                            "command_topic_stop": "cu/stop/on"}, state)
    stop = built["bound"].get("stop")
    assert stop is not None and stop.key == "" \
        and stop.command == "cu/stop/on"
    assert "cu/stop/on" in built["writable"]
    assert "stop" in [z.name for z in built["zones"]]

    # writable-привязка сама по себе не создаёт действие (MCP-4): у value
    # белый список непуст, а команды и зон нет
    assert registry.writable_of({"type": "value",
                                 "channel": "msw/Temperature"}, state)
    tile = assemble.build_tile({"type": "value", "channel": "msw/Temperature"},
                               0, 0, 0, 170, 170, panel, state,
                               web.history, True)
    assert tile["cmd"] is None and not tile["zones"]
    print("ок: состояния (известное, unknown, offline, invert, readonly, "
          "raw, write-only, MCP-4)")


def check_managed(cfg_editor):
    """Библиотечная ссылка (schema 2) и inline-элемент (schema 3)."""
    from wbpanel import registry
    from wbpanel.state import state

    # schema 2: экземпляр {id, element} разворачивается из библиотеки
    tiles = cfg_editor.panels["summary"]["sections"][0]["tiles"]
    assert tiles and all(t["type"] == "dimmer" for t in tiles), tiles
    built = registry.build(tiles[0], state)
    assert built["problem"] is None
    assert built["writable"] == {"/devices/dm/controls/K1/on",
                                 "/devices/dm/controls/Channel 1/on"}
    # библиотечный элемент с ошибкой честно докладывает о ней
    bad = registry.build({"type": "switch", "title": "пустой"}, state)
    assert bad["problem"] and "value" in bad["problem"]

    # schema 3: inline-элемент хранит поля при себе, ссылка получает
    # локальные w/h/title поверх библиотечного описания
    tmp = tempfile.mkdtemp(prefix="wbpanel-schema3-")
    path = os.path.join(tmp, "config.yaml")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("""schema: 3
mqtt: {host: 127.0.0.1}
elements:
  lamp: {type: switch, title: "Лампа", channel: sw/K1}
panels:
  hall:
    title: "Холл"
    tiles:
      - {id: lamp-001, element: lamp, w: 2, title: "Лампа у двери"}
      - {id: temp-001, type: value, channel: msw/Temperature, unit: "°C"}
""")
    from wbpanel.config import Config
    cfg3 = Config(path, editor_lock=False)
    ref, inline = cfg3.panels["hall"]["tiles"]
    assert ref["type"] == "switch" and ref["channel"] == "sw/K1"
    assert ref["w"] == 2 and ref["title"] == "Лампа у двери"
    assert inline["type"] == "value" and inline["unit"] == "°C"
    assert "id" not in inline and "element" not in inline
    assert registry.build(ref, state)["writable"] == \
        {"/devices/sw/controls/K1/on"}
    print("ок: библиотека (schema 2) и inline (schema 3), локальные "
          "w/h/title")


def check_editor_metadata():
    """Метаданные редактора: форма свойств есть у каждого типа."""
    from wbpanel.editor_bindings import properties
    from wbpanel.registry import REGISTRY
    for kind in sorted(REGISTRY):
        fields = properties({"type": kind})
        assert "title" in fields and "w" in fields, \
            "%s: форма без общих полей" % kind
        # у header нет переключателя «Показывать на ESP32»: на экран он
        # не уходит
        if kind == "header":
            assert "screen" not in fields
        else:
            assert "screen" in fields, "%s: нет поля screen" % kind
    print("ок: метаданные редактора для %d типов" % len(REGISTRY))


def check_svg_and_secrets(web, cfg):
    """SVG всех типов, включая отсутствующие в showcase (header, camera,
    forecast, clock, chart), и отсутствие секретов/приватных адресов в
    SVG и ESP JSON."""
    from wbpanel import web_screen
    from wbpanel.state import state
    import render_check as rc

    # Типы, которых нет в tests/fixtures/showcase.yaml, - синтетической
    # панелью поверх живого конфига (фикстуры не трогаем).
    cfg.data.setdefault("panels", {})["contract_extra"] = {
        "title": "Контракт", "cols": 3, "theme": "graphite",
        "interactive": True,
        "tiles": [
            {"type": "header", "title": "Комната"},
            {"type": "camera", "camera": "entry"},
            {"type": "forecast", "device": "weather"},
            {"type": "clock", "device": "weather"},
            {"type": "chart", "series": [{"channel": "msw/Temperature"}]},
        ]}
    with web.app.test_request_context("/contract_extra.svg?theme=graphite"):
        # candidate=cfg: обычный путь перечитывает конфиг с диска и потерял
        # бы синтетическую панель; preview читает panels из переданного cfg.
        svg = web.render_panel("contract_extra", candidate=cfg)
    problems = rc.check_svg("contract_extra", svg, False,
                            set(rc.VAR_RE.findall(svg)))
    assert not problems, problems
    ET.fromstring(svg.encode("utf-8"))
    for needle in ("192.0.2.10", "camuser", "campass", "${", "!secret"):
        assert needle not in svg, "в SVG утекло: %s" % needle

    config = dict(cfg.data)
    config["cameras"] = CAMERAS
    tile = web_screen.screen_tile({"type": "camera", "camera": "entry"},
                                  3, config)
    text = json.dumps(tile, ensure_ascii=False)
    assert tile["snapshot"] == "/cam/entry.jpg"
    for needle in ("192.0.2.10", "camuser", "campass"):
        assert needle not in text, "в ESP JSON утекло: %s" % needle
    print("ок: SVG всех типов разбирается, секретов и приватных адресов нет")


def main():
    web, _palette, cfg, _sent = env.setup(freeze_time=True, history=True)
    # камера в глобальном реестре - для SVG-плитки camera
    from wbpanel import cameras
    cfg.data["cameras"] = CAMERAS
    cameras.config = cfg

    check_types(web, cfg)
    check_states(web)
    _web2, _p, cfg_editor, _s = env.setup(
        config=os.path.join(HERE, "fixtures", "editor", "managed.yaml"),
        freeze_time=False)
    check_managed(cfg_editor)
    check_editor_metadata()
    check_svg_and_secrets(web, cfg)
    print("element_contract_check: все проверки прошли")
    return 0


if __name__ == "__main__":
    sys.exit(main())
