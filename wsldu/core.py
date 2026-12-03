"""Core logic shared by the terminal UI, the web UI and the CLI.

Scanning, Docker inventory, cleanup catalogue, Windows-side VHDX discovery and compaction.
Only the Python standard library is used.
"""
import base64
import heapq
import json
import os
import pwd
import queue
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import threading
import time

from . import __version__
from .i18n import _
from . import i18n

MIN_FILE = 1 << 20            # files < 1 MiB are aggregated into "small files"
TOP_FILES = 300
SLOW_RATE = 30000           # files/s below which the scan is I/O bound -> add threads
FAST_RATE = 70000           # files/s above which extra threads only add GIL contention -> park one
TASK_NAME = "wsldu-compact"
ALERT_TASK = "wsldu-alert"
ALERT_HOURS = 2

# Directories that can always be regenerated (dependencies, caches, build output).
REGEN_NAMES = {
    "node_modules", "__pycache__", ".next", ".nuxt", ".turbo", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", ".gradle", ".parcel-cache", ".terraform", ".angular", ".svelte-kit",
    ".expo", "bower_components", ".venv", "venv", "target",
}
# Ambiguous names are only flagged when a marker proves what they are.
REGEN_MARKERS = {
    ".venv": ("pyvenv.cfg",),
    "venv": ("pyvenv.cfg",),
    "target": ("../Cargo.toml", "../pom.xml", "../build.sbt"),
}

# ---------------------------------------------------------------- helpers


def human(n):
    if n is None:
        return "?"
    units = _("B KB MB GB TB").split()                # translatable: "o Ko Mo Go To" in French
    if len(units) != 5:
        units = ["B", "KB", "MB", "GB", "TB"]
    n = float(n)
    for unit in units:
        if abs(n) < 1024 or unit == units[-1]:
            return f"{n:.0f} {unit}" if unit == units[0] else f"{n:.1f} {unit}"
        n /= 1024


def age(then):
    """'12 min', '3 h', '5 d' since a timestamp."""
    s = max(0, time.time() - then)
    return _("{n} min", n=int(s // 60)) if s < 3600 else _("{n} h", n=int(s // 3600)) if s < 86400 else _("{n} d", n=int(s // 86400))


_DOCKER_UNITS = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12}


def parse_docker_size(s):
    m = re.match(r"\s*([\d.]+)\s*([kKMGT]?B)", s or "")
    return int(float(m.group(1)) * _DOCKER_UNITS[m.group(2).lower()]) if m else 0


def target_user():
    """The "real" user (SUDO_USER when started through sudo) and their home."""
    sudo_user = os.environ.get("SUDO_USER")
    name = sudo_user or pwd.getpwuid(os.getuid()).pw_name
    if not sudo_user and os.environ.get("HOME"):
        return name, os.environ["HOME"].rstrip("/") or "/"
    try:
        return name, pwd.getpwnam(name).pw_dir
    except KeyError:
        return name, os.path.expanduser("~")


USER, HOME = target_user()
IS_ROOT = os.geteuid() == 0
DISTRO = os.environ.get("WSL_DISTRO_NAME", "")


def tilde(p):
    return "~" + p[len(HOME):] if p == HOME or p.startswith(HOME + "/") else p


def expand(p):
    return HOME + p[1:] if p.startswith("~") else p


def has(cmd):
    return shutil.which(cmd) is not None


def is_wsl():
    try:
        with open("/proc/sys/kernel/osrelease") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def du(paths):
    """Cumulated physical size of the existing paths (None if none exists)."""
    paths = [p for p in paths if os.path.lexists(p)]
    if not paths:
        return None
    try:
        out = subprocess.run(["du", "-scxB1", *paths], capture_output=True, text=True, timeout=600).stdout
        return int(out.strip().splitlines()[-1].split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def win_exe(name):
    """Path of a Windows executable, even when Windows PATH interop is disabled."""
    found = shutil.which(name)
    if found:
        return found
    for root in ("/mnt/c", "/c", "/windows/c"):
        for sub in ("Windows/System32", "Windows/System32/WindowsPowerShell/v1.0", "Windows"):
            p = os.path.join(root, sub, name)
            if os.path.exists(p):
                return p
    return None


def run(cmd, root=False, interactive=False, timeout=3600):
    """Run a shell command. Returns (returncode, output).

    interactive=True inherits the terminal (sudo can ask for a password).
    Otherwise output is captured; when root is needed and sudo would ask for a password,
    `wsl.exe -u root` is used instead (no password needed: you own the distro).
    """
    if root and not IS_ROOT:
        if interactive:
            return subprocess.run("sudo sh -c " + shlex.quote(cmd), shell=True).returncode, ""
        rc, out = _capture("sudo -n sh -c " + shlex.quote(cmd), timeout)
        if rc == 0 or not re.search(r"password|terminal is required|a password", out, re.I):
            return rc, out
        wsl = win_exe("wsl.exe")
        if wsl and DISTRO:
            with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, dir="/tmp") as f:
                f.write(cmd + "\n")
            os.chmod(f.name, 0o644)
            try:
                return _capture(shlex.join([wsl, "-d", DISTRO, "-u", "root", "-e", "sh", f.name]), timeout)
            finally:
                os.unlink(f.name)
        return rc, out + "\n" + _("Root access needed: run `sudo wsldu`.")
    if interactive:
        return subprocess.run(cmd, shell=True).returncode, ""
    return _capture(cmd, timeout)


def _capture(cmd, timeout):
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, _("Timed out.")
    out = (p.stdout + p.stderr).replace(b"\0", b"").decode("utf-8", "replace")
    return p.returncode, out.strip()


# ---------------------------------------------------------------- private files (history, trash, settings)


def owner():
    """(uid, gid) to give the files to when started through sudo."""
    if IS_ROOT and os.environ.get("SUDO_UID"):
        return int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID") or -1)
    return None


def make_private_dir(path):
    if os.path.isdir(path):
        return
    make_private_dir(os.path.dirname(path))
    os.mkdir(path, 0o700)
    if owner():
        os.chown(path, *owner(), follow_symlinks=False)


def write_private(path, data):
    """Atomic write, mode 0600, in a folder created if needed."""
    make_private_dir(os.path.dirname(path))
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as f:
            if owner():
                os.fchown(f.fileno(), *owner())
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        os.unlink(tmp)
        raise


# ---------------------------------------------------------------- safety

PROTECTED = {
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib32", "/lib64", "/libx32", "/media",
    "/mnt", "/opt", "/proc", "/root", "/run", "/sbin", "/snap", "/srv", "/sys", "/tmp", "/usr",
    "/var", "/usr/bin", "/usr/lib", "/usr/local", "/usr/share", "/usr/sbin", "/var/lib", "/var/log",
    "/var/cache", "/var/lib/docker", "/var/lib/dpkg", "/var/lib/apt", "/init",
}


def is_protected(path):
    """True for system paths and Windows drives that must never be deleted wholesale."""
    p = os.path.normpath(os.path.abspath(path))
    if p in PROTECTED or p in (HOME, os.path.dirname(HOME)):
        return True
    if re.fullmatch(r"/mnt/[a-z]", p) or p.startswith("/mnt/wsl"):
        return True
    return p in (os.path.join(HOME, d) for d in (".ssh", ".gnupg", ".config", ".local", ".local/share"))


def delete_path(path, interactive=False):
    """Delete a file or directory. Returns (ok, message)."""
    if is_protected(path):
        return False, _("Refused: {path} is a protected system path.", path=path)
    if not os.path.lexists(path):
        return True, _("Already gone: {path}", path=path)
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    except PermissionError:
        rc, out = run(f"rm -rf -- {shlex.quote(path)}", root=True, interactive=interactive)
        if rc or os.path.lexists(path):
            return False, out or _("Permission denied.")
    except OSError as ex:
        return False, str(ex)
    return True, _("Deleted: {path}", path=path)

# ---------------------------------------------------------------- scan


class Node:
    __slots__ = ("name", "parent", "size", "count", "children", "is_dir", "small", "nsmall",
                 "error", "mtime", "regen")

    def __init__(self, name, parent, is_dir, size=0, mtime=0):
        self.name, self.parent, self.is_dir = name, parent, is_dir
        self.size, self.count, self.mtime = size, (0 if is_dir else 1), mtime
        self.children = [] if is_dir else None
        self.small = self.nsmall = 0
        self.error = self.regen = False

    def path(self):
        parts, n = [], self
        while n.parent is not None:
            parts.append(n.name)
            n = n.parent
        return os.path.join(n.name, *reversed(parts)) if parts else n.name


def is_regen(name, path):
    if name not in REGEN_NAMES:
        return False
    markers = REGEN_MARKERS.get(name)
    return not markers or any(os.path.exists(os.path.normpath(os.path.join(path, m))) for m in markers)


class Scanner:
    """Walks one filesystem (does not cross mount points) and builds a size tree."""

    def __init__(self, root):
        self.root_path = os.path.abspath(root)
        self.root = None
        self.done = False
        self.files = self.dirs = self.bytes = self.errors = 0
        self.current = ""
        self.top_files = []        # heap of (size, path)
        self.regen = []            # list of Node
        self.started = time.time()
        self.elapsed = 0
        self.lock = threading.Lock()
        self.cached = None         # time of the scan when this is an earlier result, see cache.py
        self.next = None           # the scan that will replace it
        self.forgotten = []        # paths deleted since

    def start(self, on_done=None):
        def go():
            self.run()
            if on_done:
                on_done(self)
        threading.Thread(target=go, daemon=True).start()
        return self

    def run(self, workers=None):
        """Parallel walk: os.scandir/stat release the GIL, so threads overlap disk I/O (big win on a cold cache)."""
        workers = workers or int(os.environ.get("WSLDU_THREADS", 0)) or min(8, (os.cpu_count() or 4))
        st = os.lstat(self.root_path)
        root = Node(self.root_path, None, True, st.st_blocks * 512)
        self._dev = st.st_dev
        self._seen_dirs = {(st.st_dev, st.st_ino): True}
        self._seen_links = {}
        lock = threading.Lock()
        work = queue.SimpleQueue()
        work.put((self.root_path, root, False))
        pending = [1]                                      # directories queued or being scanned
        order = []
        top = self.top_files

        target = [1]                                       # threads allowed to work right now
        stop = threading.Event()

        def worker(idx):
            while True:
                if idx >= target[0] and not stop.is_set():
                    time.sleep(0.05)                       # parked: the walk is fast enough without us
                    continue
                item = work.get()
                if item is None:
                    return
                path, node, in_regen = item
                self.current = path
                subdirs, nfiles, nbytes, errors, bigs, regens = self._scan_dir(path, node, in_regen)
                for sd in subdirs:
                    work.put(sd)
                with lock:
                    order.append(node)
                    self.dirs += 1
                    self.files += nfiles
                    self.bytes += nbytes
                    self.errors += errors
                    if regens:
                        self.regen.extend(regens)
                    for big in bigs:
                        if len(top) < TOP_FILES:
                            heapq.heappush(top, big)
                        elif big[0] > top[0][0]:
                            heapq.heapreplace(top, big)
                    pending[0] += len(subdirs) - 1
                    finished = pending[0] == 0
                if finished:
                    work.put(None)                         # wake one; run() then stops the others

        # Adaptive parallelism: threads only help when the disk is the bottleneck (cold cache). On a warm
        # cache they slow the walk down a lot (GIL convoy), so start with one and add more while it is slow.
        threads = []

        def spawn():
            t = threading.Thread(target=worker, args=(len(threads),), daemon=True)
            threads.append(t)
            t.start()

        spawn()
        last_files, last_t = 0, time.time()
        while True:
            threads[0].join(0.5)
            with lock:
                done = pending[0] == 0
            if done:
                break
            now = time.time()
            rate = (self.files - last_files) / max(now - last_t, 1e-6)
            last_files, last_t = self.files, now
            if rate < SLOW_RATE and target[0] < workers:
                target[0] += 1
                if len(threads) < target[0]:
                    spawn()
            elif rate > FAST_RATE and target[0] > 1:
                target[0] -= 1
        stop.set()
        for _t in threads:
            work.put(None)
        for t in threads:
            t.join()
        self.threads = len(threads)
        for n in reversed(order):
            n.children.sort(key=lambda c: c.size, reverse=True)
            if n.parent is not None:
                n.parent.size += n.size
                n.parent.count += n.count
        self.regen.sort(key=lambda c: c.size, reverse=True)
        self.top_files.sort(reverse=True)
        self.root = root
        self.elapsed = time.time() - self.started
        self.done = True

    def _scan_dir(self, path, node, in_regen):
        subdirs, bigs, regens = [], [], []
        nfiles = nbytes = errors = 0
        try:
            it = os.scandir(path)
        except OSError:
            node.error = True
            return subdirs, 0, 0, 1, bigs, regens
        with it:
            for e in it:
                try:
                    s = e.stat(follow_symlinks=False)
                except OSError:
                    errors += 1
                    continue
                size = s.st_blocks * 512
                if stat.S_ISDIR(s.st_mode):
                    if s.st_dev != self._dev:
                        continue                          # /proc, /mnt/c, overlays...
                    key = (s.st_dev, s.st_ino)
                    if self._seen_dirs.setdefault(key, path) is not path:
                        continue                          # bind mounts (/mnt/wslg/distro); setdefault is atomic
                    child = Node(e.name, node, True, size, s.st_mtime)
                    node.children.append(child)
                    if not in_regen and is_regen(e.name, e.path):
                        child.regen = True
                        regens.append(child)
                    subdirs.append((e.path, child, in_regen or child.regen))
                    continue
                if s.st_nlink > 1 and not stat.S_ISLNK(s.st_mode):
                    key = (s.st_dev, s.st_ino)
                    if self._seen_links.setdefault(key, path) is not path:
                        continue                          # hard link already counted
                nfiles += 1
                nbytes += size
                node.size += size
                node.count += 1
                if size >= MIN_FILE:
                    node.children.append(Node(e.name, node, False, size, s.st_mtime))
                    bigs.append((size, e.path))
                else:
                    node.small += size
                    node.nsmall += 1
        return subdirs, nfiles, nbytes, errors, bigs, regens

    def find(self, path):
        """Node for path, or its closest scanned ancestor."""
        node = self.root
        rel = os.path.relpath(os.path.abspath(path), self.root_path)
        if rel == "." or rel.startswith(".."):
            return node
        for part in rel.split(os.sep):
            nxt = next((c for c in node.children or [] if c.name == part), None)
            if nxt is None:
                break
            node = nxt
        return node

    def exact(self, path):
        node = self.find(path) if self.done else None
        return node if node is not None and node.path() == os.path.abspath(path) else None

    def contains(self, path):
        p = os.path.abspath(path)
        return p == self.root_path or p.startswith(self.root_path.rstrip("/") + "/")

    def forget(self, path):
        """Update the tree after path was deleted."""
        with self.lock:
            self.forgotten.append(path)
            node = self.exact(path)
            if node is not None and node.parent is not None:
                p = node.parent
                if node in p.children:
                    p.children.remove(node)
                while p is not None:
                    p.size -= node.size
                    p.count -= node.count
                    p = p.parent
            prefix = os.path.abspath(path)
            self.regen = [r for r in self.regen if not (r.path() + "/").startswith(prefix + "/")]
            self.top_files = [t for t in self.top_files if not (t[1] + "/").startswith(prefix + "/")]

    def status(self):
        return dict(root=self.root_path, done=self.done, files=self.files, dirs=self.dirs,
                    bytes=self.root.size if self.done else self.bytes, errors=self.errors,
                    current="" if self.done else self.current,
                    elapsed=round(self.elapsed if self.done else time.time() - self.started, 1),
                    cached=self.cached, next=self.next.status() if self.next else None)

# ---------------------------------------------------------------- docker


def _project_roots():
    raw = os.environ.get("WSLDU_PROJECTS", "project:projects:src:code:dev:work:repos:git:workspace:Projects")
    return [p if p.startswith("/") else os.path.join(HOME, p) for p in raw.split(":") if p]


_LABEL_DIRS = ("com.docker.compose.project.working_dir", "devcontainer.local_folder")


def project_root(path):
    """Walk up to the folder holding .git (without leaving HOME), else the path itself."""
    p = path
    while p.startswith(HOME + "/"):
        if os.path.exists(os.path.join(p, ".git")):
            return p
        p = os.path.dirname(p)
    return path


def project_dirs():
    """basename -> paths of project folders (2 levels below the project roots)."""
    found = {}
    for root in _project_roots():
        if not os.path.isdir(root):
            continue
        for lvl1 in sorted(os.scandir(root), key=lambda e: e.name):
            if not lvl1.is_dir() or lvl1.name.startswith("."):
                continue
            found.setdefault(lvl1.name.lower(), []).append(lvl1.path)
            try:
                for lvl2 in os.scandir(lvl1.path):
                    if lvl2.is_dir() and not lvl2.name.startswith("."):
                        found.setdefault(lvl2.name.lower(), []).append(lvl2.path)
            except OSError:
                pass
    return found


def guess_by_name(name, dirs):
    """"shop-local-pg" -> folder "shop": longest token prefix matching a project folder."""
    toks = [t for t in re.split(r"[-_.]", name.lower()) if t]
    for n in range(len(toks), 0, -1):
        for sep in ("-", "_", ""):
            hit = dirs.get(sep.join(toks[:n]))
            if hit:
                return min(hit, key=len)
    return None


def fmt_project(proj):
    if not proj:
        return ""
    return tilde(proj["path"]) + ("" if proj["sure"] else " ?")


def docker_json(*args):
    out = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)
    return json.loads(out.stdout) if out.returncode == 0 and out.stdout.strip() else []


def container_project(c, dirs):
    """(folder, sure?) for a `docker inspect` container record."""
    labels = c.get("Config", {}).get("Labels") or {}
    for k in _LABEL_DIRS:
        if labels.get(k):
            return project_root(labels[k]), True
    binds = [m["Source"] for m in c.get("Mounts") or []
             if m.get("Type") == "bind" and m.get("Source", "").startswith(HOME + "/")]
    if binds:
        return project_root(os.path.commonpath(binds)), True
    p = guess_by_name(c.get("Name", "").lstrip("/"), dirs)
    return (p, False) if p else (None, False)


DOCKER_KINDS = {"container": "container", "image": "image", "volume": "volume", "build-cache": "build cache"}
_DOCKER_ID = re.compile(r"[\w][\w.:/@+-]*")


class Docker:
    def __init__(self):
        self.available = has("docker")
        self.loading = False
        self.loaded = False
        self.error = ""
        self.summary = []          # dicts: type, size, reclaimable, total, active
        self.items = []            # dicts: kind, id, label, size, unused, info, project

    def refresh_async(self):
        if self.available and not self.loading:
            self.loading = True
            threading.Thread(target=self.load, daemon=True).start()

    def load(self):
        self.loading = True
        try:
            out = subprocess.run(["docker", "system", "df", "--format", "{{json .}}"],
                                 capture_output=True, text=True, timeout=120)
            if out.returncode:
                self.error = out.stderr.strip() or _("docker unavailable")
                return
            summary = []
            for line in out.stdout.splitlines():
                d = json.loads(line)
                summary.append(dict(type=d["Type"], size=parse_docker_size(d["Size"]),
                                    reclaimable=parse_docker_size(d["Reclaimable"]),
                                    total=int(d["TotalCount"]), active=int(d["Active"])))
            self.summary = summary
            out = subprocess.run(["docker", "system", "df", "-v", "--format", "{{json .}}"],
                                 capture_output=True, text=True, timeout=600)
            d = json.loads(out.stdout)
            cproj, iproj, vproj = self._projects(d)
            items = []
            for c in d.get("Containers") or []:
                running = c.get("State") == "running"
                items.append(dict(kind="container", id=c["ID"][:12], size=parse_docker_size(c.get("Size")),
                                  unused=not running, label=f"{c['Names']}  ({c['Image']})",
                                  info=c.get("Status", ""), project=cproj.get(c["ID"][:12])))
            for i in d.get("Images") or []:
                iid = i["ID"].split(":")[-1][:12]
                n = i.get("Containers")
                items.append(dict(kind="image", id=iid, size=parse_docker_size(i.get("UniqueSize") or i.get("Size")),
                                  unused=n in ("0", 0), label=f"{i['Repository']}:{i['Tag']}",
                                  info=_("{age}, {n} container(s)", age=i.get("CreatedSince", ""), n=n),
                                  project=iproj.get(iid)))
            for v in d.get("Volumes") or []:
                items.append(dict(kind="volume", id=v["Name"], size=parse_docker_size(v.get("Size")),
                                  unused=v.get("Links") in ("0", 0), label=v["Name"][:48],
                                  info=_("{n} link(s)", n=v.get("Links")), project=vproj.get(v["Name"])))
            bc = sum(parse_docker_size(b.get("Size")) for b in d.get("BuildCache") or [] if b.get("InUse") != "true")
            if bc:
                items.append(dict(kind="build-cache", id="", size=bc, unused=True,
                                  label=_("Build cache (everything unused)"), info="", project=None))
            items.sort(key=lambda x: x["size"], reverse=True)
            self.items = items
            self.error = ""
            self.loaded = True
        except Exception as ex:  # noqa: BLE001 - docker output is not under our control
            self.error = str(ex)
        finally:
            self.loading = False

    @staticmethod
    def _projects(df):
        """Map containers / images / volumes to a project folder: {id: {path, sure}}."""
        cproj, iproj, vproj = {}, {}, {}

        def P(path, sure):
            return dict(path=path, sure=sure)
        try:
            dirs = project_dirs()
            ids = [c["ID"] for c in df.get("Containers") or []]
            by_compose = {}
            for c in docker_json("inspect", *ids) if ids else []:
                path, sure = container_project(c, dirs)
                if not path:
                    continue
                cproj[c["Id"][:12]] = P(path, sure)
                iproj.setdefault(c.get("Image", "").split(":")[-1][:12], set()).add((path, sure))
                for m in c.get("Mounts") or []:
                    if m.get("Type") == "volume" and m.get("Name"):
                        vproj.setdefault(m["Name"], P(path, sure))
                cp = (c.get("Config", {}).get("Labels") or {}).get("com.docker.compose.project")
                if cp and sure:
                    by_compose.setdefault(cp, path)
            for iid, s in list(iproj.items()):
                paths = {p for p, _ in s}
                iproj[iid] = P(*next(iter(s))) if len(paths) == 1 else P(_("{n} projects", n=len(paths)), True)
            imgs = [i for i in df.get("Images") or [] if i["ID"].split(":")[-1][:12] not in iproj]
            insp = {i["Id"].split(":")[-1][:12]: i for i in
                    (docker_json("image", "inspect", *[i["ID"] for i in imgs]) if imgs else [])}
            for i in imgs:
                iid = i["ID"].split(":")[-1][:12]
                cp = (insp.get(iid, {}).get("Config", {}).get("Labels") or {}).get("com.docker.compose.project")
                if cp in by_compose:
                    iproj[iid] = P(by_compose[cp], True)
                elif i.get("Repository") not in (None, "", "<none>"):
                    p = guess_by_name(i["Repository"].rsplit("/", 1)[-1], dirs)
                    if p:
                        iproj[iid] = P(p, False)
            vols = [v["Name"] for v in df.get("Volumes") or [] if v["Name"] not in vproj]
            for v in docker_json("volume", "inspect", *vols) if vols else []:
                cp = (v.get("Labels") or {}).get("com.docker.compose.project")
                if cp in by_compose:
                    vproj[v["Name"]] = P(by_compose[cp], True)
                elif cp or not re.fullmatch(r"[0-9a-f]{64}", v["Name"]):
                    p = guess_by_name(cp or v["Name"], dirs)
                    if p:
                        vproj[v["Name"]] = P(p, False)
        except Exception:  # noqa: BLE001 - project guessing is best effort
            pass
        return cproj, iproj, vproj

    @staticmethod
    def delete_cmd(kind, ident):
        if kind == "build-cache":
            return "docker builder prune -a -f"
        if kind not in ("container", "image", "volume") or not _DOCKER_ID.fullmatch(ident or ""):
            raise ValueError(_("Invalid Docker object."))
        return {"container": "docker rm -f ", "image": "docker rmi ", "volume": "docker volume rm "}[kind] \
            + shlex.quote(ident)

# ---------------------------------------------------------------- cleanup catalogue


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def podman_items():
    """Podman without root, the usual setup in WSL. Never asked when it has no storage: the command would create one."""
    store = os.path.join(os.environ.get("XDG_DATA_HOME") or expand("~/.local/share"), "containers", "storage")
    try:
        if not has("podman") or os.stat(store).st_uid != os.geteuid():      # with sudo, podman shows the storage of root
            return []
        out = subprocess.run(["podman", "system", "df", "--format", "json"], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=30).stdout
        size = {d["Type"]: int(d["RawReclaimable"]) for d in json.loads(out)}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return []
    return [dict(paths=[store], **it) for it in (
        dict(label="Podman: stopped containers", size=size.get("Containers"),
             cmd="podman container prune -f", warn="Removes every container that is not running."),
        dict(label="Podman: dangling images (<none>)", size=None, cmd="podman image prune -f", warn=""),
        dict(label="Podman: ALL unused images", size=size.get("Images"),
             cmd="podman image prune -a -f", warn="They will have to be pulled / rebuilt again."),
        # no size: recent versions keep the named volumes, 4.x removes them too
        dict(label="Podman: unused volumes", size=None, cmd="podman volume prune -f", warn="POSSIBLE DATA LOSS (databases...)."),
    )]


def cleanup_items(docker):
    """Cleanup actions: dicts with id, label, paths, cmd, root, warn, size."""
    ds = {s["type"]: s["reclaimable"] for s in docker.summary}
    items = []
    if docker.available and not docker.error:
        items += [
            dict(label="Docker: stopped containers", size=ds.get("Containers"),
                 cmd="docker container prune -f", warn="Removes every container that is not running."),
            dict(label="Docker: build cache", size=ds.get("Build Cache"),
                 cmd="docker builder prune -a -f", warn="Next builds will be slower."),
            dict(label="Docker: dangling images (<none>)", size=None, cmd="docker image prune -f", warn=""),
            dict(label="Docker: ALL unused images", size=ds.get("Images"),
                 cmd="docker image prune -a -f", warn="They will have to be pulled / rebuilt again."),
            dict(label="Docker: unused volumes", size=ds.get("Local Volumes"),
                 cmd="docker volume prune -a -f", warn="POSSIBLE DATA LOSS (databases...)."),
        ]
    items += podman_items()
    sys_items = [
        ("APT package cache (.deb)", ["/var/cache/apt/archives"], "apt-get clean", ""),
        ("systemd journal", ["/var/log/journal"], "journalctl --vacuum-size=100M", "Keeps 100 MB."),
        ("Old rotated / compressed logs", None,
         r"find /var/log -type f \( -name '*.gz' -o -name '*.[0-9]' -o -name '*.old' \) -delete", ""),
        ("/tmp (files not accessed for 7 days)", ["/tmp"],
         "find /tmp -xdev -mindepth 1 -type f -atime +7 -delete", ""),
        ("/var/tmp (files older than 7 days)", ["/var/tmp"],
         "find /var/tmp -xdev -mindepth 1 -type f -atime +7 -delete", ""),
        ("Crash dumps", ["/var/crash", "/var/lib/systemd/coredump"],
         "rm -rf /var/crash/* /var/lib/systemd/coredump/*", ""),
        ("Snap: old revisions", ["/var/lib/snapd/snaps"],
         "snap list --all | awk '/disabled/{print $1, $3}' | while read n r; do snap remove \"$n\" --revision=\"$r\"; done",
         ""),
    ]
    user_items = [
        ("pip cache", ["~/.cache/pip"], "rm -rf ~/.cache/pip", ""),
        ("uv cache", ["~/.cache/uv"], "rm -rf ~/.cache/uv", ""),
        ("npm cache", ["~/.npm/_cacache"], "rm -rf ~/.npm/_cacache", ""),
        ("yarn cache", ["~/.cache/yarn", "~/.yarn/berry/cache"], "rm -rf ~/.cache/yarn ~/.yarn/berry/cache", ""),
        ("pnpm store", ["~/.local/share/pnpm/store", "~/.pnpm-store"],
         "rm -rf ~/.local/share/pnpm/store ~/.pnpm-store", ""),
        ("bun cache", ["~/.bun/install/cache"], "rm -rf ~/.bun/install/cache", ""),
        ("Go build cache", ["~/.cache/go-build"], "rm -rf ~/.cache/go-build", ""),
        ("Go modules", ["~/go/pkg/mod"], "chmod -R u+w ~/go/pkg/mod && rm -rf ~/go/pkg/mod", ""),
        ("Cargo cache (registry/git)", ["~/.cargo/registry/cache", "~/.cargo/registry/src", "~/.cargo/git/checkouts"],
         "rm -rf ~/.cargo/registry/cache ~/.cargo/registry/src ~/.cargo/git/checkouts", ""),
        ("Maven repository", ["~/.m2/repository"], "rm -rf ~/.m2/repository", ""),
        ("Gradle caches", ["~/.gradle/caches"], "rm -rf ~/.gradle/caches", ""),
        ("Playwright browsers", ["~/.cache/ms-playwright"], "rm -rf ~/.cache/ms-playwright",
         "Download them again with `npx playwright install`."),
        ("Puppeteer cache", ["~/.cache/puppeteer"], "rm -rf ~/.cache/puppeteer", ""),
        ("HuggingFace models", ["~/.cache/huggingface"], "rm -rf ~/.cache/huggingface",
         "Models will be downloaded again."),
        ("PyTorch models", ["~/.cache/torch/hub"], "rm -rf ~/.cache/torch/hub", "Models will be downloaded again."),
        ("Keras models", ["~/.keras/models"], "rm -rf ~/.keras/models", "Models will be downloaded again."),
        ("LM Studio models", ["~/.lmstudio/models", "~/.cache/lm-studio/models"], None, "Explore it."),
        ("pre-commit cache", ["~/.cache/pre-commit"], "rm -rf ~/.cache/pre-commit", ""),
        ("node-gyp cache", ["~/.cache/node-gyp"], "rm -rf ~/.cache/node-gyp", ""),
        ("Trash", ["~/.local/share/Trash"], "rm -rf ~/.local/share/Trash/*", ""),
        ("Thumbnails", ["~/.cache/thumbnails"], "rm -rf ~/.cache/thumbnails", ""),
        ("VS Code Server (old versions included)", ["~/.vscode-server"], None,
         "Explore it and delete old folders in bin/ and extensions/."),
        ("Cursor Server", ["~/.cursor-server"], None, "Explore it."),
        ("Ollama models", ["~/.ollama/models", "/usr/share/ollama/.ollama/models"], "ollama list",
         "Then remove a model with `ollama rm <model>`."),
        ("~/.cache (total)", ["~/.cache"], None, "Explore it."),
    ]
    for label, paths, cmd, warn in sys_items:
        if paths is None or any(os.path.exists(p) for p in paths):
            items.append(dict(label=label, paths=paths or ["/var/log"], cmd=cmd, root=True, warn=warn,
                              measure=paths is not None, size=None))
    for label, paths, cmd, warn in user_items:
        paths = [expand(p) for p in paths]
        if any(os.path.exists(p) for p in paths):
            items.append(dict(label=label, paths=paths, cmd=cmd and cmd.replace("~", HOME), root=False,
                              warn=warn, measure=True, size=None))
    for it in items:
        it["id"] = _slug(it["label"])
        it.setdefault("root", False)
        it.setdefault("paths", [])
        it.setdefault("measure", False)
        it["info_only"] = bool(it["cmd"]) and it["cmd"].startswith("ollama list")
    from . import rules                                       # the never-suggest list hides what would delete something in it
    shield = rules.Never()
    return [it for it in items if not it["cmd"] or it["info_only"] or not any(shield.problem(p) for p in it["paths"])]


def measure_cleanup(items, done_cb=None):
    def work():
        for it in items:
            if it.get("measure"):
                it["size"] = du(it["paths"])
        if done_cb:
            done_cb()
    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


def run_cleanup(item, interactive=False):
    rc, out = run(item["cmd"], root=item.get("root"), interactive=interactive)
    if item.get("measure"):
        item["size"] = du(item["paths"])
    return rc, out

# ---------------------------------------------------------------- windows side (VHDX)

# Shared PowerShell: find every WSL distro disk and Docker Desktop disk of the current user.
DISCOVER_PS = r"""
function Get-WslduDisks {
  $disks = @()
  $lxss = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
  foreach ($k in (Get-ChildItem $lxss -ErrorAction SilentlyContinue)) {
    $p = Get-ItemProperty $k.PSPath
    if (-not $p.BasePath) { continue }
    $base = $p.BasePath -replace '^\\\\\?\\', ''
    $file = if ($p.VhdFileName) { $p.VhdFileName } else { 'ext4.vhdx' }
    $kind = if ($p.DistributionName -like 'docker-desktop*') { 'docker' } else { 'distro' }
    $disks += [pscustomobject]@{ name = [string]$p.DistributionName; path = (Join-Path $base $file); kind = $kind }
  }
  $roots = @(Join-Path $env:LOCALAPPDATA 'Docker\wsl')
  foreach ($f in 'settings-store.json', 'settings.json') {
    $s = Join-Path $env:APPDATA "Docker\$f"
    if (Test-Path -LiteralPath $s) {
      try { $j = Get-Content -LiteralPath $s -Raw | ConvertFrom-Json; if ($j.CustomWslDistroDir) { $roots += $j.CustomWslDistroDir } } catch {}
    }
  }
  foreach ($r in ($roots | Select-Object -Unique)) {
    if (-not (Test-Path -LiteralPath $r)) { continue }
    foreach ($f in (Get-ChildItem -LiteralPath $r -Recurse -Filter *.vhdx -File -ErrorAction SilentlyContinue)) {
      if (($disks | ForEach-Object { $_.path }) -notcontains $f.FullName) {
        $disks += [pscustomobject]@{ name = 'Docker Desktop (' + $f.Directory.Name + ')'; path = $f.FullName; kind = 'docker' }
      }
    }
  }
  return $disks
}
"""

PROBE_PS = DISCOVER_PS + r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$task = Get-ScheduledTask -TaskName '%%TASK%%' -ErrorAction SilentlyContinue
$installed = Join-Path $env:ProgramData 'wsldu\compact.ps1'
$taskVersion = ''
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
if (Test-Path -LiteralPath $installed) {
  $m = Select-String -LiteralPath $installed -Pattern '^# wsldu-version: (.+)$' | Select-Object -First 1
  if ($m) { $taskVersion = $m.Matches[0].Groups[1].Value.Trim() }
}
[pscustomobject]@{
  disks = @(Get-WslduDisks)
  userprofile = $env:USERPROFILE
  localappdata = $env:LOCALAPPDATA
  user = "$env:USERDOMAIN\$env:USERNAME"
  hyperv = [bool](Get-Command Optimize-VHD -ErrorAction SilentlyContinue)
  task = [bool]$task
  task_version = $taskVersion
  alert = [bool](Get-ScheduledTask -TaskName '%%ALERT%%' -ErrorAction SilentlyContinue)
  docker_running = [bool](Get-Process 'Docker Desktop', 'com.docker.backend', 'com.docker.build' -ErrorAction SilentlyContinue)
  windows = "$($cv.EditionID) $($cv.DisplayVersion) (10.0.$($cv.CurrentBuild).$($cv.UBR))"
  default = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss').DefaultDistribution
} | ConvertTo-Json -Depth 4 -Compress
""".replace("%%TASK%%", TASK_NAME).replace("%%ALERT%%", ALERT_TASK)


def powershell(script, timeout=60):
    """Run a PowerShell script through -EncodedCommand (no quoting issues through interop)."""
    exe = win_exe("powershell.exe")
    if not exe:
        raise OSError(_("powershell.exe not found: is Windows interop enabled?"))
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    p = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, timeout=timeout, cwd="/")
    return p.returncode, p.stdout.decode("utf-8", "replace").replace("\r", "").strip()


def wslpath(p, to="u"):
    try:
        out = subprocess.run(["wslpath", "-" + to, p], capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _linux_path(win):
    lin = wslpath(win, "u")
    if lin:
        return lin
    m = re.match(r"([A-Za-z]):\\(.*)", win)
    return f"/mnt/{m.group(1).lower()}/" + m.group(2).replace("\\", "/") if m else None


def last_compaction(localappdata_lin):
    if not localappdata_lin:
        return None
    try:
        with open(os.path.join(localappdata_lin, "wsldu", "last-compact.json"), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _wsl(*args, timeout=20):
    """(return code, output) of wsl.exe. Its own messages are UTF-16, those of Linux commands UTF-8."""
    exe = win_exe("wsl.exe")
    if not exe:
        return 127, ""
    try:
        p = subprocess.run([exe, *args], capture_output=True, timeout=timeout, cwd="/", stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return p.returncode, p.stdout.decode("utf-16-le" if b"\0" in p.stdout else "utf-8", "replace").replace("\r", "").replace("\ufeff", "")


def running_distros():
    """Names of the running distros. Listing them starts nothing."""
    rc, out = _wsl("-l", "--running", "-q")
    return {line.strip() for line in out.splitlines() if line.strip()} if rc == 0 else set()


def _used_in(name):
    """Bytes used on / in another distro. STARTS the distro when it is stopped: see estimate()."""
    rc, out = _wsl("-d", name, "-e", "df", "-kP", "/", timeout=60)          # POSIX options: BusyBox has them too
    m = re.search(r"\s\d+\s+(\d+)\s+\d+\s+\d+%\s+/\s*$", out)
    return int(m.group(1)) * 1024 if rc == 0 and m else None


_measured = {}                 # distro -> (used, time): kept when it stops again


def add_estimates(disks):
    """Space used in the other distros: asked to the running ones, last known value for the stopped ones."""
    others = [d for d in disks if d["kind"] == "distro" and not d["current"]]
    running = running_distros() if others else set()
    for d in disks:
        d["state"] = None if d["kind"] != "distro" else "running" if d["current"] or d["name"] in running else "stopped"

    def ask(d):
        used = _used_in(d["name"])
        if used is not None:
            _measured[d["name"]] = (used, time.time())
    threads = [threading.Thread(target=ask, args=(d,), daemon=True) for d in others if d["state"] == "running"]
    for t in threads:
        t.start()
    for t in threads:
        t.join(65)
    for d in others:
        if d["name"] in _measured:
            d["used"], d["measured"] = _measured[d["name"]]
            d["reclaimable"] = max(d["size"] - d["used"], 0)


def estimate(info, name):
    """The user asked for it: start this distro if needed and measure it. Returns (ok, message)."""
    d = next((d for d in info.get("disks", []) if d["name"] == name and d["kind"] == "distro"), None)
    if d is None:
        return False, _("No virtual disk found.")
    used = shutil.disk_usage("/").used if d["current"] else _used_in(name)
    if used is None:
        return False, _("Could not read the space used in {name}.", name=name)
    _measured[name] = (used, time.time())
    return True, _("{name}: Linux uses {used}, about {rec} can be given back to Windows.", name=name, used=human(used),
                   rec=human(max(d["size"] - used, 0)))


def windows_info():
    """Everything the VHDX tab needs. Returns a dict; 'error' is set when unavailable."""
    if not is_wsl():
        return dict(error=_("Not running inside WSL."), disks=[])
    try:
        rc, out = powershell(PROBE_PS)
        info = json.loads(out[out.index("{"):]) if "{" in out else None
    except (OSError, ValueError, subprocess.SubprocessError) as ex:
        return dict(error=str(ex), disks=[])
    if not info:
        return dict(error=_("Could not query Windows (PowerShell returned {rc}).", rc=rc), disks=[])
    disks = info.get("disks") or []
    if isinstance(disks, dict):
        disks = [disks]
    used = shutil.disk_usage("/").used
    res = []
    for d in disks:
        lin = _linux_path(d["path"])
        try:
            s = os.stat(lin)
        except (OSError, TypeError):
            continue                                   # WSL1 distro or stale registry entry
        try:
            u = shutil.disk_usage(os.path.dirname(lin))
            free, total = u.free, u.total
        except OSError:
            free = total = None
        cur = d["name"] == DISTRO
        size = min(s.st_size, s.st_blocks * 512) if s.st_blocks else s.st_size
        res.append(dict(name=d["name"], win=d["path"], lin=lin, kind=d.get("kind", "distro"), size=size,
                        current=cur, used=used if cur else None,
                        reclaimable=max(size - used, 0) if cur else None,
                        drive=d["path"][:2].upper(), drive_free=free, drive_total=total))
    res.sort(key=lambda d: (not d["current"], d["kind"] == "docker", -d["size"]))
    add_estimates(res)
    lad = info.get("localappdata")
    info.update(disks=res, error="", localappdata_lin=_linux_path(lad) if lad else None)
    info["last"] = last_compaction(info["localappdata_lin"])
    info["alert_gb"] = refresh_alert(info) if info.get("alert") else 0
    info["task_outdated"] = bool(info.get("task")) and info.get("task_version") != __version__
    return info


def fstrim():
    """Tell the virtual disk which blocks are free (needed before compaction)."""
    if IS_ROOT:
        return run("fstrim -av")
    wsl = win_exe("wsl.exe")
    if wsl and DISTRO:
        rc, out = _capture(shlex.join([wsl, "-d", DISTRO, "-u", "root", "-e", "fstrim", "-av"]), 600)
        if rc == 0:
            return rc, out
    return run("fstrim -av", root=True)


COMPACT_PS1 = r"""# wsldu-version: %%VERSION%%
# wsldu - compact WSL / Docker Desktop virtual disks (VHDX) so Windows gets the freed space back.
# https://github.com/%%REPO%%
#
#   powershell -ExecutionPolicy Bypass -File compact.ps1                 # every disk found, asks first
#   powershell -ExecutionPolicy Bypass -File compact.ps1 -Yes            # silent: no question
#   powershell -ExecutionPolicy Bypass -File compact.ps1 -Paths 'C:\a.vhdx|D:\b.vhdx'
#
# Must run as Administrator. WSL is shut down (wsl --shutdown) during the operation.
param(
  [string]$Paths = '',     # VHDX files separated by '|' (default: every WSL / Docker Desktop disk)
  [switch]$Yes,            # silent mode: no confirmation, no pause at the end
  [string]$Lang = 'en',
  [string]$Log = ''        # JSON result (default: %LOCALAPPDATA%\wsldu\last-compact.json)
)
# Messages of the interface language, injected by wsldu from wsldu/locales/<lang>.json
$M = @{
%%MESSAGES%%
}
function T([string]$s) { if ($M.ContainsKey($s) -and $M[$s]) { $M[$s] } else { $s } }
function Pause-End { if (-not $Yes) { Read-Host (T 'Press Enter to close') | Out-Null } }
%%DISCOVER%%
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  Write-Host (T 'This script must run as Administrator.') -ForegroundColor Red
  Pause-End; exit 1
}
if (-not $Log) { $Log = Join-Path $env:LOCALAPPDATA 'wsldu\last-compact.json' }
New-Item -ItemType Directory -Force -Path (Split-Path $Log) | Out-Null
Start-Transcript -Path ([IO.Path]::ChangeExtension($Log, '.log')) -Force | Out-Null

if ($Paths) { $targets = @($Paths -split '\|' | Where-Object { $_ }) }
else { $targets = @((Get-WslduDisks) | ForEach-Object { $_.path }) }
$targets = @($targets | Where-Object { $_ -like '*.vhdx' -and (Test-Path -LiteralPath $_) })
if (-not $targets) {
  Write-Host (T 'No virtual disk found.') -ForegroundColor Yellow
  Stop-Transcript | Out-Null; Pause-End; exit 2
}
Write-Host (T 'Disks to compact:')
foreach ($p in $targets) { Write-Host ('  {0,8:N1} GB  {1}' -f ((Get-Item -LiteralPath $p).Length / 1GB), $p) }

# Docker Desktop keeps its disk open: close it during the operation, restart it afterwards.
$dockerExe = $null
$dockerProcs = Get-Process 'Docker Desktop', 'com.docker.backend', 'com.docker.build' -ErrorAction SilentlyContinue
if ($dockerProcs) {
  $dockerExe = ($dockerProcs | Where-Object { $_.ProcessName -eq 'Docker Desktop' } | Select-Object -First 1).Path
}
Write-Host ''
Write-Host (T 'WARNING: every WSL session (terminals, editors, Docker containers...) will be stopped.') -ForegroundColor Yellow
if ($dockerProcs) { Write-Host (T 'Docker Desktop will be closed and restarted.') -ForegroundColor Yellow }
Write-Host (T 'Back up important data first: the virtual disk files are modified.') -ForegroundColor Yellow
if (-not $Yes) {
  $answer = Read-Host (T 'Type Y then Enter to continue')
  if ($answer -notmatch ('^(' + (T 'y|yes') + ')$')) { Write-Host (T 'Cancelled.'); Stop-Transcript | Out-Null; exit 3 }
}
if ($dockerProcs) { $dockerProcs | Stop-Process -Force -ErrorAction SilentlyContinue }
Write-Host (T 'Shutting down WSL...')
wsl.exe --shutdown
Start-Sleep -Seconds 3

$useHyperV = [bool](Get-Command Optimize-VHD -ErrorAction SilentlyContinue)
$results = @()
foreach ($p in $targets) {
  $r = [ordered]@{ path = $p; before = (Get-Item -LiteralPath $p).Length; after = 0; status = 'ok'; error = '' }
  $free = $false
  for ($i = 0; $i -lt 30; $i++) {   # wait until WSL releases the file
    try { [IO.File]::Open($p, 'Open', 'ReadWrite', 'None').Close(); $free = $true; break } catch { Start-Sleep -Seconds 2 }
  }
  if (-not $free) {
    $r.status = 'busy'; $r.error = (T 'File still in use, skipped.')
    Write-Host "  $p : $($r.error)" -ForegroundColor Red
  } else {
    Write-Host ((T 'Compacting {0} ({1:N1} GB)...') -f $p, ($r.before / 1GB))
    try {
      if ($useHyperV) { Optimize-VHD -Path $p -Mode Full -ErrorAction Stop }
      else {
        $tmp = New-TemporaryFile
        @("select vdisk file=`"$p`"", 'attach vdisk readonly', 'compact vdisk', 'detach vdisk') | Set-Content $tmp -Encoding ascii
        $out = diskpart /s $tmp
        Remove-Item $tmp
        if ($LASTEXITCODE -ne 0) { throw ($out -join "`n") }
      }
    } catch { $r.status = 'error'; $r.error = $_.Exception.Message; Write-Host "  $($r.error)" -ForegroundColor Red }
  }
  $r.after = (Get-Item -LiteralPath $p).Length
  Write-Host ((T '  -> {0:N1} GB reclaimed') -f (($r.before - $r.after) / 1GB)) -ForegroundColor Green
  $results += [pscustomobject]$r
}
if ($dockerExe) { Start-Process explorer.exe -ArgumentList "`"$dockerExe`"" }   # explorer = non-elevated restart

$reclaimed = 0
foreach ($r in $results) { $reclaimed += ($r.before - $r.after) }
[ordered]@{
  version = '%%VERSION%%'; date = (Get-Date).ToString('o'); silent = [bool]$Yes
  method = $(if ($useHyperV) { 'Optimize-VHD' } else { 'diskpart' }); reclaimed = $reclaimed; disks = @($results)
} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $Log -Encoding UTF8

$msg = (T 'wsldu: {0:N1} GB given back to Windows.') -f ($reclaimed / 1GB)
Write-Host ''; Write-Host $msg -ForegroundColor Green
if ($Yes) {   # small Windows notification, since there is no window
  try {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $n = New-Object System.Windows.Forms.NotifyIcon
    $n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true
    $n.ShowBalloonTip(8000, 'wsldu', $msg, 'Info'); Start-Sleep -Seconds 8; $n.Dispose()
  } catch {}
}
Stop-Transcript | Out-Null
Pause-End
"""

INSTALL_TASK_PS1 = r"""# wsldu - install the scheduled task that compacts WSL disks without any UAC prompt.
param([string]$Src, [string]$User, [string]$Lang = 'en')
$ErrorActionPreference = 'Stop'
try {
  $dir = Join-Path $env:ProgramData 'wsldu'
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $dst = Join-Path $dir 'compact.ps1'
  Copy-Item -LiteralPath $Src -Destination $dst -Force
  # Only Administrators / SYSTEM may modify the script that runs elevated; users can read it.
  icacls $dir /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null
  $arg = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$dst`" -Yes -Lang $Lang"
  $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
  $principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Highest
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
  Register-ScheduledTask -TaskName '%%TASK%%' -Action $action -Principal $principal -Settings $settings `
    -Description 'wsldu: compact WSL / Docker Desktop virtual disks (https://github.com/%%REPO%%)' -Force | Out-Null
  exit 0
} catch { Write-Host $_ -ForegroundColor Red; Start-Sleep -Seconds 15; exit 1 }
"""

UNINSTALL_TASK_PS1 = r"""$ErrorActionPreference = 'SilentlyContinue'
Unregister-ScheduledTask -TaskName '%%TASK%%' -Confirm:$false
Remove-Item -LiteralPath (Join-Path $env:ProgramData 'wsldu') -Recurse -Force
exit 0
"""

ALERT_PS1 = r"""# wsldu-version: %%VERSION%%
# wsldu - notification when a Windows drive that holds WSL disks is almost full. https://github.com/%%REPO%%
# Started by the scheduled task wsldu-alert, as the normal user. It only reads sizes: it never compacts or deletes anything.
param([switch]$Test, [switch]$Print)    # -Test: notify even when there is enough space. -Print: show the text, no notification.
$ErrorActionPreference = 'Stop'
$M = @{
%%MESSAGES%%
}
function T([string]$s) { if ($M.ContainsKey($s) -and $M[$s]) { $M[$s] } else { $s } }
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$c = Get-Content -LiteralPath (Join-Path $dir 'alert.json') -Raw -Encoding UTF8 | ConvertFrom-Json
[long]$gain = 0; $drives = @()
foreach ($d in $c.disks) {
  if (-not (Test-Path -LiteralPath $d.path)) { continue }
  $drives += [IO.Path]::GetPathRoot($d.path)
  if ($null -ne $d.used) { $gain += [Math]::Max([long]0, [long]((Get-Item -LiteralPath $d.path).Length - $d.used)) }
}
$low = $null
foreach ($r in ($drives | Select-Object -Unique)) {
  $i = New-Object IO.DriveInfo $r
  if (($Test -or $i.AvailableFreeSpace -lt $c.min_gb * 1GB) -and (-not $low -or $i.AvailableFreeSpace -lt $low.AvailableFreeSpace)) { $low = $i }
}
$seen = Join-Path $dir 'alert-last.txt'
$today = (Get-Date).ToString('yyyy-MM-dd')
if (-not $low) { Remove-Item -LiteralPath $seen -ErrorAction SilentlyContinue; exit 0 }
if (-not $Test -and -not $Print -and (Test-Path -LiteralPath $seen) -and (Get-Content -LiteralPath $seen) -eq $today) { exit 0 }   # once a day
$msg = (T '{0} has only {1:N1} GB left.') -f $low.Name.TrimEnd('\'), ($low.AvailableFreeSpace / 1GB)
if ($gain -ge 1GB) { $msg += ' ' + ((T 'wsldu --compact could give back about {0:N0} GB.') -f ($gain / 1GB)) }
if ($Print) { [Console]::OutputEncoding = [Text.Encoding]::UTF8; Write-Output $msg; exit 0 }
if (-not $Test) { Set-Content -LiteralPath $seen -Value $today }
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Warning; $n.Visible = $true
$n.ShowBalloonTip(10000, 'wsldu', $msg, 'Warning'); Start-Sleep -Seconds 10; $n.Dispose()
"""

# conhost --headless: no window flashes every two hours. No administrator right: the task belongs to the user.
ALERT_TASK_PS1 = r"""$ErrorActionPreference = 'Stop'
$arg = '--headless powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + %%SCRIPT%% + '"'
$action = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument $arg
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours %%HOURS%%)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$task = New-ScheduledTask -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'wsldu: low disk space alert'
"""

REPO = os.environ.get("WSLDU_REPO", "koffijoel/wsldu")


def _ps_messages(template):
    """PowerShell hashtable lines with the translations of every T() message used by the script."""
    keys = dict.fromkeys(re.findall(r"\(T '((?:[^']|'')*)'\)", template))
    lines = []
    for k in keys:
        en = k.replace("''", "'")
        tr = _(en)
        if tr != en:
            lines.append("  '" + k + "' = '" + tr.replace("'", "''") + "'")
    return "\n".join(lines)


def _fill(template):
    return (template.replace("%%MESSAGES%%", _ps_messages(template)).replace("%%DISCOVER%%", DISCOVER_PS).replace("%%VERSION%%", __version__)
            .replace("%%TASK%%", TASK_NAME).replace("%%REPO%%", REPO))


def _work_dir(info):
    """%LOCALAPPDATA%\\wsldu as (linux path, windows path)."""
    lad = info.get("localappdata")
    lin = info.get("localappdata_lin")
    if not lad or not lin:
        raise OSError(_("Windows user folder not found."))
    d = os.path.join(lin, "wsldu")
    os.makedirs(d, exist_ok=True)
    return d, lad.rstrip("\\") + "\\wsldu"


def write_script(info, name, template):
    lin_dir, win_dir = _work_dir(info)
    with open(os.path.join(lin_dir, name), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(_fill(template))
    return os.path.join(lin_dir, name), win_dir + "\\" + name


def _ps_quote(s):
    return "'" + s.replace("'", "''") + "'"


def _start_elevated(win_script, args, hidden=False, wait=False):
    """Start a Windows PowerShell script elevated (UAC prompt). Returns the exit code of the launcher."""
    arglist = f'-NoProfile -ExecutionPolicy Bypass -File "{win_script}" ' + args
    ps = ("$ErrorActionPreference = 'Stop'; "
          f"$p = Start-Process powershell.exe -Verb RunAs -PassThru {'-Wait ' if wait else ''}"
          f"{'-WindowStyle Hidden ' if hidden else ''}-ArgumentList {_ps_quote(arglist)}; "
          + ("exit $p.ExitCode" if wait else "exit 0"))
    rc, _out = powershell(ps, timeout=3600 if wait else 120)
    return rc


def compact_method(info):
    return "Optimize-VHD" if info.get("hyperv") else "diskpart"


def select_disks(info, names=None):
    """Disks whose name or Windows path is in names (every disk when names is empty)."""
    return [d for d in info.get("disks", []) if not names or d["win"] in names or d["name"] in names]


def _task_usable(info, paths, silent):
    """The scheduled task takes every disk: it is never used for a selection."""
    return bool(silent and info.get("task") and not paths and not info.get("task_outdated"))


def compact_plan(info, paths=None, silent=False):
    """What compact() would do with the same arguments. Reads `info` only: nothing is run, written or stopped."""
    return dict(disks=select_disks(info, paths), method=compact_method(info), docker=bool(info.get("docker_running")),
                prompt="none" if _task_usable(info, paths, silent) else "uac" if silent else "uac+confirm")


def compact(info, paths=None, silent=False):
    """Launch the compaction on the Windows side. Returns (ok, message).

    - task installed and silent: run the scheduled task (no prompt at all);
    - silent: one UAC prompt, hidden window, no question;
    - otherwise: UAC prompt then a PowerShell window that asks for confirmation.
    WSL is shut down by the script, so this process will be killed shortly after.
    """
    disks = select_disks(info, paths)
    if not disks:
        return False, _("No virtual disk found.")
    fstrim()
    running = running_distros() if any(d.get("kind") == "distro" and not d.get("current") for d in disks) else set()
    for d in disks:                                           # a stopped distro is not started just for that
        if d.get("kind") == "distro" and not d.get("current") and d["name"] in running:
            _wsl("-d", d["name"], "-u", "root", "-e", "fstrim", "-v", "/", timeout=600)
    log = _work_dir(info)[1] + "\\last-compact.json"
    if _task_usable(info, paths, silent):
        rc, out = _capture(shlex.join([win_exe("schtasks.exe") or "schtasks.exe", "/run", "/tn", TASK_NAME]), 60)
        if rc == 0:
            return True, _("Silent compaction started (scheduled task). WSL will stop in a few seconds; "
                           "a Windows notification will show the result.")
    _lin, win = write_script(info, "compact.ps1", COMPACT_PS1)
    args = f'-Lang {i18n.LANG} -Log "{log}"'
    if paths:
        args += ' -Paths "' + "|".join(d["win"] for d in disks) + '"'
    if silent:
        args += " -Yes"
    rc = _start_elevated(win, args, hidden=silent)
    if rc:
        # Same disks as requested (without -Paths the script takes every disk), but never -Yes:
        # a command pasted by hand must ask for confirmation.
        cmd = f"powershell -ExecutionPolicy Bypass -File {_ps_quote(win)} -Lang {i18n.LANG} -Log {_ps_quote(log)}"
        if paths:
            cmd += " -Paths " + _ps_quote("|".join(d["win"] for d in disks))
        return False, _("Launch refused (UAC). Run it by hand in an Administrator PowerShell:") + "\n  " + cmd
    if silent:
        return True, _("Silent compaction started: accept the UAC prompt. WSL will stop in a few seconds; "
                       "a Windows notification will show the result.")
    return True, _("Administrator PowerShell opened on Windows: accept the UAC prompt, then confirm there. "
                   "WSL will be stopped.")


def install_task(info):
    """Register the elevated scheduled task (one UAC prompt). Returns (ok, message)."""
    _lin, src = write_script(info, "compact.ps1", COMPACT_PS1)
    _lin2, inst = write_script(info, "install-task.ps1", INSTALL_TASK_PS1)
    user = info.get("user") or ""
    rc = _start_elevated(inst, f'-Src "{src}" -User "{user}" -Lang {i18n.LANG}', wait=True)
    if rc:
        return False, _("Task installation failed or was refused (UAC).")
    return True, _("Scheduled task '{name}' installed: `wsldu --compact --yes` no longer asks anything.",
                   name=TASK_NAME)


def uninstall_task(info):
    _lin, script = write_script(info, "uninstall-task.ps1", UNINSTALL_TASK_PS1)
    rc = _start_elevated(script, "", hidden=True, wait=True)
    return (rc == 0), (_("Scheduled task removed.") if rc == 0 else _("Removal failed or was refused (UAC)."))

# ---------------------------------------------------------------- low disk space alert (Windows scheduled task, off by default)


def _alert_file(info):
    return os.path.join(_work_dir(info)[0], "alert.json")


def _write_alert(info, min_gb):
    """Threshold and last known space used in each distro: Windows can then estimate the gain while WSL is stopped."""
    old = {}
    try:
        with open(_alert_file(info), encoding="utf-8") as f:
            old = {d["path"]: d.get("used") for d in json.load(f)["disks"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    disks = [dict(path=d["win"], used=d["used"] if d.get("used") is not None else old.get(d["win"])) for d in info["disks"]]
    with open(_alert_file(info), "w", encoding="utf-8") as f:
        json.dump(dict(min_gb=min_gb, disks=disks), f)


def refresh_alert(info):
    """Keep the estimates of an installed alert up to date. Returns its threshold in GB (0: unreadable)."""
    try:
        with open(_alert_file(info), encoding="utf-8") as f:
            min_gb = int(json.load(f)["min_gb"])
        _write_alert(info, min_gb)
        return min_gb
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def set_alert(info, min_gb):
    """Install the alert (min_gb > 0) or remove every trace of it (0). Returns (ok, message)."""
    if not 0 <= min_gb <= 10000:
        return False, _("The threshold is a number of GB, or off.")
    if not min_gb:
        rc, out = powershell(f"Unregister-ScheduledTask -TaskName '{ALERT_TASK}' -Confirm:$false -ErrorAction SilentlyContinue; "
                             f"if (Get-ScheduledTask -TaskName '{ALERT_TASK}' -ErrorAction SilentlyContinue) {{ exit 1 }}; exit 0")
        if rc:
            return False, out or _("The alert could not be removed.")
        for name in ("alert.json", "alert.ps1", "alert-last.txt"):
            try:
                os.unlink(os.path.join(_work_dir(info)[0], name))
            except FileNotFoundError:
                pass
        return True, _("Low disk space alert removed.")
    _write_alert(info, min_gb)
    _lin, script = write_script(info, "alert.ps1", ALERT_PS1)
    rc, out = powershell(ALERT_TASK_PS1.replace("%%SCRIPT%%", _ps_quote(script)).replace("%%HOURS%%", str(ALERT_HOURS))
                         + f"Register-ScheduledTask -TaskName '{ALERT_TASK}' -InputObject $task -Force | Out-Null\nexit 0\n")
    if rc:
        return False, _("The alert could not be installed.") + (" " + out if out else "")
    return True, _("Alert installed: a Windows notification, once a day at most, when less than {n} GB are free.", n=min_gb)


def test_alert(info):
    """Show the notification now, on an installed alert."""
    script = _work_dir(info)[1] + "\\alert.ps1"
    rc, out = powershell(f"& {_ps_quote(script)} -Test")
    return rc == 0, out or _("Notification sent.")

# ---------------------------------------------------------------- report


def scan_summary(path, top=50):
    """Folder sizes, biggest files and regenerable folders, for --report --scan (agents use this)."""
    sc = Scanner(path)
    sc.run()
    return summary_of(sc, top)


def summary_of(sc, top=50):
    now = time.time()

    def dirs(node, depth):
        out = []
        for c in node.children:
            if c.is_dir and c.size >= MIN_FILE * 10:
                out.append(dict(path=c.path(), size=c.size, files=c.count))
                if depth > 1:
                    out += dirs(c, depth - 1)
        return out
    from . import rules
    shield = rules.Never()
    biggest = sorted(dirs(sc.root, 3), key=lambda d: -d["size"])[:top]
    return dict(root=sc.root_path, size=sc.root.size, files=sc.files, unreadable=sc.errors,
                seconds=round(sc.elapsed, 1), folders=biggest,
                big_files=[dict(path=p, size=s) for s, p in sc.top_files[:top]],
                regenerable=[dict(path=n.path(), size=n.size, name=n.name,
                                  days_since_modified=int((now - n.mtime) / 86400) if n.mtime else None)
                             for n in [n for n in sc.regen if not shield.problem(n.path())][:top * 2]],
                never_suggest=sorted(shield.paths), never_suggest_error=shield.error)


def report_data(scan=None):
    d = Docker()
    if d.available:
        d.load()
    items = cleanup_items(d)
    for it in items:
        if it.get("measure"):
            it["size"] = du(it["paths"])
    return dict(version=__version__, distro=DISTRO, docker=dict(available=d.available, error=d.error,
                summary=d.summary, items=d.items), cleanup=items,
                windows=windows_info() if is_wsl() else None, used=shutil.disk_usage("/").used,
                scan=scan_summary(scan) if scan else None)


def print_report(data):
    print("=== Docker ===")
    dk = data["docker"]
    if not dk["available"]:
        print("  " + _("docker not found."))
    elif dk["error"]:
        print("  " + dk["error"])
    for s in dk["summary"]:
        print("  " + _("{type:<15} {total:>4} ({active} active)  {size:>10}  reclaimable {rec}",
                       type=s["type"], total=s["total"], active=s["active"], size=human(s["size"]),
                       rec=human(s["reclaimable"])))
    per = {}
    for it in dk["items"]:
        per.setdefault(fmt_project(it.get("project")) or _("(no project)"), []).append(it)
    if per:
        print("\n=== " + _("Docker by project") + " ===")
        for key, its in sorted(per.items(), key=lambda kv: -sum(i["size"] for i in kv[1])):
            kinds = ", ".join(f"{sum(i['kind'] == k for i in its)} {_(DOCKER_KINDS[k])}"
                              for k in ("container", "image", "volume") if any(i["kind"] == k for i in its))
            print(f"  {human(sum(i['size'] for i in its)):>10}  {key:<45} {kinds}")
    sc = data.get("scan")
    if sc:
        print("\n=== " + _("Biggest folders in {root}", root=sc["root"]) + " ===")
        for f in sc["folders"][:20]:
            print(f"  {human(f['size']):>10}  {f['path']}")
        print("\n=== " + _("Regenerable folders") + " ===")
        for f in sc["regenerable"][:20]:
            print(f"  {human(f['size']):>10}  {f['path']}")
    print("\n=== " + _("Cleanup") + " ===")
    for it in sorted(data["cleanup"], key=lambda x: x.get("size") or 0, reverse=True):
        size = human(it["size"]) if it.get("size") is not None else "—"
        print(f"  {size:>10}  {_(it['label'])}")
    print("\n=== " + _("Virtual disks (VHDX)") + " ===")
    w = data.get("windows") or {}
    if w.get("error"):
        print("  " + w["error"])
    for v in w.get("disks", []):
        print(f"  {human(v['size']):>10}  {v['name']:<30} {v['win']}")
        if v.get("reclaimable") is not None:
            print("  " + _("{pad}used inside Linux: {used} -> ~{rec} can be reclaimed by compaction",
                           pad=" " * 12, used=human(v["used"]), rec=human(v["reclaimable"])))
    drives = {v["drive"]: v for v in w.get("disks", []) if v.get("drive_free") is not None}
    for drive, v in sorted(drives.items()):
        print("  " + _("{drive}\\ free: {free} / {total}", drive=drive, free=human(v["drive_free"]),
                       total=human(v["drive_total"])))
    last = w.get("last")
    if last:
        print("  " + _("Last compaction: {date} ({rec} reclaimed)", date=last.get("date", "?")[:16].replace("T", " "),
                       rec=human(last.get("reclaimed"))))
