"""MQTT catalog and symbolic prefixes already used by topic bindings."""
import re
import yaml
from types import MappingProxyType

TOKEN = re.compile(r'^\$\{([A-Za-z_][A-Za-z0-9_]*)\}(?=/|$)')

def topic_key(key):
    return isinstance(key, str) and (key.startswith(('channel', 'command_topic')) or key in ('service', 'value_channel', 'air'))

def aliases(doc):
    # Documents is a resolved snapshot. Every draft operation creates a fresh
    # instance, so this cache cannot leak aliases across revisions or projects.
    cached = getattr(doc, '_editor_topic_aliases', None)
    if cached is not None:
        return cached
    result = {}
    seen = set()
    for path, node in doc.nodes.items():
        if not path or not topic_key(path[-1]) or not isinstance(node, yaml.ScalarNode) or node.tag != 'tag:yaml.org,2002:str':
            continue
        match = TOKEN.match(node.value)
        if match and path in doc.origins:
            reference = match.group(0)
            if reference in seen:
                continue
            seen.add(reference)
            value = doc._expand(reference, doc.origins[path])
            if isinstance(value, str) and value and '${' not in value:
                result[reference] = value
    doc._editor_topic_aliases = MappingProxyType(result)
    return doc._editor_topic_aliases

def expand(value, mapping):
    if not isinstance(value, str) or '${' not in value:
        return value
    match = TOKEN.match(value)
    if not match or match.group(0) not in mapping or '${' in value[match.end():]:
        from .editor_operations import OperationError
        raise OperationError('Допустим только префикс ${имя}, уже используемый в привязках проекта')
    return mapping[match.group(0)] + value[match.end():]

def display(value, mapping, policy):
    if not isinstance(value, str):
        return value
    for reference, prefix in sorted(mapping.items(), key=lambda row: -len(row[1])):
        if value == prefix or value.startswith(prefix + '/'):
            value = reference + value[len(prefix):]
            break
    return None if policy.contains(value) else value

def symbolic(doc, path):
    node = doc.nodes.get(path)
    if isinstance(node, yaml.ScalarNode) and node.tag == 'tag:yaml.org,2002:str' and TOKEN.match(node.value):
        try:
            expand(node.value, aliases(doc))
            return node.value
        except ValueError:
            pass
    return None

def room_index(config, policy):
    from .editor_model import tile_lists
    from .registry import channels_of
    from .catalog import field
    from .state import state
    doc = config.documents
    rooms = config.get('rooms') or {}
    result = {}
    def add(conf, path):
        room = field(doc, path + ('room',), conf.get('room'))
        if config.get('schema') == 4:
            room = doc.room_bindings[path].room
        if not room or policy.contains(room):
            return
        title = field(doc, ('rooms', room), rooms.get(room)) if isinstance(rooms, dict) else None
        names = {room}
        if config.get('schema') == 4 and isinstance(rooms[room], dict):
            spec = rooms[room]
            title = field(doc, ('rooms', room, 'title'), spec['title'])
            for i, alias in enumerate(spec.get('aliases', [])):
                label = field(doc, ('rooms', room, 'aliases', i), alias)
                if label and not policy.contains(label):
                    names.add(label)
        if title and not policy.contains(title):
            names.add(title)
        for channel in channels_of(conf, state):
            result.setdefault(channel, set()).update(names)
    for name, conf in (doc.data.get('elements') or {}).items():
        add(conf, ('elements', name))
    for path, _, tiles in tile_lists(config.panels, legacy=True):
        for i, conf in enumerate(tiles):
            loc = path + (i,)
            raw = doc.data_at(loc)
            if 'element' not in raw:
                add(conf, loc)
    return result


def catalog(config, policy):
    from .state import state, SPRUT_CHARACTERISTIC
    from . import web
    mapping = aliases(config.documents)
    rooms = room_index(config, policy)
    with state.lock:
        values, metas = dict(state.values), {k: dict(v) for k, v in state.meta.items()}
    logged = web.history.channels_with_history() if web.history else {}
    rows = []
    for key in sorted(set(values) | set(metas)):
        path = display(key, mapping, policy)
        if path is None or len(path) > 512 or any(c in path for c in '#+\r\n'):
            continue
        meta = metas.get(key, {})
        sprut = bool(SPRUT_CHARACTERISTIC(key))
        source = 'spruthub' if sprut else 'wb' if key.count('/') == 1 and not key.startswith('/') else 'raw'
        writable = (str(meta.get('write', '')).lower() in ('true', '1') if sprut else
                    False if str(meta.get('readonly', '')).lower() in ('true', '1') else
                    True if source == 'wb' and meta.get('type') in ('switch', 'range', 'pushbutton') else None)
        command = key + '/set' if sprut and writable else '/devices/' + key.replace('/', '/controls/', 1) + '/on' if source == 'wb' and writable else ''
        def safe(value):
            text = str(value)[:256]
            return 'скрыто' if policy.contains(text) else text
        topic = '/devices/' + key.replace('/', '/controls/', 1) if source == 'wb' else key
        rows.append(dict(topic=display(topic, mapping, policy), channel=path, command_topic=display(command, mapping, policy) or '', source=source,
                         service=display(key.rsplit('/', 1)[0], mapping, policy) if sprut else '',
                         rooms=sorted(rooms.get(key, ())), device=safe(meta.get('device_title', '')),
                         type=safe(meta.get('type', '')), title=safe(meta.get('title', '')),
                         value=safe(values.get(key, '')), units=safe(meta.get('units', meta.get('unit', ''))),
                         writable=writable, history=key in logged))
    return {'channels': rows}

def expand_tree(value, mapping):
    if isinstance(value, list):
        return [expand_tree(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: expand(item, mapping) if topic_key(key) and isinstance(item, str)
                else expand_tree(item, mapping) for key, item in value.items()}
    return value
