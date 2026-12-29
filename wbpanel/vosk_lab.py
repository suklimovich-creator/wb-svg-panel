"""Optional, pinned browser assets. No audio or speech decoding on the controller."""
import hashlib
import http.client
from pathlib import Path
import secrets
import shutil
import time
import tarfile
import tempfile
import threading
import urllib.request
import zipfile

from .extension_keys import directory

BUNDLE = "vosk-ru-022-b008"
FILES = ("vosk.js", "ru-022.tar.gz")
ENGINE = ("https://registry.npmjs.org/vosk-browser/-/vosk-browser-0.0.8.tgz",
          2366480, "fd16fc7e64c935d7a79cf07c8f67d84232b6485376a59144af8a234979a9a4b4")
MODEL = ("https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip",
         46236750, "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4")
_lock = threading.Lock()
_progress = ""
_error = ""


def asset(cfg, name):
    if name not in FILES:
        return None
    root = directory(cfg) / BUNDLE
    path = root / name
    if root.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    return path


def ready(cfg):
    try:
        return all(asset(cfg, f) for f in FILES)
    except OSError:
        return False


def download(spec, path):
    url, size, expected = spec
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=45) as src, path.open("xb") as dest:
        while True:
            chunk = src.read(65536)
            if not chunk:
                break
            if dest.tell() + len(chunk) > size:
                raise ValueError("size")
            digest.update(chunk)
            dest.write(chunk)
        if dest.tell() != size or digest.hexdigest() != expected:
            raise ValueError("checksum")


# Pin the asset version independently of panel updates.
RELEASE_URL = "https://github.com/suklimovich-creator/wb-svg-panel/releases/download/v2.15.0/vosk-ru.zip"
JS_MIRROR = ("https://cdn.jsdelivr.net/npm/vosk-browser@0.0.8/dist/vosk.js",
             5804767, "29504515526e974f4cb053cf08811c4de5fb2a74007c0a5a957db50eaa8d5d0c")
RU_MIRROR = ("https://huggingface.co/rhasspy/vosk-models/resolve/"
             "e7ac2109d134b5f2404ba95389b2fb51916d4cab/ru/vosk-model-small-ru-0.22.zip")


def _try_source(label, spec, path, errors):
    global _progress
    _progress = "Загружаю Vosk · " + label
    try:
        download(spec, path)
        return True
    except (OSError, ValueError, http.client.HTTPException) as exc:
        path.unlink(missing_ok=True)
        if isinstance(exc, OSError) and exc.errno in (13, 28, 30):
            raise
        why = "размер или SHA-256" if isinstance(exc, ValueError) else type(exc).__name__
        errors.append(label + " (" + why + ")")
        return False


class SourcesUnavailable(Exception):
    pass


def prepare(cfg):
    global _progress
    base = directory(cfg)
    base.mkdir(exist_ok=True)
    if shutil.disk_usage(base).free < 150 * 1024**2:
        raise OSError("space")
    with tempfile.TemporaryDirectory(dir=base, prefix=".vosk-") as tmp:
        folder = Path(tmp)
        errors = []
        bundle = folder / "vosk-ru.zip"
        if _try_source("GitHub Releases", (RELEASE_URL, ZIP_SIZE, ZIP_SHA256), bundle, errors):
            _progress = "Распаковываю проверенный архив…"
            with bundle.open("rb") as stream:
                _unpack(base, stream)
            return
        stage = folder / "bundle"
        stage.mkdir()
        if _try_source("npm", ENGINE, folder / "engine.tgz", errors):
            with tarfile.open(folder / "engine.tgz") as src:
                with src.extractfile("package/dist/vosk.js") as js, (stage / FILES[0]).open("xb") as out:
                    shutil.copyfileobj(js, out)
        elif not _try_source("jsDelivr", JS_MIRROR, stage / FILES[0], errors):
            raise SourcesUnavailable(", ".join(errors))
        if not _try_source("Alpha Cephei", MODEL, folder / "ru.zip", errors):
            if not _try_source("Hugging Face", (RU_MIRROR, *MODEL[1:]), folder / "ru.zip", errors):
                raise SourcesUnavailable(", ".join(errors))
        _progress = "Готовлю модель для браузера…"
        with zipfile.ZipFile(folder / "ru.zip") as src, tarfile.open(
                stage / FILES[1], "w:gz", compresslevel=1, format=tarfile.USTAR_FORMAT) as out:
            for item in src.infolist():
                # Only a verified archive reaches here. Never extract paths onto disk.
                info = tarfile.TarInfo("model/" + item.filename.split("/", 1)[1])
                info.mtime = 1635264000
                if item.is_dir():
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    out.addfile(info)
                    continue
                info.size = item.file_size
                with src.open(item) as f:
                    out.addfile(info, f)
        stage.rename(base / BUNDLE)


def _install(cfg):
    global _progress, _error
    try:
        prepare(cfg)
    except SourcesUnavailable as exc:
        _error = "Не удалось загрузить Vosk. " + str(exc) + ". Выберите «Установить из файла»."
    except ValueError:
        _error = "Контрольная сумма или размер не совпали. Файлы отклонены."
    except Exception as exc:
        _error = ("Нужно 150 МБ свободного места." if str(exc) == "space" else
                  "Установка не удалась. Проверьте сеть WB и место на диске · " + type(exc).__name__)
    finally:
        _progress = ""


def manage(cfg, action):
    global _progress, _error
    with _lock:
        if not _progress and action == "install" and not ready(cfg):
            _discard()
            _progress, _error = "Подготовка…", ""
            threading.Thread(target=_install, args=(cfg,), daemon=True).start()
        elif not _progress and action == "remove":
            _discard()
            _error = ""
            try:
                for name in FILES:
                    path = asset(cfg, name)
                    if path:
                        path.unlink()
                root = directory(cfg) / BUNDLE
                if root.is_dir():
                    root.rmdir()
            except OSError:
                _error = "Не удалось удалить файлы Vosk."
        return {"ready": ready(cfg), "progress": _progress, "problem": _error}


# Offline bundle for 2.14.0. Never execute its installer or extract arbitrary paths.
ZIP_SIZE = 50366579
ZIP_SHA256 = "0ac1deb9cebbffd44c143a53e015f059143de571c3c67a49de04fd13c319e3ad"
CHUNK = 512 * 1024
_upload = None


def _discard():
    global _upload
    if _upload:
        _upload["file"].close()
        _upload = None


def _expire(upload_id):
    with _lock:
        if _upload and _upload["id"] == upload_id:
            remaining = _upload["until"] - time.monotonic()
            if remaining <= 0:
                _discard()
            else:
                _schedule(upload_id, remaining)


def _schedule(upload_id, delay):
    timer = threading.Timer(delay, _expire, args=(upload_id,))
    timer.daemon = True
    timer.start()


def _unpack(base, stream):
    stream.seek(0)
    with zipfile.ZipFile(stream) as archive, tempfile.TemporaryDirectory(dir=base, prefix=".vosk-") as tmp:
        stage = Path(tmp) / BUNDLE
        stage.mkdir()
        for name in FILES:
            with archive.open("data/" + BUNDLE + "/" + name) as src, (stage / name).open("xb") as out:
                shutil.copyfileobj(src, out, length=131072)
        stage.rename(base / BUNDLE)


def upload(cfg, offset, upload_id, data):
    global _upload, _error
    if (offset < 0 or offset >= ZIP_SIZE or offset % CHUNK
            or len(data) != min(CHUNK, ZIP_SIZE - offset)):
        raise ValueError("Неверный размер или номер части ZIP.")
    with _lock:
        if _progress or ready(cfg):
            raise ValueError("Установка уже идёт или Vosk установлен. Обновите страницу.")
        base = directory(cfg)
        if offset == 0:
            _discard()
            base.mkdir(exist_ok=True)
            if shutil.disk_usage(base).free < 150 * 1024**2:
                raise ValueError("Нужно 150 МБ свободного места на WB.")
            upload_id = secrets.token_hex(16)
            _upload = dict(id=upload_id, file=tempfile.TemporaryFile(dir=base),
                           sha=hashlib.sha256(), until=time.monotonic()+120)
            _schedule(upload_id, 120)
            _error = ""
        if not _upload or upload_id != _upload["id"] or offset != _upload["file"].tell():
            raise ValueError("Загрузка прервана. Выберите архив заново.")
        end = offset + len(data)
        try:
            _upload["until"] = time.monotonic()+120
            _upload["file"].write(data)
            _upload["sha"].update(data)
            if end == ZIP_SIZE:
                if _upload["sha"].hexdigest() != ZIP_SHA256:
                    raise ValueError("Контрольная сумма не совпала. Нужен исходный vosk-ru.zip.")
                _unpack(base, _upload["file"])
                _discard()
            return {"upload_id": upload_id, "offset": end, "ready": end == ZIP_SIZE}
        except Exception:
            _discard()
            raise
