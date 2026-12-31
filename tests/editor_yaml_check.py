"""Text and graphical changes must share one guarded session and revision."""
from pathlib import Path
import secrets
from editor_ui_check import HEADERS, FIXTURE, safe, env


def run():
    web, _, cfg, sent = env.setup(FIXTURE, freeze_time=False)
    client = web.app.test_client()
    root = Path(cfg.path)
    sentinel = secrets.token_hex(16)
    with root.open("a", encoding="utf-8") as fp:
        fp.write(f"mqtt:\n  password: {sentinel}\n  host: localhost\n")
    with root.open("a", encoding="utf-8") as fp:
        fp.write("defaults: &common\n  title: Дом\nrooms:\n  room:\n    <<: *common\n  a: &name Зал\n  b: *name\n")
        fp.write("screens:\n  display: &shared_panel {panel: room}\n  other: *shared_panel\n")
        fp.write("# panel example\n  third: {panel: room, title: wall-panel}\n")
        fp.write("panel_defaults: {name: hidden}\n")
    initial = root.read_bytes()
    prefix = "/api/editor"

    def post(path, body, status=200):
        r = safe(client.post(prefix + path, json=body, headers=HEADERS))
        assert r.status_code == status, (r.status_code, r.get_json())
        return r.get_json()

    draft = post("/drafts", {}, 201)
    url = "/drafts/" + draft["draft_id"]
    def edit(text=None, name=None, version=0, status=200):
        return post(url + "/yaml", dict(draft_version=version, file=name, text=text), status)

    doc = edit()
    assert "secrets.yaml" not in doc["files"] and "panels.yaml" in doc["files"]
    assert "!secret label" in edit(name="panels.yaml")["text"]
    assert client.post(prefix + url + "/yaml", json={}).status_code == 403
    for name in ("secrets.yaml", "../managed.yaml", str(root), "data/editor/lock"):
        edit(name=name, status=404)
    source = doc["text"]
    assert "wall-panel" not in source and "# __WB_COMMENT_" in source
    assert sentinel not in source
    assert "panel_defaults" not in source and "__WB_KEY_" in source
    edit(source.replace("__WB_KEY_", "__BROKEN_"), status=422)
    edit(source.replace("panel: room", 'panel: "pan\\x65l"'), status=422)
    assert "panel: room" in source and "*shared_panel" in source
    assert edit(source.replace("panel: room", "panel: panel"), status=422)["error"]["code"] == "protected_output"
    assert "&name Зал" in source and "*name" in source and "<<: *common" in source
    for bad in ["mcp_enabled: wrong", "mcp_port: 99999","voice: [", "voice: 1", "theme: missing_theme", "interactive: true",
                "copy: !include secrets.yaml", "voice: {mode: preview, panels: [unknown]}",
                "voice: &a [*a]", "voice: {mode: control}"]:
        assert edit(source + bad, status=422)["error"]["code"] == "yaml_invalid"
    assert edit(source + "theme: a\ntheme: b", status=422)["error"]["line"] == len(source.splitlines()) + 2
    edit(source.replace("library.yaml", "secrets.yaml"), status=422)
    edit(source.replace("__WB_LOCKED_0__", "3"), status=422)
    edit(name="placements.yaml", text="- !include placement.yaml\n- {id: second, element: nonexistent}\n", status=422)
    edit(name="placements.yaml", text="- !include placement.yaml\n- {id: second, element: switch}\n- {id: second, element: light}\n", status=422)
    edit(name="panels.yaml", text=edit(name="panels.yaml")["text"].replace("cols: 3", "cols: 0"), status=422)
    edit(source.replace("*name", "*common"), status=422)
    edit(source.replace("&name", "&changed"), status=422)
    assert edit()["text"] == source
    addition = "mcp_enabled: true\nmcp_port: 8099\nmcp_diagnostics: false\nvoice:\n  mode: preview\n  panels: [room]\n"
    text = source + addition
    assert edit(text)["draft_version"] == 1
    edit(text, status=409)
    assert root.read_bytes() == initial
    assert client.get("/voice/room").status_code == 404
    post(url + "/undo", {"draft_version": 1})
    assert edit(version=2)["text"] == source
    post(url + "/redo", {"draft_version": 2})
    op = dict(op="update_instance", panel="room", section=None, id="second", fields={"w": 1.5})
    post(url + "/operation", dict(operation=op, draft_version=3))
    assert "1.5" in edit(name="placements.yaml", version=4)["text"]
    content = edit(name="panels.yaml", version=4)["text"]
    changed = edit(content.replace("Комната", "Кухня"), "panels.yaml", 4)
    assert changed["panels"][0]["title"] == "Кухня"
    assert client.get(prefix + url + "/preview/room.svg").status_code == 200
    diff = safe(client.get(prefix + url + "/diff")).get_json()
    assert diff["summary"]["writes"] == 3
    pub = post(url + "/publish", dict(draft_version=5))
    assert root.read_bytes() == initial + addition.encode()
    assert client.get("/voice/room").status_code == 200
    post("/rollback", dict(revision=draft["base_revision"], base_revision=pub["id"], confirm=True))
    assert root.read_bytes() == initial and not sent
    # Short numeric credentials must not match the indices of generated locks.
    from wbpanel.editor_yaml import _source, _restore
    from wbpanel.editor_service import SecretPolicy
    from types import SimpleNamespace
    sample = b"schema: 4\nmqtt: {host: localhost}\nrooms: {floor1: {title: Hall}}\n# 1\n"
    policy = SecretPolicy.__new__(SecretPolicy)
    policy.values = ["1", "mqtt"]
    docs = SimpleNamespace(files={root: sample}, root=root)
    masked = _source(docs, root, policy, {})
    assert "mqtt" not in masked[1] and "floor1" not in masked[1]
    result = _restore(docs, root, policy, {}, masked, masked[1].replace("Hall", "Office"))
    assert result == sample.replace(b"Hall", b"Office")
    print("YAML + GUI + publish + rollback OK")


if __name__ == "__main__":
    run()
