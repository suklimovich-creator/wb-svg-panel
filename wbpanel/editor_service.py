"""In-process drafts over the revision store and a value-free editor model."""

from copy import copy
from dataclasses import asdict, dataclass, field, replace
import html
import json
import re
import secrets
import threading
import time
from urllib.parse import unquote

import yaml

from . import palette, yamlx
from .assemble import _from_names
from .config import Config
from .editor_documents import DocumentError, Documents, _Loader, INLINE_SCHEMAS
from .editor_model import PLACEMENT, address, resolve
from .editor_operations import OperationError, apply, list_at, validate
from .editor_revisions import Conflict, LegacyConfiguration, RevisionNotFound, RevisionStore, ValidationError
from .editor_bindings import property_model, binding_model, element_panels, affected_panels
from .editor_settings import settings_model, SECTION_FIELDS
from .registry import REGISTRY, has_pad, resolve_type


class EditorError(Exception):
    def __init__(self, code, message, status=400, **details):
        super().__init__(message)
        self.status = status
        self.body = {"error": {"code": code, "message": message, **details}}


def _secret_strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _secret_strings(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _secret_strings(item)
    elif value is not None and str(value):
        yield str(value)


_JSON_ESCAPE = re.compile(r'\\(?:u[0-9a-fA-F]{4}|["\\/bfnrt])')
_BINDINGS = re.compile(r"^(?:channel|service|topic|command)(?:_|$)|_(?:channel|topic)$")


def _decode(value):
    def json_char(match):
        return json.loads('"' + match.group() + '"')
    decoded = html.unescape(unquote(_JSON_ESCAPE.sub(json_char, value)))
    if any(0xD800 <= ord(char) <= 0xDFFF for char in decoded):
        decoded = decoded.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
    return decoded


class SecretPolicy:
    """Scrub display fields before fitting text and check the final wire format."""

    def __init__(self, config):
        docs = config.documents
        values = set()
        if docs:
            paths = docs.secret_files | {docs.root.parent / yamlx.SECRETS_NAME}
            for path in paths & docs.files.keys():
                document = yaml.load(docs.files[path], Loader=_Loader)
                values.update(_secret_strings(document))
        self.values = sorted(values, key=lambda value: (-len(value), value))

    def contains(self, value, *, svg_markup=False):
        # Numeric SVG syntax (coordinates, viewBox, colours) inevitably contains
        # individual digits. Only exempt these in verified markup after node checks.
        values = self.values if not svg_markup else [s for s in self.values if not (len(s) == 1 and s.isdigit())]
        if not values:
            return False
        space_variant = any(" " in secret for secret in values)
        while True:
            if any(secret in value for secret in values):
                return True
            if space_variant and "+" in value:
                url_form = value.replace("+", " ")
                if any(secret in url_form for secret in values):
                    return True
            decoded = _decode(value)
            if decoded == value:
                return False
            value = decoded

    def label(self, text, fallback="Скрытое значение"):
        if isinstance(text, (dict, list)) or self.contains(str(text)):
            return fallback
        return text

    def check(self, content):
        if self.contains(content):
            raise EditorError("protected_output",
                              "В данных для показа найдено значение из secrets.yaml. Проверьте ID и отображаемые поля плиток.", 422)

    def check_values(self, value):
        # DTO keys are fixed by the server. User-controlled names in these
        # DTOs are values (including element IDs), never mapping keys.
        for scalar in _secret_strings(value):
            self.check(scalar)

    def display_documents(self, docs):
        """Mask before ID generation, template expansion, formatting or SVG truncation."""
        if not docs.private_paths:
            return docs
        from copy import deepcopy
        view = copy(docs)
        view.data = deepcopy(docs.data)
        for path in docs.private_paths:
            if not path:
                raise EditorError("protected_id", "Для структуры проекта нужен открытый YAML.", 422)
            if path[0] not in ("elements", "panels", "screens", "rooms", "templates", "last_tile_ids"):
                continue
            # A placeholder cannot safely serve as a stable address or container.
            if (len(path) < 3 or path[-1] in ("id", "element", "key", "from", "type", "ref",
                                            "template", "system", "property", "panel")
                    or "from" in path or "last_tile_ids" in path):
                raise EditorError("protected_id", "Для идентификаторов и ссылок нужны открытые значения.", 422)
            parent = view.data_at(path[:-1])
            value = parent[path[-1]]
            if isinstance(value, (list, dict)):
                container = path[-2] if isinstance(path[-1], int) else path[-1]
                if container in ("sections", "tiles", "chips"):
                    raise EditorError("protected_id", "Размещения нельзя получать из секретов.", 422)
                parent[path[-1]] = type(value)()
            elif isinstance(value, str):
                parent[path[-1]] = ("preview/hidden" if _BINDINGS.search(str(path[-1]))
                                    else "Скрытое значение")
            else:
                parent[path[-1]] = None
        return view

    def rendering_config(self, config):
        def walk(value, key=""):
            if isinstance(value, dict):
                return {k: walk(v, str(k)) for k, v in value.items()}
            if isinstance(value, list):
                return [walk(v, key) for v in value]
            if isinstance(value, str) and not _BINDINGS.search(key):
                return self.label(value)
            return value

        safe = copy(config)
        safe.documents = self.display_documents(config.documents)
        if safe.documents is not config.documents:
            try:
                safe.data, safe.origins = resolve(safe.documents)
            except (ValueError, KeyError, TypeError, AttributeError):
                raise EditorError("protected_output", "Нельзя построить безопасный предпросмотр.", 422) from None
        safe.data = walk(safe.data)
        return safe


@dataclass
class Session:
    draft: object
    candidate: object = field(default=None, repr=False)
    preview_verified: bool = False
    version: int = 0
    baseline: object = field(default=None, repr=False)
    summary: object = None
    policy: object = field(default=None, repr=False)
    checked: int = -1
    closed: bool = False
    undo: list = field(default_factory=list, repr=False)
    redo: list = field(default_factory=list, repr=False)
    events: list = field(default_factory=list)
    originals: dict = field(default_factory=dict, repr=False)
    mutex: object = field(default_factory=threading.Lock)
    accessed: float = field(default_factory=time.monotonic)


class EditorService:
    def __init__(self, path):
        self.path = path
        self.sessions = {}
        self.published = {}
        self.mutex = threading.Lock()

    def store(self, *, create=False):
        return RevisionStore(self.path, create=create)

    def active(self):
        return Config(self.path, strict=True, confined=True)

    def _expire(self, now):
        for key, session in list(self.sessions.items()):
            if now - session.accessed > 3600 and session.mutex.acquire(blocking=False):
                try:
                    del self.sessions[key]
                finally:
                    session.mutex.release()

    def create(self):
        store = self.store(create=True)
        try:
            candidate, draft = store.draft_with_config(managed=True)
        except LegacyConfiguration as exc:
            raise EditorError("legacy", str(exc), 409) from None
        key = secrets.token_urlsafe(24)
        session = Session(draft, candidate=candidate, baseline=candidate, policy=SecretPolicy(candidate))
        result = self._model(key, session, candidate)
        with self.mutex:
            self._expire(time.monotonic())
            if len(self.sessions) >= 128:
                raise EditorError("draft_limit", "Достигнут предел открытых черновиков", 429)
            self.sessions[key] = session
            return result

    def get(self, key):
        with self.mutex:
            now = time.monotonic()
            self._expire(now)
            session = self.sessions.get(key)
            if session is None:
                raise EditorError("draft_unknown", "Черновик больше недоступен. Нажмите «Новый черновик».", 404)
            session.accessed = now
            return session

    def _candidate(self, session):
        if session.closed:
            raise EditorError("draft_closed", "Черновик уже опубликован", 409,
                              draft_version=session.version)
        self.store().verify_preview_base(session.draft, session.candidate.documents)
        return session.candidate, session.summary

    def topics(self, key):
        from .editor_topics import catalog
        session = self.get(key)
        with session.mutex:
            candidate, _ = self._candidate(session)
            return catalog(candidate, session.policy)

    def switch_channels(self, key):
        from .state import SPRUT_CHARACTERISTIC, state
        session = self.get(key)
        with session.mutex:
            self._candidate(session)
            policy = session.policy
        with state.lock:
            metadata = [(key, meta.get("type"), meta.get("readonly"), meta.get("read"), meta.get("write"))
                        for key, meta in state.meta.items()]
        channels = []
        for channel, kind, readonly, read, write in metadata:
            if kind == "switch" and channel.count("/") == 1 and readonly in (None, False, 0, "0", "false", ""):
                source, command = "wb", ""
            elif (kind == "On" and SPRUT_CHARACTERISTIC(channel)
                  and str(write).strip().lower() in ("true", "1")
                  and (read is None or str(read).strip().lower() in ("true", "1"))):
                source, command = "spruthub", channel + "/set"
            else:
                continue
            if (max(len(channel), len(command)) <= 512 and channel == channel.strip()
                    and not any(c in channel for c in "#+\r\n\x00")
                    and not policy.contains(channel) and not policy.contains(command)):
                channels.append(dict(channel=channel, command_topic=command, source=source))
        return {"channels": sorted(channels, key=lambda row: row["channel"])}

    def _model(self, key, session, candidate, panel_id=None):
        from .state import state

        policy = session.policy
        docs = policy.display_documents(candidate.documents)
        elements = docs.data.get("elements", {})
        inline = candidate.get("schema") in INLINE_SCHEMAS
        library = {}
        for name, value in (elements.items() if panel_id is None else []):
            kind = resolve_type(value, state)
            library[name] = {"id": name, "type": kind, "pad": has_pad(kind),
                             "title": policy.label(value.get("title") or name)}
            library[name]["properties"] = property_model(docs, name, value, policy)
            library[name]["affected_panels"] = element_panels(docs.data, name)
            if candidate.get("schema") == 4:
                from .references import dependencies, template_contract
                library[name]["template_inputs"] = template_contract(docs, name)["values"]
                _, users, rooms = dependencies(docs.data, name)
                library[name]["consumers"] = users + ["rooms." + room for room in rooms]
                library[name]["readings"] = [
                    dict(ref=name + "." + prop, unit=value_spec.unit, kind=value_spec.kind,
                         history=value_spec.history)
                    for prop, value_spec in docs.properties[name].items()]
            binding = binding_model(value, policy, docs, ('elements', name))
            if binding:
                library[name]["binding"] = binding
            for field in ("w", "h"):
                size = value.get(field)
                if type(size) in (int, float) and not policy.contains(str(size)):
                    library[name][field] = size
        panels = []
        for name, panel in docs.data["panels"].items():
            if panel_id is not None and name != panel_id:
                continue
            sections = []

            def instances(tiles, section=None):
                result = []
                for i, tile in enumerate(tiles):
                    item_id = address(docs, name, section, i, tile)
                    placement = {k: policy.label(tile[k], "") for k in sorted(PLACEMENT)
                                 if k in tile}
                    if candidate.get("schema") == 4 and "element" in tile:
                        for k in ("icon", "template"):
                            if isinstance(tile.get(k), str):
                                placement[k] = policy.label(tile[k], "")
                    if "title" in tile and (placement["title"] != tile["title"] or
                            candidate.tile_origin(item_id).logical_path + ("title",) in docs.private_paths):
                        placement["title_protected"] = True
                    item = {"id": item_id, **placement}
                    if "id" not in tile:
                        item["implicit_id"] = True
                    if "element" in tile:
                        item["element"] = tile["element"]
                    else:
                        kind = resolve_type(tile, state)
                        item.update(type=kind, pad=has_pad(kind))
                        binding = binding_model(tile, policy, docs, candidate.tile_origin(item['id']).logical_path)
                        if binding:
                            item["binding"] = binding
                            item["affected_panels"] = affected_panels(docs.data, [name])
                    result.append(item)
                return result

            if "tiles" in panel or not panel.get("sections"):
                sections.append({"section": None, "title": "Плитки панели",
                                 "tiles": instances(panel.get("tiles") or []),
                                 "outside_sections": bool(panel.get("sections"))})
            for index, section in enumerate(panel.get("sections") or []):
                if not isinstance(section, dict):
                    sections.append({"section": index, "title": "Раздел",
                                     "readonly": True, "sources": [], "tiles": []})
                    continue
                sources = _from_names(section.get("from"))
                readonly = "from" in section or "tiles" not in section
                sections.append({"section": index,
                                 "title": policy.label(section.get("title") or "Раздел"),
                                 "readonly": readonly, "sources": sources,
                                 "tiles": [] if readonly else instances(section["tiles"], index),
                                 "settings": {k: section[k] for k in SECTION_FIELDS if k in section}})
            panel_cols = panel.get("cols", 4)
            panels.append({"id": name, "title": policy.label(panel.get("title") or name),
                           "sections": sections, "settings": settings_model(panel)})
            if candidate.get("schema") == 4:
                panels[-1]["room"] = policy.label(panel.get("room") or "", "")
            if type(panel_cols) is int and 1 <= panel_cols <= 12 and not policy.contains(str(panel_cols)):
                panels[-1]["cols"] = panel_cols
        def redact(value):
            if isinstance(value, dict):
                return {k: redact(v) for k, v in value.items() if k in ("panel", "after") or not policy.contains(str(k))}
            if isinstance(value, list):
                return [redact(v) for v in value]
            return policy.label(value, None)

        for entry in panels:
            entry["settings"] = redact(entry["settings"])
            for part in entry["sections"]:
                if "settings" in part:
                    part["settings"] = redact(part["settings"])
        body = {"draft_id": key, "base_revision": session.draft.base_revision,
                "draft_version": session.version, "checked": session.checked == session.version,
                "element_types": sorted(REGISTRY), "panels": panels, "library": list(library.values()), "themes": palette.names() if panel_id is None else []}
        if panel_id is None:
            if candidate.get("schema") == 4:
                from .profiles import public, next_browser
                body["next_browser"] = next_browser(docs.data)
                from .editor_model import legacy_placements
                body["legacy_placements"] = sum(1 for _ in legacy_placements(docs.data))
                body["rooms"] = [dict(id=k, fields=v if isinstance(v, dict) else {"title": v})
                                 for k, v in docs.data.get("rooms", {}).items()
                                 if not policy.contains(k) and not policy.contains(str(v))]
                body["profiles"] = [dict(id=k, fields=public(v))
                                    for k, v in docs.data.get("screens", {}).items()
                                    if isinstance(k, str) and not policy.contains(k)
                                    and not policy.contains(str(v)) and public(v)["type"] != "revoked"]
                policy.check_values(body["rooms"])
                policy.check_values(body["profiles"])
            body["screens"] = []
            screens = docs.data.get("screens") or {}
            if isinstance(screens, dict):
                for name, value in screens.items():
                    if isinstance(value, dict) and value.get("type") in ("browser", "revoked"):
                        continue
                    target = value.get("panel") if isinstance(value, dict) else value
                    if isinstance(name, str) and isinstance(target, str) and not policy.contains(target):
                        body["screens"].append({"name": policy.label(name, None), "panel": target})
        if inline:
            body["inline_tiles"] = True
        policy.check_values(panels)
        policy.check_values(body["library"])
        policy.check_values(body["themes"])
        return body

    def model(self, key):
        session = self.get(key)
        with session.mutex:
            candidate, _summary = self._candidate(session)
            return self._model(key, session, candidate)

    def _expect(self, key, session, expected, candidate):
        if expected != session.version:
            raise EditorError("draft_version", "Версия черновика изменилась", 409,
                              current=self._model(key, session, candidate))

    def _rebuild(self, session, changeset):
        baseline = session.baseline
        files = baseline.documents.files.copy()
        for relative, data in changeset._files.items():
            target = baseline.documents.root.parent / relative
            if data is None:
                files.pop(target, None)
            else:
                files[target] = data
        updated = copy(baseline)
        updated.documents = Documents(baseline.path, strict=True, confined=True, snapshot=files)
        updated.data, updated.origins = resolve(updated.documents)
        updated._channels_cache = None
        return updated

    @staticmethod
    def _snapshot(session):
        return session.draft, session.originals.copy(), session.events[:]

    def _remember(self, session, result):
        history = (session.undo + [self._snapshot(session)])[-20:]
        def weight():
            return sum(len(b) for d, _, _ in history for b in d.changeset._files.values() if b)
        while history and weight() > 4194304:
            history.pop(0)
        if not history:
            result["undo_limited"] = True
        session.undo, session.redo = history, []

    def step(self, key, version, undo):
        session = self.get(key)
        with session.mutex:
            current, _ = self._candidate(session)
            self._expect(key, session, version, current)
            stack, reverse = (session.undo, session.redo) if undo else (session.redo, session.undo)
            if not stack:
                raise EditorError("history_empty", "Нет доступных шагов", 409)
            draft, originals, events = stack[-1]
            updated = self._rebuild(session, draft.changeset)
            staged = replace(session, draft=draft, version=version+1, events=events)
            result = self._model(key, staged, updated)
            reverse.append(self._snapshot(session))
            stack.pop()
            session.draft, session.originals, session.events = draft, originals, events
            session.candidate, session.version = updated, version+1
            session.summary, session.preview_verified = None, False
            return result

    def operation(self, key, version, operation, *, compact=False, panel_only=False):
        session = self.get(key)
        with session.mutex:
            candidate, _summary = self._candidate(session)
            self._expect(key, session, version, candidate)
            policy = session.policy
            try:
                validate(operation)
                visible = {k: v for k, v in operation.items() if k not in ("op", "direction")}
                # A device name entered by the operator may contain a common login.
                # Keep protected names write-only in the editor and its change log.
                if operation["op"] == "assign_screen":
                    visible.pop("screen")
                if operation["op"] == "update_element":
                    # Structured property names (e.g. mode table keys) are user input too.
                    def check_keys(value):
                        if isinstance(value, dict):
                            for name, child in value.items():
                                if name not in ("panel", "panels"):
                                    policy.check(str(name))
                                check_keys(child)
                        elif isinstance(value, list):
                            for child in value:
                                check_keys(child)
                    check_keys(operation["fields"])
                if operation["op"] == "room_edit":
                    fields = operation["fields"]
                    if isinstance(fields, dict) and isinstance(fields.get("sensors"), dict):
                        for k in fields["sensors"]:
                            policy.check(str(k))
                if operation["op"] == "profile":
                    from .profiles import public
                    for name in (operation["screen"], operation["source"]):
                        if isinstance(name, str) and name in (candidate.documents.data.get("screens") or {}):
                            policy.check_values(public(candidate.documents.data["screens"][name]))
                            for path, node in candidate.documents.nodes.items():
                                if path[:2] == ("screens", name) and (node.tag in ("!secret", "!include")
                                        or isinstance(node.value, str) and "${" in node.value):
                                    raise OperationError("Профиль со ссылками изменяйте через YAML")
                policy.check_values(visible)
                dimensions_only = (operation["op"] == "update_instance"
                                   and operation["fields"].keys() <= {"w", "h"})
                brief = compact and dimensions_only
                changeset, expected, event, path, original = apply(
                    candidate, session.draft.changeset, operation, session.originals)
                if operation["op"] == "assign_screen" and policy.contains(event["id"]):
                    event.pop("id")
                if changeset._files == session.draft.changeset._files:
                    if brief:
                        return {"draft_version": version, "checked": session.checked == version}
                    return self._model(key, session, candidate,
                                       panel_id=operation.get("panel") if panel_only else None)
                draft = replace(session.draft, changeset=changeset)
                try:
                    updated = self._rebuild(session, changeset)
                except Conflict:
                    raise
                except DocumentError:
                    raise OperationError("Эту операцию нельзя безопасно применить к YAML") from None
                if updated.documents.data != expected:
                    raise OperationError("Ссылка или YAML alias затрагивает другие объекты")
                staged = replace(session, draft=draft, version=session.version + 1)
                result = ({"draft_version": staged.version, "checked": False} if brief
                          else self._model(key, staged, updated,
                                           panel_id=operation.get("panel") if panel_only else None))
            except OperationError as exc:
                supplied = operation if isinstance(operation, dict) else {}
                details = {k: supplied[k] for k in ("panel", "id") if k in supplied
                           and isinstance(supplied[k], str) and not policy.contains(supplied[k])}
                raise EditorError("operation", str(exc), field=exc.field, **details) from None
            if "id_map" in event:
                policy.check_values(event["id_map"])
                result["id_map"] = event["id_map"]
            self._remember(session, result)
            session.summary = None
            session.candidate = updated
            session.preview_verified = session.preview_verified and dimensions_only
            session.draft = draft
            session.version = staged.version
            if path in changeset._files:
                session.originals[path] = original
            else:
                session.originals.pop(path, None)
            if operation["op"].endswith("_instances"):
                session.originals = {k: session.baseline.documents.files[session.baseline.documents.root.parent / k]
                                     for k in changeset._files
                                     if session.baseline.documents.root.parent / k in session.baseline.documents.files}
            session.events.append(event)
            return result

    def _verify(self, candidate, policy, *, verify_screens=True):
        try:
            self.store()._verify(candidate, verify_screens=verify_screens)
        except ValidationError as exc:
            details = {}
            for origin in exc.origins:
                panel, stable_id = origin.logical_path[1], origin.stable_id
                if not policy.contains(panel) and not policy.contains(stable_id):
                    details = {"id": stable_id, "panel": panel}
                    break
            message = ("У плитки неполные или неверные настройки. Исправьте её настройки или уберите её из черновика."
                       if details else "Черновик не прошёл проверку. Проверьте последние изменения в панелях.")
            raise EditorError("candidate_invalid", message, 422, **details) from None

    def diff(self, key):
        session = self.get(key)
        with session.mutex:
            candidate, summary = self._candidate(session)
            if summary is None:
                summary = session.draft.changeset.summary(session.baseline, candidate)
                session.summary = summary
            policy = session.policy
            if session.checked != session.version:
                self._verify(candidate, policy)
            operations = [dict(event) for event in session.events]
            affected = set()
            for event in operations:
                for data in (session.baseline.documents.data, candidate.documents.data):
                    if event["op"] in ("yaml", "simplify_instances", "upgrade_schema"):
                        names = data.get("panels", {}).keys()
                    elif event["op"] in ("create_element", "update_element", "remove_element", "update_binding") and "element" in event:
                        names = element_panels(data, event["element"])
                    else:
                        names = affected_panels(data, [event["panel"], event.get("new_panel")])
                    affected.update(names)
            for event in operations:
                if policy.contains(event["file"]):
                    event.pop("file")
            body = {"summary": summary, "operations": operations,
                    "affected_panels": sorted(affected),
                    "draft_version": session.version, "base_revision": session.draft.base_revision}
            policy.check_values([{k: v for k, v in event.items() if k not in ("op", "fields")}
                                 for event in operations])
            policy.check_values(body["affected_panels"])
            session.checked = session.version
            return body

    def preview(self, key, draft_version):
        session = self.get(key)
        with session.mutex:
            if session.closed:
                raise EditorError("draft_closed", "Черновик уже опубликован", 409)
            self.store().verify_preview_base(session.draft, session.candidate.documents)
            candidate = session.candidate
            if draft_version is not None:
                self._expect(key, session, draft_version, candidate)
            policy = session.policy
            if not session.preview_verified:
                self._verify(candidate, policy, verify_screens=False)
                session.preview_verified = True
        return candidate, policy.rendering_config(candidate), policy

    def publish(self, key, version):
        session = self.get(key)
        with session.mutex:
            candidate, summary = self._candidate(session)
            self._expect(key, session, version, candidate)
            if session.checked != version or not (summary["writes"] or summary["deletes"]):
                raise EditorError("unchecked", "Внесите изменения и нажмите «Проверить и показать изменения» перед публикацией.", 409)
            revision = self.store().publish(session.draft)
            session.closed = True
            session.version += 1
            with self.mutex:
                self.published[key] = asdict(revision)
                if len(self.published) > 128:
                    del self.published[next(iter(self.published))]
                self.sessions.pop(key, None)
            return asdict(revision)

    def publication_status(self, key):
        with self.mutex:
            if key in self.published:
                return {"revision": self.published[key]}
            session = self.sessions.get(key)
        if session is None:
            raise EditorError("draft_unknown", "Результат недоступен. Проверьте историю ревизий.", 404)
        if not session.mutex.acquire(blocking=False):
            return {"pending": True}
        try:
            with self.mutex:
                return {"revision": self.published.get(key)}
        finally:
            session.mutex.release()

    def history(self):
        return [asdict(revision) for revision in self.store().history(readonly=True)]

    def rollback(self, revision, base):
        store = self.store()
        try:
            if not store.lock.exists():
                raise RevisionNotFound()
            return asdict(store.rollback(revision, managed=True, base_revision=base))
        except RevisionNotFound:
            raise EditorError("revision_unknown", "Ревизия не найдена", 404) from None


def preview_tile(candidate, safe_config, panel, stable_id):
    from .state import state

    try:
        origin = candidate.tile_origin(stable_id)
    except KeyError:
        raise EditorError("tile_unknown", "Экземпляр не найден", 404) from None
    path = origin.logical_path
    if path[:2] != ("panels", panel):
        raise EditorError("tile_unknown", "Экземпляр не найден на этой панели", 404)
    section = path[2:4] if path[2] == "sections" else ()
    list_at(candidate.documents.data, panel, section[1] if section else None)
    conf = safe_config.panels[panel]
    container = conf["sections"][section[1]] if section else conf
    tile = container["tiles"][path[-1]]
    if not has_pad(resolve_type(tile, state)):
        raise EditorError("pad_unavailable", "Для типа нет собственного пульта", 404)
    return conf, tile, path[-1]
