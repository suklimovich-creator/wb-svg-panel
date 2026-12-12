# -*- coding: utf-8 -*-
"""
Активности (с 1.96): порядок списка, уровень бейджа, «отложить», ttl,
вышедший таймер, белый список действий. Время подставное - проверка
не ждёт ни секунды.

    python3 tests/activity_check.py
"""

import os
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wbpanel.activity import Activity, ActivityError  # noqa: E402
from wbpanel.assemble import prepare  # noqa: E402

now = [1000.0]
sent = []
a = Activity(path=os.path.join(tempfile.mkdtemp(), "a.json"), clock=lambda: now[0])
a.publish = lambda t, p, r=False: sent.append((t, p, r))
a.allowed = lambda: {"/devices/gate/controls/open/on"}
fails = []


def check(cond, what):
    if not cond:
        fails.append(what)
        print("НЕТ:", what)


def ids():
    return [i["id"] for i in a.view()["items"]]


check(a.view()["max"] == "none", "пустой список - серый бейдж")
a.notify({"id": "wash", "title": "Стирка готова"})
now[0] += 10
a.notify({"id": "leak", "severity": "alarm", "title": "Протечка", "camera": "hall",
          "actions": [{"label": "Открыть", "topic": "/devices/gate/controls/open/on"},
                      {"label": "Чужое", "topic": "/devices/x/controls/y/on"}]})
t1 = a.timer_add({"name": "Чай", "duration": 900})
t2 = a.timer_add({"name": "Паста", "duration": 60})
v = a.view()
check(ids() == ["wash", "leak", t1, t2], "порядок: события по времени, таймеры снизу, ближний последним")
check(v["max"] == "alarm" and v["count"] == 2, "бейдж по максимуму, таймеры в счёт не идут")
check(v["items"][1]["snapshot"] == "/cam/hall.jpg", "кадр камеры")
check("topic" not in v["items"][1]["actions"][0], "топики экранам не отдаются")
check(sent[-1][0] == "wb-svg-panel/activity/rev" and sent[-1][2], "ревизия retained")

a.apply("leak", {"op": "action", "n": 0})
check(sent[-1][:2] == ("/devices/gate/controls/open/on", "1"), "действие публикует свой топик")
try:
    a.apply("leak", {"op": "action", "n": 1})
    check(False, "топик вне белого списка отклонён")
except ActivityError as exc:
    check(exc.status == 403, "топик вне белого списка - 403")

a.apply("leak", {"op": "snooze", "min": 5})
check(a.view()["max"] == "info", "отложенное не красит бейдж")
check(ids()[1] == "leak", "отложенное остаётся на месте")
now[0] += 301
v = a.view()
check(v["max"] == "alarm", "после срока «отложить» снова тревога")
check(ids()[:2] == ["wash", "leak"], "вернувшееся встаёт по новому времени")

done = [i for i in v["items"] if i["id"] == t2][0]
check(done["done"] and done["left"] == 0, "таймер вышел")
check(v["count"] == 3, "вышедший таймер - в счёте")
a.timer_op(t2, {"op": "add", "sec": 60})
check(not [i for i in a.view()["items"] if i["id"] == t2][0]["done"], "+1 мин перезапускает")
a.timer_op(t1, {"op": "pause"})
now[0] += 1000
check([i for i in a.view()["items"] if i["id"] == t1][0]["left"] > 0, "пауза держит остаток")
a.timer_op(t1, {"op": "stop"})
check(t1 not in ids(), "стоп убирает таймер")

a.notify({"id": "ring", "title": "Звонок", "ttl": 30})
now[0] += 31
check("ring" not in ids(), "ttl убирает уведомление")
a.notify({"id": "wash", "clear": True})
check("wash" not in ids(), "clear по id")
a.on_message("wb-svg-panel/notify", "Просто текст")
check(any(i.get("title") == "Просто текст" for i in a.view()["items"]), "строка из MQTT - info")

b = Activity(path=a.path, clock=lambda: now[0])
check([i["id"] for i in b.view()["items"]] == ids(), "список переживает перезапуск")

# Высота области включает фактические CSS-размеры строк, «+», поля и
# промежутки. На узком экране CSS-пиксели переводятся в единицы viewBox:
# иначе область вдвое меньше содержимого и появляется обрезанный «+».
def area_height(count, viewport=0, measured=0):
    result = prepare({}, SimpleNamespace(connected=True), {}, cols=4,
                     all_panels={}, activities=True, activity_count=count,
                     activity_height=measured, viewport=viewport, cfg={})
    return result[-1]["act_area"]["h"]


check([area_height(n) for n in (0, 1, 2, 5)] == [100, 120, 196, 320],
      "CSS-высота списка учитывает пустое состояние, строки и кнопку «+»")
check([area_height(n, 370) for n in (0, 1, 2, 5)] == [206, 248, 404, 660],
      "высота списка переведена из CSS-пикселей в масштаб SVG")
check(area_height(1, 370) > area_height(0, 370) and
      area_height(2, 370) > area_height(1, 370),
      "добавление таймера увеличивает область, а не обрезает список")
check([area_height(1, 370, h) for h in (156, 232, 500)] == [322, 478, 1030],
      "фактическая высота раскрытого HTML передаётся в SVG без стартового cap")
check(area_height(2, 370, 156) < area_height(2, 370, 232),
      "сворачивание строки уменьшает область и сдвигает нижние разделы обратно")

print("activity_check:", "OK" if not fails else "%d ошибок" % len(fails))
sys.exit(1 if fails else 0)
