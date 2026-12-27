"""Schema 4. No real MQTT, history or controller required."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from fixtures import env

BASE = """schema: 4
interactive: true
mcp_enabled: true
rooms: {a: A, b: B}
elements:
  air.temp: {type: value, channel: meter/T, unit: °C, title: Temperature}
  mirror: {type: value, ref: air.temp.value}
  heat: {type: thermostat, current_ref: mirror.value, channel_target: heat/set}
  plot: {type: chart, series: [{ref: air.temp.value}]}
  weather: {type: forecast}
  lamp: {type: switch, channel: lamp/K, title: Test}
panels:
  src:
    room: a
    chips: [{element: air.temp, digits: 1}, {element: lamp}]
    tiles: [{element: heat}, {element: plot}]
  dashboard:
    room: b
    sections:
      - key: west
        title: West
        chips: [{ref: air.temp.value}]
        tiles: [{element: mirror, template: standard}, {element: mirror}]
      - key: east
        title: East
        tiles: [{element: lamp, id: preserved, icon: bulb}]
  copy: {sections: [{from: dashboard}], chips: [{system: mqtt}]}
"""


def run(root):
    path = root / 'config.yaml'
    path.write_text(BASE)
    web, _, cfg, sent = env.setup(str(path), freeze_time=False)
    from wbpanel.config import Config
    from wbpanel.registry import writable_of
    from wbpanel.editor_documents import DocumentError
    from wbpanel.editor_service import EditorService, EditorError
    from wbpanel.editor_revisions import RevisionStore
    from wbpanel.state import state
    from wbpanel.web_api import mcp_catalog
    from wbpanel.status import build_status
    from wbpanel.web_screen import screen_layout
    import yaml

    def reject(fn, error=DocumentError):
        try:
            fn()
        except error:
            return
        raise AssertionError("Expected validation failure")

    def labels(conf):
        return {part["key"]: [conf.documents.placement_ids[
            ("panels", "dashboard", "sections", j, "tiles", i)] for i, t in enumerate(part["tiles"])]
            for j, part in enumerate(conf.panels["dashboard"]["sections"])}

    ids = labels(cfg)
    assert ids["east"] == ["preserved"] and ids["west"][1] == ids["west"][0] + "-2"
    assert len({key for kind, key in cfg.origins if kind == "chip"}) == 4
    assert cfg.used_channels() == {"meter/T", "heat/set", "lamp/K"}
    assert cfg.documents.room_bindings["elements", "air.temp"].room == "a"
    assert cfg.documents.room_bindings["elements", "lamp"].issue == "room_conflict"
    assert not writable_of(cfg.get("elements")["mirror"])
    assert writable_of(cfg.get("elements")["heat"]) == {"/devices/heat/controls/set/on"}
    assert cfg.panels['src']['tiles'][1]['series'][0]['channel'] == 'meter/T'
    assert cfg.panels['src']['tiles'][0]['channel_current'] == 'meter/T'
    assert "channel" not in cfg.documents.data["elements"]["mirror"]
    assert cfg.documents.history_refs == {"meter/T"}
    state.connected = True
    assert not build_status(cfg.panels["src"], state)
    state.on_message("/devices/meter/controls/T", "0")
    assert build_status(cfg.panels["src"], state)[0]["value"] == "0.0°C"
    assert "meter/controls/T" in json.dumps(screen_layout("src", cfg))
    client = web.app.test_client()
    for url in ("/src.svg", "/dashboard.svg?frame=1&json=1&actions=1&delta=1",
                "/api/v2/panels/dashboard", "/api/v2/panels/src"):
        assert client.get(url).status_code == 200, url
    items = {e["id"]: e for e in mcp_catalog()["elements"]}
    assert "library:lamp" not in items
    assert items["library:air.temp"]["room"] == "a" and not items["library:air.temp"]["actions"]
    assert items["library:mirror"]["state"]["value"]["value"] == 0
    assert not sent
    cfg = Config(path)
    assert build_status(cfg.panels["copy"], state)[0]["value"] == "MQTT"
    original = path.read_bytes()
    service = EditorService(path)
    model = service.create()
    key = model["draft_id"]
    air = next(e for e in model["library"] if e["id"] == "air.temp")
    weather = next(e for e in model["library"] if e["id"] == "weather")
    assert weather["template_inputs"]["self.hourly_temperature"]["kind"] == "series"
    assert air["template_inputs"]["self.value"]["unit"] == "°C"
    assert air["readings"][0]["ref"] == "air.temp.value"
    assert set(air["consumers"]) == {"plot", "mirror", "heat"}
    assert set(air["affected_panels"]) == {"dashboard", "copy", "src"}
    assert "meter/T" not in repr(air["readings"])
    reject(lambda: service.operation(key, 0, dict(op="remove_element", element="air.temp")), EditorError)
    with patch.object(web, "history") as history:
        history.channels_with_history.return_value = {}
        reject(lambda: RevisionStore(path)._verify(cfg))
        history.channels_with_history.return_value = {"meter/T": 5}
        RevisionStore(path)._verify(cfg)
        move = dict(op="move_instances", panel="dashboard", section=0, ids=[ids["west"][1]],
                    destination=dict(panel="dashboard", section=1, before="preserved"))
        moved = service.operation(key, 0, move)
        service.diff(key)
        rev = service.publish(key, moved["draft_version"])
        assert labels(Config(path))["east"] == ["tile.dashboard.key-east.mirror", "preserved"]
        assert "id" not in Config(path).documents.data["panels"]["dashboard"]["sections"][1]["tiles"][0]
        history.channels_with_history.return_value = {}
        service.rollback(model["base_revision"], rev["id"])
    assert path.read_bytes() == original
    add = service.create()
    reject(lambda: service.operation(add["draft_id"], 0, dict(op="add_instance",
           panel="dashboard", section=0, element="mirror")), EditorError)
    service.operation(add["draft_id"], 0, dict(op="add_instance",
                      panel="dashboard", section=1, element="mirror"))
    candidate = service.get(add["draft_id"]).candidate
    assert labels(candidate)["west"] == ids["west"]
    assert candidate.documents.data["panels"]["dashboard"]["sections"][1]["tiles"][-1] == {"element":"mirror"}
    reject(lambda: service.operation(add["draft_id"], 1, move), EditorError)
    data = yaml.safe_load(BASE)
    sections = data["panels"]["dashboard"]["sections"]
    sections.reverse()
    sections[0]["title"] = "New name"
    path.write_text(yaml.safe_dump(data))
    assert labels(Config(path)) == ids
    path.write_text(BASE.replace("meter/T", "new/Temp"))
    cfg.reload(True)
    assert "meter/T" not in cfg.used_channels()
    assert cfg.panels["src"]["tiles"][0]["channel_current"] == "new/Temp"
    (root / "secrets.yaml").write_text("private: meter/T\n")
    for before, bad in [
        ("air.temp.value", "ghost.value"), ("air.temp.value", "air.temp.channel"),
        ("air.temp.value", "air.temp.command_topic"), ("air.temp.value", "mirror.value"),
        ("air.temp.value", "heat.current"), ("air.temp.value", "lamp.power"),
        ("channel: meter/T", "channel: !secret private"), ("unit: °C", "unit: '%'"),
        ("ref: air.temp.value", "ref: air.temp.value, channel: meter/T"),
        ("ref: air.temp.value", "ref: air.temp.value, unit: 'V'"),
        ("current_ref: mirror.value", "current_ref: mirror.value, channel_current: dev/T"),
        ("key: west", "key: east"), ("digits: 1", "digits: -1"),
        ("element: lamp}]", "element: lamp, ref: air.temp.value}]"),
        ("meter/T", "raw/foreign/topic")]:
        path.write_text(BASE.replace(before, bad))
        reject(lambda: Config(path))
    assert not sent


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
    print("OK schema 4 projections, chips, history, placement IDs, publish and rollback")
