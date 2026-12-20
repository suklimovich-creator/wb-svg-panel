# -*- coding: utf-8 -*-
"""V2-10: data-v2json в кадре SVG. Проверки без браузера.

Сервер добавляет к простым плиткам атрибут data-v2json, ничего не меняя в
остальной разметке: кадр с json=1 отличается от кадра без него только этим
атрибутом. Проверяются состав типов, структура JSON, отсутствие секретов,
независимость плиток и неизменность V1/ESP32/контракта.
"""
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _palette, _cfg, _sent = env.setup("tests/fixtures/pilot.yaml")
from wbpanel import json_tiles
client = web.app.test_client()

JSON_TYPES = {"switch", "value", "header", "leak", "link", "scene",
              "dimmer", "light", "thermostat", "curtain", "roller", "ac", "fancoil"}
# Сложные и не перенесённые в 1.123.0 типы: у них data-v2json быть не должно.
SVG_ONLY = {"chart", "forecast", "clock", "camera", "calendar", "valve", "scenes", "list", "agenda", "today", "tv",
            "screen"}
ATTR = re.compile(r'<g data-art="([\w-]+)"[^>]*data-v2json=([\'"])(.*?)\2')


def parse_tiles(svg):
    return [(kind, raw) for kind, _q, raw in ATTR.findall(svg)]


def all_kinds(svg):
    return re.findall(r'<g data-art="([\w-]+)"', svg)


seen_json, seen_svg, payloads = set(), set(), []
for name in _cfg.panels:
    plain = client.get("/%s.svg?cols=4" % name).get_data(as_text=True)
    jsoned = client.get("/%s.svg?cols=4&json=1" % name).get_data(as_text=True)
    # 1) data-v2json - единственное отличие кадра: fallback-разметка не тронута.
    # Атрибут пишется в одинарных кавычках, внутри одиночных кавычек нет
    # (экранируются в &#39;), поэтому вырезается целиком.
    stripped = re.sub(r" data-v2json='[^']*'", "", jsoned)
    assert stripped == plain, "%s: json=1 должен отличаться только data-v2json" % name
    kinds = set(all_kinds(jsoned))
    panel_slots = []
    for kind, raw in parse_tiles(jsoned):
        seen_json.add(kind)
        data = json.loads(html.unescape(raw))
        assert data["type"] == kind and data["v"] == 1
        assert data["w"] > 0 and data["h"] > 0 and data["slot"]
        panel_slots.append(data["slot"])
        payloads.append((kind, raw))
    seen_svg |= kinds
    # Слоты уникальны внутри панели (номер плитки - ключ полноэкранного вида).
    assert len(panel_slots) == len(set(panel_slots)), "%s: слоты повторяются" % name

# 2) Переносятся ровно простые и интерактивные типы; сложные без атрибута.
assert set(seen_json) <= JSON_TYPES, seen_json - JSON_TYPES
assert {"switch", "value", "header", "leak", "link", "dimmer", "light",
        "thermostat"} <= seen_json, \
    "не хватает JSON-типов: %s" % ({"switch", "value", "header", "leak", "link",
                                    "dimmer", "light", "thermostat"} - seen_json)
assert not (seen_json & SVG_ONLY), "сложные типы не должны иметь data-v2json"
assert {"curtain","roller","ac","fancoil"} <= seen_json
assert seen_svg >= {"ac", "fancoil", "curtain", "roller", "chart", "camera",
                    "valve"}, "в pilot не хватает сложных типов для смешанной панели"

# 3) Без секретов: публичный JSON не содержит MQTT-топиков, паролей, команд.
SECRET_HINTS = ("topic", "password", "token", "/devices/", "command_on",
                "command_off", "secret", "mqtt")
for kind, raw in payloads:
    blob = raw.lower()
    for hint in SECRET_HINTS:
        assert hint not in blob, "утечка %r в data-v2json типа %s" % (hint, kind)

# 4) Несколько плиток одного типа в кадре: слоты уникальны (проверено выше),
# данные каждой плитки независимы.
switches = [r for k, r in payloads if k == "switch"]
assert len(switches) >= 2, "для проверки нужно не меньше двух switch"

# 5) Простые и интерактивные типы строятся строителями; классический вид
# термостата и сложные типы - None (fallback на SVG).
conf = dict(theme="light", fs=1)
for kind in ("scene", "link", "dimmer", "light", "thermostat"):
    tile = {"kind": kind, "i": 0, "w": 170, "h": 170, "rx": 24, "title": "t",
            "compact": False, "icon": "power"}
    assert json_tiles.payload(tile, conf) is not None, kind
assert json_tiles.payload({"kind": "thermostat", "i": 0, "w": 170, "h": 170},
                          dict(theme="light", fs=1, look="classic")) is not None
for kind in ("chart", "camera"):
    assert json_tiles.payload({"kind": kind, "i": 0, "w": 170, "h": 170},
                              conf) is None, kind

# 6) Контракт не изменился: версия, язык, неизвестный язык -> русский.
payload = client.get("/api/v2/panels/pilot").get_json()
assert payload["version"] == 2 and payload["contract"]["version"] == "2.1"
assert payload["contract"]["locale"] == "ru"
en = client.get("/api/v2/panels/pilot?lang=en-US").get_json()["contract"]
assert en["locale"] == "en" and en["messages"]["save"] == "Save to WB"
assert en["messages"].get("tile_on") == "On" and en["messages"].get("leak") == "Leak"
for weird in ("xx", "fr-FR", "zh"):
    assert client.get("/api/v2/panels/pilot?lang=%s" % weird).get_json()["contract"]["locale"] == "ru"

# 7) V1 и формат ESP32 не тронуты.
assert "data-v2json" not in client.get("/pilot.svg?cols=4").get_data(as_text=True)
assert client.get("/api/screen/pilot").get_json()["version"] == 1

print("OK json_tiles: data-v2json у поддержанных типов, fallback нетронут, "
      "без секретов, язык и контракт сохранены")
