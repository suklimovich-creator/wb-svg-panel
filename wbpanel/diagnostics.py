"""Локальный журнал замеров. Один процесс панели с несколькими потоками."""
import hashlib
import hmac
import secrets
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid

from flask import Response, request

from . import web
from .const import BASE_DIR
from .web_editor import _origin_allowed

_lock = threading.Lock()
_LIMIT = 20


def _write(path, rows):
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        try:
            out.write(json.dumps(rows, ensure_ascii=False).encode())
            out.flush()
            os.fsync(out.fileno())
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)


@web.app.route("/diagnostics")
def diagnostics():
    return Response(web._template("diagnostics.html").render(merge=False),
                    mimetype="text/html", headers={"Cache-Control": "no-store"})


@web.app.route("/api/diagnostics", methods=["GET", "POST"])
def reports():
    from .redaction import diagnostic_policy
    from .service_journal import clean
    policy = diagnostic_policy(web.config)

    def scrub(text):
        return "\n".join(clean(line, policy) if line else "" for line in text.splitlines())

    path = Path(web.config.path).resolve().parent / "data" / "diagnostics.json"
    if request.method == "POST":
        if not _origin_allowed():
            return web._json({"error": "Источник запроса отклонён"}, 403)
        if not request.is_json or not 0 < (request.content_length or 0) <= 16384:
            return web._json({"error": "Неверный размер или формат"}, 400)
        item = request.get_json(silent=True)
        if not isinstance(item, dict):
            return web._json({}, 400)
        if set(item) == {"delete"} and isinstance(item["delete"], str):
            remove = item["delete"]
        elif (set(item) == {"mode", "text", "metrics"} and item["mode"] in ("V1", "V2", "V2 + DOM")
              and isinstance(item["text"], str) and 0 < len(item["text"]) <= 8000
              and isinstance(item["metrics"], list) and len(item["metrics"]) == 10
              and all(x is None or (type(x) is int and 0 <= x <= 10**12) for x in item["metrics"])):
            item["text"] = scrub(item["text"])
            remove = None
        else:
            return web._json({"error": "Неверный отчёт"}, 400)
    try:
        with _lock:
            rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            if not isinstance(rows, list) or not all(isinstance(r, dict) and "id" in r for r in rows):
                raise ValueError
            if request.method == "GET":
                return web._json([dict(row, text=scrub(row.get("text", ""))) for row in rows])
            if remove is not None:
                kept = [r for r in rows if r["id"] != remove]
                if len(kept) == len(rows):
                    return web._json({}, 404)
                _write(path, kept)
                return web._json({"deleted": True})
            item.update(id=uuid.uuid4().hex, at=int(time.time()*1000))
            _write(path, [item] + rows[:_LIMIT-1])
            return web._json({"id": item["id"]}, 201)
    except (OSError, ValueError):
        return web._json({"error": "Проверьте журнал диагностики на WB"}, 500)


_scan = threading.Lock()
_plan_key = secrets.token_bytes(32)
# One bounded private entry, accessed only under _scan. Never cache a redacted
# or mutated plan: each requester gets its own decoded copy.
_scan_cache = None


def _cached_scan(path):
    from .merge_plan import file_snapshot
    from .yamlx import SECRETS_NAME
    doc = web.config.documents
    if not _scan_cache or path != _scan_cache[0] or not doc or doc.root != path:
        return None
    _, digest, raw = _scan_cache
    try:
        # A newly created local secrets file may override a root fallback.
        for folder in {p.parent for p in doc.files}:
            local = folder / SECRETS_NAME
            if local not in doc.files and local.exists():
                return None
        actual = file_snapshot((p, p.read_bytes()) for p in doc.files)
    except OSError:
        return None
    if hmac.compare_digest(actual, digest):
        return raw
    return None


@web.app.route("/api/diagnostics/duplicates", methods=["POST"])
def duplicates():
    """Run the read-only CLI separately: its water registry and logging are global."""
    import subprocess
    import sys

    if not _origin_allowed():
        return web._json({"error": "Источник запроса отклонён"}, 403)
    if (request.content_length or 0) > 65536:
        return web._json({"error": "Слишком большой план"}, 413)
    if not _scan.acquire(blocking=False):
        return web._json({"error": "Проверка уже выполняется"}, 409)
    global _scan_cache
    timings = {}
    start = last = time.monotonic()

    def mark(stage):
        nonlocal last
        now = time.monotonic()
        timings[stage] = round((now - last) * 1000)
        last = now

    try:
        path = Path(web.config.path).resolve()
        raw = _cached_scan(path)
        cached = raw is not None
        if not cached:
            cmd = [sys.executable, "-B", str(Path(BASE_DIR) / "tools/device_duplicates.py"),
                   str(path), "--format", "web"]
            raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=45, check=True, env=dict(os.environ, PYTHONIOENCODING="utf-8")).stdout
        report = json.loads(raw)
        plan = report["plan"]
        if not cached:
            _scan_cache = ((path, plan["snapshot"], raw) if len(raw) <= 4194304
                           and not plan.get("blocked") else None)
        mark("scan")
        plan["revision"] = hmac.new(_plan_key, plan.pop("snapshot").encode(), hashlib.sha256).hexdigest()
        if request.headers.get("X-Merge-Details") != "1":
            for group in plan["groups"]:
                group.pop("details", None)
        if request.content_length:
            from .merge_plan import confirm
            decision = request.get_json(silent=True)
            if not isinstance(decision, dict) or decision.get("revision") != plan["revision"]:
                return web._json({"error": "Конфигурация изменилась. Повторите проверку."}, 409)
            try:
                rooms_only = decision.get("rooms_only") is True
                report = confirm(plan, decision.get("groups"), decision.get("rooms"),
                                 rooms_only=rooms_only, edits=decision.get("room_edits"))
            except (TypeError, ValueError):
                return web._json({"error": "Проверьте выбранные группы, ID и комнаты."}, 422)
            if decision.get("apply") is True:
                from .device_merge import apply_plan
                from .editor_documents import DocumentError
                from .editor_revisions import Conflict
                from .web_editor import _service, _editor_request
                if decision.get("confirm_rooms" if rooms_only else "replace_ids") is not True:
                    return web._json({"error": "Подтвердите замену выбранных ID."}, 422)
                request_context = _editor_request.set(True)
                try:
                    with web.config._lock:
                        revision = apply_plan(_service(), report, _plan_key, mark)
                        _scan_cache = None
                        mark("save")
                    try:
                        web.config.reload(force=True)
                    except Exception:
                        _service().rollback(revision["parent"], revision["id"])
                        web.config.reload(force=True)
                        return web._json({"error": "Загрузка не удалась. Восстановлена резервная копия."}, 500)
                    mark("reload")
                    report = {"revision": revision, "applied": True}
                except Conflict:
                    return web._json({"error": "Файлы изменились. Сформируйте отчёт заново."}, 409)
                except (DocumentError, ValueError, TypeError, KeyError, AttributeError):
                    if rooms_only:
                        return web._json({"error": "Проверьте название и привязки. Занятую или защищённую комнату удалить нельзя."}, 422)
                    return web._json({"error": "Не удалось проверить миграцию. Проверьте схему, привязки и YAML в редакторе."}, 422)
                except OSError:
                    return web._json({"error": "Ошибка записи. Проверьте историю перед повтором."}, 500)
                finally:
                    _editor_request.reset(request_context)
        timings["total"] = round((time.monotonic() - start) * 1000)
        report.update(timings_ms=timings, cached=cached)
        return Response(json.dumps(report, ensure_ascii=False), mimetype="application/json",
                        headers={"Cache-Control": "private, no-store"})
    except subprocess.TimeoutExpired:
        return web._json({"error": "Проверка заняла больше 45 секунд"}, 504)
    except (OSError, subprocess.SubprocessError):
        return web._json({"error": "Проверьте конфигурацию и доступность файлов панели"}, 500)
    finally:
        _scan.release()
