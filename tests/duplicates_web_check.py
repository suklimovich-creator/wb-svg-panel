"""Report access, redaction and read-only behaviour on an isolated config."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / 'fixtures'))
import env
web, _, cfg, _ = env.setup()
client = web.app.test_client()
url = '/api/diagnostics/duplicates'
headers = {'X-WB-Editor': '1'}
assert client.get(url).status_code == 405
assert client.post(url).status_code == 403
assert client.post(url, headers=dict(headers, Origin='https://invalid.example')).status_code == 403
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'config.yaml'
    path.write_text('''schema: 3
elements:
  a: {type: switch, title: confidential, w: 1, channel: !secret ch}
  b: {type: switch, channel: !secret ch}
panels:
  home: {tiles: [{element: a}, {element: b}]}
''', encoding='utf8')
    path.with_name('secrets.yaml').write_text('ch: confidential/K1\n', encoding='utf8')
    files = {f:f.read_bytes() for f in path.parent.iterdir()}
    with patch.object(cfg, 'path', str(path)):
        response = client.post(url+'?show-channels=1', headers=headers)
        assert response.status_code == 200, response.data
        assert response.get_json()['summary']['duplicates'] == 1
        group = response.get_json()['groups'][0]
        assert group['differences'] == ['title', 'w']
        assert sorted(p['position'] for p in group['placements']) == [1, 2]
        assert b'confidential' not in response.data and tmp.encode() not in response.data
        assert 'no-store' in response.headers['Cache-Control']
        assert files == {f:f.read_bytes() for f in path.parent.iterdir()}
        path.write_text('invalid: [', encoding='utf8')
        assert client.post(url, headers=headers).status_code == 500
print('OK duplicates web')
