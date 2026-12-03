"""Last scan kept on disk: shown at once at the next start, with its age, while a new scan runs.

The cache holds names and sizes, like the scan history: it is private (0600, ~/.cache/wsldu/scan), never sent anywhere, and
off with WSLDU_NO_HISTORY=1 / --no-history. Folders under MIN_SIZE are merged into the "small files" of their parent.
What it shows can be outdated, so check() compares with the real disk before anything is deleted.
"""
import gzip
import json
import os
import time

from . import core, history
from .i18n import _

VERSION = 1
MIN_SIZE = core.MIN_FILE
MAX_AGE = 30 * 86400
KEEP = 5                      # scanned folders
SLACK = 10 << 20              # a folder may grow by that much (or 10 %) since the cached scan and still be deleted


def folder():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(core.HOME, ".cache")
    return os.path.join(base, "wsldu", "scan")


def _file(root):
    return os.path.join(folder(), history._key(root) + ".json.gz")


def _files():
    try:
        with os.scandir(folder()) as it:
            return sorted((e.path for e in it if e.name.endswith(".json.gz")), key=lambda p: -os.lstat(p).st_mtime)
    except OSError:
        return []


def clear():
    for p in _files():
        os.unlink(p)


# ---------------------------------------------------------------- write


def save(sc):
    """Never raises: the cache must not break a scan."""
    if not history.enabled() or not sc.done:
        return False
    try:
        rows, stack = [], [(sc.root, 0)]
        while stack:                                          # parents always come before their children
            node, depth = stack.pop()
            small, nsmall = node.small, node.nsmall
            for c in list(node.children or ()):
                if c.is_dir and c.size < MIN_SIZE and not c.error:
                    small += c.size
                    nsmall += c.count
                else:
                    stack.append((c, depth + 1))
            rows.append((depth, node.name, int(node.is_dir), node.size, node.count, int(node.mtime or 0),
                         int(node.error) + 2 * int(node.regen), small, nsmall))
        data = dict(v=VERSION, root=sc.root_path, time=int(sc.started), elapsed=sc.elapsed, files=sc.files, dirs=sc.dirs,
                    errors=sc.errors, top=sc.top_files, rows=rows)
        core.write_private(_file(sc.root_path), gzip.compress(json.dumps(data, separators=(",", ":")).encode(), 1))
        for p in _files()[KEEP:]:
            os.unlink(p)
        return True
    except (OSError, ValueError):
        return False


def finished(sc):
    """End of a scan started by a UI."""
    history.save(sc)
    save(sc)


# ---------------------------------------------------------------- read


def load(root):
    """A finished Scanner rebuilt from the cache, or None (missing, too old, damaged, other version)."""
    root = os.path.abspath(root)
    if not history.enabled():
        return None
    try:
        with gzip.open(_file(root), "rb") as f:
            d = json.loads(f.read())
        age = time.time() - d["time"]
        if d["v"] != VERSION or d["root"] != root or not -60 < age < MAX_AGE:
            return None
        sc, path = core.Scanner(root), []
        for depth, name, is_dir, size, count, mtime, flags, small, nsmall in d["rows"]:
            if depth > len(path) or (depth == 0) != (sc.root is None):
                return None
            del path[depth:]
            node = core.Node(name, path[-1] if path else None, bool(is_dir), size, mtime)
            node.count, node.small, node.nsmall = count, small, nsmall
            node.error, node.regen = bool(flags & 1), bool(flags & 2)
            if path:
                path[-1].children.append(node)
            else:
                sc.root = node
            path.append(node)
            if node.regen:
                sc.regen.append(node)
        if sc.root is None or sc.root.name != root:
            return None
        stack = [sc.root]
        while stack:
            n = stack.pop()
            n.children.sort(key=lambda c: c.size, reverse=True)
            stack += [c for c in n.children if c.is_dir]
        sc.regen.sort(key=lambda c: c.size, reverse=True)
        sc.top_files = [(int(s), str(p)) for s, p in d["top"]]
        sc.files, sc.dirs, sc.errors = int(d["files"]), int(d["dirs"]), int(d["errors"])
        sc.started, sc.elapsed = d["time"], float(d["elapsed"])
        sc.bytes, sc.done, sc.cached = sc.root.size, True, int(d["time"])
        return sc
    except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None


# ---------------------------------------------------------------- use


def start(root, previous=None):
    """Start a scan. Returns what to show now: `previous` or the cached result when there is one, else the running scan."""
    if previous is not None and previous.next is not None:
        return previous                                       # already refreshing
    fresh = core.Scanner(root)
    shown = previous if previous is not None and previous.done and previous.root_path == fresh.root_path else load(root)
    fresh.start(finished)
    if shown is None:
        return fresh
    shown.cached, shown.next = int(shown.started), fresh
    return shown


def current(sc):
    """The running scan once it is finished, else sc. Deletions made in the meantime are carried over."""
    with sc.lock:
        fresh, gone = sc.next, list(sc.forgotten)
    if fresh is None or not fresh.done:
        return sc
    for path in gone:
        if not os.path.lexists(path):
            fresh.forget(path)
    return fresh


def check(sc, path):
    """(size, problem) before a deletion. On an outdated result, the real size is measured and a big surprise is refused."""
    node = sc.exact(path)
    if not sc.cached:
        return (node.size if node else None), ""
    real = core.du([path])
    if node is not None and real is not None and real > node.size + max(SLACK, node.size // 10):
        return real, _("{path} changed since the last scan: {size} now. Wait for the end of the scan.", path=path, size=core.human(real))
    return real, ""
