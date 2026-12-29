"""Optional, pinned browser assets. No audio or speech decoding on the controller."""
import hashlib
from pathlib import Path
import shutil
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


def prepare(cfg):
    global _progress
    base = directory(cfg)
    base.mkdir(exist_ok=True)
    if shutil.disk_usage(base).free < 150 * 1024**2:
        raise OSError("space")
    with tempfile.TemporaryDirectory(dir=base, prefix=".vosk-") as tmp:
        folder = Path(tmp)
        stage = folder / "bundle"
        stage.mkdir()
        _progress = "Загружаю библиотеку Vosk…"
        download(ENGINE, folder / "engine.tgz")
        with tarfile.open(folder / "engine.tgz") as src:
            with src.extractfile("package/dist/vosk.js") as js, (stage / FILES[0]).open("xb") as out:
                shutil.copyfileobj(js, out)
        _progress = "Загружаю русскую модель · 46 МБ…"
        download(MODEL, folder / "ru.zip")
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
            _progress, _error = "Подготовка…", ""
            threading.Thread(target=_install, args=(cfg,), daemon=True).start()
        elif not _progress and action == "remove":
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
