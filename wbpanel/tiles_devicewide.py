# -*- coding: utf-8 -*-
"""
Плитки, которым роли пока не дают выигрыша.

    chart      каналов сколько угодно, и все равноправны - это ряды, а не
               роли; зато нужна история
    forecast   одно устройство с двумя десятками каналов: роль у всех одна,
               «часть этого прибора»
    ac         то же самое, плюс свои словари режимов

Тела сборщиков перенесены как есть: они работают и проверены, а
переписывать двести строк ради формы - лишний риск. Классы вокруг них
дают главное: тип в реестре, объявленные каналы и единый вызов.
"""

import math
import re
import datetime
import time

from elements import ac as ac_element
from elements import tv as tv_element
from elements import chart as chart_element
from elements import forecast as forecast_element
from elements import clock as clock_element
from . import air
from .const import BAND, log
from .geometry import (CHAR_W, _fmt, cct_color, edge_anchor, field_color,
                       clock_now, grid_bounds, hour_ticks, label_color, label_digits, nice_step,
                       parse_duration, smooth_path, text_width)
from .ac_disk import build_arc, build_disk, build_screen, build_screen_arc
from .skeuo import tv_tile
from . import palette
from .registry import Tile, Zone, tile
from .state import is_on, to_float
from .tiles import (AC_CONTROLS, AC_FAN_RU, AC_MODE_ICON, AC_MODE_RU,
                    AC_SWING_DEG, AC_SWING_H_DEG, WMO_ICONS, ac_channels,
                    build_wheel, forecast_channels, louver_glyph, parse_iso_hour,
                    parse_series, wmo_icon)

def _fit_weather_text(text, width, max_size, min_size):
    """Кегль под доступную ширину; в крайнем случае - мягкое сжатие SVG."""
    text = str(text or "")
    size = float(max_size)
    measured = text_width(text, size)
    if measured > width and measured > 0:
        size = max(float(min_size), size * width / measured)
    size = round(size, 1)
    measured = text_width(text, size)
    return {
        "size": size,
        "width": round(min(measured, width), 1),
        # Обычные строки не искажаем. textLength нужен только для очень
        # длинного описания, которое даже на минимальном кегле не поместилось.
        "length": round(width, 1) if measured > width + 0.05 else None,
    }


def _wrap(text, width, size, lines):
    """Текст по словам в несколько строк шириной width; лишнее - «…»."""
    out, cur = [], ""
    for word in str(text or "").split():
        probe = (cur + " " + word).strip()
        if cur and text_width(probe, size, 0.6) > width:
            out.append(cur)
            cur = word
            if len(out) == lines:
                break
        else:
            cur = probe
    else:
        if cur:
            out.append(cur)
        return out[:lines]
    out[-1] = out[-1].rstrip(" ,.") + "…"
    return out[:lines]


def _zone_parts(zs):
    """Зоны словами: «норма до 1000», «душно 1000–1500», «проветрить от 1500»."""
    parts = []
    for i, (above, zcolor, zword) in enumerate(zs):
        nxt = zs[i + 1][0] if i + 1 < len(zs) else None
        if above is None and nxt is not None:
            rng = "до %s" % _fmt(nxt, 0)
        elif nxt is None and above is not None:
            rng = "от %s" % _fmt(above, 0)
        elif above is not None:
            rng = "%s–%s" % (_fmt(above, 0), _fmt(nxt, 0))
        else:
            rng = ""
        parts.append({"color": zcolor, "text": ("%s %s" % (zword, rng)).strip()})
    return parts


def _legend(specs, tile, fs):
    """
    Пояснение на весь экран: строка зон и пара строк о величине на каждый
    ряд с зонами. Встаёт под шапку с числами; места мало - без пояснений.
    """
    out = []
    for spec in specs:
        zs = air.zones(spec, base_color=air.GOOD)
        if not zs:
            continue
        kind = air.KINDS.get(air.kind_of(spec["channel"]) or "") or {}
        name = spec.get("label") or kind.get("title") or spec.get("unit") or ""
        parts = _zone_parts(zs)
        # Строка зон переносится (с 1.30): у VOC четыре зоны, и на узком
        # экране строка уходила за правый край. Перенос - между зонами,
        # продолжение - под первой зоной, а не под именем.
        size, gap = 9.0 * fs, 8.0 * fs
        name_w = text_width(name + ":", size, 0.62)
        avail = tile["inner_w"] - 40
        lines, cur, x = [], [], name_w
        for part in parts:
            pw = gap + text_width("●", size, 0.62) + 4 * fs + text_width(part["text"], size, 0.6)
            if cur and x + pw > avail:
                lines.append(cur)
                cur, x = [], name_w
            cur.append(part)
            x += pw
        if cur:
            lines.append(cur)
        out.append({"name": name, "parts": parts, "lines": lines,
                    "indent": round(20 + name_w, 1), "gap": round(gap, 1), "dot": round(4 * fs, 1),
                    "about": _wrap(air.about(spec), tile["inner_w"] - 40, 7.5 * fs, 2)})
    if not out:
        return []
    room = float(tile["chart_h"]) * 0.62
    for with_about in (True, False):
        y = 41 + 23 * fs * (len(specs) - 1) + 24 * fs
        for lg in out:
            lg["y"] = round(y, 1)
            lg["ys"] = []
            for _line in lg["lines"]:
                lg["ys"].append(round(y, 1))
                y += 13 * fs
            lg["about_y"] = []
            if with_about:
                for _line in lg["about"]:
                    lg["about_y"].append(round(y, 1))
                    y += 10.5 * fs
            y += 7 * fs
            lg["end"] = y - 7 * fs - 9 * fs
        if out[-1]["end"] <= room:
            break
        for lg in out:
            lg["about"] = []
    return out


def _series_kind(spec, snap):
    """Что за величина у ряда - для цвета из темы. None - не знаем."""
    kind = air.kind_of(spec.get("channel"))
    if kind:
        return kind
    name = str(spec.get("channel") or "").split("/")[-1].lower()
    unit = str(spec.get("unit") or snap.get("units") or "").lower()
    if "temp" in name or "°" in unit:
        return "temperature"
    if "humid" in name or "влажн" in name:
        return "humidity"
    if "press" in name or "давлен" in name or unit in ("hpa", "мм рт. ст.", "mmhg"):
        return "pressure"
    if "power" in name or unit in ("w", "вт", "kw", "квт"):
        return "power"
    return None


def build_chart(tile, state, history):
    # Подписи значений красятся под подложку, а она зависит от темы:
    # на светлой цвет линии темнеет, на тёмной светлеет.
    theme = tile.get("theme", "light")
    span = parse_duration(tile.get("range", "24h"))
    points = int(tile.get("points", 90))
    specs = [s for s in (tile.get("series", []) or []) if s.get("channel")]

    # На весь экран под шапкой - пояснение к зонам. Раскладываем его
    # заранее: кривая опускается ровно настолько, чтобы не налезать.
    fs_val = float(tile.get("fs", 1) or 1)
    # С 1.35 пояснение - по кнопке «i» в шапке окна (?info=1): на виду
    # только число, слово зоны и сам график.
    legend = _legend(specs, tile, fs_val) if fs_val >= 1.6 and tile.get("info") else []
    band = BAND
    if legend:
        bottom = legend[-1]["end"] + 18 * fs_val
        band = (min(max(BAND[0], bottom / float(tile["chart_h"])), 0.62), BAND[1])

    # 1. сначала забираем все ряды, чтобы посчитать общую сетку
    fetched = []
    for spec in specs:
        snap = state.snapshot(spec["channel"])
        data = history.get(spec["channel"], span, points)
        fetched.append((spec, snap, data))

    # 2. шкала каждого ряда выравнивается по своему шагу (°C - 5, % - 10),
    #    а число делений берём общее: тогда горизонтальные линии совпадут
    scales = []
    for spec, snap, data in fetched:
        values = [v for _, v in data]
        if spec.get("min") is not None and spec.get("max") is not None:
            lo, hi = float(spec["min"]), float(spec["max"])
            step = float(spec.get("grid") or nice_step(lo, hi))
            n = max(int(round((hi - lo) / step)), 1)
            scales.append((lo, hi, step, n))
        else:
            scales.append(grid_bounds(values, spec.get("grid"),
                                      spec.get("unit", snap["units"])))
    divisions = max([s[3] for s in scales], default=0)
    divisions = min(max(divisions, 2), 6)          # 2..6 линий - читаемо

    # Цвета линий (с 1.27): свой у серии сильнее, иначе цвет величины из
    # темы или следующий из её палитры - и так, чтобы линии не сливались.
    colors = palette.series_colors(theme, [
        (spec.get("color"), _series_kind(spec, snap)) for spec, snap, _d in fetched])

    ticks = []
    series_out = []
    for idx, ((spec, snap, data), scale) in enumerate(zip(fetched, scales)):
        values = [v for _, v in data]
        if spec.get("min") is not None and spec.get("max") is not None:
            lo, hi, gstep = scale[0], scale[1], scale[2]
        else:
            lo, hi, gstep, _n = grid_bounds(values, spec.get("grid"),
                                            spec.get("unit", snap["units"]),
                                            divisions=divisions)
        if data and not ticks:
            ticks = hour_ticks(data[0][0], data[-1][0], tile["inner_w"], pad_x=3.0)
        raw = to_float(snap["raw"])
        geom = smooth_path(data, tile["inner_w"], tile["chart_h"], band=band, lo=lo, hi=hi)
        color = colors[idx]
        # Пороги: цвет линии по текущему значению. Задаются от меньшего к
        # большему, побеждает последний подошедший. Только у графика с
        # одной линией: у двух рядов обе краснели вместе, и было не понять,
        # где CO2, а где VOC. Там состояние говорят слово и полосы зон,
        # а линия держит свой цвет.
        multi = len(specs) > 1
        for rule in ([] if multi else (spec.get("thresholds") or [])):
            try:
                if raw is not None and raw >= float(rule["above"]):
                    color = rule.get("color", color)
            except (KeyError, TypeError, ValueError):
                continue
        # Зоны качества воздуха (и любые пороги): что значит это число.
        zs = air.zones(spec, base_color=air.GOOD)
        lvl = air.level(zs, raw)
        word = zs[lvl][2] if lvl is not None else ""
        word_color = label_color(zs[lvl][1], theme) if lvl is not None else ""
        series_out.append({
            "color": color,
            "text_color": spec.get("text_color") or label_color(color, theme),
            "unit": spec.get("unit", snap["units"]),
            "label": spec.get("label", ""),
            "value": _fmt(raw, int(spec.get("digits", 1))),
            "has_value": raw is not None,
            "geom": geom,
            "step": gstep,
            "npoints": len(data),
            "zones": zs,
            "word": word,
            "word_color": word_color,
            "about": air.about(spec),
            "name": spec.get("label") or (air.KINDS.get(air.kind_of(spec["channel"]) or "")
                                          or {}).get("title") or "",
        })
        # Рядов несколько - перед числом его имя тем же цветом, что линия:
        # «CO2 1240 ppm», «VOC 140». Иначе число к линии не привязать.
        series_out[-1]["prefix"] = series_out[-1]["name"] if multi else ""

    # 3. сами линии: одинаковые доли высоты для всех рядов
    hlines = []
    if any(s["geom"] for s in series_out):
        y_top = tile["chart_h"] * band[0]
        y_bot = tile["chart_h"] * band[1]
        for i in range(divisions + 1):
            f = i / float(divisions)
            hlines.append({"y": round(y_bot - f * (y_bot - y_top), 1),
                           "f": f, "edge": i in (0, divisions)})

    # 3а. Полосы зон за линией - у первого ряда, у которого они есть: у
    #     двух рядов шкалы разные, и две раскладки полос спорили бы. Только
    #     в полосе самой кривой: шапку со значком и числами не красим.
    bands = []
    for s in series_out:
        if not s["zones"] or not s["geom"]:
            continue
        lo, hi = s["geom"]["lo"], s["geom"]["hi"]
        y_top = tile["chart_h"] * band[0]
        y_bot = tile["chart_h"] * band[1]

        def py(v, lo=lo, hi=hi, y_top=y_top, y_bot=y_bot):
            return y_bot - (v - lo) / (hi - lo) * (y_bot - y_top)
        for i, (above, zcolor, zword) in enumerate(s["zones"]):
            low = y_bot if above is None else max(y_top, min(y_bot, py(above)))
            nxt = s["zones"][i + 1][0] if i + 1 < len(s["zones"]) else None
            high = y_top if nxt is None else max(y_top, min(y_bot, py(nxt)))
            if low - high < 0.5:
                continue
            bands.append({"y": round(high, 1), "h": round(low - high, 1),
                          "color": zcolor, "word": zword})
        break

    # Слово зоны - левее числа в шапке: «душно   1240 ppm». Ширину числа
    # оцениваем с запасом: впритык слово сливалось с цифрами. Не влезает
    # между значком и числом - не пишем: число и цвет полосы скажут сами.
    for idx, s in enumerate(series_out):
        s["badge_y"] = round(41 + idx * 23 * fs_val, 1)
        size = (17.0 if idx == 0 else 14.0) * fs_val
        right = tile["inner_w"] - 20 - text_width(
            "%s %s %s" % (s["prefix"], s["value"], s["unit"]), size, 0.62) * 1.08 - 12 * fs_val
        s["word_x"] = round(right, 1)
        if s["word"] and right - text_width(s["word"], 12.5 * fs_val, 0.62) < 56 * fs_val:
            s["word"] = ""

    # 4. подписи: без них не понять, что шкала растянута под сами данные -
    #    провал на полградуса выглядит как обвал
    with_time = bool(tile.get("time_labels", False))
    # Правая шкала стоит у того же края, что и числа рядов в шапке, и её
    # верхние подписи («1500») садились на «VOC 471». Подпись, чей верх
    # выше низа последней строки чисел, не пишем (с 1.30): линия сетки
    # остаётся, а значение и так видно у соседних.
    numbers_bottom = (series_out[-1]["badge_y"] + 4 * fs_val) if series_out else 0
    axis_top = 9.5 * fs_val * 0.75 + 3
    for idx, s in enumerate(series_out):
        s["labels"] = []
        if not s["geom"]:
            continue
        lo, hi = s["geom"]["lo"], s["geom"]["hi"]
        digits = label_digits(s.get("step") or ((hi - lo) / max(len(hlines) - 1, 1)))
        for hl in hlines:
            # Нижнюю границу показываем всегда: без неё непонятно, от чего
            # отсчитывается шкала. Раньше её прятали ради строки часов -
            # теперь вместо этого убираются крайние подписи часов, они и
            # были причиной наложения.
            if idx > 0 and hl["y"] - axis_top < numbers_bottom + 2:
                continue
            s["labels"].append({"y": hl["y"],
                                "text": _fmt(lo + hl["f"] * (hi - lo), digits)})
        s["span"] = "%s–%s %s" % (_fmt(lo, digits), _fmt(hi, digits), s["unit"])

    # Часы. Нижняя подпись шкалы стоит на той же строке, что и часы: обе
    # на y = высота * 0.82 - 3. Слева и справа они налезают друг на друга,
    # и проигрывает шкала - а она важнее. Без нижней границы непонятно, от
    # чего вообще отсчитываются значения, тогда как часов на графике десяток
    # и потеря пары крайних не стоит ничего.
    #
    # Поэтому шкала занимает своё место первой, а часы, попавшие под неё,
    # выбрасываются. Считается здесь: в шаблоне ширину текста не измерить.
    with_grid = bool(tile.get("grid_labels", False))
    axis_fs = 9.5 * float(tile.get("fs", 1) or 1)
    reserved = []
    if with_grid:
        for idx, s in enumerate(series_out):
            if not s["labels"]:
                continue
            # Нижняя подпись - последняя в списке: сетка идёт снизу вверх.
            text = s["labels"][0]["text"]
            width = text_width(text, axis_fs)
            if idx == 0:                       # первая серия слева
                reserved.append((7.0, 7.0 + width))
            else:                              # остальные справа
                right = tile["inner_w"] - 7.0
                reserved.append((right - width, right))

    def collides(left, right):
        # Просвет в 4 px: подписи, стоящие впритык, читаются как одно число.
        return any(left < box[1] + 4 and right > box[0] - 4 for box in reserved)

    times = []
    for tk in ticks:
        if not tk["major"]:
            continue
        lx, anchor = edge_anchor(tk["x"], tile["inner_w"])
        if with_grid and anchor != "middle":
            continue
        # Без минут: они всегда нулевые, а на узкой плитке каждая
        # лишняя пара знаков отнимает место у соседней отметки.
        text = "%02d" % tk["hour"]
        half = text_width(text, axis_fs) / 2.0
        if collides(lx - half, lx + half):
            continue
        times.append({"x": round(lx, 1), "anchor": anchor, "text": text})

    note = ""
    if series_out and series_out[0].get("span"):
        note = series_out[0]["span"]

    # Толщина линии растёт медленнее кегля. На полном экране fs доходит до
    # 2.4, и линия в 5.8 px выглядит маркером: показатель 0.45 даёт на
    # плитке прежние 2.4, а во весь экран - 3.5.
    fs = float(tile.get("fs", 1) or 1)
    line_w = round(2.4 * max(fs, 1.0) ** 0.45, 2)

    return {"series": series_out, "ticks": ticks, "hlines": hlines,
            "bands": bands, "legend": legend,
            "times": times, "scale_note": note, "line_w": line_w,
            "title_dx": round(20 + text_width(tile.get("title", ""), 15) + 9, 1),
            "grid_labels": bool(tile.get("grid_labels", False)),
            "time_labels": bool(tile.get("time_labels", False)),
            "show_span": bool(tile.get("show_span", False)),
            "range_label": tile.get("range", "24h")}


#: Цвет кривой прогноза. Один на всю плитку - серий тут не бывает.
FORECAST_LINE = "#3B8FD4"


def build_forecast(tile, state):
    """
    Погода: слева текущая, дальше кривая прогноза по часам.

    Данные не из базы истории, а из каналов виртуального устройства - это
    прогноз, а не прошлое, и wb-mqtt-db тут ни при чём.

    Ряды приходят одной строкой на 24 значения (temp_series, code_series,
    precip_prob_series, cloud_series). Старый формат с отдельными каналами
    temp_00…temp_NN поддерживается как запасной: у кого-то устройство ещё
    не обновлено.
    """
    dev = tile.get("device", "weather")
    period = (tile.get("period") or "").strip().lower()
    if period == "12h":
        hours = 12
    elif period == "24h":
        hours = 24
    else:
        hours = int(tile.get("hours", 12))
    daily_n = 3 if period == "3d" else (7 if period == "7d" else 0)
    snaps = []

    def val(name):
        snap = state.snapshot("%s/%s" % (dev, name))
        snaps.append(snap)
        return snap

    cur = to_float(val("temperature")["raw"])
    desc_snap = val("description")
    hum = to_float(val("humidity")["raw"])
    press = to_float(val("pressure")["raw"])
    wind = to_float(val("windspeed")["raw"])
    ok_raw = (val("forecast_ok")["raw"] or "").strip()

    temps = parse_series(val("temp_series")["raw"], hours)
    codes = parse_series(val("code_series")["raw"], hours)
    probs = parse_series(val("precip_prob_series")["raw"], hours)
    rains = parse_series(val("precip_series")["raw"], hours)
    clouds = parse_series(val("cloud_series")["raw"], hours)
    start_hour = parse_iso_hour(val("forecast_start")["raw"])

    now = time.time()
    if not [v for v in temps if v is not None]:
        # Запасной путь: устройство старого образца, ряды не публикует
        temps = []
        for i in range(hours):
            snap = state.snapshot("%s/temp_%02d" % (dev, i))
            snaps.append(snap)
            temps.append(to_float(snap["raw"]))

    points = [(now + i * 3600.0, v)
              for i, v in enumerate(temps) if v is not None]

    inner_w = tile.get("inner_w") or 354
    chart_h = tile.get("chart_h") or 170
    pad_x = 3.0

    # Суточный прогноз (3д/7д): колонки дней вместо почасовой кривой.
    days = []
    if daily_n:
        days = _build_days((val("daily_start")["raw"] or "").strip(),
                           parse_series(val("daily_tmin_series")["raw"], daily_n),
                           parse_series(val("daily_tmax_series")["raw"], daily_n),
                           parse_series(val("daily_code_series")["raw"], daily_n),
                           parse_series(val("daily_precip_series")["raw"], daily_n),
                           inner_w, chart_h)
        points = []   # в суточном режиме почасовая кривая не рисуется

    geom, hlines, times, marks, ticks = None, [], [], [], []
    bars, sky, icons = [], [], []
    if len(points) >= 2:
        values = [v for _, v in points]
        # та же сетка, что у обычных графиков: шаг от размаха, 2-5 делений
        _lo, _hi, _step, n = grid_bounds(values, tile.get("grid"), "°C", target=3)
        divisions = max(2, min(n, 5))
        lo, hi, step, _n = grid_bounds(values, tile.get("grid"), "°C",
                                       divisions=divisions, target=3)
        geom = smooth_path(points, inner_w, chart_h, band=BAND, pad_x=pad_x,
                           lo=lo, hi=hi)

        y_top = chart_h * BAND[0]
        y_bot = chart_h * BAND[1]
        digits = label_digits(step)
        with_time = bool(tile.get("time_labels", True))
        for i in range(divisions + 1):
            f = i / float(divisions)
            # Нижняя подпись шкалы остаётся. Раньше её стирали, чтобы
            # освободить строку часам, - но без нижней границы непонятно,
            # от чего отсчитывается кривая, а часов тут десяток. Теперь
            # уступают часы, как и на обычных графиках.
            hlines.append({"y": round(y_bot - f * (y_bot - y_top), 1),
                           "edge": i in (0, divisions),
                           "text": _fmt(lo + f * (hi - lo), digits)})

        span_t = points[-1][0] - points[0][0]

        def px(t):
            return pad_x + (t - points[0][0]) / span_t * (inner_w - 2 * pad_x)

        def py(v):
            return y_bot - (v - lo) / max(hi - lo, 1e-6) * (y_bot - y_top)

        step_h = 3 if len(points) >= 9 else 2
        if start_hour is None:
            start_hour = time.localtime(now).tm_hour

        # Место, занятое нижней подписью шкалы: она стоит на той же строке,
        # что и часы, у левого края. Часы, попавшие под неё, выбрасываются.
        axis_fs = 9.5 * float(tile.get("fs", 1) or 1)
        reserved = []
        if with_time and hlines and hlines[0]["text"]:
            reserved.append((7.0, 7.0 + text_width(hlines[0]["text"], axis_fs)))

        def collides(left, right):
            # Просвет в 4 px: подписи впритык читаются как одно число.
            return any(left < b + 4 and right > a - 4 for a, b in reserved)

        for i, (stamp, _v) in enumerate(points):
            x = px(stamp)
            # вертикаль на каждый час, как у обычных графиков; подписанные
            # часы выделены чуть заметнее
            if 2 < x < inner_w - 2:
                ticks.append({"x": round(x, 1), "major": i % step_h == 0})
            if i % step_h == 0:
                lx, anchor = edge_anchor(x, inner_w)
                text = "%02d" % ((start_hour + i) % 24)
                width = text_width(text, axis_fs)
                left = lx if anchor == "start" else (
                    lx - width if anchor == "end" else lx - width / 2.0)
                if collides(left, left + width):
                    continue
                times.append({"x": round(lx, 1), "anchor": anchor,
                              "text": text})

        # Экстремумы отмечаем только точками: значения и так читаются по
        # шкале слева, а подписи у самого края вылезали за плитку.
        for kind, target in (("max", max(values)), ("min", min(values))):
            idx = values.index(target)
            marks.append({"kind": kind,
                          "x": round(px(points[idx][0]), 1),
                          "y": round(py(target), 1)})

        # --- осадки и облачность -------------------------------------------
        # Дождь - столбики от нижней линии: высота по вероятности, насыщенность
        # по количеству. Вероятность отвечает на «брать ли зонт», количество -
        # на «насколько промокну», и путать их не стоит.
        half = (inner_w - 2 * pad_x) / max(len(points) - 1, 1) / 2.0
        for i in range(len(points)):
            prob = probs[i] if i < len(probs) else None
            if not prob:
                continue
            mm = (rains[i] if i < len(rains) else None) or 0.0
            x = px(points[i][0])
            h = (y_bot - y_top) * 0.42 * min(prob, 100.0) / 100.0
            bars.append({"x": round(x - half * 0.72, 1),
                         "w": round(half * 1.44, 1),
                         "y": round(y_bot - h, 1),
                         "h": round(h, 1),
                         # 0.2 мм/ч это морось, 2 мм/ч уже настоящий дождь
                         "opacity": round(0.28 + 0.42 * min(mm / 2.0, 1.0), 2)})

        # Облачность - полоса под верхней границей: чем плотнее, тем серее.
        # Отдельной шкалы не нужно, это фон, а не данные для чтения.
        for i in range(len(points)):
            cloud = clouds[i] if i < len(clouds) else None
            if cloud is None:
                continue
            x = px(points[i][0])
            sky.append({"x": round(x - half, 1), "w": round(half * 2, 1),
                        "opacity": round(0.06 + 0.30 * cloud / 100.0, 3)})

        # Значок по коду погоды: раз в step_h часов, чтобы не рябило
        for i in range(0, len(points), step_h):
            code = codes[i] if i < len(codes) else None
            if code is None:
                continue
            hour = (start_hour + i) % 24
            icons.append({"x": round(px(points[i][0]), 1),
                          "name": wmo_icon(code, 6 <= hour < 21)})

    # Скрипт дописывает ветер в описание, а он и так есть отдельной цифрой -
    # убираем дубль и подрезаем строку под ширину плитки.
    desc = (desc_snap["raw"] or "").strip()
    desc = re.sub(r",\s*ветер\b.*$", "", desc).strip()
    desc_full = desc
    avail = max((tile.get("inner_w") or 354) - 84, 60)
    if text_width(desc, 13.5) > avail:
        while desc and text_width(desc + "…", 13.5) > avail:
            desc = desc[:-1]
        desc = desc.rstrip(" ,") + "…"

    # Когда дождь ожидается, это важнее давления: строка снизу и так тесная
    rain_note = ""
    if (val("rain_expected")["raw"] or "").strip() in ("1", "true", "True"):
        hrs = to_float(val("rain_in")["raw"])
        prob = to_float(val("precip_prob_max_12h")["raw"])
        if hrs is not None:
            rain_note = "дождь через %s ч" % _fmt(hrs, 0)
            if prob:
                rain_note += ", %s %%" % _fmt(prob, 0)

    bits = []
    if hum is not None:
        bits.append("%s %%" % _fmt(hum, 0))
    if press is not None:
        bits.append("%s мм" % _fmt(press, 0))
    if wind is not None:
        bits.append("%s км/ч" % _fmt(wind, 0))

    return {
        "on": False,
        "now_temp": ("%s°" % _fmt(cur, 1)) if cur is not None else "--",
        "short": ("%s°" % _fmt(cur, 1)) if cur is not None else "",
        "desc": desc,
        # Полное описание нужно адаптивной раскладке: старое усечённое desc
        # остаётся для совместимости, но больше не ограничивает новые строки.
        "desc_full": desc_full,
        "extra": " · ".join(bits),
        # Широкие часы показывают каждый показатель на своей строке;
        # компактные плитки и полный прогноз используют прежний extra.
        "extra_parts": bits,
        "geom": geom,
        "marks": marks,
        "bars": bars,
        "sky": sky,
        "icons": icons,
        "icon_now": wmo_icon(to_float(val("code_series")["raw"].split(",")[0])
                             if (val("code_series")["raw"] or "").strip() else None,
                             6 <= time.localtime(now).tm_hour < 21),
        "rain_note": rain_note,
        "hlines": hlines,
        "ticks": ticks,
        "times": times,
        # Толщина линии растёт медленнее кегля: во весь экран fs доходит до
        # 2.4, и линия в 5.8 px выглядит маркером. То же правило, что у
        # обычных графиков.
        "line_w": round(2.4 * max(float(tile.get("fs", 1) or 1), 1.0) ** 0.45, 2),
        # Цвет подписи выводится из цвета кривой с оглядкой на тему, а не
        # зашит числом: на тёмной подложке тёмно-синяя цифра не читалась.
        "label_color": label_color(FORECAST_LINE, tile.get("theme", "light")),
        "grid_labels": bool(tile.get("grid_labels", True)),
        "time_labels": bool(tile.get("time_labels", True)),
        "hours": len(points),
        "days": days,
        "stale_forecast": ok_raw in ("0", "false", "False"),
        "status": " · ".join(bits),
        "snaps": snaps,
    }


DAY_ABBR = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")


def _build_days(start_iso, tmin, tmax, codes, precips, inner_w, chart_h):
    """Колонки суточного прогноза: столбик от минимума до максимума дня."""
    n = max(len(tmax or []), len(tmin or []), len(codes or []))
    if not n:
        return []
    base = None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", (start_iso or "").strip())
    if m:
        try:
            base = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            base = None
    tmin = (tmin or [])[:n]
    tmax = (tmax or [])[:n]
    codes = (codes or [])[:n]
    precips = (precips or [])[:n]
    if not any(v is not None for v in tmax + tmin):
        return []
    lo = min((v for v in tmin if v is not None), default=0)
    hi = max((v for v in tmax if v is not None), default=1)
    span = max(hi - lo, 1e-6)
    y_top = chart_h * 0.28
    y_bot = chart_h * 0.70
    step = (inner_w - 8.0) / n
    bar_w = round(min(step * 0.5, 30.0), 1)
    days = []
    for i in range(n):
        hi_t = tmax[i]
        lo_t = tmin[i]
        code = codes[i]
        prec = precips[i]
        d = {"x": round(4.0 + step * i + step / 2.0, 1), "bar_w": bar_w}
        if i < n - 1:
            d["sep_x"] = round(4.0 + step * (i + 1), 1)
        if base:
            d["label"] = DAY_ABBR[base.weekday()]
            d["date"] = base.day
            base += datetime.timedelta(days=1)
        if hi_t is not None and lo_t is not None:
            d["ymax"] = round(y_top + (hi - hi_t) / span * (y_bot - y_top), 1)
            d["ymin"] = round(y_top + (hi - lo_t) / span * (y_bot - y_top), 1)
        d["tmax"] = ("%s°" % _fmt(hi_t, 0)) if hi_t is not None else "--"
        d["tmin"] = ("%s°" % _fmt(lo_t, 0)) if lo_t is not None else "--"
        d["icon"] = wmo_icon(code, True)
        d["precip"] = ("%s мм" % _fmt(prec, 1)) if (prec is not None and prec > 0) else None
        days.append(d)
    return days


def build_ac(tile, state):
    """
    Кондиционер: крупно уставка, в углу фактическая температура,
    снизу режим и скорость вентилятора.
    """
    dev = tile.get("device", "")
    snaps = []

    def val(name):
        snap = state.snapshot("%s/%s" % (dev, name))
        snaps.append(snap)
        return snap

    power_raw = (val("power")["raw"] or "").strip()
    on = is_on(power_raw)
    mode = (val("mode")["raw"] or "").strip()
    cur = to_float(val("current_temp")["raw"])
    tgt = to_float(val("target_temp")["raw"])
    fan = (val("fan_mode")["raw"] or "").strip()
    quiet_raw = (val("quiet")["raw"] or "").strip()
    quiet = is_on(quiet_raw)

    lo = float(tile.get("temp_min", 16))
    hi = float(tile.get("temp_max", 30))

    swing_snap, swing_h_snap = val("swing_mode"), val("swing_h_mode")
    swing = (swing_snap["raw"] or "").strip()
    swing_h = (swing_h_snap["raw"] or "").strip()
    swinging = swing not in ("", "off", "0") or swing_h not in ("", "off", "0")
    louver = louver_glyph(swing, AC_SWING_DEG, vertical=True) if on else None
    louver_h = louver_glyph(swing_h, AC_SWING_H_DEG, vertical=False) if on else None

    # Режим показывает значок, поэтому словом его не дублируем - в строке
    # остаётся только то, чего значком не передать.
    bits = []
    if fan:
        bits.append("вент. " + AC_FAN_RU.get(fan, fan))
    if quiet:
        bits.append("тихо")

    target_num = _fmt(tgt, 0) if tgt is not None else "--"
    big = 30.0
    return {
        "on": on,
        "mode": mode,
        "icon": tile.get("icon") or AC_MODE_ICON.get(mode, "snow"),
        "target_num": target_num,
        "deg_dx": round(text_width(target_num, big) / 2.0 + 1.0, 1),
        "target": ("%s°" % target_num) if tgt is not None else "--",
        "current": ("%s°" % _fmt(cur, 1)) if cur is not None else "",
        "short": ("%s°" % _fmt(cur, 1)) if cur is not None else "",
        # половинная плитка: одной строкой «сейчас → уставка»
        "short_min": (("%s° → %s°" % (_fmt(cur, 1), target_num)) if cur is not None
                      else "→ %s°" % target_num) if on else "выкл",
        "status": (" · ".join(bits) if on else "Выключен"),
        "mode_ru": AC_MODE_RU.get(mode, mode),
        "swinging": swinging,
        "louver": louver,
        "louver_h": louver_h,
        "room": tile.get("room", ""),
        "always_status": True,
        "lo": lo, "hi": hi,
        "wheel": build_wheel(tile.get("inner_w") or 170,
                             tile.get("chart_h") or 170, lo, hi, tgt),
        # Залитое колесо (с 1.15). Старая дуга остаётся для плиток, куда
        # колесо не помещается: половинной высоты и мелких.
        # Кегль колеса - по меньшей стороне: на высокой плитке fs считается
        # от высоты, и цифры в узкую ширину не влезали.
        # look: classic (с 1.23) - прежние дуга на плитке и пульт со
        # шкалой, как до 1.15.
        # Колесо по образцу Haier (с 1.37): ось над плиткой, нижняя дуга,
        # светится отрезок «сейчас - уставка», кружки вентилятора и жалюзи.
        # look: disk - залитое колесо в углу (1.15-1.36), classic - дуга.
        "arc": build_arc(tile.get("inner_w") or 170, tile.get("chart_h") or 170,
                         min(float(tile.get("fs") or 1),
                             max(1.0, (tile.get("inner_w") or 170) / 170.0)),
                         mode, on, tgt, cur, lo, hi, fan=fan, quiet=quiet,
                         swing=swing if swing_snap["known"] else None,
                         swing_h=swing_h if swing_h_snap["known"] else None,
                         step=float(tile.get("step", 1) or 1))
               if tile.get("look") not in ("disk", "classic") and tile.get("view") != "pad" else None,
        "disk": None if tile.get("look") == "classic" else build_disk(
                           tile.get("inner_w") or 170, tile.get("chart_h") or 170,
                           min(float(tile.get("fs") or 1),
                               max(1.0, (tile.get("inner_w") or 170) / 170.0)),
                           mode, on, tgt, cur, lo, hi,
                           fan=fan, quiet=quiet,
                           swing=swing if swing_snap["known"] else None,
                           swing_h=swing_h if swing_h_snap["known"] else None,
                           pad=tile.get("view") == "pad",
                           step=float(tile.get("step", 1) or 1)),
        # Пульт на весь экран (с 1.16): своя раскладка по форме экрана.
        # С 1.39 - тем же колесом линиями, что плитка; look: disk - прежний.
        "screen": (build_screen if tile.get("look") == "disk" else build_screen_arc)(
                               tile.get("inner_w") or 390, tile.get("chart_h") or 844,
                               mode, on, tgt, cur, lo, hi, fan=fan, quiet=quiet,
                               swing=swing if swing_snap["known"] else None,
                               swing_h=swing_h if swing_h_snap["known"] else None,
                               step=float(tile.get("step", 1) or 1))
                  if tile.get("view") == "pad" and tile.get("look") != "classic" else None,
        "enabled": on,
        "reach": None,
        "snaps": snaps,
    }

@tile("chart")
class Chart(Tile):
    """
    График. Ролей нет: каналы здесь равноправные ряды, а не смыслы.
    Зато нужна история - единственная плитка, которой она нужна.
    """

    element = chart_element
    roles = element.metadata.ROLES
    editor_bindings = element.metadata.EDITOR_BINDINGS
    editor_properties = element.metadata.EDITOR_PROPERTIES

    @staticmethod
    def channels(conf):
        return set(s["channel"] for s in (conf.get("series") or [])
                   if isinstance(s, dict) and s.get("channel"))

    def prepare(self, ctx):
        data = build_chart(ctx.conf, ctx.state, ctx.history)
        # Снимки собираем сами: сборщик о них не знает, а без них плитка
        # не отметится как «нет данных».
        for spec in (ctx.conf.get("series") or []):
            if isinstance(spec, dict) and spec.get("channel"):
                ctx.snaps.append(ctx.state.snapshot(spec["channel"]))
        data["on"] = False
        return data

    def zones(self, ctx, data):
        # Управлять нечем, но раскрыться на весь экран график должен.
        return [Zone("expand", "all")]


@tile("forecast")
class Forecast(Tile):
    """Погода: одно виртуальное устройство, два десятка каналов."""
    element = forecast_element
    roles = element.metadata.ROLES
    editor_bindings = element.metadata.EDITOR_BINDINGS
    editor_properties = element.metadata.EDITOR_PROPERTIES



    @staticmethod
    def channels(conf):
        return set(forecast_channels(conf))

    def prepare(self, ctx):
        data = build_forecast(ctx.conf, ctx.state)
        ctx.snaps.extend(data.pop("snaps", []) or [])
        # Описание и показатели - разные данные и разные строки. Каждая
        # подгоняется независимо, поэтому длинное описание не уменьшает extra.
        data["weather_desc"] = data["rain_note"] or data["desc_full"]
        fs = float(ctx.conf.get("fs", 1) or 1)
        width = float(ctx.conf.get("inner_w") or 354)
        data["forecast_desc_fit"] = _fit_weather_text(
            data["weather_desc"], max(width - 84, 60), 13.5 * fs, 8 * fs)
        title = ctx.conf.get("title") or ""
        title_w = text_width(title, 15 * fs)
        extra_w = max(width - 56 - title_w, 60)
        data["forecast_extra_fit"] = _fit_weather_text(
            data["extra"], extra_w, 13.5 * fs, 8 * fs)
        return data

    def zones(self, ctx, data):
        return [Zone("expand", "all")]


#: Высота цифр Inter относительно кегля: по ней центрируются строки
#: одиночных режимов clock (1.79.1), как и в esp32-panel 0.12.2.
_CAP = 0.73


def _fill_text(text, role, x, y, size, anchor, fit_w, cls, style=""):
    fit = _fit_weather_text(text, fit_w, size, min(size, 6.5))
    return {"kind": "text", "text": text, "role": role, "x": round(x, 1),
            "y": round(y, 1), "size": fit["size"], "anchor": anchor,
            "fit_w": round(fit_w, 1), "length": fit["length"], "cls": cls,
            "style": style}


def _short_date(date, size, width):
    """«сб, 14 ноября» -> «сб, 14», если полная дата не помещается."""
    if text_width(date, size) > width and " " in date:
        return date.rsplit(" ", 1)[0]
    return date


def _clock_fill(w, h, time_s, date_s, x0=0.0):
    """Время и дата на всю область w×h, а не блок 1×1 в её центре."""
    big = "letter-spacing:-1.5px;font-variant-numeric:tabular-nums"
    if h < 100 and w >= 260:
        # Низкая широкая: в две строки время было бы мелким - ставим рядом.
        ds = min(21.0, h * 0.26)
        dw, gap = text_width(date_s, ds), 14
        tfit = _fit_weather_text(time_s, w * 0.9 - dw - gap, h * 0.70, 10)
        tw = text_width(time_s, tfit["size"])
        left = x0 + (w - tw - gap - dw) / 2.0
        base = h / 2.0 + _CAP * tfit["size"] / 2.0
        return [_fill_text(time_s, "time", left, base, tfit["size"], "start",
                           w * 0.9 - dw - gap, "wnow", big),
                _fill_text(date_s, "date", left + tw + gap, base, ds, "start",
                           dw + 0.2, "status", "font-weight:500")]
    with_date = h >= 56
    ts = _fit_weather_text(time_s, w * 0.88, h * (0.60 if h < 100 else 0.52), 10)["size"]
    ds = max(11.0, min(26.0, ts * 0.24)) if with_date else 0
    gap = 0.26 * ts if with_date else 0
    block = _CAP * ts + gap + _CAP * ds
    base = (h - block) / 2.0 + _CAP * ts
    cx = x0 + w / 2.0
    out = [_fill_text(time_s, "time", cx, base, ts, "middle", w * 0.88, "wnow", big)]
    if with_date:
        date_s = _short_date(date_s, ds, w * 0.9)
        out.append(_fill_text(date_s, "date", cx, base + gap + _CAP * ds, ds,
                              "middle", w * 0.9, "status", "font-weight:500"))
    return out


def _weather_row(w, h, want, temp, icon, x0=0.0):
    """Значок и температура: в низкой области строкой, в высокой - столбиком."""
    if h >= 100:
        isz, gap = h * 0.28, h * 0.07
        fit = _fit_weather_text(temp, w * 0.9, want, 10)
        top = (h - isz - gap - _CAP * fit["size"]) / 2.0
        cx = x0 + w / 2.0
        return [{"kind": "icon", "role": "icon", "name": icon, "x": round(cx - isz / 2, 1),
                 "y": round(top, 1), "size": round(isz, 1)},
                _fill_text(temp, "temp", cx, top + isz + gap + _CAP * fit["size"],
                           fit["size"], "middle", w * 0.9, "wnow", "letter-spacing:-1px")]
    isz, gap = min(want * 0.7, h * 0.5), want * 0.18
    fit_w = w * 0.92 - isz - gap
    fit = _fit_weather_text(temp, fit_w, want, 10)
    left = x0 + (w - isz - gap - fit["width"]) / 2.0
    return [{"kind": "icon", "role": "icon", "name": icon, "x": round(left, 1),
             "y": round(h / 2.0 - isz / 2, 1), "size": round(isz, 1)},
            _fill_text(temp, "temp", left + isz + gap, h / 2.0 + _CAP * fit["size"] / 2,
                       fit["size"], "start", fit_w, "wnow", "letter-spacing:-1px")]


def _weather_fill(w, h, data, x0=0.0):
    """
    Погода на всю область. None - область близка к эталонным блокам
    low/square, и масштаб уже заполняет её.
    """
    temp, icon = data["now_temp"], data.get("icon_now") or "sun"
    if w < 130 and h < 100:
        return _weather_row(w, h, h * 0.42, temp, icon, x0)
    if w < 260 or w / float(h) < 1.6:
        return None
    low = h < 100
    col = w / 2.0
    out = _weather_row(col, h, h * (0.50 if low else 0.28), temp, icon, x0)
    lines = []
    if data.get("weather_desc"):
        lines.append(("desc", data["weather_desc"]))
    parts = data.get("extra_parts") or []
    if low or not parts:
        lines.append(("extra", data.get("extra") or "—"))
    else:
        lines += [("metric", part) for part in parts[:3]]
    size = h * 0.17 if low else min(21.0, h * 0.11)
    step = size * 1.45
    top = (h - step * (len(lines) - 1) - _CAP * size) / 2.0 + _CAP * size
    for i, (role, text) in enumerate(lines):
        out.append(_fill_text(text, role, x0 + col + 4, top + i * step, size, "start",
                              w - col - 16, "status", "font-weight:500"))
    return out


@tile("clock")
class Clock(Forecast):
    """Крупные часы и текущая погода; раскрытие показывает прогноз."""
    element = clock_element
    roles = element.metadata.ROLES
    editor_bindings = element.metadata.EDITOR_BINDINGS
    editor_properties = element.metadata.EDITOR_PROPERTIES


    def prepare(self, ctx):
        data = super().prepare(ctx)
        data["clock_time"], data["clock_date"] = clock_now()
        # view=pad — служебный маршрут полного прогноза. Пользовательский
        # view описывает состав плитки и больше с ним не смешивается.
        requested = ctx.conf.get("view")
        data["view"] = "pad" if requested == "pad" else None
        data["clock_mode"] = requested if requested in ("clock", "clock_weather", "weather") else "clock_weather"
        data["title"] = ctx.conf.get("title") or "Часы"
        data["title_lines"] = [data["title"]]
        data["title_low"] = [data["title"]]

        grid_w = float(ctx.conf.get("w") or 1)
        grid_h = float(ctx.conf.get("h") or 1)
        ratio = grid_w / grid_h if grid_h > 0 else 2
        if grid_h <= 0.5:
            layout = "low"
        elif ratio > 1.2:
            layout = "wide"
        elif ratio < 0.6:
            layout = "tower"
        elif ratio < 0.85:
            layout = "tall"
        else:
            layout = "square"
        data["clock_layout"] = layout

        # Независимые базовые представления. Композиция меняет только их
        # transform, поэтому 2×2 и 1.5×1.5 не получают отдельной разметки.
        data["clock_low_time_fit"] = _fit_weather_text(data["clock_time"], 136, 42, 30)
        data["clock_half_time_fit"] = _fit_weather_text(data["clock_time"], 154, 56, 38)
        data["clock_square_time_fit"] = _fit_weather_text(data["clock_time"], 154, 64, 46)
        data["clock_low_temp_fit"] = _fit_weather_text(data["now_temp"], 112, 28, 20)
        data["clock_half_temp_fit"] = _fit_weather_text(data["now_temp"], 94, 28, 20)
        data["clock_square_temp_fit"] = _fit_weather_text(data["now_temp"], 94, 44, 26)
        data["clock_low_desc_fit"] = _fit_weather_text(data["weather_desc"], 153, 10, 6.5)
        data["clock_half_desc_fit"] = _fit_weather_text(data["weather_desc"], 140, 10.5, 7)
        data["clock_square_desc_fit"] = _fit_weather_text(data["weather_desc"], 144, 12, 8)
        data["clock_low_extra_fit"] = _fit_weather_text(data["extra"] or "—", 153, 9.5, 6.5)
        data["clock_half_extra_fit"] = _fit_weather_text(data["extra"] or "—", 140, 9, 6.5)
        temp = data["clock_half_temp_fit"]
        group_w = 24 + 12 + temp["width"]
        data["clock_half_icon_x"] = round((170 - group_w) / 2.0, 1)
        data["clock_half_temp_x"] = round(data["clock_half_icon_x"] + 36, 1)
        data["clock_metrics"] = [
            {"text": part, "fit": _fit_weather_text(part, 150, 11, 7)}
            for part in (data["extra_parts"] or ["—"])]

        # Одиночные режимы заполняют всю плитку (1.79.1). Комбинированный -
        # прежняя композиция: 1×1 - два поля 1×0.5, 2×1 - два 1×1,
        # 2×0.5 - два 1×0.5. Узкая 1×0.5 делится на половины с крупным
        # временем и строкой погоды, а не уменьшает сборку 2×0.5 вдвое.
        pw = float(ctx.conf.get("inner_w") or 170)
        ph = float(ctx.conf.get("inner_h") or 170)
        data["clock_fill"] = None
        if data["clock_mode"] == "clock":
            data["clock_fill"] = _clock_fill(pw, ph, data["clock_time"], data["clock_date"])
        elif data["clock_mode"] == "weather":
            data["clock_fill"] = _weather_fill(pw, ph, data)
        elif layout == "low" and pw < 260:
            half = pw / 2.0
            data["clock_fill"] = (
                _clock_fill(half, ph, data["clock_time"], data["clock_date"])
                + _weather_fill(half, ph, data, half))
            data["clock_fill_split"] = round(half, 1)
        return data


@tile("ac")
class Ac(Tile):
    """Кондиционер: то же устройство целиком, плюс словари режимов."""

    element = ac_element
    roles = element.metadata.ROLES
    editor_bindings = element.metadata.EDITOR_BINDINGS
    editor_properties = element.metadata.EDITOR_PROPERTIES

    @staticmethod
    def channels(conf):
        return set(ac_channels(conf))

    #: Каналы, в которые пульт кондиционера пишет. Ролей у них нет -
    #: прибор описан одним полем device, а не десятком каналов, - поэтому
    #: список объявлен здесь, рядом с плиткой, а не в белом списке веб-слоя.
    WRITES = ("power", "mode", "target_temp", "fan_mode", "quiet", "turbo",
              "preset", "swing_mode", "swing_h_mode")

    @staticmethod
    def writes(conf):
        dev = conf.get("device")
        if not dev:
            return set()
        return set("/devices/%s/controls/%s/on" % (dev, name)
                   for name in Ac.WRITES)

    def prepare(self, ctx):
        data = build_ac(ctx.conf, ctx.state)
        ctx.snaps.extend(data.pop("snaps", []) or [])
        return data

    @staticmethod
    def _top(dev, name):
        return "/devices/%s/controls/%s/on" % (dev, name) if dev else None

    def zones(self, ctx, data):
        dev = ctx.opt("device")
        if not dev:
            return []
        return [Zone("toggle", "all", topic=self._top(dev, "power"),
                     write={"on": "1", "off": "0"}),
                Zone("pad", "long", pad="ac")]

    def pad(self, ctx, data):
        dev = ctx.opt("device")
        if not dev:
            return {}
        return {
            "ac_target": self._top(dev, "target_temp"),
            "ac_mode": self._top(dev, "mode"),
            "ac_fan": self._top(dev, "fan_mode"),
            "ac_quiet": self._top(dev, "quiet"),
            "ac_swing": self._top(dev, "swing_mode"),
            "ac_swing_h": self._top(dev, "swing_h_mode"),
            "ac_swing_now": (ctx.dev("swing_mode") or "").strip(),
            "ac_swing_h_now": (ctx.dev("swing_h_mode") or "").strip(),
            "ac_lo": str(data.get("lo", 16)),
            "ac_hi": str(data.get("hi", 30)),
            "ac_step": str(ctx.opt("step", 1)),
            "ac_now": data.get("target_num", "--"),
            "ac_cur": data.get("current", ""),
            "ac_mode_now": data.get("mode", ""),
            "ac_fan_now": (ctx.dev("fan_mode") or "").strip(),
            "ac_quiet_now": "1" if "тихий" in (data.get("status") or "") else "0",
            "look": "classic" if ctx.opt("look") == "classic" else None,
        }


# ---------------------------------------------------------------- телевизор

#: Кнопки пульта. Имена совпадают с контролами моста wb-tv: там они тоже
#: заданы конфигом, и менять их в двух местах пришлось бы одинаково.
TV_KEYS = ("up", "down", "left", "right", "ok", "back", "home", "source",
           "vol_up", "vol_down", "mute", "play_pause", "rewind", "forward")

#: Что публикует мост в контрол state и как это назвать по-русски.
TV_STATE_RU = {"on": "Включён", "standby": "Ожидание", "offline": "Выключен"}


def tv_apps(tile):
    """
    Приложения плитки: [(контрол, подпись)].

    В конфиге панели лежат только имена контролов и порядок, а
    соответствие «контрол → appId» живёт в конфиге моста: appId это
    свойство телевизора, панели о нём знать незачем.

        apps:
          - {control: app_kinopoisk, title: Кинопоиск}
          - app_rutube            # подписью станет имя контрола
    """
    out = []
    for item in (tile.get("apps") or []):
        if isinstance(item, dict):
            control = item.get("control") or item.get("app")
            if control:
                out.append((str(control), str(item.get("title") or control)))
        elif item:
            out.append((str(item), str(item)))
    return out


def build_tv(tile, state):
    """
    Телевизор: обводка по питанию, под названием - что сейчас на экране.

    Питание и связь берутся из разных контролов и означают разное.
    power - включён ли телевизор, online - дойдёт ли команда. Смешивать
    их нельзя: выключенный телевизор исправен, а включённый без связи
    выглядит рабочим, пока не нажмёшь кнопку.
    """
    dev = tile.get("device", "")
    snaps = []

    def val(name):
        snap = state.snapshot("%s/%s" % (dev, name))
        snaps.append(snap)
        return snap

    on = is_on((val("power")["raw"] or "").strip())
    st = (val("state")["raw"] or "").strip()
    online = is_on((val("online")["raw"] or "").strip())
    app = (val("current_app")["raw"] or "").strip()
    # Мост пишет прочерк, когда активное приложение не определено:
    # пустая строка с retain стирала бы значение в брокере.
    if app in ("—", "-"):
        app = ""

    state_ru = TV_STATE_RU.get(st, "Включён" if on else "Выключен")

    bits = []
    if on and app:
        bits.append(app)
    else:
        bits.append(state_ru)
    if on and not online:
        # Телевизор работает, но канал управления лежит: сказать об этом
        # надо словами, иначе человек решит, что сломалась панель.
        bits.append("нет связи")

    return {
        "on": on,
        "icon": tile.get("icon") or "tv",
        "status": " · ".join(bits),
        # Строка состояния нужна всегда: без неё «Выключен» пропадает и
        # плитка выглядит просто погашенной, без объяснения.
        "always_status": True,
        "state_ru": state_ru,
        "online": online,
        "app": app,
        "enabled": on,
        "snaps": snaps,
    }


def _fit_text(text, width, size):
    """Обрезать строку по ширине с многоточием."""
    if text_width(text, size) <= width:
        return text
    out = text
    while out and text_width(out + "…", size) > width:
        out = out[:-1]
    return out.rstrip() + "…"


@tile("tv")
class Tv(Tile):
    """
    Телевизор через мост wb-tv: одно устройство, десятки контролов.

    В конфиге:

        - type: tv
          title: Телевизор
          device: tv_living
          apps:
            - {control: app_kinopoisk, title: Кинопоиск}
            - {control: app_rutube,    title: RUTUBE}

    Нажатие открывает пульт и ничего не переключает. Питание живёт
    только внутри пульта: случайное касание не должно выключать
    телевизор посреди фильма.
    """

    element = tv_element
    roles = element.metadata.ROLES
    editor_bindings = element.metadata.EDITOR_BINDINGS
    editor_properties = element.metadata.EDITOR_PROPERTIES

    @staticmethod
    def channels(conf):
        dev = conf.get("device")
        if not dev:
            return set()
        return set("%s/%s" % (dev, name)
                   for name in ("power", "state", "online", "current_app"))

    @staticmethod
    def writes(conf):
        """Всё, во что может написать пульт. Ролей нет - список нужен здесь."""
        dev = conf.get("device")
        if not dev:
            return set()
        names = ["power", "key", "app"]
        names.extend(TV_KEYS)
        names.extend(control for control, _ in tv_apps(conf))
        return set("/devices/%s/controls/%s/on" % (dev, name) for name in names)

    def prepare(self, ctx):
        data = build_tv(ctx.conf, ctx.state)
        ctx.snaps.extend(data.pop("snaps", []) or [])
        # С 1.21 плитка - колесо пульта со стрелками и OK, «назад» и
        # «домой» рядом; на крупной плитке ими можно пользоваться прямо с
        # панели. look: classic - прежний значок с подписью.
        if ctx.opt("look") != "classic" and ctx.opt("device"):
            w = float(ctx.opt("inner_w") or 170)
            h = float(ctx.opt("chart_h") or 170)
            tvk = tv_tile(w, h, compact=w < 156)
            data["tvk"] = tvk
            if tvk["kind"] == "low":
                width = tvk["text_w"]
                data["low_title"] = _fit_text(ctx.opt("title", "") or "Телевизор", width, 15)
                data["low_sub"] = _fit_text(data.get("status") or "", width, 13.5)
        return data

    def zones(self, ctx, data):
        if not ctx.opt("device"):
            return []
        # Ни topic, ни write: нажатие открывает пульт, слой команд видит
        # чистую зону и ничего не публикует.
        return [Zone("open", "all", pad="tv")]

    def pad(self, ctx, data):
        dev = ctx.opt("device")
        if not dev:
            return {}
        apps = tv_apps(ctx.conf)
        return {
            # Пульт сам собирает топики из основания и имён контролов:
            # их два десятка, и перечислять каждый атрибутом незачем.
            "tv_base": "/devices/%s/controls/" % dev,
            "tv_title": ctx.opt("title", "") or "Телевизор",
            "tv_on": "1" if data.get("on") else "0",
            "tv_link": "1" if data.get("online") else "0",
            "tv_state": data.get("state_ru", ""),
            "tv_app": data.get("app", ""),
            "tv_apps": ";".join("%s|%s" % (c, t) for c, t in apps),
            "look": "classic" if ctx.opt("look") == "classic" else None,
        }
