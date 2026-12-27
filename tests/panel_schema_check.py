"""Public JSON contract. jsonschema is a CI dependency only."""
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

schema = json.loads(Path("docs/panel-v2.schema.json").read_text(encoding="utf-8"))
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
count = 0
for fixture in ("pilot", "espsaver", "clock"):
    web, _, cfg, _ = env.setup("tests/fixtures/" + fixture + ".yaml")
    client = web.app.test_client()
    for name in cfg.panels:
        for query in ("", "?version=2.1&lang=en&cols=3"):
            response = client.get("/api/v2/panels/" + name + query)
            assert response.status_code == 200, (name, response.status_code)
            data = response.get_json()
            validator.validate(data)
            slots = set()
            for section in data["sections"]:
                for block in section["blocks"]:
                    for tile in block["tiles"]:
                        assert tile["slot"] == "t%d" % tile["index"]
                        assert tile["slot"] not in slots
                        slots.add(tile["slot"])
                        assert tile["x"] + tile["w"] <= data["columns"]
                        assert tile["y"] + tile["h"] <= block["rows"]
                        assert data["interactive"] or not tile["actions"]
            count += 1
print("OK wb.panel 2.1:", count, "responses")

# Exercise the published example through the same endpoints used on WB7.
web, _, cfg, sent = env.setup("docs/examples/home-v4.yaml", freeze_time=False)
from tools.check_panels import run, check_panel
client = web.app.test_client()


def get(path):
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_json()


assert run(["panel-demo"], get) == 0
for name in cfg.panels:
    validator.validate(get("/api/v2/panels/" + name + "?version=2.1"))
layout = get("/api/screen/panel-demo")
assert layout["panel"] == "wall" and layout["version"] == 1
assert [t["title"] for t in layout["pages"][0]["tiles"]] == ["Кухня", "Гостиная"]
assert "/on" not in json.dumps(layout) and not sent
assert client.get("/api/screen/tablet-demo").status_code == 404
data = get("/api/v2/panels/kitchen")
assert check_panel(data, "kitchen") == 2
data["sections"][0]["blocks"][0]["tiles"][0]["actions"] = ["toggle"]
try:
    check_panel(data, "kitchen")
except ValueError:
    pass
else:
    raise AssertionError("Unexpected action on a read-only panel")
