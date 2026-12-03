"""Local web UI: a small HTTP server (standard library only) serving one page and a JSON API.

Security: binds to 127.0.0.1 by default, every request needs a random per-run token,
and the Host header is checked (protects against DNS-rebinding from other web pages).
"""
import json
import os
import pkgutil
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__, assistant, cache, core, history, i18n, rules, settings, trash, update
from . import plan as plan_mod
from .i18n import _

MAX_CHILDREN = 1000
MAX_NESTED = 24                # second level of the map
MAX_OUTPUT = 20000
RESUME = "WSLDU_WEB_TOKEN"     # token handed over to the new version after an update (not in argv: ps shows it)


def node_json(n):
    return dict(name=n.name, path=n.path(), size=n.size, count=n.count, dir=n.is_dir,
                regen=n.regen, error=n.error, mtime=int(n.mtime or 0))


class State:
    def __init__(self, root, plan_path=None):
        self.plan_path = plan_path
        self.plan = None
        self.plan_items = None
        self.scan_lock = threading.Lock()
        self._scanner = cache.start(root)
        trash.purge_expired_async()
        self.docker = core.Docker()
        if os.environ.get("WSLDU_DEMO_WINDOWS"):
            self.docker.available = False
        self.docker.refresh_async()
        self.base = (None, None)              # (scanner, snapshot before it), for the growth shown in the explorer
        self.cleanup = None
        self.measuring = False
        self.win = None
        self.win_lock = threading.Lock()
        self.token = os.environ.pop(RESUME, "") or secrets.token_urlsafe(18)
        self.busy = threading.Lock()          # one destructive action at a time
        self.assistant = assistant.Assistant(self)

    @property
    def scanner(self):
        """The scan to show: an earlier result until the new one is finished."""
        with self.scan_lock:
            self._scanner = cache.current(self._scanner)
            return self._scanner

    # ---- data
    def summary(self):
        sc = self.scanner
        d = self.docker
        return dict(version=__version__, lang=i18n.LANG, root=sc.root_path,
                    is_root=core.IS_ROOT and not os.environ.get("WSLDU_DEMO_WINDOWS"), user=core.USER,
                    distro=core.DISTRO, wsl=core.is_wsl(), used=shutil.disk_usage("/").used,
                    update=update.notice(), one_click=update.one_click(), plan=bool(self.plan_path),
                    scan=sc.status(), docker=dict(available=d.available, loading=d.loading, error=d.error,
                                                  summary=d.summary))

    def tree(self, path):
        sc = self.scanner
        if not sc.done:
            return dict(pending=True)
        node = sc.find(path or sc.root_path)
        if not node.is_dir:
            node = node.parent
        crumbs, n = [], node
        while n is not None:
            crumbs.append(dict(name=n.name, path=n.path()))
            n = n.parent
        if self.base[0] is not sc:
            self.base = (sc, history.last_snapshot(sc))
        snap = self.base[1]

        def entry(c, nested=False):
            d = node_json(c)
            if snap and c.is_dir:
                d["grew"] = history.delta(sc, snap, d["path"], c.size)
            if nested and c.is_dir:
                d["kids"] = [entry(k) for k in c.children[:MAX_NESTED]]
            return d
        return dict(path=node.path(), size=node.size, count=node.count, crumbs=list(reversed(crumbs)),
                    since=snap["time"] if snap else None,
                    children=[entry(c, nested=i < MAX_NESTED) for i, c in enumerate(node.children[:MAX_CHILDREN])],
                    hidden=max(0, len(node.children) - MAX_CHILDREN),
                    small=dict(size=node.small, count=node.nsmall))

    def bigfiles(self):
        sc = self.scanner
        if not sc.done:
            return dict(pending=True)
        return dict(items=[dict(size=s, path=p) for s, p in sc.top_files])

    def regen(self):
        sc = self.scanner
        if not sc.done:
            return dict(pending=True)
        shield = rules.Never()
        return dict(items=[node_json(n) for n in sc.regen if not shield.problem(n.path())], error=shield.error)

    def settings_data(self):
        env = os.environ
        return dict(history=history.enabled(), update_check=update.enabled(), trash_days=trash.days(),
                    trash_choices=trash.CHOICES, file=settings.path(),
                    forced=dict(history=bool(env.get("WSLDU_NO_HISTORY")), update_check=bool(env.get("WSLDU_NO_UPDATE_CHECK") or env.get("CI")),
                                trash_days=bool(env.get("WSLDU_TRASH_DAYS"))))

    def rules_data(self):
        try:
            return dict(rules=rules.rules(), never=rules.never(), file=settings.path(), error="")
        except ValueError as ex:
            return dict(rules=[], never=[], file=settings.path(), error=str(ex))

    def rules_matches(self):
        if not self.scanner.done:
            return dict(pending=True)
        found = rules.find(self.scanner)
        return dict(found=[dict(rule=r, n=len(its), size=sum(i["size"] for i in its), items=its[:20]) for r, its in found])

    def update_offer(self):
        """Asked once by the page when it opens: waits for the check, 3 s at most."""
        return dict(update=update.check_now(), one_click=update.one_click())

    def growth(self, when=None):
        if not self.scanner.done:
            return dict(pending=True)
        return history.changes(self.scanner, when=int(when) if (when or "").isdigit() else None)

    def trash_data(self):
        its = trash.items()
        return dict(items=its, total=sum(i["size"] for i in its), days=trash.days(), choices=trash.CHOICES,
                    forced=bool(os.environ.get("WSLDU_TRASH_DAYS")))

    def docker_data(self):
        d = self.docker
        return dict(available=d.available, loading=d.loading, error=d.error, summary=d.summary,
                    items=[dict(it, project_label=core.fmt_project(it.get("project")),
                                cmd=d.delete_cmd(it["kind"], it["id"])) for it in d.items])

    def cleanup_data(self):
        d = self.docker
        if self.cleanup is None and (d.loaded or not d.available or d.error or not d.loading):
            self.cleanup = core.cleanup_items(d)
            self.measuring = True
            core.measure_cleanup(self.cleanup, lambda: setattr(self, "measuring", False))
        if self.cleanup is None:
            return dict(pending=True)
        items = [dict(id=it["id"], label=_(it["label"]), warn=_(it["warn"]) if it.get("warn") else "",
                      cmd=it.get("cmd"), root=it.get("root"), size=it.get("size"), info_only=it.get("info_only"),
                      paths=it.get("paths"), measure=it.get("measure")) for it in self.cleanup]
        return dict(items=items, measuring=self.measuring)

    def plan_data(self):
        if not self.plan_path:
            return dict(items=[], loaded=False)
        if self.plan_items is None:
            self.plan = plan_mod.load(self.plan_path)
            self.plan_items, self.plan_cleanup = plan_mod.resolve(self.plan, self.docker, self.cleanup)
        return dict(loaded=True, path=self.plan_path, summary=self.plan.get("summary", ""),
                    author=self.plan.get("author", ""), items=self.plan_items)

    def windows(self, refresh=False):
        demo = os.environ.get("WSLDU_DEMO_WINDOWS")       # screenshots for the docs, without real paths
        if demo:
            with open(demo, encoding="utf-8") as f:
                return json.load(f)
        with self.win_lock:
            if self.win is None or refresh:
                self.win = core.windows_info()
                cur = next((d for d in self.win.get("disks") or [] if d.get("current")), None)
                if cur and cur.get("used") is not None:
                    history.record_disk(cur["used"], cur["size"])
            return self.win

    def disk_history(self):
        demo = os.environ.get("WSLDU_DEMO_WINDOWS")
        if demo:
            return dict(points=self.windows().get("history") or [])
        return dict(points=history.disk_points(days=30))

    # ---- actions
    def act(self, name, body):
        if name == "rescan":
            sc = self.scanner
            self._scanner = cache.start(body.get("path") or sc.root_path, previous=sc)
            return dict(ok=True)
        if name == "lang":
            i18n.set_lang(body.get("lang"))
            self.cleanup = None
            return dict(ok=True, lang=i18n.LANG)
        if name == "docker/refresh":
            self.docker.refresh_async()
            self.cleanup = None
            return dict(ok=True)
        if name == "update/check":                     # only when asked: contacts GitHub
            ok, msg = update.self_update(check_only=True)
            return dict(ok=ok, message=msg)
        if name == "cleanup/refresh":
            self.cleanup = None
            return dict(ok=True)
        if name == "windows/estimate":                 # starts the distro: only when the user asked for it
            if os.environ.get("WSLDU_DEMO_WINDOWS"):
                return dict(ok=False, message="demo")
            ok, msg = core.estimate(self.windows(), str(body.get("name")))
            return dict(ok=ok, message=msg)
        if name.startswith("assistant/") and name not in ("assistant/apply", "assistant/undo"):
            try:
                return self.assistant.act(name.split("/", 1)[1], body)
            except assistant.Failure as ex:
                return dict(ok=False, message=str(ex))
        if name == "windows/refresh":
            return dict(ok=True, windows=self.windows(refresh=True))
        if not self.busy.acquire(blocking=False):
            return dict(ok=False, message=_("Another action is still running."))
        res = None
        try:
            res = self._act_locked(name, body)
            return res
        finally:
            if not (res and res.get("restart")):       # restarting: nothing may start anymore
                self.busy.release()

    def _act_locked(self, name, body):
        if name == "delete":
            path = os.path.abspath(str(body.get("path") or ""))
            if not self.scanner.contains(path):
                return dict(ok=False, message=_("Refused: {path} is outside the scanned folder.", path=path))
            size, problem = cache.check(self.scanner, path)
            if problem:
                return dict(ok=False, message=problem)
            ok, msg, trashed = trash.remove(path, size, permanent=bool(body.get("permanent")))
            if ok:
                self.scanner.forget(path)
            return dict(ok=ok, message=msg, trashed=trashed)
        if name == "assistant/apply":                  # a click on a card: the model cannot come here
            return self.assistant.apply(body)
        if name == "assistant/undo":
            return self.assistant.undo(body)
        if name == "trash/restore":
            ok, msg = trash.restore(str(body.get("id")))
            return dict(ok=ok, message=msg)
        if name == "trash/purge":                      # one id, or everything when "all" is true
            if not body.get("id") and body.get("all") is not True:
                return dict(ok=False, message=_("Invalid selection."))
            ok, freed, msg = trash.purge(str(body["id"]) if body.get("id") else None)
            return dict(ok=ok, freed=freed, message=msg)
        if name == "settings/save":
            key, value = body.get("key"), body.get("value")
            if not (key in ("history", "update_check") and isinstance(value, bool) or key == "theme" and value in ("light", "dark", "system")):
                return dict(ok=False, message=_("Invalid selection."))
            settings.save(**{key: value})
            return dict(ok=True)
        if name in ("alert", "alert/test"):            # a scheduled task on the Windows side: only on request
            if os.environ.get("WSLDU_DEMO_WINDOWS"):
                return dict(ok=False, message="demo")
            info = self.windows()
            if info.get("error"):
                return dict(ok=False, message=info["error"])
            ok, msg = core.test_alert(info) if name == "alert/test" else core.set_alert(info, int(body.get("gb")))
            self.win = None
            return dict(ok=ok, message=msg)
        if name == "rules/save":
            rules.set_rules(body.get("rules"))
            return dict(ok=True)
        if name == "rules/never":
            rules.set_never(body.get("never"))
            self.cleanup = None
            return dict(ok=True)
        if name == "rules/plan":                       # only writes the plan: it is reviewed like one of an AI agent
            if not self.scanner.done:
                return dict(ok=False, message=_("Wait for the end of the scan."))
            path = rules.write_plan(rules.find(self.scanner))
            if not path:
                return dict(ok=False, message=_("No rule matches anything."))
            self.plan_path, self.plan_items = path, None
            return dict(ok=True, path=path)
        if name == "trash/days":
            trash.set_days(body.get("days"))
            return dict(ok=True, days=trash.days())
        if name == "batch":
            return self._batch(body.get("items") or [], permanent=bool(body.get("permanent")))
        if name == "docker/delete":
            try:
                cmd = core.Docker.delete_cmd(body.get("kind"), body.get("id"))
            except ValueError as ex:
                return dict(ok=False, message=str(ex))
            rc, out = core.run(cmd, timeout=900)
            self.docker.refresh_async()
            self.cleanup = None
            return dict(ok=rc == 0, cmd=cmd, output=out[-MAX_OUTPUT:], rc=rc)
        if name == "cleanup/run":
            it = next((i for i in self.cleanup or [] if i["id"] == body.get("id")), None)
            if not it or not it.get("cmd"):
                return dict(ok=False, message=_("Unknown cleanup."))
            rc, out = core.run_cleanup(it)
            if it["cmd"].startswith("docker"):
                self.docker.refresh_async()
            return dict(ok=rc == 0, cmd=it["cmd"], output=out[-MAX_OUTPUT:], rc=rc, size=it.get("size"))
        if name == "plan/apply":
            self.plan_data()
            it = next((i for i in self.plan_items or [] if i["n"] == body.get("n")), None)
            if it is None or it.get("done"):
                return dict(ok=False, message=_("Unknown or already applied item."))
            ok, msg = plan_mod.execute(it, self.plan_cleanup)
            it["done"] = ok
            it["result"] = (msg or "")[-2000:]
            if ok and it["type"] == "path":
                self.scanner.forget(it["path"])
            if it["type"] != "path":
                self.docker.refresh_async()
                self.cleanup = None
            return dict(ok=ok, message=msg[-MAX_OUTPUT:] if msg else "", cmd=it.get("cmd"))
        if name == "update":
            if not update.one_click():
                return dict(ok=False, message=_("This installation cannot be updated from here: run `wsldu --update`."))
            ok, msg = update.self_update()
            # "Up to date" also means ok: restart only when the file was really replaced.
            return dict(ok=ok, message=msg, restart=ok and update.replaced)
        if name == "fstrim":
            rc, out = core.fstrim()
            return dict(ok=rc == 0, cmd="fstrim -av", output=out[-MAX_OUTPUT:], rc=rc)
        if name in ("compact", "task/install", "task/uninstall"):
            info = self.windows()
            if info.get("error"):
                return dict(ok=False, message=info["error"])
            if name == "compact":
                ok, msg = core.compact(info, paths=body.get("paths") or None, silent=bool(body.get("silent")))
            elif name == "task/install":
                ok, msg = core.install_task(info)
            else:
                ok, msg = core.uninstall_task(info)
            self.win = None
            return dict(ok=ok, message=msg)
        return None


    MAX_BATCH = 5000

    def _batch(self, items, permanent=False):
        """Delete many paths / Docker objects. Each item is checked exactly like a single deletion."""
        if not isinstance(items, list) or len(items) > self.MAX_BATCH:
            return dict(ok=False, message=_("Invalid selection."))
        results, freed, kept, docker_touched = [], 0, 0, False
        for raw in items:
            raw = raw if isinstance(raw, dict) else {}
            trashed = False
            if raw.get("type") == "path":
                path = os.path.abspath(str(raw.get("path") or ""))
                key, label = "p:" + str(raw.get("path")), path
                size, problem = cache.check(self.scanner, path)
                size = size or 0
                if not self.scanner.contains(path):
                    ok, msg = False, _("Refused: {path} is outside the scanned folder.", path=path)
                elif not os.path.lexists(path):          # already gone (e.g. its parent was in the batch)
                    ok, msg, size = True, _("Already gone: {path}", path=path), 0
                elif problem:
                    ok, msg = False, problem
                else:
                    ok, msg, trashed = trash.remove(path, size or None, permanent=permanent)
                if ok:
                    self.scanner.forget(path)
            elif raw.get("type") == "docker":
                kind, ident = raw.get("kind"), raw.get("id") or ""
                key, label = f"d:{kind}:{ident}", f"{kind} {ident}"
                match = next((d for d in self.docker.items if d["kind"] == kind and d["id"] == ident), None)
                size = match["size"] if match else 0
                try:
                    rc, msg = core.run(core.Docker.delete_cmd(kind, ident), timeout=900)
                    ok = rc == 0
                except ValueError as ex:
                    ok, msg = False, str(ex)
                docker_touched = True
            else:
                key, label, ok, msg, size = "?", "?", False, _("unknown item type"), 0
            if ok and trashed:
                kept += size
            elif ok:
                freed += size
            results.append(dict(key=key, label=label, ok=ok, message=(msg or "")[-2000:]))
        if docker_touched:
            self.docker.refresh_async()
            self.cleanup = None
        return dict(ok=all(r["ok"] for r in results), results=results, freed=freed, trashed=kept)


class Handler(BaseHTTPRequestHandler):
    state = None          # set by serve()
    allowed_hosts = ()
    server_version = "wsldu/" + __version__

    def log_message(self, fmt, *args):   # keep the terminal quiet
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def guard(self, token):
        if self.headers.get("Host", "") not in self.allowed_hosts:
            self.send(403, {"error": "bad host"})
            return False
        if not secrets.compare_digest(token or "", self.state.token):
            self.send(403, {"error": "bad token"})
            return False
        return True

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/favicon.ico":
            return self.send(204, b"", "image/x-icon")
        if url.path == "/":
            if not self.guard(q.get("t")):
                return
            page = pkgutil.get_data("wsldu", "static/index.html").decode("utf-8")   # works inside wsldu.pyz
            boot = dict(token=self.state.token, lang=i18n.LANG, i18n=i18n.table(), version=__version__,
                        langs=i18n.details(), rtl=i18n.LANG.split("-")[0] in i18n.RTL, repo="https://github.com/" + core.REPO,
                        theme=settings.get("theme", "system", broken="system"),
                        trash=trash.days(), models={k: m[0] for p in assistant.PRICED.values() for k, m in p.items()},
                        python=platform.python_version(), install=update.install_kind()[0],
                        plan=bool(self.state.plan_path))
            if boot["theme"] in ("light", "dark"):                # in the page itself: no flash of the other theme
                page = page.replace("<html ", f'<html data-theme="{boot["theme"]}" ', 1)
            page = page.replace("/*__BOOT__*/", "window.BOOT = " + json.dumps(boot, ensure_ascii=False) + ";")
            return self.send(200, page.encode(), "text/html; charset=utf-8")
        if not url.path.startswith("/api/") or not self.guard(self.headers.get("X-Wsldu-Token")):
            if not url.path.startswith("/api/"):
                self.send(404, {"error": "not found"})
            return
        st = self.state
        routes = {
            "/api/state": st.summary,
            "/api/tree": lambda: st.tree(q.get("path")),
            "/api/bigfiles": st.bigfiles,
            "/api/regen": st.regen,
            "/api/trash": st.trash_data,
            "/api/update/offer": st.update_offer,
            "/api/settings": st.settings_data,
            "/api/rules": st.rules_data,
            "/api/assistant": st.assistant.data,
            "/api/assistant/options": st.assistant.options,
            "/api/rules/matches": st.rules_matches,
            "/api/diskhistory": st.disk_history,
            "/api/growth": lambda: st.growth(q.get("when")),
            "/api/docker": st.docker_data,
            "/api/cleanup": st.cleanup_data,
            "/api/plan": st.plan_data,
            "/api/windows": lambda: st.windows(refresh=q.get("refresh") == "1"),
        }
        fn = routes.get(url.path)
        if fn is None:
            return self.send(404, {"error": "not found"})
        try:
            self.send(200, fn())
        except Exception as ex:  # noqa: BLE001 - report errors to the page instead of dropping the connection
            self.send(500, {"error": str(ex)})

    def do_POST(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/") or not self.guard(self.headers.get("X-Wsldu-Token")):
            if not url.path.startswith("/api/"):
                self.send(404, {"error": "not found"})
            return
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send(415, {"error": "json expected"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n < 1_000_000 else {}
        except ValueError:
            return self.send(400, {"error": "bad json"})
        name = url.path[len("/api/"):]
        if name == "quit":
            self.send(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        try:
            res = self.state.act(name, body)
        except Exception as ex:  # noqa: BLE001
            res = dict(ok=False, message=str(ex))
        if res is None:
            return self.send(404, {"error": "not found"})
        try:
            self.send(200, res)
        finally:
            if res.get("restart"):                     # even if the page is gone: the old code cannot go on
                self.server.restart = True
                threading.Thread(target=self.server.shutdown, daemon=True).start()


def _free_port(host, port):
    for p in [port] + list(range(port + 1, port + 30)) if port else [0]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, p))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError(_("No free port found."))


def open_browser(url):
    if core.has("wslview"):
        return subprocess.Popen(["wslview", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if core.is_wsl():
        # Not explorer.exe: given a URL with a query string (?t=token), it opens a File Explorer window instead.
        exe = core.win_exe("rundll32.exe")
        if exe:
            return subprocess.Popen([exe, "url.dll,FileProtocolHandler", url],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd="/")
        return None                           # the URL is printed in the terminal
    return webbrowser.open(url)


def restart_cmd(root, host, port, plan):
    """Same server, new version. Built from scratch: the web UI may have been opened from the terminal UI."""
    cmd = [sys.executable, update.install_kind()[1], root, "--web", "--no-browser", "--host", host, "--port", str(port),
           "--lang", i18n.LANG]
    return cmd + (["--plan", plan] if plan else [])


def serve(root, host="127.0.0.1", port=8765, browser=True, plan=None):
    if RESUME not in os.environ:               # after an update the page expects the very same port
        port = _free_port(host, port)
    state = State(root, plan)
    names = {host, "127.0.0.1", "localhost", "[::1]"}
    Handler.state = state
    Handler.allowed_hosts = tuple(f"{h}:{port}" for h in names)
    httpd = ThreadingHTTPServer((host, port), Handler)
    update.start_check()
    httpd.daemon_threads = True
    httpd.restart = False
    url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}/?t={state.token}"
    print(_("wsldu web UI: {url}", url=url))
    print(_("(Ctrl+C or the Quit button to stop. The link contains a private access token.)"), flush=True)
    if browser:
        threading.Timer(0.3, open_browser, args=(url,)).start()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        time.sleep(0.1)
    if httpd.restart:
        print(_("wsldu was updated: restarting the web UI."), flush=True)
        cmd = restart_cmd(root=state.scanner.root_path, host=host, port=port, plan=state.plan_path)
        os.execve(cmd[0], cmd, dict(os.environ, **{RESUME: state.token, update.SKIP: "1"}))
    print(_("wsldu web UI stopped."))
