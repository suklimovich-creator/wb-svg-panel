# -*- coding: utf-8 -*-
"""
Активности: уведомления трёх уровней и таймеры - общий список для всех
экранов (телефон, ESP32). Источник правды - демон; экраны только
показывают список и шлют действия по id.

Уровни: info - только в списке; warning - ещё и строка сверху экрана;
alarm - экран сам переходит к списку и раскрывает строку. Вышедший
таймер ведёт себя как alarm.

Порядок списка один для всех экранов: уведомления по времени появления,
затем таймеры по убыванию остатка - самый скоро заканчивающийся в самом
низу. Отложенные остаются на месте.

Таймер хранится моментом окончания end, а не остатком: переживает
перезапуск демона и экрана, остаток каждый экран считает сам.

Дополнительное действие уведомления - публикация value в topic. Писать
можно только в топики из белого списка (те же, что у плиток, плюс
activity.allow в config.yaml): брокер Wiren Board обычно без пароля, а
уведомление может прислать кто угодно в сети.

Входы: MQTT <topic> (по умолчанию wb-svg-panel/notify) с JSON
уведомления и POST /api/activity. Изменения отмечаются ревизией: она же
retained в <topic>/../activity/rev, по ней экран ESP32 перечитывает список.
"""

import json
import os
import threading
import time
import uuid

from .const import BASE_DIR, log

SEVERITIES = ("info", "warning", "alarm")
RANK = {"none": 0, "info": 1, "warning": 2, "alarm": 3}
MAX_ITEMS = 60
MAX_TIMERS = 8
MAX_TIMER_SEC = 24 * 3600
SNOOZE_MAX_MIN = 24 * 60
DEFAULT_TOPIC = "wb-svg-panel/notify"


class ActivityError(Exception):
    def __init__(self, message, status=400):
        Exception.__init__(self, message)
        self.status = status


def _text(value, limit):
    value = "" if value is None else str(value)
    return " ".join(value.split())[:limit]


class Activity(object):
    """Один экземпляр на процесс."""

    def __init__(self, path=None, clock=time.time):
        self.path = path or os.path.join(BASE_DIR, "data", "activity.json")
        self.clock = clock
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.items = []
        self.rev = 1
        self.config = None
        # publish(topic, payload, retain) - задаётся после подключения к брокеру.
        self.publish = None
        # Разрешённые топики действий: функция, чтобы белый список плиток
        # считался на момент нажатия, а не при старте.
        self.allowed = lambda: set()
        self.save_error = None
        self._edges = {}
        self._load()

    # ------------------------------------------------------------------
    def configure(self, config):
        self.config = config
        path = config.get("activity_file") if config else None
        if path and path != self.path:
            with self.lock:
                self.path = str(path)
                self._load()

    def conf(self):
        raw = (self.config.get("activity") if self.config else None) or {}
        return raw if isinstance(raw, dict) else {}

    def topic(self):
        return str(self.conf().get("topic") or DEFAULT_TOPIC).rstrip("/")

    def rev_topic(self):
        base = self.topic().rsplit("/", 1)[0] if "/" in self.topic() else self.topic()
        return base + "/activity/rev"

    # ------------------------------------------------------------------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, IOError, ValueError):
            data = {}
        items = data.get("items") if isinstance(data, dict) else None
        self.items = [i for i in (items or []) if isinstance(i, dict) and i.get("id")]
        self.rev = int(data.get("rev") or 1) if isinstance(data, dict) else 1

    def _save(self):
        try:
            folder = os.path.dirname(self.path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"rev": self.rev, "items": self.items}, fh,
                          ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
            self.save_error = None
        except (OSError, IOError) as exc:
            self.save_error = str(exc)
            log.error("активности: не записан %s: %s", self.path, exc)

    def _changed(self):
        self.rev += 1
        self._save()
        self.cond.notify_all()
        if self.publish:
            try:
                self.publish(self.rev_topic(), str(self.rev), True)
            except Exception:                          # noqa: BLE001
                log.exception("активности: ревизия не опубликована")

    def _find(self, item_id):
        for item in self.items:
            if item["id"] == str(item_id):
                return item
        raise ActivityError("нет активности %s" % item_id, 404)

    # ------------------------------------------------------------------
    #  состояние во времени
    # ------------------------------------------------------------------
    def _left(self, t, now):
        if t.get("paused_left") is not None:
            return max(0.0, float(t["paused_left"]))
        return max(0.0, float(t["end"]) - now)

    def _done(self, t, now):
        return t.get("paused_left") is None and float(t["end"]) <= now

    def tick(self):
        """Сроки: вышедшие таймеры, конец «отложить», ttl. Зовётся раз в
        секунду из своего потока и перед каждым чтением."""
        now = self.clock()
        changed = False
        with self.lock:
            keep = []
            for item in self.items:
                if item.get("kind") == "timer":
                    done = self._done(item, now)
                    if done and not item.get("done"):
                        item["done"] = True
                        item["t"] = float(item["end"])
                        changed = True
                        log.info("таймер %s вышел", item.get("name") or item["id"])
                else:
                    if item.get("expires") and float(item["expires"]) <= now:
                        changed = True
                        continue
                    snz = item.get("snoozed_until")
                    if snz and float(snz) <= now:
                        item["snoozed_until"] = None
                        item["t"] = now
                        changed = True
                keep.append(item)
            self.items = keep
            if changed:
                self._changed()
        return changed

    # ------------------------------------------------------------------
    #  уведомления
    # ------------------------------------------------------------------
    def notify(self, body):
        if not isinstance(body, dict):
            raise ActivityError("ждём объект JSON")
        item_id = _text(body.get("id"), 64) or "n-" + uuid.uuid4().hex[:8]
        if body.get("clear"):
            with self.lock:
                before = len(self.items)
                self.items = [i for i in self.items if i["id"] != item_id]
                if len(self.items) != before:
                    self._changed()
            return None
        sev = str(body.get("severity") or "info")
        if sev not in SEVERITIES:
            raise ActivityError("severity: info, warning или alarm")
        title = _text(body.get("title"), 80)
        if not title:
            raise ActivityError("нужно поле title")
        actions = []
        for a in (body.get("actions") or [])[:3]:
            if isinstance(a, dict) and a.get("topic") and a.get("label"):
                actions.append({"label": _text(a["label"], 32),
                                "topic": str(a["topic"])[:160],
                                "value": str(a.get("value", "1"))[:32]})
        now = self.clock()
        item = {"id": item_id, "kind": "note", "severity": sev, "title": title,
                "text": _text(body.get("text"), 240),
                "source": _text(body.get("source"), 60),
                "icon": _text(body.get("icon"), 24),
                "camera": _text(body.get("camera"), 40),
                "actions": actions, "t": now, "snoozed_until": None}
        ttl = body.get("ttl")
        try:
            ttl = float(ttl or 0)
        except (TypeError, ValueError):
            ttl = 0
        if ttl > 0:
            item["expires"] = now + ttl
        with self.lock:
            old = next((i for i in self.items if i["id"] == item_id), None)
            if old is not None:
                # Повтор с тем же id обновляет строку, а не поднимает новую:
                # датчик, шлющий тревогу каждую минуту, не плодит список.
                if old.get("severity") == sev and old.get("title") == title:
                    item["t"] = old.get("t", now)
                    item["snoozed_until"] = old.get("snoozed_until")
                self.items.remove(old)
            self.items.append(item)
            notes = [i for i in self.items if i.get("kind") != "timer"]
            if len(notes) > MAX_ITEMS:
                drop = min(notes, key=lambda i: (RANK.get(i.get("severity"), 0), i.get("t", 0)))
                self.items.remove(drop)
            self._changed()
        log.info("активность %s: %s %s", item_id, sev, title)
        return item_id

    def on_message(self, topic, payload):
        """MQTT <topic>: JSON уведомления. True, если топик наш."""
        if topic != self.topic():
            return False
        try:
            body = json.loads(payload)
            self.notify(body if isinstance(body, dict) else {"title": str(body)})
        except ValueError:
            # Сценарию проще прислать строку: такое сообщение - info.
            if payload.strip():
                self.notify({"title": payload})
        except ActivityError as exc:
            log.warning("активность из MQTT не принята: %s", exc)
        return True

    def allowed_topic(self, topic):
        if topic in self.allowed():
            return True
        for pattern in self.conf().get("allow") or []:
            pattern = str(pattern)
            if pattern == topic or (pattern.endswith("#") and topic.startswith(pattern[:-1])):
                return True
        return False

    def apply(self, item_id, body):
        """Действие над уведомлением: dismiss, snooze {min}, action {n}."""
        op = str((body or {}).get("op") or "")
        with self.lock:
            item = self._find(item_id)
            if item.get("kind") == "timer":
                return self.timer_op(item_id, body)
            if op == "dismiss":
                self.items.remove(item)
            elif op == "snooze":
                try:
                    minutes = int(body.get("min", 5))
                except (TypeError, ValueError):
                    raise ActivityError("min - целое число минут")
                minutes = max(0, min(SNOOZE_MAX_MIN, minutes))
                item["snoozed_until"] = self.clock() + minutes * 60 if minutes else None
                if not minutes:
                    item["t"] = self.clock()
            elif op == "action":
                try:
                    action = item["actions"][int(body.get("n", 0))]
                except (IndexError, TypeError, ValueError, KeyError):
                    raise ActivityError("нет такого действия", 404)
                if not self.allowed_topic(action["topic"]):
                    log.warning("действие активности: топик %s не разрешён", action["topic"])
                    raise ActivityError("топик не разрешён", 403)
                if not self.publish:
                    raise ActivityError("нет связи с MQTT", 503)
                self.publish(action["topic"], action["value"], False)
                log.info("действие активности %s: %s = %s", item_id,
                         action["topic"], action["value"])
                return
            else:
                raise ActivityError("op: dismiss, snooze или action")
            self._changed()

    # ------------------------------------------------------------------
    #  таймеры
    # ------------------------------------------------------------------
    def timer_add(self, body):
        try:
            sec = int(float((body or {}).get("duration", 0)))
        except (TypeError, ValueError):
            raise ActivityError("duration - секунды")
        if sec <= 0 or sec > MAX_TIMER_SEC:
            raise ActivityError("duration: от 1 с до 24 ч")
        now = self.clock()
        with self.lock:
            timers = [i for i in self.items if i.get("kind") == "timer"]
            if len(timers) >= MAX_TIMERS:
                raise ActivityError("не больше %d таймеров" % MAX_TIMERS, 409)
            item = {"id": "tm-" + uuid.uuid4().hex[:8], "kind": "timer",
                    "name": _text(body.get("name"), 24), "duration": sec,
                    "end": now + sec, "paused_left": None, "t": now, "done": False}
            self.items.append(item)
            self._changed()
        log.info("таймер %s на %d с", item["name"] or item["id"], sec)
        return item["id"]

    def timer_op(self, item_id, body):
        op = str((body or {}).get("op") or "")
        now = self.clock()
        with self.lock:
            t = self._find(item_id)
            if t.get("kind") != "timer":
                raise ActivityError("это не таймер")
            if op == "stop":
                self.items.remove(t)
            elif op == "pause" and t.get("paused_left") is None and not t.get("done"):
                t["paused_left"] = self._left(t, now)
            elif op == "resume" and t.get("paused_left") is not None:
                t["end"] = now + float(t["paused_left"])
                t["paused_left"] = None
            elif op == "add":
                try:
                    sec = max(1, min(MAX_TIMER_SEC, int(body.get("sec", 60))))
                except (TypeError, ValueError):
                    raise ActivityError("sec - секунды")
                if t.get("done"):
                    # «+1 мин» у вышедшего таймера - новый короткий отсчёт.
                    t.update(done=False, end=now + sec, duration=sec, t=now, paused_left=None)
                elif t.get("paused_left") is not None:
                    t["paused_left"] = float(t["paused_left"]) + sec
                    t["duration"] = int(t["duration"]) + sec
                else:
                    t["end"] = float(t["end"]) + sec
                    t["duration"] = int(t["duration"]) + sec
            elif op in ("pause", "resume"):
                return
            else:
                raise ActivityError("op: pause, resume, add или stop")
            self._changed()

    # ------------------------------------------------------------------
    #  чтение
    # ------------------------------------------------------------------
    def view(self):
        """Список для экранов в общем порядке, с готовыми max и count."""
        self.tick()
        now = self.clock()
        with self.lock:
            notes = sorted((i for i in self.items if i.get("kind") != "timer"),
                           key=lambda i: i.get("t", 0))
            timers = sorted((i for i in self.items if i.get("kind") == "timer"),
                            key=lambda i: (-self._left(i, now), i.get("t", 0)))
            out, top, count = [], "none", 0
            for i in notes:
                snoozed = bool(i.get("snoozed_until"))
                row = {k: i.get(k) for k in ("id", "kind", "severity", "title", "text",
                                             "source", "icon", "camera", "t",
                                             "snoozed_until")}
                row["actions"] = [{"label": a["label"]} for a in i.get("actions") or []]
                if i.get("camera"):
                    from urllib.parse import quote
                    base = "/cam/%s" % quote(str(i["camera"]), safe="")
                    row["snapshot"] = base + ".jpg"
                    row["stream"] = base + ".mjpeg?width=480&fps=5"
                out.append(row)
                if not snoozed:
                    count += 1
                    if RANK[i["severity"]] > RANK[top]:
                        top = i["severity"]
            for t in timers:
                done = bool(t.get("done"))
                out.append({"id": t["id"], "kind": "timer", "name": t.get("name") or "",
                            "duration": t["duration"], "end": t["end"],
                            "paused_left": t.get("paused_left"), "done": done,
                            "left": round(self._left(t, now), 1), "t": t.get("t")})
                if done:
                    count += 1
                    top = "alarm"
            return {"rev": self.rev, "now": round(now, 3), "max": top,
                    "count": count, "items": out}

    def wait(self, since, timeout):
        """Долгий опрос: вернуться, как только ревизия станет больше since."""
        deadline = self.clock() + timeout
        with self.cond:
            while self.rev <= since:
                left = deadline - self.clock()
                if left <= 0:
                    break
                self.cond.wait(min(left, 1.0))
                self.tick()

    def loop(self, stop):
        while not stop.wait(1.0):
            try:
                self.tick()
            except Exception:                          # noqa: BLE001
                log.exception("активности: сбой проверки сроков")


activity = Activity()
