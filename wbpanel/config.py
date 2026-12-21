# -*- coding: utf-8 -*-
"""
Чтение config.yaml и слежение за его изменениями.
"""

from contextlib import contextmanager
from dataclasses import replace
import fcntl
import os
from pathlib import Path
import re
import time
from .const import CONFIG_PATH, log
from .geometry import parse_duration
import threading
from .registry import channels_of
from .status import status_channels, status_entries
from . import tiles          # noqa: F401  наполняет реестр типами плиток
from .editor_documents import DocumentError
from .editor_model import resolve
from . import yamlx          # !secret и !include (1.61)


# ==========================================================================
#  Конфиг
# ==========================================================================

class Config:
    """Конфиг с горячей перезагрузкой по mtime - правите YAML, жмёте F5."""

    def __init__(self, path, *, strict=False, confined=False, editor_lock=True):
        self.path = path
        self.strict = strict
        self.confined = confined
        self.editor_lock = editor_lock
        self.documents = None
        self.origins = {}
        self._lock = threading.Lock()
        self._mtime = 0
        self.data = {}
        self.reload(force=True)

    def reload(self, force=False):
        with self._lock, self._editor_read_lock():
            if not os.path.exists(self.path):
                return
            stamp = self._stamp()
            if not force and stamp == self._mtime:
                return
            documents = yamlx.load_documents(self.path, strict=self.strict, confined=self.confined)
            data, origins = resolve(documents)
            self.documents, self.origins, self.data = documents, origins, data
            self._mtime = self._stamp()
            self._channels_cache = None
            log.info("конфиг загружен: %s", self.path)

    @contextmanager
    def _editor_read_lock(self):
        directory = Path(self.path).resolve().parent / "data" / "editor"
        try:
            fd = os.open(directory / "lock", os.O_RDONLY | os.O_NOFOLLOW) if self.editor_lock else None
        except (FileNotFoundError, PermissionError):
            fd = None
        if fd is None:
            yield
            return
        with os.fdopen(fd, "rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            if (directory / "journal.json").exists():
                raise DocumentError("Нужно восстановить незавершённую публикацию")
            yield

    def _stamp(self):
        root = os.path.abspath(self.path)
        files = {root, os.path.join(os.path.dirname(root), yamlx.SECRETS_NAME)}
        if self.documents:
            files.update(str(p) for p in self.documents.files)
            files.update(str(p) for p in self.documents.secret_files)

        def signature(path):
            try:
                st = os.stat(path)
                return st.st_mtime_ns, st.st_ctime_ns, st.st_ino
            except FileNotFoundError:
                return None

        return tuple((path, signature(path)) for path in sorted(files))

    def tile_origin(self, stable_id, *field_path):
        """Find the effective field in an instance or its library element."""
        instance = self.origins["tile", stable_id]
        if not field_path:
            return instance
        logical = instance.logical_path
        raw = self.documents.data_at(logical)
        if field_path[0] not in raw and "element" in raw:
            logical = self.origins["element", raw["element"]].logical_path
        origin = self.documents.origins[logical + field_path]
        return replace(origin, stable_id=stable_id)

    def get(self, key, default=None):
        return self.data.get(key, default)

    @property
    def panels(self):
        return self.data.get("panels", {}) or {}

    def all_tiles(self):
        """Все плитки всех панелей, включая лежащие в разделах."""
        for panel in self.panels.values():
            for tile in panel.get("tiles", []) or []:
                yield tile
            for section in panel.get("sections", []) or []:
                if isinstance(section, dict):
                    for tile in section.get("tiles", []) or []:
                        yield tile

    def used_channels(self):
        """
        Каналы, которые реально нарисованы хоть на одной панели.

        Список выводится из реестра: плитка сама знает, что читает - роли
        плюс то, что ролями не описывается (ряды графика, каналы прибора
        целиком). Новый тип плитки дописывать сюда не нужно.
        """
        # Список выводится из конфига и меняется только вместе с ним.
        # Пересчёт стоит около десятой части времени отрисовки, а вызывается
        # он на каждый ответ - при том что конфиг перечитывается по mtime.
        cached = getattr(self, "_channels_cache", None)
        if cached is not None and cached[0] == self._mtime:
            return set(cached[1])

        out = set()
        for tile in self.all_tiles():
            out.update(channels_of(tile))
        # Строка состояния - не плитка, её каналы надо собрать отдельно.
        # Плитка header несёт такой же блок status, поэтому обходим и панели,
        # и плитки одним списком.
        sources = list((self.panels or {}).values()) + [
            t for t in self.all_tiles() if t.get("type") == "header"]
        if self.get("schema") == 4:
            sources.extend(section for panel in self.panels.values()
                           for section in panel.get("sections") or [] if isinstance(section, dict))
        for panel in sources:
            for entry in status_entries(panel):
                # Канал, канал числа и канал условия require: без последнего
                # require всегда видит пустоту и считает прибор выключенным,
                # хотя канал режима приходит исправно. У чипа протечки -
                # датчики и флаги модулей из раздела water.
                out.update(status_channels(entry))
        # Канал дня/ночи автотемы: его смена должна будить страницы и экраны.
        channel = (self.get("theme_auto") or {}).get("channel")
        if isinstance(channel, str) and channel:
            out.add(channel)
        self._channels_cache = (self._mtime, frozenset(out))
        return out

    def raw_topics(self):
        """
        Каналы, заданные полным MQTT-топиком, а не парой «устройство/канал».

        Соглашение Wiren Board - ровно один слэш (`wb-msw-v4_149/Temperature`).
        Всё, где слэшей больше, считаем сырым топиком: так на панель попадают
        устройства чужих интеграций - Sprut.hub, Zigbee2MQTT и прочие.
        """
        out = set(ch for ch in self.used_channels() if ch.count("/") != 1)
        # Служба, заданная одной строкой `service:`, отдельных каналов в
        # конфиге не имеет - их имена станут известны только из метаданных,
        # которые ещё надо получить. Подписываемся на всю службу маской:
        # иначе плитка не увидит вообще ничего и будет пустой.
        for prefix in self.service_prefixes():
            out.add(prefix + "/#")
        return out

    def service_prefixes(self):
        """Префиксы служб Sprut.hub, упомянутых в конфиге."""
        out = set()
        for tile in self.all_tiles():
            prefix = (tile.get("service") or "").rstrip("/")
            if prefix:
                out.add(prefix)
        return out

    def chart_series(self):
        """(channel, range_seconds, points) для всех графиков - для префетча."""
        out = {}
        if True:
            for tile in self.all_tiles():
                if tile.get("type") != "chart":
                    continue
                span = parse_duration(tile.get("range", "24h"))
                try:
                    points = int(tile.get("points", 90))
                except (TypeError, ValueError):
                    points = 90
                # Столько же отдаём на esp32-panel: одинаковый ключ кэша.
                points = max(10, min(points, 120))
                for s in tile.get("series", []) or []:
                    if s.get("channel"):
                        out[(s["channel"], span, points)] = True
        return list(out.keys())


