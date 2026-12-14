"""Раскладка V2. Браузер передаёт лишь позиции, без ID, тем и команд."""
import base64
from collections import OrderedDict
from hashlib import sha256
import json
import threading

from .geometry import cells, fixed_spot

_lock = threading.Lock()
_specs = OrderedDict()
_grids = OrderedDict()


def shape(block):
    return tuple((cells(t.get("w")), cells(t.get("h")), *(fixed_spot(t, 0) or (-1, -1)),
                  int(bool(t.get("new_row")))) for t in block)


def _put(cache, key, value):
    with _lock:
        cache[key] = value
        cache.move_to_end(key)
        if len(cache) > 32:
            cache.popitem(last=False)


def plan(panel, panels):
    from .assemble import resolve_sections
    blocks = {}
    for _, tiles, _, _ in resolve_sections(panel, panels):
        block = []
        for tile in tiles:
            if tile.get("auto_header"):
                if block:
                    blocks[shape(block)] = None
                block = []
            else:
                block.append(tile)
        if block:
            blocks[shape(block)] = None
    specs = tuple(blocks)
    if (not specs or sum(map(len, specs)) > 1024 or
            any(sum(t[1] for t in b) > 2048 for b in specs)):
        return None
    key = sha256(json.dumps(specs).encode()).hexdigest()[:20]
    _put(_specs, key, specs)
    return dict(id=key, cols=int(panel.get("cols", 4))*2, blocks=specs)


def decode(specs, cols, data):
    """Проверка границ и перекрытий однократно при регистрации сетки."""
    if len(data) != 2 * sum(map(len, specs)):
        raise ValueError()
    pos = 0
    grid = {}
    for block in specs:
        rows, placed = {}, []
        for width, h, _, _, _ in block:
            w = min(width, cols)
            code = data[pos] * 256 + data[pos+1]
            pos += 2
            y, x = divmod(code, 32)
            if x+w > cols or y+h > 2048:
                raise ValueError()
            mask = ((1 << w)-1) << x
            for row in range(y, y+h):
                if rows.get(row, 0) & mask:
                    raise ValueError()
                rows[row] = rows.get(row, 0) | mask
            placed.append((y, x, w, h))
        if max(rows)+1 != len(rows):
            raise ValueError()
        grid[block] = (placed, len(rows))
    return grid


def receive(header, cols):
    if not header or len(header) > 3000 or not 1 <= cols <= 24:
        return None, None
    if header.startswith("@"):
        with _lock:
            hit = _grids.get((cols, header))
            if hit:
                _grids.move_to_end((cols, header))
                return header, hit
        return None, None
    key, _, encoded = header.partition(".")
    with _lock:
        specs = _specs.get(key)
    if not specs:
        return None, None
    try:
        grid = decode(specs, cols, base64.b64decode(encoded, validate=True))
    except ValueError:
        return None, None
    ref = "@" + sha256(header.encode()).hexdigest()[:24]
    _put(_grids, (cols, ref), grid)
    return ref, grid


def positions(block, grid):
    entry = grid.get(shape(block)) if grid else None
    if entry:
        coords, rows = entry
        return [(tile, *p) for tile, p in zip(block, coords)], rows
    return None
