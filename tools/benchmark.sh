#!/bin/sh
# Только чтение локального HTTP. Для сравнения укажите один и тот же ID панели.
set -eu
exec python3 - "$@" <<'PY'
import http.client
import json
import platform
import statistics
import sys
import time
from urllib.parse import quote, urlencode

def get(path):
    conn = http.client.HTTPConnection("127.0.0.1", 8088, timeout=12)
    try:
        start = time.monotonic()
        conn.request("GET", path)
        response = conn.getresponse()
        data = response.read()
        if response.status != 200:
            raise RuntimeError("HTTP %d" % response.status)
        return data, response.headers, (time.monotonic()-start)*1000
    finally:
        conn.close()

def info(path):
    return json.loads(get(path)[0])

def main():
    health = info("/healthz")
    visible = [x for x in health["panels"] if x not in health.get("hidden", [])]
    name = sys.argv[1] if len(sys.argv)>1 else next(iter(visible), None)
    if not name or name not in health["panels"]:
        sys.exit("Укажите ID панели после имени скрипта.")
    path = "/" + quote(name, safe="") + ".svg?perf=1"
    print("Панель %s · %s · панелей %d · MQTT-каналов %d" %
          (health["app"], platform.machine(), len(health["panels"]), health["channels"]), flush=True)
    try:
        body, _, ms = get("/api/v2/panels/" + quote(name, safe=""))
        panel = json.loads(body)
        count = sum(len(b["tiles"]) for s in panel["sections"] for b in s["blocks"])
        print("Каталог V2 · плиток %d · JSON %d байт · %.1f мс" % (count, len(body), ms))
    except RuntimeError as err:
        print("Каталог V2 недоступен", err)
    before = info("/stats")
    samples, prev, times, sizes = [], {}, {}, {}
    for i in range(12):
        if i:
            time.sleep(1)
        mode = "V1" if i % 2 == 0 else "V2"
        args = {"delta":1} if mode == "V2" else {}
        if mode in prev:
            if prev[mode].get("X-Panel-Head"):
                args["have"] = prev[mode]["X-Panel-Head"]
            if mode == "V2" and prev[mode].get("X-Panel-Frame"):
                args["base"] = prev[mode]["X-Panel-Frame"]
        data, headers, ms = get(path + "&" + urlencode(args))
        label = mode + (" повтор" if mode in prev else " первый")
        prev[mode] = headers
        times.setdefault(label, []).append(ms)
        sizes.setdefault(label, []).append(len(data))
        if headers.get("X-Panel-Process"):
            samples.append(list(map(float,headers["X-Panel-Process"].split(","))))
    after = info("/stats")
    if after["uptime"] < before["uptime"]:
        sys.exit("Демон перезапущен, повторите замер.")
    for label, series in times.items():
        print("%s · n=%d · медиана HTTP %.1f мс · медиана %d байт" %
              (label,len(series),statistics.median(series),statistics.median(sizes[label])))
    if len(samples)>1:
        cpu = [100*(b[1]-a[1])/(b[0]-a[0]) for a,b in zip(samples,samples[1:]) if b[0]>a[0]]
        rss = [a[2]/1024 for a in samples]
        if cpu:
            print("Процесс службы · среднее / пик CPU %.1f / %.1f %% · RSS %.1f / %.1f МиБ" %
                  (statistics.mean(cpu),max(cpu),statistics.mean(rss),max(rss)))
    def diff(group,key):
        return after[group].get(key,0)-before[group].get(key,0)
    print("Все клиенты за время замера · SVG %d · дельт %d · отрисовок %d · суммарно %.1f мс" %
          (diff("count","http.svg"),diff("count","http.delta"),diff("count","render"),1000*diff("secs","render")))

try:
    main()
except (OSError, http.client.HTTPException, RuntimeError, KeyError, ValueError) as err:
    sys.exit("Замер не завершён. Проверьте службу на 127.0.0.1:8088 (%s)." % type(err).__name__)
PY
