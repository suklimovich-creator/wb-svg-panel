"""Настоящий клиент MCP и тестовый MQTT."""
import asyncio
import os
from pathlib import Path
import secrets
import socket
import sys
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

fixtures = Path(__file__).parent / "fixtures"
sys.path.insert(0, str(fixtures))
import env

web, _, cfg, sent = env.setup(str(fixtures / "pilot.yaml"), freeze_time=False)
from wbpanel.mcp_transport import listener
from tools.mcp_check import check

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
os.environ["WB_MCP_PORT"] = str(port)
os.environ["WB_MCP_TOKEN"] = secrets.token_hex(32)
cfg.data["mcp_port"] = port


async def run(write):
    url = "http://127.0.0.1:%s/mcp" % port
    async with httpx.AsyncClient(trust_env=False) as http:
        http.headers["Authorization"] = "Bearer wrong"
        assert (await http.get(url)).status_code == 401
        http.headers["Authorization"] = "Bearer " + os.environ["WB_MCP_TOKEN"]
        async with streamable_http_client(url, http_client=http) as (r, w, _):
            async with ClientSession(r, w) as client:
                await client.initialize()
                names = {t.name for t in (await client.list_tools()).tools}
                assert ("set_power" in names) == write
                result = await client.call_tool("find_elements", {"room": "hall"})
                lamp, = result.structuredContent["elements"]
                assert bool(lamp["actions"]) == write
                assert (await client.call_tool("list_rooms", {})).structuredContent["hall"] == "Холл"
                if write:
                    for tool, args in [
                        ("set_power", {"uid": lamp["id"], "on": 1}),
                        ("set_power", {"uid": "inline:pilot:sensor", "on": True}),
                        ("set_target", {"uid": "inline:other:heat", "temperature": 22}),
                        ("set_brightness", {"uid": "inline:pilot:light", "percent": 101})]:
                        assert (await client.call_tool(tool, args)).isError
                    assert not sent
                    res = await client.call_tool("set_power", {"uid": lamp["id"], "on": False})
                    assert res.structuredContent == {"status": "sent", "confirmed": False}
                    assert sent == [["/devices/sw/controls/K1/on", "0"]]


for write in (False, True):
    os.environ["WB_MCP_WRITE"] = str(int(write))
    with listener(cfg) as srv:
        for i in range(100):
            if srv.started:
                break
            time.sleep(.05)
        assert srv.started
        asyncio.run(check())
        asyncio.run(run(write))
print("OK MCP-7")
