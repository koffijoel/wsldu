"""Update check and self-update from GitHub releases.

The check is passive: at most once a day, in a background thread, cached in ~/.cache/wsldu/update.json.
It only asks api.github.com for the latest release of this project. Disable it with WSLDU_NO_UPDATE_CHECK=1.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from . import __version__, core
from .i18n import _

CACHE = os.path.join(core.HOME, ".cache", "wsldu", "update.json")
DAY = 86400
replaced = False             # True once self_update() has replaced the running file


def api_url():
    return f"https://api.github.com/repos/{core.REPO}/releases/latest"


def parse(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def _get(url, timeout=10, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": f"wsldu/{__version__}", "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def latest_release(timeout=10):
    """{'version', 'url', 'pyz', 'sha256', 'notes'} of the latest GitHub release."""
    rel = json.loads(_get(api_url(), timeout))
    assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets") or []}
    return dict(version=rel.get("tag_name", "").lstrip("v"), url=rel.get("html_url"), notes=rel.get("body") or "",
                pyz=assets.get("wsldu.pyz"), sha256=assets.get("wsldu.pyz.sha256"))


def enabled():
    return not os.environ.get("WSLDU_NO_UPDATE_CHECK") and not os.environ.get("CI")


def cached():
    try:
        with open(CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _refresh():
    try:
        rel = latest_release(timeout=5)
        data = dict(checked=time.time(), latest=rel["version"], url=rel["url"])
    except Exception:  # noqa: BLE001 - offline, rate-limited... try again tomorrow
        data = dict(cached(), checked=time.time())
    if core.IS_ROOT:
        return data                       # never leave root-owned files in the user's home
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass
    return data


def notice():
    """Newer version known from the cache (no network); refreshes the cache in the background when stale."""
    if not enabled():
        return None
    data = cached()
    if time.time() - data.get("checked", 0) > DAY:
        threading.Thread(target=_refresh, daemon=True).start()
    latest = data.get("latest")
    return latest if latest and parse(latest) > parse(__version__) else None


def notice_text(latest):
    return _("wsldu {new} is available (you have {cur}): run `wsldu --update`.", new=latest, cur=__version__)


def install_kind():
    """'pyz' (single file), 'git' (checkout) or 'pip' (pip / pipx)."""
    main = os.path.realpath(sys.argv[0])
    if zipfile.is_zipfile(main):
        return "pyz", main
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.isdir(os.path.join(root, ".git")):
        return "git", root
    return "pip", None


def one_click():
    """True when the web UI can update wsldu by itself: single file, in a folder we can write to."""
    kind, where = install_kind()
    return kind == "pyz" and os.access(os.path.dirname(where), os.W_OK)


def self_update(check_only=False):
    """Returns (ok, message)."""
    global replaced
    try:
        rel = latest_release()
    except Exception as ex:  # noqa: BLE001
        return False, _("Could not reach GitHub: {err}", err=ex)
    if not core.IS_ROOT:
        _refresh()
    if parse(rel["version"]) <= parse(__version__):
        return True, _("wsldu {v} is up to date.", v=__version__)
    if check_only:
        return True, notice_text(rel["version"]) + "\n" + (rel["url"] or "")
    kind, where = install_kind()
    if kind == "git":
        rc = subprocess.run(["git", "-C", where, "pull", "--ff-only"]).returncode
        return rc == 0, (_("Updated to {v}.", v=rel["version"]) if rc == 0 else _("git pull failed."))
    if kind == "pip":
        return False, _("Installed with pip/pipx: run `pipx upgrade wsldu` (or reinstall with pip).")
    if not rel["pyz"]:
        return False, _("The release has no wsldu.pyz file.")
    if not os.access(os.path.dirname(where), os.W_OK):
        return False, _("No write access to {path}: run `sudo wsldu --update`.", path=where)
    data = _get(rel["pyz"], 60, accept="application/octet-stream")
    if rel["sha256"]:
        expected = _get(rel["sha256"], 30, accept="application/octet-stream").decode().split()[0].lower()
        if hashlib.sha256(data).hexdigest() != expected:
            return False, _("Checksum mismatch: update aborted.")
    fd, tmp = tempfile.mkstemp(prefix=".wsldu-", suffix=".pyz", dir=os.path.dirname(where))
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    out = subprocess.run([sys.executable, tmp, "--version"], capture_output=True, text=True)
    if out.returncode or rel["version"] not in out.stdout:
        os.unlink(tmp)
        return False, _("The downloaded file does not run: update aborted.")
    shutil.copymode(where, tmp)
    os.replace(tmp, where)
    replaced = True
    return True, _("Updated {old} → {new}.", old=__version__, new=rel["version"])
