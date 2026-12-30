"""Scenes from the published catalog, synthetic broker only."""
from pathlib import Path
import json
import subprocess
from fixtures import env

web, _, cfg, sent = env.setup()
from wbpanel.voice_control import commands
from wbpanel.device_actions import dispatch

source = """schema: 4
interactive: true
rooms: {hall: Зал}
voice: {mode: panel, panels: [home], devices: ['library:modes','library:party']}
elements:
  modes:
    type: scenes
    items:
      - {id: evening, title: Вечер, channel: modes/evening}
      - {title: Гости, channel: modes/guests}
      - {id: off_all, title: Выкл. всё, channel: modes/off}
  party: {type: scene, title: Кино, channel: modes/cinema}
  hidden: {type: scene, title: Скрытая, channel: modes/private}
panels:
  home: {room: hall, tiles: [{element: modes}, {element: party}, {element: hidden}]}
"""
Path(cfg.path).write_text(source)
cfg.reload(force=True)
catalog=web.app.test_client().get('/api/voice/panels/home/catalog').json
assert 'modes/' not in str(catalog) and 'Скрытая' not in str(catalog)
items=json.loads(subprocess.check_output(['node','-e',"""
const assert=require('assert'), parse=require('./static/voice.js');
const c=JSON.parse(require('fs').readFileSync(0,'utf8'));
const actions=['сцена вечер','сцена гости','запусти сцену кино','сцена выключи все'].map(text=>{
  const r=parse(text,c);
  assert.strictEqual(r.status,'ready',text+JSON.stringify(c.elements));
  const it=r.items[0];return {uid:it.id,name:it.action,args:it.args};
});
for(const t of ['сцена скрытая','не запускай сцену вечер','сцена вечер и гости','сцена','включи вечер'])
  assert.equal(parse(t,c).items.length,0);
for(const phrase of ['сцена выкл. всё','сцена выключить всё','запусти сцену отключи все']){
  assert.equal(parse(phrase,c).items[0].args.scene,'off_all');
}
assert.equal(parse('сцена выкуп все',c).status,'ambiguous');
assert.equal(parse('выключи все',c).items.length,0);
c.elements.push({...c.elements.find(e=>e.type==='scene'),title:'Вечер',id:'extra'});
assert.equal(parse('сцена вечер',c).status,'ambiguous');
console.log(JSON.stringify(actions));
"""],input=json.dumps(catalog).encode()))
for action in items:
    dispatch(commands('home',dict(revision=catalog['revision'],actions=[action])))
assert [x[0] for x in sent]==['/devices/modes/controls/'+name+'/on' for name in ('evening','guests','cinema','off')], sent
print('Voice scenes OK')
