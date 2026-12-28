"""Opt-in Voice and shared actions, synthetic broker only."""
from pathlib import Path
import os
import secrets
from unittest.mock import patch
from fixtures import env

web, _, cfg, sent = env.setup()
from wbpanel.web_api import mcp_catalog
from wbpanel.voice_control import _plans
from wbpanel.web_screen import screen_layout
from wbpanel.state import state

source = """schema: 4
interactive: true
mcp_enabled: true
voice: {mode: control, recognition: browser, speak: true, panels: [all], switches: ['library:a', 'library:b']}
rooms:
  kitchen: {title: Кухня, lights: [a]}
  hall: {title: Зал, lights: [b]}
screens: {browser: {type: browser, panel: all, title: Tablet, rooms: [kitchen, hall]}}
elements:
  a: {type: switch, title: Стол, channel: sw/K1}
  b: {type: switch, title: Бра, channel: sw/K2}
  socket: {type: switch, title: Розетка, channel: sw/K3}
  locked: {type: switch, title: Вход, channel: sw/K4}
panels:
  one: {room: kitchen, tiles: [{element: a}, {element: socket}]}
  two: {room: hall, tiles: [{element: b}]}
  readonly: {room: hall, interactive: false, tiles: [{element: locked}]}
  all:
    sections:
      - {from: [one, two, readonly]}
      - {from: one}
"""
path = Path(cfg.path)
path.write_text(source)
cfg.reload(force=True)
client = web.app.test_client()
url = '/api/voice/panels/all/'
os.environ.pop("WB_VOICE_TOKEN", None)
assert client.get(url+'catalog').status_code == 404
fixture_key = secrets.token_urlsafe(32)
os.environ["WB_VOICE_TOKEN"] = fixture_key
with patch.dict(os.environ, {"WB_MCP_TOKEN": fixture_key}):
    assert client.get(url+"catalog").status_code == 404
headers = {'X-WB-Editor': '1', 'X-Voice-Key':fixture_key, 'X-Voice-Client': secrets.token_hex(16)}
items = mcp_catalog()["elements"]
assert len(items)==4 and not next(e for e in items if e["id"]=="library:locked")["actions"]
layout = screen_layout("all")
tiles = layout["pages"][0]["tiles"]
assert tiles[0]["cmd"] and tiles[-1]["type"] == "info" and "cmd" not in tiles[-1]
assert "/on" not in str(screen_layout("readonly"))
catalog = client.get(url+'catalog?screen=browser').json
assert catalog["recognition"] == "browser" and catalog["speak"]
assert catalog["room_lights"] == {"kitchen": ["library:a"], "hall": ["library:b"]}
assert "context" not in client.get(url+"catalog?screen=unknown").json
assert catalog["context"] == ["kitchen","hall"]
assert catalog["lights"] == ["library:a","library:b"]
assert len(catalog["elements"]) == 2 and 'sw/' not in str(catalog)
def power(key, on=True):
    return dict(uid='library:'+key, name='set_power', args=dict(on=on))

def plan(actions, code=200, h=headers):
    res = client.post(url+'plan',headers=h,json=dict(revision=catalog["revision"],screen="browser",actions=actions))
    assert res.status_code==code, res.data
    return res.json.get('plan_id')

def execute(key, rid, code=200, h=headers):
    res = client.post(url+'execute',headers=h,json=dict(plan_id=key,request_id=rid))
    assert res.status_code==code, res.data
    return res.json

plan([power("a")],403,{})
plan([power("a")],403,dict(headers,Origin='https://invalid.example'))
plan([power("a"),power("socket")],403)
plan([power("locked")],403)
plan([power("a"),power("a",False)],400)
plan([power("a",1)],400)
pair=[power("a"),power("b")]
key=plan(pair+[power('a')])
assert not sent
execute(key,'first',409,dict(headers,**{'X-Voice-Client':secrets.token_hex(16)}))
result=execute(key,'first')
assert result["status"]=='sent' and len(sent)==2
assert execute(key,'first')==result and len(sent)==2
execute(key,'second',409)
expired=plan(pair)
_plans[expired]["expires"]=0
execute(expired,'third',409)
key=plan(pair)
with patch.object(web.mqtt_client,'publish',side_effect=[None,ConnectionError()]) as broker:
    partial=execute(key,'fourth')
    assert [r["status"] for r in partial["results"]]==['sent','unknown']
    assert execute(key,'fourth')==partial and broker.call_count==2
key=plan(pair)
with patch.object(state, 'connected', False):
    execute(key,'offline',503)
path.write_text(source.replace('sw/K2','sw/K8'))
cfg.reload(force=True)
execute(key,'fifth',409)
assert len(sent)==2
for kind in ("light","dimmer"):
    channel="channel_switch" if kind=="light" else "channel"
    path.write_text(source.replace("type: switch, title: Стол, channel: sw/K1",
        "type: "+kind+", title: Подсветка, "+channel+": sw/K1, channel_brightness: sw/B1"))
    cfg.reload(force=True)
    catalog=client.get(url+"catalog?screen=browser").json
    action=dict(uid="library:a",name="turn_on_at",args={"percent":10})
    sent.clear()
    plan([dict(action,args={"percent":101})],400)
    plan([action,power("a",False)],400)
    key=plan([action])
    assert not sent
    execute(key,"both"+kind)
    execute(key,"both"+kind)
    assert [row[1] for row in sent]==["10","1"], sent
    assert "B1" in sent[0][0] and "K1" in sent[1][0]
    key=plan([action])
    with patch.object(web.mqtt_client,"publish",side_effect=ConnectionError()) as broker:
        assert execute(key,"partial"+kind)["status"]=="incomplete" and broker.call_count==1
print("OK shared commands, ESP32, scope, revision, replay and partial failure")
