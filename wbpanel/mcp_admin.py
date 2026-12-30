"""Локальное администрирование. Только явная настройка владельцем."""
import http.client
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
from contextlib import contextmanager

from .const import log

_lock = threading.RLock()
_active = None


def enabled(cfg):
    active = _active
    if active and active.cfg is cfg and active.saved is not None:
        return bool(active.saved.get("key"))
    return cfg.get("mcp_enabled") is True


def status():
    with _lock:
        a = _active
        return dict(running=bool(a and a.server), write=bool(a and a.server and a.write),
                    port=a.port if a and a.server else None, error=bool(a and a.error))


class Runtime:
    def __init__(self, cfg):
        self.cfg = cfg
        self.path = Path(cfg.path).resolve().parent / "data" / "mcp-access.json"
        self.saved = self.server = None
        self.error = False

    def start(self):
        from .mcp_transport import application
        self.error = False
        if not enabled(self.cfg):
            return
        self.port = int(self.cfg.get("mcp_port", 8099))
        if not 1 <= self.port <= 65535:
            raise ValueError("port")
        if self.saved is None:
            self.key = os.getenv("WB_MCP_TOKEN", "")
            self.write = os.getenv("WB_MCP_WRITE") == "1"
        else:
            self.key = self.saved["key"]
            self.write = self.saved["write"] is True
        server = application(self.key, self.write, self.port)
        http = server.start(host="127.0.0.1", port=self.port)
        self.server = server
        return http

    def stop(self):
        if self.server:
            self.server.stop()
            self.server = None

    def change(self, mode, rotate):
        if mode not in ("off", "read", "write"):
            raise ValueError()
        fresh = mode != "off" and (rotate or not self.server or self.write != (mode == "write"))
        new = dict(key=(secrets.token_urlsafe(36) if fresh else self.key) if mode != "off" else "",
                   write=mode == "write")
        old = self.saved
        self.path.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False, mode="w") as f:
            tmp = Path(f.name)
        try:
            tmp.write_text(json.dumps(new))
            self.stop()
            self.saved = new
            try:
                self.start()
                tmp.replace(self.path)
            except Exception:
                self.stop()
                self.saved = old
                self.error = True
                try:
                    self.start()
                except Exception:
                    self.error = True
                raise
        finally:
            tmp.unlink(missing_ok=True)
        return dict(runtime=status(), issued=new["key"] if fresh else None)

    def test(self, body):
        if not self.server:
            raise ValueError()
        name = body["name"]
        if name not in ("find_elements", "list_rooms", "list_groups", "get_states", "get_list", "get_agenda", "get_forecast", "get_snapshot") and body.get("confirm") is not True:
            raise ValueError()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            msg = dict(jsonrpc="2.0", id=1, method="tools/call",
                       params=dict(name=name, arguments=body.get("args", {})))
            conn.request("POST", "/mcp", json.dumps(msg), {
                "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                "Authorization": "Bearer " + self.key})
            result = json.loads(conn.getresponse().read())["result"]
            if result.get("isError"):
                return {"error": result["content"][0]["text"]}, 400
            if name == "get_snapshot":
                return {"result": "JPEG", "jpeg": result["content"][0]["data"]}
            return {"result": result["structuredContent"]}
        finally:
            conn.close()


@contextmanager
def listener(cfg):
    global _active
    a = Runtime(cfg)
    http = None
    with _lock:
        _active = a
        try:
            if a.path.exists():
                a.saved = {}
                data = json.loads(a.path.read_text())
                if not isinstance(data, dict) or type(data.get("key")) is not str:
                    raise ValueError()
                a.saved = data
            http = a.start()
        except Exception as err:
            a.error = True
            log.error("MCP не запущен (%s). Проверьте порт и ключ", type(err).__name__)
    try:
        yield http
    finally:
        with _lock:
            a.stop()
            _active = None


def manage():
    from flask import request
    from .web_editor import _origin_allowed
    from .extension_keys import admin as admin_key
    from . import web
    from .display_access import administrator
    admin = admin_key(web.config)
    if (len(admin) < 32 or not _origin_allowed() or not request.is_json
            or not administrator(admin)):
        return {"error": "Проверьте WB_MCP_ADMIN и источник запроса"}, 403
    if not 0 < (request.content_length or 0) <= 16384:
        return {"error": "Размер запроса"}, 413
    body = request.get_json(silent=True)
    if isinstance(body, dict) and body.get("op") == "logout":
        administrator(admin, logout=True)
        return {"ok": True}
    with _lock:
        if not _active or not isinstance(body, dict):
            return {"error": "Служба недоступна или неверный запрос"}, 400
        try:
            if body.get("op") == "save":
                return _active.change(body["mode"], body.get("rotate") is True)
            if body.get("op") == "status":
                return {"runtime": status(), "seconds": administrator(admin, login=True)}
            return _active.test(body)
        except Exception as exc:
            log.warning("MCP admin: %s", type(exc).__name__)
            return {"error": "Проверьте сервер, порт и параметры. Сверьте состояние перед повтором."}, 400
