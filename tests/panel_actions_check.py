"""No live broker. Test the actual reference carried by the cached SVG."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _, cfg, sent = env.setup("tests/fixtures/pilot.yaml")
client = web.app.test_client()
route = "/api/v2/panels/pilot/action"


def command(name, role, value, slot):
    svg = client.get("/" + name + ".svg?json=1&actions=1").get_data(as_text=True)
    ref = re.search(r"@v2/" + name + "/" + slot + r"/([a-f0-9]+)/" + role + '"', svg)
    assert ref, (name, role, svg[:90])
    return dict(slot=slot, action=role, revision=ref[1], args={"value": value})


b = command("pilot", "topic", "1", "t0")
assert "@v2/" not in client.get("/pilot.svg?json=1").get_data(as_text=True)
for data, code in [(dict(b, revision="old"), 409), (dict(b, topic="x"), 400),
                   (dict(b, action="stop"), 403), (dict(b, args={"value": "2"}), 400),
                   (dict(b, slot="t2"), 409), (dict(b, slot="t-1"), 400)]:
    result = client.post(route, json=data)
    assert result.status_code == code, (result.data, code)
assert client.post(route + "?preview=1", json=b).status_code == 403
assert client.post(route.replace("pilot", "other"), json=b).status_code == 403
assert not sent
for name, data in [("pilot", b), ("pilot", command("pilot", "bright", "42", "t2")),
                   ("equipment", command("equipment", "ac_target", "23", "t0")),
                   ("equipment", command("equipment", "ac_fan", "3", "t2"))]:
    count = len(sent)
    result = client.post(route.replace("pilot", name), json=data)
    assert result.status_code == 200 and len(sent) == count + 1, (result.data, sent)
print("OK", sent)
