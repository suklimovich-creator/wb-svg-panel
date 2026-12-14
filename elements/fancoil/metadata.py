"""Описание элемента fancoil."""
from ..fields import LOOK, POWER, SCALE, TEMPERATURE, VIEW

KIND = "fancoil"
ROLES = ('switch', 'mode', 'fan', 'fan_state', 'target', 'current', 'state')
EDITOR_BINDINGS = {}
EDITOR_PROPERTIES = {**SCALE, **POWER, **TEMPERATURE, 'look': LOOK, 'view': VIEW, 'spin': ('Вращение вентилятора', 'boolean'),
                'modes': ('Режимы', 'json', '{"0":"Охлаждение"}'), 'fans': ('Скорости', 'json', '{"0":"Авто"}'),
                'fan_states': ('Состояния вентилятора', 'json', '{"4":"Остановлен"}')}
SVG_TEMPLATE = "devices.tile_fancoil"
ESP = {'type': 'info', 'skip_without_state': False}

STATES = {"power": ("switch", "power"), "current": ("current", "temperature"),
          "target": ("target", "temperature"), "mode": ("mode", "option"), "fan": ("fan", "option")}
ACTIONS = {"set_power": ("switch", "on", "boolean"),
           "set_target": ("target", "temperature", "temperature"),
           "set_mode": ("mode", "mode", "option"), "set_fan": ("fan", "fan", "option")}
