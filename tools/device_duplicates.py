#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Поиск дублей устройств в конфиге wb-svg-panel (без изменения YAML).

Читает config.yaml вместе с !include/!secret, библиотекой элементов
(schema 2/3/4), разделами и ссылками `from:` и находит плитки, которые читают
или пишут одни и те же каналы — вероятные дубли или конфликтующие
определения одного устройства. Инструмент только читает: ничего не пишет,
не запускает служб и не подключается к MQTT/сети.

    python3 tools/device_duplicates.py config.yaml
    python3 tools/device_duplicates.py config.yaml --format json
    python3 tools/device_duplicates.py config.yaml --show-channels

Поддержанные форматы конфига:
  * legacy — panels/…/tiles с инлайн-плитками (поля type/channel/…), без
    ключа `schema:`. Плитки читаются как есть.
  * schema 2 — библиотека `elements:` + размещения `{id, element}`.
  * schema 3 — то же, плюс инлайн-плитки без `element`.
  * schema 4 — комнаты и наследование в прямых размещениях.
  Во всех случаях раскрываются `!include`, `!secret`, `${имя}`, разделы
  `sections` и ссылки `from:` (с обрывом циклов).

Ограничения (см. DEV-1-REPORT.md):
  * Каналы и устройства в отчёте заменяются локальными псевдонимами
    (c1, d1, …), реальные топики не печатаются. Сопоставление — только по
    явному флагу --show-channels.
  * Тип плитки без `type:` и без `service:` считается `value`; с `service:`
    и без `type:` тип не угадывается (нет MQTT-метаданных), каналы собираются
    по полям channel*/command* как есть.
  * Раздел `water` используется через штатный реестр water.configure() —
    чтение из конфига, без файлов и сети.

Зависимости: только PyYAML (уже нужен панели). Модули wbpanel импортируются
настоящим импортом; тяжёлые зависимости (paho) подменяются заглушкой, как в
tools/element_inventory.py. Корень репозитория берётся из расположения
скрипта (tools/) или из --panel-root / $WB_SVG_PANEL_ROOT.
"""

import argparse
import json
import logging
import os
import re
import sys
import types as _types

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tools" else None

# Поля конфига, которые влияют на управление/показания устройства (требование 4).
# Оформление (title, w, h, icon, look, color, badge, подписи, координаты,
# порядок) сюда НЕ входит и при сравнении игнорируется.
FUNCTIONAL_FIELDS = (
    "invert", "inverted",
    "scale_min", "scale_max", "step",
    "temp_min", "temp_max", "target_min", "target_max", "range",
    "command_on", "command_off", "command_open", "command_close", "command_stop",
    "unit", "units", "digits", "precision", "points",
)

# Поля, которые у placement переносятся поверх библиотечного элемента (как в
# editor_model.resolve); остальное у размещения запрещено там же, но мы не
# валидируем — только объединяем.
PLACEMENT_FIELDS = ("w", "h", "title")


class InputError(Exception):
    """Ошибка входных данных: путь, YAML, версия schema."""


def silence_panel_logging():
    """Панель пишет в logging «wb-svg-panel»; диагностика молчит, чтобы
    stdout/stderr оставались чистыми (никаких каналов/секретов в логах)."""
    logger = logging.getLogger("wb-svg-panel")
    logger.addHandler(logging.NullHandler())
    logger.propagate = False
    logger.setLevel(logging.CRITICAL)


# --------------------------------------------------------------------------
#  Импорт пакета wbpanel (настоящий импорт + заглушка тяжёлых зависимостей)
# --------------------------------------------------------------------------

def _stub_paho():
    """paho нужен только чтобы импортировался state.py; в MQTT не ходим."""
    if "paho.mqtt.client" in sys.modules:
        return
    try:
        import paho.mqtt.client  # noqa: F401
    except ImportError:
        paho = _types.ModuleType("paho")
        mqtt = _types.ModuleType("paho.mqtt")
        client = _types.ModuleType("paho.mqtt.client")

        class _Client(object):
            def __init__(self, *a, **k):
                raise RuntimeError("paho подменён заглушкой: диагностика не ходит в MQTT")

        client.Client = _Client
        mqtt.client = client
        paho.mqtt = mqtt
        sys.modules["paho"] = paho
        sys.modules["paho.mqtt"] = mqtt
        sys.modules["paho.mqtt.client"] = client


def _load_panel(root):
    import importlib

    if root not in sys.path:
        sys.path.insert(0, root)
    _stub_paho()
    importlib.import_module("wbpanel.tiles")  # наполняет REGISTRY

    from wbpanel import editor_documents, editor_model, registry, sources, water
    from wbpanel.editor_documents import DocumentError

    return editor_documents, editor_model, registry, sources, water, DocumentError


# --------------------------------------------------------------------------
#  Канонизация значений (детерминированное сравнение)
# --------------------------------------------------------------------------

def canonical(value):
    """Хешируемая каноническая форма для сравнения без 1 == True и 1 == 1.0."""
    if isinstance(value, bool):
        return ("bool", "true" if value else "false")
    if isinstance(value, (int, float)):
        return ("num", repr(value))
    if isinstance(value, str):
        return ("str", value)
    if isinstance(value, (list, tuple)):
        return ("list", tuple(canonical(x) for x in value))
    if isinstance(value, dict):
        return ("dict", tuple(sorted((str(k), canonical(x)) for k, x in value.items())))
    if value is None:
        return ("none", None)
    return ("raw", repr(value))


# --------------------------------------------------------------------------
#  Разбор конфига
# --------------------------------------------------------------------------

def _from_names(value):
    """`from:` — имя панели или список имён (как в assemble._from_names)."""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v]
    return [str(value)]


def device_key(channel):
    """Устройство канала: Wiren Board `dev/ctl` -> `dev`; команда /devices/…/on
    разбирается обратно; чужой топик — сам топик как ключ (не угадываем)."""
    parts = channel.split("/")
    if (len(parts) == 6 and parts[:2] == ["", "devices"]
            and parts[3] == "controls" and parts[5] == "on"):
        return parts[2]
    if channel.count("/") == 1:
        return channel.split("/", 1)[0]
    return channel


def _tile_channels(conf, registry, sources):
    """Каналы плитки: управление (роли с записью + команды) и датчики
    (роли только чтения + дополнительные channels() типа).

    Идентичность устройства = управляющие каналы; датчики — общие входы,
    по ним плитки в один «дубль» не склеиваются (общий датчик двух
    термостатов — это частичное совпадение, а не дубль)."""
    kind = registry.resolve_type(conf, None)
    read, write, control, sensor, rolemap = set(), set(), set(), set(), {}
    cls = registry.REGISTRY.get(kind)
    if cls is None:
        # Неизвестный тип: собираем channel*/command* как есть, без угадывания.
        for key, value in conf.items():
            if not isinstance(value, str) or not value:
                continue
            if key == "channel" or key.startswith("channel_") or key == "service":
                read.add(value)
                sensor.add(value)
            if (key == "command_topic" or key.startswith("command_topic_")
                    or key.endswith("_topic")):
                write.add(value)
                control.add(value)
        return kind, read, write, control, sensor, rolemap

    try:
        expanded = cls.expand(conf)
    except Exception:
        expanded = conf
    obj = cls()
    try:
        bound = sources.bind(expanded, obj.schema(), None, obj)
    except Exception:
        bound = {}
    for role, b in bound.items():
        if b.key:
            read.add(b.key)
            rolemap.setdefault(role, {})["read"] = b.key
            (control if b.command else sensor).add(b.key)
        if b.command:
            write.add(b.command)
            control.add(b.command)
            rolemap.setdefault(role, {})["write"] = b.command
    try:
        extra = cls.channels(expanded) or ()
        for x in extra:
            if isinstance(x, str) and x not in read:
                read.add(x)
                sensor.add(x)
    except Exception:
        pass
    try:
        extra = cls.writes(expanded) or ()
        for x in extra:
            if isinstance(x, str):
                write.add(x)
                control.add(x)
    except Exception:
        pass
    return kind, read, write, control, sensor, rolemap


def _resolve_tile(item, elements, schema):
    """Объединение библиотечного элемента и placement (как editor_model.resolve),
    но без валидации: битая ссылка возвращается как ошибка, а не исключение."""
    ref = item.get("element")
    if schema in (2, 3, 4):
        inline = schema in (3, 4)
        if not inline or "element" in item:
            if not isinstance(ref, str) or ref not in elements:
                return None, ref, "broken-element"
            tile = dict(elements[ref])
            for field in PLACEMENT_FIELDS:
                if field in item:
                    tile[field] = item[field]
            return tile, ref, None
        tile = {k: v for k, v in item.items() if k != "id"}
        return tile, None, None
    return dict(item), None, None


def _collect(documents, data, editor_model):
    """Все прямые размещения плиток + битые ссылки + циклы `from:`."""
    placements = []
    broken_refs = []
    cycles = []

    schema = data.get("schema") if isinstance(data, dict) else None
    managed = type(schema) is int and schema in (2, 3, 4)
    panels = data.get("panels") if isinstance(data, dict) else {}
    if not isinstance(panels, dict):
        panels = {}
    elements = data.get("elements") if managed else {}
    if not isinstance(elements, dict):
        elements = {}

    if schema == 4:
        try:
            resolved, _ = editor_model.resolve(documents)
            elements = resolved.get("elements", {})
        except editor_model.DocumentError:
            pass  # Still report invalid and circular references.

    # Панель -> кто её импортирует через from:, и битые ссылки from.
    importers = {}
    for name, panel in panels.items():
        if not isinstance(panel, dict):
            continue
        for section in panel.get("sections", []) or []:
            if not isinstance(section, dict):
                continue
            for sub in _from_names(section.get("from")):
                importers.setdefault(sub, set()).add(name)
                if sub not in panels:
                    origin = documents.origins.get(("panels", name, "sections"))
                    broken_refs.append({
                        "kind": "from",
                        "panel": name,
                        "section": None,
                        "index": None,
                        "target": sub,
                        "id": None,
                        "file": origin.file if origin else None,
                        "path": "panels/%s/sections" % name,
                    })

    def reach(name):
        seen, stack = set(), [name]
        while stack:
            n = stack.pop()
            for imp in importers.get(n, ()):
                if imp not in seen:
                    seen.add(imp)
                    stack.append(imp)
        return seen

    def origin_of(logical_path):
        origin = documents.origins.get(logical_path)
        return origin.file if origin else None

    def add(item, panel_name, section_index, tile_index):
        if not isinstance(item, dict):
            return
        ref = item.get("element")
        stable_id = item.get("id")
        if stable_id is None and isinstance(ref, str):
            stable_id = editor_model.placement_id(panel_name, item, section_index)
        logical = ("panels", panel_name)
        if section_index is not None:
            logical += ("sections", section_index, "tiles", tile_index)
        else:
            logical += ("tiles", tile_index)
        if schema == 4:
            stable_id = getattr(documents, "placement_ids", {}).get(logical, stable_id)
        tile, ref, err = _resolve_tile(item, elements, schema)
        file_origin = origin_of(logical)
        # Откуда взят библиотечный элемент (после миграции элементы лежат в
        # elements.yaml, размещения — в panels.yaml; происхождение обоих нужно).
        element_origin = None
        if isinstance(ref, str):
            eo = documents.origins.get(("elements", ref))
            if eo is not None:
                element_origin = (eo.file, "/".join(map(str, eo.logical_path)))
        if err == "broken-element":
            broken_refs.append({
                "kind": "element",
                "panel": panel_name,
                "section": section_index,
                "index": tile_index,
                "element": ref,
                "id": stable_id,
                "file": file_origin,
                "path": "/".join(map(str, logical)),
            })
            return
        kind, read, write, control, sensor, rolemap = _tile_channels(tile, _REGISTRY, _SOURCES)
        props_raw = {k: tile[k] for k in FUNCTIONAL_FIELDS if k in tile}
        props = {k: canonical(v) for k, v in props_raw.items()}
        placements.append({
            "id": stable_id,
            "element": ref if isinstance(ref, str) else None,
            "element_origin": element_origin,
            "type": kind,
            "panel": panel_name,
            "section": section_index,
            "index": tile_index,
            "file": file_origin,
            "path": "/".join(map(str, logical)),
            "read": frozenset(read),
            "write": frozenset(write),
            "control": frozenset(control),
            "sensor": frozenset(sensor),
            "props": props,
            "props_raw": props_raw,
            "rolemap": rolemap,
        })

    for name, panel in panels.items():
        if not isinstance(panel, dict):
            continue
        for i, item in enumerate(panel.get("tiles", []) or []):
            add(item, name, None, i)
        sections = panel.get("sections", []) or []
        for si, section in enumerate(sections):
            if not isinstance(section, dict):
                continue
            for ti, item in enumerate(section.get("tiles", []) or []):
                add(item, name, si, ti)

    # Циклы from: A -> B -> A (обрыв при отрисовке, тут фиксируем).
    def detect_cycle(start):
        stack = [(start, [start])]
        while stack:
            node, trail = stack.pop()
            panel = panels.get(node)
            if not isinstance(panel, dict):
                continue
            for section in panel.get("sections", []) or []:
                if not isinstance(section, dict):
                    continue
                for sub in _from_names(section.get("from")):
                    if sub == start:
                        cycles.append(trail + [sub])
                    elif sub not in trail and sub in panels:
                        stack.append((sub, trail + [sub]))

    for name in panels:
        detect_cycle(name)

    for p in placements:
        p["imported_by"] = sorted(reach(p["panel"]) - {p["panel"]})

    return placements, broken_refs, cycles


# --------------------------------------------------------------------------
#  Анализ: группы по общим каналам, классификация пар
# --------------------------------------------------------------------------

def _diff(a, b):
    """Различия функциональных свойств (управление, тип, командные значения).
    Датчики в различие не входят — они дают частичное совпадение, а не конфликт."""
    out = []
    if a["type"] != b["type"]:
        out.append(("type", a["type"], b["type"]))
    if a["rolemap"] != b["rolemap"]:
        out.append(("roles", None, None))
    if a["sensor"] != b["sensor"]:
        out.append(("sensors", None, None))
    if a["control"] != b["control"]:
        out.append(("control", sorted(a["control"]), sorted(b["control"])))
    for key in sorted(set(a["props"]) | set(b["props"])):
        va, vb = a["props_raw"].get(key), b["props_raw"].get(key)
        if a["props"].get(key) != b["props"].get(key):
            out.append((key, va, vb))
    return out


def _sig_equal(a, b):
    return (a["type"] == b["type"] and a["control"] == b["control"]
            and a["props"] == b["props"] and a["rolemap"] == b["rolemap"] and a["sensor"] == b["sensor"])


def _relate(a, b):
    """Пара внутри управляющего кластера: общий канал управления."""
    shared = a["control"] & b["control"]
    if not shared:
        return None
    if _sig_equal(a, b):
        if a["element"] is not None and a["element"] == b["element"]:
            verdict = "repeated"
        else:
            verdict = "duplicate"
        diffs = []
    else:
        verdict = "conflict"
        diffs = _diff(a, b)
    return {"a": a["id"], "b": b["id"], "verdict": verdict, "diffs": diffs,
            "shared": shared}


_SEVERITY = {"conflict": 3, "duplicate": 2, "partial": 1, "repeated": 0}


def _analyze(placements):
    from collections import defaultdict

    control_index = defaultdict(list)
    sensor_index = defaultdict(list)
    for p in placements:
        for ch in p["control"]:
            control_index[ch].append(p)
        for ch in p["sensor"]:
            sensor_index[ch].append(p)

    # Union-find по общим каналам управления: кластер = одно вероятное устройство.
    # Ключ — уникальный путь размещения (id в legacy может быть пустым/повторяться).
    keys = [p["path"] for p in placements]
    parent = {k: k for k in keys}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[rx] = ry

    for p in placements:
        for ch in p["control"]:
            for q in control_index[ch]:
                union(p["path"], q["path"])

    clusters = defaultdict(list)
    for p in placements:
        clusters[find(p["path"])].append(p)

    groups = []
    control_pairs = set()   # пары, уже связанные управлением
    for members in clusters.values():
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda p: (p["panel"], p["path"]))
        relations = []
        shared_channels = set()
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                rel = _relate(a, b)
                if rel:
                    shared_channels |= rel["shared"]
                    relations.append(rel)
                    control_pairs.add(frozenset((a["path"], b["path"])))
        if not relations:
            continue
        verdict = max((_SEVERITY[r["verdict"]] for r in relations), default=0)
        verdict = next(k for k, v in _SEVERITY.items() if v == verdict)
        devices = sorted({device_key(ch) for ch in shared_channels})
        locations = sorted({(p["panel"], p["section"]) for p in members})
        groups.append({
            "verdict": verdict,
            "channels": sorted(shared_channels),
            "devices": devices,
            "cross_room": len(locations) > 1,
            "members": members,
            "relations": relations,
        })

    # Частичные совпадения: общий датчик, разные (непустые) управления.
    partials = []
    for channel, readers in sorted(sensor_index.items()):
        involved = [p for p in readers if p["control"]]
        if len(involved) < 2:
            continue
        involved = sorted(involved, key=lambda p: (p["panel"], p["path"]))
        pairs = []
        for i, a in enumerate(involved):
            for b in involved[i + 1:]:
                pair = frozenset((a["path"], b["path"]))
                if pair in control_pairs:
                    continue
                if a["control"] & b["control"]:
                    continue
                pairs.append({"a": a["id"], "b": b["id"], "verdict": "partial",
                              "diffs": _diff(a, b), "shared": {channel}})
        if pairs:
            partials.append({
                "verdict": "partial",
                "channels": [channel],
                "devices": sorted({device_key(ch) for ch in {channel}}),
                "cross_room": len({(p["panel"], p["section"]) for p in involved}) > 1,
                "members": involved,
                "relations": pairs,
            })

    # Сортировка групп детерминированно.
    groups.sort(key=lambda g: (
        -_SEVERITY[g["verdict"]],
        g["channels"][0] if g["channels"] else "",
        g["members"][0]["path"],
    ))
    partials.sort(key=lambda g: (g["channels"][0], g["members"][0]["path"]))
    return groups, partials


# --------------------------------------------------------------------------
#  Псевдонимы и отрисовка
# --------------------------------------------------------------------------

class Aliaser(object):
    def __init__(self, channels=(), devices=()):
        self.ch = {s: "c%d" % (i + 1) for i, s in enumerate(sorted(set(channels)))}
        self.dev = {s: "d%d" % (i + 1) for i, s in enumerate(sorted(set(devices)))}

    def channel(self, s):
        return self.ch.get(s, "?")

    def device(self, s):
        return self.dev.get(s, "?")


def _relative(file_origin, base_dir):
    if not file_origin:
        return None
    try:
        return os.path.relpath(str(file_origin), base_dir)
    except ValueError:
        return str(file_origin)


def _section_label(panels, name, index):
    panel = panels.get(name) if isinstance(panels, dict) else None
    if not isinstance(panel, dict):
        return None
    sections = panel.get("sections", []) or []
    if index is None or index >= len(sections):
        return None
    section = sections[index]
    if not isinstance(section, dict):
        return None
    return section.get("title") or section.get("key") or ("#" + str(index))


def build_report(config_path, documents, data, placements, broken_refs, cycles,
                 groups, partials, editor_model, registry, show_channels=False):
    base_dir = os.path.dirname(os.path.abspath(config_path))
    schema = data.get("schema") if isinstance(data, dict) else None
    panels = data.get("panels") if isinstance(data, dict) else {}

    all_channels = []
    for p in placements:
        all_channels.extend(p["read"])
        all_channels.extend(p["write"])
    all_devices = [device_key(ch) for ch in all_channels]
    aliaser = Aliaser(all_channels, all_devices)

    unknown = [p for p in placements if registry.REGISTRY.get(p["type"]) is None]
    sections_count = sum(
        len([s for s in (p.get("sections") or []) if isinstance(s, dict)])
        for p in panels.values() if isinstance(p, dict))

    summary = {
        "panels": len([p for p in panels.values() if isinstance(p, dict)]),
        "sections": sections_count,
        "placements": len(placements),
        "devices": len(aliaser.dev),
        "channels": len(aliaser.ch),
        "groups": len(groups),
        "repeated": sum(1 for g in groups if g["verdict"] == "repeated"),
        "duplicates": sum(1 for g in groups if g["verdict"] == "duplicate"),
        "conflicts": sum(1 for g in groups if g["verdict"] == "conflict"),
        "partial": len(partials),
        "broken_refs": len(broken_refs),
        "cycles": len(cycles),
        "unknown_types": len(unknown),
    }

    def placement_view(p):
        eo = p.get("element_origin")
        return {
            "id": p["id"],
            "element": p["element"],
            "element_file": _relative(eo[0], base_dir) if eo else None,
            "element_path": eo[1] if eo else None,
            "type": p["type"],
            "panel": p["panel"],
            "section": _section_label(panels, p["panel"], p["section"]),
            "index": p["index"],
            "file": _relative(p["file"], base_dir),
            "path": p["path"],
            "read": [aliaser.channel(ch) for ch in sorted(p["read"])],
            "write": [aliaser.channel(ch) for ch in sorted(p["write"])],
            "devices": [aliaser.device(device_key(ch)) for ch in sorted(p["read"])],
            "imported_by": p["imported_by"],
        }

    def diff_view(diffs):
        out = []
        for name, a, b in diffs:
            if name == "control":
                a = [aliaser.channel(ch) for ch in a]
                b = [aliaser.channel(ch) for ch in b]
            out.append([name, a, b])
        return out

    def group_view(g):
        return {
            "verdict": g["verdict"],
            "devices": [aliaser.device(d) for d in g["devices"]],
            "channels": [aliaser.channel(ch) for ch in g["channels"]],
            "cross_room": g["cross_room"],
            "placements": [placement_view(p) for p in g["members"]],
            "relations": [{
                "a": r["a"],
                "b": r["b"],
                "verdict": r["verdict"],
                "shared": [aliaser.channel(ch) for ch in sorted(r["shared"])],
                "diffs": diff_view(r["diffs"]),
            } for r in sorted(g["relations"],
                              key=lambda r: (r["a"] or "", r["b"] or ""))],
        }

    report = {
        "config": config_path,
        "schema": schema,
        "summary": summary,
        "placements": [placement_view(p) for p in
                       sorted(placements, key=lambda p: (p["panel"], p["path"]))],
        "groups": [group_view(g) for g in groups],
        "partials": [group_view(g) for g in partials],
        "broken_refs": [{
            **{k: v for k, v in br.items() if k != "file"},
            "file": _relative(br["file"], base_dir),
        } for br in broken_refs],
        "cycles": cycles,
        "unknown_types": [{
            "id": p["id"], "type": p["type"], "panel": p["panel"],
            "file": _relative(p["file"], base_dir), "path": p["path"],
        } for p in unknown],
    }
    if show_channels:
        report["channel_map"] = {alias: channel
                                 for channel, alias in sorted(aliaser.ch.items(),
                                                              key=lambda kv: kv[1])}
        report["device_map"] = {alias: device
                                for device, alias in sorted(aliaser.dev.items(),
                                                            key=lambda kv: kv[1])}
    return report


def _show(v):
    if v is None:
        return "нет"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_show(x) for x in v) + "]"
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return repr(v)


def _fmt_diff(name, a, b):
    if name == "type":
        return "тип: %s ≠ %s" % (_show(a), _show(b))
    if name == "control":
        return "управление: {%s} ≠ {%s}" % (", ".join(map(str, a)), ", ".join(map(str, b)))
    return "%s: %s ≠ %s" % (name, _show(a), _show(b))


_VERDICT_RU = {
    "repeated": "повторное размещение одного определения",
    "duplicate": "дубль: разные определения, одинаковое управление",
    "conflict": "конфликт: один канал, несовместимые свойства",
    "partial": "частичное совпадение: общий канал чтения",
}


def render_text(report):
    lines = []
    s = report["summary"]
    lines.append("wb-svg-panel: поиск дублей устройств")
    lines.append("конфиг: %s" % report["config"])
    lines.append("схема: %s" % ("legacy" if report["schema"] is None else report["schema"]))
    lines.append("")
    lines.append("Сводка")
    lines.append("  панелей: %d, разделов: %d, размещений: %d" %
                 (s["panels"], s["sections"], s["placements"]))
    lines.append("  устройств: %d, каналов: %d" % (s["devices"], s["channels"]))
    lines.append("  групп с общими каналами: %d" % s["groups"])
    lines.append("    повторных размещений: %d" % s["repeated"])
    lines.append("    дублей: %d" % s["duplicates"])
    lines.append("    конфликтов: %d" % s["conflicts"])
    lines.append("    частичных совпадений: %d" % s["partial"])
    lines.append("  битых ссылок: %d, циклов from: %d, неизвестных типов: %d" %
                 (s["broken_refs"], s["cycles"], s["unknown_types"]))
    if (s["groups"] == 0 and s["partial"] == 0 and s["broken_refs"] == 0
            and s["cycles"] == 0 and s["unknown_types"] == 0):
        lines.append("")
        lines.append("Дублей не найдено.")
        return "\n".join(lines)

    def group_lines(g):
        lines.append("")
        lines.append("[%s] устройства %s (каналы: %s)" % (
            g["verdict"], ", ".join(g["devices"]) or "-",
            ", ".join(g["channels"]) or "-"))
        lines.append("  %s" % _VERDICT_RU[g["verdict"]])
        if g.get("cross_room") and g["verdict"] != "repeated":
            lines.append("  разные комнаты/места — проверьте вручную")
        for p in g["placements"]:
            where = p["panel"]
            if p["section"]:
                where += " / " + str(p["section"])
            extra = ""
            if p["element"]:
                extra = " · element %s" % p["element"]
                if p.get("element_file") and p["element_file"] != p["file"]:
                    extra += " [%s]" % p["element_file"]
            elif p["type"] not in ("value", None):
                extra = " · inline %s" % p["type"]
            via = (" · импорт: " + ", ".join(p["imported_by"])) if p["imported_by"] else ""
            lines.append("  - %s (%s) [%s] %s%s%s" % (
                p["id"] or "без id", p["type"], p["file"] or "?", where, extra, via))
        for r in g["relations"]:
            if r["verdict"] in ("repeated", "duplicate"):
                lines.append("    %s = %s: %s" % (
                    r["a"], r["b"], _VERDICT_RU[r["verdict"]]))
            else:
                lines.append("    %s ≠ %s (%s): %s" % (
                    r["a"], r["b"], _VERDICT_RU[r["verdict"]],
                    "; ".join(_fmt_diff(n, a, b) for n, a, b in r["diffs"])))

    if report["groups"]:
        lines.append("")
        lines.append("Группы")
        for g in report["groups"]:
            group_lines(g)
    if report["partials"]:
        lines.append("")
        lines.append("Частичные совпадения (общий датчик)")
        for g in report["partials"]:
            group_lines(g)
    if report["broken_refs"]:
        lines.append("")
        lines.append("Битые ссылки")
        for br in report["broken_refs"]:
            if br.get("kind") == "from":
                lines.append("  - from %r на панели %s (file %s)" %
                             (br["target"], br["panel"], br["file"]))
            else:
                lines.append("  - element %r на панели %s (file %s)" %
                             (br["element"], br["panel"], br["file"]))
    if report["cycles"]:
        lines.append("")
        lines.append("Циклы from")
        for c in report["cycles"]:
            lines.append("  - %s" % " → ".join(map(str, c)))
    if report["unknown_types"]:
        lines.append("")
        lines.append("Неизвестные типы")
        for u in report["unknown_types"]:
            lines.append("  - %r на панели %s (file %s)" % (u["type"], u["panel"], u["file"]))
    if report.get("channel_map"):
        lines.append("")
        lines.append("Соответствие каналов (--show-channels)")
        for alias, channel in sorted(report["channel_map"].items()):
            lines.append("  %s = %s" % (alias, channel))
        for alias, device in sorted(report.get("device_map", {}).items()):
            lines.append("  %s = %s" % (alias, device))
    return "\n".join(lines)


def _safe_message(exc, config_path):
    """Сообщение об ошибке без секретов/топиков/полного YAML."""
    return "%s: %s" % (os.path.basename(config_path), exc)


# --------------------------------------------------------------------------
#  Точка входа
# --------------------------------------------------------------------------

def web_report(report, documents, placements, clusters):
    """Only placement identifiers and counts, never channels or config values."""
    from types import SimpleNamespace
    from wbpanel.editor_service import SecretPolicy
    policy = SecretPolicy(SimpleNamespace(documents=documents))
    aliases = {}

    def identifier(value):
        if value is None:
            return None
        value = str(value)
        if not re.fullmatch(r"[\w.-]{1,96}", value) or policy.contains(value):
            return aliases.setdefault(value, "#%d" % (len(aliases) + 1))
        return value

    def group(g):
        # Only field names, never the values (commands may contain secrets).
        fields = {diff[0] for pair in g["relations"] for diff in pair["diffs"]}
        library = documents.data.get("elements") or {}
        definitions = [library[p["element"]] for p in g["placements"]
                       if p["element"] in library and isinstance(library[p["element"]], dict)]
        if len(definitions) > 1:
            for field in ("title", "w", "h"):
                if any(d.get(field) != definitions[0].get(field) for d in definitions[1:]):
                    fields.add(field)
        return {"verdict": g["verdict"], "differences": sorted(fields), "placements": [
            {"panel": identifier(p["panel"]), "element": identifier(p["element"]),
             "type": identifier(p["type"]), "position": p["index"] + 1,
             "section": identifier(p["section"])}
            for p in g["placements"]]}

    result = {"schema": report["schema"], "summary": report["summary"],
              "groups": [group(g) for g in report["groups"] + report["partials"]]}
    from wbpanel.merge_plan import build
    result["plan"] = build(documents, placements, clusters,
                           any(report["summary"][k] for k in ("cycles", "broken_refs", "unknown_types")), policy)
    if report["schema"] == 4:
        from wbpanel.editor_model import resolve
        from wbpanel.editor_documents import DocumentError
        try:
            resolve(documents)
        except DocumentError:
            # Keep diagnostics for broken references and cycles available.
            result["room_error"] = True
        else:
            issues = []
            for path, binding in documents.room_bindings.items():
                if not binding.issue:
                    continue
                library = path[0] == "elements"
                obj = documents.data_at(path)
                if obj.get("type") in ("header", "link"):
                    continue
                issues.append({"reason": binding.issue,
                               "element": identifier(path[1] if library else obj.get("id")),
                               "panel": None if library else identifier(path[1]),
                               "rooms": [identifier(r) for r in binding.candidates]})
            result["room_issues"] = issues
    return result


def run(argv):
    parser = argparse.ArgumentParser(
        prog="device_duplicates.py",
        description="Поиск дублей устройств в конфиге wb-svg-panel (только чтение).")
    parser.add_argument("config", nargs="?", help="путь к config.yaml")
    parser.add_argument("--format", choices=("text", "json", "web"), default="text",
                        help="формат отчёта (по умолчанию text)")
    parser.add_argument("--panel-root", default=None,
                        help="корень репозитория с пакетом wbpanel")
    parser.add_argument("--show-channels", action="store_true",
                        help="показать соответствие псевдонимов реальным каналам")
    args = parser.parse_args(argv)

    if not args.config:
        parser.print_help(sys.stderr)
        return 2

    root = args.panel_root or os.environ.get("WB_SVG_PANEL_ROOT") or DEFAULT_ROOT
    if not root:
        print("не найден корень репозитория: укажите --panel-root",
              file=sys.stderr)
        return 1

    silence_panel_logging()

    try:
        (editor_documents, editor_model, registry, sources, water,
         DocumentError) = _load_panel(root)
    except ImportError as exc:
        print("не удалось импортировать wbpanel из %s: %s" % (root, exc),
              file=sys.stderr)
        return 1
    except Exception as exc:
        print("ошибка импорта wbpanel: %s" % exc, file=sys.stderr)
        return 1

    global _REGISTRY, _SOURCES
    _REGISTRY, _SOURCES = registry, sources

    try:
        documents = editor_documents.Documents(args.config)
    except DocumentError as exc:
        print(_safe_message(exc, args.config), file=sys.stderr)
        return 1
    except OSError as exc:
        print("не удалось прочитать %s" % args.config, file=sys.stderr)
        return 1

    data = documents.data
    if not isinstance(data, dict):
        print(_safe_message("ожидался словарь конфигурации", args.config),
              file=sys.stderr)
        return 1
    schema = data.get("schema")
    if schema is not None and (type(schema) is not int or schema not in (2, 3, 4)):
        print(_safe_message("неподдерживаемая версия schema: %r" % (schema,),
                            args.config), file=sys.stderr)
        return 1

    # Раздел water — через штатный реестр (чистое чтение из конфига).
    try:
        water.water.configure(data)
    except Exception:
        pass

    try:
        placements, broken_refs, cycles = _collect(documents, data, editor_model)
        groups, partials = _analyze(placements)
        report = build_report(args.config, documents, data, placements,
                              broken_refs, cycles, groups, partials,
                              editor_model, registry, show_channels=args.show_channels)
    except Exception as exc:
        print("не удалось проанализировать конфиг: %s" % exc, file=sys.stderr)
        return 1

    if args.format == "web":
        report = web_report(report, documents, placements, groups)
    if args.format in ("json", "web"):
        sys.stdout.write(json.dumps(report, ensure_ascii=False, sort_keys=True) + "\n")
    else:
        sys.stdout.write(render_text(report) + "\n")
    return 0


def main():
    sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
