# -*- coding: utf-8 -*-
"""
API для страницы: публикация в MQTT (белый список из реестра плиток),
списки, кадр и поток камеры. Выделено из web.py в 1.46.

Общее (app, конфиг, история, шаблоны) - в web.py: конфиг и историю
подменяют main() и проверки, поэтому они читаются как web.config,
web.history, а не копируются сюда при импорте.
"""

import json
from flask import Response, abort, request

from . import web
from . import cameras, showcase, stats
from .assemble import resolve_sections
from .const import log
from .lists import ListError, lists
from .registry import writable_of
from .state import state
from .water import water
from .web import _json, app

def allowed_topics():
    """
    Куда демону вообще позволено писать.

    Список выводится из тех же ролей, по которым собираются плитки, а не
    отдельным перебором по типам. Раньше перебора было два, и второй
    отставал: за одну неделю трижды забыли дописать топик - «стоп» у шторы,
    канал require у чипа, команды термостата, - и каждый раз это выглядело
    как «кнопка не работает».

    Открытым шлюзом в MQTT панель быть не должна: брокер на Wiren Board по
    умолчанию без пароля, и писать в него можно что угодно, включая реле
    котла.
    """
    from .catalog import writable_placements
    writable = writable_placements(web.config)
    allowed = set()
    for panel_conf in web.config.panels.values():
        interactive = bool((panel_conf or {}).get("interactive",
                           web.config.get("interactive", False)))
        if not interactive:
            continue
        for _title, tiles, _status, _key in resolve_sections(panel_conf,
                                                             web.config.panels):
            for tile in tiles:
                if writable is None or id(tile) in writable:
                    allowed.update(writable_of(tile, state))
        # Сброс тревоги протечки нажимают и из окна чипа, а чип не плитка
        # и белого списка своего не имеет. Сброс модулей из раздела water -
        # кнопка, которую человек и так нажмёт на самом модуле.
        allowed.update(water.all_resets())
    return allowed


@app.route("/api/publish", methods=["POST"])
def api_publish():
    web.config.reload()
    try:
        body = json.loads(request.get_data(as_text=True) or "{}")
        topic = str(body["topic"])
        value = str(body["value"])
    except (ValueError, KeyError, TypeError):
        return Response('{"error":"нужны поля topic и value"}', status=400,
                        mimetype="application/json")

    return _publish(topic, value)


@app.route("/api/v2/panels/<name>/action", methods=["POST"])
def panel_action(name):
    from .panel_actions import resolve
    if request.args or not request.is_json or showcase.is_demo(name):
        return _json({"error": "управление недоступно"}, 403)
    web.config.reload()
    try:
        topic, value = resolve(web.config, state, web.history, name, request.get_json(silent=True))
    except PermissionError:
        return _json({"error": "действие запрещено"}, 403)
    except LookupError:
        return _json({"error": "обновите панель"}, 409)
    except (ValueError, TypeError, ArithmeticError):
        return _json({"error": "неверная команда"}, 400)
    return _publish(topic, value)


def _publish(topic, value):
    # Витрина тем: прибор выдуманный, нажатие меняет только её состояние.
    if showcase.owns(topic):
        if len(value) > 32:
            return Response('{"error":"слишком длинное значение"}', status=400,
                            mimetype="application/json")
        showcase.publish(topic, value)
        return Response('{"ok":true}', mimetype="application/json")
    if topic not in allowed_topics():
        log.warning("отклонена публикация вне списка разрешённых каналов")
        return Response('{"error":"топик не разрешён"}', status=403,
                        mimetype="application/json")
    if len(value) > 32:
        return Response('{"error":"слишком длинное значение"}', status=400,
                        mimetype="application/json")
    if not web.mqtt_client or not state.connected:
        return Response('{"error":"нет связи с MQTT"}', status=503,
                        mimetype="application/json")

    web.mqtt_client.publish(topic, value)
    log.info("публикация в %s", topic)
    stats.inc("publish")
    return Response('{"ok":true}', mimetype="application/json")


@app.route("/api/list/<name>", methods=["GET", "POST"])
def api_list(name):
    """
    Список целиком (GET) или одно действие над ним (POST).

        POST {"op": "add", "text": "Молоко"}
        POST {"op": "done" | "undo" | "delete", "id": "…"}
        POST {"op": "move", "id": "…", "to": "up" | "down" | "top"}
        POST {"op": "edit", "id": "…", "text": "…"}
        POST {"op": "clear"}            выполненные - сразу, не дожидаясь срока

    Белый список здесь - раздел lists: в config.yaml: писать можно только
    в описанные там списки, и только словами, а не топиками. Ответ на
    любое действие - список после него, чтобы окну не пришлось
    переспрашивать.

    Быстрой команде на iPhone хватает того же адреса с паролем nginx:
    POST на /panel/api/list/shopping с телом {"op":"add","text":"…"}.
    """
    web.config.reload()
    if not lists.known(name):
        return _json({"error": "список %r не описан в config.yaml" % name}, 404)
    if request.method == "POST":
        raw = request.get_data(as_text=True) or ""
        if len(raw) > 4096:
            return _json({"error": "слишком длинный запрос"}, 413)
        try:
            body = json.loads(raw or "{}")
        except ValueError:
            # Быстрые команды иногда шлют текст как есть, а не JSON: такое
            # тело считаем новым пунктом.
            body = {"op": "add", "text": raw}
        if not isinstance(body, dict):
            return _json({"error": "ждём объект JSON"}, 400)
        try:
            lists.apply(name, body)
        except ListError as exc:
            return _json({"error": str(exc)}, exc.status)
        log.info("список %s: %s", name, body.get("op"))
    return _json(lists.view(name))


@app.route("/cam/<name>.jpg")
def cam_jpg(name):
    """
    Один кадр с камеры.

    Кеш браузера здесь работает на нас: адрес плитки меняется раз в
    `refresh` секунд, и в промежутке картинка не перекачивается. Поэтому
    max-age равен как раз этому промежутку - панель перечитывается чаще,
    и без кеша кадр моргал бы при каждой перерисовке.
    """
    web.config.reload()
    cam = cameras.get(name)
    if cam is None:
        abort(404, "камера %r не описана в разделе cameras" % name)
    try:
        data, ctype = cam.snapshot()
    except cameras.CameraError as exc:
        log.warning("%s", exc)
        # 502, а не 500: не мы сломались, а прибор за нами. Страница по
        # этому коду показывает заглушку и продолжает пробовать.
        return Response(str(exc), status=502, mimetype="text/plain")
    # ?live=1 - полноэкранный просмотр снимками, там кеш только мешает.
    if request.args.get("live") in ("1", "true", "yes"):
        cache = "no-store"
    else:
        cache = "max-age=%d" % int(cam.refresh)
    # HiWatch отдаёт `image/jpeg; charset="UTF-8"` - кавычки в типе ломали
    # data:-адрес кадра в заставке (1.68); параметры типа кадру не нужны
    ctype = (str(ctype or "").split(";")[0].strip() or "image/jpeg")
    return Response(data, mimetype=ctype, headers={"Cache-Control": cache})


def _screen_stream_options():
    """Параметры ужатого потока для ESP32; None - обычный поток браузера."""
    if "width" not in request.args and "fps" not in request.args:
        return None
    try:
        width = int(request.args.get("width", 480))
        fps = float(request.args.get("fps", 5))
    except (TypeError, ValueError):
        raise ValueError("width и fps должны быть числами")
    if not 160 <= width <= 480:
        raise ValueError("width должен быть от 160 до 480")
    if not 1 <= fps <= 6:
        raise ValueError("fps должен быть от 1 до 6")
    return width, fps


@app.route("/cam/<name>.mjpeg")
def cam_stream(name):
    """
    Поток MJPEG: без параметров как есть, с width/fps - ужатый для ESP32.

    Соединение живёт, пока открыто окно, и всё это время занимает поток
    waitress - отсюда и ограничение на число одновременных просмотров, и
    срок жизни одного соединения. Страница переподключается сама.
    """
    web.config.reload()
    cam = cameras.get(name)
    if cam is None:
        abort(404, "камера %r не описана в разделе cameras" % name)
    try:
        options = _screen_stream_options()
    except ValueError as exc:
        return Response(str(exc), status=400, mimetype="text/plain")
    if not cameras.acquire_slot():
        return Response("сейчас смотрят слишком много камер",
                        status=503, mimetype="text/plain")
    try:
        gen, ctype = cam.screen_stream(*options) if options else cam.stream()
    except cameras.CameraError as exc:
        cameras.release_slot()
        log.warning("%s", exc)
        return Response(str(exc), status=502, mimetype="text/plain")

    def body():
        try:
            for chunk in gen:
                yield chunk
        finally:
            # Закрыть генератор = закрыть ответ камеры. Иначе при обрыве
            # клиента мог освободиться слот, но остаться исходящий MJPEG.
            close = getattr(gen, "close", None)
            if close:
                close()
            cameras.release_slot()

    return Response(body(), mimetype=ctype, direct_passthrough=True,
                    headers={"Cache-Control": "no-store",
                             "X-Accel-Buffering": "no"})


def _catalog(*, local=False):
    from .catalog import Catalog
    return Catalog(web.config, state, allowed_topics(), local=local)


from .mcp_admin import enabled as mcp_enabled


def mcp_catalog():
    """Внутренний вызов. Сетевой транспорт подключается отдельно."""
    web.config.reload()
    with web.config._lock:
        if not mcp_enabled(web.config):
            raise PermissionError("disabled")
        return _catalog().export()


def perform_action(uid, name, args, request_id=""):
    """Перепроверяем разрешения по текущему конфигу перед отправкой."""
    web.config.reload()
    with web.config._lock:
        if not mcp_enabled(web.config):
            raise PermissionError("disabled")
        from .device_actions import single
        return single(_catalog(), uid, name, args, request_id)


@app.route("/api/v2/panels/<name>", methods=["GET"])
def panel_v2(name):
    web.config.reload()
    with web.config._lock:
        if web.config.get("v2_enabled", True) is not True or name not in web.config.panels:
            abort(404)
        cols = request.args.get("cols", type=int)
        if request.args.get("version", "2") not in ("2", "2.1"):
            return _json({"error": "unsupported_version", "supported": ["2", "2.1"]}, 406)
        return _json(_catalog(local=True).panel(name, cols if cols and 1 <= cols <= 12 else None,
                                      request.args.get("lang")))


@app.route("/api/voice/panels/<name>/catalog")
def voice_catalog(name):
    from .voice import enabled, preview
    web.config.reload()
    with web.config._lock:
        if not enabled(web.config, name):
            abort(404)
        from .display_access import restrict
        screen = request.args.get("screen")
        projection = preview(web.config, name, state, allowed_topics(), screen=screen)
        if not projection.get("panel_access"):
            restrict(web.config, screen, name, projection)
        response = _json(projection)
        response.cache_control.private = True
        return response


@app.route("/api/voice/panels/<name>/plan", methods=["POST"])
def voice_plan(name):
    from .voice_control import handle
    return handle(name, False)


@app.route("/api/voice/panels/<name>/execute", methods=["POST"])
def voice_execute(name):
    from .voice_control import handle
    return handle(name, True)
