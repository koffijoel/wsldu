"""Trash with undo for files and folders (never for Docker objects nor cleanup commands: those stay permanent).

An item is renamed, not copied, into ~/.local/share/wsldu/trash/<id>/data, next to a meta.json that remembers where it
came from. That only works on the filesystem of the home folder, and it frees NO space: the space comes back when the
item is purged, by hand or N days later (when wsldu runs). WSLDU_TRASH_DAYS=0, or the setting in the UIs, disables it.
"""
import json
import os
import re
import secrets
import shlex
import threading
import time

from . import core
from .i18n import _

DEFAULT_DAYS = 7
CHOICES = (0, 7, 30)
DAY = 86400
_ID = re.compile(r"[0-9a-f]{16}")
_lock = threading.Lock()


def folder():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(core.HOME, ".local", "share")
    return os.path.join(base, "wsldu", "trash")


def _config():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(core.HOME, ".config")
    return os.path.join(base, "wsldu", "config.json")


def _settings():
    try:
        with open(_config(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def days():
    """How long items are kept. 0: the trash is disabled."""
    raw = os.environ.get("WSLDU_TRASH_DAYS")
    try:
        return max(0, int(raw if raw else _settings().get("trash_days", DEFAULT_DAYS)))
    except (TypeError, ValueError):
        return DEFAULT_DAYS


def set_days(n):
    if int(n) not in CHOICES:
        raise ValueError(_("Invalid selection."))
    core.write_private(_config(), json.dumps(dict(_settings(), trash_days=int(n)), indent=2).encode())


def _move(src, dst, interactive=False):
    """Rename, as root when needed. Returns an error message, or ""."""
    try:
        os.rename(src, dst)
        return ""
    except PermissionError:
        _rc, out = core.run(f"mv -nT -- {shlex.quote(src)} {shlex.quote(dst)}", root=True, interactive=interactive)
        return "" if os.path.lexists(dst) and not os.path.lexists(src) else out or _("Permission denied.")
    except OSError as ex:
        return str(ex)


def put(path, size=None, interactive=False):
    """Move path to the trash. Returns (ok, message)."""
    path = os.path.abspath(path)
    if core.is_protected(path):
        return False, _("Refused: {path} is a protected system path.", path=path)
    if not os.path.lexists(path):
        return True, _("Already gone: {path}", path=path)
    base = os.path.realpath(folder())
    real = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
    if (real + "/").startswith(base + "/") or (base + "/").startswith(real + "/"):
        return False, _("{path} belongs to the trash: use the trash page.", path=path)
    if size is None:
        size = core.du([path])
    entry = os.path.join(folder(), secrets.token_hex(8))
    try:
        core.make_private_dir(entry)
        if os.lstat(path).st_dev != os.stat(entry).st_dev:
            os.rmdir(entry)
            return False, _("{path} is on another filesystem, so it cannot go to the trash: delete it permanently instead.", path=path)
        core.write_private(os.path.join(entry, "meta.json"),
                           json.dumps(dict(path=path, time=int(time.time()), size=size or 0)).encode())
    except OSError as ex:
        return False, str(ex)
    err = _move(path, os.path.join(entry, "data"), interactive)
    if err:
        if not os.path.lexists(os.path.join(entry, "data")):
            core.delete_path(entry)
        return False, err
    return True, _("In the trash: {path}", path=path)


def remove(path, size=None, permanent=False, interactive=False):
    """What every "delete" of the UIs calls. Returns (ok, message, trashed)."""
    if permanent or not days():
        ok, msg = core.delete_path(path, interactive=interactive)
        return ok, msg, False
    there = os.path.lexists(path)                  # "already gone" is fine, but nothing went to the trash
    ok, msg = put(path, size, interactive)
    return ok, msg, ok and there


def items():
    """Newest first: id, path, time, size, purge (timestamp, None when nothing is purged automatically)."""
    out, keep = [], days()
    try:
        names = os.listdir(folder())
    except OSError:
        return out
    for name in names:
        entry = os.path.join(folder(), name)
        if not _ID.fullmatch(name) or not os.path.lexists(os.path.join(entry, "data")):
            continue
        try:
            with open(os.path.join(entry, "meta.json"), encoding="utf-8") as f:
                m = json.load(f)
            out.append(dict(id=name, path=str(m["path"]), time=int(m["time"]), size=int(m["size"]),
                            purge=int(m["time"]) + keep * DAY if keep else None))
        except (OSError, ValueError, KeyError, TypeError):      # never purged on its own: we do not know what it is
            out.append(dict(id=name, path="?", time=0, size=0, purge=None))
    return sorted(out, key=lambda i: -i["time"])


def _find(ident):
    return next((i for i in items() if i["id"] == ident), None)


def restore(ident, interactive=False):
    """Back to the original path. Never overwrites anything. Returns (ok, message)."""
    with _lock:
        it = _find(ident)
        if it is None or it["path"] == "?":
            return False, _("Not in the trash anymore.")
        path, entry = it["path"], os.path.join(folder(), ident)
        if os.path.lexists(path):
            return False, _("{path} exists again: move it away first.", path=path)
        parent = os.path.dirname(path)
        try:
            os.makedirs(parent, exist_ok=True)
        except PermissionError:
            core.run(f"mkdir -p -- {shlex.quote(parent)}", root=True, interactive=interactive)
        except OSError as ex:
            return False, str(ex)
        err = _move(os.path.join(entry, "data"), path, interactive)
        if err:
            return False, err
        core.delete_path(entry)
        return True, _("Restored: {path}", path=path)


def purge(ident=None, expired=False, interactive=False):
    """Delete for good one item, the expired ones, or everything. Returns (ok, freed, message of the first failure)."""
    freed, error, now = 0, "", time.time()
    with _lock:
        for it in items():
            if (ident and it["id"] != ident) or (expired and not (it["purge"] and it["purge"] <= now)):
                continue
            entry = os.path.join(folder(), it["id"])
            # The content first: if that fails, the item stays listed with its origin.
            ok, msg = core.delete_path(os.path.join(entry, "data"), interactive=interactive)
            if ok:
                core.delete_path(entry)
                freed += it["size"]
            error = error or ("" if ok else msg)
    return not error, freed, error


def purge_expired_async():
    """Called when a UI starts. Only touches items older than the limit the user chose."""
    if days():
        threading.Thread(target=purge, kwargs=dict(expired=True), daemon=True).start()
