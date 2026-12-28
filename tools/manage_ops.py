"""Install or remove the optional socket worker, independent of the panel service."""
import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile

SOCKET = "wb-panel-ops.socket"
SYSTEM = Path("/etc/systemd/system")
WORKER = Path("/usr/local/lib/wb-panel-ops.py")
SOURCE = Path(__file__).resolve().parents[1] / "wbpanel/service_ops.py"
MARK = b"# Managed by wb-svg-panel EXT-5\n"
FILES = {
    WORKER: SOURCE.read_bytes(),
    WORKER.with_name("wb-panel-bridge.py"): SOURCE.with_name("bridge_manager.py").read_bytes(),
    SYSTEM / "wb-panel-bridge@.service": b"""[Unit]
Description=Local WB bridge operation
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/lib/wb-panel-bridge.py %i
UMask=0077
TimeoutStartSec=240
""",
    WORKER.with_name("wb-panel-https.py"): (Path(__file__).with_name("local_https.py")).read_bytes(),
    SYSTEM / "wb-panel-https@.service": b"""[Unit]
Description=Local WB panel HTTPS operation

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I -S /usr/local/lib/wb-panel-https.py %i
UMask=0077
TimeoutStartSec=270
""",
    SYSTEM / SOCKET: b"""[Unit]
Description=WB panel local service management

[Socket]
ListenStream=/run/wb-panel-ops.sock
SocketUser=root
SocketMode=0600
Accept=yes
MaxConnections=4
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
""",
    SYSTEM / "wb-panel-ops@.service": b"""[Unit]
Description=WB panel service request

[Service]
User=root
ExecStart=/usr/bin/python3 -I -S /usr/local/lib/wb-panel-ops.py
StandardInput=socket
StandardOutput=journal
StandardError=journal
SyslogIdentifier=wb-panel-ops
RuntimeMaxSec=290
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_UNIX
RestrictSUIDSGID=yes
UMask=0077
""",
}


def ctl(*args, check=True):
    return subprocess.run(["systemctl", *args], check=check, timeout=30,
                          stdout=subprocess.DEVNULL).returncode == 0


def write(path, content):
    if content is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    try:
        os.chmod(tmp.name, 0o644)
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def manage(action):
    old = {}
    for path in FILES:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Занят путь " + str(path))
        old[path] = path.read_bytes() if path.exists() else None
        if old[path] is not None and not old[path].startswith(MARK):
            raise ValueError("Чужой файл " + str(path))
    present = old[SYSTEM / SOCKET] is not None
    active = ctl("is-active", SOCKET, check=False)
    enabled = ctl("is-enabled", SOCKET, check=False)
    if not present and (enabled or active):
        raise ValueError("Уже есть внешняя служба " + SOCKET)
    expected = {p: MARK + content for p, content in FILES.items()}
    if action == "check":
        if active and enabled and old == expected:
            print("Управление включено. Расширения → Службы контроллера.")
        else:
            raise SystemExit("Управление отключено или требует обновления: sh update.sh --enable-ops")
        return
    if action == "disable" and not any(old.values()):
        print("Управление уже отключено.")
        return
    try:
        if present:
            ctl("disable", "--now", SOCKET)
        for path, content in expected.items():
            write(path, content if action == "enable" else None)
        ctl("daemon-reload")
        if action == "enable":
            ctl("enable", "--now", SOCKET)
            ctl("is-active", SOCKET)
    except Exception:
        if (SYSTEM / SOCKET).exists():
            ctl("disable", "--now", SOCKET, check=False)
        for path, content in old.items():
            write(path, content)
        ctl("daemon-reload")
        if enabled:
            ctl("enable", SOCKET)
        if active:
            ctl("start", SOCKET)
        raise
    print("Управление включено. Расширения → Службы контроллера." if action == "enable"
          else "Управление отключено. Сами расширения продолжают работать.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "enable", "disable"])
    args = parser.parse_args()
    if os.geteuid():
        parser.error("Нужны права root на WB.")
    try:
        with open("/run/wb-panel-ops.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            manage(args.action)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise SystemExit("Ошибка управления расширениями: " + str(error))
