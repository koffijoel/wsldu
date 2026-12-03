"""Scan history: small local snapshots of the folder sizes, to answer "what grew?".

One gzipped JSON file per scan in ~/.local/state/wsldu/history (readable by the user only, never sent anywhere).
Only folders of MIN_DIR or more are kept, and old snapshots are thinned out, see prune().
Disable it with WSLDU_NO_HISTORY=1 or --no-history; `wsldu --clear-history` deletes everything.
"""
import datetime
import gzip
import hashlib
import json
import os
import re
import tempfile
import time

from . import core
from .i18n import _

MIN_DIR = 10 << 20            # smaller folders are not recorded, smaller changes are not listed
MAX_DIRS = 20000              # per snapshot
KEEP_RECENT = 5               # always kept, then one per day...
KEEP_MAX = 40                 # ...up to this many, for each scanned folder
MAX_BYTES = 20 << 20          # for the whole history
DAY = 86400
_NAME = re.compile(r"([0-9a-f]{16})-(\d+)\.json\.gz")


def enabled():
    return not os.environ.get("WSLDU_NO_HISTORY")


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(core.HOME, ".local", "state")
    return os.path.join(base, "wsldu", "history")


def _key(root):
    """Scans made as root and as a user are kept apart: root sees more files, which would look like growth."""
    return hashlib.sha256(f"{int(core.IS_ROOT)}:{root}".encode("utf-8", "surrogateescape")).hexdigest()[:16]


def _files():
    """[(key, time, path, bytes)], newest first."""
    out = []
    try:
        with os.scandir(folder()) as it:
            for e in it:
                m = _NAME.fullmatch(e.name)
                if m:
                    out.append((m.group(1), int(m.group(2)), e.path, e.stat(follow_symlinks=False).st_size))
    except OSError:
        pass
    return sorted(out, key=lambda f: -f[1])


def times(root, before=None):
    """Times of the snapshots of root, newest first."""
    key = _key(root)
    return [t for k, t, _p, _s in _files() if k == key and (before is None or t < int(before))]


# ---------------------------------------------------------------- write


def _owner():
    """(uid, gid) to give the files to when started through sudo."""
    if core.IS_ROOT and os.environ.get("SUDO_UID"):
        return int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID") or -1)
    return None


def _make_folder(path, owner):
    if os.path.isdir(path):
        return
    _make_folder(os.path.dirname(path), owner)
    os.mkdir(path, 0o700)
    if owner:
        os.chown(path, *owner, follow_symlinks=False)


def _write(name, data):
    """Atomic, private (0600) write in the history folder."""
    owner, where = _owner(), folder()
    _make_folder(where, owner)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=where)                # mode 0600
    try:
        with os.fdopen(fd, "wb") as f:
            if owner:
                os.fchown(f.fileno(), *owner)
            f.write(data)
        os.replace(tmp, os.path.join(where, name))
    except OSError:
        os.unlink(tmp)
        raise


def _big_dirs(root):
    """{path relative to root: size} of the folders of MIN_DIR or more."""
    dirs, stack = {}, [("", root)]
    while stack:
        rel, node = stack.pop()
        dirs[rel] = node.size
        for c in list(node.children):
            if c.is_dir and c.size >= MIN_DIR:
                stack.append((rel + "/" + c.name if rel else c.name, c))
    return dirs


def save(scanner):
    """Record a finished scan. Never raises: the history must not break a scan."""
    if not enabled() or not scanner.done:
        return False
    try:
        dirs, floor = _big_dirs(scanner.root), MIN_DIR
        if len(dirs) > MAX_DIRS:
            top = sorted(dirs.items(), key=lambda kv: (-kv[1], len(kv[0])))
            floor = max(MIN_DIR, top[MAX_DIRS][1] + 1)        # every folder of this size or more is recorded
            dirs = {k: v for k, v in top[:MAX_DIRS] if v >= floor or not k}
        data = dict(v=1, root=scanner.root_path, time=int(scanner.started), floor=floor, dirs=dirs)
        _write(f"{_key(scanner.root_path)}-{data['time']}.json.gz",
               gzip.compress(json.dumps(data, separators=(",", ":")).encode(), 6))
        prune()
        return True
    except (OSError, ValueError):
        return False


def prune():
    """Per scanned folder: the KEEP_RECENT last snapshots, then the last one of each day. MAX_BYTES in total."""
    seen, total = {}, 0
    for key, t, path, size in _files():
        kept, days = seen.setdefault(key, ([], set()))
        day = time.strftime("%Y-%m-%d", time.localtime(t))
        keep = len(kept) < KEEP_RECENT or (day not in days and len(kept) < KEEP_MAX)
        if keep and total + size <= MAX_BYTES:
            kept.append(t)
            days.add(day)
            total += size
        else:
            os.unlink(path)


def clear():
    """Delete every snapshot. Returns how many."""
    files = _files()
    for _k, _t, path, _s in files:
        os.unlink(path)
    if os.path.exists(_disk_file()):
        os.unlink(_disk_file())
    return len(files)


# ---------------------------------------------------------------- virtual disk: space used inside Linux and .vhdx size


def _disk_file():
    return os.path.join(folder(), "disk-" + hashlib.sha256(core.DISTRO.encode()).hexdigest()[:16] + ".json")


def disk_points(days=None):
    """[[time, used, size]], oldest first, one per day at most."""
    if not enabled():
        return []
    try:
        with open(_disk_file(), encoding="utf-8") as f:
            points = [[int(t), int(u), int(s)] for t, u, s in json.load(f)]
    except (OSError, ValueError, TypeError):
        return []
    return [p for p in points if days is None or p[0] >= time.time() - days * DAY]


def record_disk(used, size, now=None):
    """Keep the last measure of each day. Never raises."""
    if not enabled():
        return
    now = int(now or time.time())
    points = [p for p in disk_points() if time.localtime(p[0])[:3] != time.localtime(now)[:3]]
    try:
        _write(os.path.basename(_disk_file()), json.dumps((points + [[now, int(used), int(size)]])[-400:]).encode())
    except OSError:
        pass


# ---------------------------------------------------------------- compare


def load(root, when):
    with gzip.open(os.path.join(folder(), f"{_key(root)}-{int(when)}.json.gz"), "rt", encoding="utf-8") as f:
        return json.load(f)


def parse_since(text):
    """'2026-12-01' (end of that day) or '7d' -> timestamp. ValueError if it is neither."""
    m = re.fullmatch(r"(\d{1,4})d", text.strip())
    if m:
        return time.time() - int(m.group(1)) * DAY
    day = datetime.datetime.strptime(text.strip(), "%Y-%m-%d")
    return (day + datetime.timedelta(days=1)).timestamp() - 1


def pick(available, since=None):
    """The last snapshot, or the last one taken at `since` or earlier (else the oldest one)."""
    if not available:
        return None
    if since is None:
        return available[0]
    return next((t for t in available if t <= since), available[-1])


def compare(scanner, snap):
    """Changes since a snapshot, biggest growth first.

    The changes do not overlap, so they can be added up: a folder is listed for what changed in it outside the
    subfolders that are compared on their own. A folder that appeared or vanished is listed once, as a whole.
    """
    old = snap["dirs"]
    floor = max(snap["floor"], MIN_DIR)
    kids = {}
    for rel in old:
        if rel:
            kids.setdefault(os.path.dirname(rel), []).append(rel)
    items = []

    def add(rel, delta, size, kind):
        if abs(delta) >= MIN_DIR:
            items.append(dict(path=os.path.join(scanner.root_path, rel) if rel else scanner.root_path,
                              delta=delta, size=size, kind=kind))

    stack = [("", scanner.root)]
    while stack:
        rel, node = stack.pop()
        own = node.size - old[rel]
        now = {(rel + "/" + c.name if rel else c.name): c for c in list(node.children) if c.is_dir}
        for crel, child in now.items():
            if crel in old:
                own -= child.size - old[crel]
                stack.append((crel, child))
            elif child.size >= floor + MIN_DIR:               # it was under the floor, or did not exist
                own -= child.size
                add(crel, child.size, child.size, "new")
        for crel in kids.get(rel, ()):
            if crel not in now:
                own += old[crel]
                add(crel, -old[crel], 0, "gone")
        add(rel, own, node.size, "changed")
    items.sort(key=lambda i: -i["delta"])
    return dict(since=snap["time"], total=scanner.root.size - old[""], floor=floor, items=items)


def last_snapshot(scanner):
    """The snapshot before this scan, or None."""
    when = pick(times(scanner.root_path, before=scanner.started)) if enabled() else None
    try:
        return load(scanner.root_path, when) if when is not None else None
    except (OSError, EOFError, ValueError):
        return None


def delta(scanner, snap, path, size):
    """Change of one folder since a snapshot (0 when it is too small to be known)."""
    old = snap["dirs"].get(os.path.relpath(path, scanner.root_path))
    if old is None:
        return size if size >= max(snap["floor"], MIN_DIR) + MIN_DIR else 0
    return size - old if abs(size - old) >= MIN_DIR else 0


def changes(scanner, when=None, since=None):
    """What the interfaces show: the available snapshots and the comparison with one of them."""
    res = dict(enabled=enabled(), times=[], since=None, total=0, floor=MIN_DIR, items=[])
    if not res["enabled"]:
        return res
    res["times"] = times(scanner.root_path, before=scanner.started)
    base = when if when in res["times"] else pick(res["times"], since)
    if base is not None:
        try:
            res.update(compare(scanner, load(scanner.root_path, base)))
        except (OSError, EOFError, ValueError, KeyError, TypeError) as ex:
            res["error"] = _("Unreadable snapshot: {err}", err=ex)
    return res


def signed(n):
    return ("+" if n >= 0 else "-") + core.human(abs(n))


def fmt_time(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
