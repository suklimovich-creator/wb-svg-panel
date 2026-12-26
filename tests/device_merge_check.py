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


def scenario(folder, schema):
    path = folder / "config.yaml"
    lib = folder / "elements.yaml"
    path.write_text(f"""schema: {schema}
elements: !include elements.yaml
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
        revision = post(body)["revision"]
        assert revision["action"] == "device_merge"
        post(body,409)
        doc = runtime.documents
        assert doc.data["schema"]==4 and set(doc.data["elements"])=={"x","c","d"}
        assert doc.data["elements"]["x"]["room"]=="kitchen"
        assert doc.data["panels"]["main"]["tiles"][0]["id"]==stable
        assert runtime.panels["main"]["tiles"][0]["title"]=="B"
        assert runtime.panels["main"]["tiles"][0]["w"]==2
        assert runtime.panels["main"]["tiles"][0]["h"]==2
        post(dict(revision=revision["parent"], base_revision=revision["id"], confirm=True),
             target="/api/editor/rollback")
        assert runtime.panels==previous and [path.read_bytes(), lib.read_bytes()] == original


for version in (2,3,4):
    with TemporaryDirectory() as tmp:
        scenario(Path(tmp),version)
assert not sent
print("OK device migration")
