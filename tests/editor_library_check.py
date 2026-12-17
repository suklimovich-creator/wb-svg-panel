"""Shared binding, independent copies and publication/rollback regressions."""
from pathlib import Path
import tempfile
from fixtures import env

env.setup(Path(__file__).parent / 'fixtures/editor/managed.yaml', freeze_time=False)
from wbpanel.config import Config
from wbpanel.editor_service import EditorService, EditorError
from wbpanel.editor_model import tile_lists, placement_id
from wbpanel.registry import writable_of
from wbpanel.state import state as mqtt_state
from wbpanel.web_screen import screen_layout


def reject(call):
    try:
        call()
    except EditorError:
        return
    raise AssertionError('operation should fail')


def run(root, schema):
    root.mkdir()
    path = root / 'config.yaml'
    path.write_text('schema: %s\ninteractive: true\nelements: !include elements.yaml\npanels: !include panels.yaml\nscreens: {desk: a}\n' % schema)
    (root / 'elements.yaml').write_text('lamp: {type: switch, channel: dev/old, w: 1}\n')
    tile = '{element: lamp}' if schema == 2 else '{id: switch-001, type: switch, channel: dev/old}'
    second = '{element: lamp}' if schema == 2 else '{id: switch-002, type: switch, channel: dev/old}'
    (root / 'tiles.yaml').write_text('- ' + tile + '\n')
    (root / 'btiles.yaml').write_text('- ' + second + '\n')
    (root / 'bsections.yaml').write_text('- title: B\n  tiles: !include btiles.yaml\n')
    (root / 'panels.yaml').write_text('a:\n  title: A\n  tiles: !include tiles.yaml\nb:\n  sections: !include bsections.yaml\nsummary:\n  sections: [{from: [a, b]}]\n')
    originals = {p: p.read_bytes() for p in root.glob('*.yaml')}
    service = EditorService(path)
    model = service.create()
    key = model['draft_id']
    base = model['base_revision']
    first_id = model['panels'][0]['sections'][0]['tiles'][0]['id']

    def edit(op, panel='a', section=None, **fields):
        nonlocal model
        model = service.operation(key, model['draft_version'], dict(op=op, panel=panel, section=section, **fields))
        return service.get(key).candidate

    remove = dict(op='remove_element', element='lamp')
    if schema == 2:
        reject(lambda: service.operation(key, model['draft_version'], remove))
    else:
        model = service.operation(key, model['draft_version'], remove)
        assert not model['library']
        assert service.diff(key)['affected_panels'] == []
    c = edit('update_instance', id=first_id, fields={'w': 2})
    assert c.panels['a']['tiles'][0]['w'] == 2
    assert c.panels['b']['sections'][0]['tiles'][0].get('w', 1) == 1
    c = edit('update_binding', id=first_id, fields={'channel': 'dev/new'})
    assert c.panels['a']['tiles'][0]['channel'] == 'dev/new'
    assert c.panels['b']['sections'][0]['tiles'][0]['channel'] == ('dev/new' if schema == 2 else 'dev/old')
    assert 'dev/new' in c.used_channels()
    c = edit('update_binding', id=first_id, fields={'command_topic': '/test/relay/set'})
    assert '/test/relay/set' in writable_of(c.panels['a']['tiles'][0], mqtt_state)
    c = edit('update_binding', id=first_id, fields={'command_topic': ''})
    assert '/devices/dev/controls/new/on' in writable_of(c.panels['a']['tiles'][0], mqtt_state)
    assert service.diff(key)['affected_panels'] == (['a', 'b', 'summary'] if schema == 2 else ['a', 'summary'])
    before_version = model['draft_version']
    reject(lambda: service.operation(key, 0, dict(op='copy_panel', panel='a', section=None, new_panel='stale', title='Stale')))
    reject(lambda: edit('update_binding', id=first_id, fields={'w': 3}))
    reject(lambda: edit('update_binding', panel='b', section=0, id=first_id, fields={'channel': 'dev/no'}))
    reject(lambda: edit('update_binding', id=first_id, fields={'channel': 'dev/+'}))
    assert service.get(key).version == before_version
    c = edit('copy_panel', new_panel='a-copy', title='Copy')
    assert c.get('screens') == {'desk': 'a'}
    copy_id = next(p for p in model['panels'] if p['id'] == 'a-copy')['sections'][0]['tiles'][0]['id']
    assert copy_id != first_id
    c = edit('update_instance', panel='a-copy', id=copy_id, fields={'w': 3})
    assert c.panels['a']['tiles'][0]['w'] == 2
    assert c.panels['a-copy']['tiles'][0]['w'] == 3
    c = edit('copy_section', panel='b', section=0, title='B copy')
    sections = next(p for p in model['panels'] if p['id'] == 'b')['sections']
    assert len(sections) == 2 and sections[0]['tiles'][0]['id'] != sections[1]['tiles'][0]['id']
    copy_section_id = sections[1]['tiles'][0]['id']
    c = edit('update_instance', panel='b', section=1, id=copy_section_id, fields={'h': 2})
    assert c.panels['b']['sections'][0]['tiles'][0].get('h', 1) == 1
    c = edit('copy_panel', panel='b', new_panel='b-copy', title='B copy')
    c = edit('copy_section', panel='summary', section=0, title='Referenced copy')
    assert c.panels['summary']['sections'][1]['from'] == ['a', 'b']
    ids = [placement_id(p[1], t, p[3] if len(p) == 5 else None) for p, _, ts in tile_lists(c.documents.data['panels']) for t in ts]
    assert len(set(ids)) == len(ids)
    if schema == 3:
        assert c.get('last_tile_ids')['switch'] == max(ids)
    reject(lambda: edit('copy_panel', new_panel='a', title='Collision'))
    reject(lambda: edit('copy_section', panel='b', section=77, title='Missing'))
    service.diff(key)
    # No file changes until publication; target rendering works with candidate.
    assert all(p.read_bytes() == data for p, data in originals.items())
    layout = screen_layout('a-copy', c)
    revision = service.publish(key, model['draft_version'])
    published = Config(path, strict=True)
    assert ('lamp' in published.documents.data['elements']) == (schema == 2)
    assert screen_layout('a-copy', published) == layout
    assert published.panels['a-copy']['tiles'][0]['w'] == 3
    service.rollback(base, revision['id'])
    assert all(p.read_bytes() == data for p, data in originals.items())


def affected_element_properties(root, schema):
    """Shared property edits report direct, transitive and screensaver consumers."""
    root.mkdir()
    path = root / 'config.yaml'
    reference = '{element: lamp}' if schema == 2 else '{id: ref-a, element: lamp}'
    other = reference if schema == 2 else '{id: local-b, type: switch, channel: dev/local}'
    path.write_text('''schema: %s
elements:
  lamp: {type: switch, channel: dev/old}
panels:
  a: {tiles: [%s]}
  b: {tiles: [%s]}
  summary: {sections: [{from: [a, b]}]}
  saver: {tiles: [], screensaver: {panel: a}}
''' % (schema, reference, other))
    service = EditorService(path)
    model = service.create()
    key = model['draft_id']
    expected = ['a', 'b', 'saver', 'summary'] if schema == 2 else ['a', 'saver', 'summary']

    model = service.operation(key, model['draft_version'], dict(
        op='update_element', element='lamp', fields={'title': 'Shared'}))
    candidate = service.get(key).candidate
    assert candidate.panels['a']['tiles'][0]['title'] == 'Shared'
    assert candidate.panels['b']['tiles'][0].get('title') == ('Shared' if schema == 2 else None)
    assert service.diff(key)['affected_panels'] == expected

    ident = next(p for p in model['panels'] if p['id'] == 'a')['sections'][0]['tiles'][0]['id']
    model = service.operation(key, model['draft_version'], dict(
        op='update_binding', panel='a', section=None, id=ident, fields={'channel': 'dev/new'}))
    assert service.diff(key)['affected_panels'] == expected


def protected(root):
    root.mkdir()
    path = root / 'config.yaml'
    path.write_text('''schema: 2
elements:
  lamp: {type: switch, channel: !secret private}
  alias: {type: switch, channel: dev/alias}
panels:
  a: {tiles: [{element: lamp}]}
  b: {tiles: [{element: lamp}]}
''')
    (root / 'secrets.yaml').write_text('private: dev/PRIVATE-SENTINEL\n')
    service = EditorService(path)
    model = service.create()
    assert 'PRIVATE-SENTINEL' not in str(model)
    key = model['draft_id']
    ident = model['panels'][0]['sections'][0]['tiles'][0]['id']
    service.operation(key, 0, dict(op='update_binding', panel='a', section=None, id=ident, fields={'command_topic': '/custom/set'}))
    candidate = service.get(key).candidate
    assert '!secret private' in candidate.documents.files[path].decode()
    assert 'PRIVATE-SENTINEL' not in str(service.diff(key))
    # Separate elements sharing one physical include must not be silently edited.
    other = root / 'other'; other.mkdir()
    (other / 'common.yaml').write_text('type: switch\nchannel: dev/old\n')
    (other / 'config.yaml').write_text('schema: 2\nelements:\n  one: !include common.yaml\n  two: !include common.yaml\npanels:\n  a: {tiles: [{element: one}, {element: two}]}\n')
    service = EditorService(other / 'config.yaml'); model = service.create()
    ident = model['panels'][0]['sections'][0]['tiles'][0]['id']
    reject(lambda: service.operation(model['draft_id'], 0, dict(op='update_binding', panel='a', section=None, id=ident, fields={'channel': 'dev/new'})))
    assert service.get(model['draft_id']).version == 0


def library_properties(root):
    from wbpanel import web, web_editor
    root.mkdir()
    path = root / 'config.yaml'
    original = """schema: 2
elements:
  clock: {type: clock, device: !secret weather_name}
  forecast: {type: forecast}
  reading: {type: value, channel: dev/temperature}
panels: {home: {tiles: [{element: reading, w: 2}]}}
"""
    path.write_text(original)
    (root / 'secrets.yaml').write_text('weather_name: PRIVATE-WEATHER')
    service = EditorService(path)
    model = service.create()
    key, base = model['draft_id'], model['base_revision']
    assert 'PRIVATE-WEATHER' not in str(model)
    web.config = Config(path)
    web_editor.service = service
    for name, fields in [('clock', {'view': 'clock_weather', 'w': 1.5, 'h': 1.5}),
                         ('forecast', {'hours': 8}), ('reading', {'unit': '°C', 'w': 1})]:
        model = service.operation(key, model['draft_version'], dict(op='update_element', element=name, fields=fields))
        response = web.app.test_client().get('/api/editor/drafts/%s/element.svg?element=%s' % (key, name))
        assert response.status_code == 200 and b'<svg' in response.data, response.data
        assert b'PRIVATE-WEATHER' not in response.data
    reject(lambda: service.operation(key, model['draft_version'], dict(op='update_element', element='clock', fields={'device': 'other'})))
    assert service.get(key).candidate.panels['home']['tiles'][0]['w'] == 2
    service.diff(key)
    revision = service.publish(key, model['draft_version'])
    assert '!secret' in path.read_text()
    service.rollback(base, revision['id'])
    assert path.read_text() == original


def all_properties(root):
    import yaml
    from wbpanel import web, web_editor
    from wbpanel.registry import REGISTRY

    edits = {
        'switch': {'invert': False}, 'scene': {'command_on': 'true'},
        'scenes': {'items': [{'channel': 'dev/scene', 'level': 0.5}]},
        'light': {'command_topic_brightness': '/dev/light/set'}, 'dimmer': {'channel_brightness': 'dev/level'},
        'curtain': {'inverted': True}, 'roller': {'location': {'lat': 55, 'lon': 37}},
        'thermostat': {'step': 0.5}, 'ac': {'device': 'ac-test'}, 'valve': {'water': 'hot'},
        'fancoil': {'modes': {'0': 'Авто'}}, 'tv': {'apps': ['app_tv']},
        'header': {'status': [{'channel': 'dev/test'}]}, 'camera': {'camera': 'door'},
        'link': {'panel': 'home'}, 'list': {'font': 15}, 'agenda': {'calendars': ['family']},
        'today': {'list': 'tasks'}, 'leak': {'sensors': ['bath']},
        'chart': {'series': [{'channel': 'dev/temp', 'digits': 1, 'thresholds': [{'above': 20}]}]},
        'clock': {'view': 'clock'}, 'forecast': {'time_labels': False}, 'value': {'digits': 0},
    }
    assert edits.keys() == REGISTRY.keys()
    root.mkdir()
    path = root / 'config.yaml'
    path.write_text('schema: 2\nelements: !include elements.yaml\npanels: {home: {tiles: []}}\n')
    source = root / 'elements.yaml'
    edits["switch"].update(room="hall", aliases=["Люстра", "Свет"])
    original = yaml.safe_dump({kind: {'type': kind} for kind in edits}) + (
        'private: {type: chart, series: [{channel: !secret nested}]}\n'
        'external: {type: scenes, items: [!include scene.yaml]}\n')
    source.write_text(original)
    (root / 'secrets.yaml').write_text('nested: dev/PRIVATE-TEST')
    (root / 'scene.yaml').write_text('channel: dev/scene')
    service = EditorService(path)
    web.config = Config(path)
    web_editor.service = service
    model = service.create()
    key, base = model['draft_id'], model['base_revision']
    client = web.app.test_client()
    for name, fields in edits.items():
        model = service.operation(key, model['draft_version'], dict(op='update_element', element=name, fields=fields))
        item = next(e for e in model['library'] if e['id'] == name)
        values = {f['key']: f['value'] for f in item['properties']}
        assert all(values[k] == v for k, v in fields.items()), name
        response = client.get('/api/editor/drafts/%s/element.svg?element=%s' % (key, name))
        assert response.status_code == 200 and b'<svg' in response.data, name
    for name, fields in [('private', {'series': []}), ('external', {'items': []}),
                         ("switch", {"aliases": [1]}),
                         ('switch', {'invert': 'false'}), ('light', {'command_topic': 'dev/#'}),
                         ('thermostat', {'step': 0}), ('chart', {'series': ['bad']}),
                         ('scenes', {'items': [{'channel': 'dev/x', 'level': 'bad'}]}),
                         ('fancoil', {'modes': {'dev/PRIVATE-TEST': 'alarm'}})]:
        reject(lambda: service.operation(key, model['draft_version'], dict(op='update_element', element=name, fields=fields)))
    assert 'PRIVATE-TEST' not in str(model)
    assert source.read_text() == original
    service.diff(key)
    revision = service.publish(key, model['draft_version'])
    assert Config(path).documents.data['elements']['chart']['series'] == edits['chart']['series']
    service.rollback(base, revision['id'])
    assert source.read_text() == original


def creation(root, schema, missing=False):
    root.mkdir()
    path = root / 'config.yaml'
    path.write_text('schema: %s\nelements: !include elements.yaml\npanels: {a: {tiles: []}}\n' % schema)
    source = root / 'elements.yaml'
    source.write_text('{}\n')
    if missing:
        path.write_text('schema: 3\npanels: {a: {tiles: []}}\n')
    service = EditorService(path)
    model = service.create()
    key, base = model['draft_id'], model['base_revision']
    def op(**data):
        nonlocal model
        model = service.operation(key, model['draft_version'], data)
    op(op='create_element', element='lamp', type='switch')
    assert model['library'][0]['type'] == 'switch'
    for element, kind in [('lamp', 'switch'), ('../bad', 'switch'), ('bad', 'unknown')]:
        reject(lambda: service.operation(key, model['draft_version'],
            dict(op='create_element', element=element, type=kind)))
    op(op='update_element', element='lamp', fields={'source': 'raw', 'channel': 'home/lamp', 'command_topic': 'home/lamp/set'})
    op(op='add_instance', panel='a', section=None, element='lamp')
    tile = model['panels'][0]['sections'][0]['tiles'][0]
    op(op='update_binding', panel='a', section=None, id=tile['id'],
       fields={'source': 'spruthub', 'service': 'bridge/accessories/1/2', 'channel': 'home/override'})
    assert 'home/lamp/set' in writable_of(service.get(key).candidate.panels['a']['tiles'][0], mqtt_state)
    assert source.read_text() == '{}\n'
    service.diff(key)
    revision = service.publish(key, model['draft_version'])
    assert 'lamp' in Config(path).documents.data['elements']
    service.rollback(base, revision['id'])
    assert source.read_text() == '{}\n'


def topic_catalog(root):
    root.mkdir()
    path = root / 'config.yaml'
    path.write_text('schema: 2\nrooms: {hall: Холл}\nelements:\n  lamp: {type: switch, room: hall, channel: "${sprut_id}/accessories/1/2/3", command_on: "true", command_off: "false"}\npanels: {a: {tiles: [{element: lamp}]}}\n')
    (root / 'secrets.yaml').write_text('sprut_id: PRIVATE-BRIDGE\nother_key: PRIVATE-PASSWORD\n')
    service = EditorService(path)
    model = service.create()
    key, base = model['draft_id'], model['base_revision']
    mqtt_state.values['PRIVATE-BRIDGE/accessories/9/2/3'] = 'true'
    mqtt_state.values['PRIVATE-BRIDGE/accessories/1/2/3'] = 'true'
    mqtt_state.values['new/untyped'] = '42'
    mqtt_state.meta['new/untyped'] = {'title': 'Unused sensor', 'units': 'C'}
    mqtt_state.values['password/topic'] = 'PRIVATE-PASSWORD'
    catalog = service.topics(key)
    assert next(r for r in catalog['channels'] if r['channel'].endswith('/1/2/3'))['rooms'] == ['hall', 'Холл']
    assert 'PRIVATE-BRIDGE' not in str(catalog) and 'PRIVATE-PASSWORD' not in str(catalog)
    assert any(r['channel'] == '${sprut_id}/accessories/9/2/3' for r in catalog['channels'])
    assert any(r['channel'] == 'new/untyped' for r in catalog['channels'])
    field = next(f for f in model['library'][0]['properties'] if f['key'] == 'channel')
    assert not field['protected'] and field['value'].startswith('${sprut_id}')
    model = service.operation(key, model['draft_version'], dict(op='update_element', element='lamp', fields={'channel': '${sprut_id}/accessories/9/2/3'}))
    assert 'PRIVATE-BRIDGE' not in str(model)
    reject(lambda: service.operation(key, model['draft_version'], dict(op='update_element', element='lamp', fields={'channel': '${other_key}/anything'})))
    service.diff(key)
    revision = service.publish(key, model['draft_version'])
    assert '${sprut_id}/accessories/9/2/3' in path.read_text()
    assert 'PRIVATE-BRIDGE/accessories/9/2/3' == Config(path).panels['a']['tiles'][0]['channel']
    service.rollback(base, revision['id'])
    assert '${sprut_id}/accessories/1/2/3' in path.read_text()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    topic_catalog(root / 'catalog')
    for schema in (2, 3):
        creation(root / ('creation-%s' % schema), schema)
        run(root / str(schema), schema)
        affected_element_properties(root / ('affected-%s' % schema), schema)
    creation(root / 'missing-library', 3, missing=True)
    protected(root / 'protected')
    library_properties(root / 'properties')
    all_properties(root / 'all')
print('editor library: properties, affected panels, shared/local bindings, copies, includes, secrets, conflicts, publish and rollback OK')
