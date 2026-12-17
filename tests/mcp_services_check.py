"""Реальный HTTP MCP. Камера и календарь без подключения к сети."""
import datetime as dt
import io
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
from unittest.mock import patch
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "config.yaml"
    path.write_text("""schema: 3
mcp_enabled: true
lists: {buy: {}, other: {}}
calendars: {home: {url: 'https://private.example/cal'}}
cameras:
  front: {host: private.example, mcp_snapshot: true}
  hidden: {host: private.example}
panels:
  p:
    interactive: true
    tiles:
      - {type: list, id: buy, list: buy}
      - {type: today, id: day, calendars: none, list: buy}
      - {type: agenda, id: plan, calendars: [home]}
      - {type: forecast, id: weather}
      - {type: clock, id: weatherclock}
      - {type: clock, id: bare, view: clock}
      - {type: chart, id: chart, series: [{channel: weather/temperature}]}
      - {type: camera, id: door, camera: front}
      - {type: camera, id: hidden, camera: hidden}
  passive:
    tiles:
      - {type: list, id: second, list: other}
""")
    web, _, cfg, sent = env.setup(str(path), freeze_time=False)
    from wbpanel.calendars import calendars
    from wbpanel.mcp_transport import listener
    from tools.mcp_probe import rpc
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        cfg.data["mcp_port"] = sock.getsockname()[1]
        os.environ["WB_MCP_PORT"] = str(cfg.data["mcp_port"])
    os.environ["WB_MCP_TOKEN"] = secrets.token_hex(32)
    os.environ["WB_MCP_WRITE"] = "0"

    def call(name, key, **params):
        return rpc("tools/call", dict(name=name, arguments=dict(uid="inline:"+key, **params)))

    frame = io.BytesIO()
    Image.new("RGB", (20, 20)).save(frame, "JPEG")
    now = dt.datetime.now(calendars.tz())
    event = dict(start=now, end=now, title="Встреча", all_day=False)
    web.state.on_message("/devices/weather/controls/temp_series", "2,3,4")
    with listener(cfg), patch("wbpanel.cameras.Camera.snapshot", return_value=(frame.getvalue(), "image/jpeg")) as camera:
        assert call("get_forecast", "p:weatherclock")["structuredContent"]["hourly"]["temperature"] == [2,3,4]
        assert call("get_forecast", "p:bare")["isError"]
        web.state.on_message("/devices/weather/controls/temperature", "21")
        from wbpanel.web_api import mcp_catalog
        chart = next(e for e in mcp_catalog()["elements"] if e["type"] == "chart")
        assert not chart["actions"] and chart["state"]["series_1"]["value"] == 21, chart
        assert call("get_forecast", "p:weather")["structuredContent"]["hourly"]["temperature"] == [2,3,4]
        assert call("add_item", "p:buy", text="Хлеб")["isError"]
        assert call("get_snapshot", "p:hidden")["isError"] and not camera.called
        assert call("get_snapshot", "p:door")["content"][0]["mimeType"] == "image/jpeg"
        with patch.object(calendars, "day", return_value=[event]):
            assert call("get_agenda", "p:day")["isError"]
            assert call("get_agenda", "p:plan")["structuredContent"]["days"][0]["events"][0]["title"] == "Встреча"
    os.environ["WB_MCP_WRITE"] = "1"
    with listener(cfg):
        assert call("add_item", "passive:second", text="Хлеб")["isError"]
        assert call("add_item", "p:buy", text="Хлеб", topic="any")["isError"]
        item = call("add_item", "p:buy", text="Хлеб")["structuredContent"]["id"]
        assert call("complete_item", "p:day", item=item)["structuredContent"]["saved"]
        assert call("get_list", "p:buy")["structuredContent"]["done"][0]["text"] == "Хлеб"
        assert call("reopen_item", "p:buy", item=item)["structuredContent"]["saved"]
        catalog = json.dumps(rpc("tools/call", {"name":"find_elements"}), ensure_ascii=False)
        assert not sent and "Хлеб" not in catalog and "private.example" not in catalog
print("OK MCP services")
