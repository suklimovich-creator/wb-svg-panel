"""Plan confirmation never changes files or sends commands."""
from pathlib import Path
from fixtures import env

web, _, cfg, sent = env.setup()
path = Path(cfg.path)
source = """schema: 4
rooms: {a: A}
elements:
  x: {type: switch, channel: private/K, title: X, template: classic}
  y: {type: switch, channel: private/K, title: Y, w: 2}
  a1: {type: thermostat, channel_target: private/T, channel_current: private/V}
  a2: {type: thermostat, channel_target: private/T, channel_current: private/W}
  wet: {type: leak, sensors: [s1]}
  other: {type: leak, sensors: [s2]}
water:
  modules: {main: {reset: private/reset}}
  sensors:
    s1: {channel: private/S, module: main, closes: [v]}
    s2: {channel: private/U, module: main}
  valves: {v: {channel: private/V1}}
panels:
  home:
    room: a
    tiles: [{element: x}, {element: a1}, {element: a2}, {element: wet}, {element: other}]
    chips: [{element: x}]
  tablet: {tiles: [{element: y}]}
"""
path.write_text(source)
client = web.app.test_client()
def post(data=None, code=200):
    response = client.post('/api/diagnostics/duplicates', json=data, headers={'X-WB-Editor':'1'})
    assert response.status_code == code, response.data
    assert b'private/' not in response.data
    return response.json

plan = post()['plan']
groups = plan["groups"]
def index(key):
    return next(i for i, g in enumerate(groups) if key in g["ids"])
assert "roles" in groups[index('a1')]["reasons"]
assert 'composite' in groups[index('wet')]["reasons"]
assert next(w for w in plan["water"] if w["id"]=="wet")["valves"] == 1
select = dict(index=index("x"), primary="x", room="a")
def choose(*items):
    return dict(revision=plan["revision"], groups=items)
result = post(choose(select))
assert result["dry_run"] and result["changes"][0]["mapping"] == [dict(old="y",new="x")]
assert result["changes"][0]["preserve"] == ["template","title","w"]
assert result["changes"][0]["usage"][0]["chips"] == 1
post(choose(select,select),422)
post(choose(dict(select, index=index("wet"), primary="wet")),422)
post(choose(dict(select,room="missing")),422)
assert path.read_text()==source and not sent
path.write_text(source+"\n# updated")
post(choose(select),409)
print('OK merge plan')
