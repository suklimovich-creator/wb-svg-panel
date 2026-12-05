# -*- coding: utf-8 -*-
"""
API активностей (с 1.96): список уведомлений и таймеров, действия над
ними. Логика и хранение - в activity.py, здесь только разбор запроса.

    GET  /api/activity[?since=<rev>&wait=25]  список; с since - долгий опрос
    POST /api/activity                        новое уведомление (как MQTT)
    POST /api/activity/<id>  {"op": "dismiss" | "snooze", "min": 5 | "action", "n": 0}
    POST /api/timer          {"name": "Чай", "duration": 300}
    POST /api/timer/<id>     {"op": "pause" | "resume" | "add" | "stop", "sec": 60}

Ответ на любое действие - список после него.
"""

import json

from flask import request

from .activity import ActivityError, activity
from .web import _json, app
from .web_api import allowed_topics

# Кнопка уведомления пишет туда же, куда кнопки плиток, и не дальше.
activity.allowed = allowed_topics


def _body():
    raw = request.get_data(as_text=True) or ""
    if len(raw) > 4096:
        raise ActivityError("слишком длинный запрос", 413)
    try:
        body = json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise ActivityError("тело - не JSON")
    if not isinstance(body, dict):
        raise ActivityError("ждём объект JSON")
    return body


def _run(fn):
    try:
        fn()
    except ActivityError as exc:
        return _json({"error": str(exc)}, exc.status)
    return _json(activity.view())


@app.route("/api/activity", methods=["GET", "POST"])
def api_activity():
    if request.method == "POST":
        return _run(lambda: activity.notify(_body()))
    since = request.args.get("since", type=int)
    if since is not None:
        # Долгий опрос держит поток сервера: не дольше 25 с, как /panel/watch.
        activity.wait(since, max(0, min(25, request.args.get("wait", 20, type=int))))
    return _json(activity.view())


@app.route("/api/activity/<item_id>", methods=["POST"])
def api_activity_op(item_id):
    return _run(lambda: activity.apply(item_id, _body()))


@app.route("/api/timer", methods=["POST"])
def api_timer_add():
    return _run(lambda: activity.timer_add(_body()))


@app.route("/api/timer/<item_id>", methods=["POST"])
def api_timer_op(item_id):
    return _run(lambda: activity.timer_op(item_id, _body()))
