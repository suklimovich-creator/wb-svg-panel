"""Schema 4 editor operations across a draft, publish and rollback."""
from pathlib import Path
import tempfile
from fixtures import env

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'config.yaml'
    original = (Path(__file__).parent / 'fixtures/editor/profiles.yaml').read_bytes()
    path.write_bytes(original)
    web, _, cfg, sent = env.setup(str(path), freeze_time=False)
    from wbpanel.editor_service import EditorService, EditorError
    service = EditorService(path)
    model = service.create()
    key = model["draft_id"]

    def change(kind, **fields):
        global model
        if kind != "update_element":
            fields.update(panel="home", section=None)
        model = service.operation(key, model["draft_version"], dict(op=kind, **fields))

    change("room_edit", room="kitchen", fields=dict(title="Kitchen", lights=["lamp"],
           groups={"вечер": {"include": ["lamp"], "aliases": ["уют"]}}))
    change("room_panel", room="kitchen")
    assert model["panels"][0]["room"] == "kitchen"
    try:
        change("room_edit", room="kitchen", fields={})
    except EditorError:
        pass
    else:
        raise AssertionError("deleted referenced room")
    lamp = model["panels"][0]["sections"][0]["tiles"][0]["id"]
    change("update_instance", id=lamp, fields=dict(icon="bulb", template="standard"))
    doc = service.get(key).candidate.documents
    assert doc.data["panels"]["home"]["tiles"][0]["template"] == "standard"
    assert "icon" not in doc.data["elements"]["lamp"]
    change("update_instance", id=lamp, fields=dict(icon="", template=""))
    change("update_element", element="mirror", fields=dict(ref=None, channel="meter/T"))
    change("update_element", element="mirror", fields=dict(channel=None, ref="air.value", template="standard"))
    service.diff(key)
    rev = service.publish(key, model["draft_version"])
    from wbpanel.config import Config
    data = Config(path).documents.data
    assert data["rooms"]["kitchen"]["groups"]["вечер"]["aliases"] == ["уют"]
    assert data["elements"]["mirror"]["ref"] == "air.value"
    assert data["panels"]["home"]["tiles"][0] == {"element":"lamp"}
    service.rollback(model["base_revision"], rev["id"])
    assert path.read_bytes() == original and not sent
    print("OK editor rooms, ref, local view, rollback")
