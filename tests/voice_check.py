"""VOICE-1…4 на синтетической конфигурации, без брокера."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env

web, _, _, sent = env.setup(freeze_time=False)
from wbpanel.config import Config
from wbpanel.state import state
from elements.voice_ru import ACTIONS, RULES, RU
from wbpanel.registry import REGISTRY

DATA = """
schema: 3
rooms: {living: Гостиная, bed: Спальня, kids: Детская, kitchen: Кухня, private: Секретная}
elements:
  lamp: {type: light, title: Лента, channel_switch: led/K, channel_brightness: led/B, room: living, aliases: [Люстра]}
panels:
  home:
    title: Дом
    interactive: true
    tiles:
      - {element: lamp, title: Подсветка}
      - {id: cover, type: roller, title: Римская штора, channel: ro/pos, inverted: true, room: bed}
      - {id: t, type: thermostat, title: Батарея, room: kids, channel_target: heat/set, target_min: 10, target_max: 28, step: 0.5}
      - {id: d, type: dimmer, title: Стол, channel: k/K, channel_brightness: k/B, room: kitchen}
      - {id: s, type: switch, title: Розетка, room: kitchen, channel: raw/plug}
      - {id: private, type: switch, title: 'http://private/stream', channel: raw/secret}
      - {id: timer, type: clock, title: Часы}
  view:
    interactive: false
    sections:
      - from: home
  copy:
    interactive: true
    sections:
      - from: home
  other:
    interactive: true
    tiles:
      - {id: other, type: switch, title: Чужая, channel: sw/K2}
"""
OPT = "voice: {mode: preview, panels: [home, copy, view]}\n"
url = "/api/voice/panels/home/catalog"
if "--serve" in sys.argv:
    web.app.add_url_rule("/_log", "voice_log", lambda: json.dumps(sent))
client = web.app.test_client()
with tempfile.TemporaryDirectory() as root:
    path = Path(root) / "config.yaml"

    def config(data):
        path.write_text(data, encoding="utf-8")
        web.config = Config(str(path))

    for opt in ["", "voice: {mode: control, panels: [home]}\n", "voice: true\n"]:
        config(DATA + opt)
        assert client.get(url + "?mode=preview").status_code == 404
    config(DATA + OPT)
    for panel in ["view", "other", "missing"]:
        assert client.get(url.replace("home", panel)).status_code == 404
        assert client.get("/voice/" + panel).status_code == 404
    assert client.get("/voice/home").status_code == 200
    assert b'"voice": true' in client.get("/home.html").data
    response = client.get(url)
    assert response.status_code == 200 and response.cache_control.no_store and response.cache_control.private
    body = response.get_json()
    assert body["elements"] == client.get(url.replace("home", "copy")).get_json()["elements"]
    for s in ["led/", "raw/", "http:", "private", "Чужая", "Секретная", "state", "command_topic"]:
        assert s not in response.get_data(as_text=True), s
    assert len(body["elements"]) == 5, body["elements"]
    for kind, actions in ACTIONS.items():
        meta = REGISTRY[kind].element.metadata
        for action in actions:
            if action in ("set_mode", "set_fan", "press_key", "close_valve"):
                assert action in RU["labels"] and meta.ACTIONS[action][2] in ("option", "key", "close")
                continue
            if action == "run_scene":
                assert kind in ("scene", "scenes") and action in RU["labels"]
                continue
            assert any(r[1] == action and r[2] == meta.ACTIONS[action][1] for r in RULES)
    state.on_message("led/B", "45")
    assert client.get(url).get_json()["revision"] == body["revision"]
    config(DATA.replace("led/B", "led/C") + OPT)
    assert client.get(url).get_json()["revision"] != body["revision"]
    config(DATA + OPT)
    assert client.post(url).status_code == 405
    subprocess.run(["node", str(Path(__file__).with_suffix(".js"))], check=True,
                   input=json.dumps(body).encode())
    assert not sent
    if "--serve" in sys.argv:
        config(DATA.replace("  home:\n", "  home:\n    voice_button: true\n") + OPT.replace("mode: preview", "mode: preview, recognition: browser"))
        if "--vosk" in sys.argv:
            from wbpanel import vosk_lab
            import os
            import shutil
            bundle = Path(root) / "data" / vosk_lab.BUNDLE
            bundle.mkdir(parents=True)
            for filename in vosk_lab.FILES:
                if os.environ.get("TEST_VOSK_DIR"):
                    shutil.copyfile(Path(os.environ["TEST_VOSK_DIR"]) / filename, bundle / filename)
                else:
                    (bundle / filename).touch()
        web.app.run(host="127.0.0.1", port=8876, use_reloader=False)
    config(DATA)
    assert client.get(url).status_code == 404
print("VOICE preview OK")
