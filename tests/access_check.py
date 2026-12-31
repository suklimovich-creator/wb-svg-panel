"""Role boundaries, session invalidation, diagnostics and upgrade compatibility."""
import os
from pathlib import Path
import secrets

from werkzeug.security import generate_password_hash
from editor_ui_check import FIXTURE, env


def run():
    web, _, cfg, sent = env.setup(FIXTURE, freeze_time=False)
    from wbpanel import mcp_admin
    from unittest.mock import patch
    root = Path(cfg.path)
    initial = root.read_text()
    key = os.environ["WB_MCP_ADMIN"] = secrets.token_hex(32)
    pwd = secrets.token_urlsafe(20)
    digest = generate_password_hash(pwd, method="pbkdf2:sha256:600000")
    vault = root.with_name("secrets.yaml")
    vault.write_text(vault.read_text() + "\nadmin_hash: " + digest + "\n")
    c = web.app.test_client()
    url = "https://localhost"
    headers = {"X-WB-Editor": "1", "Origin": url, "X-WB-Session": "1"}

    def get(path):
        return c.get(path, base_url=url)

    def post(path, **data):
        return c.post(path, base_url=url, json=data, headers=headers)

    def apply(settings):
        root.write_text(initial + "\nsecurity:\n" + settings)
        cfg.reload(force=True)

    def session():
        return post("/api/editor/admin-yaml", op="session", file=None, base=None,
                    ticket=None, changes=None, confirm=False)

    assert get("/editor").status_code == 200 and session().status_code == 403
    protected = "  authentication: true\n  'admin_password': !secret admin_hash\n  remember_device: true\n"
    apply(protected)
    assert get("/").status_code == 200 and b'href="editor"' not in get("/").data
    for route in ("/", "/room.html", "/room.svg", "/api/v2/panels/room", "/healthz"):
        r = get(route)
        assert r.status_code == 200, (route, r.status_code)
        assert digest.encode() not in r.data and key.encode() not in r.data
    for route in ("/editor", "/editor/room", "/editor/library", "/editor?view=admin",
                  "/api/editor/revisions", "/extensions", "/integrations/mcp", "/channels",
                  "/check", "/stats", "/diagnostics", "/api/diagnostics", "/themes"):
        assert get(route).status_code == 403, route
    for route in ("/api/editor/drafts", "/api/editor/rollback", "/api/editor/admin-yaml",
                  "/api/diagnostics/duplicates", "/api/theme/draft", "/extensions", "/integrations/mcp"):
        assert c.post(route, base_url=url, headers={**headers, "X-MCP-Admin": key}, json={}).status_code == 403
    assert post("/access", op="login", password=key).status_code == 403
    assert c.post("/access", base_url=url, json=dict(op="login",password=pwd)).status_code == 403
    r = post("/access", op="login", password=pwd)
    assert r.status_code == 200 and "Max-Age=2592000" in r.headers["Set-Cookie"]
    assert session().json["seconds"] > 86400
    assert b'href="editor"' in get("/").data and b'?view=admin' in get("/editor").data
    assert post("/extensions", op="session", settings=None).status_code == 200
    with patch.object(mcp_admin, "_active", mcp_admin.Runtime(cfg)):
        assert post("/integrations/mcp", op="status").status_code == 200
    report = post("/api/diagnostics", mode="V2", metrics=[0]*10,
                  text="Normal line\npassword=demo\n" + digest)
    assert report.status_code == 201
    rows = get("/api/diagnostics").json
    assert "Normal line" in rows[0]["text"] and "demo" not in rows[0]["text"]
    assert digest not in (root.parent/"data"/"diagnostics.json").read_text()
    from wbpanel.redaction import exposed
    assert exposed(cfg, digest.encode())
    assert web.app.test_client().get("/editor", base_url=url).status_code == 403
    assert post("/access", op="logout").status_code == 200
    assert get("/editor").status_code == 403
    apply("  authentication: true\n")
    r = post("/access", op="login", password=key)
    assert r.status_code == 200 and "Max-Age" not in r.headers["Set-Cookie"]
    assert session().status_code == 200
    os.environ["WB_MCP_ADMIN"] = secrets.token_hex(32)
    assert session().status_code == 403
    apply("  authentication: 'false'\n")
    assert get("/editor").status_code == 403
    apply("  authentication: false\n")
    assert session().status_code == 200 and get("/editor").status_code == 200
    assert b'href="access"' not in get("/").data
    root.write_text(initial)
    cfg.reload(force=True)
    assert session().status_code == 403 and not sent
    print("SEC-2 OK")


if __name__ == "__main__":
    import sys
    if "--serve" in sys.argv:
        web, _, cfg, _ = env.setup(FIXTURE, freeze_time=False)
        root = Path(cfg.path)
        root.write_text(root.read_text() + "\nsecurity: {authentication: true, remember_device: true}\n")
        cfg.reload(force=True)
        web.app.run(host="127.0.0.1", port=8884, use_reloader=False)
    else:
        run()
