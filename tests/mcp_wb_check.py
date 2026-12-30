"""Проверка на системном Python, без SDK и реального MQTT."""
import gc
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import tracemalloc

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

tmp = tempfile.TemporaryDirectory()
path = Path(tmp.name) / "config.yaml"
path.write_text("""schema: 3
mcp_enabled: true
rooms: {living: Гостиная, a: Зал, b: Зал}
panels:
  p:
    interactive: true
    tiles:
      - {type: light, id: lamp, room: living, title: '<i>test</i>', aliases: [sofa], channel_switch: led/K, channel_brightness: led/B, channel_temp: led/T, temp_unit: percent}
      - {type: scene, id: 'off', channel: scenes/off_all}
      - {type: scenes, id: group, items: [{title: cinema, channel: scenes/cinema}]}
      - {type: roller, id: roller, channel: ro/pos, inverted: true}
      - {type: curtain, id: curtain, channel: cu/pos}
      - {type: ac, id: cool, device: cool}
      - {type: tv, id: tv, device: screen}
      - {type: leak, id: water, channel: water/wet}
      - {type: valve, id: tap, channel: water/tap, invert: true}
      - {type: fancoil, id: fan, channel_switch: fc/power, channel_fan: fc/fan, channel_mode: fc/mode, channel_target: fc/target}
""")
web, _, cfg, sent = env.setup(str(path), freeze_time=False)
from wbpanel.mcp_transport import listener, status
from tools.mcp_probe import probe, rpc

client = web.app.test_client()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    os.environ["WB_MCP_PORT"] = str(port)
    cfg.data["mcp_port"] = port
    os.environ.pop("WB_MCP_TOKEN", None)
    with listener(cfg) as srv:
        assert srv is None and status()["error"]
    os.environ["WB_MCP_TOKEN"] = secrets.token_hex(32)
    sock.listen()
    with listener(cfg) as srv:
        assert srv is None and status()["error"]
        assert client.get("/healthz").status_code == 200


def call(name, tile_id, **args):
    return rpc("tools/call", dict(name=name, arguments=dict(uid="inline:p:" + tile_id, **args)))


os.environ.pop("WB_MCP_WRITE", None)
with listener(cfg) as srv:
    assert srv
    assert "run_scene" not in probe()
    def find(**filters):
        return rpc("tools/call", dict(name="find_elements", arguments=filters))["structuredContent"]
    assert find(room="гостиная", kind="light", query="sofa")["selection"] == "unique"
    assert rpc("tools/call", {"name":"list_groups", "arguments":{}})["structuredContent"] == {"groups":[]}
    assert find(room="Зал")["selection"] == "ambiguous_room"
    assert find(room="living", action="set_power")["selection"] == "none"
    assert find(kind="missing")["selection"] == "none"
    assert rpc("tools/list", origin="https://invalid.example") == 403
    assert call("run_scene", "off")["isError"] and not sent
    assert b"sofa" not in client.get("/integrations/mcp").data
    cfg.data["mcp_diagnostics"] = True
    page = client.get("/integrations/mcp").data
    assert b"sofa" in page and b"<i>test" not in page
    assert b"/devices/" not in page and os.environ["WB_MCP_TOKEN"].encode() not in page
    if os.getenv("MCP_CLIENT_PYTHON"):
        subprocess.run([os.environ["MCP_CLIENT_PYTHON"], "tools/mcp_check.py"], check=True)
    tracemalloc.start()
    for i in range(60):
        rpc("tools/call", {"name": "find_elements"})
        if i == 9:
            gc.collect()
            baseline = tracemalloc.get_traced_memory()[0]
    gc.collect()
    delta = tracemalloc.get_traced_memory()[0] - baseline
    tracemalloc.stop()
    print("Reconnect delta (bytes)", delta)
    assert delta < 1024 * 1024

os.environ["WB_MCP_WRITE"] = "1"
with listener(cfg):
    assert "run_scene" in probe()
    assert find(room="living", action="set_power")["selection"] == "unique"
    for _ in range(2):
        assert not call("set_power", "lamp", on=True, request_id="same-action").get("isError")
    assert len(sent) == 1
    sent.clear()
    assert call("set_power", "lamp", on=False, request_id="same-action")["isError"]
    for name, key, args in [
        ("set_mode", "cool", dict(mode="bad")),
        ("set_target", "cool", dict(temperature=15)),
        ("press_key", "tv", dict(key="../power")),
        ("set_power", "tap", dict(on=True)),
        ("set_power", "water", dict(on=False)),
        ("run_scene", "group", dict(scene="unknown")),
        ("set_power", "lamp", dict(on=1)),
        ("set_color_temperature", "lamp", dict(kelvin=2600)),
        ("set_position", "roller", dict(percent=True)),
        ("move_cover", "curtain", dict(direction="stop"))]:
        assert call(name, key, **args)["isError"]
    assert not sent
    for name, key, args, device, value in [
        ("set_mode", "cool", dict(mode="heat"), "cool/mode", "heat"),
        ("set_target", "cool", dict(temperature=22), "cool/target_temp", "22"),
        ("set_fan", "fan", dict(fan="2"), "fc/fan", "2"),
        ("press_key", "tv", dict(key="mute"), "screen/mute", "1"),
        ("close_valve", "tap", {}, "water/tap", "1"),
        ("run_scene", "off", {}, "scenes/off_all", "1"),
        ("run_scene", "group", dict(scene="cinema"), "scenes/cinema", "1"),
        ("set_color_temperature", "lamp", dict(kelvin=4600), "led/T", "50"),
        ("set_position", "roller", dict(percent=20), "ro/pos", "80"),
        ("move_cover", "curtain", dict(direction="open"), "cu/pos", "100")]:
        result = call(name, key, **args)
        assert not result.get("isError"), (name, result)
        assert sent.pop() == ["/devices/" + device.replace("/", "/controls/") + "/on", value]
    cfg.data["mcp_enabled"] = False
    assert call("run_scene", "off")["isError"] and not sent
assert not status()["running"]
print("OK WB MCP")

os.environ["WB_MCP_ADMIN"] = secrets.token_hex(32)
headers = {"X-WB-Editor": "1", "X-MCP-Admin": os.environ["WB_MCP_ADMIN"]}


def post(**data):
    return client.post("/integrations/mcp", headers=headers, json=data)


cfg.data["mcp_enabled"] = True
with listener(cfg):
    assert client.post("/integrations/mcp", json={}).status_code == 403
    headers["Origin"] = "https://invalid.example"
    assert post(op="status").status_code == 403
    del headers["Origin"]
    read = post(op="save", mode="read")
    assert read.json["issued"] and not status()["write"]
    assert rpc("tools/list") == 401
    assert post(name="find_elements").json["result"]["elements"]
    cmd = dict(name="run_scene", args=dict(uid="inline:p:off"))
    assert post(**cmd, confirm=True).status_code == 400
    key = post(op="save", mode="write").json["issued"]
    assert post(**cmd).status_code == 400 and not sent
    assert post(**cmd, confirm=True).json["result"]["status"] == "sent"
    assert len(sent) == 1
with listener(cfg):
    assert status()["write"] and key.encode() not in client.get("/integrations/mcp").data
    from unittest.mock import patch
    with patch.object(Path, "replace", side_effect=OSError):
        assert post(op="save", mode="off").status_code == 400
    assert status()["write"]
    assert post(op="save", mode="off").status_code == 200
with listener(cfg):
    assert not status()["running"]
print("MCP admin OK")

if sys.platform == "linux":
    subprocess.run([sys.executable, str(Path(__file__).with_name("manage_mcp_check.py"))], check=True)
