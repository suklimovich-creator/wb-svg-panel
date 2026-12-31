"""One panel role per browser. Machine and Voice credentials stay separate."""
from collections import deque
import hashlib
import hmac
import json
import secrets
import threading
import time

from flask import Response, g, request
from werkzeug.security import check_password_hash

from . import display_access as sessions, extension_keys, web
from .web_editor import _origin_allowed
from . import redaction

web.log.addFilter(redaction.MaskCredentials())

ADMIN_PATHS = ("/editor", "/api/editor", "/extensions", "/integrations", "/diagnostics",
               "/api/diagnostics", "/channels", "/stats", "/check", "/api/theme", "/themes", "/vosk")
_attempts = deque()
_mutex = threading.Lock()


def validate(section):
    if (not isinstance(section, dict) or type(section.get("authentication")) is not bool
            or set(section) - {"authentication", "session_days", "remember_device", "admin_password"}
            or type(section.get("remember_device", False)) is not bool
            or type(section.get("session_days", 30)) is not int
            or not 1 <= section.get("session_days", 30) <= 90):
        raise ValueError("security")
    if "admin_password" in section:
        value = section["admin_password"]
        if not isinstance(value, str) or not value.startswith(("pbkdf2:sha256:", "scrypt:")) or value.count("$") != 2:
            raise ValueError("admin_password")


def mode():
    return getattr(g, "access_mode", "legacy")


def allowed():
    return mode() == "legacy" or bool(g.admin_seconds)


def full():
    return bool(getattr(g, "admin_seconds", 0))


def revoke():
    with sessions._lock:
        sessions._sessions.pop(request.cookies.get(sessions.ADMIN, ""), None)
    sessions.cookie(sessions.ADMIN, "", 0)
    g.admin_seconds = 0


def _identity():
    section = g.policy
    credential = section.get("admin_password") or extension_keys.admin(web.config)
    if mode() == "legacy":
        fingerprint = hmac.new(credential.encode(), b"secure", hashlib.sha256).digest()
    else:
        identity = [str(web.config.path), request.host, section, credential]
        fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).digest()
    return credential, fingerprint


@web.app.before_request
def authorize():
    if request.endpoint == "static" or web.config is None:
        return
    path = request.url_rule.rule if request.url_rule else request.path
    privileged = any(path == p or path.startswith(p + "/") for p in ADMIN_PATHS)
    if privileged or path in ("/", "/access"):
        try:
            web.config.reload()
        except Exception:
            return Response("Ошибка конфигурации", 503)
    g.admin_seconds = 0
    g.policy = web.config.get("security", {})
    if "security" in web.config.data:
        try:
            validate(g.policy)
            g.access_mode = "protected" if g.policy["authentication"] else "open"
        except ValueError:
            g.access_mode = "invalid"
    if mode() == "open":
        g.admin_seconds = 86400
    elif mode() != "invalid" and request.cookies.get(sessions.ADMIN):
        credential, owner = _identity()
        with sessions._lock:
            until, actual = sessions._sessions.get(request.cookies[sessions.ADMIN], (0, None))
            if credential and actual == owner:
                g.admin_seconds = max(0, int(until - time.monotonic()))
    if privileged and not allowed():
        return web._json({"error": {"code": "denied", "message": "Войдите как администратор."}}, 403)
    if mode() != "legacy" and privileged and request.method not in ("GET", "HEAD", "OPTIONS"):
        if not _origin_allowed():
            return web._json({"error": {"code": "origin", "message": "Проверьте источник запроса."}}, 403)


@web.app.after_request
def private(response):
    if request.endpoint != "static" and (mode() != "legacy" or request.path == "/access") and (request.path == "/access" or
            request.path == "/" or request.path.endswith(".html") or
            any(request.path.startswith(p) for p in ADMIN_PATHS)):
        response.headers["Cache-Control"] = "private, no-store" if request.path.endswith(".html") else "no-store"
        response.vary.add("Cookie")
        if mode() != "legacy" or request.path == "/access":
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
    if (response.status_code == 200 and not response.is_streamed and not response.direct_passthrough
            and response.mimetype in ("image/svg+xml", "application/json", "text/html")
            and request.endpoint != "static" and request.path != "/access"
            and not any(request.path == p or request.path.startswith(p + "/") for p in ADMIN_PATHS)
            and redaction.exposed(web.config, response.get_data())):
        return Response("Скрыты учётные данные", 403, headers={"Cache-Control": "no-store"})
    return response


@web.app.route("/access", methods=["GET", "POST"])
def access_page():
    if request.method == "GET":
        return Response(web._template("access.html").render(active=full(), policy=mode(),
                        hashed="admin_password" in (getattr(g, "policy", None) or {}) if mode()=="protected" else False),
                        headers={"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; form-action 'none'"})
    if not _origin_allowed() or sessions.admin_scope() != "secure":
        return web._json({"error": "Для входа нужен HTTPS."}, 403)
    if not request.is_json or not 0 < (request.content_length or 0) <= 2048:
        return web._json({"error": "Некорректный запрос."}, 400)
    body = request.get_json(silent=True)
    if body == {"op": "logout"}:
        revoke()
        return web._json({"ok": True})
    if mode() not in ("legacy", "protected") or not isinstance(body, dict) or body.get("op") != "login":
        return web._json({"error": "Вход недоступен."}, 403)
    value = body.get("password")
    if not isinstance(value, str) or not value or len(value) > 512:
        return web._json({"error": "Введите пароль или ключ."}, 400)
    now = time.monotonic()
    with _mutex:
        while _attempts and now - _attempts[0] > 60:
            _attempts.popleft()
        if len(_attempts) >= 10:
            return web._json({"error": "Повторите через минуту."}, 429)
        _attempts.append(now)
    credential, owner = _identity()
    try:
        valid = (check_password_hash(credential, value) if "admin_password" in g.policy else
                 len(credential) >= 32 and hmac.compare_digest(credential.encode(), value.encode()))
    except (ValueError, TypeError, OverflowError):
        valid = False
    if not valid:
        return web._json({"error": "Проверьте пароль или ключ."}, 403)
    age = 900 if mode() == "legacy" else 86400 * g.policy.get("session_days", 30)
    sid = secrets.token_urlsafe(32)
    with sessions._lock:
        sessions._sessions.pop(request.cookies.get(sessions.ADMIN, ""), None)
        for old, (until, _) in list(sessions._sessions.items()):
            if until <= now:
                del sessions._sessions[old]
        if len(sessions._sessions) >= 64:
            del sessions._sessions[next(iter(sessions._sessions))]
        sessions._sessions[sid] = (now + age, owner)
    sessions.cookie(sessions.ADMIN, sid, age if mode()=="legacy" or g.policy.get("remember_device") else None)
    return web._json({"ok": True})
