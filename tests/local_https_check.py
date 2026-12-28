"""Real certificate + TLS handshake and isolated nginx lifecycle."""
import contextlib
import io
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import local_https as tls

for invalid in ("172.24.99.10", "172.24.99.10/0", "127.0.0.1/8", "8.8.8.8/24", "10.1.1.1/24;"):
    try:
        tls.address(invalid)
        raise AssertionError(invalid)
    except ValueError:
        pass

addr = tls.address("172.24.99.10/24")
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
    tls.ROOT = Path(d)
    tls.SITE = Path(d) / "enabled"
    with patch.object(tls, "reload_site") as reload, patch.object(tls, "probe"), patch("socket.socket.bind"):
        tls.manage("enable", addr)
        folder = tls.SITE.resolve().parent
        assert (folder / "server.key").stat().st_mode & 0o777 == 0o600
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
