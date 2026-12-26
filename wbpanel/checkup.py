# -*- coding: utf-8 -*-
"""
Проверка конфига: что панель поняла, а что нет.

Раньше «не задана роль target» уходило в журнал, где его никто не видит:
плитка молча рисовалась пустой, и вечер уходил на выяснение, почему.
Здесь то же самое собирается в список и показывается на странице.

Проверки намеренно разной строгости. Ошибка - плитка точно не работает.
Предупреждение - работает, но, возможно, не так, как задумано: канал есть
в конфиге, но брокер про него молчит, или поле названо мимо роли. Второе
особенно коварно: опечатка в имени поля не ломает ничего заметного, а
просто тихо теряет часть настройки.
"""

import os

from .const import log
from .registry import (REGISTRY, channels_of, guess_type,
                       resolve_type, writable_of)


ERROR = "ошибка"
WARNING = "внимание"


def _problem(level, panel, tile, text, hint=None):
    return {"level": level, "panel": panel,
            "tile": tile.get("title") or "без названия",
            "kind": tile.get("type", "value"), "text": text, "hint": hint}


def _check_lists(config):
    """
    Файл списков. Не плитка, а место на диске, но и поломка тихая: пункты
    добавляются, отмечаются, а после перезагрузки списка нет.
    """
    from .lists import lists
    if not lists.defs():
        return []
    reason = lists.save_error or lists.writable()
    if not reason:
        return []
    return [{"level": ERROR, "panel": "Списки", "tile": "файл списков",
             "kind": "list",
             "text": "список не сохраняется: %s" % reason,
             "hint": "пункты пропадут при перезапуске; файл должен лежать в "
                     "data/ (lists_file), а юнит - быть из 1.12.1 и новее: "
                     "sh install.sh"}]


def _check_calendars():
    """Календари: ссылка, загрузка, развёртка повторов."""
    from . import calendars as mod
    cals = mod.calendars
    out = []
    defs = cals.defs()
    for name, conf in defs.items():
        row = {"level": ERROR, "panel": "Календари", "tile": name, "kind": "agenda"}
        if not (conf.get("ical") or conf.get("url")):
            out.append(dict(row, text="не задана ссылка ical",
                            hint="Google: настройки календаря → Интеграция "
                                 "календаря → Закрытый адрес в формате iCal"))
            continue
        st = cals.status(name)
        if st["error"] and not st["ok"]:
            out.append(dict(row, level=WARNING,
                            text="не загружается: %s" % st["error"],
                            hint="плитка покажет «нет связи с календарём»"))
        elif st["error"]:
            out.append(dict(row, level=WARNING,
                            text="последняя загрузка не удалась: %s" % st["error"],
                            hint="показывается то, что пришло раньше"))
    if defs and mod.rrulestr is None:
        out.append({"level": WARNING, "panel": "Календари", "tile": "повторы",
                    "kind": "agenda",
                    "text": "нет python3-dateutil: повторяющиеся события "
                            "видны только в первый раз",
                    "hint": "apt-get install python3-dateutil (или sh install.sh)"})
    return out


def _check_themes(config):
    """Имена тем у панелей и расписание theme_auto."""
    from . import palette, themes
    out = []
    row = {"level": WARNING, "panel": "Оформление", "kind": "theme"}
    places = [("theme", config.get("theme"))] + [
        ("панель %s" % n, (p or {}).get("theme")) for n, p in (config.panels or {}).items()]
    for where, name in places:
        if name and name != "auto" and not palette.exists(name):
            out.append(dict(row, tile=where,
                            text="темы %r нет" % name,
                            hint="есть: auto, " + ", ".join(palette.names())))
    # Свои темы (с 1.25): файл не читается, имя занято, слабый контраст.
    for where, text in palette.problems():
        out.append(dict(row, tile="themes/" + os.path.basename(str(where)), text=text,
                        hint="тема из папки themes/"))
    # Роли настенного экрана (1.78): раздел screen: темы и тема у экрана.
    for name in palette.names():
        for text in palette.screen_problems(name):
            out.append(dict(row, tile="тема %s" % name, text=text,
                            hint="роли - в docs/SCREEN_THEME.md"))
    for screen, conf in (config.get("screens") or {}).items():
        name = conf.get("theme") if isinstance(conf, dict) else None
        if name and name != "auto" and not palette.exists(name):
            places.append(("экран %s" % screen, name))
            out.append(dict(row, tile="экран %s" % screen, text="темы %r нет" % name,
                            hint="есть: auto, " + ", ".join(palette.names())))
        elif name == "auto":
            places.append(("экран %s" % screen, name))
    # Обои стекла своей картинкой (1.50): файл, Pillow.
    from . import wallpaper
    from .const import BASE_DIR
    walls = [("wallpaper", config.get("wallpaper"))] + [
        ("панель %s: wallpaper" % n, (p or {}).get("wallpaper"))
        for n, p in (config.panels or {}).items()]
    for where, raw in walls:
        path = wallpaper.resolve(raw, BASE_DIR)
        for _p, text in wallpaper.problems([path]):
            out.append(dict(row, tile=where, text="%s: %s" % (raw, text),
                            hint="apt-get install python3-pil (или sh install.sh)"
                            if not wallpaper.available() else
                            "положите картинку в data/ и укажите путь от каталога панели"))
    uses_auto = any(name == "auto" for _w, name in places)
    if uses_auto or config.get("theme_auto"):
        for text in themes.problems(config):
            out.append(dict(row, tile="theme_auto", text=text, hint=None))
    return out


def check_config(config, state, history=None):
    """
    Пройти по всем панелям и собрать всё, что выглядит неправильно.

    Возвращает список словарей. Порядок - ошибки раньше предупреждений,
    внутри уровня по панелям, как в конфиге: чинить удобнее сверху вниз.
    """
    from .assemble import resolve_sections

    out = []
    known = set(state.values) if state else set()
    logged = set()
    if history is not None:
        try:
            logged = set(history.channels_with_history())
        except Exception:                       # база может быть недоступна
            logged = set()

    for name, panel in (config.panels or {}).items():
        title = (panel or {}).get("title") or name
        interactive = bool((panel or {}).get("interactive",
                           config.get("interactive", False)))

        for section in ((panel or {}).get("sections") or []):
            src = section.get("from") if isinstance(section, dict) else None
            for one in (src if isinstance(src, list) else [src] if src else []):
                if one not in (config.panels or {}):
                    out.append({"level": ERROR, "panel": title, "tile": "раздел",
                                "kind": "section",
                                "text": "ссылается на панель %r, которой нет" % one,
                                "hint": "проверьте имя в from:"})

        for _t, tiles, _s, _k in resolve_sections(panel, config.panels):
            for tile in tiles:
                out.extend(_check_tile(tile, title, name, config, state,
                                       known, logged, interactive))

    out.extend(_check_lists(config))
    out.extend(_check_calendars())
    out.extend(_check_themes(config))

    rank = {ERROR: 0, WARNING: 1}
    out.sort(key=lambda p: (rank.get(p["level"], 9), p["panel"]))
    return out


def _contract(tile, cls, state, expand=None):
    from .sources import bind

    tile = (expand or cls.expand)(tile)
    obj = cls()
    return tile, obj, bind(tile, obj.schema(), state, obj)


def publication_errors(config, report_tile=None):
    """Count offline configuration errors without exposing resolved values."""
    from math import isfinite
    from .assemble import resolve_sections
    from .cameras import Camera
    from .tiles_today import _no_cal
    from .water import Water

    count = 0
    lists = config.get("lists") or {}
    calendars = config.get("calendars") or {}
    cameras = config.get("cameras") or {}
    water = Water()
    water.configure(config)
    for target in (config.get("screens") or {}).values():
        if target == {"type": "revoked"}:
            continue
        name = target.get("panel") if isinstance(target, dict) else target
        count += name not in config.panels
    for panel in config.panels.values():
        for section in panel.get("sections") or []:
            if isinstance(section, dict):
                src = section.get("from") or []
                count += sum(n not in config.panels for n in (
                    src if isinstance(src, list) else [src]))
        sections = list(resolve_sections(panel, config.panels))
        for _title, tiles, _source, _key in sections:
            for conf in tiles:
                before = count
                for prop in ("w", "h"):
                    if prop in conf:
                        value = float(conf[prop])
                        count += not (isfinite(value) and value > 0)
                kind = resolve_type(conf, None)
                cls = REGISTRY.get(kind)
                if not cls:
                    # Service auto-detection needs the broker metadata.
                    count += kind != "unknown" or not conf.get("service") or bool(conf.get("type"))
                    if report_tile and count != before:
                        report_tile(conf)
                    continue
                expand = None
                if kind == "valve":
                    expand = lambda tile: cls.expand(tile, water)
                tile, obj, bound = _contract(conf, cls, None, expand)
                if kind in ("agenda", "today"):
                    spec = tile.get("calendars")
                    name = tile.get("list") if kind == "today" else None
                    if name:
                        count += str(name) not in lists
                    no_cal = kind == "today" and _no_cal(spec)
                    if not no_cal and spec not in (None, "", "all"):
                        names = spec if isinstance(spec, list) else [spec]
                        count += sum(str(n) not in calendars for n in names)
                    count += not name and (no_cal or not calendars)
                elif kind == "leak":
                    sensors = water.pick_sensors(tile.get("sensors"), tile.get("channel"))
                    count += not (sensors or "alarm" in bound)
                elif not tile.get("service"):
                    count += bool(obj.check(tile, bound))
                if kind == "link" and tile.get("panel"):
                    count += tile["panel"] not in config.panels
                if kind == "camera":
                    name = tile.get("camera") or tile.get("name")
                    definition = cameras.get(name)
                    count += not isinstance(definition, dict) or not Camera(name, definition).host
                if kind == "list":
                    count += str(tile.get("list") or "") not in lists
                if report_tile and count != before:
                    report_tile(conf)
    return count


def _check_tile(tile, panel_title, panel_name, config, state,
                known, logged, interactive):
    out = []
    kind = resolve_type(tile, state)

    # --- служба не опознана -----------------------------------------------
    # Тип не задан, а по характеристикам угадать не вышло. Молча подставить
    # value было бы хуже всего: плитка нарисуется, покажет что-то одно, и
    # человек будет думать, что панель сломалась, вместо того чтобы дописать
    # одну строку. Поэтому перечисляем, что нашлось.
    if kind == "unknown":
        found = guess_type(tile, state)[1]
        out.append(_problem(
            ERROR, panel_title, tile,
            "тип не опознан по службе %s" % (tile.get("service") or ""),
            "характеристики: %s. Допишите type: явно"
            % (", ".join(sorted(found)) or "не найдены — служба молчит")))
        return out

    cls = REGISTRY.get(kind)
    if cls is None:
        out.append(_problem(ERROR, panel_title, tile,
                            "неизвестный тип плитки %r" % kind,
                            "известные: " + ", ".join(sorted(REGISTRY))))
        return out

    # --- цвет карточки (1.43) ---------------------------------------------
    # color: sage и т. п. Шестнадцатеричный - цвет света у лампы, не ошибка.
    color = tile.get("color")
    if isinstance(color, str) and not color.startswith("#"):
        from .palette import TINT_NAMES
        if color.strip().lower() not in TINT_NAMES:
            out.append(_problem(WARNING, panel_title, tile,
                                "color: %s - такого цвета карточки нет" % color,
                                "бывают: " + ", ".join(TINT_NAMES)))

    # --- обязательные роли -------------------------------------------------
    tile, obj, bound = _contract(tile, cls, state)
    problem = obj.check(tile, bound)
    if problem:
        out.append(_problem(ERROR, panel_title, tile, problem))

    # --- ссылка ведёт в никуда --------------------------------------------
    if kind == "link":
        target = tile.get("panel")
        if target and target not in (config.panels or {}):
            out.append(_problem(ERROR, panel_title, tile,
                                "ведёт на панель %r, которой нет" % target))

    # --- камера ------------------------------------------------------------
    # Плитка ничего не читает из MQTT, поэтому обычные проверки её не
    # касаются вовсе: ошибиться можно только в конфиге камер, и молча это
    # выглядит как чёрный прямоугольник.
    if kind == "camera":
        from . import cameras
        name = tile.get("camera") or tile.get("name")
        if not name:
            out.append(_problem(ERROR, panel_title, tile,
                                "не задано поле camera",
                                "имя раздела из cameras: верхнего уровня"))
        elif not isinstance((cameras.all_confs() or {}).get(name), dict):
            out.append(_problem(
                ERROR, panel_title, tile,
                "камера %s не описана" % name,
                "известные: %s" % (", ".join(cameras.names()) or "ни одной")))
        else:
            cam = cameras.get(name)
            if cam and not cam.host:
                out.append(_problem(ERROR, panel_title, tile,
                                    "у камеры %s не задан host" % name))
            if cam and not cam.user:
                out.append(_problem(
                    WARNING, panel_title, tile,
                    "у камеры %s не задан user" % name,
                    "Hikvision без аутентификации не отдаёт ни кадр, ни поток"))

    # --- список ------------------------------------------------------------
    # Данные не в MQTT, а в файле демона, и единственное, в чём можно
    # ошибиться, - имя списка. Молча это выглядит как пустой список.
    if kind == "list":
        from .lists import lists
        name = tile.get("list")
        if not name:
            out.append(_problem(ERROR, panel_title, tile,
                                "не задано поле list",
                                "имя из раздела lists: верхнего уровня"))
        elif not lists.known(str(name)):
            out.append(_problem(
                ERROR, panel_title, tile,
                "список %s не описан" % name,
                "известные: %s" % (", ".join(sorted(lists.defs())) or "ни одного")))
        elif not interactive:
            out.append(_problem(
                WARNING, panel_title, tile,
                "панель без interactive: окно списка не откроется",
                "список будет виден, но отметить пункт с этой панели нельзя"))

    # --- каналы, про которые брокер молчит ---------------------------------
    # Самая частая поломка: опечатка в имени. Плитка рисуется, но пустая.
    for channel in sorted(channels_of(tile, state)):
        if channel not in known:
            out.append(_problem(WARNING, panel_title, tile,
                                "канал %s не найден в MQTT" % channel,
                                "опечатка в имени либо прибор не отвечает"))

    # --- нажимать нечего ---------------------------------------------------
    # Плитка выглядит управляемой, но ни один командный топик не выведен:
    # человек жмёт, ничего не происходит, и виноватым выглядит прибор.
    if interactive and kind in ("switch", "light", "dimmer", "curtain",
                                "thermostat", "scene", "ac"):
        if not writable_of(tile, state):
            out.append(_problem(WARNING, panel_title, tile,
                                "плитка управляемая, но писать некуда",
                                "нужен command_topic либо канал без readonly"))

    # --- график без истории ------------------------------------------------
    if kind == "chart" and logged:
        for spec in (tile.get("series") or []):
            channel = spec.get("channel")
            if channel and channel not in logged:
                out.append(_problem(WARNING, panel_title, tile,
                                    "канал %s не пишется в историю" % channel,
                                    "график будет пустым; "
                                    "добавьте канал в wb-mqtt-db"))
    return out


def summary(problems):
    """Сколько чего нашлось - для строки над списком."""
    return {"errors": sum(1 for p in problems if p["level"] == ERROR),
            "warnings": sum(1 for p in problems if p["level"] == WARNING),
            "total": len(problems)}


def as_text(problems):
    """Тот же отчёт для консоли: curl -s localhost:8088/check?format=text"""
    if not problems:
        return "Проблем не найдено.\n"
    lines = []
    for p in problems:
        lines.append("%-9s %s / %s (%s): %s" % (
            p["level"], p["panel"], p["tile"], p["kind"], p["text"]))
        if p["hint"]:
            lines.append("%-9s   %s" % ("", p["hint"]))
    s = summary(problems)
    lines.append("")
    lines.append("Итого: ошибок %d, предупреждений %d." % (s["errors"], s["warnings"]))
    return "\n".join(lines) + "\n"
