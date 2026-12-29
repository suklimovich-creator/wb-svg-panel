"""Manager against isolated YAML, synthetic devices and mocked systemd."""
from pathlib import Path
from unittest.mock import patch
import os
import json
import subprocess
import sys
from fixtures import env

web, _, cfg, sent = env.setup(freeze_time=False)
from wbpanel import extension_keys, extensions, mcp_admin
from wbpanel.web_editor import _service

for var in ("WB_MCP_ADMIN", "WB_VOICE_TOKEN", "WB_MCP_TOKEN"):
    os.environ.pop(var, None)
root = Path(cfg.path)
panels = root.with_name("panels.yaml")
source = """# user comment
schema: 4
screens:
  wall: home
  hall: home
  tablet: {type: browser, panel: home, rooms: [kitchen], title: Tablet, voice: true}
rooms: {kitchen: {title: Кухня, lights: [a]}}
elements:
  a: {type: switch, title: Свет, channel: sw/K1}
  b: {type: switch, title: Розетка, channel: sw/K2}
panels: !include panels.yaml
"""
layout = """home:
  title: Дом
  room: kitchen
  interactive: true
  tiles: [{element: a}, {element: b}]
all: {interactive: true, sections: [{from: home}]}
readonly: {interactive: false, sections: [{from: home}]}
"""
root.write_text(source)
panels.write_text(layout)
cfg.reload(force=True)
extension_keys.bootstrap(cfg)
key = extension_keys.admin(cfg)
assert key and (root.parent/"data/extensions-admin.key").stat().st_mode & 0o777 == 0o600
extension_keys.bootstrap(cfg)
assert extension_keys.admin(cfg)==key
with patch.dict(os.environ, {"WB_MCP_ADMIN": "other" * 8}):
    assert extension_keys.admin(cfg) == "other" * 8
from wbpanel.editor_documents import Documents, DocumentError
bad=root.with_name("bad.yaml")
bad.write_text("title: !include data/extensions-admin.key")
try:
    Documents(bad, strict=True)
except DocumentError:
    pass
else:
    raise AssertionError("private keys must never be included")
client = web.app.test_client()
headers={"X-WB-Editor":"1", "X-MCP-Admin":key}

def post(op, settings=None, status=200, h=headers):
    r = client.post("/extensions", json={"op":op,"settings":settings}, headers=h)
    assert r.status_code == status, (status, r.status_code, r.data[:500])
    assert r.cache_control.no_store and key.encode() not in r.data and b"sw/K" not in r.data
    return r.json

def journal_sample():
    rows = ["Started service", "password: " + "example-value", "Authorization: Bearer example-value",
            "rtsp://test:example-value@camera", "local_key example-value", "TOKEN%3Dexample-value",
            "line\nexample-value", [1,2], "cookie example-value", "MQTT passwd example-value"]
    return b"".join(json.dumps(dict(__REALTIME_TIMESTAMP="1730000000000000", PRIORITY="4",
        MESSAGE=m, _CMDLINE=key)).encode()+b"\n" for m in rows)

if "--serve" in sys.argv:
    journal = extensions.service_journal
    import types
    journal.subprocess = types.SimpleNamespace(run=lambda *a, **k: subprocess.CompletedProcess([],0,journal_sample(),b""),
                                              DEVNULL=subprocess.DEVNULL)
    root.write_text(source.replace("type: switch, title: Розетка, channel: sw/K2",
        "type: light, title: Подсветка, channel_switch: sw/K2, channel_brightness: sw/B2"))
    cfg.reload(force=True)
    import tempfile
    tls_tmp = tempfile.TemporaryDirectory()
    extensions.TLS_ROOT = Path(tls_tmp.name)
    extensions.TLS_SITE = extensions.TLS_ROOT / "enabled"
    tls = extensions.local_https
    tls.interfaces = lambda: {"172.24.99.10/24":"eth0","172.24.99.11/24":"wlan0"}
    tls.suggested_ports = lambda ip: {"8443":41,"9443":0}
    state = extensions.tls_panel
    extensions.tls_panel = lambda: dict(state(), ops=True)
    def exchange(message):
        folder = extensions.TLS_ROOT / "test"
        if message != b"tls setup-172.24.99.10-24-9443":
            return "denied"
        folder.mkdir()
        tls.configure(folder, tls.address("172.24.99.10/24"), port=9443)
        extensions.TLS_SITE.symlink_to(folder / "site")
        return "ok"
    from wbpanel import web_firmware
    web_firmware.store = web_firmware.FirmwareStore(tls_tmp.name)
    bridge = extensions.bridges
    bridge.DATA = Path(tls_tmp.name) / "data"
    bridge.SYSTEM = bridge.DATA / "system"
    bridge.SYSTEM.mkdir(parents=True)
    bridge.CATALOG = bridge.DATA / "packages"
    release = bridge.DATA / "release"
    release.mkdir()
    (release / "wb_tv.py").write_text("pass")
    (release / "config.json").write_text('{"name":"Sample TV","port":8001}')
    bridge.stage("tv", "1.0", release, [])
    bridge.ctl = lambda *a, **kw: types.SimpleNamespace(returncode=0, stdout="not-found" if "LoadState" in a else str(bridge.paths("tv")[0] / "wb_tv.py"))
    bridge.connection = lambda name: "tcp"
    bridge.healthy = lambda name: True
    catalog = extensions.bridge_catalog
    extensions.bridge_catalog = lambda: dict(catalog(), bridge_ops=True)
    def fake_exchange(message):
        if message.startswith(b"pkg "):
            key, action, revision = message[4:].decode().split("-")
            if action == "edit":
                bridge.apply_ticket(key, revision)
            else:
                bridge.deploy(key, action, revision)
            return "ok"
        return exchange(message)
    extensions.service_ops.exchange = fake_exchange
    extensions.service_ops.available = lambda: True
    extensions.service_ops.request = lambda action, unit: ("ok" if (action, unit) == ("restart", "wb-haier.service") else "denied")
    extensions.services = lambda: [dict(name=name, unit=unit, state="Работает" if name == "Haier" else "Не найдена")
                                   for unit, name in extensions.UNITS.items()]
    with mcp_admin.listener(cfg):
        web.app.add_url_rule("/_sent", "sent", lambda:{"count":len(sent),"sent":sent})
        web.app.add_url_rule("/_fixture", "fixture", lambda:key)
        # Simulate the WB nginx prefix and peer header on a loopback-only fixture.
        from wbpanel import display_access
        from unittest.mock import Mock
        display_access.LAN_FILE = Mock()
        display_access.LAN_FILE.lstat.return_value = Mock(st_mode=0o100644, st_uid=0, st_size=16, st_ctime_ns=123)
        display_access.LAN_FILE.read_text.return_value = "172.24.99.0/24"
        upstream=web.app.wsgi_app
        def proxy(environ, start_response):
            if environ["PATH_INFO"].startswith("/panel/"):
                environ.update(PATH_INFO=environ["PATH_INFO"][6:], HTTP_X_WB_PANEL_PROTO="http",
                               HTTP_X_WB_PANEL_PEER="172.24.99.22")
            return upstream(environ,start_response)
        web.app.wsgi_app=proxy
        web.app.run(host="127.0.0.1", port=8878, use_reloader=False)
    sys.exit()

from wbpanel import web_firmware, screen_ota
from wbpanel.firmware import FirmwareStore, _atomic_json
import tempfile
post("ota", None, 403, {})
with tempfile.TemporaryDirectory() as fw, patch.object(web_firmware, "store", FirmwareStore(fw)):
    store = web_firmware.store
    manifest = dict(latest="0.14.0", versions=[dict(version=v, file="esp32-panel-"+v+".bin")
                    for v in ("0.14.0", "0.14.1", "0.15.0")])
    _atomic_json(store.manifest_path, manifest)
    dash = post("ota")
    assert [r["id"] for r in dash["rows"]] == ["wall", "hall"], dash
    def save(**fields):
        return post("ota", dict(confirm=True, revision=post("ota")["revision"], **fields))
    def report(name, event="ok"):
        q = dict(screen=name, board="4848S040", ip="192.0.2.20", layout="ae917813",
                 event=event, version="0.14.0")
        return client.get("/fw/firmware.json", query_string=q).json
    rule = dict(screen_ota.DEFAULT, channel="dev")
    change = dict(confirm=True, revision=dash["revision"], id="wall", rule=rule)
    with patch.object(extensions.display_access, "admin_scope", return_value="lan"):
        post("ota", change, 422)
    post("ota", change)
    post("ota", change, 422)
    assert report("wall")["paused"]
    save(dev="0.14.1", trial="0.15.0", test="hall")
    assert report("hall","rollback")["latest"]=="0.15.0"
    assert report("wall")["latest"]=="0.14.1"
    assert client.get("/fw/firmware.json").json == manifest
    assert report("hall")["latest"]=="0.15.0"
    row = post("ota")["rows"][1]
    assert row["online"] and row["report"]["result"]=="rollback"
    assert row["report"]["ip"]=="192.0.2.20"
    save(id="wall",rule=dict(rule,pin="0.14.0",start=23,end=3))
    data = screen_ota.read(store)[1]
    assert [screen_ota.target("wall",data,"0.14.0",h) for h in (22,23,2,3)]==[None,"0.14.0","0.14.0",None]
    save(id="hall",rule=dict(rule,channel="off"))
    assert report("hall")["paused"]
    post("ota",dict(change,revision=post("ota")["revision"],rule=dict(rule,start=24)),422)
    post("ota",dict(change,revision=post("ota")["revision"],id="tablet"),422)
    save(dev="",trial="",test="")
    assert store.manifest()==manifest
    _atomic_json(os.path.join(fw,"rollout.json"),{})
    assert client.get("/fw/firmware.json?screen=wall").status_code==500
    assert client.get("/fw/firmware.json").json==manifest

bridge = extensions.bridges
with patch.object(bridge, "DATA", root.parent), patch.object(bridge, "SYSTEM", root.parent), \
        patch.object(bridge, "connection", return_value="inactive"), \
        patch.object(extensions.service_ops, "exchange", return_value="denied") as exchange:
    live, _, _, unit = bridge.paths("tv")
    live.mkdir()
    unit.touch()
    (live / bridge.SCRIPTS["tv"]).touch()
    config = live / "config.json"
    config.write_text(json.dumps(dict(password=key, port=8001)))
    view = post("bridge_config", dict(id="tv", action="read"))
    edit = dict(id="tv", action="preview", revision=view["revision"], changes=[dict(index=1,value=8002)])
    with patch.object(extensions.display_access, "admin_scope", return_value="lan"):
        post("bridge_config", dict(edit, changes=[dict(index=0, value=key+"x")]), 422)
    plan = post("bridge_config", edit)
    assert plan["diff"][0]["before"] == 8001
    edit.update(action="apply", confirm=True, approval=plan["approval"])
    post("bridge_config", dict(edit, changes=[dict(index=1,value=8003)]), 422)
    exchange.assert_not_called()
    post("bridge_config", edit, 422)
    exchange.assert_called_once()
    assert not list(bridge.request_path("ticket").parent.iterdir())
    config.write_text('{"port":8003}')
    post("bridge_config", edit, 422)
    exchange.assert_called_once()

post("bridge", {}, 403, {})
post("bridge_config", dict(id="tv", action="read"), 403, {})
post("bridge_config", dict(id="other", action="read"), 422)
post("bridge", dict(id="tv", action="install", revision="unknown", confirm=False), 422)
post("bridge", dict(id="other", action="install", revision="unknown", confirm=True), 422)
post("tls", {"action":"download"}, 403, {})
with patch.object(extensions.local_https,"addresses",return_value=["172.24.99.10/24"]), patch.object(extensions.service_ops,"exchange",return_value="ok") as dispatch:
    settings=dict(action="setup", address="172.24.99.10/24", port=9443, confirm=True)
    for change in (dict(port=80),dict(port=65536),dict(address="172.24.99.11/24"),dict(confirm=False),dict(action="download")):
        post("tls",dict(settings,**change),422)
    dispatch.assert_not_called()
    post("tls",settings)
    dispatch.assert_called_once_with(b"tls setup-172.24.99.10-24-9443")
operation = dict(unit="wb-haier.service", action="restart", confirm=True)
with patch.object(extensions.service_ops, "request", return_value="ok") as dispatch:
    post("service", operation, 403, {})
    post("service", operation, 403, dict(headers, Origin="https://invalid.example"))
    for change in (dict(confirm=1), dict(action="enable"), dict(unit="ssh.service"), dict(args="extra")):
        post("service", dict(operation, **change), 422)
    dispatch.assert_not_called()
    with patch.object(extensions, "services", return_value=[]):
        post("service", operation)
    dispatch.assert_called_once_with("restart", "wb-haier.service")
    dispatch.return_value = "timeout"
    post("service", operation, 503)
journal = extensions.service_journal
options = dict(source="wb-haier.service", minutes=60)
with patch.object(subprocess,"run") as call:
    post("journal", options, 403, {})
    post("journal", options, 403, dict(headers, Origin="https://invalid.example"))
    for bad in (dict(source="*"), dict(source="ssh.service"), dict(minutes=900), dict(minutes=True),
                dict(minutes="60"), dict(args="--all")):
        post("journal", dict(options, **bad), 422)
    call.assert_not_called()
    call.return_value = subprocess.CompletedProcess([], 0, journal_sample(), b"")
    out = post("journal", options)
    assert out["count"] == 10 and out["hidden"] == 9, out
    assert "Started service" in out["text"] and "example-value" not in out["text"]
    assert out["filename"].startswith("wb-haier-")
    cmd = call.call_args.args[0]
    assert cmd[cmd.index("-u")+1] == options["source"] and "300" in cmd
    call.return_value.stdout = b""
    assert post("journal",dict(source="https",minutes=15))["count"]==0
    assert "wb-panel-https@*.service" in call.call_args.args[0]
    call.return_value.stdout = (json.dumps(dict(__REALTIME_TIMESTAMP="1730000000000000",
        MESSAGE="Test "*800)).encode()+b"\n") * 400
    capped = post("journal",options)
    assert 0 < capped["count"] <= 300 and len(capped["text"].encode())<=journal.MAX_BYTES
    call.side_effect = subprocess.TimeoutExpired(cmd,6)
    post("journal",options,422)
policy = extensions.SecretPolicy(cfg)
with patch.object(policy, "values", ["example-value"]):
    assert journal.clean("login result example-value", policy)==journal.HIDDEN
    assert journal.clean("value example-value", policy)==journal.HIDDEN
    assert "EVP lib" in journal.clean("SSL_do_handshake() failed (EVP lib)", policy)

# Optional Vosk assets: no network or recognition on the controller.
from wbpanel import vosk_lab
import io
import tarfile
import zipfile
import hashlib
post("vosk", {"action":"install","confirm":True}, 403, {})
post("vosk", {"action":"install","confirm":False}, 422)
post("vosk", {"action":"install","confirm":True,"url":"bad"}, 422)
assert not post("vosk")["ready"]
assert client.get("/vosk").status_code == 200
assert b"vosk-lab.js" not in client.get("/vosk").data
def archive(name, content):
    result = io.BytesIO()
    if name.endswith(".js"):
        with tarfile.open(fileobj=result, mode="w:gz") as out:
            item = tarfile.TarInfo(name)
            item.size = len(content)
            out.addfile(item, io.BytesIO(content))
    else:
        with zipfile.ZipFile(result, "w") as out:
            out.writestr("ru/am/", b"")
            out.writestr(name, content)
    return result.getvalue()

parts = {"js":archive("package/dist/vosk.js", b"fixture-js"), "ru":archive("ru/am/final.mdl", b"fixture-model")}
def spec(k):
    return k, len(parts[k]), hashlib.sha256(parts[k]).hexdigest()
class Inline:
    def __init__(self, target, args, **kw):
        self.target, self.args = target, args
    def start(self):
        self.target(*self.args)

with patch.object(vosk_lab.threading, "Thread", Inline), patch.object(vosk_lab, "ENGINE", spec("js")), \
     patch.object(vosk_lab, "MODEL", spec("ru")), patch.object(vosk_lab.urllib.request, "urlopen") as opener:
    opener.side_effect=lambda url,timeout: io.BytesIO(b"bad")

    assert post("vosk", {"action":"install","confirm":True})["problem"]
    assert not vosk_lab.ready(cfg)
    def official(url,timeout):
        if url == vosk_lab.RELEASE_URL:
            raise TimeoutError()
        return io.BytesIO(parts[url])
    opener.reset_mock()
    opener.side_effect=official
    assert post("vosk", {"action":"install","confirm":True})["ready"]
    assert [c.args[0] for c in opener.call_args_list]==[vosk_lab.RELEASE_URL,"js","ru"]
    prefix="/vosk-assets/"+vosk_lab.BUNDLE+"/"
    assert client.get(prefix+"vosk.js").data == b"fixture-js"
    assert b"vosk-lab.js" in client.get("/vosk").data
    assert client.get(prefix+"extensions-admin.key").status_code == 404
    with tarfile.open(fileobj=io.BytesIO(client.get(prefix+"ru-022.tar.gz").data)) as pack:
        assert pack.getmember("model/am").isdir()
        assert pack.extractfile("model/am/final.mdl").read()==b"fixture-model"
    assert not post("vosk", {"action":"remove","confirm":True})["ready"]
    assert client.get(prefix+"vosk.js").status_code == 404

    with patch.object(vosk_lab, "JS_MIRROR", ("mirror", 2, hashlib.sha256(b"JS").hexdigest())):
        opener.reset_mock()
        opener.side_effect=lambda url,timeout: io.BytesIO(
            {"mirror":b"JS",vosk_lab.RU_MIRROR:parts["ru"]}.get(url,b"bad"))
        assert post("vosk", {"action":"install","confirm":True})["ready"]
        assert [c.args[0] for c in opener.call_args_list]==[vosk_lab.RELEASE_URL,"js","mirror","ru",vosk_lab.RU_MIRROR]
        assert client.get(prefix+"vosk.js").data==b"JS"
        assert not post("vosk", {"action":"remove","confirm":True})["ready"]

# Offline installer only accepts the trusted bundle, in order, from an admin.
def upload_part(offset, payload, upload_id="", status=200, h=headers):
    r = client.post("/extensions", data=payload, content_type="application/octet-stream",
                    headers={**h, "X-Vosk-Offset":str(offset), "X-Vosk-Upload":upload_id})
    assert r.status_code == status, (r.status_code, r.data[:200])
    return r.json

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    for name in vosk_lab.FILES:
        z.writestr("data/" + vosk_lab.BUNDLE + "/" + name, b"fixture")
    z.writestr("__main__.py", b"raise RuntimeError")
offline = buf.getvalue()
split = len(offline)-16
with patch.object(vosk_lab, "CHUNK", split), patch.object(vosk_lab, "ZIP_SIZE", len(offline)), \
     patch.object(vosk_lab, "ZIP_SHA256", hashlib.sha256(offline).hexdigest()):
    with patch.object(vosk_lab.urllib.request, "urlopen",return_value=io.BytesIO(offline)) as req:
        vosk_lab._install(cfg)
        req.assert_called_once_with(vosk_lab.RELEASE_URL,timeout=45)
        assert vosk_lab.ready(cfg)
        assert not post("vosk", {"action":"remove","confirm":True})["ready"]
    upload_part(0, offline[:split], status=403, h={})
    upload_part(0, offline, status=422)
    upload_id=upload_part(0, offline[:split])["upload_id"]
    upload_part(split, offline[split:], "wrong", 422)
    upload_part(split, b"X"*16, upload_id, 422)
    assert not vosk_lab.ready(cfg)
    upload_id=upload_part(0, offline[:split])["upload_id"]
    with patch.object(vosk_lab.time, "monotonic", return_value=float("inf")):
        vosk_lab._expire(upload_id)
    upload_part(split, offline[split:], upload_id, 422)
    upload_id=upload_part(0, offline[:split])["upload_id"]
    assert upload_part(split, offline[split:], upload_id)["ready"]
    assert sorted(x.name for x in vosk_lab.asset(cfg,"vosk.js").parent.iterdir()) == sorted(vosk_lab.FILES)
    upload_part(0, offline[:split], status=422)
    assert not post("vosk", {"action":"remove","confirm":True})["ready"]

post("voice",status=403,h={})
post("key",status=403,h=dict(headers,Origin="https://invalid.example"))
with patch.object(extensions.local_https,"interfaces",return_value={}), patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,
    "Id=wb-haier.service\nLoadState=loaded\nActiveState=active\n\nId=wb-tv.service\nLoadState=not-found\nActiveState=inactive\n")) as run:
    states = post("services")["services"]
    assert states[0]["state"]=="Работает" and states[2]["state"]=="Не найдена"
    assert run.call_count==1 and run.call_args.args[0][:2]==["systemctl","show"]
with patch.object(subprocess,"run",side_effect=FileNotFoundError):
    assert all(r["state"]=="Нет данных" for r in extensions.services())
post("key",status=422)
model=post("voice")
assert len(model["devices"])==2 and not model["key"]
settings=dict(revision=model["revision"],mode="preview",panels=["all","home"],
              buttons=["home","all"],recognition="browser",language="en",speak=True,devices=["library:a"])
post("save",dict(settings,panels=["readonly"]),422)
post("save",dict(settings,devices=["unknown"]),422)
post("save",dict(settings,mode="control"),422)
assert post("save",settings)["changed"]
post("save",settings,409)
assert "# user comment" in root.read_text() and "panels: !include" in root.read_text()
assert cfg.panels["home"]["voice_button"] and cfg.panels["all"]["voice_button"]
settings.update(revision=post("voice")["revision"],mode="control",buttons=["home"])
# Only an explicit panel mode opens keyless commands. No MCP or screen required.
guest=web.app.test_client()
url="/api/voice/panels/home/"
post("save",dict(settings,mode="panel",devices=[]),422)
post("save",dict(settings,mode="panel"))
data=guest.get(url+"catalog").json
assert data["panel_access"] and not data.get("trusted") and not extension_keys.read(cfg,"voice-access.key")
h={"X-WB-Editor":"1","X-Voice-Client":"abc123"*5}
def plan_for(uid,headers=h):
    return guest.post(url+"plan",headers=headers,json=dict(revision=data["revision"],
        actions=[dict(uid="library:"+uid,name="set_power",args=dict(on=True))]))
assert plan_for("b").status_code==403
assert plan_for("a",dict(h, Origin="https://invalid.example")).status_code==403
assert guest.get("/api/voice/panels/readonly/catalog").status_code==404
assert plan_for("a").status_code==200
with patch("wbpanel.voice_control.dispatch",return_value=[{"status":"sent"}]) as send:
    command=dict(plan_id=plan_for("a").json["plan_id"],request_id="test")
    for _ in range(2):
        assert guest.post(url+"execute",headers=h,json=command).json["status"]=="sent"
    assert send.call_count==1
pending=plan_for("a").json
register=dict(revision=post("voice")["revision"],title="iPhone",rooms=["kitchen"],notifications=True,panel="home")
post("register",register,403,h=h)
post("register",dict(register,rooms=["unknown"]),422)
sid=post("register",register)["id"]
assert sid=="screen-001" and cfg.get("screens")["tablet"]["title"]=="Tablet"
assert guest.get("/api/display/"+sid).json["primary"]=="kitchen"
post("register",register,409)
assert guest.post(url+"execute",headers=h,json=dict(plan_id=pending["plan_id"],request_id="old")).status_code==409
settings.update(revision=post("voice")["revision"])
token=post("key","rotate")["issued"]
assert token!=key and token not in root.read_text()
assert post("save",settings)["changed"]
catalog=client.get("/api/voice/panels/all/catalog").json
assert catalog["voice_language"]=="en" and catalog["mode"]=="control"
assert [r["id"] for r in catalog["elements"]]==["library:a"]
assert not cfg.panels["all"]["voice_button"]
from wbpanel import display_access as access
session = {"X-WB-Editor":"1","X-WB-Session":"1"}
assert post("session")["seconds"] == 900
post("session", h=session)
with patch.object(access.time, "monotonic", return_value=access.time.monotonic()+901):
    post("session", h=session, status=403)
post("session")
m=post("voice", h=session)
pair=dict(screen="tablet", revision=m["revision"], devices=["library:a"], quick=True)
post("pair",dict(pair,devices=["library:b"]),422)
post("pair",pair,h=session)
post("logout",h=session)
post("session",h=session,status=403)
url="/api/voice/panels/home/"
cat=url+"catalog?screen=tablet"
data=client.get(cat).json
assert data["trusted"] and data["quick"] and data["recognition"]=="text"
assert not web.app.test_client().get(cat).json.get("trusted")
assert not client.get(cat.replace("/home/","/all/")).json.get("trusted")
h={"X-WB-Editor":"1","X-Voice-Browser":"1","X-Voice-Client":"abc123"*5}
payload=dict(screen="tablet",revision=data["revision"],actions=[dict(uid="library:a",name="set_power",args=dict(on=True))])
with patch("wbpanel.voice_control.online"), patch("wbpanel.voice_control.dispatch",return_value=[{"status":"sent"}]):
    def plan():
        return client.post(url+"plan",json=payload,headers=h)
    result=plan()
    assert result.status_code==200, result.data
    def execute(result):
        return client.post(url+"execute",json=dict(plan_id=result.json["plan_id"],request_id="test123"),headers=h)
    assert execute(result).status_code==200
    pending=plan()
    post("revoke",pair)
    assert execute(pending).status_code!=200 and plan().status_code==403
    post("pair",pair)
    assert client.get(cat).json["trusted"]

assert post("key","rotate")["issued"] != token
assert not client.get(cat).json.get("trusted")
with patch.dict(os.environ, {"WB_VOICE_TOKEN":token}):
    post("key","rotate",status=422)
settings.update(revision=post("voice")["revision"],mode="off")
post("save",settings)
assert client.get("/api/voice/panels/home/catalog").status_code==404
store = _service().store()
history = store.history()
store.rollback(history[-1].id,base_revision=history[0].id)
assert root.read_text()==source and panels.read_text()==layout and not sent
# Previously configured block with a YAML 1.1 mode, block sequence and trailing comments.
root.write_text("voice:\n  mode: preview\n  panels:\n    - home\n# keep this line\n"+source)
cfg.reload(force=True)
settings.update(revision=post("voice")["revision"],mode="preview")
assert post("save",settings)["changed"]
assert "# keep this line" in root.read_text() and cfg.get("voice")["panels"]==settings["panels"]
print("Extensions: permissions, services, Voice, key rotation and rollback OK")
