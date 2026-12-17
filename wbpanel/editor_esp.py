"""Optional LVGL preview of a draft, with no network or device commands."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading

from .editor_service import EditorError

_slot = threading.BoundedSemaphore(1)


def render(layout, theme, page, policy):
    exe = os.environ.get("WB_PANEL_ESP_SIM", "")
    if not os.path.isabs(exe) or not os.access(exe, os.X_OK):
        raise EditorError("esp_missing", "Для ESP32 установите симулятор и задайте WB_PANEL_ESP_SIM.", 503)
    if not 0 <= page < len(layout["pages"]):
        raise EditorError("esp_page", "На экране нет такой страницы.", 422)
    if not _slot.acquire(False):
        raise EditorError("esp_busy", "Симулятор занят. Повторите просмотр.", 429)
    try:
        from PIL import Image
        with tempfile.TemporaryDirectory(prefix="wb-preview-") as tmp:
            root = Path(tmp)
            def safe_value(value):
                if isinstance(value, dict):
                    return {k: safe_value(v) for k, v in value.items()}
                if isinstance(value, list):
                    return [safe_value(v) for v in value]
                if isinstance(value, str) and policy.contains(value):
                    return "…"
                return value

            for name, data in (("layout.json", safe_value(layout)), ("theme.json", theme)):
                raw = json.dumps(data, ensure_ascii=False, allow_nan=False)
                policy.check_values(data)
                (root / name).write_text(raw, encoding="utf-8")
            (root / "values.txt").write_bytes(b"")
            subprocess.run([exe, "--screen", "layout.json", "values.txt", "out.ppm", str(page)],
                           cwd=tmp, env={"SIM_THEME": "theme.json"}, timeout=5, check=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with (root / "out.ppm").open("rb") as stream:
                if stream.readline(64).split() != [b"P6", b"480", b"480", b"255"]:
                    raise ValueError()
                image = Image.frombytes("RGB", (480, 480), stream.read(480 * 480 * 3))
            out = io.BytesIO()
            image.save(out, format="PNG")
            return dict(png=base64.b64encode(out.getvalue()).decode("ascii"),
                        pages=len(layout["pages"]), page=page)
    except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise EditorError("esp_preview", "Не удалось получить снимок симулятора ESP32.", 502) from exc
    finally:
        _slot.release()
