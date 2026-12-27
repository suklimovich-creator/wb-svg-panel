"""Private keys live outside the YAML documents and editor revisions."""
import os
from pathlib import Path
import secrets
import stat
import tempfile


def directory(cfg):
    path = Path(cfg.path).resolve().parent / "data"
    if path.is_symlink():
        raise OSError("unsafe data directory")
    return path


def read(cfg, name):
    try:
        path = directory(cfg) / name
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                or info.st_uid != os.geteuid() or info.st_size > 256):
            return ""
        return path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError, AttributeError):
        return ""


def issue(cfg, name, *, replace=False):
    base = directory(cfg)
    base.mkdir(mode=0o700, exist_ok=True)
    path = base / name
    value = secrets.token_urlsafe(36)
    with tempfile.NamedTemporaryFile(dir=base, mode="w", delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(value + "\n")
            out.flush()
            os.fsync(out.fileno())
            if replace:
                tmp.replace(path)
            else:
                os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    return value


def bootstrap(cfg):
    # Only the actual daemon may provision a local first-login key.
    if "WB_MCP_ADMIN" not in os.environ and not (directory(cfg) / "extensions-admin.key").exists():
        issue(cfg, "extensions-admin.key")


def admin(cfg):
    if "WB_MCP_ADMIN" in os.environ:
        return os.environ["WB_MCP_ADMIN"]
    return read(cfg, "extensions-admin.key")
