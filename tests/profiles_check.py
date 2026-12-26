"""Profile registration, safe transfer, publish and byte-for-byte rollback."""
from pathlib import Path
import tempfile
from fixtures import env

BASE = b"""schema: 4
rooms: {a: A, b: B}
elements: {lamp: {type: switch, channel: light/K}}
panels:
  home: {room: a, tiles: [{element: lamp}]}
screens: {wall: home}
"""

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'config.yaml'
    path.write_bytes(BASE)
    web, _, cfg, sent = env.setup(str(path), freeze_time=False)
    from wbpanel.editor_service import EditorService, EditorError
    from wbpanel.web_screen import panel_for
    service = EditorService(path)
    model = service.create()
    key = model["draft_id"]
    def op(name, source="", mode="save", **options):
        return service.operation(key, model["draft_version"], dict(op="profile", screen=name,
            panel="home", section=None, source=source, mode=mode,
            fields=dict(type="browser", title="Tablet", **options)))
    for fields in (dict(rooms=["x"]), dict(rooms=["b","b"]), dict(token="bad"), dict(cols=11)):
        try:
            op("test", **fields)
        except EditorError:
            pass
        else:
            raise AssertionError(fields)
    model = op("old", rooms=["b","a"], cols=4, capabilities={"version":1,"fonts":["Inter"]})
    model = op("copy","old","copy")
    model = op("new","old","replace")
    screens = service.get(key).candidate.documents.data["screens"]
    assert screens["old"] == {"type":"revoked"} and "capabilities" not in screens["new"]
    assert screens["copy"]["rooms"] == ["b","a"]
    assert path.read_bytes() == BASE
    client = web.app.test_client()
    service.diff(key)
    rev = service.publish(key, model["draft_version"])
    from wbpanel.config import Config
    web.config = Config(path)
    response = client.get("/api/display/new")
    assert response.status_code == 200, response.data
    assert response.json["primary"] == "b" and response.json["query"] == "cols=4"
    assert panel_for("wall") == "home" and not panel_for("old") and not panel_for("new")
    assert client.get("/api/display/old").status_code == 404
    service.rollback(model["base_revision"], rev["id"])
    assert path.read_bytes() == BASE and not sent
    print("OK profiles")
