#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Автономные проверки tools/device_duplicates.py на синтетических конфигах.

Без WB, MQTT и сети: инструмент запускается как подпроцесс на временных
каталогах с вымышленными конфигурациями. Зависимости — только PyYAML.

Запуск (из корня результатов DEV-1):
    python3 tests/device_duplicates_check.py [--panel-root <корень репозитория>]

Корень репозитория с пакетом wbpanel берётся из WB_SVG_PANEL_ROOT,
аргумента --panel-root или ищется вверх по каталогам (папка с wbpanel/).
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # каталог DEV-1: tools/ и tests/ рядом
TOOL = os.path.join(ROOT, "tools", "device_duplicates.py")

FAILURES = []


def find_panel_root():
    env = os.environ.get("WB_SVG_PANEL_ROOT")
    if env:
        return env
    d = ROOT
    while True:
        if os.path.isdir(os.path.join(d, "wbpanel")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def check(name, condition, detail=""):
    if condition:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s %s" % (name, detail))


def make_config(files):
    d = tempfile.mkdtemp(prefix="dd-check-")
    for name, text in files.items():
        path = os.path.join(d, name)
        if os.path.dirname(name):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return d


def run(config_dir, *args, timeout=60):
    cfg = os.path.join(config_dir, "config.yaml")
    cmd = [sys.executable, TOOL, "--panel-root", PANEL_ROOT, cfg,
           "--format", "json"] + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def parse(res):
    assert res.returncode == 0, "rc=%d stderr=%r" % (res.returncode, res.stderr)
    return json.loads(res.stdout)


def verdicts(report, key="groups"):
    return {g["verdict"] for g in report[key]}


# --------------------------------------------------------------------------
#  1. Один библиотечный элемент на нескольких панелях -> повтор, не дубль
# --------------------------------------------------------------------------

def test_repeated_element_across_panels():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: lamp}]}\n"
            "  b: {tiles: [{id: b1, element: lamp}]}\n",
    })
    r = parse(run(d))
    s = r["summary"]
    check("repeated: одна группа", s["groups"] == 1 and s["placements"] == 2,
          json.dumps(s))
    check("repeated: вердикт repeated", r["groups"][0]["verdict"] == "repeated")
    check("repeated: нет дублей/конфликтов/частичных",
          s["duplicates"] == 0 and s["conflicts"] == 0 and s["partial"] == 0)


# --------------------------------------------------------------------------
#  2. Ссылки from: размещение найдено, отмечен импорт, ложного дубля нет
# --------------------------------------------------------------------------

def test_from_references():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels:\n"
            "  kitchen: {tiles: [{id: k1, element: lamp}]}\n"
            "  summary: {sections: [{from: kitchen, title: 'Кухня'}]}\n",
    })
    r = parse(run(d))
    s = r["summary"]
    check("from: одно размещение", s["placements"] == 1, json.dumps(s))
    check("from: нет ложных групп/частичных", s["groups"] == 0 and s["partial"] == 0)
    place = next(p for p in r["placements"] if p["panel"] == "kitchen")
    check("from: импорт отмечен", place["imported_by"] == ["summary"],
          json.dumps(place["imported_by"]))


# --------------------------------------------------------------------------
#  3. Дубль библиотеки и inline -> duplicate
# --------------------------------------------------------------------------

def test_library_and_inline_duplicate():
    d = make_config({
        "config.yaml":
            "schema: 3\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: lamp},\n"
            "              {id: a2, type: switch, channel: wb-m_1/K1}]}\n",
    })
    r = parse(run(d))
    check("lib+inline: дубль", r["summary"]["duplicates"] == 1
          and r["groups"][0]["verdict"] == "duplicate", json.dumps(r["summary"]))


# --------------------------------------------------------------------------
#  4. Разный вид при одинаковом управлении -> duplicate (оформление не в счёт)
# --------------------------------------------------------------------------

def test_different_look_same_control():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  la: {type: switch, channel: wb-m_1/K1, look: skeuo, w: 2}\n"
            "  lb: {type: switch, channel: wb-m_1/K1, look: flat, title: 'X'}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: la}, {id: a2, element: lb}]}\n",
    })
    r = parse(run(d))
    check("вид: дубль по управлению", r["groups"][0]["verdict"] == "duplicate",
          json.dumps(r["groups"][0]))


# --------------------------------------------------------------------------
#  5. Общий датчик двух термостатов -> частичное совпадение, не дубль
# --------------------------------------------------------------------------

def test_shared_sensor_two_thermostats():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  t1: {type: thermostat, channel_current: sens/T, channel_target: dev1/Target}\n"
            "  t2: {type: thermostat, channel_current: sens/T, channel_target: dev2/Target}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: t1}, {id: a2, element: t2}]}\n",
    })
    r = parse(run(d))
    s = r["summary"]
    check("датчик: нет дублей/конфликтов", s["duplicates"] == 0 and s["conflicts"] == 0)
    check("датчик: есть частичное совпадение", s["partial"] >= 1 and r["partials"],
          json.dumps(s))


# --------------------------------------------------------------------------
#  6. Разные команды штор -> conflict
# --------------------------------------------------------------------------

def test_different_curtain_commands():
    # У шторы роль target называется полем channel (см. Curtain.fields),
    # а не channel_target — проверяем именно так, как это в реальном конфиге.
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  c1: {type: curtain, channel: dev1/Pos, command_open: '100'}\n"
            "  c2: {type: curtain, channel: dev1/Pos, command_open: '1'}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: c1}, {id: a2, element: c2}]}\n",
    })
    r = parse(run(d))
    g = r["groups"][0]
    check("шторы: конфликт", g["verdict"] == "conflict", json.dumps(g))
    diff_names = [x[0] for rel in g["relations"] for x in rel["diffs"]]
    check("шторы: различие command_open", "command_open" in diff_names,
          json.dumps(diff_names))


# --------------------------------------------------------------------------
#  7. Инверсия -> conflict
# --------------------------------------------------------------------------

def test_inversion_conflict():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  s1: {type: switch, channel: wb-m_1/K1, invert: true}\n"
            "  s2: {type: switch, channel: wb-m_1/K1}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: s1}, {id: a2, element: s2}]}\n",
    })
    r = parse(run(d))
    g = r["groups"][0]
    diff_names = [x[0] for rel in g["relations"] for x in rel["diffs"]]
    check("инверсия: конфликт invert", g["verdict"] == "conflict"
          and "invert" in diff_names, json.dumps(g))


# --------------------------------------------------------------------------
#  8. Несовместимые диапазоны -> conflict
# --------------------------------------------------------------------------

def test_range_conflict():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  th1: {type: thermostat, channel_current: s/T, channel_target: d1/T, temp_min: 5, temp_max: 30}\n"
            "  th2: {type: thermostat, channel_current: s/T, channel_target: d1/T, temp_min: 10, temp_max: 35}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: th1}, {id: a2, element: th2}]}\n",
    })
    r = parse(run(d))
    g = r["groups"][0]
    diff_names = [x[0] for rel in g["relations"] for x in rel["diffs"]]
    check("диапазоны: конфликт", g["verdict"] == "conflict"
          and ("temp_min" in diff_names or "temp_max" in diff_names), json.dumps(g))


# --------------------------------------------------------------------------
#  9. Конфликт комнат -> duplicate + cross_room
# --------------------------------------------------------------------------

def test_room_conflict():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  la: {type: switch, channel: wb-m_1/K1}\n"
            "  lb: {type: switch, channel: wb-m_1/K1}\n"
            "panels:\n"
            "  living: {title: 'Гостиная', tiles: [{id: l1, element: la}]}\n"
            "  kitchen: {title: 'Кухня', tiles: [{id: k1, element: lb}]}\n",
    })
    r = parse(run(d))
    g = r["groups"][0]
    check("комнаты: дубль", g["verdict"] == "duplicate")
    check("комнаты: признак разных мест", g["cross_room"] is True, json.dumps(g))


# --------------------------------------------------------------------------
#  10. Отсутствие id (legacy) — не падает, дубль inline без id
# --------------------------------------------------------------------------

def test_missing_id_legacy():
    d = make_config({
        "config.yaml":
            "panels:\n"
            "  a: {tiles: [{type: switch, channel: wb-m_1/K1},\n"
            "              {type: switch, channel: wb-m_1/K1}]}\n",
    })
    r = parse(run(d))
    s = r["summary"]
    check("без id: schema legacy", r["schema"] is None)
    check("без id: дубль определён", s["duplicates"] == 1, json.dumps(s))
    ids = [p["id"] for p in r["groups"][0]["placements"]]
    check("без id: id пустые", all(i is None for i in ids), json.dumps(ids))


def test_missing_id_not_overgrouped():
    # Три плитки без id: два одинаковых выключателя + третий на другом канале.
    # Кластер не должен смешивать постороннюю плитку с парой дублей.
    d = make_config({
        "config.yaml":
            "panels:\n"
            "  a: {tiles: [{type: switch, channel: wb-m_1/K1},\n"
            "              {type: switch, channel: wb-m_1/K1},\n"
            "              {type: switch, channel: wb-m_2/K1}]}\n",
    })
    r = parse(run(d))
    g = r["groups"][0]
    check("без id: ровно одна группа", len(r["groups"]) == 1, json.dumps(r["summary"]))
    check("без id: в группе ровно 2 размещения", len(g["placements"]) == 2,
          json.dumps([p["path"] for p in g["placements"]]))


def test_split_files_migration_layout():
    # После миграции элементы лежат в elements.yaml, размещения — в panels.yaml.
    # Происхождение должно указывать на оба файла.
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: !include elements.yaml\n"
            "panels: !include panels.yaml\n",
        "elements.yaml":
            "lamp: {type: switch, channel: wb-m_1/K1}\n"
            "lamp2: {type: switch, channel: wb-m_1/K1, invert: true}\n",
        "panels.yaml":
            "a: {tiles: [{id: a1, element: lamp}, {id: a2, element: lamp2}]}\n",
    })
    r = parse(run(d))
    g = r["groups"][0]
    check("split: конфликт найден", g["verdict"] == "conflict", json.dumps(r["summary"]))
    by_id = {p["id"]: p for p in g["placements"]}
    check("split: размещение в panels.yaml", by_id["a1"]["file"] == "panels.yaml",
          json.dumps(by_id["a1"]))
    check("split: элемент в elements.yaml",
          by_id["a1"]["element_file"] == "elements.yaml"
          and by_id["a1"]["element_path"] == "elements/lamp",
          json.dumps(by_id["a1"]))


# --------------------------------------------------------------------------
#  11. Битые ссылки (element и from)
# --------------------------------------------------------------------------

def test_broken_refs():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: missing}],\n"
            "      sections: [{from: ghost}]}\n",
    })
    r = parse(run(d))
    kinds = sorted(br["kind"] for br in r["broken_refs"])
    check("битые: element и from", kinds == ["element", "from"], json.dumps(kinds))
    check("битые: не падает", r["summary"]["groups"] == 0)


# --------------------------------------------------------------------------
#  12. Циклы from
# --------------------------------------------------------------------------

def test_cycles():
    d = make_config({
        "config.yaml":
            "panels:\n"
            "  a: {sections: [{from: b}]}\n"
            "  b: {sections: [{from: a}]}\n",
    })
    r = parse(run(d))
    check("циклы: обнаружены", len(r["cycles"]) >= 1, json.dumps(r["cycles"]))


# --------------------------------------------------------------------------
#  13. Секреты не утекают
# --------------------------------------------------------------------------

def test_secrets_no_leak():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: !include elements.yaml\n"
            "panels: !include panels.yaml\n",
        "elements.yaml": "lamp: {type: switch, channel: !secret ch}\n",
        "secrets.yaml": "ch: wb-TOP-SECRET_1/K1\n",
        "panels.yaml": "a: {tiles: [{id: a1, element: lamp}]}\n",
    })
    res = run(d)
    check("секреты: код 0", res.returncode == 0, res.stderr)
    check("секреты: нет в stdout", "TOP-SECRET" not in res.stdout)
    check("секреты: нет в stderr", "TOP-SECRET" not in res.stderr)


# --------------------------------------------------------------------------
#  14. Ошибочный YAML -> ненулевой код, безопасное сообщение
# --------------------------------------------------------------------------

def test_bad_yaml():
    d = make_config({
        "config.yaml": "panels:\n  a: {tiles: [}\n",
    })
    res = run(d)
    check("yaml: ненулевой код", res.returncode != 0, "rc=%d" % res.returncode)
    check("yaml: сообщение в stderr", res.stderr.strip() != "")


# --------------------------------------------------------------------------
#  15. Неподдерживаемая версия schema -> ненулевой код
# --------------------------------------------------------------------------

def test_unsupported_schema():
    d = make_config({"config.yaml": "schema: 5\npanels: {a: {tiles: []}}\n"})
    res = run(d)
    check("schema: ненулевой код", res.returncode != 0)


# --------------------------------------------------------------------------
#  16. Пустой результат — успех
# --------------------------------------------------------------------------

def test_empty_result():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements:\n"
            "  lamp: {type: switch, channel: wb-m_1/K1}\n"
            "  fan: {type: switch, channel: wb-m_2/K1}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: lamp}, {id: a2, element: fan}]}\n",
    })
    r = parse(run(d))
    s = r["summary"]
    check("пусто: групп/частичных нет",
          s["groups"] == 0 and s["partial"] == 0, json.dumps(s))
    t = run(d, "--format", "text")
    check("пусто: текст «Дублей не найдено»", "Дублей не найдено." in t.stdout)


# --------------------------------------------------------------------------
#  17. Чистота stdout/stderr, повторяемость JSON, файлы не меняются
# --------------------------------------------------------------------------

def test_hygiene_and_repeatability():
    files = {
        "config.yaml":
            "schema: 3\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels:\n"
            "  a: {tiles: [{id: a1, element: lamp},\n"
            "              {id: a2, type: switch, channel: wb-m_1/K1}]}\n",
    }
    d = make_config(files)
    before = {p: open(os.path.join(d, p), "rb").read() for p in os.listdir(d)}
    r1 = run(d)
    r2 = run(d)
    after = {p: open(os.path.join(d, p), "rb").read() for p in os.listdir(d)}
    check("гигиена: stderr пуст", r1.stderr == "", repr(r1.stderr))
    check("гигиена: повторяемость JSON", r1.stdout == r2.stdout)
    check("гигиена: файлы не изменены", before == after)


# --------------------------------------------------------------------------
#  18. Псевдонимы: канал скрыт по умолчанию, виден при --show-channels
# --------------------------------------------------------------------------

def test_aliasing():
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels: {a: {tiles: [{id: a1, element: lamp}]}}\n",
    })
    res = run(d)
    check("алиас: канал скрыт по умолчанию", "wb-m_1/K1" not in res.stdout)
    res2 = run(d, "--show-channels")
    check("алиас: --show-channels показывает", "wb-m_1/K1" in res2.stdout)
    check("алиас: в JSON есть channel_map",
          "channel_map" in parse(run(d, "--show-channels")))


# --------------------------------------------------------------------------
#  19. Без аргументов — справка и код 2
# --------------------------------------------------------------------------

def test_no_args_help():
    res = subprocess.run([sys.executable, TOOL], capture_output=True, text=True)
    check("справка: код 2", res.returncode == 2, "rc=%d" % res.returncode)
    check("справка: usage в stderr", "usage" in res.stderr.lower())


# --------------------------------------------------------------------------
#  20. MQTT-клиент не создаётся (in-process, со шпионом)
# --------------------------------------------------------------------------

def test_no_mqtt_client():
    import contextlib
    import importlib.util
    import io

    spec = importlib.util.spec_from_file_location("device_duplicates_mod", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    sys.path.insert(0, PANEL_ROOT)
    import wbpanel.tiles  # noqa: F401  наполняет REGISTRY
    import paho.mqtt.client as mqtt

    calls = []

    class Spy(object):
        def __init__(self, *a, **k):
            calls.append((a, k))

    mqtt.Client = Spy
    d = make_config({
        "config.yaml":
            "schema: 2\n"
            "elements: {lamp: {type: switch, channel: wb-m_1/K1}}\n"
            "panels: {a: {tiles: [{id: a1, element: lamp}]}}\n",
    })
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.run([os.path.join(d, "config.yaml"), "--panel-root", PANEL_ROOT])
    check("mqtt: клиент не создавался", rc == 0 and calls == [],
          "rc=%d calls=%r" % (rc, calls))


TESTS = [
    test_repeated_element_across_panels,
    test_from_references,
    test_library_and_inline_duplicate,
    test_different_look_same_control,
    test_shared_sensor_two_thermostats,
    test_different_curtain_commands,
    test_inversion_conflict,
    test_range_conflict,
    test_room_conflict,
    test_missing_id_legacy,
    test_missing_id_not_overgrouped,
    test_split_files_migration_layout,
    test_broken_refs,
    test_cycles,
    test_secrets_no_leak,
    test_bad_yaml,
    test_unsupported_schema,
    test_empty_result,
    test_hygiene_and_repeatability,
    test_aliasing,
    test_no_args_help,
    test_no_mqtt_client,
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel-root", default=None)
    args = parser.parse_args()

    global PANEL_ROOT
    PANEL_ROOT = args.panel_root or find_panel_root()
    if not PANEL_ROOT or not os.path.isdir(os.path.join(PANEL_ROOT, "wbpanel")):
        print("не найден корень репозитория с wbpanel/: задайте --panel-root "
              "или WB_SVG_PANEL_ROOT", file=sys.stderr)
        return 2

    print("wb-svg-panel: проверки device_duplicates")
    print("инструмент: %s" % TOOL)
    print("корень пакета: %s" % PANEL_ROOT)
    print("python: %s" % sys.version.split()[0])
    print("")

    for fn in TESTS:
        print("== %s" % fn.__name__)
        try:
            fn()
        except Exception as exc:
            FAILURES.append(fn.__name__)
            print("  ERROR %s: %r" % (fn.__name__, exc))

    print("")
    if FAILURES:
        print("ПРОВАЛЕНО: %d" % len(FAILURES))
        for f in FAILURES:
            print("  - %s" % f)
        return 1
    print("OK: все проверки прошли (%d)" % len(TESTS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
