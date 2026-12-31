# -*- coding: utf-8 -*-
"""
Каждый адрес демона отвечает и не падает (с 1.46): страницы, картинки
панелей и плиток, график, API списков, публикация, темы, проверка
конфига, статистика. Без сети и MQTT - на выдуманных приборах
(tests/fixtures), как tests/render_check.py.

    python3 tests/render_check.py && python3 tests/routes_check.py

Новый адрес в web*.py без строки здесь - ошибка: проверка сверяет список
ниже с картой адресов Flask.
"""

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fixtures"))

import env  # noqa: E402  (fixtures/env.py)

web, palette, cfg, sent = env.setup(freeze_time=True)
client = web.app.test_client()

# Маршруты прошивок проверяются на пустом временном хранилище; содержимое,
# SHA-256 и скачивание .bin отдельно покрывает tests/firmware_check.py.
from wbpanel import web_firmware  # noqa: E402
from wbpanel.firmware import FirmwareStore  # noqa: E402
web_firmware.store = FirmwareStore(tempfile.mkdtemp())

# Обои стекла своей картинкой (1.50): адрес с ключом - из картинки панели.
_wall = client.get("/gal.svg?theme=glass").get_data(as_text=True)
_wall = _wall.split('data-wall-img="', 1)[1].split('"', 1)[0] if 'data-wall-img="' in _wall else "wall/none.jpg"

# Заставка (1.57): резкая картинка - адрес из настроек страницы панели.
_page = client.get("/gal.html").get_data(as_text=True)
_sharp = _page.split('"saver_img": "', 1)[1].split('"', 1)[0] if '"saver_img": "' in _page else "wall/none-s.jpg"

# (метод, адрес, тело, допустимые ответы, что должно быть в ответе)
CASES = [
    ("POST", "/api/voice/panels/gal/plan", {}, (403,), ""),
    ("POST", "/api/voice/panels/gal/execute", {}, (403,), ""),
    ("GET", "/voice/gal", None, (404,), ""),
    ("GET", "/api/voice/panels/gal/catalog", None, (404,), ""),
    ("GET", "/" + _wall, None, (200,), ""),
    ("GET", "/" + _sharp, None, (200,), ""),
    ("GET", "/gal.html", None, (200,), '"pad_close": 120'),
    ("GET", "/obj.svg", None, (200,), 'data-list-font="19"'),
    ("GET", "/gal.html", None, (200,), '"saver_panel": "obj"'),
    ("GET", "/gal.svg?theme=glass&inline=1", None, (200,), 'data:image/jpeg;base64,'),
    # демо своей панели (1.54): demo_panels: [gal] в fixtures/showcase.yaml
    ("GET", "/_demo-gal.html", None, (200,), "_demo-gal"),
    ("GET", "/_demo-gal.svg", None, (200,), "/devices/_demo_"),
    ("GET", "/_demo-misc.svg", None, (404,), ""),
    ("GET", "/tile/_demo-gal/0.svg?w=390&h=844&view=pad", None, (200,), "<svg"),
    ("GET", "/wall/0123456789ab.jpg", None, (404,), ""),
    ("GET", "/", None, (200,), "gal"),
    ("GET", "/healthz", None, (200,), ""),
    ("GET", "/manifest.webmanifest", None, (200,), "name"),
    ("GET", "/icon.svg", None, (200,), "<svg"),
    ("GET", "/docs", None, (200, 404), ""),
    ("GET", "/gal.html", None, (200,), "static/js/core.js"),
    ("GET", "/_demo.html", None, (200,), "static/js/update.js"),
    ("GET", "/gal.svg", None, (200,), 'data-main="1"'),
    ("GET", "/gal.svg?nav=1.2&lite=1&theme=glass", None, (200,), 'data-nav="menu"'),
    ("GET", "/obj.svg?cols=3&mode=tabs", None, (200,), "<svg"),
    ("GET", "/_demo.svg", None, (200,), "<svg"),
    ("GET", "/nope.svg", None, (404,), ""),
    ("GET", "/nope.html", None, (200, 404), ""),
    ("GET", "/tile/gal/0.svg?w=390&h=844&view=pad", None, (200,), "<svg"),
    ("GET", "/tile/fcs/0.svg?w=390&h=844&view=pad", None, (200,), "<svg"),
    ("GET", "/tile/gal/999.svg", None, (404,), ""),
    ("GET", "/chart.svg?channel=msw/Temperature&title=t&range=6h", None, (200,), "<svg"),
    ("GET", "/chart.svg", None, (400,), ""),
    ("GET", "/themes", None, (200,), ""),
    ("POST", "/api/theme/draft", {"theme": {"title": "проба", "extends": "light",
                                            "vars": {"tile": "#FFEEDD"}}}, (200,), "draft"),
    ("POST", "/api/theme/draft", "не json", (400,), ""),
    ("GET", "/channels", None, (200,), ""),
    ("GET", "/check", None, (200,), ""),
    ("GET", "/extensions", None, (200,), "Расширения"),
    ("GET", "/vosk", None, (200,), "Vosk"),
    ("GET", "/vosk-assets/unknown/ru-022.tar.gz", None, (404,), ""),
    ("POST", "/extensions", {}, (403,), ""),
    ("GET", "/integrations/mcp", None, (200,), "MCP"),
    ("GET", "/stats", None, (200,), ""),
    ("GET", "/api/list/shopping", None, (200,), "open"),
    ("POST", "/api/list/shopping", {"op": "add", "text": "проверка"}, (200,), "проверка"),
    ("POST", "/api/list/shopping", {"op": "nope"}, (400,), ""),
    ("GET", "/api/list/nope", None, (404,), ""),
    ("GET", "/api/activity", None, (200,), '"items"'),
    ("POST", "/api/activity", {"title": "Проверка", "severity": "warning"}, (200,), "Проверка"),
    ("POST", "/api/activity", {"severity": "nope"}, (400,), ""),
    ("POST", "/api/activity/nope", {"op": "dismiss"}, (404,), ""),
    ("POST", "/api/timer", {"name": "Чай", "duration": 60}, (200,), "Чай"),
    ("POST", "/api/timer", {"duration": 0}, (400,), ""),
    ("POST", "/api/timer/nope", {"op": "stop"}, (404,), ""),
    ("GET", "/api/v2/panels/gal", None, (200,), ""),
    ("POST", "/api/v2/panels/gal/action", {}, (400,), "error"),
    ("POST", "/api/publish", {"topic": "/devices/sw/controls/K1/on", "value": "1"}, (200,), "ok"),
    ("POST", "/api/publish", {"topic": "/devices/evil/controls/x/on", "value": "1"}, (403,), ""),
    ("POST", "/api/publish", {}, (400,), ""),
    ("GET", "/cam/nope.jpg", None, (404,), ""),
    ("GET", "/cam/nope.mjpeg", None, (404,), ""),
    ("GET", "/glyph/faucet.svg?open=1&color=%23D9433C&size=120", None, (200,), 'class="fct'),
    ("GET", "/glyph/puck.svg?wet=1", None, (200,), "puck wet"),
    ("GET", "/glyph/calpage.svg?day=17&wd=%D1%81%D0%B1&size=30", None, (200,), "СБ"),
    ("GET", "/glyph/nope.svg", None, (404,), ""),
    ("GET", "/static/panel.css", None, (200,), ""),
    ("GET", "/static/js/core.js", None, (200,), ""),
    # Раскладка для настенного экрана esp32-panel (1.70)
    ("GET", "/screen-start", None, (200,), "screen-start.js"),
    ("GET", "/api/display/unknown", None, (404,), ""),
    ("GET", "/api/screen/misc", None, (200,), '"type":"dimmer"'),
    # С 1.77 сцены - одна плитка-набор, а не плитка на каждую клавишу.
    ("GET", "/api/screen/scn", None, (200,), '"type":"scenes"'),
    ("GET", "/api/screen/scn", None, (200,), '"icon":"moon"'),
    ("GET", "/api/screen/misc", None, (200,), '"light":true'),
    ("GET", "/api/screen/clim", None, (200,), '"type":"info"'),
    ("GET", "/api/screen/clim", None, (200,), '"kind":"climate"'),
    ("GET", "/api/screen/nope/chart/0", None, (404,), ""),
    # Палитра экрана по ролям (1.78)
    ("GET", "/api/screen/misc/theme", None, (200,), '"tile.background":"#'),
    ("GET", "/api/screen/nope/theme", None, (404,), ""),
    ("GET", "/api/screen/misc/screensaver/chart/0", None, (404,), ""),
    ("GET", "/api/screen/nope/today/0", None, (404,), ""),
    ("GET", "/api/screen/misc/screensaver/today/0", None, (404,), ""),
    ("GET", "/api/screen/nope", None, (404,), ""),
    # Единый манифест OTA esp32-panel (1.77.5).
    ("GET", "/fw/firmware.json", None, (200,), '"latest": null'),
    ("GET", "/fw/esp32-panel-9.9.9.bin", None, (404,), ""),
]

#: Адреса, которые проверяются выше (правила Flask).
COVERED = {"/access", "/vosk", "/vosk-assets/<bundle>/<name>", "/extensions", "/api/voice/panels/<name>/plan", "/api/voice/panels/<name>/execute", "/voice/<name>", "/api/voice/panels/<name>/catalog", "/integrations/mcp", "/", "/healthz", "/manifest.webmanifest", "/icon.svg", "/docs",
           "/<name>.html", "/<name>.svg", "/tile/<name>/<int:index>.svg", "/chart.svg",
           "/themes", "/api/theme/draft", "/channels", "/check", "/stats",
           "/api/list/<name>", "/api/publish", "/cam/<name>.jpg", "/cam/<name>.mjpeg",
           "/glyph/<name>.svg", "/static/<path:filename>", "/wall/<key>.jpg",
           "/api/v2/panels/<name>", "/api/v2/panels/<name>/action",
           "/screen-start", "/api/display/<name>",
           "/api/screen/<name>", "/api/screen/<name>/chart/<int:index>",
           "/api/screen/<name>/theme",
           "/api/screen/<name>/screensaver/chart/<int:index>",
           "/api/screen/<name>/today/<int:index>",
           "/api/screen/<name>/screensaver/today/<int:index>",
           "/fw/firmware.json", "/fw/<name>.bin",
           "/api/activity", "/api/activity/<item_id>", "/api/timer", "/api/timer/<item_id>"}

# Managed success, malformed payloads and conflict cases are exercised in
# editor_ui_check.run() below. Keep these routes in the same coverage map.
COVERED.update({
    "/diagnostics", "/api/diagnostics", "/api/diagnostics/duplicates",
    "/editor", "/editor/library", "/editor/<name>", "/api/editor/state", "/api/editor/drafts",
    "/api/editor/drafts/<draft_id>/switch-channels",
    "/api/editor/drafts/<draft_id>/yaml",
    "/api/editor/drafts/<draft_id>/yaml/search",
    "/api/editor/admin-yaml",
    "/api/editor/drafts/<draft_id>/topics",
    "/api/editor/drafts/<draft_id>", "/api/editor/drafts/<draft_id>/operation",
    "/api/editor/drafts/<draft_id>/diff", "/api/editor/drafts/<draft_id>/preview/<name>.svg",
    "/api/editor/drafts/<draft_id>/undo", "/api/editor/drafts/<draft_id>/redo",
    "/api/editor/drafts/<draft_id>/preview/<name>.esp",
    "/api/editor/drafts/<draft_id>/tile/<name>/<stable_id>.svg", "/api/editor/drafts/<draft_id>/element.svg",
    "/api/editor/drafts/<draft_id>/publication", "/api/editor/revisions/delete",
    "/api/editor/drafts/<draft_id>/publish", "/api/editor/revisions", "/api/editor/rollback",
})


def main():
    bad = 0
    for method, url, body, statuses, needle in CASES:
        kw = {}
        if body is not None:
            kw["data"] = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
            kw["content_type"] = "application/json"
        try:
            r = client.open(url, method=method, **kw)
            text = r.get_data().decode("utf-8", "replace")
            good = r.status_code in statuses and (not needle or needle in text)
            note = "%d" % r.status_code
        except Exception as exc:  # noqa: BLE001
            good, note = False, "исключение %s: %s" % (type(exc).__name__, exc)
        if not good:
            bad += 1
            print("FAIL %-6s %-55s %s (ждали %s%s)" % (method, url, note, statuses,
                                                       ", «%s»" % needle if needle else ""))
    rules = {str(r) for r in web.app.url_map.iter_rules()}
    home = client.get("/").get_data(as_text=True)
    assert home.index('href="diagnostics"') < home.index('id="g"')
    assert home.index('href="healthz"') < home.index('id="g"')
    assert client.get("/diagnostics").status_code == 200
    url = "/api/diagnostics"
    assert client.post(url + "/duplicates").status_code == 403
    headers = {"X-WB-Editor": "1"}
    sample = dict(mode="V2", text="test", metrics=[None]*10)
    assert client.post(url, json=sample).status_code == 403
    assert client.post(url, headers=headers, json={}).status_code == 400
    for i in range(21):
        sample["text"] = str(i)
        assert client.post(url, headers=headers, json=sample).status_code == 201
    saved = client.get(url).get_json()
    assert len(saved) == 20 and saved[-1]["text"] == "1"
    assert client.post(url, headers=headers, json={"delete": saved[0]["id"]}).status_code == 200
    assert len(client.get(url).get_json()) == 19
    missing = sorted(rules - COVERED - {"/_log"})
    if missing:
        bad += 1
        print("FAIL адреса без проверки в tests/routes_check.py: %s" % ", ".join(missing))
    # Демо: ни одного настоящего топика в картинке, и нажатие не уходит в брокер.
    import re as _re
    demo_svg = client.get("/_demo-gal.svg").get_data(as_text=True)
    real = [t for t in _re.findall(r'data-(?:topic|bright|temp|target|ac-[a-z-]+|mode-topic|stop|reset)="([^"]*/[^"]*)"',
                                     demo_svg) if not t.startswith("/devices/_demo_")]
    n_sent = len(sent)
    topic = _re.search(r'data-kind="switch"[^>]*data-topic="([^"]+)"', demo_svg).group(1)
    r = client.post("/api/publish", data=json.dumps({"topic": topic, "value": "1"}),
                    content_type="application/json")
    if real or r.status_code != 200 or len(sent) != n_sent:
        bad += 1
        print("FAIL демо: настоящие топики %s, ответ %d, ушло в брокер %d" % (real[:3], r.status_code, len(sent) - n_sent))
    if not any(t == "/devices/sw/controls/K1/on" for t, _v in sent):
        bad += 1
        print("FAIL публикация не дошла до брокера")
    # 1.58: заставка - дело панели: общая только на panels:, своя у панели
    # важнее, на самой панели заставки её нет, ширина - cols панели
    _keep = cfg.get("screensaver")
    cfg.data["screensaver"] = {"after": "5m", "panel": "obj", "panels": ["gal"]}
    _i = [web.idle_of(cfg.panels.get(n) or {}, n)["saver"] for n in ("gal", "ac_light", "obj")]
    _own = web.idle_of({"screensaver": "1m", "cols": 6}, "ac_light")
    cfg.data["screensaver"] = _keep
    if _i != [300, 0, 0] or _own["saver"] != 60 or _own["cols"] != 6:
        print("FAIL заставка по панелям:", _i, _own)
        bad += 1

    # 1.63: from: списком и сборная панель внутри сборной
    from wbpanel.assemble import resolve_sections as _rs
    _ps = {"a": {"tiles": [{"type": "switch"}], "status": [{"leak": "all"}]},
           "b": {"tiles": [{"type": "dimmer"}, {"type": "light"}]},
           "ab": {"sections": [{"from": ["a", "b"]}]}}
    _r1 = _rs({"sections": [{"from": ["a", "b"], "title": "Т"}]}, _ps)
    _r2 = _rs({"sections": [{"from": "ab", "title": "Т"}]}, _ps)
    if [len(_r1[0][1]), _r1[0][1][1].get("type"), _r1[0][3], len(_r1[0][2].get("status") or [])] != [4, "header", "a-b", 1] or len(_r2[0][1]) != 3:
        print("FAIL from списком:", _r1, _r2)
        bad += 1
    # 1.61: !secret и !include, перечитывание по правке secrets.yaml
    import tempfile, time as _t
    from wbpanel.config import Config as _C
    _d = tempfile.mkdtemp()
    with open(os.path.join(_d, "config.yaml"), "w") as _f:
        _f.write("cams: {hall: !secret cam}\ncal: !include cal.yaml\nt: /sprut/${sid}/x\nu: a ${nope} b\npanels: {}\n")
    with open(os.path.join(_d, "secrets.yaml"), "w") as _f:
        _f.write("cam: A\nics: B\nsid: 77\n")
    with open(os.path.join(_d, "cal.yaml"), "w") as _f:
        _f.write("home: !secret ics\n")
    _c = _C(os.path.join(_d, "config.yaml"))
    _a = (_c.data["cams"]["hall"], _c.data["cal"]["home"])
    _t.sleep(1.1)
    with open(os.path.join(_d, "secrets.yaml"), "w") as _f:
        _f.write("cam: C\nics: D\nsid: 77\n")
    _c.reload()
    if (_c.data["t"], _c.data["u"]) != ("/sprut/77/x", "a ${nope} b"):
        print("FAIL ${имя}:", _c.data["t"], _c.data["u"])
        bad += 1
    if _a != ("A", "B") or (_c.data["cams"]["hall"], _c.data["cal"]["home"]) != ("C", "D"):
        print("FAIL секреты:", _a, _c.data)
        bad += 1
    from editor_ui_check import run as check_editor
    assert "editor_cli migrate" in client.get("/editor").get_data(as_text=True)
    assert not client.get("/api/editor/state").get_json()["managed"]
    assert client.get("/api/editor/drafts/unknown/switch-channels").status_code == 404
    assert client.get("/api/editor/drafts/unknown/topics").status_code == 404
    assert client.post("/api/editor/drafts/unknown/yaml/search", json={}).status_code == 403
    assert client.post("/api/editor/admin-yaml", json={}).status_code == 403
    assert client.post("/api/editor/drafts", json={}, headers={"X-WB-Editor": "1"}).status_code == 409
    check_editor()
    from editor_settings_check import run as check_settings
    check_settings()
    from editor_structure_check import run as check_structure
    check_structure()
    print("адресов: %d, проверок: %d%s" % (len(rules), len(CASES),
                                            ", ошибок: %d" % bad if bad else " - всё отвечает"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
