"""Локальный MCP на отдельном порту с общим состоянием основного демона."""
import hmac
import os
import inspect
from typing import Any
from contextlib import contextmanager

from .const import log


def authorization(token):
    if not token.isascii() or not token.isprintable() or len(token) < 32 or token.split() != [token]:
        raise ValueError("WB_MCP_TOKEN")
    return ("Bearer " + token).encode("ascii")


def application(token, writable=False, port=8099):
    from vendor.py_http_mcp_server import McpServer
    from .web_api import mcp_catalog, perform_action
    expected = authorization(token)

    def authorized(request):
        return hmac.compare_digest((request.header("Authorization") or "").encode(), expected)

    server = McpServer(require_authorization=True, authenticator=authorized,
                       stateless_mode=True, enable_tasks_extension=False,
                       enable_http_logging=False, max_request_body_bytes=65536,
                       allowed_origins={"http://127.0.0.1:%s" % port},
                       cache_scope="private")

    def invoke(fn, *args):
        try:
            return fn(*args)
        except PermissionError:
            raise ValueError("Доступ запрещён или MCP отключён") from None
        except ConnectionError:
            raise ValueError("Нет подтверждения отправки MQTT") from None
        except Exception:
            raise ValueError("Проверьте конфигурацию и параметры действия") from None

    @server.tool()
    def list_rooms() -> dict[str, Any]:
        """Справочник комнат."""
        return invoke(mcp_catalog)["rooms"]

    @server.tool()
    def find_elements(query: str = "", room: str = "") -> dict[str, Any]:
        """Поиск по ID, названию, типу, псевдониму и точному ID комнаты."""
        data = invoke(mcp_catalog)
        found = []
        for e in data["elements"]:
            fields = [e["id"], e["type"], e["title"] or ""] + e["aliases"]
            if room and room != e["room"]:
                continue
            if any(query.casefold() in f.casefold() for f in fields):
                if not writable:
                    e["actions"] = {}
                found.append(e)
        return {"elements": found, "diagnostics": data["diagnostics"]}

    @server.tool()
    def get_states(ids: list[str]) -> dict[str, Any]:
        """Текущие состояния по стабильным ID из find_elements."""
        wanted = set(ids)
        return {e["id"]: e["state"] for e in invoke(mcp_catalog)["elements"]
                if e["id"] in wanted}

    if writable:
        @server.tool()
        def set_power(uid: str, on: bool) -> dict[str, Any]:
            """Установить питание. sent не подтверждает физическое переключение."""
            return invoke(perform_action, uid, "set_power", {"on": on})

        @server.tool()
        def set_brightness(uid: str, percent: float) -> dict[str, Any]:
            """Задать яркость 0…100 % без отдельного включения."""
            return invoke(perform_action, uid, "set_brightness", {"percent": percent})

        @server.tool()
        def set_target(uid: str, temperature: float) -> dict[str, Any]:
            """Задать уставку термостата в °C с учётом допустимого шага."""
            return invoke(perform_action, uid, "set_target", {"temperature": temperature})

        @server.tool()
        def set_color_temperature(uid: str, kelvin: float) -> dict[str, Any]:
            """Цветовая температура света в кельвинах."""
            return invoke(perform_action, uid, "set_color_temperature", {"kelvin": kelvin})

        @server.tool()
        def run_scene(uid: str, scene: str = "") -> dict[str, Any]:
            """Запустить сцену один раз. Для набора укажите имя из enum."""
            return invoke(perform_action, uid, "run_scene", {"scene": scene} if scene else {})

        @server.tool()
        def set_position(uid: str, percent: float) -> dict[str, Any]:
            """Степень открытия шторы от 0 до 100 %."""
            return invoke(perform_action, uid, "set_position", {"percent": percent})

        @server.tool()
        def move_cover(uid: str, direction: str) -> dict[str, Any]:
            """Команда приводу open, close или stop согласно каталогу."""
            return invoke(perform_action, uid, "move_cover", {"direction": direction})

    functions = [list_rooms, find_elements, get_states]
    if writable:
        functions += [set_power, set_brightness, set_target, set_color_temperature,
                      run_scene, set_position, move_cover]
    tools = {fn.__name__: fn for fn in functions}

    # Стандартный binder приводит 1 к True. Проверяем исходный JSON до вызова.
    @server.method("tools/call")
    def call(params):
        try:
            fn = tools[params["name"]]
            args = params.get("arguments", {})
            if not isinstance(args, dict):
                raise TypeError
            for key, value in inspect.signature(fn).bind(**args).arguments.items():
                tp = fn.__annotations__[key]
                if tp == list[str]:
                    valid = isinstance(value, list) and all(type(v) is str for v in value)
                elif tp is float:
                    valid = type(value) in (float, int)
                else:
                    valid = type(value) is tp
                if not valid:
                    raise TypeError
            return server.processor.format_tool_result(fn(**args))
        except (KeyError, TypeError):
            message = "Неизвестный инструмент или неверные аргументы"
        except ValueError as exc:
            message = str(exc)
        return {"content": [{"type": "text", "text": message}], "isError": True}

    return server


_status = {"running": False, "write": False, "port": None, "error": False}


def status():
    return dict(_status)


@contextmanager
def listener(cfg):
    """Отказ дополнительного порта не останавливает V1."""
    _status.update(running=False, write=False, port=None, error=False)
    if cfg.get("mcp_enabled") is not True:
        yield None
        return
    try:
        port = int(cfg.get("mcp_port", 8099))
        if not 1 <= port <= 65535:
            raise ValueError("port")
        writable = os.environ.get("WB_MCP_WRITE") == "1"
        server = application(os.environ.get("WB_MCP_TOKEN", ""), writable, port)
        http = server.start(host="127.0.0.1", port=port)
    except Exception as err:
        _status["error"] = True
        log.error("MCP не запущен (%s). Проверьте порт и WB_MCP_TOKEN", type(err).__name__)
        yield None
        return
    _status.update(running=True, write=writable, port=port)
    try:
        yield http
    finally:
        _status.update(running=False, write=False, port=None)
        server.stop()
