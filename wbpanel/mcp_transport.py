"""Локальный MCP на отдельном порту с общим состоянием основного демона."""
import hmac
import os
import sys
from typing import Any
import threading
from contextlib import contextmanager

from .const import log


def authorization(token):
    if not token.isascii() or not token.isprintable() or len(token) < 32 or token.split() != [token]:
        raise ValueError("WB_MCP_TOKEN")
    return ("Bearer " + token).encode("ascii")


def application(token, writable=False):
    from mcp.server.fastmcp import FastMCP
    from pydantic import StrictBool, StrictFloat, StrictStr
    from starlette.responses import Response
    from .web_api import mcp_catalog, perform_action
    expected = authorization(token)
    server = FastMCP("wb-svg-panel", stateless_http=True, json_response=True,
                     log_level="WARNING", max_request_body_size=65536)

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
        def set_power(uid: StrictStr, on: StrictBool) -> dict[str, Any]:
            """Установить питание. sent не подтверждает физическое переключение."""
            return invoke(perform_action, uid, "set_power", {"on": on})

        @server.tool()
        def set_brightness(uid: StrictStr, percent: StrictFloat) -> dict[str, Any]:
            """Задать яркость 0…100 % без отдельного включения."""
            return invoke(perform_action, uid, "set_brightness", {"percent": percent})

        @server.tool()
        def set_target(uid: StrictStr, temperature: StrictFloat) -> dict[str, Any]:
            """Задать уставку термостата в °C с учётом допустимого шага."""
            return invoke(perform_action, uid, "set_target", {"temperature": temperature})

    app = server.streamable_http_app()

    async def secured(scope, receive, send):
        if scope["type"] == "http":
            auth = [v for k, v in scope["headers"] if k == b"authorization"]
            if len(auth) != 1 or not hmac.compare_digest(auth[0], expected):
                return await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(
                    scope, receive, send)
        return await app(scope, receive, send)

    return secured


@contextmanager
def listener(cfg):
    """Отказ дополнительного порта или отсутствие SDK не останавливают V1."""
    if cfg.get("mcp_enabled") is not True:
        yield None
        return
    if sys.version_info < (3, 10):
        log.warning("MCP отключён: SDK требует Python 3.10+. Веб-панель продолжает работу.")
        yield None
        return
    try:
        port = int(cfg.get("mcp_port", 8099))
        if not 1 <= port <= 65535:
            raise ValueError("port")
        credential = os.environ.get("WB_MCP_TOKEN", "")
        writable = os.environ.get("WB_MCP_WRITE") == "1"
        import uvicorn
        app = application(credential, writable)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
            log_config=None, access_log=False, proxy_headers=False, ws="none",
            loop="asyncio", timeout_graceful_shutdown=3))

        def serve():
            try:
                server.run()
            except (Exception, SystemExit) as exc:
                log.error("Остановлен MCP на порту %d (%s)", port, type(exc).__name__)

        worker = threading.Thread(target=serve, daemon=True, name="wb-mcp")
        worker.start()
    except Exception as err:
        log.error("MCP не запущен (%s). Проверьте SDK, порт и WB_MCP_TOKEN", type(err).__name__)
        yield None
        return
    try:
        yield server
    finally:
        server.should_exit = True
        worker.join(timeout=5)
