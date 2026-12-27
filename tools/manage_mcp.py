"""Локальная настройка встроенного MCP для штатной службы WB7."""
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import check_vendor_updates, mcp_probe
from wbpanel.config import Config
from wbpanel.mcp_transport import authorization

UNIT = "wb-svg-panel.service"
ADMIN = Path("/etc/wb-panel-mcp-admin.env")
DROP = Path("/etc/systemd/system") / (UNIT + ".d/92-mcp-admin.conf")


def service(action):
    subprocess.run(["systemctl", action, UNIT] if action != "daemon-reload"
                   else ["systemctl", action], check=True)


def process():
    pid = int(subprocess.check_output(["systemctl", "show", UNIT, "-p", "MainPID", "--value"]))
    if pid <= 1:
        raise RuntimeError("Служба панели не запущена")
    proc = Path("/proc") / str(pid)
    if (proc / "cwd").resolve() != ROOT:
        raise RuntimeError("Запустите update.sh из каталога работающей панели")
    env = dict(os.fsdecode(s).split("=", 1) for s in (proc / "environ").read_bytes().split(b"\0")
               if s.startswith((b"WB_MCP_", b"WB_PANEL_CONFIG=")))
    return proc, env


def owns_port(proc, port):
    # Не передавать ключ постороннему процессу на том же порту.
    addr = "0100007F:%04X" % port
    for line in (proc / "net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1] == addr and fields[3] == "0A":
            for fd in (proc / "fd").iterdir():
                try:
                    if os.readlink(fd) == "socket:[%s]" % fields[9]:
                        return True
                except FileNotFoundError:
                    continue
    return False


def start():
    service("daemon-reload")
    service("start")
    for _ in range(20):
        conn = http.client.HTTPConnection("127.0.0.1", 8088, timeout=1)
        try:
            conn.request("GET", "/healthz")
            if conn.getresponse().status == 200:
                return
        except (OSError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.5)
    raise RuntimeError("Панель не ответила на /healthz")


def replace(path, data, mode=0o600):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), mode)
            os.fsync(out.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def apply(changes, verify, access, saved):
    service("stop")
    old = {}
    try:
        if (access.read_bytes() if access.exists() else None) != saved:
            raise RuntimeError("Настройки изменились в интерфейсе. Повторите команду.")
        for path, data in changes.items():
            if path != access and path.exists():
                raise RuntimeError("Файл настроек systemd уже существует")
            old[path] = (path.read_bytes(), path.stat().st_mode & 0o777) if path.exists() else (None,)
            replace(path, data)
        start()
        verify()
    except BaseException:
        print("Ошибка настройки MCP. Возвращаю прежние настройки.")
        service("stop")
        for path, snapshot in old.items():
            replace(path, *snapshot)
        start()
        print("Настройки восстановлены, панель отвечает.")
        raise


def manage(action):
    proc, env = process()
    config = Path(env.get("WB_PANEL_CONFIG", ROOT / "config.yaml")).resolve()
    if not config.is_file():
        raise RuntimeError("Не найден файл настроек панели")
    cfg = Config(str(config))
    access = config.parent / "data/mcp-access.json"
    port = int(cfg.get("mcp_port", 8099))
    if not 1 <= port <= 65535:
        raise RuntimeError("Проверьте mcp_port")
    if any(p.is_symlink() for p in (access, DROP, ADMIN)):
        raise RuntimeError("Проверьте символьные ссылки файлов MCP")
    saved = access.read_bytes() if access.exists() else None
    changes = {}
    if action == "disable":
        key = ""
        disabled = b'{"key":"","write":false}\n'
        if saved != disabled or owns_port(proc, port):
            changes[access] = disabled
    else:
        check_vendor_updates.check()
        from vendor.py_http_mcp_server import McpServer  # noqa: F401
        if saved is not None:
            state = json.loads(saved)
            key = state["key"]
            if type(key) is not str or type(state["write"]) is not bool:
                raise RuntimeError("Проверьте mcp-access.json")
        else:
            key = env.get("WB_MCP_TOKEN", "") if cfg.get("mcp_enabled") is True else ""
        if action == "enable":
            if not owns_port(proc, port):
                with socket.socket() as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    sock.bind(("127.0.0.1", port))
            if not key:
                key = secrets.token_urlsafe(36)
                changes[access] = (json.dumps(dict(key=key, write=False)) + "\n").encode()
            if len(env.get("WB_MCP_ADMIN", "")) < 32:
                if ADMIN.exists() or DROP.exists():
                    raise RuntimeError("Проверьте существующие настройки WB_MCP_ADMIN и systemd")
                changes[ADMIN] = ("WB_MCP_ADMIN=" + secrets.token_urlsafe(36) + "\n").encode()
                changes[DROP] = ("[Service]\nEnvironmentFile=-%s\n" % ADMIN).encode()
        elif not key:
            raise RuntimeError("MCP выключен или ключ отсутствует")
        authorization(key)

    def verify():
        current, active = process()
        if action == "disable":
            if owns_port(current, port):
                raise RuntimeError("Слушатель MCP остался активен")
            print("MCP выключен")
            return
        if action == "enable" and len(active.get("WB_MCP_ADMIN", "")) < 32:
            raise RuntimeError("Служба не получила WB_MCP_ADMIN")
        if not owns_port(current, port):
            raise RuntimeError("Панель не слушает порт MCP")
        os.environ.update(WB_MCP_TOKEN=key, WB_MCP_PORT=str(port))
        mcp_probe.probe()
        print("MCP только на контроллере · http://127.0.0.1:%d/mcp" % port)
        print("С телефона или ПК откройте список панелей по HTTPS → Менеджер MCP.")
        if ADMIN.is_file():
            print("Ключ для входа в менеджер · WB_MCP_ADMIN в", ADMIN)
        elif active.get("WB_MCP_ADMIN"):
            print("Для входа используйте WB_MCP_ADMIN из настроек службы.")
        if access.is_file():
            print("Токен внешнего клиента · поле key в", access)

    if changes:
        apply(changes, verify, access, saved)
    else:
        verify()


if __name__ == "__main__":
    if os.geteuid() or sys.argv[1:] not in (["enable"], ["disable"], ["check"]):
        sys.exit("Запустите от root через update.sh --enable-mcp, --disable-mcp или --check-mcp")
    try:
        manage(sys.argv[1])
    except RuntimeError as err:
        sys.exit(str(err))
    except Exception as err:
        sys.exit("Ошибка MCP (%s). Проверьте конфигурацию, порт и службу wb-svg-panel." % type(err).__name__)
