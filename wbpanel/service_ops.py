"""EXT-5. Standalone worker installed separately and also used as the IPC client."""
import fcntl
import ipaddress
import re
import os
import socket
import stat
import struct
import subprocess
import sys

UNITS = {"wb-haier.service": "Haier", "wb-tuya.service": "Tuya",
         "wb-tv.service": "Телевизоры", "go2rtc.service": "go2rtc"}
ACTIONS = ("start", "stop", "restart")
SOCKET = "/run/wb-panel-ops.sock"
COMMANDS = {(action + " " + unit).encode("ascii"): (action, unit)
            for unit in UNITS for action in ACTIONS}
TLS_ERRORS = {41: "tls_busy", 42: "tls_other", 43: "tls_ip", 44: "tls_nginx", 45: "tls_probe"}
BRIDGE_ERRORS = {51: "package", 52: "reverted", 53: "recovery"}
ERRORS = {
    "package": "Проверьте пакет, конфигурацию и журнал wb-panel-bridge на WB.",
    "reverted": "Проверка службы не пройдена. Изменения отменены.",
    "recovery": "Не удалось подтвердить восстановление. Проверьте службу и резервную копию на WB.",
    "tls_busy": "На выбранном IP порт недоступен. Обновите список и выберите свободный порт.",
    "tls_other": "На выбранном IP порт свободен, но nginx не может занять его на WB. Выберите другой порт.",
    "tls_ip": "Не удалось привязать адрес. Проверьте подключение WB и обновите список интерфейсов.",
    "tls_nginx": "Ошибка проверки или перезагрузки nginx. Проверьте nginx -t на WB.",
    "tls_probe": "nginx не отдал ожидаемый сертификат по выбранному адресу. Проверьте журнал wb-panel-https.",
    "busy": "Уже выполняется операция. Проверьте состояние службы.",
    "timeout": "Нет подтверждения от systemd. Обновите состояние перед повтором.",
    "failed": "systemd вернул ошибку. Проверьте журнал службы на WB.",
    "denied": "Операция запрещена.",
    "offline": "Нет связи со службой управления. Проверьте её на WB.",
}


def receive(conn):
    buf = bytearray()
    while len(buf) <= 64:
        chunk = conn.recv(65 - len(buf))
        if not chunk:
            return bytes(buf)
        buf.extend(chunk)
    return b""


def peer(conn):
    return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def available():
    try:
        info = os.lstat(SOCKET)
        return stat.S_ISSOCK(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077
    except OSError:
        return False


def request(action, unit):
    if action not in ACTIONS or not isinstance(unit, str) or unit not in UNITS:
        return "denied"
    return exchange((action + " " + unit).encode("ascii"))


def exchange(message):
    if not available():
        return "offline"
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(285 if message.startswith((b"tls ", b"pkg ")) else 24)
            conn.connect(SOCKET)
            conn.sendall(message)
            conn.shutdown(socket.SHUT_WR)
            result = receive(conn).decode("ascii")
            return result if result in ERRORS or result == "ok" else "offline"
    except socket.timeout:
        return "timeout"
    except (OSError, UnicodeError):
        return "offline"


def tls_unit(message):
    if message in (b"tls disable", b"tls reissue"):
        return "wb-panel-https@" + message[4:].decode() + ".service"
    match = re.fullmatch(rb"tls setup-([0-9.]{7,15})-([0-9]{1,2})-([0-9]{4,5})", message)
    if not match or not 1024 <= int(match[3]) <= 65535:
        return None
    try:
        ipaddress.IPv4Interface(match[1].decode() + "/" + match[2].decode())
    except ValueError:
        return None
    return "wb-panel-https@" + message[4:].decode() + ".service"


def execute(action, unit):
    if action not in ACTIONS or unit not in UNITS:
        return "denied"
    return _systemctl(action, unit)


def _systemctl(action, unit):
    try:
        with open(__file__, "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = subprocess.run(["/bin/systemctl", "--no-ask-password", action, unit],
                                    timeout=275 if unit.startswith(("wb-panel-https@", "wb-panel-bridge@")) else 18, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
            if result.returncode and unit.startswith(("wb-panel-https@", "wb-panel-bridge@")):
                status = subprocess.check_output(["/bin/systemctl", "show", "-p", "ExecMainStatus",
                                                  "--value", unit], timeout=3, stderr=subprocess.DEVNULL)
                errors = BRIDGE_ERRORS if unit.startswith("wb-panel-bridge@") else TLS_ERRORS
                return errors.get(int(status.strip()), "failed")
            return "ok" if result.returncode == 0 else "failed"
    except BlockingIOError:
        return "busy"
    except subprocess.TimeoutExpired:
        return "timeout"
    except (OSError, ValueError, subprocess.CalledProcessError):
        return "failed"


def handle(conn):
    conn.settimeout(2)
    action = unit = "-"
    result = "denied"
    try:
        if peer(conn) == 0:
            message = receive(conn)
            command = COMMANDS.get(message)
            target = tls_unit(message)
            if re.fullmatch(rb"pkg (haier|tv|tuya)-(install|update|rollback|edit)-[0-9a-f]{32}", message):
                target = "wb-panel-bridge@" + message[4:].decode() + ".service"
            if target:
                action, unit = "start", target
                result = _systemctl(action, unit)
            if command:
                action, unit = command
                result = execute(action, unit)
        conn.sendall(result.encode("ascii"))
    except OSError:
        pass
    finally:
        # Never log raw requests, environment, state, stdout or stderr of other units.
        print("wb-panel-ops", action, unit, result, file=sys.stderr)


if __name__ == "__main__":
    with socket.socket(fileno=0) as connection:
        handle(connection)
