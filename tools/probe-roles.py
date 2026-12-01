#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Что панель поняла про ваши устройства.

    python3 tools/probe-roles.py                    все плитки из config.yaml
    python3 tools/probe-roles.py --all-services     все обнаруженные службы Sprut.hub
    python3 tools/probe-roles.py bedroom            одна панель
    python3 tools/probe-roles.py --service 'Sprut.hub-XXXX_1/accessories/288/13'

Показывает, какая роль к какому топику привязалась, что устройство
рассказало о себе само (единицы, шаг, пределы, права записи) и куда пойдёт
команда. Автоопределение ошибается молча - это способ увидеть его глазами.

Ничего не пишет: только слушает MQTT.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

try:
    import paho.mqtt.client as mqtt
except ImportError:
    sys.exit("Нет paho-mqtt:  apt install python3-paho-mqtt")

from wbpanel.assemble import resolve_sections
from wbpanel.config import Config           # noqa: E402
from wbpanel.const import CONFIG_PATH       # noqa: E402
from wbpanel.registry import REGISTRY, resolve_type       # noqa: E402
from wbpanel.roles import ROLES             # noqa: E402
from wbpanel.sources import bind, pick_source   # noqa: E402
from wbpanel.state import SPRUT_CHARACTERISTIC, WbState           # noqa: E402
import wbpanel.tiles                       # noqa: E402,F401
# Импорт нужен ради побочного действия: типы плиток регистрируются
# при загрузке модуля. Без него реестр пуст и разбирать нечего.


def listen(host, port, seconds):
    """Собираем состояние и метаданные так же, как это делает демон."""
    state = WbState()
    cli = mqtt.Client()
    cli.on_message = lambda c, u, m: state.on_message(
        m.topic, m.payload.decode("utf-8", "replace"))

    def on_connect(c, u, flags, rc):
        if rc != 0:
            sys.exit("Брокер отказал в подключении, код %s" % rc)
        c.subscribe("#")

    cli.on_connect = on_connect
    cli.connect(host, port, 30)
    cli.loop_start()
    print("Слушаю MQTT %d с…" % seconds)
    time.sleep(seconds)
    cli.loop_stop()
    if not state.values and not state.meta:
        sys.exit("Ни одного сообщения. Брокер точно работает?")
    print("каналов: %d, с метаданными: %d\n" % (len(state.values), len(state.meta)))
    return state


def show_tile(conf, state, where=""):
    kind = resolve_type(conf, state)
    cls = REGISTRY.get(kind)
    title = conf.get("title") or "(без названия)"
    head = "%s  [%s]" % (title, kind)
    if where:
        head += "   %s" % where
    print(head)

    if cls is None:
        print("    Тип не определён. Характеристики:", ", ".join(sorted(
            str(m.get("type")) for t, m in state.meta.items()
            if conf.get("service") and t.startswith(conf["service"] + "/") and m.get("type"))))
        return

    obj = cls()
    conf = cls.expand(conf)
    roles = obj.schema()
    bound = bind(conf, roles, state, obj)
    print("    источник: %s" % pick_source(conf).name)

    for role in roles:
        b = bound.get(role.name)
        if not b:
            mark = "  ОБЯЗАТЕЛЬНА" if role.required else ""
            print("    %-9s —%s" % (role.name, mark))
            continue
        bits = []
        if b.units:
            bits.append("ед. %s" % b.units)
        if b.step:
            bits.append("шаг %g" % b.step)
        lo, hi = b.limits
        if lo is not None or hi is not None:
            bits.append("%s..%s" % (lo, hi))
        if b.title():
            bits.append("«%s»" % b.title())
        if b.auto:
            bits.append("разобрано по типу %s" % b.meta.get("type"))
        print("    %-9s %s" % (role.name, b.topic))
        print("    %-9s %s%s" % ("", "запись -> " + b.command if b.command
                                 else "только чтение",
                                 ("   " + " · ".join(bits)) if bits else ""))
    problem = obj.check(conf, bound)
    if problem:
        print("    ПРОБЛЕМА: %s" % problem)
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("panel", nargs="?", help="только одна панель")
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument("--all-services", action="store_true", help="разобрать все службы за одно прослушивание")
    scope.add_argument("--service", help="разобрать одну службу Sprut.hub")
    ap.add_argument("--type",
                    help="каким типом плитки её пробовать (с --service)")
    ap.add_argument("--config", default=CONFIG_PATH)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--wait", type=int, default=6)
    args = ap.parse_args()

    state = listen(args.host, args.port, args.wait)

    if args.all_services:
        services = {}
        for topic, meta in state.meta.items():
            if SPRUT_CHARACTERISTIC(topic):
                prefix = topic.rsplit("/", 1)[0]
                services.setdefault(prefix, {})[topic] = meta
        for prefix, characteristics in sorted(services.items()):
            snapshot = WbState()
            snapshot.meta = characteristics
            show_tile({"type": args.type, "service": prefix, "title": prefix}, snapshot)
        return

    if args.service:
        show_tile({"type": args.type, "service": args.service,
                   "title": "проба службы"}, state)
        return

    config = Config(args.config)
    for name in sorted(config.panels):
        if args.panel and name != args.panel:
            continue
        panel = config.panels[name] or {}
        for section, tiles, _, _ in resolve_sections(panel, config.panels):
            for conf in tiles:
                if isinstance(conf, dict):
                    show_tile(conf, state, where=" · ".join(filter(None, [name, section])))


if __name__ == "__main__":
    main()
