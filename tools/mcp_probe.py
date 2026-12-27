"""Локальная проверка чтения MCP без SDK и сторонних зависимостей."""
import http.client
import json
import os


def rpc(method, params=None, auth=True, notify=False, origin=None):
    connection = http.client.HTTPConnection("127.0.0.1", int(os.getenv("WB_MCP_PORT", "8099")), timeout=8)
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if auth:
        headers["Authorization"] = "Bearer " + os.environ["WB_MCP_TOKEN"]
    if origin:
        headers["Origin"] = origin
    msg = dict(jsonrpc="2.0", method=method, params=params or {})
    if not notify:
        msg["id"] = 1
    try:
        connection.request("POST", "/mcp", json.dumps(msg), headers)
        res = connection.getresponse()
        data = res.read()
        if res.status >= 300 or notify:
            return res.status
        return json.loads(data)["result"]
    finally:
        connection.close()


def probe():
    if rpc("tools/list", auth=False) != 401:
        raise RuntimeError("Ожидался отказ без токена")
    rpc("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                           clientInfo=dict(name="wb-probe", version="1")))
    rpc("notifications/initialized", notify=True)
    names = {t["name"] for t in rpc("tools/list")["tools"]}
    elements = rpc("tools/call", {"name": "find_elements"})["structuredContent"]["elements"]
    ids = [e["id"] for e in elements]
    if len(set(ids)) != len(ids):
        raise RuntimeError("Повтор ID в каталоге")
    rooms = rpc("tools/call", {"name": "list_rooms"})["structuredContent"]
    for room in sorted(set(e["room"] for e in elements if e.get("room"))):
        subset = rpc("tools/call", {"name": "find_elements", "arguments": {"room": room}})["structuredContent"]
        expected = {e["id"] for e in elements if e["room"] == room}
        if {e["id"] for e in subset["elements"]} != expected:
            raise RuntimeError("Состав комнаты не совпал с каталогом")
    if any(set(e["actions"]) - names for e in elements):
        raise RuntimeError("Действие отсутствует в списке инструментов")
    print("Комнат", len(rooms), "· с управлением", sum(bool(e["actions"]) for e in elements))
    states = rpc("tools/call", {"name": "get_states", "arguments": {"ids": ids}})
    if set(states["structuredContent"]) != set(ids):
        raise RuntimeError("Не все состояния доступны")
    print("OK · элементов", len(ids), "· инструменты", ", ".join(sorted(names)))
    return names


if __name__ == "__main__":
    probe()
