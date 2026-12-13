"""Офлайн-проверка встроенного кода. --online дополнительно опрашивает PyPI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import urllib.request


def version(value):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("Ожидалась стабильная версия X.Y.Z")
    return tuple(map(int, value.split(".")))


def check():
    root = Path(__file__).resolve().parents[1] / "vendor" / "py_http_mcp_server"
    meta = json.loads((root / "UPSTREAM.json").read_text())
    actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in [*root.glob("*.py"), root / "LICENSE", root / "py.typed"]}
    if actual != meta["files"]:
        raise SystemExit("Встроенные файлы MCP отличаются от UPSTREAM.json")
    print("OK", meta["name"], meta["version"])
    return meta["version"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    current = check()
    if args.online:
        with urllib.request.urlopen("https://pypi.org/pypi/py-http-mcp-server/json", timeout=15) as res:
            latest = json.load(res)["info"]["version"]
        if version(latest) > version(current):
            print("Доступна версия", latest)
            if os.getenv("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                    print("latest=" + latest, file=out)
                    print("current=" + current, file=out)
