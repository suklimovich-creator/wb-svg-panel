"""Проверки MCP-1…6 и V2-1 без брокера."""
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import env


def rejects(error, fn, *args):
    try:
        fn(*args)
    except error:
        return
    raise AssertionError("ожидался отказ: %s" % error)


def check(root):
    web, _, _, sent = env.setup(freeze_time=False)
    from wbpanel import registry, web_api, web_screen
    from wbpanel.config import Config
    from wbpanel.state import state
    from wbpanel.capabilities import validate
    act = web_api.perform_action
    client = web.app.test_client()
    path = root / "config.yaml"
    data = """
schema: 3
rooms: {hall: Холл}
elements:
  lamp: {type: switch, room: hall, aliases: [Люстра], channel: sw/K1, invert: true}
  unused: {type: switch, channel: sw/K2}
panels:
  home:
    interactive: true
    tiles:
      - {id: main, element: lamp, w: 1.5}
      - {id: d, type: dimmer, channel_brightness: raw/b/level, command_topic_brightness: raw/b/set, bright_max: 254}
      - {id: t, type: thermostat, channel_target: heat/set, target_min: 10, target_max: 28, scale_max: 20, step: 0.5}
      - {id: s, type: value, channel: msw/Temperature}
      - {id: c, type: camera, camera: 'http://private/stream', title: 'http://private'}
  view:
    interactive: false
    sections:
      - from: home
"""
    path.write_text(data)
    cfg = web.config = Config(str(path))
    url = "/api/v2/panels/"
    assert client.get(url+"home").status_code == 200
    path.write_text(data + "v2_enabled: false\n")
    assert client.get(url+"home").status_code == 404
    assert b'"renderer": "v1"' in client.get("/home.html?renderer=v2").data
    rejects(PermissionError, web_api.mcp_catalog)
    path.write_text(data + "mcp_enabled: true\nv2_enabled: true\n")
    state.on_message("/devices/sw/controls/K1", "offline")
    state.on_message("raw/b/level", "127")
    exported = web_api.mcp_catalog()
    items = {e["id"]: e for e in exported["elements"]}
    assert len(items) == 4 and exported["rooms"]["hall"] == "Холл"
    lamp = items["library:lamp"]
    assert lamp["room"] == "hall" and lamp["aliases"] == ["Люстра"]
    assert lamp["panels"] == ["home", "view"] and lamp["state"]["power"]["value"] is None
    sw, dim, thermo = cfg.panels["home"]["tiles"][:3]
    assert not registry.build(sw, state)["data"]["on"]
    assert registry.build(thermo, state)["data"]["enabled"] is None
    assert items["inline:home:s"]["actions"] == {}
    assert items["inline:home:d"]["state"]["brightness"]["value"] == 50
    assert client.get(url+"home?version=3").status_code == 406
    base = client.get(url+"home?version=2.1").get_json()
    assert base["contract"]["locale"] == "ru"
    assert client.get(url+"home?lang=xx").get_json() == base
    assert client.get(url+"home?cols=3").get_json()["revision"] != base["revision"]
    state.on_message("raw/b/level", "254")
    changed = client.get(url+"home?version=2").get_json()
    assert changed["sections"] != base["sections"] and changed["revision"] == base["revision"]
    state.on_message("raw/b/level", "127")
    for name in ("home", "view"):
        result = client.get(url+name).get_json()
        tiles = result["sections"][0]["blocks"][0]["tiles"]
        assert result["version"] == 2 and tiles[0]["w"] == 3
        assert bool(tiles[0]["actions"]) == (name == "home")
        assert result["interactive"] == (name == "home")
        assert len({t["slot"] for t in tiles}) == len(tiles)
        assert tiles[0]["id"] == "library:lamp"
        assert not tiles[-1]["supported"]
        for secret in ("sw/K1", "private", "raw/b", "/devices/", "command_topic"):
            assert secret not in json.dumps([exported, result])
    for args in ({"on":1}, {"on":"true"}, {"on":True,"topic":"x"}):
        rejects(ValueError, act, "library:lamp", "set_power", args)
    for x in (False, 9, 29, 21.1, float("nan"), float("inf")):
        rejects(ValueError, act, "inline:home:t", "set_target", {"temperature":x})
    rejects(ValueError, validate, {"properties":{"p":{"type":"number","minimum":0,
            "maximum":3,"enum":[1,3]}}}, {"p":2})
    rejects(PermissionError, act, "inline:home:s", "set_power", {"on":True})
    assert not sent
    assert act("library:lamp", "set_power", {"on":True})["confirmed"] is False
    assert sent[-1] == ["/devices/sw/controls/K1/on","0"]
    act("inline:home:t", "set_target", {"temperature":23.5})
    assert sent[-1][1] == "23.5"
    act("inline:home:d", "set_brightness", {"percent":50})
    assert sent[-1] == ["raw/b/set","127"]
    assert web_screen.screen_tile(dim, 4)["max"] == 254
    state.meta["raw/b/level"] = {"minValue":"10","maxValue":"200","minStep":"2"}
    act("inline:home:d","set_brightness",{"percent":50})
    assert sent[-1][1] == "106"
    assert web_screen.screen_tile(dim, 4)["pad"]["min"] == 10
    assert registry.build(dim, state)["pad"]["bright_max"] == "200.0"
    state.meta["raw/b/level"]["readonly"] = "1"
    assert "raw/b/set" not in web_api.allowed_topics()
    rejects(PermissionError, act, "inline:home:d","set_brightness",{"percent":50})
    state.meta["sprut/test/1"] = {"type":"On","write":"false"}
    sprut = {"type":"switch","service":"sprut/test"}
    assert not registry.writable_of(sprut,state)
    state.meta["sprut/test/1"]["write"] = "true"
    assert registry.writable_of(sprut,state) == {"sprut/test/1/set"}
    state.meta["locked/K1"] = {"readonly": "true"}
    assert not registry.writable_of({"type": "switch", "source": "raw", "channel": "other",
        "command_topic": "/devices/locked/controls/K1/on"}, state)
    # Sprut отдаёт запрет записи текущего положения независимо от цели.
    from wbpanel.commands import build as build_cmd
    base = "Sprut.hub-XXXXXXXX_1/accessories/341/13/"
    current, target = base + "16", base + "15"
    dest = target + "/set"
    state.on_message(current + "/type", "CurrentPosition")
    state.on_message(current + "/write", "false")
    state.on_message(current, "100")
    state.on_message(target + "/type", "TargetPosition")
    for kind in ("roller", "curtain"):
        cover = dict(type=kind, channel=current, command_topic=dest)
        state.on_message(target + "/write", "true")
        assert registry.writable_of(cover, state) == {dest}
        tile = registry.build(cover, state)
        cmd, _ = build_cmd(tile["zones"], tile["bound"], tile["data"], tile["pad"])
        assert cmd["topic"] == dest and cmd["off"] == "0" and cmd["on"] == "100"
        for other in (current + "/set", base + "17/set", dest.replace("/13/", "/12/")):
            assert not registry.writable_of(dict(cover, command_topic=other), state)
        state.meta[dest] = {"readonly": "true"}
        assert not registry.writable_of(cover, state)
        del state.meta[dest]
        for flag in ("false", ""):
            state.on_message(target + "/write", flag)
            assert not registry.writable_of(cover, state)
    state.stamps["sw/K1"] = 0
    state.values["sw/K1"] = "1"
    assert web_api.mcp_catalog()["elements"][0]["state"]["power"]["reason"] == "stale"
    state.connected = False
    rejects(ConnectionError, act, "library:lamp","set_power",{"on":False})
    state.connected = True
    path.write_text("mcp_enabled: true\npanels: {a: {tiles: [{type: switch, channel: sw/K1}]}}")
    assert web_api.mcp_catalog()["diagnostics"][0]["reason"] == "missing_id"
    rejects(PermissionError, act, "library:lamp","set_power",{"on":False})
    assert len(sent) == 4


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("OK MCP-1…6, V2-1")
