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
