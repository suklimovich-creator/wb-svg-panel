"""Общие правила для SVG, экранов и типовых действий."""
import math
from .state import to_float


def unavailable(snap):
    if not snap or not snap.get("known"):
        return "missing"
    if snap.get("error"):
        return "error"
    if str(snap["raw"]).strip().lower() in (
            "", "none", "null", "unknown", "unavailable", "offline", "nan", "undefined"):
        return "unavailable"
    return None


def number(snap):
    if not unavailable(snap):
        value = to_float(snap["raw"])
        if value is not None and math.isfinite(value):
            return value


def brightness(conf, bound):
    """Допустимая шкала канала. Конфигурация может сузить пределы."""
    b = bound.get("bright")
    low, high = b.limits if b else (None, None)
    low = low if low is not None and math.isfinite(low) and low >= 0 else 0
    high = high if high is not None and math.isfinite(high) and high > low else None
    limit = to_float(conf.get("bright_max"))
    if limit is not None and math.isfinite(limit) and limit > low:
        high = min(high, limit) if high else limit
    return float(low), float(high or max(100, low + 1))


def pad_bounds(ctx):
    low, high = brightness(ctx.conf, ctx.bound)
    result = {"bright_max": str(high)}
    if low:
        result["bright_min"] = str(low)
    return result
