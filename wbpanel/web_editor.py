"""Same-origin routes for the structural editor."""

from contextvars import ContextVar
from functools import wraps
import json
import logging
import re
import threading
from time import perf_counter
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError
from urllib.parse import urlsplit

from flask import Response, request
from werkzeug.exceptions import HTTPException

from . import __version__, web
from .editor_documents import DocumentError, ReferenceErrorYAML, MANAGED_SCHEMAS
from .editor_revisions import Conflict, RevisionNotFound
from .editor_service import EditorError, EditorService, preview_tile
from .web import app
from .web_tiles import render_tile

MAX_BODY = 8192
service = None
_service_lock = threading.Lock()

_editor_request = ContextVar("wbpanel_editor_request", default=False)


class _PrivateRequestFilter(logging.Filter):
    def filter(self, record):
        # Existing runtime diagnostics can quote resolved tile fields.
        # The editor reports a safe error to the caller and logs generic failures.
        return not _editor_request.get()


web.log.addFilter(_PrivateRequestFilter())


def _service():
    global service
    with _service_lock:
        path = web.config.path if web.config else web.CONFIG_PATH
        if service is None or service.path != path:
            service = EditorService(path)
        return service


def _response(value, status=200):
    return Response(json.dumps(value, ensure_ascii=False, allow_nan=False),
                    status=status, mimetype="application/json")


def _route(func):
    @wraps(func)
    def handle(*args, **kwargs):
        started = perf_counter()
        try:
            request_context = _editor_request.set(True)
            try:
                response = func(*args, **kwargs)
            finally:
                _editor_request.reset(request_context)
            if not isinstance(response, Response):
                response = _response(response)
        except EditorError as exc:
            response = _response(exc.body, exc.status)
        except Conflict:
            response = _response({"error": {"code": "base_revision",
                "message": "Активная конфигурация изменилась. Откройте новый черновик."}}, 409)
        except ReferenceErrorYAML as exc:
            response = _response({"error": {"code": "invalid_reference", "message": str(exc)}}, 422)
        except DocumentError:
            response = _response({"error": {"code": "invalid_configuration",
                "message": "Конфигурация не прошла проверку или содержит неподдерживаемый YAML."}}, 422)
        except HTTPException as exc:
            response = _response({"error": {"code": "request", "message": "Запрос отклонён"}},
                                 exc.code)
        except Exception:
            # Never log a parser/render exception that could quote resolved config.
            web.log.error("Ошибка обработки запроса редактора")
            response = _response({"error": {"code": "editor_failure",
                "message": "Ошибка чтения, записи или отрисовки конфигурации."}}, 500)
        response.headers["Server-Timing"] = "editor;dur=%.1f" % ((perf_counter() - started) * 1000)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
    return handle


def _origin_allowed():
    if request.headers.get("X-WB-Editor") != "1":
        return False
    site = request.headers.get("Sec-Fetch-Site")
    if site not in (None, "same-origin"):
        return False
    origin = request.headers.get("Origin")
    if origin is None:
        return True  # A cross-origin script cannot send the custom header without CORS.
    try:
        url = urlsplit(origin)
        if (url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or url.password is not None
                or url.path or url.query or url.fragment):
            return False
        _port = url.port
        # Browser-controlled metadata reflects the public page/request pair.
        # A reverse proxy can replace the scheme and host before Flask.
        if site == "same-origin":
            return True
        expected = request.headers.get("X-Forwarded-Proto", request.scheme)
        return url.scheme == expected and url.netloc.lower() == request.host.lower()
    except ValueError:
        return False


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _invalid_constant(_value):
    raise ValueError


def _payload(fields, limit=MAX_BODY):
    if not _origin_allowed():
        raise EditorError("origin",
                          "Редактор не смог подтвердить адрес страницы. Откройте редактор заново. "
                          "Если ошибка появляется через Wiren Board Cloud, попробуйте локальный адрес контроллера.",
                          403)
    if request.mimetype != "application/json":
        raise EditorError("content_type", "Требуется application/json", 415)
    if request.content_length is not None and request.content_length > limit:
        raise EditorError("body_size", "Запрос слишком большой", 413)
    data = request.stream.read(limit + 1)
    if len(data) > limit:
        raise EditorError("body_size", "Запрос слишком большой", 413)
    try:
        body = json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                          parse_constant=_invalid_constant)
        # Reject isolated Unicode surrogates even when supplied as JSON escapes.
        json.dumps(body, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise EditorError("json", "Некорректный JSON") from None
    if not isinstance(body, dict) or body.keys() != fields:
        raise EditorError("fields", "Отсутствуют обязательные поля или переданы лишние")
    return body


def _version(value):
    if type(value) is not int or value < 0:
        raise EditorError("draft_version", "Требуется целая версия черновика")
    return value


def _query_int(name, minimum, maximum):
    raw = request.args.get(name)
    if raw is None:
        return None
    try:
        value = int(raw)
        if minimum <= value <= maximum:
            return value
    except ValueError:
        pass
    raise EditorError("preview_option", "Некорректная настройка предпросмотра")


# Keep quoted CSS strings and escaped characters intact while dropping comments.
_CSS_TOKENS = re.compile(r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\\.|/\*.*?\*/)""", re.S)


def _svg(value, policy):
    if policy.contains(value):
        verified = False
        # The active renderer also emits interaction metadata. An editor
        # image can omit private links and mask visible labels independently.
        try:
            if "<!DOCTYPE" in value:
                raise ExpatError("DTD")
            document = minidom.parseString(value)
            root = document.documentElement
            if root.namespaceURI == "http://www.w3.org/2000/svg" and root.localName == "svg":
                for node in document.getElementsByTagName("*"):
                    for attr in list(node.attributes.values()):
                        if (attr.name.startswith("data-") or attr.localName == "href") and policy.contains(attr.value):
                            node.removeAttributeNode(attr)
                    if node.localName == "style":
                        for child in node.childNodes:
                            if child.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
                                child.data = _CSS_TOKENS.sub(
                                    lambda m: " " if m[0].startswith("/*") else m[0], child.data)
                    if node.localName in ("text", "tspan", "title", "desc"):
                        for child in node.childNodes:
                            if child.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) and policy.contains(child.data):
                                child.data = "•••"
                value = root.toxml()
                verified = True
        except ExpatError:
            pass
        if policy.contains(value, svg_markup=verified):
            raise EditorError("protected_output",
                              "В изображении найден текст, совпадающий со значением из secrets.yaml. "
                              "Изображение скрыто. Черновик открыт, плитки можно редактировать.", 422)
    return Response(value, mimetype="image/svg+xml", headers={
        "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"})


@app.route("/editor/library")
@_route
def library_page():
    from .access import full
    return Response(web._template("library.html").render(
        version=__version__, root="../", view="library", full=full()), mimetype="text/html")


@app.route("/editor")
@app.route("/editor/<name>")
@_route
def editor_page(name=None):
    from .access import full, mode
    view = request.args.get("view", "panels") if name is None else "panels"
    if view == "admin":
        return Response(web._template("editor_admin.html").render(version=__version__, admin_yaml=True, direct=full(), policy=mode()),
                        mimetype="text/html", headers={"X-Frame-Options": "DENY",
                            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"})
    if view == "merge":
        return Response(web._template("diagnostics.html").render(
            merge=True, view=view, full=full(), root="./", version=__version__),
            mimetype="text/html", headers={"Cache-Control": "no-store"})
    return Response(web._template("editor.html").render(
        view=view if view in ("rooms", "screens") else "panels",
        version=__version__, full=full(), root="../" if name is not None else "./"),
        mimetype="text/html")


@app.route("/api/editor/state")
@_route
def editor_state():
    config = _service().active()
    return {"managed": config.get("schema") in MANAGED_SCHEMAS}


@app.route("/api/editor/drafts", methods=["POST"])
@_route
def editor_create():
    _payload(set())
    return _response(_service().create(), 201)


@app.route("/api/editor/drafts/<draft_id>")
@_route
def editor_model(draft_id):
    return _service().model(draft_id)


@app.route("/api/editor/drafts/<draft_id>/topics")
@_route
def editor_topics(draft_id):
    return _service().topics(draft_id)


@app.route("/api/editor/drafts/<draft_id>/switch-channels")
@_route
def editor_switch_channels(draft_id):
    return _service().switch_channels(draft_id)


@app.route("/api/editor/drafts/<draft_id>/operation", methods=["POST"])
@_route
def editor_operation(draft_id):
    body = _payload({"draft_version", "operation"})
    return _service().operation(draft_id, _version(body["draft_version"]), body["operation"],
                                compact=request.args.get("result") == "version",
                                panel_only=request.args.get("result") == "panel")


@app.route("/api/editor/drafts/<draft_id>/undo", methods=["POST"], defaults={"undo": True})
@app.route("/api/editor/drafts/<draft_id>/redo", methods=["POST"], defaults={"undo": False})
@_route
def editor_step(draft_id, undo):
    return _service().step(draft_id, _version(_payload({"draft_version"})["draft_version"]), undo)


@app.route("/api/editor/drafts/<draft_id>/diff")
@_route
def editor_diff(draft_id):
    return _service().diff(draft_id)


@app.route("/api/editor/drafts/<draft_id>/element.svg")
@_route
def editor_element_preview(draft_id):
    name = request.args.get("element", "")
    version = _query_int("draft_version", 0, 2**53 - 1)
    _, safe, policy = _service().preview(draft_id, version)
    tile = safe.data.get("elements", {}).get(name)
    if tile is None:
        raise EditorError("element_unknown", "Элемент не найден", 404)
    safe.data["panels"] = {"library-preview": {"tiles": [dict(tile)], "cols": max(4, int(float(tile.get("w", 1)) + .99))}}
    return _svg(web.render_panel("library-preview", candidate=safe), policy)


@app.route("/api/editor/drafts/<draft_id>/preview/<name>.esp")
@_route
def editor_esp_preview(draft_id, name):
    from . import palette, web_screen, editor_esp
    version = _query_int("draft_version", 0, 2**53 - 1)
    page = _query_int("page", 0, 999) or 0
    candidate, safe, policy = _service().preview(draft_id, version)
    if name not in candidate.panels:
        raise EditorError("panel_unknown", "Панель не найдена", 404)
    layout = web_screen.screen_layout(name, safe)
    wanted = request.args.get("theme") or safe.panels[name].get("theme", safe.get("theme", "light"))
    theme = palette.screen_palette(web.themes.resolve(wanted, safe))
    return editor_esp.render(layout, theme, page, policy)


@app.route("/api/editor/drafts/<draft_id>/preview/<name>.svg")
@_route
def editor_preview(draft_id, name):
    version = _query_int("draft_version", 0, 2**53 - 1)
    cols = _query_int("cols", 1, 12)
    candidate, safe, policy = _service().preview(draft_id, version)
    if name not in candidate.panels:
        raise EditorError("panel_unknown", "Панель не найдена", 404)
    if request.args.get("root_tiles") == "1" and safe.panels[name].get("sections"):
        safe.data["panels"][name] = dict(safe.panels[name], sections=[])
    if request.args.get("regions") != "1":
        return _svg(web.render_panel(name, cols, candidate=safe), policy)
    from .editor_model import address
    raw = candidate.documents.data["panels"][name]
    panel = safe.panels[name]
    sources, regions = {}, []
    parts = panel.get("sections") or []
    for section, part in enumerate(parts or [panel]):
        if not isinstance(part, dict) or "from" in part:
            continue
        origin = raw["sections"][section] if parts else raw
        for i, (conf, item) in enumerate(zip(part.get("tiles") or [], origin.get("tiles") or [])):
            index = section if parts else None
            uid = address(candidate.documents, name, index, i, item)
            if uid and not policy.contains(uid):
                sources[id(conf)] = (index, uid)

    def collect(conf, x, y, w, h, step, cols):
        if id(conf) in sources:
            section, uid = sources[id(conf)]
            regions.append(dict(section=section, id=uid, rect=[x,y,w,h], step=step,
                                fixed=any(k in conf for k in ("row","col")), cols=cols))
    safe._edit_region = collect
    svg = _svg(web.render_panel(name, cols, candidate=safe), policy).get_data(as_text=True)
    return dict(svg=svg, regions=regions, draft_version=version)


@app.route("/api/editor/drafts/<draft_id>/tile/<name>/<stable_id>.svg")
@_route
def editor_tile(draft_id, name, stable_id):
    version = _query_int("draft_version", 0, 2**53 - 1)
    candidate, safe, policy = _service().preview(draft_id, version)
    panel, tile, index = preview_tile(candidate, safe, name, stable_id)
    return _svg(render_tile(panel, tile, index, web.state, web.history, candidate=safe), policy)


@app.route("/api/editor/drafts/<draft_id>/publish", methods=["POST"])
@_route
def editor_publish(draft_id):
    body = _payload({"draft_version"})
    revision = _service().publish(draft_id, _version(body["draft_version"]))
    web.config.reload(force=True)
    return revision


@app.route("/api/editor/drafts/<draft_id>/publication")
@_route
def editor_publication_status(draft_id):
    return _service().publication_status(draft_id)


@app.route("/api/editor/revisions")
@_route
def editor_history():
    editor = _service()
    history = editor.history()
    body = {"revisions": history, "head": history[0]["id"] if history else None}
    return body


@app.route("/api/editor/revisions/delete", methods=["POST"])
@_route
def editor_delete_revision():
    body = _payload({"revision", "base_revision", "confirm"})
    if body["confirm"] is not True or any(not isinstance(body[k], str) or not body[k]
                                          for k in ("revision", "base_revision")):
        raise EditorError("confirmation", "Подтвердите удаление ревизии")
    if body["revision"] == body["base_revision"]:
        raise EditorError("active_revision", "Нельзя удалить активную ревизию", 409)
    store = _service().store()
    try:
        if not store.lock.exists():
            raise RevisionNotFound()
        store.delete_revision(body["revision"], body["base_revision"])
    except RevisionNotFound:
        raise EditorError("revision_unknown", "Ревизия не найдена", 404) from None
    return {"deleted": True}


@app.route("/api/editor/rollback", methods=["POST"])
@_route
def editor_rollback():
    body = _payload({"revision", "base_revision", "confirm"})
    if body["confirm"] is not True or any(
            not isinstance(body[key], str) or not body[key] for key in ("revision", "base_revision")):
        raise EditorError("confirmation", "Требуются ревизия и подтверждение отката")
    revision = _service().rollback(body["revision"], body["base_revision"])
    web.config.reload(force=True)
    return revision

@app.route("/api/editor/drafts/<draft_id>/yaml", methods=["POST"])
@_route
def editor_yaml(draft_id):
    from .editor_yaml import edit
    body = _payload({"draft_version", "file", "text"}, limit=1024 * 1024)
    return edit(_service(), draft_id, _version(body["draft_version"]), body["file"], body["text"])


@app.route("/api/editor/drafts/<draft_id>/yaml/search", methods=["POST"])
@_route
def editor_yaml_search(draft_id):
    from .editor_yaml import search
    body = _payload({"draft_version", "file", "query", "replacement", "apply"})
    return search(_service(), draft_id, _version(body["draft_version"]), body["file"],
                  body["query"], body["replacement"], body["apply"])


@app.route("/api/editor/admin-yaml", methods=["POST"])
@_route
def editor_admin_yaml():
    from .editor_admin import handle
    body = _payload({"op", "base", "file", "changes", "confirm", "ticket"}, limit=4 * 1024 * 1024)
    return handle(_service(), body)
