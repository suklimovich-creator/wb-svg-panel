"""Standalone synthetic data and privacy checks. Pass a port to run browser tests."""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _, cfg, sent = env.setup("tests/fixtures/data_tiles.yaml", history=True)
from wbpanel.json_tiles import payload

values = {
    "temperature": "21.5", "description": "Переменная облачность",
    "humidity": "53", "pressure": "748", "windspeed": "12",
    "forecast_ok": "1", "code_series": "2,2,3",
    "temp_series": "21.5,21.0,20.0", "precip_prob_series": "0,0,10",
    "precip_series": "0,0,0", "cloud_series": "40,50,60",
    "forecast_start": "2026-10-17T12:00:00+03:00",
}
for control, value in values.items():
    web.state.on_message("/devices/weather/controls/" + control, value)
web.state.on_message("/devices/air/controls/CO2", "881")
web.state.on_message("/devices/air/controls/VOC", "100")


def models():
    response = web.app.test_client().get("/data.svg?json=1")
    root = ET.fromstring(response.data)
    nodes = root.findall(".//*[@data-v2json]")
    return [json.loads(n.get("data-v2json")) for n in nodes]


a = models()
assert len(a) == 5
assert a[0]["model"]["hide_chart_icon"]
assert not a[1]["model"].get("hide_chart_icon")
assert a[0]["model"]["series"][0]["prefix"] == "CO₂"
assert a[0]["model"]["series"][0]["geom"]
assert a[3]["model"]["geom"]
web.state.on_message("/devices/air/controls/CO2", "960")
from wbpanel.web_live import _RENDERED
_RENDERED.clear()  # Fixture clock is frozen within one cache bucket.
b = models()
assert b[0]["model"]["series"][0]["value"] != a[0]["model"]["series"][0]["value"]
assert b[0]["data_rev"] == a[0]["data_rev"]
assert a[2]["data_rev"] == b[2]["data_rev"]
for kind in ["camera", "scenes"]:
    raw = payload(dict(kind=kind, i=0, w=160, h=160, src="rtsp://secret@camera",
                       skeys=[dict(topic="/devices/secret", value="secret", title="Кино")])
                  if kind == "scenes" else dict(kind=kind, i=0, w=160, h=160, src="rtsp://secret@camera"),
                  dict(theme="light"))
    assert "secret" not in raw
assert not sent
print("OK data tiles")
if len(sys.argv) > 1:
    web.app.run(host="127.0.0.1", port=int(sys.argv[1]))
