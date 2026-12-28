"""Opt-in LAN nginx listener. Local issuer and scheduled renewal."""
import argparse
import errno
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tempfile
import time

ROOT = Path("/etc/nginx/wb-panel-tls")
SITE = Path("/etc/nginx/sites-enabled/wb-panel-tls")
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def address(value):
    if "/" not in value:
        raise ValueError("Укажите IP контроллера с длиной префикса, например 172.24.99.10/24")
    addr = ipaddress.IPv4Interface(value)
    if not any(addr.network.subnet_of(n) for n in PRIVATE):
        raise ValueError("Требуется частная сеть IPv4.")
    return addr


def run(*args, data=None, timeout=30):
    try:
        return subprocess.run(args, input=data, stderr=subprocess.PIPE if args[0] == "openssl" else None,
                              stdout=subprocess.PIPE, check=True, timeout=timeout).stdout
    except subprocess.CalledProcessError as exc:
        if args[:2] != ("openssl", "verify"):
            raise
        # verify emits chain diagnostics on either stream, depending on version.
        detail = (exc.stderr + b"\n" + exc.stdout).decode("utf-8", "replace").strip()
        raise ValueError(f"openssl verify ({exc.returncode}): {detail[:1200]}") from None


def issue(folder, ip, old=None):
    key, cert, ca = folder / "server.key", folder / "server.crt", folder / "panel-ca.crt"
    # OpenSSL 1.1.1 can append -addext to the distro v3_ca profile,
    # leaving two basicConstraints entries. Use one explicit extension source.
    config = folder / "request.cnf"
    config.write_text("[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=WB Panel\n"
                      "[panel_ca]\nbasicConstraints=critical,CA:TRUE,pathlen:0\n"
                      "keyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n")
    signing = folder / "issuer.key"
    if old and (old / "managed").exists():
        # Never silently replace a trusted issuer if its key disappears.
        source = old / "issuer.key"
        if source.is_symlink() or source.stat().st_mode & 0o077:
            raise ValueError("Проверьте права ключа центра.")
        os.link(source, signing)
        shutil.copyfile(old / "panel-ca.crt", ca)
        run("openssl", "x509", "-in", ca, "-noout", "-checkend", str(365 * 86400))
    else:
        if old and ((old / "issuer.key").exists() or (old / "issuer.key").is_symlink()):
            raise ValueError("Повреждён профиль центра. Проверьте конфигурацию.")
        run("openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", signing)
        signing.chmod(0o600)
        run("openssl", "req", "-new", "-x509", "-sha256", "-days", "7305", "-key", signing,
            "-subj", "/CN=WB Panel " + ip, "-config", config, "-extensions", "panel_ca", "-out", ca)
    (folder / "managed").touch()
    csr = folder / "request"
    run("openssl", "req", "-new", "-nodes", "-newkey", "rsa:2048", "-keyout", key,
        "-out", csr, "-subj", "/CN=" + ip, "-config", config, timeout=180)
    config.unlink()
    key.chmod(0o600)
    ext = folder / "extensions"
    ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                   "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n"
                   "extendedKeyUsage=serverAuth\nsubjectAltName=IP:" + ip + "\n")
    run("openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", signing,
        "-set_serial", "0x" + os.urandom(16).hex(), "-out", cert, "-days", "365",
        "-sha256", "-extfile", ext)
    run("openssl", "verify", "-purpose", "sslserver", "-verify_ip", ip, "-CAfile", ca, cert)
    ext.unlink()
    csr.unlink()


def interfaces():
    data = json.loads(run("ip", "-j", "-4", "addr", "show", "up"))
    result = {}
    for dev in data:
        for entry in dev.get("addr_info", []):
            try:
                addr = address(f"{entry['local']}/{entry['prefixlen']}")
            except (KeyError, ValueError):
                continue
            result[str(addr)] = dev.get("ifname", "")
    return result


def addresses():
    return sorted(interfaces())


class SetupError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def check_port(ip, port):
    # Reuse closed connections like nginx, but reject live TCP listeners.
    # Do not request an unrelated ephemeral port to test IP ownership.
    for host in (ip, "0.0.0.0"):
        try:
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((host, port))
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                code = 41 if host == ip else 42
                raise SetupError(code, f"Нельзя привязать {host}:{port}: {exc}") from exc
            raise SetupError(43, f"Проверьте адрес {host}:{port}: {exc}") from exc


def suggested_ports(ip):
    result = {}
    for port in (8443, 9443, 10443):
        try:
            check_port(ip, port)
            result[str(port)] = 0
        except SetupError as exc:
            result[str(port)] = exc.code
    return result


def port_of(folder):
    path = folder / "port"
    port = int(path.read_text()) if path.exists() else 8443
    if not 1024 <= port <= 65535:
        raise ValueError("Недопустимый порт")
    return port


def configure(folder, addr, old=None, port=8443):
    issue(folder, str(addr.ip), old)
    (folder / "port").write_text(str(port))
    (folder / "address").write_text(str(addr))
    # Wildcard bind survives boot before DHCP. Only serve the selected IP and LAN.
    (folder / "site").write_text(f"""server {{
    listen {port} ssl default_server;
    server_name {addr.ip};
    if ($server_addr != {addr.ip}) {{ return 403; }}
    if ($host != {addr.ip}) {{ return 403; }}
    ssl_certificate {folder}/server.crt;
    ssl_certificate_key {folder}/server.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    allow {addr.network};
    deny all;
    location = / {{ return 302 /panel/; }}
    location = /panel {{ return 302 /panel/; }}
    location ^~ /panel/ {{
        proxy_read_timeout 300s;
        proxy_pass http://127.0.0.1:8088/;
        proxy_set_header Host $http_host;
        proxy_set_header X-WB-Panel-Peer $remote_addr;
        proxy_set_header X-WB-Panel-Proto https;
        proxy_set_header X-Forwarded-Proto https;
        proxy_buffering off;
    }}
    location / {{ return 404; }}
}}
""")


def probe(folder):
    ip = str(address((folder / "address").read_text()).ip)
    ctx = ssl.create_default_context(cafile=str(folder / "panel-ca.crt"))
    for attempt in range(10):
        try:
            with socket.create_connection((ip, port_of(folder)), 2) as raw:
                with ctx.wrap_socket(raw, server_hostname=ip) as conn:
                    expected = ssl.PEM_cert_to_DER_cert((folder / "server.crt").read_text())
                    if conn.getpeercert(binary_form=True) != expected:
                        raise OSError("nginx ещё отдаёт прежний сертификат")
                    return
        except OSError:
            if attempt == 9:
                raise
            time.sleep(.2)


def switch(folder):
    if folder is None:
        SITE.unlink(missing_ok=True)
    else:
        # WB may mount sites-enabled separately. Rename must stay on that
        # filesystem. A hidden staging directory stays outside nginx's * glob.
        with tempfile.TemporaryDirectory(prefix=".wb-panel-", dir=SITE.parent) as stage:
            tmp = Path(stage) / "pending"
            tmp.symlink_to(folder / "site")
            tmp.replace(SITE)


def reload_site():
    try:
        run("nginx", "-t")
        run("systemctl", "reload", "nginx")
    except (OSError, subprocess.SubprocessError) as exc:
        raise SetupError(44, f"nginx: {exc}") from exc


SYSTEM = Path("/etc/systemd/system")
TIMER = "wb-panel-renew.timer"
MARK = b"# wb-svg-panel local TLS\n"
UNITS = {
    TIMER: b"""[Unit]
Description=Daily WB panel certificate check
[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=15min
[Install]
WantedBy=timers.target
""",
    "wb-panel-renew.service": b"""[Unit]
Description=Renew local WB panel certificate
After=network-online.target nginx.service
[Service]
Type=oneshot
TimeoutStartSec=270
UMask=0077
ExecStart=/usr/bin/python3 -I -S /etc/nginx/wb-panel-tls/renew.py auto
"""
}


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def schedule(enable):
    files = {SYSTEM / name: MARK + body for name, body in UNITS.items()}
    files[ROOT / "renew.py"] = MARK + Path(__file__).read_bytes()
    previous = {}
    for path in files:
        if path.is_symlink() or (path.exists() and not path.read_bytes().startswith(MARK)):
            raise ValueError("Чужой файл " + str(path))
        previous[path] = path.read_bytes() if path.exists() else None
    if not enable and not any(previous.values()):
        return
    was_enabled = subprocess.run(["systemctl", "is-enabled", "--quiet", TIMER], timeout=10).returncode == 0
    if was_enabled and previous[SYSTEM / TIMER] is None:
        raise ValueError("Имя таймера занято")
    try:
        if not enable:
            run("systemctl", "disable", "--now", TIMER)
        for path, data in files.items():
            replace(path, data if enable else None)
        run("systemctl", "daemon-reload")
        if enable:
            run("systemctl", "enable", "--now", TIMER)
            run("systemctl", "is-active", "--quiet", TIMER)
    except Exception:
        if enable and not was_enabled:
            subprocess.run(["systemctl", "disable", "--now", TIMER], timeout=30)
        for path, data in previous.items():
            replace(path, data)
        run("systemctl", "daemon-reload")
        if was_enabled:
            run("systemctl", "enable", "--now", TIMER)
        raise


def due(folder):
    result = subprocess.run(["openssl", "x509", "-in", folder / "server.crt",
                             "-noout", "-checkend", str(30 * 86400)], timeout=10)
    if result.returncode not in (0, 1):
        raise ValueError("Не удалось проверить сертификат")
    return result.returncode == 1


def manage(action, addr, port=None):
    old = None
    if os.path.lexists(SITE):
        target = SITE.resolve(strict=True)
        if not SITE.is_symlink() or target.parent.parent != ROOT or target.name != "site":
            raise ValueError("Путь nginx занят чужой конфигурацией.")
        old = target.parent
    if action == "reissue":
        if not old:
            raise ValueError("HTTPS отключён")
        action, addr = "renew", address((old / "address").read_text())
    if action == "setup":
        if old or str(addr) not in addresses():
            raise ValueError("Проверьте сетевой интерфейс и текущее состояние")
        action = "enable"
    if port is None:
        port = port_of(old) if old else 8443
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Недопустимый порт")
    automatic = action == "auto"
    if automatic:
        if not old or not (old / "managed").exists() or not due(old):
            return
        action, addr = "renew", address((old / "address").read_text())
    active = old
    if action == "enable" and old and (old / "address").read_text() != str(addr):
        raise ValueError("Для замены адреса и сертификата используйте --renew-https.")
    if action == "renew" or (action == "enable" and not old) or (action == "disable" and old):
        active = None
        if addr:
            if not old:
                check_port(str(addr.ip), port)
            active = Path(tempfile.mkdtemp(dir=ROOT))
            try:
                configure(active, addr, old, port)
            except Exception:
                shutil.rmtree(active)
                raise
        try:
            switch(active)
            reload_site()
            if active:
                try:
                    probe(active)
                except OSError as exc:
                    raise SetupError(45, f"Проверка TLS {addr.ip}:{port}: {exc}") from exc
            if not automatic:
                schedule(bool(active))
        except Exception:
            switch(old)
            if active:
                shutil.rmtree(active)
            reload_site()
            raise
        if old:
            shutil.rmtree(old)
    elif active:
        probe(active)
        if action == "enable" and (active / "managed").exists():
            schedule(True)
    elif action == "disable":
        schedule(False)
    if active:
        ip = address((active / "address").read_text()).ip
        if not (active / "managed").exists():
            print("Старый профиль. Для перехода один раз выполните sh update.sh --renew-https", (active / "address").read_text())
        else:
            print("Срок центра:", run("openssl", "x509", "-in", active / "panel-ca.crt", "-noout", "-enddate").decode().strip())
        print(f"https://{ip}:{port_of(active)}/panel/\nСкопируйте по SSH только {active}/panel-ca.crt")
        print(run("openssl", "x509", "-in", active / "panel-ca.crt", "-noout",
                  "-fingerprint", "-sha256").decode().strip())
        print(run("openssl", "x509", "-in", active / "server.crt", "-noout", "-enddate").decode().strip())
    else:
        print("Локальный HTTPS отключён.")


if __name__ == "__main__":
    import sys
    port = None
    if len(sys.argv) == 2 and sys.argv[1].startswith("setup-"):
        _, ip, prefix, number = sys.argv[1].split("-")
        port = int(number)
        sys.argv[1:] = ["setup", ip + "/" + prefix]
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enable", "disable", "check", "renew", "auto", "setup", "reissue"])
    parser.add_argument("addr", nargs="?", type=address)
    args = parser.parse_args()
    if bool(args.addr) != (args.action in ("enable", "renew", "setup")) or os.geteuid():
        parser.error("Запустите от root. Для включения и перевыпуска укажите IP/префикс.")
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True, mode=0o700)
    if ROOT.is_symlink() or ROOT.stat().st_uid != 0:
        raise SystemExit("Нужен каталог TLS владельца root.")
    ROOT.chmod(0o700)
    try:
        with (ROOT / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            manage(args.action, args.addr, port)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("Ошибка локального HTTPS:", error, file=sys.stderr)
        raise SystemExit(getattr(error, "code", 1))
