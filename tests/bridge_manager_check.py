"""Install/upgrade/restore real folders with an isolated fake systemd."""
from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wbpanel import bridge_manager as b
from wbpanel import service_ops as ops


def refused(func, code=51):
    try:
        func()
        raise AssertionError("operation was accepted")
    except b.Failure as exc:
        assert exc.code == code, exc


def fixture(root, key):
    b.DATA = root
    b.CATALOG = root / "packages"
    b.SYSTEM = root / "system"
    b.SYSTEM.mkdir()
    live, package, backup, unit = b.paths(key)
    script = b.SCRIPTS[key]
    source = root / "release"
    source.mkdir()
    state = set()

    def ctl(action, *args, **kw):
        if action == "show":
            if "LoadState" in args:
                return SimpleNamespace(stdout="not-found")
            return SimpleNamespace(stdout=str(live / script))
        if action == "is-active":
            return SimpleNamespace(returncode=int("start" not in state))
        if action in ("start", "enable"):
            state.add(action)
        elif action == "stop":
            state.discard("start")
        elif action == "disable":
            state.discard("enable")
        return SimpleNamespace(returncode=0)
    b.ctl = ctl
    b.healthy = lambda name: (live/script).read_text() != "broken"
    def apply(action):
        b.deploy(key, action, b.inspect(key)["revision"])

    (source/script).write_text("broken")
    (source/"config.json").write_text('{"name":"original"}')
    b.stage(key, "1", source, [])
    refused(lambda:apply("install"),52)
    assert not live.exists() and not unit.exists() and not state
    (source/script).write_text("first")
    b.stage(key, "1", source, [])
    apply("install")
    assert set(state)=={"start","enable"} and str(live/script) in unit.read_text()
    assert "\n[Service]\n" in unit.read_text()
    saved = b.inspect(key)["revision"]
    (source/"config.json").write_text('{"name":"wrong"}')
    (source/script).write_text("second")
    b.stage(key, "2", source, [])
    refused(lambda:b.deploy(key, "update", saved))
    (package/script).write_text("tamper")
    refused(lambda:apply("update"))
    assert (live/script).read_text()=="first"
    b.stage(key, "2", source, [])
    apply("update")
    assert (live/script).read_text()=="second" and (backup/script).read_text()=="first"
    assert b.read_json(live/"config.json")=={"name":"original"}
    (source/script).write_text("broken")
    b.stage(key, "3", source, [])
    refused(lambda:apply("update"),52)
    assert (live/script).read_text()=="second" and (backup/script).read_text()=="first"
    assert "start" in state
    (live/"config.json").write_text('{"name":"changed"}')
    state.remove("start")
    apply("rollback")
    assert (live/script).read_text()=="first" and b.read_json(live/"config.json")=={"name":"original"}
    assert "start" not in state
    assert b.read_json(backup/"config.json")=={"name":"changed"}
    config = live / "config.json"
    secret = (root.name + key)[::-1]
    original = {"mqtt": {"host": "mqtt.local", "password": secret},
                "devices": [{"name": "TV", "port": 8001, "extra": [1, 2]}]}
    config.write_text(json.dumps(original))
    old = config.read_bytes()
    revision = b.digest(old)
    public = [f[0] for f in b.fields(original)]
    assert secret not in str(public) and public[1]["kind"] == "secret"
    changes = [dict(index=1, value=secret+"x"), dict(index=3, value=8002)]
    diff = b.plan_config(key, revision, changes)[3]
    assert secret not in str(diff) and config.read_bytes() == old
    refused(lambda:b.plan_config(key, revision, [dict(index=3, value=65536)]))
    refused(lambda:b.plan_config(key, revision, changes * 2))
    state.add("start")
    with patch.object(b, "connection", side_effect=["tcp"] + ["none"] * 10), patch.object(b.time,"sleep"):
        refused(lambda:b.apply_config(key, revision, changes), 52)
    assert "start" in state and config.read_bytes() == old
    with patch.object(b, "connection", return_value="tcp"):
        b.apply_config(key, revision, changes)
    assert (live/".wb-panel-config.previous").read_bytes() == old
    original["mqtt"]["password"] += "x"
    original["devices"][0]["port"] = 8002
    assert b.read_json(config) == original
    refused(lambda:b.apply_config(key, revision, changes))
    state.remove("start")
    b.apply_config(key, b.digest(config.read_bytes()), [dict(index=3,value=8003)])
    assert "start" not in state and b.read_json(config)["mqtt"] == original["mqtt"]
    with patch.object(b.platform, "machine", return_value="other"):
        assert "update" not in b.inspect(key)["actions"]
    (source/"x").symlink_to("/etc")
    refused(lambda:b.stage(key, "4", source, []))


for key in b.SCRIPTS:
    with tempfile.TemporaryDirectory() as d:
        fixture(Path(d), key)
print("All bridges: install, update, integrity, stale plan, start failure, rollback and config OK")
