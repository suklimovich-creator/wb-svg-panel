"""Сравнение JS с резервным layout и проверка транспорта на реальном SVG."""
import json
from pathlib import Path
import random
import subprocess
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _, cfg, _ = env.setup("tests/fixtures/pilot.yaml")
from wbpanel import client_grid, geometry, web_live

rng = random.Random(112)
cases = []
for i in range(160):
    tiles = []
    cols = rng.randint(1, 12)*2
    for _ in range(rng.randint(1, 18)):
        t = dict(w=rng.randint(1, 7)/2, h=rng.randint(1, 5)/2, new_row=rng.random()<0.1)
        if rng.random()<0.4:
            t.update(col=rng.randint(0, cols)/2, row=rng.randint(0, 20)/2)
        tiles.append(t)
    placed, _ = geometry._layout(tiles, cols)
    cases.append((client_grid.shape(tiles), cols, [y*32+x for _,y,x,w,h in placed]))

client = web.app.test_client()
html = client.get("/pilot.html?renderer=v2").get_data(as_text=True)
controls = json.JSONDecoder().raw_decode(html.split("var CONTROLS = ", 1)[1])[0]
script = """
const fs=require('fs'),vm=require('vm');
const [cases,controls]=JSON.parse(fs.readFileSync(0,'utf8'));
const context={window:{btoa:true},btoa:s=>Buffer.from(s,'binary').toString('base64'),COLS:''};
vm.runInNewContext(fs.readFileSync('static/js/renderer.js','utf8'),context);
context.CONTROLS=controls;
for(const [tiles,cols,expected] of cases){
 const actual=context.v2Layout(tiles,cols);
 if(String(expected)!==String(actual))throw Error(JSON.stringify({tiles,cols,expected,actual}));
}
console.log(context.v2Grid().body);
"""
body = subprocess.check_output(["node", "-e", script], input=json.dumps([cases, controls]), text=True).strip()
url = "/pilot.svg?delta=1"
key = "X-Panel-Grid"
baseline = client.get(url)
with patch("wbpanel.assemble.layout", side_effect=AssertionError("server layout")):
    response = client.get(url, headers={key: body})
    assert response.data == baseline.data
    ref = response.headers[key]
    web_live._RENDERED.clear()
    assert client.get(url, headers={key: ref}).data == baseline.data
assert not client_grid.receive(body.split(".")[0]+".AAAAAAAA", 4)[0]
assert key not in client.get(url+"&cols=3", headers={key:ref}).headers
client_grid._grids.clear()
assert client.get(url, headers={key:ref}).data == baseline.data
print("OK 160 grids, byte-identical SVG, cache, overlap rejection and fallback")
