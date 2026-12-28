"""Offline bridge packages. Also installed as a standalone, isolated systemd worker."""
import fcntl
import hashlib
import importlib.util
import json
import ipaddress
import math
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

DATA = Path("/mnt/data")
CATALOG = DATA / "wb-panel-packages"
SYSTEM = Path("/etc/systemd/system")
SCRIPTS = {"tv": "wb_tv.py", "haier": "wb_haier_bridge.py", "tuya": "wb_tuya_bridge.py"}
LABELS = {"tv": "Телевизоры", "haier": "Haier", "tuya": "Tuya"}
VERSION = ".wb-panel-version"
MANIFEST = "wb-package.json"
ACTIONS = ("install", "update", "rollback")


class Failure(Exception):
    def __init__(self, message, code=51):
        super().__init__(message)
        self.code = code


def require(ok, message):
    if not ok:
        raise Failure(message)


def paths(key):
    require(key in SCRIPTS, "Неизвестный мост")
    name = "wb-" + key
    return DATA / name, CATALOG / name, DATA / ("." + name + "-previous"), SYSTEM / (name + ".service")


def trusted(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022,
            "Каталог должен принадлежать root без записи для группы и остальных")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 1024 * 1024,
            "Проверьте наличие и размер JSON")
    doc = json.loads(path.read_bytes())
    require(isinstance(doc, dict), "Ожидается объект JSON")
    return doc


def files(root, compile_code=False):
    items = {}
    total = 0
    for base, dirs, names in os.walk(root, onerror=raise_io):
        for name in dirs + names:
            path = Path(base) / name
            info = path.lstat()
            require(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode),
                    "Ссылки и специальные файлы не поддерживаются")
            if stat.S_ISDIR(info.st_mode):
                continue
            total += info.st_size
            require(total <= 64 * 1024 * 1024 and len(items) < 4000, "Каталог больше лимита 64 МиБ или 4000 файлов")
            rel = str(path.relative_to(root))
            data = path.read_bytes()
            if compile_code and name.endswith(".py"):
                compile(data, rel, "exec")
            items[rel] = digest(data)
    return items


def raise_io(error):
    raise error


def copy(source, dest):
    shutil.copytree(source, dest, dirs_exist_ok=True, symlinks=True,
                    ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))


def manifest(key, folder, verify=False):
    doc = read_json(folder / MANIFEST)
    require(doc.get("bridge") == key and re.fullmatch(r"[a-zA-Z0-9._+-]{1,48}", str(doc.get("version", ""))),
            "Неверное имя или версия пакета")
    require(doc.get("arch") == platform.machine() and sys.version_info[:2] >= (3, 9)
            and sys.platform == "linux", "Несовместимая архитектура WB или Python")
    for module in doc.get("modules", []):
        require(isinstance(module, str) and module.isidentifier() and importlib.util.find_spec(module),
                "Не установлена зависимость Python: " + str(module))
    if verify:
        entries = files(folder, True)
        entries.pop(MANIFEST)
        require(entries == doc["files"] and SCRIPTS[key] in entries, "Состав пакета изменён")
    return str(doc["version"])


def stage(key, version, source, modules):
    live, package, _, _ = paths(key)
    require(source.is_dir() and source.resolve() != live.resolve()
            and source.resolve() not in package.resolve().parents and package.resolve() != source.resolve(),
            "Укажите отдельный каталог поставки")
    CATALOG.mkdir(mode=0o700, exist_ok=True)
    trusted(CATALOG)
    with tempfile.TemporaryDirectory(dir=CATALOG) as tmp:
        target = Path(tmp) / "new"
        copy(source, target)
        entries = files(target, True)
        require(MANIFEST not in entries and VERSION not in entries, "В исходниках уже есть служебные файлы пакета")
        if "config.json" in entries:
            read_json(target / "config.json")
        doc = dict(bridge=key, version=version, arch=platform.machine(), modules=modules, files=entries)
        (target / MANIFEST).write_text(json.dumps(doc))
        manifest(key, target, True)
        target.chmod(0o700)
        if package.exists():
            trusted(package)
            package.rename(Path(tmp) / "old")
        try:
            target.rename(package)
        except Exception:
            if (Path(tmp) / "old").exists():
                (Path(tmp) / "old").rename(package)
            raise


def version_of(folder):
    marker = folder / VERSION
    if not marker.is_file() or marker.is_symlink():
        return "внешняя"
    version = marker.read_text().strip()
    return version if re.fullmatch(r"[a-zA-Z0-9._+-]{1,48}", version) else "внешняя"


def inspect(key):
    live, package, backup, unit = paths(key)
    result = dict(id=key, name=LABELS[key], actions=[], current="", candidate="", note="")
    try:
        for path in (live, package, backup, unit):
            require(not path.is_symlink(), "Нестандартное размещение. Проверьте пути на WB")
        installed = live.is_dir() and (live / SCRIPTS[key]).is_file() and unit.is_file()
        require(installed or not (live.exists() or unit.exists()), "Неполная установка. Проверьте каталог и службу на WB")
        parts = [key]
        if installed:
            result["current"] = version_of(live)
            parts.extend([result["current"], digest(unit.read_bytes()), digest((live / SCRIPTS[key]).read_bytes())])
            if backup.is_dir() and (backup / SCRIPTS[key]).is_file():
                result["previous"] = version_of(backup)
                result["actions"].append("rollback")
                parts.append(str(backup.stat().st_ino))
        if "rollback" in result["actions"]:
            result["revision"] = digest(json.dumps(parts).encode())[:32]
        if package.exists():
            trusted(CATALOG)
            trusted(package)
            result["candidate"] = manifest(key, package)
            parts.append(digest((package / MANIFEST).read_bytes()))
            if not installed and not (package / "config.json").is_file():
                result["note"] = "Для установки нужен config.json в пакете"
            elif result["candidate"] != result["current"]:
                result["actions"].append("update" if installed else "install")
            else:
                result["note"] = "Установлена версия из каталога"
        else:
            result["note"] = "Нет локального пакета"
        result["revision"] = digest(json.dumps(parts).encode())[:32]
    except (OSError, ValueError, Failure, KeyError, TypeError) as exc:
        result.update(actions=["rollback"] if "revision" in result else [], note=str(exc) if isinstance(exc, Failure) else "Не удалось проверить пакет")
    return result


def ctl(*args, check=True):
    return subprocess.run(["/bin/systemctl", "--no-ask-password", *args], check=check,
                          timeout=25, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)


def healthy(name):
    for attempt in range(12):
        if ctl("is-active", name, check=False).returncode == 0:
            pid = ctl("show", "-p", "MainPID", "--value", name).stdout.strip()
            time.sleep(3)
            return pid.isdigit() and int(pid) > 0 and ctl("is-active", name, check=False).returncode == 0 and (
                ctl("show", "-p", "MainPID", "--value", name).stdout.strip() == pid)
        time.sleep(.5)
    return False


def deploy(key, action, revision):
    live, package, backup, unit = paths(key)
    plan = inspect(key)
    require(action in plan["actions"] and plan["revision"] == revision, "Обновите список пакетов")
    fresh = action == "install"
    name = unit.name
    if fresh:
        require(not backup.exists() and ctl("show", "-p", "LoadState", "--value", name, check=False).stdout.strip()
                == "not-found", "Обнаружена другая установка")
    else:
        trusted(live)
        files(live)
        require(str(live / SCRIPTS[key]) in ctl("show", "-p", "ExecStart", "--value", name).stdout,
                "Служба запускает другой мост")
    source = backup if action == "rollback" else package
    trusted(source)
    if backup.exists():
        trusted(backup)
        require((backup / SCRIPTS[key]).is_file(), "Проверьте резервный каталог")
    files(source, True)
    source_version = manifest(key, source, True) if action != "rollback" else None
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        candidate, saved = Path(tmp) / "new", Path(tmp) / "old"
        if not fresh and action == "update":
            shutil.copytree(live, candidate, symlinks=True)
        if action == "rollback":
            shutil.copytree(source, candidate, symlinks=True)
        else:
            copy(source, candidate)
        if source_version:
            manifest_copy = candidate / MANIFEST
            manifest_copy.unlink()
            (candidate / VERSION).write_text(source_version)
        files(candidate, True)
        if not fresh and action == "update":
            shutil.copystat(live, candidate)
        read_json(candidate / "config.json" if action != "update" else live / "config.json")
        if action != "update":
            (candidate / "config.json").chmod(0o600)
        active = not fresh and ctl("is-active", name, check=False).returncode == 0
        created = False
        switched = False
        try:
            if fresh:
                with unit.open("x") as out:
                    created = True
                    out.write(f"[Unit]\nDescription=WB {key} bridge\nAfter=network.target mosquitto.service\n"
                              f"[Service]\nWorkingDirectory={live}\nExecStart=/usr/bin/python3 {live / SCRIPTS[key]}\n"
                              "Restart=on-failure\nRestartSec=5\n[Install]\nWantedBy=multi-user.target\n")
                ctl("daemon-reload")
            else:
                ctl("stop", name)
                # Take the final settings after shutdown, including last-minute writes.
                if action == "update":
                    read_json(live / "config.json")
                    shutil.copy2(live / "config.json", candidate / "config.json")
                    (candidate / "config.json").chmod(0o600)
                live.rename(saved)
            candidate.rename(live)
            switched = True
            if fresh:
                ctl("enable", name)
            ctl("start", name)
            require(healthy(name), "Служба не запустилась")
            if not fresh:
                if not active:
                    ctl("stop", name)
                if backup.exists():
                    backup.rename(Path(tmp) / "obsolete")
                saved.rename(backup)
        except Exception as error:
            try:
                if switched:
                    ctl("stop", name)
                    live.rename(candidate)
                if fresh and created:
                    ctl("disable", name, check=False)
                    unit.unlink()
                    ctl("daemon-reload")
                if saved.exists():
                    saved.rename(live)
                if (Path(tmp) / "obsolete").exists() and not backup.exists():
                    (Path(tmp) / "obsolete").rename(backup)
                if active:
                    ctl("start", name)
                    require(healthy(name), "Проверьте прежнюю службу")
            except Exception:
                if saved.exists():
                    saved.rename(DATA / (".recovery-" + Path(tmp).name))
                raise Failure("Проверьте восстановление на WB", 53) from error
            raise Failure("Изменения отменены", 52) from error


# Existing installations have independent JSON schemas. Only known scalar fields
# can be replaced. The client never supplies a path or a complete document.
LABEL_MAP = {
    "name": "Имя", "title": "Название", "room": "Комната", "alias": "Подпись",
    "ip": "IP", "address": "Адрес", "host": "Хост", "port": "Порт",
    "mqtt_host": "Хост MQTT", "mqtt_port": "Порт MQTT", "broker": "Брокер",
    "mqtt_broker": "Брокер MQTT", "mqtt_prefix": "Префикс MQTT",
    "device_id": "ID устройства", "wb_id": "ID на WB", "client_id": "ID клиента",
    "mqtt_device": "Устройство MQTT", "mqtt_id": "ID MQTT", "mqtt_name": "Имя MQTT",
    "enabled": "Включено", "debug": "Отладка", "version": "Версия протокола",
    "protocol_version": "Версия протокола", "model": "Модель", "region": "Регион",
    "timeout": "Таймаут", "interval": "Интервал", "poll_interval": "Интервал опроса",
    "poll": "Опрос", "reconnect_interval": "Интервал переподключения",
    "keepalive": "Keepalive", "poll_seconds": "Опрос, сек.", "mac": "MAC",
    "local_key": "Локальный ключ", "localkey": "Локальный ключ",
    "password": "Пароль", "passwd": "Пароль", "mqtt_password": "Пароль MQTT",
    "token": "Токен", "api_key": "Ключ API", "username": "Логин",
    "user": "Пользователь", "email": "Почта", "mqtt_user": "Пользователь MQTT",
}
HIDDEN = {"local_key", "localkey", "password", "passwd", "mqtt_password", "token",
          "api_key", "username", "user", "email", "mqtt_user"}
GROUPS = {"mqtt": "MQTT", "devices": "Устройства", "tvs": "Телевизоры", "tv": "TV",
          "haier": "Haier", "tuya": "Tuya", "climates": "Климат", "ac": "Кондиционеры",
          "connection": "Подключение", "settings": "Настройки", "broker": "Брокер"}


def fields(doc):
    values = []

    def walk(obj, group, depth):
        require(depth <= 16, "Слишком много уровней JSON")
        if isinstance(obj, list):
            for i, item in enumerate(obj):
                walk(item, group + [str(i + 1)], depth + 1)
        elif isinstance(obj, dict):
            for i, (name, value) in enumerate(obj.items()):
                low = name.lower().replace("-", "_")
                if isinstance(value, (list, dict)):
                    if low not in HIDDEN and not re.search("secret|pass|token|key|auth|credentials", low):
                        walk(value, group + [GROUPS.get(low, "Группа " + str(i+1))], depth + 1)
                    continue
                base = re.sub("_(sec|seconds|s|ms)$", "", low)
                if base not in LABEL_MAP or value is None:
                    continue
                hidden = base in HIDDEN
                kind = {str: "text", int: "integer", float: "number", bool: "boolean"}[type(value)]
                if hidden and kind != "text":
                    continue
                if kind == "text" and not hidden and (len(value) > 160 or re.search(r"[@/\\?=\r\n]", value)):
                    continue
                field = dict(index=len(values), group=" / ".join(group) or "Общие",
                             label=LABEL_MAP[base], key=name, kind="secret" if hidden else kind,
                             value=None if hidden else value)
                values.append((field, obj, name, base))
                require(len(values) <= 500, "Более 500 полей. Используйте файл на WB.")
    walk(doc, [], 0)
    return values


def validate_value(field, base, value):
    if field["kind"] == "secret":
        require(type(value) is str and 0 < len(value) <= 2048 and "\0" not in value, "Проверьте новое значение")
        return
    require(type(value) == type(field["value"]), "Тип поля изменять нельзя")
    if isinstance(value, str):
        require(value.strip() and len(value) <= 160 and not re.search(r"[@/\\?=\x00-\x1f]", value),
                "Проверьте текст поля")
    if base in ("port", "mqtt_port"):
        require(str(value).isascii() and str(value).isdigit() and 1 <= int(value) <= 65535, "Проверьте порт")
    if base == "ip":
        ipaddress.ip_address(value)
    if base in ("mqtt_host", "host", "address", "mqtt_broker", "broker"):
        require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:-]+", value), "Проверьте адрес")
    if type(value) in (float, int):
        require(math.isfinite(value) and 0 <= value <= 2147483647, "Число вне диапазона")


def parse_config(raw):
    def pairs(items):
        data = dict(items)
        require(len(data) == len(items), "Повторяющиеся ключи в config.json")
        return data
    doc = json.loads(raw, object_pairs_hook=pairs)
    require(isinstance(doc, dict), "Ожидается объект JSON")
    json.dumps(doc, allow_nan=False)
    return doc


def load_config(key):
    live, _, _, unit = paths(key)
    trusted(live)
    path = live / "config.json"
    script = live / SCRIPTS[key]
    require(not unit.is_symlink() and unit.is_file() and not script.is_symlink() and script.is_file()
            and not path.is_symlink() and path.is_file()
            and path.stat().st_size <= 1024 * 1024, "Нужны служба, файл моста и config.json")
    raw = path.read_bytes()
    doc = parse_config(raw)
    return path, raw, doc


def plan_config(key, revision, changes):
    path, raw, doc = load_config(key)
    require(digest(raw) == revision, "Настройки изменились. Откройте заново.")
    items = fields(doc)
    diff = []
    require(isinstance(changes, list) and 0 < len(changes) <= len(items), "Выберите изменения")
    seen = set()
    for change in changes:
        require(isinstance(change, dict) and set(change) == {"index", "value"}, "Неверное поле")
        i, value = change["index"], change["value"]
        require(type(i) is int and 0 <= i < len(items) and i not in seen, "Неверный номер поля")
        seen.add(i)
        field, parent, name, base = items[i]
        if field["kind"] == "number" and type(value) is int:
            value = float(value)
        validate_value(field, base, value)
        if field["kind"] != "secret" and parent[name] == value:
            continue
        parent[name] = value
        diff.append(dict(label=field["group"] + " · " + field["label"],
                         before=field["value"], after=None if field["kind"] == "secret" else value))
    require(diff, "Нет изменений")
    updated = (json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    require(len(updated) <= 1024 * 1024, "Слишком большой файл")
    return path, raw, updated, diff


def connection(name):
    try:
        if ctl("is-active", name, check=False).returncode:
            return "inactive"
        pid = ctl("show", "-p", "MainPID", "--value", name).stdout.strip()
        if not pid.isdigit() or int(pid) == 0:
            return "unknown"
        sockets = subprocess.check_output(["ss", "-Htnp", "state", "established"],
                                          timeout=3, stderr=subprocess.DEVNULL, text=True)
        return "tcp" if "pid=" + pid + "," in sockets else "none"
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return "unknown"


def write_config(path, raw, owner):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        pending = Path(tmp.name)
        try:
            os.fchown(tmp.fileno(), owner.st_uid, owner.st_gid)
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def apply_config(key, revision, changes):
    path, raw, updated, _ = plan_config(key, revision, changes)
    unit = paths(key)[3].name
    require(str(path.parent / SCRIPTS[key]) in ctl("show", "-p", "ExecStart", "--value", unit).stdout,
            "Нестандартный запуск моста")
    before = connection(unit)
    active = ctl("is-active", unit, check=False).returncode == 0
    backup = path.with_name(".wb-panel-config.previous")
    require(not backup.is_symlink(), "Нестандартная резервная копия")
    owner = path.stat()
    changed = False
    try:
        if active:
            ctl("stop", unit)
        require(path.read_bytes() == raw, "Настройки изменились при остановке")
        write_config(backup, raw, owner)
        write_config(path, updated, owner)
        changed = True
        if active:
            ctl("start", unit)
            require(healthy(unit), "Ошибка запуска")
            if before == "tcp":
                for _ in range(10):
                    if connection(unit) == "tcp":
                        break
                    time.sleep(1)
                else:
                    raise Failure("Соединение не восстановилось")
    except Exception as error:
        try:
            if changed:
                if active:
                    ctl("stop", unit)
                write_config(path, raw, owner)
            if active:
                ctl("start", unit)
                require(healthy(unit), "Проверьте службу")
        except Exception:
            raise Failure("Проверьте резервную копию", 53) from error
        raise Failure("Изменения отменены", 52) from error


def request_path(ticket):
    return DATA / "wb-svg-panel" / "data" / "bridge-pending" / ticket


def apply_ticket(key, ticket):
    require(re.fullmatch(r"[0-9a-f]{32}", ticket), "Неверный запрос")
    path = request_path(ticket)
    trusted(path.parent)
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.geteuid()
            and not path.stat().st_mode & 0o077 and path.stat().st_size <= 131072, "Нет запроса")
    data = path.read_bytes()
    path.unlink()
    require(digest(data)[:32] == ticket, "Запрос изменён")
    body = json.loads(data)
    require(body["id"] == key and abs(time.time() - body["time"]) < 120, "Запрос устарел")
    apply_config(key, body["revision"], body["changes"])


def main():
    require(os.geteuid() == 0, "Нужны права root")
    os.umask(0o077)
    with open("/run/wb-panel-bridge.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:2] == ["stage"] and len(sys.argv) >= 5:
            stage(sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5:])
            print("Пакет подготовлен. Откройте Расширения.")
            return
        key, action, revision = sys.argv[1].split("-")
        if action == "edit":
            apply_ticket(key, revision)
        else:
            deploy(key, action, revision)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(str(exc) if isinstance(exc, Failure) else "Ошибка проверки моста", file=sys.stderr)
        sys.exit(getattr(exc, "code", 51))
