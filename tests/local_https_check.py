"""Real certificate + TLS handshake and isolated nginx lifecycle."""
import contextlib
import io
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import local_https as tls

with socket.socket() as listener:
    listener.bind(("127.0.0.1",0))
    listener.listen()
    port = listener.getsockname()[1]
    for host, code in (("127.0.0.1",41),("127.0.0.2",42)):
        try:
            tls.check_port(host,port)
            raise AssertionError("listener missed")
        except tls.SetupError as exc:
            assert exc.code == code
tls.check_port("127.0.0.1",port)

for invalid in ("172.24.99.10", "172.24.99.10/0", "127.0.0.1/8", "8.8.8.8/24", "10.1.1.1/24;"):
    try:
        tls.address(invalid)
        raise AssertionError(invalid)
    except ValueError:
        pass

# Simulate separate filesystem boundaries even on single-volume runners.
with tempfile.TemporaryDirectory() as d:
    tls.ROOT = Path(d)
    enabled = tls.ROOT / "sites-enabled"
    enabled.mkdir()
    tls.SITE = enabled / "wb-panel-tls"
    rename = Path.replace
    def same_mount(src, dst):
        assert enabled in src.parents and dst == tls.SITE
        assert src.parent.name.startswith(".wb-panel-")
        return rename(src, dst)
    with patch.object(Path, "replace", same_mount):
        for name in ("first", "renewed", "first"):
            tls.switch(tls.ROOT / name)
            assert Path(os.readlink(tls.SITE)) == tls.ROOT / name / "site"
            assert list(enabled.iterdir()) == [tls.SITE]
    with patch.object(Path, "replace", side_effect=OSError("cannot rename")):
        try:
            tls.switch(tls.ROOT / "failed")
            raise AssertionError()
        except OSError:
            pass
    assert Path(os.readlink(tls.SITE)) == tls.ROOT / "first" / "site"
    assert list(enabled.iterdir()) == [tls.SITE]

addr = tls.address("172.24.99.10/24")
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), patch.object(tls, "schedule") as schedule:
    tls.ROOT = Path(d)
    tls.SITE = Path(d) / "enabled"
    with patch.object(tls, "reload_site") as reload, patch.object(tls, "probe"), patch("socket.socket.bind"):
        tls.manage("enable", addr)
        folder = tls.SITE.resolve().parent
        assert (folder / "server.key").stat().st_mode & 0o777 == 0o600
        for name in ("panel-ca.crt", "server.crt"):
            decoded = tls.run("openssl", "x509", "-in", folder / name, "-noout", "-text")
            if name == "server.crt":
                assert b"Public Key Algorithm: rsaEncryption" in decoded and b"2048 bit" in decoded
            else:
                assert b"Public Key Algorithm: id-ecPublicKey" in decoded
            assert decoded.count(b"X509v3 Basic Constraints:") == 1
        try:
            tls.run("openssl", "verify", "-verify_ip", "172.24.99.11",
                    "-CAfile", folder / "panel-ca.crt", folder / "server.crt")
            raise AssertionError("incorrect address accepted")
        except ValueError as exc:
            assert "openssl verify" in str(exc) and "mismatch" in str(exc).lower()
        conf = tls.SITE.read_text()
        assert "allow 172.24.99.0/24;" in conf and "deny all;" in conf
        assert "X-WB-Panel-Proto https" in conf and "127.0.0.1:8088/" in conf
        tls.manage("enable", addr)
        assert reload.call_count == 1
        reload.side_effect = [OSError("reload failed"), None]
        try:
            tls.manage("renew", addr)
            raise AssertionError()
        except OSError:
            pass
        assert tls.SITE.resolve().parent == folder and reload.call_count == 3
        reload.side_effect = None
        ca = (folder / "panel-ca.crt").read_bytes()
        cert = (folder / "server.crt").read_bytes()
        assert (folder / "issuer.key").stat().st_mode & 0o777 == 0o600
        tls.manage("auto", None)
        assert tls.SITE.resolve().parent == folder
        with patch.object(tls, "due", return_value=True):
            tls.manage("auto", None)
        folder = tls.SITE.resolve().parent
        assert ca == (folder / "panel-ca.crt").read_bytes()
        assert cert != (folder / "server.crt").read_bytes()
        assert not tls.due(folder)
        # Simulate the legacy (temporary signing key) installation.
        (folder / "managed").unlink()
        (folder / "issuer.key").unlink()
        tls.manage("enable", addr)
        assert tls.SITE.resolve().parent == folder
        tls.manage("renew", addr)
        folder = tls.SITE.resolve().parent
        assert ca != (folder / "panel-ca.crt").read_bytes()
        assert (folder / "managed").exists()
        schedule.assert_called_with(True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(folder / "server.crt", folder / "server.key")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(4)

        def serve():
            with listener.accept()[0] as raw, ctx.wrap_socket(raw, server_side=True):
                pass

        thread = threading.Thread(target=serve)
        thread.start()
        connect = socket.create_connection
        def redirect(endpoint, timeout):
            assert endpoint == ("172.24.99.10", 8443)
            return connect(listener.getsockname(), timeout)
        with patch("socket.create_connection", redirect):
            tls.manage("check", None)
        thread.join()
    with patch.object(tls, "reload_site"):
        tls.manage("disable", None)
        assert not tls.SITE.is_symlink() and not folder.exists()
print("LAN TLS certificate, handshake, idempotency, rollback and removal OK")

# Installer operates on a temporary unit directory. Never touch the host systemd.
with tempfile.TemporaryDirectory() as d:
    tls.SYSTEM = tls.ROOT = Path(d)
    with patch.object(tls.subprocess, "run") as system:
        system.return_value.returncode = 1
        tls.schedule(True)
        assert (tls.ROOT / "renew.py").read_bytes().endswith(Path(tls.__file__).read_bytes())
        assert (tls.SYSTEM / tls.TIMER).is_file()
        tls.schedule(False)
        assert not list(tls.ROOT.iterdir())

        def fail_activation(cmd, **kwargs):
            if "enable" in cmd:
                raise OSError("failed activation")
            return tls.subprocess.CompletedProcess(cmd, 1)
        system.side_effect = fail_activation
        try:
            tls.schedule(True)
            raise AssertionError("failed activation ignored")
        except OSError:
            pass
        assert not list(tls.ROOT.iterdir())
