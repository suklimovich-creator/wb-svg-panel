# -*- coding: utf-8 -*-
"""
Сквозные characterization-проверки контрактов элементов (этап EL-1).

Фиксируют текущее поведение каждого типа REGISTRY на пути

    YAML → resolved element → build/zones → команды/data-* → MQTT allowed
    → ESP JSON (/api/screen/<имя>)

Производное поведение на этом этапе не меняется, поэтому проверка обязана
проходить и на pristine main, и на рабочей копии: она описывает то, что
есть, а не то, что планируется.

Блок check_switch_package (EL-2) фиксирует архитектуру пилотного пакета
elements/switch/: тот же класс в REGISTRY, prepare/zones не перенесены,
метаданные редактора едины, SVG data-* и ESP JSON прежние.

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


def check_switch_package(web, cfg):
    """EL-2: пилотный пакет elements/switch/.

    Архитектурная идентичность (тот же класс в REGISTRY, prepare/zones не
    перенесены, второго реестра нет), единые метаданные редактора, прежние
    состояния/команды, SVG data-* и ESP JSON.
    """
    import elements.switch as pkg
    from elements.switch import adapter as pkg_adapter
    from elements.switch import metadata as pkg_meta
    from wbpanel import assemble, commands, registry, tiles_basic, web_screen
    from wbpanel.editor_bindings import binding_fields, properties
    from wbpanel.registry import REGISTRY
    from wbpanel.state import state

    # --- архитектурная идентичность --------------------------------------
    assert REGISTRY["switch"] is tiles_basic.Switch
    assert list(REGISTRY) == [
        "switch", "scene", "scenes", "value", "header", "camera", "link",
        "light", "dimmer", "curtain", "roller", "thermostat", "chart",
        "forecast", "clock", "ac", "tv", "fancoil", "list", "leak",
        "valve", "agenda", "today"], \
        "набор и порядок ключей REGISTRY изменились"
    # prepare/zones принадлежат исходному классу и никуда не переехали
    assert "prepare" in tiles_basic.Switch.__dict__
    assert "zones" in tiles_basic.Switch.__dict__
    assert tiles_basic.Switch.prepare.__module__ == "wbpanel.tiles_basic"
    assert tiles_basic.Switch.zones.__module__ == "wbpanel.tiles_basic"
    # в пакете нет второй реализации prepare()/zones()
    for mod in (pkg, pkg_adapter, pkg_meta):
        with open(mod.__file__, encoding="utf-8") as fh:
            src = fh.read()
        assert "def prepare" not in src and "def zones" not in src, \
            "%s: в пакете не должно быть реализации prepare/zones" \
            % mod.__file__
    # пакет не регистрирует типов и не создаёт второй реестр
    assert not hasattr(pkg, "REGISTRY")
    assert len(REGISTRY) == len(CASES)
    # класс наполнен метаданными пакета, а не их копией
    assert tiles_basic.Switch.editor_bindings is pkg_meta.EDITOR_BINDINGS
    assert tiles_basic.Switch.editor_properties is pkg_meta.EDITOR_PROPERTIES
    assert tuple(tiles_basic.Switch.roles) == pkg_meta.ROLES == ("value",)
    assert pkg_meta.KIND == "switch"
    assert pkg_meta.SVG_TEMPLATE == "basic.tile_switch"
    assert pkg_meta.ESP["type"] == "switch"

    # --- метаданные и редактор -------------------------------------------
    props = properties({"type": "switch"})
    assert list(props) == [
        "room", "aliases", "title", "w", "h", "icon", "subtitle", "color", "show_status",
        "stale_after", "screen", "source", "service", "channel",
        "command_topic", "command_on", "command_off", "invert", "look",
        "badge", "on_text", "off_text"], \
        "порядок полей формы switch: %s" % list(props)
    for key, spec in [
            ("channel", ("Канал", "channel")),
            ("command_topic", ("Топик команды · Канал", "topic")),
            ("command_on", ("Команда включения", "text")),
            ("command_off", ("Команда выключения", "text")),
            ("invert", ("Инверсия", "boolean")),
            ("look", ("Оформление", "text")),
            ("badge", ("Метка", "text")),
            ("on_text", ("Подпись при включении", "text")),
            ("off_text", ("Подпись при выключении", "text"))]:
        assert props[key] == spec, "поле %s: %s != %s" % (key, props[key], spec)
    assert dict(tiles_basic.Switch.editor_bindings) == {
        "channel": "Канал состояния (устройство/канал)",
        "command_topic": "Топик команды (пусто — автоматически)"}
    assert binding_fields({"type": "switch"}) == {
        "channel": "Канал", "command_topic": "Топик команды · Канал",
        "service": "Служба Sprut.hub", "source": "Источник каналов"}

    # --- состояния и команды ----------------------------------------------
    # (известное/unknown/offline/invert/readonly/raw - в check_states;
    # здесь - привязка поведения к пакету и белый список)
    assert registry.channels_of({"type": "switch", "channel": "sw/K1"},
                                state) == {"sw/K1"}
    assert registry.writable_of({"type": "switch", "channel": "sw/K1"},
                                state) == {"/devices/sw/controls/K1/on"}
    built = registry.build({"type": "switch", "channel": "sw/K1"}, state)
    zone, = built["zones"]
    assert (zone.name, zone.area, zone.role) == ("toggle", "all", "value")
    assert zone.write == {"on": "1", "off": "0"}
    assert not registry.has_pad("switch"), "у switch не было и нет пульта"
    cmd, boxes = commands.build(built["zones"], built["bound"],
                                built["data"], built["pad"], 170, 170)
    assert cmd == {"topic": "/devices/sw/controls/K1/on", "on": "1",
                   "off": "0", "state": "1"}
    assert boxes == []   # зона all: прямоугольников внутри плитки нет

    # --- SVG: данные плитки и data-* ---------------------------------------
    panel = {"interactive": True, "theme": "graphite"}
    tile = assemble.build_tile({"type": "switch", "channel": "sw/K1"},
                               0, 0, 0, 170, 170, panel, state,
                               web.history, True)
    assert tile["kind"] == "switch" and tile["on"] is True
    attrs = commands.cmd_attrs(tile)
    for needle in ('data-kind="switch"',
                   'data-topic="/devices/sw/controls/K1/on"',
                   'data-on="1"', 'data-off="0"', 'data-state="1"'):
        assert needle in attrs, "в data-* нет %s: %s" % (needle, attrs)
    # look: classic - прежний значок без геометрии клавиши
    built = registry.build({"type": "switch", "channel": "sw/K1",
                            "look": "classic"}, state)
    assert built["data"]["key"] is None
    # подписи и метка
    built = registry.build({"type": "switch", "channel": "sw/K1",
                            "badge": "2кВт", "on_text": "Горит",
                            "off_text": "Погасла"}, state)
    assert built["data"]["status"] == "Горит"
    assert built["data"]["short"] == "2кВт"
    built = registry.build({"type": "switch", "channel": "sw/K2",
                            "on_text": "Горит", "off_text": "Погасла"}, state)
    assert built["data"]["status"] == "Погасла"
    # широкая клавиша: low_x подписи слева
    tile = assemble.build_tile({"type": "switch", "channel": "sw/K1", "w": 2},
                               0, 0, 0, 354, 170, panel, state,
                               web.history, True)
    assert tile["key"] and tile["key"]["kind"] == "wide"
    assert tile["low_x"] == tile["key"]["text_x"]

    # --- ESP JSON ------------------------------------------------------------
    config = dict(cfg.data)
    on = web_screen.screen_tile({"type": "switch", "channel": "sw/K1",
                                 "title": "Свет"}, 3, config)
    assert on == {"type": "switch", "title": "Свет", "w": 1,
                  "state": "/devices/sw/controls/K1",
                  "cmd": "/devices/sw/controls/K1/on"}, on
    off = web_screen.screen_tile({"type": "switch", "channel": "sw/K4",
                                  "title": "Розетка"}, 3, config)
    assert off == {"type": "switch", "title": "Розетка", "w": 1,
                   "state": "/devices/sw/controls/K4",
                   "cmd": "/devices/sw/controls/K4/on"}, off
    # invert появляется только при включённом conf["invert"]
    inv = web_screen.screen_tile({"type": "switch", "channel": "sw/K1",
                                  "invert": True}, 3, config)
    assert inv["invert"] is True
    assert "invert" not in on and "invert" not in off
    # без привязки состояния плитка на экран не уходит
    assert web_screen.screen_tile({"type": "switch", "title": "пустой"},
                                  3, config) is None
    # readonly: состояние есть, команды нет (прежнее поведение сохранено)
    state.meta["sw/K4"] = {"readonly": "true"}
    ro = web_screen.screen_tile({"type": "switch", "channel": "sw/K4"},
                                3, config)
    del state.meta["sw/K4"]
    assert ro is not None and ro["state"] == "/devices/sw/controls/K4"
    assert ro["cmd"] is None and "invert" not in ro
    print("ок: пакет elements/switch (EL-2) - идентичность, редактор, "
          "команды, SVG data-*, ESP JSON")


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
    # форма свойств schema 2/3 строится той же properties() от развёрнутого
    # определения - и потому совпадает с формой обычной плитки
    from wbpanel.editor_bindings import properties
    assert list(properties(ref)) == list(properties(
        {"type": "switch", "channel": "sw/K1"}))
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


def check_packages():
    import inspect
    import example_sensor
    from example_sensor.tile import ExampleSensor
    from wbpanel import registry, web_screen
    from wbpanel.state import state
    from tools.element_inventory import _template_dispatch

    macros = _template_dispatch()

    def validate(kind, cls):
        package = cls.element
        meta = package.metadata
        assert meta.KIND == kind and package.__name__.split(".")[-1] == kind
        assert isinstance(meta.ROLES, tuple) and cls.roles is meta.ROLES
        assert len(cls().schema()) == len(meta.ROLES), kind
        assert isinstance(meta.EDITOR_BINDINGS, dict) and cls.editor_bindings is meta.EDITOR_BINDINGS
        assert isinstance(meta.EDITOR_PROPERTIES, dict) and cls.editor_properties is meta.EDITOR_PROPERTIES
        for key, field in meta.EDITOR_PROPERTIES.items():
            assert isinstance(key, str) and isinstance(field, tuple) and len(field) >= 2, kind
            assert all(isinstance(v, str) and v for v in field[:2]), kind
        assert meta.SVG_TEMPLATE == macros.get(kind, "basic.tile_value"), kind
        assert isinstance(meta.ESP["skip_without_state"], bool)
        inspect.signature(package.adapter.esp_tile).bind(kind, {}, {}, "", 1, None)
        if kind in CASES:
            expected = CASES[kind]["esp"]
            assert meta.ESP["type"] == ({"skip": None, "stub": "info"}.get(expected, expected[0])), kind

    from wbpanel.contracts import describe
    for kind, cls in registry.REGISTRY.items():
        validate(kind, cls)
        spec = describe(cls)
        assert any(spec[k] for k in ("actions", "reads", "states", "series", "presentation")), kind
        if spec["presentation"]:
            assert not spec["actions"] and not spec["reads"]
    assert describe(registry.REGISTRY["clock"])["reads"] == ["get_forecast"]
    assert {"set_power", "set_brightness", "set_color_temperature"} <= set(
        describe(registry.REGISTRY["light"])["actions"])
    name = example_sensor.metadata.KIND
    assert name not in registry.REGISTRY
    validate(name, ExampleSensor)
    registry.tile(name)(ExampleSensor)
    try:
        conf = {"type": name, "channel": "msw/Temperature", "unit": "°C"}
        built = registry.build(conf, state)
        assert not built["zones"] and built["data"]["unit"] == "°C"
        result = web_screen.screen_tile(conf, 3)
        assert result["type"] == "sensor" and "cmd" not in result
        assert web_screen.screen_tile({"type": name}, 3) is None
    finally:
        del registry.REGISTRY[name]
    print("ок: схема пакетов и изолированный пример EL-4")


def main():
    web, _palette, cfg, _sent = env.setup(freeze_time=True, history=True)
    # камера в глобальном реестре - для SVG-плитки camera
    from wbpanel import cameras
    cfg.data["cameras"] = CAMERAS
    cameras.config = cfg

    check_packages()
    check_types(web, cfg)
    check_states(web)
    check_switch_package(web, cfg)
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
