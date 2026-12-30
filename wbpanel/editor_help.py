"""Static reference generated from the same contracts as the library editor."""
from .contracts import describe
from .editor_bindings import schema_fields
from .editor_settings import PANEL_FIELDS, SECTION_FIELDS
from .registry import REGISTRY


def handbook(doc):
    from .editor_yaml import ROOT
    pages = {}
    labels = dict(title="Название", cols="Число колонок, 1–12", theme="Тема оформления",
                  tiles="Список плиток", sections="Разделы панели", panels="Панели",
                  elements="Библиотека элементов", rooms="Комнаты", screens="Экраны",
                  voice="Голосовое управление", interactive="Разрешить управление",
                  voice_button="Показывать микрофон", show_status="Показывать состояние",
                  hidden="Скрыть из списка", room="ID комнаты", description="Описание",
                  tabs="Вкладки", accordion="Сворачиваемые разделы", screensaver="Заставка",
                  swipe="Листание жестом", pad_close="Закрытие пульта",
                  live_controls="Обновление элементов", tile_gestures="Жесты плиток",
                  section_mode="Вид разделов", v2_enabled="Панели V2",
                  mcp_enabled="Разрешить MCP", mcp_port="Порт MCP", mcp_diagnostics="Диагностика MCP",
                  mode="Режим доступа", language="Язык", recognition="Ввод команд",
                  devices="Разрешённые устройства", switches="Разрешённые выключатели",
                  speak="Озвучивать ответ", element="ID из библиотеки", id="ID экземпляра",
                  w="Ширина", h="Высота", icon="Иконка", template="Шаблон вида")
    choices = dict(mode=["off", "preview", "control", "panel"], language=["auto", "ru", "en"],
                   recognition=["text", "browser"])
    for key in ("interactive", "hidden", "show_status", "voice_button", "speak", "mcp_enabled",
                "mcp_diagnostics", "live_controls", "tile_gestures", "v2_enabled"):
        choices[key] = ["true", "false"]
    scopes = {"root": ROOT, "panel": PANEL_FIELDS | {"tiles", "sections", "room", "description", "interactive"},
              "section": SECTION_FIELDS | {"tiles"}, "voice": {"mode", "language", "recognition", "devices",
                                                              "switches", "speak", "panels"},
              "tile": {"element", "id", "title", "w", "h", "icon", "template"}}
    for scope, keys in scopes.items():
        pages[scope] = {k: [labels[k], choices.get(k, [])] for k in sorted(keys)}
    for kind, cls in sorted(REGISTRY.items()):
        fields = {}
        contract = describe(cls)
        required = {b["field"] for b in contract["bindings"] if b["required"]}
        for k, (label, field, *args) in schema_fields(doc, {"type": kind}).items():
            options = args if field == "choice" else ["true", "false"] if field == "boolean" else []
            hint = {"channel": "канал MQTT", "topic": "топик MQTT", "json": "JSON",
                    "size": "размер в ячейках", "nonnegative": "число от 0"}.get(field)
            if k in required:
                label += " · обязательная роль"
            if hint:
                label += " · " + hint
            if field == "json" and args:
                label += " · " + str(args[0])
            fields[k] = [label, options]
        pages["type:" + kind] = fields
    for scope in ("tile", *("type:" + kind for kind in REGISTRY)):
        pages[scope]["type"] = ["Тип элемента", sorted(REGISTRY)]
    return pages
