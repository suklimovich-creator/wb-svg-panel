"""Fixed extension registry. No install hooks or client-supplied shell commands."""
from copy import deepcopy
import base64
import hashlib
import hmac
from tools import local_https
import json
import os
from pathlib import Path
import ssl
import secrets
import subprocess
import threading
import time

from flask import Response, request
import yaml

from . import display_access, __version__, extension_keys, mcp_admin, service_ops, voice, voice_control, web
from .catalog import field, public
from .editor_bindings import locked
from .editor_drafts import Changeset
from .editor_operations import _node_at
from .editor_revisions import Conflict
from .editor_service import EditorError, SecretPolicy
from .merge_plan import snapshot
from .web_editor import _origin_allowed, _payload, _route, _service

from .service_ops import UNITS
from . import service_journal, vosk_lab
from . import bridge_manager as bridges

STATES = {"active": "Работает", "inactive": "Остановлена", "failed": "Ошибка",
          "activating": "Запускается", "deactivating": "Останавливается"}
_KEY = secrets.token_bytes(32)
_key_lock = threading.Lock()


TLS_ROOT = Path("/etc/nginx/wb-panel-tls")
TLS_SITE = Path("/etc/nginx/sites-enabled/wb-panel-tls")


def certificate(folder):
    ca = folder / "panel-ca.crt"
    if ca.is_symlink() or not ca.is_file():
        raise ValueError("CA")
    return subprocess.check_output(["openssl", "x509", "-in", ca, "-outform", "DER"],
                                   timeout=3, stderr=subprocess.DEVNULL)


def tls_panel():
    info = local_tls()
    info["ops"] = service_ops.available() and Path("/etc/systemd/system/wb-panel-https@.service").is_file()
    if info["mode"] == "off":
        try:
            info["interfaces"] = local_https.interfaces()
            info["addresses"] = sorted(info["interfaces"])
            info["ports"] = {addr: local_https.suggested_ports(addr.split("/")[0])
                             for addr in info["addresses"]}
        except (OSError, ValueError, subprocess.SubprocessError):
            info["addresses"] = []
    return info


def tls_operation(options):
    if options == {"action": "download"}:
        try:
            site = TLS_SITE.resolve(strict=True)
            if not TLS_SITE.is_symlink() or site.parent.parent != TLS_ROOT or site.name != "site":
                raise ValueError()
            return {"der": base64.b64encode(certificate(site.parent)).decode("ascii")}
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            reject("Сертификат недоступен.")
    if not isinstance(options, dict) or options.get("confirm") is not True:
        reject("Подтвердите действие.")
    action = options.get("action")
    if action == "setup" and set(options) == {"action", "confirm", "address", "port"}:
        try:
            addr = local_https.address(str(options["address"]))
            if str(addr) not in local_https.addresses() or type(options["port"]) is not int:
                raise ValueError()
        except (ValueError, OSError, subprocess.SubprocessError):
            reject("Выберите адрес контроллера.")
        message = f"tls setup-{addr.ip}-{addr.network.prefixlen}-{options['port']}".encode()
    elif action in ("disable", "reissue") and set(options) == {"action", "confirm"}:
        message = ("tls " + action).encode()
    else:
        reject("Неизвестная операция HTTPS.")
    if not service_ops.tls_unit(message):
        reject("Выберите порт от 1024 до 65535.")
    result = service_ops.exchange(message)
    if result != "ok":
        if result.startswith("tls_"):
            reject(service_ops.ERRORS[result])
        reject(service_ops.ERRORS[result] + " Проверьте sh update.sh --check-ops и журнал wb-panel-https на WB.")
    return {"tls": tls_panel()}


def local_tls():
    if not TLS_SITE.is_symlink():
        return {"mode": "off"}
    try:
        site = TLS_SITE.resolve(strict=True)
        if site.parent.parent != TLS_ROOT or site.name != "site":
            return {"mode": "unknown"}
        folder = site.parent
        def expires(name):
            end = subprocess.check_output(["openssl", "x509", "-in", folder / name,
                                           "-noout", "-enddate"], timeout=2, stderr=subprocess.DEVNULL)
            return int(ssl.cert_time_to_seconds(end.decode("ascii").strip().split("=", 1)[1]))
        info = {"mode": "legacy", "server": expires("server.crt"), "ca": expires("panel-ca.crt")}
        addr = local_https.address((folder / "address").read_text())
        info.update(url=f"https://{addr.ip}:{local_https.port_of(folder)}/panel/",
                    fingerprint=hashlib.sha256(certificate(folder)).hexdigest().upper())
        if (folder / "managed").exists():
            active = subprocess.run(["systemctl", "is-active", "--quiet", "wb-panel-renew.timer"],
                                    timeout=2).returncode == 0
            info["mode"] = "auto" if active else "stopped"
        return info
    except (OSError, RuntimeError, IndexError, ValueError, subprocess.SubprocessError):
        return {"mode": "unknown"}


def bridge_config(options):
    if (not isinstance(options, dict) or not isinstance(options.get("id"), str)
            or options["id"] not in bridges.SCRIPTS):
        reject("Выберите мост.")
    key, action = options["id"], options.get("action")
    try:
        _, raw, doc = bridges.load_config(key)
        revision = hmac.new(_KEY, key.encode() + raw, "sha256").hexdigest()
        if action == "read" and set(options) == {"action", "id"}:
            return dict(revision=revision, fields=[f[0] for f in bridges.fields(doc)],
                        can_replace_secrets=display_access.admin_scope() == "secure",
                        connection=bridges.connection(bridges.paths(key)[3].name))
        expected = {"action", "id", "revision", "changes"}
        if action == "apply":
            expected.update(("approval", "confirm"))
        if action not in ("apply", "preview") or set(options) != expected or options["revision"] != revision:
            reject("Откройте настройки заново и проверьте изменения.")
        changes = options["changes"]
        payload = dict(id=key, revision=bridges.digest(raw), changes=changes)
        diff = bridges.plan_config(key, payload["revision"], changes)[3]
        if any(row["after"] is None for row in diff) and display_access.admin_scope() != "secure":
            reject("Для замены скрытых параметров откройте Расширения по HTTPS.")
        signed = json.dumps(payload, sort_keys=True, allow_nan=False).encode()
        approval = hmac.new(_KEY, signed, "sha256").hexdigest()
        if action == "preview":
            return dict(diff=diff, approval=approval)
        if (options["confirm"] is not True or not isinstance(options["approval"], str)
                or not options["approval"].isascii() or not hmac.compare_digest(options["approval"], approval)):
            reject("Сначала проверьте изменения.")
        blob = json.dumps(dict(payload, nonce=secrets.token_hex(16), time=time.time()),
                          ensure_ascii=False).encode()
        ticket = bridges.digest(blob)[:32]
        path = bridges.request_path(ticket)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        bridges.trusted(path.parent)
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(blob)
            result = service_ops.exchange(f"pkg {key}-edit-{ticket}".encode("ascii"))
        finally:
            path.unlink(missing_ok=True)
        if result != "ok":
            reject(service_ops.ERRORS[result])
        return bridge_config(dict(id=key, action="read"))
    except bridges.Failure as exc:
        reject(str(exc))
    except (OSError, ValueError, RecursionError, OverflowError):
        reject("Проверьте config.json, типы полей и доступ к каталогу моста.")


def bridge_catalog():
    return {"bridges": [bridges.inspect(key) for key in bridges.SCRIPTS],
            "bridge_ops": service_ops.available() and Path("/etc/systemd/system/wb-panel-bridge@.service").is_file()}


def bridge_operation(options):
    if (not isinstance(options, dict) or set(options) != {"id", "action", "revision", "confirm"}
            or options["confirm"] is not True or not isinstance(options["id"], str)
            or options["id"] not in bridges.SCRIPTS):
        reject("Выберите мост и подтвердите действие.")
    key, action = options["id"], options["action"]
    plan = bridges.inspect(key)
    if action not in plan["actions"] or plan["revision"] != options["revision"]:
        reject("Обновите список пакетов перед применением.")
    result = service_ops.exchange(f"pkg {key}-{action}-{plan['revision']}".encode("ascii"))
    if result != "ok":
        reject(service_ops.ERRORS[result])
    return {"services": services(), "control": service_ops.available(), **bridge_catalog()}


def services():
    result = dict.fromkeys(UNITS, "Нет данных")
    try:
        proc = subprocess.run(["systemctl", "show", "--no-pager", "-p", "Id,LoadState,ActiveState",
                               *UNITS], timeout=3, capture_output=True, text=True)
        for block in proc.stdout.split("\n\n"):
            fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
            unit = fields.get("Id")
            if unit in UNITS:
                load = fields.get("LoadState")
                result[unit] = ("Не найдена" if load == "not-found" else "Заблокирована" if load == "masked"
                                else STATES.get(fields.get("ActiveState"), "Нет данных"))
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        pass
    return [dict(name=label, unit=unit, state=result[unit]) for unit, label in UNITS.items()]


def reject(message):
    raise EditorError("extensions", message, 422)


def revision(doc):
    return hmac.new(_KEY, snapshot(doc).encode(), "sha256").hexdigest()


def inventory(cfg):
    from .web_api import _catalog
    doc = cfg.documents
    if not doc or cfg.get("schema") not in (2, 3, 4):
        reject("Для Voice подготовьте конфигурацию в редакторе панелей.")
    policy = SecretPolicy(cfg)
    opt = cfg.get("voice", {})
    if not isinstance(opt, dict) or locked(doc, ("voice",)) or set(opt) - {
            "mode", "panels", "recognition", "speak", "devices", "switches", "language"}:
        reject("Настройте нестандартный блок voice через редактор YAML.")
    if any(not isinstance(opt.get(k, []), list) or not all(isinstance(v, str) for v in opt[k])
           for k in ("panels", "devices", "switches") if k in opt):
        reject("Проверьте списки в настройках Voice.")
    catalog = _catalog()
    panels, devices = [], {}
    rooms = catalog.export()["rooms"]
    for name, panel in cfg.panels.items():
        if not public(name) or policy.contains(name):
            continue
        enabled = panel.get("interactive", cfg.get("interactive", False)) is True
        title = field(doc, ("panels", name, "title"), panel.get("title"))
        panels.append(dict(id=name, title=policy.label(title or name, name), interactive=enabled,
                           selected=name in opt.get("panels", []), button=panel.get("voice_button") is True))
        if not enabled:
            continue
        for uid, item in voice.available(cfg, name, catalog, {})[0].items():
            if policy.contains(uid):
                continue
            switch = item["type"] == "switch"
            selected = uid in opt.get("devices", []) if "devices" in opt else item["type"] not in ("switch", "scene", "scenes", "tv", "valve")
            if switch:
                selected = uid in opt.get("switches", []) and ("devices" not in opt or selected)
            entry = devices.setdefault(uid, dict(id=uid, title=policy.label(item["title"]), type=item["type"],
                room_id=policy.label(item["room"], ""), room=policy.label(rooms.get(item["room"], ""), ""), selected=selected, panels=[]))
            entry["panels"].append(name)
    mode = opt.get("mode", "off")
    screens, browsers = [], []
    saved = display_access.grants(cfg)
    for sid in cfg.get("screens", {}) or {}:
        raw = cfg.get("screens")[sid]
        if isinstance(raw, dict) and raw.get("type") == "browser" and public(sid) and not policy.contains(sid):
            browsers.append(dict(id=sid,title=policy.label(raw["title"]),panel=policy.label(raw["panel"])))
        spec = display_access.profile(cfg, sid)
        if spec and not policy.contains(sid):
            screens.append(dict(id=sid, title=policy.label(spec["title"]), panel=policy.label(spec["panel"]),
                                rooms=[policy.label(r) for r in spec["rooms"]], paired=sid in saved))
    room_options = [dict(id=k, title=policy.label(v, k)) for k, v in rooms.items()
                    if public(k) and not policy.contains(k)]
    return dict(browsers=browsers,room_options=room_options, screens=screens, revision=revision(doc), schema=cfg.get("schema"), panels=panels, devices=list(devices.values()),
                mode=mode if mode in ("preview", "control", "panel") else "off",
                recognition="browser" if opt.get("recognition", "browser") == "browser" else "text",
                language=opt.get("language") if opt.get("language") in ("ru", "en") else "auto",
                speak=opt.get("speak") is True, key=bool(voice_control.token()),
                external="WB_VOICE_TOKEN" in os.environ)


def patch(doc, opt, buttons):
    """Replace only the managed block and selected flags, preserving unrelated source."""
    edits, sources = {}, {}
    expected = deepcopy(doc.data)
    expected["voice"] = opt
    def put(path, key, value):
        origin = doc.origins[path]
        file = origin.file
        if file in doc.secret_files or locked(doc, path + (key,)):
            reject("Защищённое поле. Проверьте конфигурацию через YAML.")
        if file not in sources:
            raw = doc.files[file].decode("utf-8-sig")
            sources[file] = raw, yaml.compose(raw, Loader=yaml.SafeLoader)
        raw, root = sources[file]
        obj = _node_at(root, origin.physical_path)
        if not isinstance(obj, yaml.MappingNode):
            reject("Для изменения настроек нужен словарь YAML.")
        text = json.dumps(value, ensure_ascii=False)
        found = [v for k, v in obj.value if k.value == key]
        if found:
            current = found[0]
            start, end = current.start_mark.index, current.end_mark.index
            if isinstance(current, yaml.SequenceNode) and not current.flow_style and current.value:
                end = current.value[-1].end_mark.index
            end = start + len(raw[start:end].rstrip())
        elif obj.flow_style:
            start = end = raw.index("{", obj.start_mark.index, obj.end_mark.index) + 1
            text = key + ": " + text + (", " if obj.value else "")
        else:
            first = obj.value[0][0].start_mark
            start = end = first.index
            nl = "\r\n" if "\r\n" in raw else "\n"
            if key == "voice":
                text = nl.join("  " + k + ": " + json.dumps(v, ensure_ascii=False)
                               for k, v in value.items())
                text = key + ":" + nl + text + nl + " " * first.column
            else:
                text = key + ": " + text + nl + " " * first.column
        edits.setdefault(file, []).append((start, end, text))
    if doc.data.get("voice") != opt:
        if "voice" in doc.data:
            for field_name, value in opt.items():
                if doc.data["voice"].get(field_name) != value:
                    put(("voice",), field_name, value)
        else:
            put((), "voice", opt)
    for name, button in buttons.items():
        if (doc.data["panels"][name].get("voice_button") is True) != button:
            expected["panels"][name] = dict(expected["panels"][name], voice_button=button)
            put(("panels", name), "voice_button", button)
    files = {}
    for file, parts in edits.items():
        raw = sources[file][0]
        # Multiple new fields can share the insertion point before the first key.
        for start, end, value in sorted(parts, key=lambda x: (x[0], x[1]), reverse=True):
            raw = raw[:start] + value + raw[end:]
        encoding = "utf-8-sig" if doc.files[file].startswith(b"\xef\xbb\xbf") else "utf-8"
        files[file.relative_to(doc.root.parent)] = raw.encode(encoding)
    return Changeset(files), expected


def save(body, model):
    if model["revision"] != body["revision"]:
        raise Conflict("stale")
    mode = body["mode"]
    if (mode not in ("off", "preview", "control", "panel") or body["language"] not in ("auto", "ru", "en")
            or body["recognition"] not in ("text", "browser") or type(body["speak"]) is not bool):
        reject("Проверьте параметры Voice.")
    if mode == "control" and (model["schema"] != 4 or not model["key"]):
        reject("Для управления нужна схема 4 и отдельный ключ Voice.")
    panels = {p["id"] for p in model["panels"] if p["interactive"]}
    devices = {d["id"]: d for d in model["devices"]}
    for key, allowed in (("panels", panels), ("buttons", panels), ("devices", devices)):
        values = body[key]
        if (not isinstance(values, list) or not all(isinstance(k, str) and k in allowed for k in values)
                or len(set(values)) != len(values)):
            reject("Проверьте выбранные панели и устройства.")
    selected = set(body["panels"])
    if not set(body["buttons"]) <= selected or (mode != "off" and not selected):
        reject("Выберите интерактивную панель.")
    if any(not selected.intersection(devices[d]["panels"]) for d in body["devices"]):
        reject("Устройство отсутствует на выбранных панелях.")
    if mode == "panel" and model["schema"] != 4:
        reject("Для управления нужна схема 4.")
    if mode in ("control", "panel") and not body["devices"]:
        reject("Разрешите хотя бы одно устройство.")
    opt = {k: body[k] for k in ("mode","panels","recognition","language","speak","devices")}
    opt["switches"] = [uid for uid in opt["devices"] if devices[uid]["type"] == "switch"]
    store = _service().store(create=True)
    old, draft = store.draft_with_config(managed=True)
    if revision(old.documents) != body["revision"]:
        raise Conflict("stale")
    draft.changeset, expected = patch(old.documents, opt, {p: p in body["buttons"] for p in panels})
    if not draft.changeset._files:
        return {"changed": False}
    def check(candidate):
        if json.dumps(candidate.documents.data, sort_keys=True, default=str) != json.dumps(expected, sort_keys=True, default=str):
            reject("Неоднозначное изменение YAML. Проверьте якоря и ссылки.")
    store.publish(draft, check_candidate=check)
    web.config.reload(force=True)
    return {"changed": True}


@_route
def page():
    from .access import mode
    cfg = web.config
    if request.method == "GET":
        return Response(web._template("extensions.html").render(policy=mode(), version=__version__, vosk_ready=vosk_lab.ready(cfg), lan=bool(display_access.lan_scope()),
            local_admin="WB_MCP_ADMIN" not in os.environ, runtime=mcp_admin.status()),
            headers={"X-Frame-Options": "SAMEORIGIN", "Cache-Control":"no-store"})
    key = extension_keys.admin(cfg)
    if request.mimetype == "application/octet-stream":
        if (not _origin_allowed() or display_access.admin_scope() != "secure"
                or not display_access.administrator(key, False, False)):
            raise EditorError("denied", "Войдите с ключом администратора по HTTPS.", 403)
        pos = request.headers.get("X-Vosk-Offset", "")
        if (not pos.isascii() or not pos.isdecimal() or len(pos) > 8
                or (request.content_length or 0) > vosk_lab.CHUNK):
            reject("Неверная часть архива Vosk.")
        data = request.stream.read(vosk_lab.CHUNK+1)
        try:
            return vosk_lab.upload(cfg, int(pos), request.headers.get("X-Vosk-Upload", ""), data)
        except ValueError as exc:
            reject(str(exc))
        except OSError:
            reject("Не удалось записать Vosk. Проверьте место и каталог данных WB.")
    body = _payload({"op", "settings"}, limit=65536)
    op = body["op"]
    seconds = display_access.administrator(key, op == "session", op == "logout")
    if not seconds:
        raise EditorError("denied", "Войдите с ключом администратора.", 403)
    if op == "logout":
        return {"ok": True}
    if op == "session":
        return {"runtime": mcp_admin.status(), "seconds": seconds}
    if op == "pair" and display_access.admin_scope() != "secure":
        reject("Привязка с ключом требует HTTPS. Для HTTP выберите «Как на панели».")
    if op == "vosk":
        action = body["settings"]
        if display_access.admin_scope() != "secure":
            reject("Управление файлами Vosk доступно по HTTPS или с самого WB.")
        if action is None:
            return vosk_lab.manage(cfg, "status")
        if action not in ({"action":"install","confirm":True}, {"action":"remove","confirm":True}) or action["confirm"] is not True:
            reject("Подтвердите установку или удаление Vosk.")
        return vosk_lab.manage(cfg, action["action"])
    if op == "register":
        return register_browser(cfg, body["settings"])
    if op == "tls":
        return tls_operation(body["settings"])
    if op == "journal":
        try:
            from .redaction import diagnostic_policy
            return service_journal.export(body["settings"], diagnostic_policy(cfg))
        except ValueError:
            reject("Выберите службу и период.")
        except (OSError, subprocess.SubprocessError):
            reject("Не удалось прочитать журнал на WB. Проверьте доступ к journalctl.")
    if op == "ota":
        from . import web_firmware, screen_ota
        writable = display_access.admin_scope() == "secure"
        if body["settings"] is not None and not writable:
            reject("Менять правила OTA можно по HTTPS или с самого WB.")
        try:
            return screen_ota.dashboard(cfg, web_firmware.store, SecretPolicy(cfg), body["settings"], writable)
        except (ValueError, OSError, web_firmware.FirmwareError):
            reject("Обновите список. Проверьте версии, назначения и правила OTA. Для пробы выберите отдельную версию и экран без закрепления.")
    if op == "bridge_config":
        return bridge_config(body["settings"])
    if op == "bridge":
        return bridge_operation(body["settings"])
    if op == "services":
        return {"services": services(), "control": service_ops.available(), "tls": tls_panel(),
                "journals": {k: v[0] for k, v in service_journal.SOURCES.items() if k not in UNITS},
                **bridge_catalog()}
    if op == "service":
        options = body["settings"]
        if (not isinstance(options, dict) or set(options) != {"unit", "action", "confirm"}
                or options["confirm"] is not True or not isinstance(options["unit"], str)
                or options["unit"] not in UNITS or options["action"] not in service_ops.ACTIONS):
            reject("Подтвердите действие с известной службой.")
        result = service_ops.request(options["action"], options["unit"])
        if result != "ok":
            raise EditorError("service", service_ops.ERRORS[result], 503)
        return {"services": services(), "control": service_ops.available()}
    if op == "key":
        if body["settings"] != "rotate":
            reject("Подтвердите смену ключа.")
        if "WB_VOICE_TOKEN" in os.environ:
            reject("Ключ задан в службе панели.")
        with _key_lock, cfg._lock:
            value = extension_keys.issue(cfg, "voice-access.key", replace=True)
            voice_control._plans.clear()
        return {"issued": value}
    cfg.reload()
    with cfg._lock:
        model = inventory(cfg)
        if op in ("pair", "revoke"):
            try:
                if body["settings"]["revision"] != model["revision"]:
                    raise Conflict("stale")
                display_access.manage(cfg, model, body["settings"], op == "revoke")
            except (TypeError, KeyError, ValueError, OSError):
                reject("Проверьте профиль, комнаты, устройства и режим управления Voice.")
            voice_control._plans.clear()
            return {"ok": True}
    if op == "voice":
        return model
    settings = body["settings"]
    if op != "save" or not isinstance(settings, dict) or set(settings) != {
            "revision","mode","panels","buttons","devices","recognition","language","speak"}:
        reject("Проверьте запрос.")
    with _key_lock:
        return save(settings, model)


def register_browser(cfg, settings):
    """Add only a new preference profile, using the editor's atomic publication."""
    from .profiles import next_browser
    from .editor_operations import apply, OperationError
    if not isinstance(settings, dict) or set(settings) != {
            "revision", "title", "panel", "rooms", "notifications"}:
        reject("Проверьте параметры экрана.")
    store = _service().store(create=True)
    old, draft = store.draft_with_config(managed=True)
    if revision(old.documents) != settings["revision"]:
        raise Conflict("stale")
    title, panel, rooms = (settings[k] for k in ("title", "panel", "rooms"))
    if (old.get("schema") != 4 or not isinstance(title, str) or not 1 <= len(title.strip()) <= 80
            or not isinstance(panel, str) or panel not in old.panels
            or type(settings["notifications"]) is not bool or not isinstance(rooms, list)
            or not all(isinstance(r, str) and r in (old.get("rooms") or {}) for r in rooms)
            or len(set(rooms)) != len(rooms)):
        reject("Укажите название, стартовую панель и комнаты без повторов.")
    sid = next_browser(old.documents.data)
    fields = dict(type="browser", title=title.strip(), rooms=rooms, notifications=settings["notifications"])
    SecretPolicy(old).check_values([sid, panel, fields])
    operation = dict(op="profile", panel=panel, section=None, screen=sid, mode="save", source="", fields=fields)
    try:
        draft.changeset, expected, _, _, _ = apply(old, draft.changeset, operation, {})
    except OperationError as exc:
        reject(str(exc))

    def verify(candidate):
        if candidate.documents.data != expected:
            reject("Профиль затрагивает другие объекты YAML. Проверьте ссылки.")
    store.publish(draft, check_candidate=verify)
    cfg.reload(force=True)
    return {"id": sid}
