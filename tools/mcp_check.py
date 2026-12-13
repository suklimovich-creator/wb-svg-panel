"""Проверка работающего сервера без управляющих команд и вывода токена."""
import asyncio
import os
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check():
    url = "http://127.0.0.1:%d/mcp" % int(os.environ.get("WB_MCP_PORT", 8099))
    async with httpx.AsyncClient(trust_env=False) as http:
        if (await http.get(url)).status_code != 401:
            raise RuntimeError("Ожидался отказ без токена")
        http.headers["Authorization"] = "Bearer " + os.environ["WB_MCP_TOKEN"]
        async with streamable_http_client(url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                print("Инструменты", ", ".join(t.name for t in (await session.list_tools()).tools))
                result = await session.call_tool("find_elements", {})
                if result.isError:
                    raise RuntimeError("Каталог недоступен")
                data = result.structuredContent
                print("Элементов", len(data["elements"]), "Замечаний", len(data["diagnostics"]))
                ids = [e["id"] for e in data["elements"]]
                states = await session.call_tool("get_states", {"ids": ids})
                if states.isError or set(states.structuredContent) != set(ids):
                    raise RuntimeError("Ошибка чтения состояний")
                print("OK")


if __name__ == "__main__":
    asyncio.run(check())
