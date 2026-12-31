"""Protect credentials without treating every MQTT constant as a password."""
import html
import json
import logging
import re
from urllib.parse import quote, quote_plus

import yaml

from . import web, yamlx
from .editor_documents import _Loader
from .editor_service import SecretPolicy

_CREDENTIAL = re.compile(r"pass(word|wd|phrase)|api[_-]?key|token|credential|private[_-]?key|secret", re.I)


def _collect(obj, seen):
    if not isinstance(obj, (dict, list)) or id(obj) in seen:
        return
    seen.add(id(obj))
    for k, v in (obj.items() if isinstance(obj, dict) else enumerate(obj)):
        if isinstance(v, str) and v and _CREDENTIAL.search(str(k)):
            yield v
        elif isinstance(v, (dict, list)):
            yield from _collect(v, seen)


def credentials(cfg):
    doc = getattr(cfg, "documents", None)
    if not doc:
        return ()
    if not hasattr(doc, "_credential_values"):
        values = set(_collect(doc.data, set()))
        for path in doc.secret_files | {doc.root.parent / yamlx.SECRETS_NAME}:
            if path in doc.files:
                try:
                    values.update(_collect(yaml.load(doc.files[path], Loader=_Loader), set()))
                except yaml.YAMLError:
                    continue
        doc._credential_values = tuple(values)
    return doc._credential_values


def diagnostic_policy(cfg):
    policy = SecretPolicy(cfg)
    policy.values = sorted(set(policy.values).union(credentials(cfg)), key=len, reverse=True)
    return policy


def exposed(cfg, raw):
    doc = getattr(cfg, "documents", None)
    if not doc:
        return False
    if not hasattr(doc, "_protected_bytes"):
        forms = set()
        for v in credentials(cfg):
            # Avoid matching ordinary numeric coordinates, booleans and short IDs.
            if len(v) >= 8:
                forms.update((v, quote(v, safe=""), quote_plus(v), html.escape(v), json.dumps(v)[1:-1]))
        doc._protected_bytes = tuple(form.encode() for form in forms)
    return any(form in raw for form in doc._protected_bytes)


class MaskCredentials(logging.Filter):
    def filter(self, record):
        try:
            text = record.getMessage()
            if (any(v in text for v in credentials(web.config))
                    or re.search(r"(?i)(password|passwd|authorization|cookie|token|api[_-]?key)\s*[:=]|://\S+@", text)):
                record.msg, record.args = "Скрыта запись с учётными данными", ()
                record.exc_info = record.exc_text = None
        except Exception:
            return False
        return True
