"""Настройка в песочнице с реальным HTTP MCP и заменой systemd."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

tmp = tempfile.TemporaryDirectory()
root = Path(tmp.name)
config = root / "config.yaml"
access = root / "data/mcp-access.json"
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    content = f"""schema: 3
mcp_port: {port}
panels:
  p:
    interactive: true
    tiles:
      - {{type: switch, id: lamp, channel: test/K}}
"""
    config.write_text(content)
    web, _, cfg, sent = env.setup(str(config), freeze_time=False)
    cfg.path = str(config)
    from tools import manage_mcp as m
    from wbpanel.mcp_admin import listener

    m.ADMIN = root / "admin.env"
    m.DROP = root / "unit.d/92.conf"
    active = dict(WB_PANEL_CONFIG=str(config))
    m.process = lambda: (Path("/proc/self"), active)
    sock.listen()
    m.service = lambda action: sys.exit("unexpected systemctl")
    try:
        with patch.object(m, "owns_port", return_value=False):
            m.manage("enable")
        raise AssertionError("busy port")
    except OSError:
        assert not access.exists()

running = []


def service(action):
    if action == "stop" and running:
        running.pop().__exit__(None, None, None)


def start():
    active.pop("WB_MCP_ADMIN", None)
    if m.DROP.exists():
        active["WB_MCP_ADMIN"] = m.ADMIN.read_text().strip().split("=", 1)[1]
    running.append(listener(cfg))
    running[-1].__enter__()


m.service = service
m.start = start
with patch.object(m.mcp_probe, "probe", side_effect=RuntimeError("test")) as probe:
    try:
        m.manage("enable")
        raise AssertionError("rollback")
    except RuntimeError:
        assert probe.called and not any(p.exists() for p in (access, m.ADMIN, m.DROP))

m.manage("enable")
assert not json.loads(access.read_text())["write"]
assert all(p.stat().st_mode & 0o777 == 0o600 for p in (access, m.ADMIN))
before = access.read_bytes(), m.ADMIN.read_bytes()
with patch.object(m, "apply", side_effect=AssertionError):
    m.manage("check")
    m.manage("enable")
assert before == (access.read_bytes(), m.ADMIN.read_bytes())
m.manage("disable")
assert json.loads(access.read_text()) == dict(key="", write=False)
assert not m.owns_port(Path("/proc/self"), port)
m.manage("enable")
assert before[0] != access.read_bytes() and before[1] == m.ADMIN.read_bytes()
assert not sent and config.read_text() == content
service("stop")
tmp.cleanup()
print("OK manage MCP")
