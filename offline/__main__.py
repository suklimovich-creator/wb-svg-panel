"""Install only the two prebuilt Vosk assets for wb-svg-panel 2.14.0, offline."""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

BUNDLE = "vosk-ru-022-b008"
HASHES = {
    "ru-022.tar.gz": "05953b6ccee73a45941bc272438dd4ec02ec2a833eb8dc5bf3f4d2a9657a57fa",
    "vosk.js": "29504515526e974f4cb053cf08811c4de5fb2a74007c0a5a957db50eaa8d5d0c",
}

def check(path):
    if path.is_symlink() or not path.is_file():
        return False
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(131072), b""):
            sha.update(chunk)
    return sha.hexdigest() == HASHES[path.name]

def install(root):
    source = root / "wbpanel" / "vosk_lab.py"
    if not source.is_file() or BUNDLE not in source.read_text(encoding="utf-8"):
        sys.exit("Не найдена совместимая панель. Проверьте путь --panel и версию wb-svg-panel.")
    base = root / "data"
    if base.is_symlink():
        sys.exit("Каталог data является ссылкой. Установка остановлена.")
    base.mkdir(exist_ok=True)
    dest = base / BUNDLE
    if dest.is_symlink():
        sys.exit("Целевой каталог является ссылкой. Установка остановлена.")
    if dest.exists():
        if all(check(dest / name) for name in HASHES):
            print("Vosk уже установлен. Контрольные суммы совпали.")
            return
        sys.exit("Каталог Vosk уже есть, но файлы отличаются. Ничего не заменено. Проверьте установку через «Расширения».")
    if shutil.disk_usage(base).free < 60 * 1024**2:
        sys.exit("После копирования архива требуется ещё 60 МиБ свободного места.")
    with zipfile.ZipFile(sys.argv[0]) as z, tempfile.TemporaryDirectory(dir=base, prefix=".vosk-offline-") as tmp:
        stage = Path(tmp) / BUNDLE
        stage.mkdir(mode=0o755)
        for name in HASHES:
            path = stage / name
            with z.open("data/" + BUNDLE + "/" + name) as src, path.open("xb") as out:
                shutil.copyfileobj(src, out, length=131072)
            if not check(path):
                sys.exit("Контрольная сумма не совпала. Установка отменена.")
            print("SHA-256 OK", name)
        stage.rename(dest)
    print("Vosk установлен. Откройте /panel/vosk или обновите страницу «Расширения».")
if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel", type=Path, default=Path("/mnt/data/wb-svg-panel"))
    try:
        install(p.parse_args().panel)
    except (OSError, zipfile.BadZipFile, KeyError) as err:
        sys.exit("Установка остановлена. " + str(err))
