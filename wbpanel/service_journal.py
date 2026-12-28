"""Администратор получает ограниченную выборку одного журнала без метаданных systemd."""
from datetime import datetime
import json
import re
import subprocess
import time
from urllib.parse import unquote_plus

from .service_ops import UNITS

SOURCES = {**{unit: (name, unit) for unit, name in UNITS.items()},
           "panel": ("Панель, MCP и Voice", "wb-svg-panel.service"),
           "https": ("Локальный HTTPS", "wb-panel-https@*.service"),
           "renew": ("Продление HTTPS", "wb-panel-renew.service"),
           "bridge": ("Установка и настройка мостов", "wb-panel-bridge@*.service"),
           "ops": ("Управление службами", "wb-panel-ops@*.service")}
PERIODS = {15: "15 минут", 60: "1 час", 360: "6 часов", 1440: "24 часа"}
PRIORITIES = ("Авария", "Тревога", "Критично", "Ошибка", "Внимание", "Событие", "Инфо", "Отладка")
MAX_LINES = 300
MAX_BYTES = 192 * 1024
HIDDEN = "[содержимое скрыто]"
# Не пытаемся выделить только значение в JSON, URI и заголовках с пробелами.
SENSITIVE = re.compile(
    r"password|passwd|passphrase|\bpass\b|\bpwd\b|secret|token|bearer|auth|cookie|session|"
    r"api[ _-]?key|local[ _-]?key|private[ _-]?key|\bkey\b|credentials|signature|"
    r"парол|токен|секрет|ключ|://|@|[?&][^\s=]+=|\b[A-Za-z0-9_+-]{24,}\b|"
    r"\b(?:[a-z0-9]+_)*(?:user|login|ssid|pin)\b|-----BEGIN |-----END |"
    r"\\u[0-9a-f]{4}|\\x[0-9a-f]{2}", re.I)


def clean(message, policy):
    if not isinstance(message, str) or not message or len(message) > 4096:
        return HIDDEN
    if not message.isprintable():
        return HIDDEN
    value = message
    for _ in range(4):
        if SENSITIVE.search(value) or policy.contains(value):
            return HIDDEN
        decoded = unquote_plus(value)
        if decoded == value:
            return message
        value = decoded
    return HIDDEN


def export(options, policy):
    if not isinstance(options, dict) or set(options) != {"source", "minutes"}:
        raise ValueError()
    source, minutes = options["source"], options["minutes"]
    if (not isinstance(source, str) or source not in SOURCES
            or type(minutes) is not int or minutes not in PERIODS):
        raise ValueError()
    title, unit = SOURCES[source]
    stamp = datetime.now().astimezone()
    cmd = ["/usr/bin/journalctl", "--no-pager", "--quiet", "-u", unit,
           "--since", "@" + str(int(time.time()) - 60 * minutes),
           "-n", str(MAX_LINES), "-o", "json", "--output-fields=MESSAGE,PRIORITY,__REALTIME_TIMESTAMP"]
    proc = subprocess.run(cmd, capture_output=True, timeout=6, stdin=subprocess.DEVNULL,
                          env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"})
    if proc.returncode and not (b"No data available" in proc.stderr and not proc.stdout):
        raise OSError("journalctl")
    lines, size, hidden = [], 0, 0
    limited = False
    for raw in reversed(proc.stdout.splitlines()[-MAX_LINES:]):
        try:
            item = json.loads(raw)
            when = datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"])/1000000).astimezone()
            level = int(item.get("PRIORITY", "6"))
            message = clean(item.get("MESSAGE"), policy)
        except (KeyError, ValueError, OverflowError, TypeError, RecursionError, OSError):
            continue
        priority = PRIORITIES[level] if 0 <= level < len(PRIORITIES) else "Событие"
        line = f"{when:%Y-%m-%d %H:%M:%S} [{priority}] {message}\n"
        size += len(line.encode("utf-8"))
        if size > MAX_BYTES - 1024:
            limited = True
            break
        lines.append(line)
        hidden += int(message == HIDDEN)
    header = (f"{title} · {unit}\n{stamp:%Y-%m-%d %H:%M:%S %z} · последние {PERIODS[minutes]}\n"
              f"Записей {len(lines)}, скрыто {hidden}. Время контроллера.\n")
    if limited or len(lines) == MAX_LINES:
        header += "Показаны только последние записи в пределах лимита.\n"
    if not lines:
        header += "За выбранный период записей нет.\n"
    return dict(filename=f"{source.removesuffix('.service')}-{stamp:%Y%m%d-%H%M%S}.txt",
                text=header+"\n"+"".join(reversed(lines)), count=len(lines), hidden=hidden)
