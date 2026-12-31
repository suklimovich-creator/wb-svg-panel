"""Admin sessions and revocable browser grants. Public screen IDs are not credentials."""
import hashlib
import ipaddress
from pathlib import Path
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


LAN_FILE = Path("/etc/wb-panel-http-admin.conf")
LAN_ADMIN = "wb-panel-lan-admin"
PRIVATE = tuple(ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def lan_scope():
    """Only the local /panel/ reverse proxy overwrites the peer header."""
    if (request.remote_addr not in ("127.0.0.1", "::1") or request.is_secure
            or request.headers.get("X-WB-Panel-Proto") != "http"):
        return ""
    try:
        host = ipaddress.IPv4Address(request.host.split(":")[0])
        peer = ipaddress.IPv4Address(request.headers.get("X-WB-Panel-Peer", ""))
        if not any(host in block for block in PRIVATE):
            return ""
        info = LAN_FILE.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or info.st_mode & 0o022 or info.st_size > 64):
            return ""
        net = ipaddress.IPv4Network(LAN_FILE.read_text(encoding="ascii").strip())
        if peer in net and any(net.subnet_of(block) for block in PRIVATE):
            return f"{request.host}|{peer}|{net}|{info.st_ctime_ns}"
    except (OSError, ValueError):
        pass
    return ""


def admin_scope():
    origin = request.headers.get("Origin", "")
    if request.headers.get("X-WB-LAN"):
        if (origin == "http://" + request.host and request.headers.get("X-WB-LAN") == "1"):
            return lan_scope()
        return ""
    if request.is_secure or origin.startswith("https://"):
        return "secure"
    if request.host.split(":")[0] in ("localhost", "127.0.0.1") and request.remote_addr in ("127.0.0.1", "::1"):
        return "secure"
    return ""


def cookie(name, value, age):
    @after_this_request
    def attach(response):
        lan = name == LAN_ADMIN
        response.set_cookie(name, value, max_age=age, secure=not lan, httponly=True,
                            samesite="Strict", path="/panel/" if lan else "/")
        response.headers["Cache-Control"] = "no-store"
        return response


def administrator(key, login=False, logout=False):
    from . import access
    if access.mode() != "legacy":
        if logout:
            access.revoke()
            return 1
        return access.g.admin_seconds
    scope = admin_scope()
    if not scope or len(key) < 32:
        return 0
    now = time.monotonic()
    name = ADMIN if scope == "secure" else LAN_ADMIN
    sid = request.cookies.get(name, "")
    supplied = request.headers.get("X-MCP-Admin", "")
    fingerprint = hmac.new(key.encode(), scope.encode(), hashlib.sha256).digest()
    with _lock:
        for old in list(_sessions):
            if _sessions[old][0] <= now:
                del _sessions[old]
        if logout:
            _sessions.pop(sid, None)
            cookie(name, "", 0)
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
                cookie(name, sid, 900)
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
        for group in projection.get("groups", []):
            group["ids"] = [uid for uid in group["ids"] if uid in ids]
        projection["lights"] = [u for u in projection.get("lights", []) if u in ids]
        for room, values in projection.get("room_lights", {}).items():
            projection["room_lights"][room] = [u for u in values if u in ids]
        if not grant.get("mic"):
            projection["recognition"] = "text"
        projection.update(trusted=True, quick=grant.get("quick") is True)
        return True
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return False
