"""Read-only WB acceptance checks. Keep configuration and MQTT values out of output."""
import argparse
import http.client
import json
from urllib.parse import quote


def fetch(path):
    conn = http.client.HTTPConnection("127.0.0.1", 8088, timeout=15)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("HTTP %d" % response.status)
        return json.loads(response.read())
    finally:
        conn.close()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_panel(data, name):
    contract = data["contract"]
    require(data["panel"] == name and data["version"] == 2 and
            contract["schema"] == "wb.panel" and contract["version"] == "2.1",
            "Не совпадает панель или версия V2")
    slots = set()
    for section in data["sections"]:
        for block in section["blocks"]:
            for tile in block["tiles"]:
                require(tile["slot"] not in slots, "Повтор позиции плитки")
                slots.add(tile["slot"])
                require(0 <= tile["x"] < tile["x"] + tile["w"] <= data["columns"] and
                        0 <= tile["y"] < tile["y"] + tile["h"] <= block["rows"],
                        "Плитка за границей сетки")
                require(data["interactive"] or not tile["actions"], "Действие в режиме просмотра")
    return len(slots)


def run(screens, get=fetch, names_on_error=False):
    errors = 0
    known = (OSError, http.client.HTTPException, KeyError, TypeError, ValueError)
    try:
        health = get("/healthz")
        names = health["panels"]
        visible = [n for n in names if n not in health.get("hidden", [])]
        require(visible or screens, "Нет видимых панелей")
        print("Версия", health["app"], "· видимых панелей", len(visible))
    except known as exc:
        print("Сервис недоступен или нет панелей ·", type(exc).__name__)
        return 1
    for kind, group in (("V2", visible), ("ESP32", screens)):
        for i, name in enumerate(group, 1):
            try:
                key = quote(name, safe="")
                if kind == "V2":
                    count = check_panel(get("/api/v2/panels/" + key + "?version=2.1"), name)
                else:
                    layout = get("/api/screen/" + key)
                    require(layout["version"] == 1 and layout["panel"] in names and
                            layout["cols"] > 0 and layout["pages"], "Некорректная раскладка")
                    count = sum(len(page["tiles"]) for page in layout["pages"])
                print(kind, i, "OK · плиток", count)
            except known as exc:
                errors += 1
                print(kind, name if names_on_error else i, "ОШИБКА ·", str(exc) if type(exc) is ValueError else type(exc).__name__)
    print("Ошибок", errors)
    return int(bool(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверить видимые панели и JSON экранов без управления")
    parser.add_argument("--screen", action="append", default=[], help="Имя ESP32 из screens")
    parser.add_argument("--names", action="store_true", help="Показать ID при ошибке")
    args = parser.parse_args()
    raise SystemExit(run(args.screen, names_on_error=args.names))
