"""Full YAML requires a secure admin session, explicit review and a current base."""
import os
from pathlib import Path
import secrets
from unittest.mock import patch

from editor_ui_check import HEADERS, FIXTURE, env, safe


def run():
    web, _, cfg, sent = env.setup(FIXTURE, freeze_time=False)
    from wbpanel import display_access
    root = Path(cfg.path)
    mqtt = root.with_name("mqtt.yaml")
    mqtt.write_text("host: localhost\nport: 1883\n'password': !secret site\n")
    root.write_text(root.read_text() + "\nmqtt: !include mqtt.yaml\n")
    cfg.reload(force=True)
    key = os.environ["WB_MCP_ADMIN"] = secrets.token_hex(32)
    c = web.app.test_client()
    route = "/api/editor/admin-yaml"
    base = None

    def post(op, code=200, token=None, url="https://localhost", **data):
        body = dict(op=op, base=base, file=None, changes=None, confirm=False, ticket=None)
        headers = {"X-WB-Editor": "1", "Origin": url, "X-WB-Session": "1"}
        if token:
            headers["X-MCP-Admin"] = token
        r = c.post(route, base_url=url, json={**body, **data}, headers=headers)
        assert r.headers["Cache-Control"] == "no-store"
        assert r.status_code == code, (op, r.status_code, r.json.get("error"))
        if code != 200 or op not in ("open", "read"):
            safe(r)
        return r.json

    assert safe(c.get("/editor?view=admin")).status_code == 200
    post("open", 403)
    post("open", 403, token=key)
    post("login", 403, token=key, url="http://panel.local")
    post("login", 403, token=key+"x")
    assert post("login", token=key)["seconds"] == 900
    assert post("session")["seconds"] > 0
    # The same authenticated browser must still get the masked ordinary draft.
    headers = {"X-WB-Editor": "1", "Origin": "https://localhost", "X-WB-Session": "1"}
    def ordinary(path, body):
        return safe(c.post("/api/editor/drafts" + path, base_url="https://localhost",
                           json=body, headers=headers))
    draft_id = ordinary("", {}).json["draft_id"]
    visible = ordinary("/" + draft_id + "/yaml", dict(file=None, text=None, draft_version=0)).json
    assert "__WB_LOCKED_" in visible["text"]
    assert {"mqtt.yaml", "secrets.yaml"}.isdisjoint(visible["files"])
    data = post("open")
    base = data["base"]
    assert "mqtt: !include mqtt.yaml" in data["text"]
    assert "secrets.yaml" in data["private"]
    post("read", 404, file="../outside.yaml")
    post("read", 403, file="secrets.yaml")
    private = post("read", file="secrets.yaml", confirm=True)["text"]
    part = post("read", file="mqtt.yaml")
    assert part["text"] == mqtt.read_text() and "mqtt" in part["handbook"]
    post("check", 422, changes={"other.yaml": "a: 1"})
    post("check", 422, changes={"mqtt.yaml": "port: 65536"})
    post("check", 422, changes={"mqtt.yaml": "port: ["})
    post("check", 422, changes={"mqtt.yaml": "username: !secret missing"})
    post("check", 422, changes={"mqtt.yaml": "host: !include secrets.yaml"})
    post("check", 422, changes={"secrets.yaml": private + "\nsite: duplicate"})
    post("check", 422, changes={"secrets.yaml": private + "\nleak: !include mqtt.yaml"})
    new = part["text"].replace("1883", "1884")
    updates = {"mqtt.yaml": new, "secrets.yaml": private.replace("test-editor-token-abc", "new-test-value")}
    checked = post("check", changes=updates)
    assert checked["restart"] == ["mqtt"] and part["text"] == mqtt.read_text()
    ticket = checked["ticket"]
    post("publish", 422, changes=updates, ticket=ticket)
    post("publish", 422, changes={"mqtt.yaml": new}, confirm=True, ticket=ticket)
    result = post("publish", changes=updates, confirm=True, ticket=ticket)
    assert mqtt.read_text() == new and cfg.get("mqtt")["password"] == "new-test-value"
    post("check", 409, changes=updates)
    post("logout")
    post("open", 403)
    post("login", token=key)
    with patch.object(display_access.time, "monotonic", return_value=display_access.time.monotonic()+901):
        post("open", 403)
    r = safe(c.post("/api/editor/rollback", headers=HEADERS,
                    json=dict(revision=base, base_revision=result["revision"], confirm=True)))
    assert r.status_code == 200 and mqtt.read_text() == part["text"]
    assert root.with_name("secrets.yaml").read_text() == private and not sent
    print("Admin YAML, MQTT, session expiry, publication and rollback OK")


if __name__ == "__main__":
    run()
