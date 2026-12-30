"""Schema 4 → Voice/MCP directory → JS parser. No calls to real devices."""
import json
from pathlib import Path
import subprocess

from fixtures import env

web, _, cfg, sent = env.setup()
from wbpanel.web_api import mcp_catalog
from wbpanel.rooms import _check_rooms
from wbpanel.editor_documents import DocumentError

source = """schema: 4
interactive: true
mcp_enabled: true
voice: {mode: preview, panels: [home, bath]}
rooms:
  bath:
    title: Ванная
    groups:
      свет: {exclude: [night], aliases: [освещение]}
      вечер: {include: [night, spot], aliases: [уют]}
  hall: {title: Зал, lights: [wall]}
screens:
  tablet: {title: Tablet, type: browser, panel: home, rooms: [hall]}
  multi: {title: Multi, type: browser, panel: home, rooms: [hall, bath]}
elements:
  spot: {type: dimmer, title: Споты справа, channel: a/K, channel_brightness: a/B}
  spot2: {type: light, title: Споты слева, channel_switch: b/K, channel_brightness: b/B}
  night: {type: dimmer, title: Подсветка, channel: n/K, channel_brightness: n/B}
  plug: {type: switch, title: Розетка, channel: s/K}
  wall: {type: switch, title: Бра, channel: w/K}
  shade: {type: roller, title: Тюль, channel: r/p}
  blind: {type: roller, title: Штора, channel: b/p}
panels:
  bath: {room: bath, tiles: [{element: spot}, {element: spot2}, {element: night}, {element: plug}, {element: shade}, {element: blind}]}
  hall: {room: hall, tiles: [{element: wall}]}
  home: {sections: [{from: [bath, hall]}, {from: bath}]}
"""
path = Path(cfg.path)
path.write_text(source)
cfg.reload(force=True)
client = web.app.test_client()

def catalog(name, screen=""):
    r = client.get("/api/voice/panels/" + name + "/catalog?screen=" + screen)
    assert r.status_code == 200, r.data
    return r.json

home = catalog("home")
assert home["groups"] == mcp_catalog()["groups"]
assert "library:plug" not in str(home["groups"])
assert "library:wall" not in str(catalog("bath")["groups"])
cases = [
    (home, "включи свет", []),
    (catalog("home", "multi"), "выключи свет", []),
    (catalog("home", "tablet"), "включи свет", ["wall"]),
    (catalog("home", "tablet"), "включи освещение ванна", ["spot", "spot2"]),
    (catalog("bath"), "включи свет", ["spot", "spot2"]),
    (catalog("bath"), "сделай свет на 50%", ["spot", "spot2"]),
    (catalog("bath"), "включи уют", ["night", "spot"]),
    (catalog("bath"), "закрой шторы", ["blind", "shade"]),
    (home, "включи споты ванна", ["spot", "spot2"]),
    (home, "ванна включи споты справа", ["spot"]),
    (home, "включи подсветку в ванной", ["night"]),
    (home, "выключи свет во всём доме", ["spot", "spot2", "wall"]),
    (home, "выключи свет в ванной во всем доме", []),
    (home, "не включи свет в ванной", []),
]
subprocess.run(["node", "-e", """
const assert=require('assert'), parse=require('./static/voice.js');
for(const [catalog,phrase,expected] of JSON.parse(require('fs').readFileSync(0,'utf8'))){
  const r=parse(phrase,catalog);
  assert.deepStrictEqual(r.items.map(e=>e.id).sort(),expected.map(k=>'library:'+k),phrase+' '+JSON.stringify(r));
  if(expected.length)assert.strictEqual(r.status,'ready',phrase);
  if(phrase.includes('50%'))assert(r.items.every(e=>e.args.percent===50));
  if(phrase.includes('всём'))assert(r.house);
}
"""], input=json.dumps(cases).encode(), check=True)
for invalid in [{"include": ["missing"]}, {"exclude": "spot"}, {"aliases": ["", ""]}]:
    try:
        _check_rooms({"a": {"title": "A", "groups": {"свет": invalid}}}, {"spot": {}})
    except DocumentError:
        continue
    raise AssertionError(invalid)
assert not sent
print("Command groups OK")
