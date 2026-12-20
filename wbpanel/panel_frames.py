"""Private wire format for the V2 page. Only digests survive the request."""
import hashlib
import html
import json
import re
import secrets
import threading
from collections import OrderedDict

_BOOT = secrets.token_hex(8)
_LOCK = threading.Lock()
_BASES = OrderedDict()
_TILE = re.compile(r"""(<g data-art="[^>]* data-local="1") data-v2json='([^']*)'>""")
_MAIN = '<g data-main="1"'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def encode(svg, name, view, headers, base, config_version):
    """Split the shared chrome from models, keyed by placement, never by device."""
    at = svg.index(_MAIN)
    parts, order, models, hashes = [], [], {}, {}
    for match in _TILE.finditer(svg, at):
        model = json.loads(html.unescape(match[2]))
        key = model["slot"]
        if key in models or not re.fullmatch("t[0-9]+", key):
            raise ValueError("duplicate or invalid slot")
        parts.append(svg[at:match.start()])
        at = match.end()
        order.append(key)
        models[key] = [match[1], model]
        hashes[key] = digest(match[0])
    parts.append(svg[at:])
    mark = headers.get("X-Panel-Head")
    session = digest(repr((_BOOT, name, config_version)))
    revision = digest(repr((session, view, mark, order)))
    layout = digest(json.dumps(parts, ensure_ascii=False))
    height = headers.get("X-Panel-Height")
    frame = digest(repr((revision, layout, hashes, height)))
    with _LOCK:
        old = _BASES.get(base)
        _BASES[frame] = (revision, layout, hashes)
        _BASES.move_to_end(frame)
        if len(_BASES) > 48:
            _BASES.popitem(last=False)
    if not old or old[0] != revision or not headers.get("X-Panel-Lean"):
        old = None
    diff = {k: v for k, v in models.items() if not old or old[2].get(k) != hashes[k]}
    changed = not old or old[1] != layout
    packet = dict(v=1, panel=name, session=session, frame=frame, revision=revision, changes=diff,
                  kind="snapshot" if not old else "keepalive" if frame == base else "update")
    if changed:
        packet.update(parts=parts, order=order)
    if old:
        packet["base"] = base
    if not headers.get("X-Panel-Lean"):
        packet["head"] = svg[:svg.index(_MAIN)]
    return json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
