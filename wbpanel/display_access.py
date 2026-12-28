"""Admin sessions and revocable browser grants. Public screen IDs are not credentials."""
import hashlib
import hmac
import json
import os
import secrets
import stat
import tempfile
import threading
import time

from flask import after_this_request, request

from . import extension_keys

_sessions = {}
_lock = threading.Lock()
ADMIN = "__Host-wb-admin"
VOICE = "__Host-wb-voice"
FILE = "voice-browsers.json"


def cookie(name, value, age):
    @after_this_request
    def attach(response):
        response.set_cookie(name, value, max_age=age, secure=True, httponly=True,
                            samesite="Strict", path="/")
        response.headers["Cache-Control"] = "no-store"
        return response


def administrator(key, login=False, logout=False):
    if len(key) < 32:
        return 0
    now = time.monotonic()
    sid = request.cookies.get(ADMIN, "")
    supplied = request.headers.get("X-MCP-Admin", "")
    fingerprint = hashlib.sha256(key.encode()).digest()
    with _lock:
        for old in list(_sessions):
            if _sessions[old][0] <= now:
                del _sessions[old]
        if logout:
            _sessions.pop(sid, None)
            cookie(ADMIN, "", 0)
            return 1
        if supplied:
            if not hmac.compare_digest(supplied.encode(), key.encode()):
                return 0
            if login:
                _sessions.pop(sid, None)
                if len(_sessions) >= 64:
                    del _sessions[next(iter(_sessions))]
                sid = secrets.token_urlsafe(32)
                _sessions[sid] = (now + 900, fingerprint)
                cookie(ADMIN, sid, 900)
            return 900
        if request.headers.get("X-WB-Session") == "1" and sid in _sessions:
            until, owner = _sessions[sid]
            if owner == fingerprint:
                return max(1, int(until - now))
    return 0


def grants(cfg):
    path = extension_keys.directory(cfg) / FILE
    try:
        info = path.lstat()
        if (stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077
                and info.st_uid == os.geteuid() and info.st_size <= 1048576):
            obj = json.loads(path.read_text())
            if isinstance(obj, dict):
                return obj
    except FileNotFoundError:
        return {}
    raise ValueError("Invalid browser grants")


def profile(cfg, screen):
    spec = (cfg.get("screens") or {}).get(screen)
    if (isinstance(spec, dict) and spec.get("type") == "browser"
            and spec.get("voice") is not False and spec.get("rooms")):
        return spec
    return {}


def digest(token, screen, spec, browser_nonce):
    raw = json.dumps([screen, spec["panel"], spec["rooms"], browser_nonce], ensure_ascii=True)
    return hmac.new(token.encode(), raw.encode(), hashlib.sha256).hexdigest()


def manage(cfg, model, settings, revoke):
    from .voice_control import token
    saved = grants(cfg)
    screen = settings.get("screen")
    if not isinstance(screen, str):
        raise ValueError
    if revoke:
        saved.pop(screen, None)
    else:
        spec = profile(cfg, screen)
        allowed = {d["id"] for d in model["devices"] if d["selected"]
                   and spec.get("panel") in d["panels"] and d["room_id"] in spec.get("rooms", [])}
        devices = settings.get("devices")
        if (not spec or model["mode"] != "control" or not token()
                or not any(p["id"] == spec["panel"] and p["selected"] for p in model["panels"])
                or not isinstance(devices, list) or not devices or not set(devices) <= allowed):
            raise ValueError
        browser_nonce = secrets.token_urlsafe(32)
        saved[screen] = dict(proof=digest(token(), screen, spec, browser_nonce), devices=devices,
                             quick=settings.get("quick") is True, mic=settings.get("mic") is True)
    base = extension_keys.directory(cfg)
    base.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=base, mode="w", delete=False) as f:
        try:
            json.dump(saved, f)
            f.flush()
            if f.tell() > 1048576:
                raise ValueError
            os.fsync(f.fileno())
            os.replace(f.name, base / FILE)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)
    if not revoke:
        cookie(VOICE, browser_nonce, 365 * 86400)


def restrict(cfg, screen, name, projection):
    from .voice_control import token
    browser_nonce = request.cookies.get(VOICE)
    if not screen or not browser_nonce or projection["mode"] != "control":
        return False
    spec = profile(cfg, screen)
    if not spec or spec["panel"] != name or not token():
        return False
    try:
        grant = grants(cfg)[screen]
        if not hmac.compare_digest(grant["proof"], digest(token(), screen, spec, browser_nonce)):
            return False
        ids = set(grant["devices"])
        projection["elements"] = [e for e in projection["elements"]
                                  if e["id"] in ids and e["room"] in spec["rooms"]]
        ids = {e["id"] for e in projection["elements"]}
        projection["lights"] = [u for u in projection.get("lights", []) if u in ids]
        for room, values in projection.get("room_lights", {}).items():
            projection["room_lights"][room] = [u for u in values if u in ids]
        if not grant.get("mic"):
            projection["recognition"] = "text"
        projection.update(trusted=True, quick=grant.get("quick") is True)
        return True
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return False
