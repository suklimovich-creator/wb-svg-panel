"""Политика OTA на WB. Отчёт экрана не даёт прав на изменение политики."""
import hashlib
import ipaddress
import json
import os
import re
import threading
import time

from .firmware import VERSION_RE, FirmwareError, _atomic_json

LOCK = threading.RLock()
REPORTS = {}
DEFAULT = {"channel": "stable", "pin": "", "start": 0, "end": 0}
EVENTS = {"ok", "installed", "rollback", "failed", "invalid"}
ID = re.compile(r"[a-zA-Z0-9_-]{1,31}")


def profiles(cfg):
    for name, spec in (cfg.get("screens") or {}).items():
        if isinstance(spec, str):
            spec = {"panel": spec}
        if (isinstance(spec, dict) and spec.get("type") not in ("browser", "revoked")
                and isinstance(name, str) and ID.fullmatch(name) and spec.get("panel") in cfg.panels):
            yield name, spec


def version(value):
    return isinstance(value, str) and len(value) < 24 and VERSION_RE.fullmatch(value)


def check(ok):
    if not ok:
        raise ValueError("Проверьте параметры OTA")


def validate(rule):
    check(isinstance(rule, dict) and set(rule) == set(DEFAULT))
    check(rule["channel"] in ("stable", "dev", "off") and (rule["pin"] == "" or version(rule["pin"])))
    check(all(type(rule[k]) is int and 0 <= rule[k] < 24 for k in ("start", "end")))


def read(store):
    path = os.path.join(store.root, "rollout.json")
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
    except FileNotFoundError:
        data = {"dev": "", "trial": "", "test": "", "rules": {}}
    check(isinstance(data, dict) and set(data) == {"dev", "trial", "test", "rules"})
    check(all(data[k] == "" or version(data[k]) for k in ("dev", "trial")))
    check(isinstance(data["test"], str) and bool(data["trial"]) == bool(data["test"]))
    check(isinstance(data["rules"], dict))
    for rule in data["rules"].values():
        validate(rule)
    return path, data


def revision(data, manifest):
    raw = json.dumps([data, manifest], sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def target(name, data, stable, hour):
    rule = data["rules"].get(name, DEFAULT)
    start, end = rule["start"], rule["end"]
    if rule["channel"] == "off" or (start != end and (hour-start) % 24 >= (end-start) % 24):
        return None
    if rule["pin"]:
        return rule["pin"]
    if name == data["test"]:
        return data["trial"]
    return data["dev"] if rule["channel"] == "dev" else stable


def dashboard(cfg, store, policy, options, writable):
    with LOCK:
        manifest = store.manifest()
        path, data = read(store)
        names = {n: spec for n, spec in profiles(cfg) if not policy.contains(n)}
        versions = [v["version"] for v in manifest["versions"] if version(v["version"])]
        stable = manifest["latest"]
        if options is not None:
            check(writable and isinstance(options, dict) and options.get("confirm") is True)
            check(options.get("revision") == revision(data, manifest))
            keys = {"confirm", "revision"}
            if set(options) == keys | {"id", "rule"}:
                name, rule = options["id"], options["rule"]
                check(isinstance(name, str) and name in names)
                validate(rule)
                check(not rule["pin"] or rule["pin"] in versions)
                check(not data["trial"] or rule["pin"] != data["trial"])
                data["rules"][name] = rule
            else:
                check(set(options) == keys | {"dev", "test", "trial"})
                dev, test, trial = (options[k] for k in ("dev", "test", "trial"))
                check((dev == "" or dev in versions) and isinstance(test, str))
                check((trial == "" and test == "") or (test in names and trial in versions
                      and trial not in (stable, dev) and all(r["pin"] != trial for r in data["rules"].values())))
                if trial:
                    rule = data["rules"].get(test, DEFAULT)
                    check(not rule["pin"] and rule["channel"] != "off")
                data.update(dev=dev, test=test, trial=trial)
            os.makedirs(store.root, exist_ok=True)
            _atomic_json(path, data)
        now = time.time()
        rows = []
        for name, spec in names.items():
            report = REPORTS.get(name, {})
            rows.append(dict(id=name, title=policy.label(spec.get("title") or name), panel=policy.label(spec["panel"]),
                             report=report, online=0 <= now-report.get("seen", 0) <= 900,
                             rule=data["rules"].get(name, DEFAULT),
                             offered=target(name, data, stable, time.localtime().tm_hour)))
        return dict(rows=rows, versions=versions, stable=stable, dev=data["dev"], trial=data["trial"],
                    test=data["test"] if data["test"] in names else "", writable=writable,
                    revision=revision(data, manifest))


def personalized(cfg, store, manifest, args):
    name = args.get("screen", "")
    if not ID.fullmatch(name) or ((cfg.get("screens") or {}).get(name) is not None and name not in dict(profiles(cfg))):
        return {"paused": True, "latest": None, "versions": []}
    with LOCK:
        if name not in dict(profiles(cfg)):
            # Экран без профиля сохраняет общий режим, как и старые прошивки.
            return manifest
        try:
            ip = str(ipaddress.IPv4Address(args.get("ip", "")))
        except ValueError:
            ip = ""
        event = args.get("event")
        fw = args.get("version")
        layout = args.get("layout", "")
        if (version(fw) and event in EVENTS and args.get("board") == "4848S040"
                and re.fullmatch("[0-9a-f]{8}", layout)):
            old = REPORTS.get(name, {})
            report = dict(seen=int(time.time()), ip=ip, board="Guition ESP32-4848S040",
                          version=fw, layout=layout, event=event)
            if event in ("installed", "rollback", "failed"):
                report.update(result=event, at=report["seen"])
            elif "result" in old:
                report.update(result=old["result"], at=old["at"])
            REPORTS[name] = report
        try:
            _, data = read(store)
            choice = target(name, data, manifest["latest"], time.localtime().tm_hour)
        except (OSError, ValueError):
            raise FirmwareError("Не удалось прочитать правила OTA")
        entries = [v for v in manifest["versions"] if v["version"] == choice]
        if len(entries) != 1:
            return {"paused": True, "latest": None, "versions": []}
        return {"latest": choice, "versions": entries}
