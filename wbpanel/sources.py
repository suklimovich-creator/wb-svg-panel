# -*- coding: utf-8 -*-
"""
Источники: как роль превращается в топик у конкретного устройства.

Устройства описываются по-разному, и это единственное место, которое про
различия знает. Плитка видит только роли.

    wb          соглашения Wiren Board: устройство/канал, команда в /on
    raw         произвольный MQTT: топик как есть, адрес команды явный
    spruthub    служба HomeKit: роли раскладываются по типам характеристик

Появится ещё один мост - добавится четвёртый источник, плитки не изменятся.
"""

from .roles import ROLES
from .state import SPRUT_CHARACTERISTIC


def denied(meta):
    return (str(meta.get("readonly", "")).strip().lower() in ("true", "1")
            or str(meta.get("write", "")).strip().lower() in ("false", "0"))


class Bound(object):
    """
    Роль, привязанная к топику. Кроме адреса несёт то, что устройство
    рассказало о себе само: единицы, шаг, название, подписи значений.
    Это избавляет конфиг от полей, которые и так известны.
    """

    def __init__(self, role, key, command=None, meta=None, auto=False):
        self.role = role
        # key - то, чем канал зовётся в состоянии и в конфиге:
        # «устройство/канал» у Wiren Board, готовый топик у мостов.
        # Полный MQTT-адрес нужен только для записи и лежит в command.
        # Пустой key - роль только пишется, читать нечего: у «стоп» нет
        # состояния, привод либо едет, либо нет, и об этом говорит другая
        # роль.
        self.key = key
        self.meta = meta or {}
        # Отрицательное разрешение сильнее явного command_topic.
        self.command = None if denied(self.meta) else command
        self.auto = auto            # разобрано автоматически, а не задано

    @property
    def writable(self):
        return bool(self.command)

    @property
    def units(self):
        return self.meta.get("units", "")

    @property
    def step(self):
        """
        Точность канала. У Wiren Board это precision, у HomeKit minStep -
        и то и другое означает «мельче не бывает».
        """
        for key in ("precision", "minStep"):
            try:
                value = float(self.meta.get(key))
            except (TypeError, ValueError):
                continue
            if value > 0:
                return value
        return None

    @property
    def limits(self):
        def num(key):
            try:
                return float(self.meta.get(key))
            except (TypeError, ValueError):
                return None
        lo, hi = num("min"), num("max")
        return (lo if lo is not None else num("minValue"),
                hi if hi is not None else num("maxValue"))

    def title(self, lang="ru"):
        t = self.meta.get("title")
        if isinstance(t, dict):
            return t.get(lang) or t.get("en") or ""
        return t or ""

    def enum(self, value, lang="ru"):
        """Подпись значения-перечисления: «Охлаждение» вместо 2."""
        item = (self.meta.get("enum") or {}).get(str(value))
        if isinstance(item, dict):
            return item.get(lang) or item.get("en") or ""
        return item or ""

    @property
    def topic(self):
        """Прежнее имя ключа - чтобы не ломать вызовы снаружи."""
        return self.key

    def __repr__(self):
        return "<%s %s%s>" % (self.role.name, self.key,
                              " (авто)" if self.auto else "")


class Source(object):
    name = "raw"

    def resolve(self, conf, roles, state, tile=None):
        raise NotImplementedError

    @staticmethod
    def names(role, tile):
        """Как роль называется в этом конфиге: своё имя или заданное плиткой."""
        if tile is None:
            return role.field, role.command_field
        return tile.field_of(role), tile.command_of(role)


class WbSource(Source):
    """
    Wiren Board. Метаданные канала лежат в /meta - и одним JSON, и старыми
    подтопиками; WbState разбирает оба вида. Оттуда берём права записи,
    единицы, шаг и название, вместо того чтобы держать их в конфиге.
    """
    name = "wb"

    def resolve(self, conf, roles, state, tile=None):
        out = {}
        for role in roles:
            field, command_field = self.names(role, tile)
            key = conf.get(field)
            if not key or "/" not in key:
                # Канала нет, но адрес команды задан явно - роль только
                # пишется. Раньше такая роль терялась целиком, и кнопка
                # «стоп» у шторы молча пропадала вместе с ней.
                explicit = conf.get(command_field)
                if role.writable and explicit:
                    out[role.name] = Bound(role, "", explicit)
                continue
            meta = state.meta.get(key, {}) if state else {}
            readonly = str(meta.get("readonly", "")).lower() in ("1", "true")
            dev, ctl = key.split("/", 1)
            command = None
            if role.writable and not readonly:
                command = (conf.get(command_field)
                           or "/devices/%s/controls/%s/on" % (dev, ctl))
            out[role.name] = Bound(role, key, command, meta)
        return out


class RawSource(Source):
    """
    Произвольный MQTT: топик как есть.

    Адрес команды не угадывается. У мостов он свой, и ошибка тут уходит в
    никуда молча: запись в топик состояния брокер просто перетрёт обратно.
    """
    name = "raw"

    def resolve(self, conf, roles, state, tile=None):
        out = {}
        for role in roles:
            field, command_field = self.names(role, tile)
            topic = conf.get(field)
            if not topic:
                explicit = conf.get(command_field)
                if role.writable and explicit:
                    out[role.name] = Bound(role, "", explicit)
                continue
            command = None
            if role.writable:
                command = conf.get(command_field)
            meta = state.meta.get(topic, {}) if state else {}
            binding = Bound(role, topic, command, meta)
            # У Sprut факт и задание положения — разные характеристики.
            # Запрет на CurrentPosition сохраняется. Разрешение требуется
            # именно для TargetPosition той же службы, указанной в YAML.
            if (binding.command is None and state and isinstance(command, str)
                    and conf.get("type") in ("curtain", "roller")
                    and role.name in ("target", "left", "right")
                    and meta.get("type") == "CurrentPosition"
                    and isinstance(topic, str) and SPRUT_CHARACTERISTIC(topic)
                    and command.endswith("/set")):
                target = command[:-4]
                dst = state.meta.get(target, {})
                if (target != topic and SPRUT_CHARACTERISTIC(target)
                        and topic.rpartition("/")[0] == target.rpartition("/")[0]
                        and dst.get("type") == "TargetPosition" and not denied(dst)
                        and str(dst.get("write", "")).strip().lower() in ("true", "1")):
                    binding.command = command
            out[role.name] = binding
        return out


class SprutSource(Source):
    """
    Sprut.hub. Устройства описаны как в Apple HomeKit: аксессуар, служба,
    характеристики. Рядом со значением мост публикует type, read, write,
    minValue, maxValue - значит роли можно разложить по типам, а не
    выписывать номера характеристик руками.

    Команда идёт в подтопик /set: это соглашение моста, и запись в топик
    состояния бесполезна.
    """
    name = "spruthub"

    BY_TYPE = {
        # Датчик показывает одно число, и роль у него value; у термостата
        # та же характеристика - фактическая температура, роль current.
        # Кто из них перед нами, решает набор характеристик службы.
        "CurrentTemperature": ("current", "value"),
        "TargetTemperature": "target",
        "CurrentHeatingCoolingState": "state",
        "TargetHeatingCoolingState": "mode",
        "CurrentPosition": "current",
        "TargetPosition": "target",
        "PositionState": "state",
        "C_TargetPositionState": "stop",
        "HoldPosition": "stop",
        # Одна характеристика может отвечать разным ролям: у ленты
        # выключатель зовётся switch, у простой плитки - value. Берётся
        # первая, которую плитка вообще просит.
        "On": ("switch", "value"),
        "Brightness": "bright",
        "ColorTemperature": "temp",
        "CurrentRelativeHumidity": ("current", "value"),
        "BatteryLevel": "progress",
    }

    @staticmethod
    def types_of(conf, state):
        """Какие характеристики служба публикует. Для опознавания типа."""
        prefix = (conf.get("service") or "").rstrip("/")
        if not prefix or not state:
            return set()
        return {meta["type"] for topic, meta in state.meta.copy().items()
                if topic.startswith(prefix + "/") and isinstance(meta.get("type"), str)}

    def resolve(self, conf, roles, state, tile=None):
        wanted = set(r.name for r in roles)
        prefix = (conf.get("service") or "").rstrip("/")
        out = {}
        if prefix and state:
            for topic in sorted(state.meta):
                if not topic.startswith(prefix + "/"):
                    continue
                meta = state.meta[topic]
                kind = meta.get("type")
                names = self.BY_TYPE.get(kind) if isinstance(kind, str) else None
                if isinstance(names, str):
                    names = (names,)
                name = next((n for n in (names or ())
                             if n in wanted and n not in out), None)
                if not name:
                    continue
                writable = str(meta.get("write", "")).strip().lower() in ("true", "1")
                out[name] = Bound(ROLES[name], topic,
                                  (topic + "/set") if writable else None,
                                  meta, auto=True)
        # Явно заданное сильнее разобранного: автоопределение ошибается
        # молча, и должен быть способ его перебить.
        out.update(RawSource().resolve(conf, roles, state, tile))
        return out


SOURCES = {s.name: s for s in (WbSource(), RawSource(), SprutSource())}


def pick_source(conf):
    """
    Источник по виду конфига.

    Больше одного слэша в имени канала - это готовый топик чужого
    соглашения: у Wiren Board имя всегда «устройство/канал».
    """
    if conf.get("source"):
        return SOURCES.get(conf["source"], SOURCES["raw"])
    if conf.get("service"):
        return SOURCES["spruthub"]
    for key, value in conf.items():
        if key.startswith("channel") and isinstance(value, str):
            if value.count("/") > 1:
                return SOURCES["raw"]
    return SOURCES["wb"]


def bind(conf, roles, state, tile=None):
    """conf + роли -> {имя роли: Bound}"""
    bindings = pick_source(conf).resolve(conf, roles, state, tile)
    if conf.get("_read_projection") and "value" in bindings:
        bindings["value"].command = None
    # Явная команда также может адресовать другой канал WB или Sprut.
    for b in bindings.values():
        if not state or not b.command:
            continue
        target = str(b.command)
        parts = target.split("/")
        if len(parts) == 6 and parts[:2] == ["", "devices"] and parts[3] == "controls" and parts[5] == "on":
            target = parts[2] + "/" + parts[4]
        elif target.endswith("/set"):
            target = target[:-4]
        if denied(state.meta.get(target, {})) or denied(state.meta.get(b.command, {})):
            b.command = None
    return bindings
