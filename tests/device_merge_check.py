"""Two-file migration, interrupted write, stale requests and exact rollback."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fixtures import env

web, _, cfg, sent = env.setup()
from wbpanel import editor_revisions
from wbpanel.config import Config
from wbpanel.editor_model import address

headers = {"X-WB-Editor": "1"}
client = web.app.test_client()
url = "/api/diagnostics/duplicates"


def post(body=None, code=200, target=url):
    reply = client.post(target, headers=headers, json=body)
    assert reply.status_code == code, reply.data
    return reply.json


def scenario(folder, schema, interactive=True):
    path = folder / "config.yaml"
    lib = folder / "elements.yaml"
    path.write_text(f"""schema: {schema}
interactive: {str(interactive).lower()}
elements: !include elements.yaml
screens: {{panel-demo: main}}
panels:
  kitchen: {{tiles: [{{element: x}}, {{element: c}}]}}
  main: {{tiles: [{{element: y, h: 2}}, {{element: d}}]}}
""")
    lib.write_text("""x: {type: switch, channel: sw/K1, title: A}
y: {type: switch, channel: sw/K1, title: B, w: 2}
c: {type: switch, channel: sw/K2, title: C}
d: {type: switch, channel: sw/K2, title: D}
""")
    original = [path.read_bytes(), lib.read_bytes()]
    runtime = Config(str(path))
    with patch.object(web, "config", runtime):
        previous = runtime.panels
        def screen():
            response = client.get("/api/screen/panel-demo")
            assert response.status_code == 200 and response.json["version"] == 1
            return response.json
        before = screen()
        assert len(before["pages"][0]["tiles"]) == 2
        stable = address(runtime.documents, "main", None, 0, {"element":"y"})
        plan = post()["plan"]
        def pick(key):
            i = next(i for i,g in enumerate(plan["groups"]) if key in g["ids"])
            return dict(index=i, primary=key, room="kitchen")
        body = dict(revision=plan["revision"], rooms={"kitchen":"Кухня"},
                    groups=[pick("x")], apply=True, replace_ids=True)
        post(dict(body, replace_ids=False), 422)
        replace = editor_revisions._replace
        changed = []
        def interrupt(file, data, *args):
            if file in (path,lib):
                changed.append(file)
                if len(changed)==2:
                    raise OSError("test interrupted write")
            return replace(file, data, *args)
        with patch.object(editor_revisions, "_replace", interrupt):
            post(body, 500)
        assert len(changed)>=3 and [path.read_bytes(), lib.read_bytes()] == original
        if schema == 3:
            with patch.object(runtime, "reload", side_effect=[ValueError(), None]):
                post(body, 500)
            assert [path.read_bytes(), lib.read_bytes()] == original
        # Warm the report after simulated I/O failures. Apply must reuse it.
        post()
        calls = []
        verify = editor_revisions.RevisionStore._verify
        def count(store, candidate, **kwargs):
            calls.append(candidate)
            return verify(store, candidate, **kwargs)
        with patch("subprocess.run", side_effect=AssertionError("unnecessary scan")), \
                patch.object(editor_revisions.RevisionStore, "_verify", count):
            applied = post(body)
        assert len(calls) == 1 and applied["cached"]
        assert {"scan","load","transform","validate","compare","save","reload","total"} <= applied["timings_ms"].keys()
        revision = applied["revision"]
        assert revision["action"] == "device_merge"
        after = screen()
        if interactive:
            assert after == before
            assert after["pages"][0]["tiles"][0]["cmd"] == "/devices/sw/controls/K1/on"
        else:
            assert schema == 3 and "cmd" in before["pages"][0]["tiles"][0]
            assert "/on" not in str(after)
            for original_tile, passive in zip(before["pages"][0]["tiles"], after["pages"][0]["tiles"]):
                assert passive["type"] == "info" and "pad" not in passive
                assert all(passive[k] == original_tile[k] for k in ("w", "h", "title"))
        post(body,409)
        doc = runtime.documents
        assert doc.data["schema"]==4 and set(doc.data["elements"])=={"x","c","d"}
        assert doc.data["elements"]["x"]["room"]=="kitchen"
        tile = doc.data["panels"]["main"]["tiles"][0]
        assert "id" not in tile and tile["element"] == "x"
        assert address(doc, "main", None, 0, tile) == "tile.main.main.x" != stable
        assert runtime.panels["main"]["tiles"][0]["title"]=="B"
        assert runtime.panels["main"]["tiles"][0]["w"]==2
        assert runtime.panels["main"]["tiles"][0]["h"]==2
        post(dict(revision=revision["parent"], base_revision=revision["id"], confirm=True),
             target="/api/editor/rollback")
        assert screen() == before
        assert runtime.panels==previous and [path.read_bytes(), lib.read_bytes()] == original
        if schema == 3:
            pair = dict(body, groups=[pick("x"),pick("c")])
            post(dict(pair, groups=[pick("x"),dict(pick("c"),room="bad id")]),422)
            assert [path.read_bytes(),lib.read_bytes()] == original
            rev = post(pair)["revision"]
            assert set(runtime.documents.data["elements"]) == {"x","c"}
            assert "y → x" in rev["source"] and "d → c" in rev["source"]
            assert client.get("/api/editor/revisions").json["revisions"][0]==rev
            post(dict(revision=rev["parent"],base_revision=rev["id"],confirm=True),
                 target="/api/editor/rollback")
            assert [path.read_bytes(),lib.read_bytes()] == original


for version in (2,3,4):
    with TemporaryDirectory() as tmp:
        scenario(Path(tmp),version)
with TemporaryDirectory() as tmp:
    scenario(Path(tmp), 3, interactive=False)
assert not sent
print("OK device migration")

with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'config.yaml'
    path.write_text("""schema: 4
rooms: {a: {title: A, lights: [x,y], groups: {вечер: {include: [x,y]}, свет: {exclude: [y]}}}}
voice: {mode: preview, panels: [home], switches: ['library:y']}
elements:
  x: {type: switch, channel: sw/K1}
  y: {type: switch, channel: sw/K1}
panels:
  home:
    chips: [{element: y}, {ref: y.power}]
    tiles: [{element: x}]
    sections: [{key: second, tiles: [{element: y}]}]
""")
    runtime = Config(str(path))
    with patch.object(web, "config", runtime):
        plan = post()["plan"]
        ids = runtime.documents.placement_ids
        post(dict(revision=plan["revision"], apply=True, replace_ids=True,
                  groups=[dict(index=0, primary="x", room="a", title="Лампа")]))
        assert ids.keys() == runtime.documents.placement_ids.keys()
        assert "tile.home.key-second.x" in runtime.documents.placement_ids.values()
        assert "id:" not in path.read_text()
        data = runtime.documents.data
        assert data["rooms"]["a"]["lights"] == ["x"]
        assert data["rooms"]["a"]["groups"] == {"вечер": {"include": ["x"]}, "свет": {"exclude": ["x"]}}
        assert data["voice"]["switches"] == ["library:x"]
        assert data["panels"]["home"]["chips"][1]["ref"] == "x.power"
        assert data["panels"]["home"]["chips"][0]["element"] == "x"
        assert data["elements"]["x"]["title"] == "Лампа"
assert not sent

with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'config.yaml'
    path.write_text("""schema: 3
elements:
  a: {type: switch, channel: sw/K1}
  b: {type: switch, channel: sw/K1}
panels:
  home: {tiles: [{element: a}]}
  other: {tiles: [{element: b}]}
""")
    runtime = Config(str(path))
    with patch.object(web, "config", runtime):
        post(dict(revision=post()["plan"]["revision"], apply=True, replace_ids=True,
                  rooms={"s":"Second","r":"Room"}, groups=[dict(index=0,primary="a",room="r")]))
        assert set(runtime.documents.data["rooms"]) == {"r","s"}
        original = path.read_bytes()
        body = dict(revision=post()["plan"]["revision"], apply=True, groups=[],
                    rooms_only=True, confirm_rooms=True)
        post(dict(body, room_edits={"r":None}),422)
        assert path.read_bytes()==original
        edit = dict(body,rooms={"t":"Third"},room_edits={"s":None,"r":"First"})
        rev = post(edit)["revision"]
        assert runtime.documents.data["rooms"]=={"t":"Third","r":"First"}
        post(edit,409)
        post(dict(revision=rev["parent"],base_revision=rev["id"],confirm=True),
             target="/api/editor/rollback")
        assert path.read_bytes()==original
assert not sent
print("Room persistence OK")

with TemporaryDirectory() as tmp:
    path = Path(tmp) / 'config.yaml'
    path.write_text("""schema: 4
elements:
  a: {type: switch, channel: sw/K1}
  b: {type: switch, channel: sw/K1}
panels:
  home: {tiles: [{element: a}, {element: b}]}
""")
    original = path.read_bytes()
    with patch.object(web, "config", Config(str(path))):
        plan = post()["plan"]
        assert "same_section" in plan["groups"][0]["reasons"]
        post(dict(revision=plan["revision"], apply=True, replace_ids=True,
                  rooms={"r":"Room"}, groups=[dict(index=0,primary="a",room="r")]), 422)
        assert path.read_bytes() == original

with TemporaryDirectory() as tmp:
    from wbpanel.editor_service import EditorService
    path = Path(tmp) / "config.yaml"
    panels = Path(tmp) / "panels.yaml"
    path.write_text("schema: 4\nrooms: {a: A}\nelements: {lamp: {type: switch, channel: sw/K1}}\npanels: !include panels.yaml\n")
    old = "ref-" + "a"*64
    panels.write_text(f"""home:
  room: a
  tiles:
    - {{element: lamp, id: {old}, w: 2}}
    - {{element: lamp, id: {old}-2, title: Extra}}
  chips: [{{ref: lamp.power, id: {old}-3}}]
wall: {{tiles: [{{id: custom, element: lamp}}]}}
""")
    original = panels.read_bytes()
    service = EditorService(path)
    model = service.create()
    key = model["draft_id"]
    assert model["legacy_placements"] == 3
    result = service.operation(key, 0, dict(op="simplify_instances", panel="home", section=None))
    assert not result["legacy_placements"] and panels.read_bytes() == original
    service.diff(key)
    revision = service.publish(key, result["draft_version"])
    assert old not in panels.read_text() and "!include" in path.read_text()
    doc = Config(path).documents
    assert doc.placement_ids[("panels","home","tiles",0)] == "tile.home.main.lamp"
    assert doc.placement_ids[("panels","home","chips",0)].startswith("chip.home.main.")
    assert doc.data["panels"]["home"]["chips"] == [{"ref":"lamp.power"}]
    assert doc.data["panels"]["home"]["tiles"] == [{"element":"lamp","w":2},{"element":"lamp","title":"Extra"}]
    assert doc.data["panels"]["wall"]["tiles"][0]["id"] == "custom"
    service.rollback(model["base_revision"],revision["id"])
    assert panels.read_bytes()==original and not sent
print("Placement cleanup, collision protection and rollback OK")

# Compare source syntax, even if different keys currently resolve to one topic.
with TemporaryDirectory() as tmp:
    path = Path(tmp) / "config.yaml"
    secrets = path.with_name("secrets.yaml")
    secrets.write_text("hidden_topic: hiddenDevice/K1\nother_topic: hiddenDevice/K1\n")
    for first, second, allowed in [
        ("!secret hidden_topic", "!secret hidden_topic", True),
        ("${hidden_topic}", "${hidden_topic}", True),
        ("!secret hidden_topic", "!secret other_topic", False),
        ("${hidden_topic}", "hiddenDevice/K1", False),
    ]:
        path.write_text(f"""schema: 4
rooms: {{a: Room}}
elements:
  x: {{type: switch, title: First, channel: {first if first.startswith('!') else repr(first)}}}
  y: {{type: switch, title: Second, channel: {second if second.startswith('!') else repr(second)}}}
panels:
  home: {{tiles: [{{element: x}}]}}
  wall: {{tiles: [{{element: y}}]}}
""")
        original = path.read_bytes(), secrets.read_bytes()
        with patch.object(web, "config", Config(str(path))):
            response = client.post(url, headers={**headers, "X-Merge-Details":"1"})
            assert response.status_code == 200 and b"hiddenDevice" not in response.data
            assert b"hidden_topic" not in response.data and b"other_topic" not in response.data
            plan = response.json["plan"]
            public = post()
            assert public["cached"] and "details" not in public["plan"]["groups"][0]
            group = plan["groups"][0]
            assert group["details"]["x"]["comparison"]["title"] == "First"
            body = dict(revision=plan["revision"], apply=True, replace_ids=True,
                        groups=[dict(index=0, primary="y", room="a")])
            if allowed:
                assert not group["reasons"], group["reasons"]
                rev = post(body)["revision"]
                assert "hidden_topic" in path.read_text() and "hiddenDevice" not in path.read_text()
                assert ("!secret" if first.startswith("!") else "${hidden_topic}") in path.read_text()
                post(dict(revision=rev["parent"],base_revision=rev["id"],confirm=True),
                     target="/api/editor/rollback")
            else:
                assert "protected" in group["reasons"]
                assert "channel" in str(group["details"]["x"]["issues"])
                post(body,422)
            assert original == (path.read_bytes(), secrets.read_bytes()) and not sent
print("Matched references, redaction, refusal and rollback OK")

# Same length and identical mtime must not cause reuse after an external edit.
with TemporaryDirectory() as tmp:
    import os
    path = Path(tmp) / "config.yaml"
    lib = path.with_name("elements.yaml")
    secret_path = path.with_name("secrets.yaml")
    path.write_text("schema: 4\nelements: !include elements.yaml\npanels: {home: {tiles: [{element: a}]}, wall: {tiles: [{element: b}]}}\n")
    lib.write_text("a: {type: switch, channel: !secret topic, title: A}\nb: {type: switch, channel: !secret topic}\n")
    secret_path.write_text("topic: sw/K1\n")
    with patch.object(web, "config", Config(str(path))):
        for file, before, after in [(lib, "title: A", "title: B"), (secret_path, "sw/K1", "sw/K2")]:
            previous = post()
            assert post()["cached"]
            stamp = file.stat()
            file.write_text(file.read_text().replace(before,after))
            os.utime(file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            current = post()
            assert not current["cached"] and current["plan"]["revision"] != previous["plan"]["revision"]
            post(dict(revision=previous["plan"]["revision"], apply=True, replace_ids=True,
                      rooms={"r":"Room"}, groups=[dict(index=0, primary="a", room="r")]), 409)
            assert after in file.read_text()
print("Cache invalidation for included YAML and secrets OK")
