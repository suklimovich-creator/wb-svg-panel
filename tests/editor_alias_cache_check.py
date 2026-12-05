"""Large shared-prefix lookup must scan each document snapshot only once."""
from pathlib import Path
import tempfile
import time
import sys
from fixtures import env

env.setup(Path(__file__).parent / 'fixtures/editor/managed.yaml', freeze_time=False)
from wbpanel.editor_documents import Documents
from wbpanel.editor_topics import aliases, symbolic

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    path = root / 'config.yaml'
    path.write_text('schema: 2\nelements:\n' + ''.join(
        '  lamp%s: {type: switch, channel: "${bridge}/accessories/%s/13/15", command_topic: "${bridge}/accessories/%s/13/15/set"}\n' % (i, i, i)
        for i in range(150)) + 'panels: {a: {tiles: []}}\n')
    secret = root / 'secrets.yaml'
    secret.write_text('bridge: TEST-PREFIX-A\n')
    doc = Documents(path, strict=True, confined=True)
    original = doc._expand
    calls = [0]
    def counted(value, origin):
        calls[0] += 1
        return original(value, origin)
    doc._expand = counted
    start = time.perf_counter()
    for _ in range(3):
        for i in range(150):
            assert symbolic(doc, ('elements', 'lamp%s' % i, 'channel')).startswith('${bridge}')
    elapsed = time.perf_counter() - start
    print('450 lookups: %.3fs, prefix expansions: %s' % (elapsed, calls[0]))
    if '--baseline' not in sys.argv:
        assert calls[0] == 1, 'repeated scans of the same snapshot'
        try:
            aliases(doc)['${bridge}'] = 'changed'
        except TypeError:
            pass
        else:
            raise AssertionError('cached mapping must be immutable')
        secret.write_text('bridge: TEST-PREFIX-B\n')
        fresh = Documents(path, strict=True, confined=True)
        assert aliases(fresh)['${bridge}'] == 'TEST-PREFIX-B'
        assert aliases(doc)['${bridge}'] == 'TEST-PREFIX-A'
        print('snapshot isolation and cache invalidation OK')
