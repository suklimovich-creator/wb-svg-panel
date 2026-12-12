#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Детерминированная инвентаризация типов элементов панели (этап EL-1).

Собирает факты о всех типах REGISTRY по настоящему импорту пакета (не по
ручной копии списка): класс, файл, наследование, локальные и унаследованные
методы, роли с фактическими именами полей конфига и команд, признаки
reads/quiet, редакторские метаданные, зоны нажатий (по AST исходников с
пометкой вычисляемых мест), поддержку ESP JSON (по веткам
web_screen.screen_tile, а для типов с пакетом elements/<тип>/ - по его
метаданным) и SVG-представление (по диспетчеру panel.svg.j2). Пакеты
elements/<тип>/ (EL-2) отражаются в отчёте полем package; это отчёт о
существующих файлах, а не сканирование для исполнения.

Инструмент НЕ является источником исполняемых правил: он только читает
существующий код. MQTT, сеть, HTTP-сервер и фоновые задачи не запускаются;
тяжёлые зависимости (flask, paho, PIL) при необходимости подменяются
заглушками - для импорта модулей плиток они не нужны.

    python3 tools/element_inventory.py              # сводка в stdout
    python3 tools/element_inventory.py --json PATH  # машинный отчёт
    python3 tools/element_inventory.py --check-doc docs/ELEMENTS_INVENTORY.md

Режим --check-doc проверяет, что в документе упомянут каждый тип REGISTRY
(в таблице встречается имя типа в обратных кавычках): новый тип без строки в
инвентаризации роняет проверку, молча забыть его нельзя.
"""

import argparse
import ast
import importlib
import json
import os
import re
import sys
import types as _types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WBPANEL = os.path.join(ROOT, "wbpanel")

#: Методы контракта Tile: для каждого фиксируем, где он объявлен
#: (локально или унаследован) и переопределён ли вообще.
CONTRACT_METHODS = ("prepare", "zones", "pad", "check", "expand",
                    "channels", "writes")

#: Классовые атрибуты, которые входят в отчёт.
CLASS_ATTRS = ("roles", "reads", "quiet", "template", "fields", "commands",
               "editor_bindings", "editor_properties")


def _stub_heavy():
    """Заглушки зависимостей, нужных только для импорта wbpanel.*.

    Импорт модулей плиток тянет state.py (paho). Сервисы при импорте не
    запускаются; подменяем только то, без чего import не отработает.
    """
    if "paho.mqtt.client" not in sys.modules:
        try:
            import paho.mqtt.client  # noqa: F401
        except ImportError:
            paho = _types.ModuleType("paho")
            mqtt = _types.ModuleType("paho.mqtt")
            client = _types.ModuleType("paho.mqtt.client")

            class _Client(object):
                def __init__(self, *a, **k):
                    raise RuntimeError("paho подменён заглушкой: "
                                       "инвентаризатор не ходит в MQTT")

            client.Client = _Client
            mqtt.client = client
            paho.mqtt = mqtt
            sys.modules["paho"] = paho
            sys.modules["paho.mqtt"] = mqtt
            sys.modules["paho.mqtt.client"] = client
    if "yaml" not in sys.modules:
        try:
            import yaml  # noqa: F401
        except ImportError:
            yaml = _types.ModuleType("yaml")

            # Импорт palette читает встроенные темы; пустой документ темы
            # безопаснее исключения: нам нужен только реестр типов.
            yaml.safe_load = lambda *a, **k: {}
            sys.modules["yaml"] = yaml


def _const(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        vals = [_const(e) for e in node.elts]
        if all(v is not None for v in vals):
            return list(vals)
    return None


def _module_trees():
    """AST всех модулей wbpanel: {имя модуля: tree}."""
    trees = {}
    for name in os.listdir(WBPANEL):
        if name.endswith(".py"):
            path = os.path.join(WBPANEL, name)
            with open(path, encoding="utf-8") as fh:
                trees[name[:-3]] = ast.parse(fh.read(), filename=name)
    return trees


def _class_def(tree, cls_name):
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            return node
    return None


def _zone_args(call):
    names = ("name", "area", "role", "write", "pad", "topic", "state")
    pos = list(call.args)
    kw = {k.arg: k.value for k in call.keywords if k.arg}
    out = {}
    for i, n in enumerate(names):
        if n in kw:
            out[n] = kw[n]
        elif i < len(pos):
            out[n] = pos[i]
    return out


def _zone_value(node):
    v = _const(node)
    if v is not None:
        return v
    if isinstance(node, ast.Dict):
        out = {}
        for k, val in zip(node.keys, node.values):
            key = _const(k)
            if key is None:
                return "<expr>"
            out[str(key)] = _const(val)
            if out[str(key)] is None:
                out[str(key)] = "<expr>"
        return out
    return "<expr>"


def _extract_zones(cls_node):
    """Zone(...) из метода zones() класса: статические литералы и <expr>."""
    method = next((m for m in cls_node.body
                   if isinstance(m, ast.FunctionDef) and m.name == "zones"),
                  None)
    if method is None:
        return None
    out = []
    for call in ast.walk(method):
        if not (isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "Zone"):
            continue
        args = _zone_args(call)
        name = _const(args.get("name"))
        if not isinstance(name, str):
            out.append({"name": "<dynamic>", "note": "имя зоны вычисляется"})
            continue
        entry = {"name": name}
        for key in ("area", "role", "pad", "topic"):
            v = _const(args.get(key))
            if isinstance(v, str):
                entry[key] = v
            elif key in args and args.get(key) is not None:
                entry[key] = "<expr>"
        if "write" in args:
            entry["write"] = _zone_value(args["write"])
        if "state" in args:
            entry["state"] = _zone_value(args["state"])
        out.append(entry)
    return out


def _screen_kinds(trees):
    """Какие типы обрабатывает web_screen.screen_tile и что им отвечает.

    Разбор по AST: ветки `kind == "..."` / `kind in (...)`. Возвращает
    {тип: {"handled": True, "returns": [...], "may_skip": bool}},
    где returns - литералы поля "type" результата либо ["info"] для ветки,
    которая возвращает только заглушку _info.
    """
    tree = trees.get("web_screen")
    if tree is None:
        return {}
    func = next((n for n in tree.body
                 if isinstance(n, ast.FunctionDef) and n.name == "screen_tile"),
                None)
    if func is None:
        return {}
    branches = {}
    for node in func.body:
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if not (isinstance(test, ast.Compare)
                and isinstance(test.left, ast.Name) and test.left.id == "kind"):
            continue
        kinds = set()
        for comp in test.comparators:
            v = _const(comp)
            if isinstance(v, str):
                kinds.add(v)
            elif isinstance(v, list):
                kinds.update(x for x in v if isinstance(x, str))
        if not kinds:
            continue
        found = set()
        helpers = set()
        info_pad = False
        for sub in ast.walk(node):
            if isinstance(sub, ast.Dict):
                for k2, v2 in zip(sub.keys, sub.values):
                    if _const(k2) != "type":
                        continue
                    v = _const(v2)
                    if isinstance(v, str):
                        found.add(v)
                    elif isinstance(v2, ast.IfExp):
                        # {"type": "clock" if kind == "clock" else "weather"}
                        for side in (v2.body, v2.orelse):
                            s = _const(side)
                            if isinstance(s, str):
                                found.add(s)
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                if sub.func.id == "_info":
                    # _info(..., pad=pad) - это представление info с пультом,
                    # а не пустая заглушка: pad вычисляется веткой.
                    for kw in sub.keywords:
                        if kw.arg == "pad" and not (
                                isinstance(kw.value, ast.Constant)
                                and kw.value.value is None):
                            info_pad = True
                elif sub.func.id.startswith("_"):
                    helpers.add(sub.func.id)
        returns_none = any(
            isinstance(s, ast.Return) and s.value is not None
            and isinstance(s.value, ast.Constant) and s.value.value is None
            for s in ast.walk(node))
        returns_info = any(
            isinstance(s, ast.Return) and isinstance(s.value, ast.Call)
            and getattr(s.value.func, "id", "") == "_info"
            for s in ast.walk(node))
        for k in sorted(kinds):
            returns = sorted(found)
            if not returns and returns_info:
                returns = ["info+pad" if info_pad else "info"]
            branches[k] = {
                "handled": True,
                "returns": returns,
                "helpers": sorted(h for h in helpers if h not in ("_info",)),
                "may_skip": returns_none,
            }
    return branches


def _editor_fields(trees):
    """Ключи FIELDS из editor_tile_fields.py (типы с формой свойств)."""
    tree = trees.get("editor_tile_fields")
    if tree is None:
        return set()
    for node in tree.body:
        if (isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "FIELDS"
                        for t in node.targets)
                and isinstance(node.value, ast.Dict)):
            return {k.value for k in node.value.keys
                    if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return set()


def _element_packages():
    """Каталоги elements/<тип>/ (EL-2): {тип: [файлы .py]}.

    Отчёт о существующих пакетах, а не механизм загрузки: исполняемая
    правда по-прежнему в REGISTRY и классах wbpanel.
    """
    base = os.path.join(ROOT, "elements")
    out = {}
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name)
            if os.path.isdir(path):
                out[name] = sorted(f for f in os.listdir(path)
                                   if f.endswith(".py"))
    return out


def _template_dispatch():
    """Какой макрос рисует тип: диспетчер t.kind в panel.svg.j2."""
    path = os.path.join(ROOT, "templates", "panel.svg.j2")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    out = {}
    for kind, macro in re.findall(
            r"t\.kind == '(\w+)'\s*%\}\{\{ (\w+\.\w+)\(", text):
        out[kind] = macro
    # Ветки с условием внутри строки: tv рисуется tile_tv либо tile_switch
    # по t.tvk - одной подстановкой это не ловится.
    for kind, rest in re.findall(
            r"t\.kind == '(\w+)'\s*%\}(.*)", text):
        if kind in out:
            continue
        macros = re.findall(r"\{\{ (\w+\.\w+)\(", rest)
        if macros:
            out[kind] = " / ".join(macros)
    return out


def inventory():
    _stub_heavy()
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    importlib.import_module("wbpanel.tiles")   # наполняет REGISTRY
    from wbpanel.registry import REGISTRY, Tile

    trees = _module_trees()
    screen = _screen_kinds(trees)
    editor = _editor_fields(trees)
    templates = _template_dispatch()
    packages = _element_packages()

    types = []
    for kind in sorted(REGISTRY):
        cls = REGISTRY[kind]
        module = cls.__module__.rsplit(".", 1)[-1]
        entry = {
            "name": kind,
            "class": cls.__name__,
            "file": "wbpanel/%s.py" % module,
            "base": cls.__bases__[0].__name__ if cls.__bases__ else None,
            "mro": [c.__name__ for c in cls.__mro__
                    if c not in (cls, object)],
            "roles": list(getattr(cls, "roles", ())),
            "reads": bool(getattr(cls, "reads", True)),
            "quiet": bool(getattr(cls, "quiet", False)),
            "bindings": [],
            "editor": {
                "bindings": dict(getattr(cls, "editor_bindings", {}) or {}),
                "properties": bool(getattr(cls, "editor_properties", None)),
                "fields_form": kind in editor,
            },
            "template_macro": templates.get(kind,
                                            "basic.tile_value (по умолчанию)"),
            "esp": screen.get(kind, {"handled": False}),
            "zones": None,
            "methods": {},
        }
        # Пакет элемента (EL-2): файлы и ESP-описание из его метаданных.
        # Ветка screen_tile у такого типа делегирует адаптеру пакета, и
        # состав ESP JSON виден из elements/<тип>/metadata.py, а не из AST.
        if kind in packages:
            entry["package"] = {"dir": "elements/%s" % kind,
                                "files": packages[kind]}
            meta = importlib.import_module("elements.%s.metadata" % kind)
            esp_meta = getattr(meta, "ESP", None) or {}
            if esp_meta.get("type"):
                entry["esp"] = {
                    "handled": True,
                    "returns": [esp_meta["type"]],
                    "adapter": "elements/%s/adapter.py" % kind,
                    "may_skip": bool(esp_meta.get("skip_without_state")),
                }
        obj = cls()
        for role in obj.schema():
            entry["bindings"].append({
                "role": role.name,
                "field": obj.field_of(role),
                "command_field": obj.command_of(role),
                "writable": bool(role.writable),
                "required": bool(role.required),
                "numeric": bool(role.numeric),
            })
        # Методы контракта: локальные против унаследованных.
        for meth in CONTRACT_METHODS:
            owner = next((c for c in cls.__mro__ if meth in c.__dict__), None)
            if owner is None or getattr(owner, meth) is getattr(Tile, meth, None):
                entry["methods"][meth] = "default"
            elif owner is cls:
                entry["methods"][meth] = "local"
            else:
                entry["methods"][meth] = "inherited:%s" % owner.__name__
        # Зоны: по AST того класса MRO, где zones() объявлен.
        owner = next((c for c in cls.__mro__ if "zones" in c.__dict__), None)
        if owner is not None and owner is not Tile:
            mod = owner.__module__.rsplit(".", 1)[-1]
            node = _class_def(trees.get(mod) or ast.parse(""), owner.__name__)
            zones = _extract_zones(node) if node is not None else None
            entry["zones"] = zones
            if owner is not cls:
                entry["zones_from"] = owner.__name__
        types.append(entry)
    return types


def summary(types):
    lines = []
    lines.append("Типов REGISTRY: %d" % len(types))

    def esp_label(t):
        esp = t["esp"]
        if not esp.get("handled"):
            return "заглушка info (общий случай)"
        ret = esp.get("returns") or []
        if ret:
            label = "/".join(ret)
        elif esp.get("helpers"):
            label = "через " + ", ".join(esp["helpers"])
        elif esp.get("may_skip"):
            label = "None (плитка пропускается)"
        else:
            label = "?"
        if esp.get("may_skip") and ret:
            label += " (может вернуть None)"
        return label

    groups = {}
    for t in types:
        groups.setdefault(esp_label(t), []).append(t["name"])
    lines.append("ESP JSON по представлениям:")
    for label in sorted(groups):
        lines.append("  %-36s %s" % (label, ", ".join(sorted(groups[label]))))
    lines.append("")
    for t in types:
        roles = ", ".join(b["role"] for b in t["bindings"]) or "—"
        meth = "; ".join("%s=%s" % (m, v) for m, v in t["methods"].items()
                         if v != "default")
        lines.append("%-11s %-11s %s | роли: %s" % (
            t["name"], t["class"], t["file"], roles))
        lines.append("  %s | ESP: %s | шаблон %s" % (
            meth or "методы по умолчанию", esp_label(t), t["template_macro"]))
        if t.get("package"):
            lines.append("  пакет %s/ (%s)" % (
                t["package"]["dir"], ", ".join(t["package"]["files"])))
        if t["zones"]:
            zn = []
            for z in t["zones"]:
                zn.append("%s/%s%s" % (z.get("name"), z.get("area", "?"),
                                       ("→" + z["role"]) if z.get("role") else ""))
            lines.append("  зоны%s: %s" % (
                (" (из %s)" % t["zones_from"]) if t.get("zones_from") else "",
                ", ".join(zn)))
    return "\n".join(lines)


def check_doc(types, path):
    """Каждый тип REGISTRY упомянут в документе инвентаризации."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    missing = [t["name"] for t in types if ("`" + t["name"] + "`") not in text]
    if missing:
        print("В %s нет типов: %s" % (path, ", ".join(missing)))
        return 1
    print("Все %d типов REGISTRY упомянуты в %s" % (len(types), path))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", metavar="PATH", help="куда писать машинный отчёт")
    ap.add_argument("--check-doc", metavar="PATH",
                    help="проверить полноту документа инвентаризации")
    args = ap.parse_args()

    types = inventory()
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"schema_version": 1,
                       "generator": "tools/element_inventory.py",
                       "types": types}, fh, ensure_ascii=False, indent=2,
                      sort_keys=True)
            fh.write("\n")
    print(summary(types))
    if args.check_doc:
        return check_doc(types, args.check_doc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
