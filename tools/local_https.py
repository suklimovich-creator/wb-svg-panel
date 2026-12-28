"""Opt-in LAN nginx listener. No CA signing key is retained on disk."""
import argparse
import fcntl
import ipaddress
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


def run(*args, data=None):
    return subprocess.run(args, input=data, stderr=subprocess.PIPE if args[0] == "openssl" else None, stdout=subprocess.PIPE, check=True, timeout=30).stdout


def issue(folder, ip):
    key, cert, ca = folder / "server.key", folder / "server.crt", folder / "panel-ca.crt"
    # The temporary issuer signs one server certificate, then disappears.
    issuer = run("openssl", "genrsa", "2048")
    run("openssl", "req", "-new", "-x509", "-sha256", "-days", "180", "-key", "/dev/stdin",
        "-subj", "/CN=WB Panel " + ip, "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-out", ca, data=issuer)
    csr = folder / "request"
    run("openssl", "req", "-new", "-nodes", "-newkey", "rsa:2048", "-keyout", key,
        "-out", csr, "-subj", "/CN=" + ip)
    key.chmod(0o600)
    ext = folder / "extensions"
    ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                   "extendedKeyUsage=serverAuth\nsubjectAltName=IP:" + ip + "\n")
    run("openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", "/dev/stdin",
        "-set_serial", "0x" + os.urandom(16).hex(), "-out", cert, "-days", "179",
        "-sha256", "-extfile", ext, data=issuer)
    run("openssl", "verify", "-purpose", "sslserver", "-verify_ip", ip, "-CAfile", ca, cert)
    ext.unlink()
    csr.unlink()


def configure(folder, addr):
    issue(folder, str(addr.ip))
    (folder / "address").write_text(str(addr))
    # Wildcard bind survives boot before DHCP. Only serve the selected IP and LAN.
    (folder / "site").write_text(f"""server {{
    listen 8443 ssl default_server;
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
            with socket.create_connection((ip, 8443), 2) as raw:
                with ctx.wrap_socket(raw, server_hostname=ip):
                    return
        except OSError:
            if attempt == 9:
                raise
            time.sleep(.2)


def switch(folder):
    if folder is None:
        SITE.unlink(missing_ok=True)
    else:
        tmp = ROOT / "pending"
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(folder / "site")
        tmp.replace(SITE)


def reload_site():
    run("nginx", "-t")
    run("systemctl", "reload", "nginx")


def manage(action, addr):
    old = None
    if os.path.lexists(SITE):
        target = SITE.resolve(strict=True)
        if not SITE.is_symlink() or target.parent.parent != ROOT or target.name != "site":
            raise ValueError("Путь nginx занят чужой конфигурацией.")
        old = target.parent
    active = old
    if action == "enable" and old and (old / "address").read_text() != str(addr):
        raise ValueError("Для замены адреса и сертификата используйте --renew-https.")
    if action == "renew" or (action == "enable" and not old) or (action == "disable" and old):
        active = None
        if addr:
            with socket.socket() as sock:
                sock.bind((str(addr.ip), 0))
            active = Path(tempfile.mkdtemp(dir=ROOT))
            try:
                configure(active, addr)
            except Exception:
                shutil.rmtree(active)
                raise
        try:
            switch(active)
            reload_site()
            if active:
                probe(active)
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
    if active:
        ip = address((active / "address").read_text()).ip
        print(f"https://{ip}:8443/panel/\nСкопируйте по SSH только {active}/panel-ca.crt")
        print(run("openssl", "x509", "-in", active / "panel-ca.crt", "-noout",
                  "-fingerprint", "-sha256").decode().strip())
        print(run("openssl", "x509", "-in", active / "server.crt", "-noout", "-enddate").decode().strip())
    else:
        print("Локальный HTTPS отключён.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enable", "disable", "check", "renew"])
    parser.add_argument("addr", nargs="?", type=address)
    args = parser.parse_args()
    if bool(args.addr) != (args.action in ("enable", "renew")) or os.geteuid():
        parser.error("Запустите от root. Для включения и перевыпуска укажите IP/префикс.")
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True, mode=0o700)
    try:
        with (ROOT / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            manage(args.action, args.addr)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit("Ошибка локального HTTPS: " + str(error))
