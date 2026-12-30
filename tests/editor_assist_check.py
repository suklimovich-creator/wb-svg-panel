"""Atomic search across includes and origin-based masking before rendering."""
from pathlib import Path
from editor_ui_check import HEADERS, FIXTURE, safe, env

web, _, cfg, sent = env.setup(FIXTURE, freeze_time=False)
from wbpanel.editor_service import EditorService, EditorError
from wbpanel.registry import REGISTRY

root = Path(cfg.path)
client = web.app.test_client()
api = "/api/editor"
for name in ("panels.yaml", "placement.yaml"):
    path = root.parent / name
    path.write_text(path.read_text().replace("element: light", "element: extra_light"))
base = {p: p.read_bytes() for p in root.parent.glob("*.yaml")}


def post(path, code=200, **args):
    response = safe(client.post(api + path, json=args, headers=HEADERS))
    assert response.status_code == code, (response.status_code, response.json.get("error", {}).get("message"))
    return response.json


draft = post("/drafts", 201)
url = "/drafts/" + draft["draft_id"]
book = post(url+"/yaml", file=None, text=None, draft_version=0)["handbook"]
assert all("type:" + k in book for k in REGISTRY)
assert "channel_brightness" in book["type:dimmer"]
assert "kelvin" in book["type:light"]["temp_unit"][1]


def search(q, replacement="", apply=False, version=0, filename=None, code=200):
    return post(url+"/yaml/search", code, file=filename, draft_version=version, query=q,
                replacement=replacement, apply=apply)


for hidden in ("!secret", "${label}", "__WB_LOCKED", "label", "secrets.yaml"):
    assert not search(hidden)["rows"]
search("title", filename="../secrets.yaml", code=404)
assert search("title", filename="placement.yaml")["rows"]
preview = search("extra_light", "lamp")
assert len({r["file"] for r in preview["rows"]}) >= 3
search("extra_light", "lamp", True, filename="library.yaml", code=422)
assert search("extra_light", "lamp") == preview
assert search("extra_light", "lamp", True)["draft_version"] == 1
assert not search("extra_light", version=1)["rows"]
search("title", "test", True, code=409)
post(url+"/undo", draft_version=1)
assert search("extra_light", "lamp", version=2)["rows"] == preview["rows"]
post(url+"/redo", draft_version=2)
assert all(p.read_bytes() == raw for p, raw in base.items())
safe(client.get(api+url+"/diff"))
pub = post(url+"/publish", draft_version=3)
assert "element: lamp" in (root.parent/"placement.yaml").read_text()
post("/rollback", revision=draft["base_revision"], base_revision=pub["id"], confirm=True)
assert all(p.read_bytes() == raw for p, raw in base.items())

# The first line is shared via YAML merge. A nested secret contains private mapping keys.
root.write_text("""schema: 2
defaults: &defaults {title: 'prefix-${code}-suffix'}
elements:
  lamp: {<<: *defaults, type: switch, channel: test/value, subtitle: !secret nested}
panels: {home: {tiles: [{id: first, element: lamp}]}}
""")
(root.parent/"secrets.yaml").write_text("code: PRIVATE-SAMPLE\nnested: {hidden-key: [example]}\n")
service = EditorService(root)
model = service.create()
key = model["draft_id"]
real, shown, _ = service.preview(key, 0)
assert "prefix-PRIVATE-SAMPLE" in real.panels["home"]["tiles"][0]["title"]
assert all(x not in str(shown.data) + str(model) for x in ("prefix-", "hidden-key", "PRIVATE-SAMPLE"))
root.write_text(root.read_text().replace("id: first", "id: 'room-${code}'"))
try:
    EditorService(root).create()
except EditorError as e:
    assert e.body["error"]["code"] == "protected_id"
else:
    raise AssertionError("private ID accepted")
# A single digit must not reject every SVG path or viewBox.
from wbpanel.web_editor import _svg
(root.parent/"secrets.yaml").write_text('code: "1"\nnested: {hidden-key: [example]}\n')
root.write_text(root.read_text().replace("id: 'room-${code}'", "id: first"))
service = EditorService(root)
model = service.create()
_, shown, policy = service.preview(model["draft_id"], 0)
assert "prefix-1" not in str(shown.data)
svg = _svg('<svg xmlns="http://www.w3.org/2000/svg" width="100"><text>prefix-1</text></svg>', policy)
assert b"prefix" not in svg.data and b'width="100"' in svg.data
assert not sent
print("Reference, search, atomic undo, publish, rollback, private origins OK")
