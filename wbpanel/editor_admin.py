"""Full-source editing isolated from the ordinary masked draft endpoints."""
import hashlib
import hmac
import json
from pathlib import Path
import secrets

import yaml
from flask import request

from . import display_access, extension_keys, web, yamlx
from .editor_documents import DocumentError, _Loader
from .editor_drafts import Changeset
from .editor_revisions import Conflict
from .editor_service import EditorError
from .editor_yaml import validate

_SIGNING = secrets.token_bytes(32)
LIMIT = 1024 * 1024


def invalid(message):
    raise EditorError("admin_yaml_invalid", message, 422)


def _settings(candidate):
    if "security" in candidate.data:
        from .access import validate as validate_security
        try:
            validate_security(candidate.get("security"))
        except ValueError:
            invalid("Проверьте security, срок сессии и хеш пароля.")
    for name in ("mqtt", "http"):
        if name not in candidate.data:
            continue
        config = candidate.get(name)
        if not isinstance(config, dict):
            invalid("В разделе %s нужен словарь." % name)
        host = config.get("host", "localhost")
        if not isinstance(host, str) or not host.strip() or any(c.isspace() for c in host) or "://" in host:
            invalid("Проверьте %s.host. Нужен адрес без протокола." % name)
        port = config.get("port", 1883 if name == "mqtt" else 8088)
        if not (type(port) in (str, int) and str(port).isascii() and str(port).isdigit()
                and len(str(port)) <= 5 and 1 <= int(port) <= 65535):
            invalid("Проверьте %s.port. Допустимы порты от 1 до 65535." % name)
    mqtt = candidate.get("mqtt", {})
    topics = mqtt.get("extra_topics", [])
    if not isinstance(topics, list) or not all(isinstance(t, str) and t.strip() for t in topics):
        invalid("В mqtt.extra_topics укажите список подписок.")
    for key in ("client_id", "username", "password"):
        if mqtt.get(key) is not None and not isinstance(mqtt[key], str):
            invalid("В mqtt.%s укажите строку." % key)


def _syntax(name, text, private):
    try:
        # Only parse syntax here. Actual includes and secrets are resolved by
        # RevisionStore against the isolated candidate tree.
        node = yaml.compose(text, Loader=_Loader)
        if private:
            if not isinstance(node, yaml.MappingNode):
                invalid("В файле секретов нужен словарь.")
            names = [k.value for k, _ in node.value if isinstance(k, yaml.ScalarNode)]
            if len(set(names)) != len(node.value):
                invalid("Проверьте имена и повторяющиеся ключи в файле секретов.")
            yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        invalid("Ошибка YAML в %s%s." % (name, " на строке %d" % (mark.line + 1) if mark else ""))


def handle(service, body):
    op = body["op"]
    if not isinstance(op, str):
        invalid("Неизвестная операция.")
    if display_access.admin_scope() != "secure":
        raise EditorError("https", "Для полного YAML откройте редактор через HTTPS.", 403)
    key = extension_keys.admin(web.config)
    login = op == "login"
    if login and not request.headers.get("X-MCP-Admin"):
        raise EditorError("denied", "Введите ключ администратора.", 403)
    if not login and request.headers.get("X-MCP-Admin"):
        raise EditorError("denied", "Войдите в режим администратора.", 403)
    seconds = display_access.administrator(key, login, op == "logout")
    if not seconds:
        raise EditorError("denied", "Войдите с ключом администратора.", 403)
    if op in ("login", "session", "logout"):
        return dict(seconds=seconds)
    if op not in ("open", "read", "check", "publish"):
        invalid("Неизвестная операция.")
    store = service.store(create=True)
    old, draft = store.draft_with_config(managed=True)
    if op != "open" and body["base"] != draft.base_revision:
        raise Conflict("Конфигурация изменилась")
    doc = old.documents
    paths = {p.relative_to(doc.root.parent).as_posix(): p for p in doc.files
             if p.suffix.lower() in (".yaml", ".yml") or p == doc.root}
    private = {n for n, p in paths.items() if p in doc.secret_files or p.name.lower() == yamlx.SECRETS_NAME.lower()}
    if op in ("open", "read"):
        name = doc.root.name if op == "open" else body["file"]
        if not isinstance(name, str) or name not in paths:
            raise EditorError("yaml_file", "Файл недоступен.", 404)
        if name in private and body["confirm"] is not True:
            raise EditorError("confirm", "Подтвердите открытие файла секретов.", 403)
        raw = doc.files[paths[name]]
        if len(raw) > LIMIT:
            raise EditorError("yaml_size", "Файл больше 1 МиБ.", 413)
        from .editor_help import handbook
        book = handbook(doc)
        book["root"]["mqtt"] = ["Подключение к брокеру MQTT", []]
        book["mqtt"] = {k: [label, []] for k, label in {
            "host": "Адрес брокера без протокола", "port": "Порт от 1 до 65535",
            "client_id": "Идентификатор клиента", "username": "Пользователь MQTT",
            "password": "Пароль, например !secret mqtt_password",
            "extra_topics": "Дополнительные подписки (список)"}.items()}
        context = "root" if paths[name] == doc.root else ""
        for logical, origin in doc.origins.items():
            if logical in (("mqtt",), ("elements",), ("panels",), ("voice",)) and origin.file == paths[name] != doc.root:
                context = logical[0]
                break
        return dict(seconds=seconds, context=context, handbook=book, base=draft.base_revision, files=sorted(paths), private=sorted(private),
                    file=name, text=raw.decode("utf-8"))

    updates = body["changes"]
    if not isinstance(updates, dict) or not updates or updates.keys() - paths.keys():
        invalid("Изменять можно только существующие YAML проекта.")
    changes = {}
    for name, text in updates.items():
        if not isinstance(text, str) or len(text.encode()) > LIMIT:
            invalid("Ожидается текст YAML до 1 МиБ.")
        raw = doc.files[paths[name]]
        if b"\r\n" in raw:
            text = text.replace("\r\n", "\n").replace("\n", "\r\n")
        if text.encode() == raw:
            continue
        _syntax(name, text, name in private)
        changes[Path(name)] = text.encode()
    if not changes:
        invalid("Нет изменений для публикации.")
    draft.changeset = Changeset(changes)
    try:
        candidate, _ = store.candidate(draft)
        validate(candidate, old, candidate.documents.root)
        _settings(candidate)
        for logical in candidate.documents.includes:
            file = candidate.documents.origins[logical].file
            if file.name.lower() == yamlx.SECRETS_NAME.lower():
                invalid("Для секретов используйте !secret вместо !include.")
    except Conflict:
        raise
    except (DocumentError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        invalid("Проверьте структуру YAML, дубли, ссылки, секреты и обязательные поля.")
    # Tie explicit publication to the reviewed bytes, base and login.
    message = json.dumps([request.cookies.get(display_access.ADMIN), draft.base_revision, updates],
                         sort_keys=True).encode()
    ticket = hmac.new(_SIGNING, message, hashlib.sha256).hexdigest()
    restart = [k for k in ("mqtt", "http", "history") if candidate.get(k) != old.get(k)]
    if op == "check":
        return dict(seconds=seconds, ticket=ticket, restart=restart, files=sorted(map(str, changes)))
    if (body["confirm"] is not True or not isinstance(body["ticket"], str)
            or not hmac.compare_digest(ticket.encode(), body["ticket"].encode())):
        invalid("Повторите проверку перед публикацией.")
    if not display_access.administrator(key):
        raise EditorError("denied", "Сессия истекла.", 403)
    revision = store.publish(draft)
    web.config.reload(force=True)
    return dict(seconds=seconds, revision=revision.id, restart=restart)
