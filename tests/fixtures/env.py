# -*- coding: utf-8 -*-
"""
Сервер панели в этом же процессе на выдуманных приборах - общая основа
проверок (tests/render_check.py, tests/routes_check.py) и тестового
сервера (tools/visual/serve.py). Без MQTT, без истории, без сети.

    import env
    web, palette, cfg, sent = env.setup(freeze=True)

freeze=True останавливает часы: time.time, localtime и datetime.now -
одно мгновение (сб, 17.10.2026, 12:00 МСК), поэтому картинки повторяются
байт в байт. sent - список [топик, значение], ушедших «в брокер».
"""

import datetime as _dt
import json
import os
import shutil
import sys
import tempfile
import time as _time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

#: Замороженное «сейчас»: сб, 17 октября 2026, 12:00 по Москве.
FROZEN = 1792227600.0
TZ = "Europe/Moscow"


def freeze():
    """Часы стоят: time.time, localtime и datetime.now - одно мгновение."""
    os.environ["TZ"] = TZ
    if hasattr(_time, "tzset"):
        _time.tzset()
    real_localtime = _time.localtime
    _time.time = lambda: FROZEN

    class Localtime(object):
        # Объект, а не функция: logging держит localtime атрибутом класса,
        # и функция стала бы методом - с лишним аргументом.
        def __call__(self, t=None):
            return real_localtime(FROZEN if t is None else t)

    _time.localtime = Localtime()

    class FrozenDatetime(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _dt.datetime.fromtimestamp(FROZEN, tz)

    _dt.datetime = FrozenDatetime


class FakeHistory(object):
    """История понарошку: у каждого канала своя плавная кривая на сутки -
    графики на тестовом сервере нагружают страницу, как настоящие."""
    mode = "sqlite"

    def get(self, channel, span, points):
        import math
        now = _time.time()
        k = (sum(map(ord, channel)) % 17) / 17.0
        base = 400 + 400 * k if "co2" in channel.lower() else 20 + 5 * k
        amp = base * 0.08
        return [(now - span + i * span / float(points),
                 base + amp * math.sin(i / 9.0 + k * 6) + amp * 0.4 * math.sin(i / 2.3))
                for i in range(points)]

    def refresh(self, *a, **k):
        return []

    def channels_with_history(self):
        return {}


def setup(config=None, freeze_time=True, history=False):
    """Поднять панель на конфиге (по умолчанию fixtures/showcase.yaml).
    history=True - графики с кривыми (FakeHistory), иначе пустые."""
    if freeze_time:
        freeze()
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    os.chdir(ROOT)
    # Список пишет файл - пусть пишет во временный, а не в data/.
    tmp = tempfile.mkdtemp(prefix="wbpanel-test-")
    src = open(config or os.path.join(HERE, "showcase.yaml"), encoding="utf-8").read()
    cfg_path = os.path.join(tmp, "config.yaml")
    with open(cfg_path, "w", encoding="utf-8") as fh:
        fh.write(src + "\nlists_file: %s\nactivity_file: %s\n" % (
            json.dumps(os.path.join(tmp, "lists.json")),
            json.dumps(os.path.join(tmp, "activity.json"))))
    os.environ["WB_PANEL_CONFIG"] = cfg_path
    if config and os.path.basename(config) == "managed.yaml":
        fixture_dir = os.path.dirname(os.path.abspath(config))
        for name in ("library.yaml", "panels.yaml", "placements.yaml", "placement.yaml"):
            shutil.copy(os.path.join(fixture_dir, name), os.path.join(tmp, name))
        shutil.copy(os.path.join(fixture_dir, "sentinel.yaml"), os.path.join(tmp, "secrets.yaml"))
    # secrets.yaml и куски !include рядом с настоящим конфигом (1.61)
    if config:
        from wbpanel import yamlx
        yamlx.extra_dir = os.path.dirname(os.path.abspath(config))
        sec = os.path.join(yamlx.extra_dir, "secrets.yaml")
        if os.path.exists(sec):
            shutil.copy(sec, os.path.join(tmp, "secrets.yaml"))

    from jinja2 import Environment, FileSystemLoader
    from wbpanel import assemble, cameras, palette, web
    from wbpanel.calendars import calendars
    from wbpanel.config import Config
    from wbpanel.lists import lists
    from wbpanel.state import state
    from wbpanel.water import water
    import state as fixture_state  # fixtures/state.py

    cfg = Config(cfg_path)
    web.config = cfg
    assemble.config = cfg
    cameras.config = cfg

    class NoHistory(object):
        mode = None

        def get(self, *a, **k):
            return []

        def refresh(self, *a, **k):
            return []

        def channels_with_history(self):
            return {}

    web.history = FakeHistory() if history else NoHistory()
    lists.configure(cfg, state)
    from wbpanel.activity import activity
    activity.configure(cfg)
    water.configure(cfg)
    calendars.configure(cfg, state)
    state.set_watched(cfg.used_channels(), cfg.service_prefixes())
    web.jinja = Environment(loader=FileSystemLoader([ROOT + "/templates", ROOT]),
                            autoescape=True, trim_blocks=True, lstrip_blocks=True)
    palette.load(web.themes_dir())
    fixture_state.seed(state)

    sent = []

    class FakeMqtt(object):
        """Брокер понарошку: команда записывается, прибор «переключается»."""

        def publish(self, topic, value, *a, **k):
            sent.append([topic, value])
            if topic.endswith("/on"):
                state.on_message(topic[:-3], value)

    web.mqtt_client = FakeMqtt()
    state.connected = True
    return web, palette, cfg, sent
