"""Update check and self-update from GitHub releases.

The terminal and web UIs check when they start (check_now: 3 s at most, not again within 5 minutes) and offer to update. The other
commands only refresh a cache, ~/.cache/wsldu/update.json, in the background and at most once a day.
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

from . import __version__, core, settings
from .i18n import _

CACHE = os.path.join(core.HOME, ".cache", "wsldu", "update.json")
DAY = 86400
RECENT = 300                  # do not ask GitHub again within that time (60 requests per hour and address)
WAIT = 3.0                    # seconds: never make the user wait longer when offline
SKIP = "WSLDU_JUST_UPDATED"   # set when the new version is started by the update itself
_fresh = {}                   # result of this run, for root, who writes no cache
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
    return not os.environ.get("WSLDU_NO_UPDATE_CHECK") and not os.environ.get("CI") \
        and settings.get("update_check", True, broken=False) is not False


def cached():
    if _fresh:
        return dict(_fresh)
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
    _fresh.update(data)
    if core.IS_ROOT:
        return data                       # never leave root-owned files in the user's home
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass
    return data


_check = None                 # the thread of check_now


def start_check():
    """Ask GitHub now, in the background. Does nothing when disabled or done a moment ago."""
    global _check
    if enabled() and _check is None and not os.environ.pop(SKIP, "") and time.time() - cached().get("checked", 0) > RECENT:
        _check = threading.Thread(target=_refresh, daemon=True)
        _check.start()


def check_now():
    """The newer version to offer at start, or None."""
    start_check()
    if _check is not None:
        _check.join(WAIT)
    return notice()


def restart_argv():
    """Same command, new version."""
    kind, where = install_kind()
    if kind == "pyz":
        return [sys.executable, where, *sys.argv[1:]]
    if os.path.basename(sys.argv[0]) == "__main__.py":
        return [sys.executable, "-m", "wsldu", *sys.argv[1:]]
    return [sys.executable, *sys.argv]


def offer():
    """Terminal: look for an update before anything else and ask. Restarts wsldu after an update."""
    skip = os.environ.get(SKIP)
    latest = check_now()
    if not latest or skip or not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    by_hand = dict(pip="pipx upgrade wsldu", scoop="scoop update wsldu").get(install_kind()[0])
    if by_hand:
        print(notice_text(latest).replace("wsldu --update", by_hand))
        input(_("Press Enter to continue... "))
        return
    ask = _("wsldu {new} is available (you have {cur}).", new=latest, cur=__version__) + " " + _("Update now? (y/N)") + " "
    if input(ask).strip().lower() not in _("y|yes").split("|"):
        return
    ok, msg = self_update()
    print(msg, flush=True)
    if not ok:
        input(_("Press Enter to continue... "))
        return
    cmd = restart_argv()
    os.execve(cmd[0], cmd, dict(os.environ, **{SKIP: "1"}))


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
    """'pyz' (single file), 'git' (checkout), 'pip' (pip / pipx) or 'scoop' (Windows launcher)."""
    if os.environ.get("WSLDU_MANAGED") == "scoop":
        return "scoop", None                       # Scoop owns the file: it must do the updates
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
    if kind == "scoop":
        return False, _("Installed with Scoop: run `scoop update wsldu` in Windows.")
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
