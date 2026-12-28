"""EXT-5. Standalone worker installed separately and also used as the IPC client."""
import fcntl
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
ERRORS = {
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
    if not available():
        return "offline"
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(24)
            conn.connect(SOCKET)
            conn.sendall((action + " " + unit).encode("ascii"))
            conn.shutdown(socket.SHUT_WR)
            result = receive(conn).decode("ascii")
            return result if result in ERRORS or result == "ok" else "offline"
    except socket.timeout:
        return "timeout"
    except (OSError, UnicodeError):
        return "offline"


def execute(action, unit):
    if action not in ACTIONS or unit not in UNITS:
        return "denied"
    try:
        with open(__file__, "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = subprocess.run(["/bin/systemctl", "--no-ask-password", action, unit],
                                    timeout=18, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
            return "ok" if result.returncode == 0 else "failed"
    except BlockingIOError:
        return "busy"
    except subprocess.TimeoutExpired:
        return "timeout"
    except OSError:
        return "failed"


def handle(conn):
    conn.settimeout(2)
    action = unit = "-"
    result = "denied"
    try:
        if peer(conn) == 0:
            command = COMMANDS.get(receive(conn))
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
