"""Private frame protocol. No MQTT, browser or external data required."""
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _, cfg, _ = env.setup("tests/fixtures/pilot.yaml", freeze_time=True)
from wbpanel import panel_frames, web_live
from wbpanel.panel_contract import revision

client = web.app.test_client()
url = "/pilot.svg?json=1&actions=1&delta=1&frame=1"
topic = "/devices/sw/controls/K1"
web.state.on_message(topic, "0")
first = client.get(url)
packet = first.get_json()
assert packet["kind"] == "snapshot" and packet["head"].startswith("<")
assert set(packet["order"]) == set(packet["changes"]) == {"t0", "t1", "t2"}
assert topic not in first.get_data(as_text=True)
assert "no-store" in first.headers["Cache-Control"]
legacy = client.get(url.replace("&frame=1", ""))
assert legacy.mimetype == "image/svg+xml" and b'data-local=' not in legacy.data
assert b"data-v2json=" in legacy.data and len(legacy.data) > len(first.data)
current = url + "&have=" + first.headers["X-Panel-Head"] + "&base=" + packet["frame"]
quiet = client.get(current).get_json()
assert quiet["kind"] == "keepalive" and not quiet["changes"] and "parts" not in quiet
web.state.on_message(topic, "1")
web_live._RENDERED.clear()
delta = client.get(current)
data = delta.get_json()
assert data["kind"] == "update" and data["base"] == packet["frame"]
assert list(data["changes"]) == ["t0"] and "head" not in data and "parts" not in data
assert data["changes"]["t0"][1] != packet["changes"]["t0"][1]
assert client.get(current + "&cols=3").get_json()["kind"] == "snapshot"
assert client.get(current.replace("pilot.svg", "devices.svg")).get_json()["kind"] == "snapshot"
with patch.object(panel_frames, "_BOOT", "restart"):
    fresh = client.get(current).get_json()
    assert fresh["kind"] == "snapshot" and fresh["session"] != packet["session"]
panel_frames._BASES.clear()
assert client.get(current).get_json()["kind"] == "snapshot"
with patch.object(web_live, "_waiters") as waiters:
    waiters.return_value.acquire.return_value = False
    assert client.get(current + "&since=" + delta.headers["X-Panel-Version"]).status_code == 204
assert client.get("/api/v2/panels/pilot").get_json()["version"] == 2
tile = {"slot":"t0", "type":"chart"}
sample = {"sections":[{"title":"Room", "blocks":[{"rows":2, "tiles":[tile]}]}]}
rev = revision(sample)
tile.update(state={"value":2}, data=[1,2], data_rev="abc")
assert revision(sample) == rev
tile["type"] = "clock"
assert revision(sample) != rev
print("OK frames: SVG+JSON %d, snapshot %d, update %d bytes" %
      (len(legacy.data), len(first.data), len(delta.data)))
