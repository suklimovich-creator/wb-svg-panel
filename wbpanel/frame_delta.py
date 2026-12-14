"""Индексы блоков SVG для V2. Кэш хранит только отпечатки, без данных панели."""
from collections import OrderedDict
from hashlib import sha256
import json
from threading import Lock

_frames = OrderedDict()
_lock = Lock()
MARK = '<g data-art="'


def encode(body, base, headers):
    if not body or len(body) > 2000000:
        return None
    blocks = body.split(MARK)
    if len(blocks) > 512:
        return None
    fingerprints = [sha256(block.encode()).digest() for block in blocks]
    key = sha256(b"".join(fingerprints)).hexdigest()[:32]
    headers["X-Panel-Frame"] = key
    with _lock:
        previous = _frames.get(base)
        _frames[key] = {digest: i for i, digest in enumerate(fingerprints)}
        _frames.move_to_end(key)
        if len(_frames) > 32:
            _frames.popitem(last=False)
    if not previous:
        return None
    patch = [previous.get(digest, block) for digest, block in zip(fingerprints, blocks)]
    if sum(len(x) for x in patch if isinstance(x, str)) > len(body) * 0.65:
        return None
    packed = json.dumps(patch, ensure_ascii=False, separators=(",", ":"))
    if len(packed) >= len(body):
        return None
    headers["X-Panel-Delta"] = base
    return packed
