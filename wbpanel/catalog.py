"""Каталог из текущей конфигурации. Хранить между запросами нельзя."""
from urllib.parse import quote

from .assemble import resolve_sections, tile_blocks
from .panel_contract import descriptor, revision
from .capabilities import Capability
from .const import STALE_AFTER
from .editor_model import tile_lists
from .geometry import layout
from .registry import REGISTRY, resolve_type


def public(value):
    if not isinstance(value, str) or any(t in value for t in ("://", "${", "@", "/")):
        return None
    return value.strip() or None


def field(doc, path, value):
    # Скрываем также подстановки в заголовках, ссылках на библиотеку и ID.
    for i in range(len(path) + 1):
        node = doc.nodes.get(path[:i])
        if node and (node.tag == "!secret" or
                     isinstance(node.value, str) and "${" in node.value):
            return None
    return public(value)


def sources(cfg, direct=None, scene_titles=None):
    doc = cfg.documents
    for path, _, tiles in tile_lists(cfg.panels, legacy=True):
        for i, conf in enumerate(tiles):
            loc = path + (i,)
            raw = doc.data_at(loc)
            ref = field(doc, loc + ("element",), raw.get("element"))
            stable = field(doc, loc + ("id",), raw.get("id"))
            base = ("elements", ref) if ref else loc
            uid = None
            if ref:
                uid = "library:" + ref
            elif stable and "element" not in raw:
                uid = "inline:%s:%s" % (quote(path[1], safe=""), quote(stable, safe=""))
            original = doc.data_at(base)
            if cfg.get("schema") == 4:
                binding = doc.room_bindings.get(base)
                room = binding.room if binding else None
                if direct is not None:
                    direct[id(conf)] = (path[1], binding)
            else:
                room = field(doc, base + ("room",), original.get("room"))
            aliases = original.get("aliases", [])
            aliases = [field(doc, base + ("aliases", j), v)
                       for j, v in enumerate(aliases)] if isinstance(aliases, list) else []
            title = field(doc, base + ("title",), original.get("title"))
            shown = field(doc, loc + ("title",), raw["title"]) if "title" in raw else title
            unit = field(doc, base + ("unit",), original.get("unit"))
            scenes = []
            if conf.get("type") == "scenes":
                for j, item in enumerate(conf.get("items") or []):
                    if not isinstance(item, dict) or not item.get("channel"):
                        continue
                    key = "id" if item.get("id") else "title"
                    label = field(doc, base + ("items", j, key), item.get(key))
                    if label:
                        scenes.append((label, item))
                        if scene_titles is not None:
                            caption = field(doc, base + ("items", j, "title"), item.get("title"))
                            scene_titles.setdefault(id(conf), {})[label] = caption or label
            yield id(conf), (uid, title, shown, room, list(filter(None, aliases)), unit, scenes)


def writable_placements(cfg):
    """IDs of directly interactive placements. An import cannot unlock its source."""
    if cfg.get("schema") != 4:
        return None
    return {id(tile) for path, panel, tiles in tile_lists(cfg.panels, legacy=True)
            if panel.get("interactive", cfg.get("interactive", False)) is True
            for tile in tiles}


class Catalog:
    def __init__(self, cfg, state, allowed, *, local=False):
        self.cfg, self.state, self.allowed = cfg, state, allowed
        direct = {} if cfg.get("schema") == 4 and not local else None
        self.scene_titles = {}
        self.source = dict(sources(cfg, direct, self.scene_titles))
        self.writable = writable_placements(cfg)
        self.items, self.targets, self.diagnostics = {}, {}, []
        self.services = {}
        reported = set()
        fingerprints = {}
        for panel, definition in cfg.panels.items():
            interactive = definition.get("interactive", cfg.get("interactive", False)) is True
            for _, tiles, _, _ in resolve_sections(definition, cfg.panels):
                for conf in tiles:
                    if conf.get("auto_header"):
                        continue
                    # An imported section cannot grant additional remote access.
                    if direct is not None and direct[id(conf)][0] != panel:
                        continue
                    uid, title, _, room, aliases, _, _ = self.source[id(conf)]
                    cap = self.capability(conf, definition)
                    if not cap:
                        continue
                    if not uid:
                        self.diagnostics.append({"panel": panel, "reason": "missing_id"})
                        continue
                    if direct is not None and not room:
                        if uid not in reported:
                            binding = direct[id(conf)][1]
                            self.diagnostics.append(dict(panel=panel, id=uid, reason=binding.issue,
                                                         rooms=list(binding.candidates)))
                            reported.add(uid)
                        continue
                    signature = (cap.meta.KIND, sorted((r, b.key, b.command) for r, b in cap.bound.items()),
                                 {k: v for k, v in conf.items() if k not in ("title", "w", "h") and not (cfg.get("schema") == 4 and k in ("icon", "template"))})
                    entry = self.items.setdefault(uid, dict(id=uid, type=cap.meta.KIND, title=title,
                        aliases=aliases, room=room, panels=[], state=cap.read(), actions={}))
                    if hasattr(cap, "reads"):
                        self.services[uid] = cap
                        entry["reads"] = cap.reads
                    if panel not in entry["panels"]:
                        entry["panels"].append(panel)
                    if fingerprints.setdefault(uid, signature) != signature:
                        entry.update(conflict=True, actions={}, state={}, reads=[])
                        self.targets.pop(uid, None)
                    if entry.get("conflict"):
                        entry["reads"] = []
                    if interactive and not entry.get("conflict") and (
                            self.writable is None or id(conf) in self.writable):
                        entry["actions"] = cap.actions(allowed)
                        if uid not in self.services:
                            self.targets[uid] = cap

        if direct is not None:
            self._chip_readings(reported)

    def _chip_readings(self, reported):
        """A chip can display a device without granting a new write permission."""
        doc = self.cfg.documents
        for path, key in doc.chip_elements.items():
            name = field(doc, path + ("element",), key)
            if not name:
                continue
            uid, panel = "library:" + name, path[1]
            base = ("elements", key)
            binding = doc.room_bindings[base]
            if not binding.room:
                if uid not in reported:
                    self.diagnostics.append(dict(panel=panel, id=uid, reason=binding.issue,
                                                 rooms=list(binding.candidates)))
                    reported.add(uid)
                continue
            if uid not in self.items:
                conf = self.cfg.get("elements")[key]
                cap = self.capability(conf, self.cfg.panels[panel])
                if not cap:
                    continue
                self.items[uid] = dict(id=uid, type=cap.meta.KIND, room=binding.room,
                    title=field(doc, base + ("title",), conf.get("title")), aliases=[],
                    panels=[], actions={}, state=cap.read())
            if panel not in self.items[uid]["panels"]:
                self.items[uid]["panels"].append(panel)

    def capability(self, conf, panel):
        cls = REGISTRY.get(resolve_type(conf, self.state))
        if cls and getattr(cls.element.metadata, "SERVICE_READS", ()):
            from .mcp_services import Service
            service = Service(cls.element.metadata, conf, self.state)
            if cls.element.metadata.KIND == "camera" and service.camera not in (self.cfg.get("cameras") or {}):
                return None
            return service
        if cls and hasattr(cls.element.metadata, "STATES"):
            return Capability(conf, self.state, panel.get("stale_after",
                              self.cfg.get("stale_after", STALE_AFTER)), self.source.get(id(conf), ((),))[-1])

    def export(self, *, with_groups=True):
        rooms = {}
        for key, value in (self.cfg.get("rooms") or {}).items():
            path = ("rooms", key)
            if isinstance(value, dict):
                path += ("title",)
                value = value.get("title")
            if public(key) and field(self.cfg.documents, path, value):
                rooms[key] = value
        data = dict(version=1, rooms=rooms, elements=list(self.items.values()),
                    diagnostics=self.diagnostics)
        if with_groups and self.cfg.get("schema") == 4:
            from .command_groups import directory
            data["groups"] = directory(self.cfg, rooms, self.items)
        return data

    def panel(self, name, columns=None, language=None):
        panel = self.cfg.panels[name]
        interactive = panel.get("interactive", self.cfg.get("interactive", False)) is True
        cols = int(columns or panel.get("cols", 4)) * 2
        sections = []
        doc = self.cfg.documents
        titles = {}
        for i, sec in enumerate(panel.get("sections") or []):
            if isinstance(sec, dict):
                title = field(doc, ("panels", name, "sections", i, "title"), sec.get("title"))
                if title:
                    titles[title] = title
        # /tile использует плоский порядок до раскладки, включая auto_header.
        offset = 0
        for heading, tiles, _, _ in resolve_sections(panel, self.cfg.panels):
            indices = {}
            for i, tile in enumerate(tiles):
                indices.setdefault(id(tile), []).append(offset + i)
            offset += len(tiles)
            section = []
            for block in tile_blocks(tiles):
                placed, rows = layout(block, cols)
                items = []
                for conf, y, x, w, h in placed:
                    uid, _, title, room, _, unit, _ = self.source[id(conf)]
                    cap = self.capability(conf, panel)
                    entry = self.items.get(uid, {})
                    kind = resolve_type(conf, self.state)
                    index = indices[id(conf)].pop(0)
                    items.append(dict(index=index, slot="t%d" % index, id=uid, unit=unit if unit and len(unit) <= 12 else None, type=kind if kind in REGISTRY else "unknown",
                        title=title, room=room, x=x, y=y, w=w, h=h,
                        supported=bool(cap), state=cap.read() if cap else {},
                        actions=entry.get("actions", {}) if interactive else {}))
                section.append(dict(rows=rows, tiles=items))
            sections.append(dict(title=titles.get(heading) if isinstance(heading, str) else None, blocks=section))
        result = dict(version=2, panel=name, columns=cols, sections=sections,
                    contract=descriptor(panel, self.cfg.panels, language), interactive=interactive,
                    title=field(doc, ("panels", name, "title"), panel.get("title")))
        result["revision"] = revision(result)
        return result
