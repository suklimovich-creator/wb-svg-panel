def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_info, _series_kind, palette, parse_duration, state, topic_of)
    series = [s for s in (conf.get("series") or []) if isinstance(s, dict) and s.get("channel")]
    if not series:
        return _info(title or "График", w)
    try:
        points = int(conf.get("points", 90))
    except (TypeError, ValueError):
        points = 90
    points = max(10, min(points, 120))
    # Как в SVG-графике: свой color сильнее темы, затем цвет величины
    # (CO2/VOC и т. п.), и только потом общая палитра. Раньше здесь
    # принудительно подставлялись оранжевый/синий, поэтому ESP получал
    # их как явный color и не мог применить свои цвета по умолчанию.
    kinds = [_series_kind(spec, state.snapshot(spec["channel"])) for spec in series[:3]]
    colors = palette.series_colors("light", [
        (spec.get("color"), kind) for spec, kind in zip(series[:3], kinds)])
    out_series = []
    for i, spec in enumerate(series[:3]):
        try:
            digits = max(0, min(int(spec.get("digits", 1)), 3))
        except (TypeError, ValueError):
            digits = 1
        item = {"channel": spec["channel"], "value": topic_of(spec["channel"]),
                "unit": spec.get("unit", ""), "digits": digits,
                "color": colors[i],
                "label": spec.get("label", "")}
        # С 1.78 ряд без своего цвета несёт роль палитры: экран 0.12+
        # берёт цвет из текущей темы, старые прошивки - прежний color.
        if not spec.get("color"):
            item["role"] = ("chart." + kinds[i] if kinds[i] in palette.CHART_KINDS
                            else "chart.series%d" % (i + 1))
        if spec.get("min") is not None and spec.get("max") is not None:
            try:
                item["min"], item["max"] = float(spec["min"]), float(spec["max"])
            except (TypeError, ValueError):
                pass
        out_series.append(item)
    return {"type": "chart", "title": title or "График", "w": w,
            "range": parse_duration(conf.get("range", "24h")),
            "points": points, "series": out_series}
