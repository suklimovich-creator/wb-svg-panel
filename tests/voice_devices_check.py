"""Voice catalog -> Russian parser -> validated commands, synthetic MQTT."""
import json
from pathlib import Path
import subprocess
from fixtures import env

web, _, cfg, sent = env.setup(freeze_time=False)
from wbpanel.state import state
from wbpanel.voice_control import commands

source = """schema: 4
interactive: true
rooms: {hall: Зал}
voice: {mode: panel, panels: [home], devices: ['library:lamp','library:cool','library:tv','library:tap','library:fan']}
elements:
  lamp: {type: light, title: Подсветка, channel_switch: led/K, channel_brightness: led/B, channel_temp: led/T}
  cool: {type: ac, title: Сплит, device: cool}
  tv: {type: tv, title: Экран, device: screen}
  tap: {type: valve, title: Вода, channel: water/tap, invert: true}
  fan: {type: fancoil, title: Обдув, channel_switch: fc/power, channel_fan: fc/fan, channel_mode: fc/mode, channel_target: fc/target}
panels:
  home: {room: hall, tiles: [{element: lamp}, {element: cool}, {element: tv}, {element: tap}, {element: fan}]}
"""
Path(cfg.path).write_text(source)
cfg.reload(force=True)
state.on_message("led/B", "45")
state.on_message("led/T", "4000")
catalog = web.app.test_client().get('/api/voice/panels/home/catalog').json
items = json.loads(subprocess.check_output(['node', '-e', """
const assert=require('assert'), parse=require('./static/voice.js');
const c=JSON.parse(require('fs').readFileSync(0,'utf8'));
const actions=['сделай свет в зале ярче','подсветку темнее на двадцать процентов',
  'подсветку теплее','свет холоднее','телевизор громче','выключи телевизор','закрой кран',
  'кондиционер режим охлаждение','фанкойл скорость один','фанкойл режим нагрев',
  'кондиционер скорость три','телевизор пауза'].map(text=>{
  const r=parse(text,c);
  assert.strictEqual(r.status,'ready',text+JSON.stringify(r));
  const it=r.items[0];return {uid:it.id,name:it.action,args:it.args,expected:it.expected};
});
for(const t of ['открой кран','не закрой кран','свет ярче темнее','ярче на 110%',
  'фанкойл режим осушение','телевизор громче и тише','кондиционер теплее'])
  assert.equal(parse(t,c).items.length,0,t);
const lamp=c.elements.find(e=>e.type==='light');
lamp.levels.brightness=97;
assert.equal(parse('свет ярче',c).items[0].args.percent,100);
lamp.levels.brightness=100;
assert.equal(parse('свет ярче',c).items.length,0);
c.elements.push({...lamp,id:'other',levels:{brightness:20}});
c.groups=[{name:'свет',aliases:[],ids:[lamp.id,'other'],room:'hall'}];
assert.deepEqual(parse('свет темнее',c).items.map(i=>i.args.percent),[90,10]);
delete lamp.levels;
assert.equal(parse('свет темнее',c).items.length,0);
console.log(JSON.stringify(actions));
"""], input=json.dumps(catalog).encode()))
plans = [dict(revision=catalog['revision'], actions=[item]) for item in items]
pending = [commands('home', plan)[0] for plan in plans]
assert [(topic, payload) for _, topic, payload in pending] == [
    (f"/devices/{device}/controls/{control}/on", value)
    for device, control, value in [
        ("led", "B", "55"), ("led", "B", "25"), ("led", "T", "3620"), ("led", "T", "4380"),
        ("screen", "vol_up", "1"), ("screen", "power", "0"), ("water", "tap", "1"),
        ("cool", "mode", "cool"), ("fc", "fan", "3"), ("fc", "mode", "1"),
        ("cool", "fan_mode", "high"), ("screen", "play_pause", "1")
    ]
], pending
state.on_message("led/B", "60")
try:
    commands("home", plans[0])
except LookupError:
    pass
else:
    raise AssertionError("changed brightness accepted")
assert not sent
print("Voice devices OK")
