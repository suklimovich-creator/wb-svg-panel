"""Text edits are confined to existing YAML documents in a managed snapshot."""
import re
from dataclasses import replace

import yaml

from . import palette, yamlx
from .editor_documents import DocumentError, ReferenceErrorYAML, _Loader
from .editor_drafts import Changeset
from .editor_model import tile_lists
from .registry import channels_of, writable_of
from .editor_service import EditorError

LIMIT = 256 * 1024
ROOT = {"mcp_enabled", "mcp_port", "mcp_diagnostics", "voice", "panels", "elements", "rooms", "theme", "interactive", "show_status",
        "screens", "v2_enabled", "live_controls", "tile_gestures", "section_mode", "cols"}
PRIVATE = re.compile(r"password|passwd|secret|token|credential|api[_-]?key|authorization|url|login|cookie|^auth$|^user$", re.I)


def reject(message, node=None):
    line = node.start_mark.line + 1 if node else None
    raise EditorError("yaml_invalid", message, 422, line=line)


class _SourceLoader(_Loader):
    """Keep alias source spans separate. Documents resolves the original graph later."""

    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.events.AliasEvent):
            self.get_event()
            return yaml.ScalarNode("!alias", event.anchor, event.start_mark, event.end_mark)
        node = super().compose_node(parent, index)
        node.source_anchor = event.anchor
        return node


def inspect(text, root, *, restore=None, policy=None):
    """Mask restricted values. Accept their placeholders only in the same position."""
    try:
        tree = yaml.compose(text, Loader=_SourceLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        raise EditorError("yaml_invalid", "Ошибка YAML. Проверьте отступы, кавычки и двоеточия.", 422,
                          line=min(mark.line + 1, len(text.splitlines()) or 1) if mark else None,
                          column=mark.column + 1 if mark else None) from None
    if tree is None:
        reject("Документ пуст.")
    locks, refs, spans = {}, {}, []
    if root and not isinstance(tree, yaml.MappingNode):
        reject("В корне ожидается словарь.", tree)

    def visit(node, path):
        if len(path) > 60:
            reject("Слишком глубокая вложенность.", node)
        key = str(path[-1]) if path else ""
        # Mask existing collisions, never accept new plaintext on write.
        collision = (restore is not None and path in restore) or (
            policy is not None and isinstance(node, yaml.ScalarNode)
            and node.tag not in ("!include", "!alias")
            and policy.contains(node.value))
        if (collision or (root and len(path) == 1 and key not in ROOT) or PRIVATE.search(key)
                or (isinstance(node, yaml.ScalarNode) and "://" in node.value)):
            a, b = node.start_mark.index, node.end_mark.index
            raw = text[a:b].rstrip()
            if not raw:
                locks[path] = ("", "")
                return
            if restore is None:
                marker = "__WB_LOCKED_%d__" % len(locks)
                locks[path] = (marker, raw)
                spans.append((a, a + len(raw), marker))
            else:
                if path not in restore or raw != restore[path][0]:
                    reject("Служебное поле защищено. Оставьте метку без изменений.", node)
                locks[path] = restore[path]
                spans.append((a, a + len(raw), restore[path][1]))
            return
        # Aliases may refer to a masked section. Do not expand or follow them here.
        anchor = getattr(node, "source_anchor", None)
        if anchor:
            refs[("anchor", path)] = anchor
        if isinstance(node, yaml.MappingNode):
            seen = set()
            for k, v in node.value:
                if not isinstance(k, yaml.ScalarNode) or k.tag.startswith("!") or getattr(k, "source_anchor", None):
                    reject("Нужен простой ключ YAML.", k)
                # A login can occur in a free-form key even when its value is
                # already masked. Bind the key token to this mapping on restore.
                name = k.value
                start, end = k.start_mark.index, k.end_mark.index
                identity = (None, path, name)
                if restore is not None and identity in restore:
                    marker, raw, name = restore[identity]
                    if text[start:end] != marker:
                        reject("Оставьте защищённое имя без изменений.", k)
                    locks[identity] = restore[identity]
                    spans.append((start, end, raw))
                elif policy and name not in PUBLIC_KEYS and policy.contains(name):
                    marker = "__WB_KEY_%d__" % len(locks)
                    locks[None, path, marker] = (marker, text[start:end], name)
                    spans.append((start, end, marker))
                if name in seen:
                    reject("Ключ указан дважды.", k)
                seen.add(name)
                visit(v, path + (name,))
        elif isinstance(node, yaml.SequenceNode):
            for i, v in enumerate(node.value):
                visit(v, path + (i,))
        elif node.tag.startswith("!") or "${" in node.value:
            refs[("link", path)] = (node.tag, node.value if node.tag.startswith("!") else yamlx._SUB.findall(node.value))
    visit(tree, ())
    # Comments occupy scanner gaps. Never treat a # inside a scalar as a comment.
    if (policy and policy.contains(text)) or restore:
        end = 0
        count = 0
        for token in yaml.scan(text, Loader=_Loader):
            for match in re.finditer(r"#[^\r\n]*", text[end:token.start_mark.index]):
                start = end + match.start()
                if any(a <= start < b for a,b,_ in spans):
                    continue
                raw = match.group()
                key = ("#comment", count, None)
                if restore is None and policy and policy.contains(raw):
                    marker = "# __WB_COMMENT_%d__" % count
                    locks[key] = (marker, raw)
                    spans.append((start, start + len(raw), marker))
                elif restore and key in restore:
                    if raw != restore[key][0]:
                        reject("Оставьте защищённый комментарий на месте.")
                    locks[key] = restore[key]
                    spans.append((start, start + len(raw), restore[key][1]))
                count += 1
            end = max(end, token.end_mark.index)
        spans.sort()
    if restore is not None and locks != restore:
        reject("Нельзя удалять защищённые поля.")
    chunks, offset = [], 0
    for a, b, value in spans:
        chunks.extend((text[offset:a], value))
        offset = b
    chunks.append(text[offset:])
    return "".join(chunks), locks, refs


def validate(candidate, current, file):
    docs = candidate.documents

    def issue(path, message):
        origin = docs.origins.get(path)
        reject(message, docs.nodes.get(path) if origin and origin.file == file else None)

    if candidate.get("schema") != current.get("schema"):
        reject("Изменение версии схемы требует отдельной миграции.")
    for key in ("mcp_enabled", "mcp_diagnostics"):
        if key in docs.data and type(docs.data[key]) is not bool:
            issue((key,), "Для MCP укажите true или false.")
    port = candidate.get("mcp_port", 8099)
    if type(port) is not int or not 1 <= port <= 65535:
        issue(("mcp_port",), "Допустимый порт MCP от 1 до 65535.")
    voice = candidate.get("voice")
    if "voice" in docs.data:
        if not isinstance(voice, dict) or voice.get("mode") not in ("preview", "control", "panel", "off"):
            issue(("voice", "mode") if isinstance(voice, dict) and "mode" in voice else ("voice",),
                  "Для voice.mode укажите preview, panel, control или off.")
        extra = set(voice) - {"mode", "panels", "recognition", "speak", "switches", "devices", "language"}
        if voice["mode"] in ("control", "panel") and candidate.get("schema") != 4:
            issue(("voice", "mode"), "Для управления нужна схема 4.")
        if voice.get("language", "auto") not in ("auto", "ru", "en"):
            issue(("voice", "language"), "Выберите auto, ru или en.")
        devices = voice.get("devices", [])
        if not isinstance(devices, list) or not all(isinstance(v, str) for v in devices):
            issue(("voice", "devices"), "Укажите список ID устройств.")
        if voice["mode"] == "panel" and not devices:
            issue(("voice",), "Выберите устройства для управления с панели.")
        switches = voice.get("switches", [])
        if not isinstance(switches, list) or not all(isinstance(v, str) for v in switches):
            issue(("voice", "switches"), "Укажите список ID выключателей.")
        if extra:
            issue(("voice", next(iter(extra))), "Неизвестный параметр VOICE.")
        if "speak" in voice and type(voice["speak"]) is not bool:
            issue(("voice", "speak"), "Укажите true или false.")
        if "recognition" in voice and voice["recognition"] not in ("text", "browser"):
            issue(("voice", "recognition"), "Укажите text или browser.")
        names = voice.get("panels", [])
        if not isinstance(names, list) or (voice["mode"] != "off" and not names):
            issue(("voice", "panels") if "panels" in voice else ("voice",), "Нужен список панелей VOICE.")
        for i, name in enumerate(names):
            if not isinstance(name, str) or name not in candidate.panels:
                issue(("voice", "panels", i), "В VOICE указана неизвестная панель.")
    for p, obj in [((), docs.data)] + [(("panels", k), v) for k, v in candidate.panels.items()]:
        for key in ("interactive", "show_status", "live_controls", "tile_gestures", "v2_enabled", "voice_button"):
            if key in obj and type(obj[key]) is not bool:
                issue(p + (key,), "Укажите true или false.")
        if "cols" in obj and (type(obj["cols"]) is not int or not 1 <= obj["cols"] <= 12):
            issue(p + ("cols",), "Число колонок должно быть от 1 до 12.")
        if "theme" in obj and obj["theme"] not in list(palette.names()) + ["auto", None, ""]:
            issue(p + ("theme",), "Неизвестная тема.")


# Only syntax known to the editor can be exempt. Values, free-form keys,
# comments and links to arbitrary files still pass through SecretPolicy.
PUBLIC_KEYS = ROOT | {"panel", "saver_panel", "last_panel", "screensaver", "from",
                      "tiles", "sections", "element", "id", "title", "type"}


def _check_visible(policy, text, paths, locks):
    """Check user tokens, without matching the editor's own marker numbers."""
    if not policy.contains(text):
        return
    markers = {record[0] for record in locks.values() if record[0]}
    offset = previous = 0
    key = include = False

    def check(fragment, start):
        if policy.contains(fragment):
            raise EditorError("protected_output", "Защищённое совпадение в YAML. "
                              "Оставьте ссылку или метку вместо значения.", 422,
                              line=text.count("\n", 0, start) + 1)

    for token in yaml.scan(text, Loader=_Loader):
        start, end = token.start_mark.index, token.end_mark.index
        # Preserve the raw scan across tokens. Only skip verified placeholders
        # and fixed syntax. Comments live in the gaps between scanner tokens.
        for match in re.finditer(r"#[^\r\n]*", text[previous:start]):
            if match[0] in markers:
                check(text[offset:previous + match.start()], offset)
                offset = previous + match.end()
        previous = max(previous, end)
        if isinstance(token, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken)):
            check(text[offset:start], offset)
            check(token.value if token.value in policy.values else
                  re.sub(r"(?<![A-Za-z0-9])panels?(?![A-Za-z0-9])", "", token.value), start)
            offset = end
        elif isinstance(token, yaml.tokens.ScalarToken):
            if (text[start:end] in markers or (key and token.value in PUBLIC_KEYS)
                    or (include and token.value in paths)):
                check(text[offset:start], offset)
                offset = end
            else:
                check(token.value, start)
        key = isinstance(token, yaml.tokens.KeyToken)
        include = isinstance(token, yaml.tokens.TagToken) and token.value == ("!", "include")
    check(text[offset:], offset)


def mqtt_warnings(current, candidate):
    """Report changed controls only. Never return MQTT addresses or values."""
    from .state import state
    with state.lock:
        known = set(state.values) | set(state.meta)
    if not known:
        return ["Нет сведений MQTT для проверки каналов."]
    missing, readonly = set(), 0
    for path, _, tiles in tile_lists(candidate.panels, legacy=True):
        panel = candidate.panels[path[1]]
        interactive = panel.get("interactive", candidate.get("interactive", False))
        for i, tile in enumerate(tiles):
            old = current.data
            for key in path + (i,):
                try:
                    old = old[key]
                except (KeyError, TypeError, IndexError):
                    old = None
                    break
            if old == tile:
                continue
            missing.update(set(channels_of(tile, state)) - known)
            if (interactive and tile.get("type") in ("switch", "light", "dimmer", "curtain", "roller",
                                                      "thermostat", "scene", "ac")
                    and not writable_of(tile, state)):
                readonly += 1
    warnings = []
    if missing:
        warnings.append("Каналов без данных MQTT: %d." % len(missing))
    if readonly:
        warnings.append("Плиток без канала записи: %d." % readonly)
    return warnings


def _source(docs, path, policy, paths):
    raw = docs.files[path]
    if len(raw) > LIMIT:
        raise EditorError("yaml_size", "Файл больше 256 КиБ.", 413)
    original = raw.decode("utf-8")
    visible, locks, refs = inspect(original, path == docs.root, policy=policy)
    _check_visible(policy, visible, paths, locks)
    return original, visible, locks, refs


def _restore(docs, path, policy, paths, source, text):
    original, _, locks, refs = source
    if not isinstance(text, str) or len(text.encode()) > LIMIT:
        raise EditorError("yaml_size", "Ожидается текст до 256 КиБ.", 413)
    if "\r\n" in original:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    restored, _, links = inspect(text, path == docs.root, restore=locks)
    _check_visible(policy, text, paths, locks)
    if refs != links:
        reject("Сохраните исходные якоря, ссылки, !include, !secret и подстановки на своих местах.")
    # A placeholder cannot change the structure of its protected subtree.
    checked, same, _ = inspect(restored, path == docs.root, policy=policy)
    if checked != text or same != locks or len(restored.encode()) > LIMIT:
        reject("Проверьте служебные поля и размер файла.")
    return restored.encode()


def _matches(visible, query, replacement, name, rows):
    # Literal matches inside one editable scalar. Leave tags, links, comments
    # and masked subtrees alone, including symbolic references in flow YAML.
    parts, offset, tagged = [], 0, False
    for tok in yaml.scan(visible, Loader=_Loader):
        if isinstance(tok, yaml.tokens.TagToken):
            tagged = True
        if not isinstance(tok, yaml.tokens.ScalarToken):
            continue
        skip, tagged = tagged, False
        if skip or "${" in tok.value or "__WB_" in tok.value or tok.style in ("|", ">"):
            continue
        start = tok.start_mark.index + int(bool(tok.style))
        end = tok.end_mark.index - int(bool(tok.style))
        raw = visible[start:end]
        if query not in raw or "\n" in raw or "\r" in raw:
            continue
        if len(rows) >= 500 or len(raw) > 1024 or len(raw) + raw.count(query)*(len(replacement)-len(query)) > 2048:
            reject("Слишком много результатов или слишком длинное поле. Уточните поиск.")
        after = raw.replace(query, replacement)
        rows.append(dict(file=name, line=tok.start_mark.line+1, column=tok.start_mark.column+1,
                         before=raw, after=after, count=raw.count(query)))
        parts.extend((visible[offset:start], after))
        offset = end
    return "".join(parts) + visible[offset:]


def search(service, key, version, name, query, replacement, apply):
    if (type(apply) is not bool or not isinstance(query, str) or not query.strip()
            or not isinstance(replacement, str) or max(len(query), len(replacement)) > 128
            or any(c in query + replacement for c in "\n\r\x00")):
        reject("Введите текст для поиска и замены в одну строку до 128 символов.")
    return edit(service, key, version, name, None, batch=(query, replacement, apply))


def edit(service, key, version, name, text, *, batch=None):
    session = service.get(key)
    with session.mutex:
        current, _ = service._candidate(session)
        service._expect(key, session, version, current)
        docs, policy = current.documents, session.policy
        directory = docs.root.parent
        editable = {docs.root}
        for logical in docs.includes:
            if logical and logical[0] in ROOT and logical in docs.origins:
                editable.add(docs.origins[logical].file)
        paths = {p.relative_to(directory).as_posix(): p for p in docs.files
                 if p in editable and p not in docs.secret_files and p.name.lower() != yamlx.SECRETS_NAME.lower()
                 and p.suffix.lower() in (".yaml", ".yml") and str(p.relative_to(directory)) not in policy.values
                 and not policy.contains(str(p.relative_to(directory).parent))}
        if name is None and not batch:
            name = docs.root.name
        if name is not None and (not isinstance(name, str) or name not in paths):
            raise EditorError("yaml_file", "Файл недоступен.", 404)
        changes = dict(session.draft.changeset._files)
        touched, rows = {}, []
        try:
            targets = [name] if name is not None else sorted(paths)
            if sum(len(docs.files[paths[n]]) for n in targets) > 4 * 1024 * 1024:
                reject("Выберите отдельный файл для поиска.")
            for filename in targets:
                path = paths[filename]
                source = _source(docs, path, policy, paths)
                if batch:
                    query, replacement, apply = batch
                    if query not in source[1]:
                        continue
                    text = _matches(source[1], query, replacement, filename, rows)
                    if not apply or text == source[1]:
                        continue
                elif text is None:
                    from .editor_help import handbook
                    contexts = {logical[-1] for logical in docs.includes if logical and docs.origins.get(logical)
                                and docs.origins[logical].file == path}
                    context = "root" if path == docs.root else ""
                    if not context and len(contexts) == 1 and contexts <= {"elements", "panels", "tiles", "voice", "sections"}:
                        context = next(iter(contexts))
                    return dict(files=sorted(paths), file=filename, text=source[1], draft_version=version,
                                context=context, handbook=handbook(docs))
                data = _restore(docs, path, policy, paths, source, text)
                if data == docs.files[path]:
                    continue
                relative = path.relative_to(directory)
                base = session.baseline.documents.files.get(path)
                touched[relative] = base
                if data == base:
                    changes.pop(relative, None)
                else:
                    changes[relative] = data
            if batch and not batch[2]:
                return dict(rows=rows, draft_version=version)
            if not touched:
                return service._model(key, session, current)
            draft = replace(session.draft, changeset=Changeset(changes))
            candidate = service._rebuild(session, draft.changeset)
            validate(candidate, current, path)
            try:
                service._verify(candidate, policy)
            except EditorError as exc:
                uid = exc.body["error"].get("id")
                origin = candidate.origins.get(("tile", uid))
                if origin and origin.file == path:
                    node = candidate.documents.nodes.get(origin.logical_path)
                    if node:
                        exc.body["error"]["line"] = node.start_mark.line + 1
                raise
            staged = replace(session, draft=draft, version=version + 1)
            result = service._model(key, staged, candidate)
            try:
                result["yaml_warnings"] = mqtt_warnings(current, candidate)
            except (TypeError, ValueError, KeyError, AttributeError):
                result["yaml_warnings"] = ["Не удалось проверить каналы MQTT."]
        except ReferenceErrorYAML as exc:
            reject(str(exc))
        except DocumentError as exc:
            detail = str(exc)
            if detail.startswith(("Повторяющийся id", "Ссылка element", "Экземпляру нужен", "Экземпляр содержит")):
                reject(detail)
            reject("Проверьте структуру конфигурации, ссылки, типы и обязательные поля.")
        except (yaml.YAMLError, ValueError, KeyError, TypeError, RecursionError, AttributeError, IndexError, OverflowError):
            reject("Неверное значение или структура YAML.")
        service._remember(session, result)
        session.candidate, session.draft, session.version = candidate, draft, staged.version
        session.preview_verified, session.summary = False, None
        for relative, base in touched.items():
            if relative in changes and base is not None:
                session.originals[relative] = base
            else:
                session.originals.pop(relative, None)
            session.events.append(dict(op="yaml", file=relative.as_posix()))
        return result
