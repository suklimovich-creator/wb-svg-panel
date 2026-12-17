"""Доступ по ID размещённой плитки. В каталоге нет событий, задач и снимков."""
import base64
import datetime as dt
import math

from . import cameras
from .calendars import calendars
from .lists import lists, MAX_TEXT
from .semantics import number, unavailable
from .tiles import parse_series
from .tiles_today import _cal_names


def forecast(conf, state):
    device = conf.get("device") or "weather"

    def snap(key):
        return state.snapshot("%s/%s" % (device, key))

    def raw(key):
        s = snap(key)
        return None if unavailable(s) else s["raw"]

    def series(key, size):
        values = parse_series(raw(key), size)
        return [v if v is not None and math.isfinite(v) else None for v in values]

    def start(key):
        try:
            return dt.datetime.fromisoformat(str(raw(key))).isoformat()
        except ValueError:
            return None

    temps = series("temp_series", 24)
    if not any(t is not None for t in temps):
        temps = [number(snap("temp_%02d" % i)) for i in range(24)]
    return dict(connected=bool(state.connected), forecast_ok=number(snap("forecast_ok")),
                temperature=number(snap("temperature")), humidity=number(snap("humidity")),
                windspeed=number(snap("windspeed")), pressure=number(snap("pressure")),
                hourly=dict(start=start("forecast_start"), temperature=temps,
                            code=series("code_series", 24), precipitation=series("precip_series", 24),
                            probability=series("precip_prob_series", 24)),
                daily=dict(start=start("daily_start"), minimum=series("daily_tmin_series", 7),
                           maximum=series("daily_tmax_series", 7), code=series("daily_code_series", 7),
                           precipitation=series("daily_precip_series", 7)))


def agenda(names):
    tz = calendars.tz()
    today = dt.datetime.now(tz).date()
    days = []
    for day in (today, today + dt.timedelta(days=1)):
        events = calendars.day(names, day)
        days.append(dict(date=day.isoformat(), more=max(0, len(events)-100),
                         events=[dict(title=e["title"][:300], all_day=e["all_day"],
                                      start=e["start"].astimezone(tz).isoformat(),
                                      end=e["end"].astimezone(tz).isoformat()) for e in events[:100]]))
    return dict(days=days, unavailable=sum(not calendars.status(n)["ok"] for n in names))


def snapshot(cam):
    from vendor.py_http_mcp_server.content import McpContent
    if not cameras.acquire_slot():
        raise ValueError("busy")
    try:
        data, _ = cam.snapshot()
        jpeg = cameras.screen_jpeg(data, 640)
        return McpContent.create_image(base64.b64encode(jpeg).decode("ascii"), "image/jpeg")
    finally:
        cameras.release_slot()


def action(param, rule):
    return dict(type="object", properties={param: rule}, required=[param], additionalProperties=False)


class Service:
    def __init__(self, meta, conf, state):
        self.meta, self.conf, self.state = meta, conf, state
        self.bound = {}
        self.reads = []
        kind = meta.KIND
        self.name = str(conf.get("list") or "") if kind in ("list", "today") else ""
        if self.name and lists.known(self.name):
            self.reads.append("get_list")
        if kind in ("today", "agenda"):
            self.names = _cal_names(conf.get("calendars"))
            if self.names:
                self.reads.append("get_agenda")
        if "get_forecast" in meta.SERVICE_READS and (kind != "clock" or conf.get("view") != "clock"):
            self.reads.append("get_forecast")
        if kind == "camera":
            self.camera = str(conf.get("camera") or conf.get("name") or "")
            source = cameras.all_confs().get(self.camera)
            if isinstance(source, dict) and source.get("mcp_snapshot") is True:
                self.reads.append("get_snapshot")

    def read(self):
        if "get_forecast" in self.reads:
            s = self.state.snapshot("%s/temperature" % (self.conf.get("device") or "weather"))
            reason = unavailable(s) if self.state.connected else "disconnected"
            return {"temperature": dict(value=None if reason else number(s), reason=reason, kind="temperature")}
        return {"available": dict(value=bool(self.reads), kind="boolean", reason=None)}

    def actions(self, allowed):
        if "get_list" not in self.reads or lists.writable():
            return {}
        result = {"add_item": action("text", dict(type="string", maxLength=MAX_TEXT))}
        for name, group in (("complete_item", "open"), ("reopen_item", "done")):
            result[name] = action("item", dict(type="string", group=group))
        return result

    def execute(self, name, args):
        if name == "get_forecast":
            return forecast(self.conf, self.state)
        if name == "get_agenda":
            return agenda(self.names)
        if name == "get_list":
            view = lists.view(self.name)
            return {k: [dict(id=i["id"], text=i["text"]) for i in view[k]] for k in ("open", "done")}
        if name == "add_item":
            text = args["text"]
            if not text.strip() or len(text) > MAX_TEXT:
                raise ValueError("text")
            item = lists.add(self.name, text)
            return dict(id=item["id"], saved=not lists.save_error)
        if name in ("complete_item", "reopen_item"):
            lists.done(self.name, args["item"], name == "complete_item")
            return dict(id=args["item"], saved=not lists.save_error)
        raise PermissionError()


def service_call(uid, name, args=None):
    from . import web
    from .web_api import _catalog, mcp_enabled
    from .capabilities import validate
    web.config.reload()
    with web.config._lock:
        if not mcp_enabled(web.config):
            raise PermissionError()
        catalog = _catalog()
        entry = catalog.items.get(uid, {})
        service = catalog.services.get(uid)
        if not service or entry.get("conflict"):
            raise PermissionError()
        if name not in service.reads:
            schema = entry["actions"].get(name)
            if not schema:
                raise PermissionError()
            validate(schema, args)
        if name != "get_snapshot":
            return service.execute(name, args)
        camera = cameras.get(service.camera)
    # Не держим блокировку конфигурации во время сетевого запроса.
    return snapshot(camera)
