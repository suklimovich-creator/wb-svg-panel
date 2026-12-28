"""Private LAN policy, nginx trust boundary and HTTP session isolation."""
import os
import secrets
from unittest.mock import patch, Mock
from fixtures import env

web, _, cfg, sent = env.setup(freeze_time=False)
from wbpanel import display_access as access
from wbpanel.mcp_admin import listener

key = secrets.token_urlsafe(36)
os.environ["WB_MCP_ADMIN"] = key
client = web.app.test_client()
host = "http://172.24.99.10"
headers = {"Origin":host, "X-WB-LAN":"1", "X-WB-Editor":"1",
           "X-WB-Panel-Proto":"http", "X-WB-Panel-Peer":"172.24.99.22"}
login = dict(headers, **{"X-MCP-Admin":key})
session = dict(headers, **{"X-WB-Session":"1"})

def call(h, op="session", peer="127.0.0.1", origin=host):
    return client.post("/extensions", base_url=origin, headers=h, json=dict(op=op,settings=None),
                       environ_overrides={"REMOTE_ADDR":peer})

with patch.object(access, "LAN_FILE") as file:
    file.lstat.side_effect = FileNotFoundError
    assert call(login).status_code == 403
    file.lstat.side_effect = None
    file.lstat.return_value = Mock(st_mode=0o100644, st_uid=0, st_size=16, st_ctime_ns=123)
    for cidr in ("0.0.0.0/0","invalid","127.0.0.0/8","172.24.98.0/24"):
        file.read_text.return_value = cidr
        assert call(login).status_code == 403
    file.read_text.return_value = "172.24.99.0/24"
    for ip in ("127.0.0.1","::1","172.24.98.10","8.8.8.8","","172.24.99.2, 172.24.99.3"):
        assert call(dict(login, **{"X-WB-Panel-Peer":ip,"X-Forwarded-For":"172.24.99.22"})).status_code == 403
    assert call(login,peer="172.24.99.22").status_code == 403
    assert call(dict(login,Origin="http://example.org")).status_code == 403
    assert call(dict(login,Origin="http://example.org"),origin="http://example.org").status_code == 403
    r=call(login)
    assert r.status_code==200 and r.json["seconds"]==900, r.data
    cookie=r.headers["Set-Cookie"]
    assert all(v in cookie for v in ("HttpOnly","SameSite=Strict","Max-Age=900","Path=/panel/"))
    # Flask sees the path after nginx strips the prefix.
    sid=cookie.split(";",1)[0].split("=",1)[1]
    client.set_cookie(access.LAN_ADMIN,sid,domain="172.24.99.10")
    assert call(session).status_code==200
    assert call(dict(session,**{"X-WB-Panel-Peer":"172.24.99.24"})).status_code==403
    with listener(cfg):
        assert client.post("/integrations/mcp",base_url=host,headers=session,json={"op":"status"}).status_code==200
    assert call(session,"pair").status_code==422
    assert call(session,"logout").status_code==200 and call(session).status_code==403
assert not sent
print("LAN admin, proxy, MCP, cookies, logout OK")
