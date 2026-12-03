"""Terminal UI (curses)."""
import curses
import math
import os
import threading
import time

from . import cache, core, history, rules, trash
from .core import human, fmt_project, Node
from .i18n import _

TABS = ["1 Explorer", "2 Big files", "3 Regenerable", "4 Docker", "5 Cleanup", "6 VHDX", "7 What grew", "8 Trash"]
HELP = {
    0: "↑↓ move  →/Enter open  ←/Backspace up  space mark  d delete  r rescan  w web UI  ? help  q quit",
    1: "↑↓ move  Enter go to folder  space mark  d delete  ? help  q quit",
    2: "↑↓ move  Enter go to folder  space mark  d delete folder  ? help  q quit",
    3: "↑↓ move  d delete item  p prune menu  r refresh  ? help  q quit",
    4: "↑↓ move  Enter run cleanup  r measure again  ? help  q quit",
    5: "c compact  s compact silently  e estimate a stopped distro  t fstrim  i/u install/remove silent task  r refresh  q quit",
    6: "↑↓ move  Enter go to folder  [ older scan  ] newer scan  r rescan  ? help  q quit",
    7: "↑↓ move  Enter restore  d delete for good  e empty the trash  ? help  q quit",
}


class App:
    def __init__(self, scr, root):
        self.scr = scr
        self.scanner = cache.start(root)
        self.base = None            # time of the snapshot to compare with (None: the last one)
        self.regen_cache = (None, 0, [])
        self.bin = None             # (time, trash items)
        self.grew = (None, None)    # (key, result) of the last comparison
        trash.purge_expired_async()
        self.docker = core.Docker()
        self.docker.refresh_async()
        self.tab = 0
        self.cur = None
        self.sel = {i: 0 for i in range(len(TABS))}
        self.off = {i: 0 for i in range(len(TABS))}
        from . import update
        latest = update.notice()
        self.msg = update.notice_text(latest) if latest else ""
        self.marked = {}            # path -> size: multi-selection (space), deleted together with d
        self.cleanup = None
        self.cleanup_measuring = False
        self.win = None
        self.win_loading = False
        self.page = 10

    # ---- plumbing
    def color(self, n):
        return curses.color_pair(n) if curses.has_colors() else 0

    def put(self, y, x, s, attr=0):
        h, w = self.scr.getmaxyx()
        if 0 <= y < h and 0 <= x < w:
            try:
                self.scr.addnstr(y, x, s, w - x - (1 if y == h - 1 else 0), attr)
            except curses.error:
                pass

    @staticmethod
    def bar(frac, width):
        frac = max(0.0, min(1.0, frac))
        full = int(round(frac * width))
        return "█" * full + "░" * (width - full)

    def ask(self, prompt):
        h, _w = self.scr.getmaxyx()
        self.scr.move(h - 1, 0)
        self.scr.clrtoeol()
        self.put(h - 1, 0, prompt + " " + _("(y/N)") + " ", self.color(3) | curses.A_BOLD)
        self.scr.nodelay(False)
        k = self.scr.getch()
        self.scr.nodelay(True)
        return k in (ord("y"), ord("Y"), ord("o"), ord("O"))

    def ask_delete(self, what):
        """None: cancelled, False: to the trash, True: for good."""
        if not trash.days():
            return True if self.ask(_("Delete {path} PERMANENTLY?", path=what)) else None
        h, _w = self.scr.getmaxyx()
        self.scr.move(h - 1, 0)
        self.scr.clrtoeol()
        self.put(h - 1, 0, _("{what}: t = move to the trash, p = delete PERMANENTLY, other key = cancel", what=what),
                 self.color(3) | curses.A_BOLD)
        self.scr.nodelay(False)
        k = self.scr.getch()
        self.scr.nodelay(True)
        return {ord("t"): False, ord("T"): False, ord("p"): True, ord("P"): True}.get(k)

    def suspend(self, fn):
        """Leave curses, run fn() in the plain terminal, wait for Enter, come back."""
        curses.def_prog_mode()
        curses.endwin()
        try:
            result = fn()
        finally:
            input("\n" + _("Press Enter to return to wsldu... "))
            curses.reset_prog_mode()
            self.scr.clear()
        return result

    def shell(self, cmd, root=False):
        def go():
            shown = cmd if not root or core.IS_ROOT else "sudo " + cmd
            print(f"\n\033[1m$ {shown}\033[0m\n", flush=True)
            rc, _out = core.run(cmd, root=root, interactive=True)
            print(f"\n[{_('exit code')} {rc}]")
            return rc
        return self.suspend(go)

    def delete(self, path):
        if core.is_protected(path):
            self.msg = _("Refused: {path} is a protected system path.", path=path)
            return False
        forever = self.ask_delete(path)
        if forever is None:
            return False
        size, problem = cache.check(self.scanner, path)
        if problem:
            self.msg = problem
            return False
        ok, msg, _t = trash.remove(path, size, permanent=forever)
        if not ok and not core.IS_ROOT and os.path.lexists(path) and not os.access(os.path.dirname(path), os.W_OK):
            ok, msg, _t = self.suspend(lambda: trash.remove(path, size, permanent=forever, interactive=True))   # interactive sudo
        if ok:
            self.scanner.forget(path)
        self.msg = msg
        return ok

    def toggle_mark(self, path, size):
        if path in self.marked:
            del self.marked[path]
        else:
            self.marked[path] = size
        self.list_nav(curses.KEY_DOWN, 10 ** 9, 1)       # move to the next row, like most file managers

    def mark_char(self, path):
        return "●" if path in self.marked else " "

    def delete_or_batch(self, path):
        """d: delete the marked items if any, else the current one."""
        if not self.marked:
            return self.delete(path)
        paths = sorted(self.marked)
        total = sum(self.marked.values())
        forever = self.ask_delete(_("{n} marked item(s), {size}", n=len(paths), size=human(total)))
        if forever is None:
            return False
        failed, freed, kept, why = [], 0, 0, ""
        for p in paths:
            if core.is_protected(p):
                failed.append(p)
                continue
            if not os.path.lexists(p):                  # its parent was in the batch
                self.scanner.forget(p)
                continue
            size, problem = cache.check(self.scanner, p)
            if problem:
                failed.append(p)
                why = why or problem
                continue
            ok, _msg, trashed = trash.remove(p, size, permanent=forever)
            if ok:
                freed += 0 if trashed else self.marked[p]
                kept += self.marked[p] if trashed else 0
                self.scanner.forget(p)
            else:
                failed.append(p)
        self.marked = {p: self.marked[p] for p in failed}
        self.msg = _("{n} in the trash · {size} freed when it is emptied", n=len(paths) - len(failed), size=human(kept)) \
            if kept else _("{n} deleted · {size} freed", n=len(paths) - len(failed), size=human(freed))
        if failed:
            self.msg += " · " + _("{n} failed (still marked)", n=len(failed)) + (" · " + why if why else "")
        return not failed

    def list_nav(self, k, n, page):
        s = self.sel[self.tab]
        s += {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
              ord("k"): -1, ord("j"): 1}.get(k, 0)
        if k == curses.KEY_HOME:
            s = 0
        elif k == curses.KEY_END:
            s = n - 1
        self.sel[self.tab] = max(0, min(s, n - 1)) if n else 0

    def draw_list(self, top, rows, render, bottom=2):
        h, _w = self.scr.getmaxyx()
        height = max(1, h - top - bottom)
        s = self.sel[self.tab]
        off = self.off[self.tab]
        if s < off:
            off = s
        elif s >= off + height:
            off = s - height + 1
        self.off[self.tab] = off
        for i in range(off, min(len(rows), off + height)):
            render(i, rows[i], top + i - off, i == s)
        return height

    def header(self, y, text):
        _h, w = self.scr.getmaxyx()
        self.put(y, 0, text.ljust(w - 1), curses.A_BOLD | curses.A_REVERSE)

    # ---- frame
    def draw_frame(self):
        h, _w = self.scr.getmaxyx()
        x = 0
        for i, t in enumerate(TABS):
            label = _(t)
            attr = self.color(1) | curses.A_BOLD if i == self.tab else curses.A_DIM
            self.put(0, x, f" {label} ", attr)
            x += len(label) + 3
        sc = self.scanner
        if sc.done:
            status = _("{root}: {size} · {files} files · scanned in {secs}s", root=sc.root_path,
                       size=human(sc.root.size), files=f"{sc.files:,}".replace(",", " "), secs=f"{sc.elapsed:.0f}")
            if sc.errors and not core.IS_ROOT:
                status += " · " + _("⚠ {n} unreadable → run with sudo", n=sc.errors)
        else:
            status = _("Scanning… {size} · {files} files · {path}", size=human(sc.bytes),
                       files=f"{sc.files:,}".replace(",", " "), path=sc.current)
        if sc.cached:
            status = _("Result from {age} ago, being refreshed ({files} files)…", age=core.age(sc.cached),
                       files=f"{sc.next.files:,}".replace(",", " ") if sc.next else 0)
        self.put(1, 0, status, self.color(3) if sc.cached else self.color(4))
        footer = _(HELP[self.tab])
        if self.marked and self.tab in (0, 1, 2) and not self.msg:
            footer = _("{n} marked · {size}  —  d delete marked  x clear marks  space mark/unmark",
                       n=len(self.marked), size=human(sum(self.marked.values())))
        self.put(h - 1, 0, (self.msg + "   ") if self.msg else footer,
                 self.color(3) if self.msg or (self.marked and self.tab in (0, 1, 2)) else curses.A_DIM)

    # ---- tab 1: explorer
    def rows_explorer(self):
        node = self.cur
        rows = list(node.children)
        if node.nsmall:
            rows.append(("small", node.small, node.nsmall))
        rows.sort(key=lambda r: r[1] if isinstance(r, tuple) else r.size, reverse=True)
        return rows

    def draw_explorer(self):
        sc = self.scanner
        if not sc.done:
            self.put(3, 2, _("Scanning… (the other tabs are already usable)"))
            return
        if self.cur is None:
            self.cur = sc.root
        node = self.cur
        _h, w = self.scr.getmaxyx()
        self.header(2, f" {node.path()}  —  {human(node.size)}  " +
                    _("({n} files)", n=f"{node.count:,}".replace(",", " ")))
        rows = self.rows_explorer()
        total = node.size or 1

        def render(i, r, y, selected):
            if isinstance(r, tuple):
                size, name, cnt, is_dir, regen, err = r[1], _("[{n} small files < 1 MB]", n=r[2]), r[2], False, False, False
            else:
                size, name, cnt, is_dir = r.size, r.name + ("/" if r.is_dir else ""), r.count, r.is_dir
                regen, err = r.regen, r.error
            frac = size / total
            mark = self.mark_char(r.path()) if isinstance(r, Node) else " "
            line = f"{mark}{self.bar(frac, 20)} {frac * 100:5.1f}% {human(size):>10} {cnt:>9,} ".replace(",", " ")
            attr = curses.A_REVERSE if selected else 0
            self.put(y, 0, " " * (w - 1), attr)
            self.put(y, 0, line, attr | (self.color(2) if frac > 0.1 else self.color(5)))
            tag = (" ♻" if regen else "") + (" 🔒" if err else "")
            self.put(y, len(line), name + tag,
                     attr | (curses.A_BOLD | self.color(6) if is_dir else 0) | (self.color(3) if regen else 0))

        self.page = self.draw_list(3, rows, render)
        if not rows:
            self.put(3, 2, _("(empty)"))

    def key_explorer(self, k):
        if not self.scanner.done:
            return
        rows = self.rows_explorer()
        self.list_nav(k, len(rows), self.page)
        r = rows[self.sel[0]] if rows else None
        if k in (curses.KEY_RIGHT, 10, 13, ord("l")) and isinstance(r, Node) and r.is_dir:
            self.go(r)
        elif k in (curses.KEY_LEFT, curses.KEY_BACKSPACE, 127, 8, ord("h")) and self.cur.parent is not None:
            prev = self.cur
            self.cur = self.cur.parent
            rows = self.rows_explorer()
            self.sel[0] = rows.index(prev) if prev in rows else 0
        elif k == ord(" ") and isinstance(r, Node):
            self.toggle_mark(r.path(), r.size)
        elif k == ord("d") and (isinstance(r, Node) or self.marked):
            self.delete_or_batch(r.path() if isinstance(r, Node) else None)

    def go(self, node, select=None):
        self.cur = node if node.is_dir else node.parent
        self.tab = 0
        rows = self.rows_explorer()
        self.sel[0] = rows.index(select) if select in rows else 0
        self.off[0] = 0

    # ---- tab 2: big files
    def draw_bigfiles(self):
        sc = self.scanner
        if not sc.done:
            self.put(3, 2, _("Available once the scan is finished…"))
            return
        rows = sc.top_files
        _h, w = self.scr.getmaxyx()
        self.header(2, " " + _("{n} biggest files", n=len(rows)))

        def render(i, r, y, selected):
            attr = curses.A_REVERSE if selected else 0
            self.put(y, 0, " " * (w - 1), attr)
            self.put(y, 0, f"{self.mark_char(r[1])}{human(r[0]):>10}  ", attr | self.color(2))
            self.put(y, 13, r[1], attr)
        self.page = self.draw_list(3, rows, render)

    def key_bigfiles(self, k):
        rows = self.scanner.top_files
        self.list_nav(k, len(rows), self.page)
        if not rows:
            return
        _size, path = rows[self.sel[1]]
        if k in (10, 13):
            parent = self.scanner.find(os.path.dirname(path))
            self.go(parent, self.scanner.exact(path))
        elif k == ord(" "):
            self.toggle_mark(path, _size)
        elif k == ord("d"):
            self.delete_or_batch(path)

    # ---- tab 3: regenerable folders
    def regen_rows(self):
        """Without the never-suggest list. Kept for 2 s: the screen is drawn 4 times per second."""
        key, now = (id(self.scanner), len(self.scanner.regen)), time.time()
        if self.regen_cache[0] != key or now - self.regen_cache[1] > 2:
            shield = rules.Never()
            self.regen_cache = (key, now, [n for n in self.scanner.regen if not shield.problem(n.path())])
        return self.regen_cache[2]

    def draw_regen(self):
        sc = self.scanner
        if not sc.done:
            self.put(3, 2, _("Available once the scan is finished…"))
            return
        rows = self.regen_rows()
        _h, w = self.scr.getmaxyx()
        self.header(2, " " + _("Regenerable folders (node_modules, .venv, target, __pycache__…): {n} · {size}",
                               n=len(rows), size=human(sum(r.size for r in rows))))
        now = time.time()

        def render(i, r, y, selected):
            attr = curses.A_REVERSE if selected else 0
            age = int((now - r.mtime) / 86400) if r.mtime else 0
            self.put(y, 0, " " * (w - 1), attr)
            self.put(y, 0, f"{self.mark_char(r.path())}{human(r.size):>10}  {age:>5} " + _("d") + "  ", attr | self.color(2))
            self.put(y, 22, r.path(), attr)
        self.page = self.draw_list(3, rows, render)

    def key_regen(self, k):
        rows = self.regen_rows()
        self.list_nav(k, len(rows), self.page)
        if not rows:
            return
        r = rows[self.sel[2]]
        if k in (10, 13):
            self.go(r.parent, r)
        elif k == ord(" "):
            self.toggle_mark(r.path(), r.size)
        elif k == ord("d"):
            self.delete_or_batch(r.path())

    # ---- tab 4: docker
    def draw_docker(self):
        d = self.docker
        _h, w = self.scr.getmaxyx()
        if not d.available:
            self.put(3, 2, _("docker not found."))
            return
        if d.error:
            self.put(3, 2, _("Docker error: {err}", err=d.error), self.color(3))
            return
        y = 2
        self.header(y, f" {_('Type'):<15}{_('Total'):>6}{_('Active'):>8}{_('Size'):>12}{_('Reclaimable'):>14}")
        for s in d.summary:
            y += 1
            self.put(y, 0, f" {_(s['type']):<15}{s['total']:>6}{s['active']:>8}{human(s['size']):>12}"
                           f"{human(s['reclaimable']):>14}")
            self.put(y, 58, self.bar(s["reclaimable"] / s["size"] if s["size"] else 0, 20), self.color(2))
        y += 2
        if d.loading and not d.items:
            self.put(y, 2, _("Loading details (docker system df -v)…"))
            return
        self.header(y, f" {_('Size'):>10}  {_('Type'):<12}{_('Unused'):<10} {_('Name / info')}")

        def render(i, it, yy, selected):
            attr = curses.A_REVERSE if selected else 0
            self.put(yy, 0, " " * (w - 1), attr)
            self.put(yy, 0, f" {human(it['size']):>10}  {_(core.DOCKER_KINDS[it['kind']]):<12}"
                            f"{_('yes') if it['unused'] else '':<10} ",
                     attr | (self.color(3) if it["unused"] else 0))
            proj = f"  [{fmt_project(it['project'])}]" if it.get("project") else ""
            self.put(yy, 36, f"{it['label']}{proj}  · {it['info']}", attr)
        self.page = self.draw_list(y + 1, d.items, render)

    def key_docker(self, k):
        d = self.docker
        self.list_nav(k, len(d.items), self.page)
        if k == ord("r"):
            d.refresh_async()
            self.cleanup = None
        elif k == ord("d") and d.items:
            it = d.items[self.sel[3]]
            cmd = d.delete_cmd(it["kind"], it["id"])
            if self.ask(_("Run « {cmd} »?", cmd=cmd)):
                self.shell(cmd)
                d.refresh_async()
                self.cleanup = None
        elif k == ord("p"):
            self.tab = 4

    # ---- tab 5: cleanup
    def ensure_cleanup(self):
        d = self.docker
        if self.cleanup is None and (d.loaded or not d.available or d.error or not d.loading):
            self.cleanup = core.cleanup_items(d)
            self.cleanup_measuring = True
            core.measure_cleanup(self.cleanup, lambda: setattr(self, "cleanup_measuring", False))

    def draw_cleanup(self):
        self.ensure_cleanup()
        _h, w = self.scr.getmaxyx()
        if self.cleanup is None:
            self.put(3, 2, _("Waiting for Docker information…"))
            return
        rows = self.cleanup
        tot = sum(r.get("size") or 0 for r in rows if r.get("cmd") and not r.get("info_only"))
        head = " " + _("Suggested cleanups — ~{size} reclaimable", size=human(tot))
        if self.cleanup_measuring:
            head += " " + _("(measuring…)")
        self.header(2, head)

        def render(i, it, y, selected):
            attr = curses.A_REVERSE if selected else 0
            size = it.get("size")
            sz = human(size) if size is not None else ("…" if self.cleanup_measuring and it.get("measure") else "—")
            self.put(y, 0, " " * (w - 1), attr)
            self.put(y, 0, f" {sz:>10}  ", attr | self.color(2))
            self.put(y, 13, _(it["label"]) + ("  [sudo]" if it.get("root") and not core.IS_ROOT else ""), attr)
        height = self.draw_list(3, rows, render, bottom=4)
        self.page = height
        if rows:
            it = rows[self.sel[4]]
            h, _w = self.scr.getmaxyx()
            self.put(h - 3, 1, ("$ " + it["cmd"]) if it.get("cmd") else _("(no command — Enter opens the explorer)"),
                     self.color(4))
            if it.get("warn"):
                self.put(h - 2, 1, "⚠ " + _(it["warn"]), self.color(3))

    def key_cleanup(self, k):
        rows = self.cleanup or []
        self.list_nav(k, len(rows), self.page)
        if k == ord("r"):
            self.cleanup = None
            return
        if k not in (10, 13) or not rows:
            return
        it = rows[self.sel[4]]
        if not it.get("cmd"):
            if self.scanner.done:
                p = next((p for p in it.get("paths", []) if os.path.exists(p)), None)
                if p:
                    self.go(self.scanner.find(p))
            return
        if self.ask(_("Run: {cmd}?", cmd=it["cmd"][:80])):
            self.suspend(lambda: self._run_cleanup(it))
            if it["cmd"].startswith("docker"):
                self.docker.refresh_async()

    @staticmethod
    def _run_cleanup(it):
        print(f"\n\033[1m$ {it['cmd']}\033[0m\n", flush=True)
        rc, _out = core.run_cleanup(it, interactive=True)
        print(f"\n[{_('exit code')} {rc}]")

    # ---- tab 6: VHDX
    def load_windows(self):
        if self.win is None and not self.win_loading:
            self.win_loading = True

            def load():
                self.win = core.windows_info()
                self.win_loading = False
            threading.Thread(target=load, daemon=True).start()

    def draw_vhdx(self):
        self.load_windows()
        _h, w = self.scr.getmaxyx()
        y = 2
        self.header(y, " " + _("WSL virtual disks (Windows side)"))
        if self.win is None:
            self.put(y + 2, 2, _("Asking Windows…"))
            return
        info = self.win
        if info.get("error"):
            self.put(y + 2, 2, info["error"], self.color(3))
            return
        y += 1
        for d in info["disks"]:
            y += 1
            line = f" {human(d['size']):>10}  {d['name']:<30} {d['win']}"
            self.put(y, 0, line, curses.A_BOLD if d["current"] else 0)
            if d.get("reclaimable") is None:
                y += 1
                stopped = d.get("state") == "stopped"
                self.put(y, 14, _("↳ gain unknown: the distro is stopped (press e)") if stopped else _("↳ gain unknown"), curses.A_DIM)
            else:
                y += 1
                self.put(y, 14, _("↳ used inside Linux: {used} → ~{rec} reclaimable by compaction",
                                  used=human(d["used"]), rec=human(d["reclaimable"])), self.color(2) | curses.A_BOLD)
        drives = {d["drive"]: d for d in info["disks"] if d.get("drive_free") is not None}
        y += 1
        for drive, d in sorted(drives.items()):
            y += 1
            pct = d["drive_free"] / d["drive_total"] * 100 if d["drive_total"] else 100
            self.put(y, 1, _("{drive}\\ free: {free} / {total} ({pct:.1f} %)", drive=drive, free=human(d["drive_free"]),
                             total=human(d["drive_total"]), pct=pct),
                     self.color(3) | curses.A_BOLD if pct < 10 else 0)
        last = info.get("last")
        if last:
            y += 1
            self.put(y, 1, _("Last compaction: {date} ({rec} reclaimed)",
                             date=str(last.get("date", "?"))[:16].replace("T", " "), rec=human(last.get("reclaimed"))))
        y += 1
        task = _("installed") if info.get("task") else _("not installed")
        if info.get("task_outdated"):
            task = _("installed but outdated (press i to update)")
        y += 1
        self.put(y, 1, _("Method: {m} · silent task: {t}", m="Optimize-VHD" if info.get("hyperv") else "diskpart",
                         t=task), curses.A_DIM)
        text = [
            "",
            _("Why doesn't the .vhdx shrink?"),
            "  " + _("Deleting files in WSL frees space INSIDE Linux, but the ext4.vhdx file on Windows"),
            "  " + _("keeps its largest size. It must be compacted while WSL is stopped:"),
            "",
            "  " + _("1. Clean up here (tabs 2 to 5)."),
            "  " + _("2. c: fstrim, then an Administrator PowerShell (UAC) asks for confirmation and compacts."),
            "  " + _("   s: same thing silently (UAC only, hidden window, Windows notification at the end)."),
            "  " + _("   i: install a scheduled task once → silent compaction without any prompt afterwards."),
            "  " + _("Outside the UI: wsldu --compact [--yes]"),
            "  " + _("Back up important data first: the virtual disk files are modified."),
        ]
        for t in text:
            y += 1
            self.put(y, 1, t, curses.A_BOLD if t and not t.startswith(" ") else 0)

    # ---- tab 7: what grew
    def growth(self):
        sc = self.scanner
        key = (id(sc), self.base, sc.root.size)
        if self.grew[0] != key:
            self.grew = (key, history.changes(sc, when=self.base))
        return self.grew[1]

    def draw_growth(self):
        if not self.scanner.done:
            self.put(3, 2, _("Available once the scan is finished…"))
            return
        res = self.growth()
        _h, w = self.scr.getmaxyx()
        if not res["enabled"] or res.get("error") or res["since"] is None:
            self.put(3, 2, _("The scan history is disabled.") if not res["enabled"] else res.get("error")
                     or _("First scan of this folder: run it again later to see what grew."))
            return
        self.header(2, " " + _("{size} since {date}", size=history.signed(res["total"]),
                               date=history.fmt_time(res["since"])))
        rows = res["items"]

        def render(i, it, y, selected):
            attr = curses.A_REVERSE if selected else 0
            tag = {"new": "  " + _("(new)"), "gone": "  " + _("(gone)")}.get(it["kind"], "")
            self.put(y, 0, " " * (w - 1), attr)
            self.put(y, 0, f" {history.signed(it['delta']):>11}  ", attr | self.color(3 if it["delta"] > 0 else 2))
            self.put(y, 14, it["path"] + tag, attr)
        self.page = self.draw_list(3, rows, render)
        if not rows:
            self.put(3, 2, _("No folder changed by {size} or more.", size=human(history.MIN_DIR)))

    def key_growth(self, k):
        if not self.scanner.done:
            return
        res = self.growth()
        rows, times = res["items"], res["times"]
        self.list_nav(k, len(rows), self.page)
        if k in (ord("["), ord("]")) and times:
            i = times.index(self.base) if self.base in times else 0
            self.base = times[max(0, min(len(times) - 1, i + (1 if k == ord("[") else -1)))]
            self.sel[6] = 0
        elif k in (10, 13) and rows:
            self.go(self.scanner.find(rows[self.sel[6]]["path"]))

    # ---- tab 8: trash
    def draw_trash(self):
        now = time.time()
        if self.bin is None or now - self.bin[0] > 2:            # not at every frame
            self.bin = (now, trash.items())
        rows = self.bin[1]
        _h, w = self.scr.getmaxyx()
        self.header(2, " " + _("{n} item(s) in the trash, {size} still used on the disk.", n=len(rows),
                               size=human(sum(r["size"] for r in rows))))

        def render(i, it, y, selected):
            attr = curses.A_REVERSE if selected else 0
            left = max(0, math.ceil((it["purge"] - now) / 86400)) if it["purge"] else None
            self.put(y, 0, " " * (w - 1), attr)
            self.put(y, 0, f" {human(it['size']):>10}  " + (_("{n} d left", n=left) if left is not None else "—").rjust(14), attr | self.color(2))
            self.put(y, 29, it["path"], attr)
        self.page = self.draw_list(3, rows, render)
        if not rows:
            self.put(3, 2, _("The trash is empty.") if trash.days() else _("The trash is disabled: deletions are permanent."))

    def key_trash(self, k):
        rows = self.bin[1] if self.bin else []
        self.list_nav(k, len(rows), self.page)
        if not rows or k not in (10, 13, ord("d"), ord("e")):
            return
        it = rows[min(self.sel[7], len(rows) - 1)]
        if k in (10, 13):
            _ok, self.msg = trash.restore(it["id"])
        elif self.ask(_("Delete for good: {what}?", what=it["path"] if k == ord("d") else _("the whole trash"))):
            ok, freed, msg = trash.purge(it["id"] if k == ord("d") else None)
            self.msg = _("{size} freed inside Linux.", size=human(freed)) if ok else msg
        self.bin, self.sel[7] = None, 0

    def windows_action(self, label, fn):
        def go():
            print(label, flush=True)
            ok, msg = fn()
            print(("\033[32m" if ok else "\033[31m") + msg + "\033[0m")
            return msg
        self.msg = self.suspend(go).splitlines()[0]
        self.win = None

    def key_vhdx(self, k):
        info = self.win
        if k == ord("r"):
            self.win = None
        elif k == ord("t"):
            self.suspend(lambda: print(core.fstrim()[1]))
        elif not info or info.get("error"):
            return
        elif k in (ord("c"), ord("s")):
            silent = k == ord("s")
            if self.ask(_("Compact now? WSL will be stopped (this session too).")):
                self.windows_action(_("fstrim + compaction…"), lambda: core.compact(info, silent=silent))
        elif k == ord("e"):
            for d in [d for d in info["disks"] if d.get("state") == "stopped"]:
                if self.ask(_("Start {name} to measure it?", name=d["name"])):
                    self.windows_action(_("Measuring {name}…", name=d["name"]), lambda name=d["name"]: core.estimate(info, name))
        elif k == ord("i"):
            if self.ask(_("Install the silent compaction task (one UAC prompt)?")):
                self.windows_action(_("Installing the task…"), lambda: core.install_task(info))
        elif k == ord("u") and info.get("task"):
            if self.ask(_("Remove the silent compaction task?")):
                self.windows_action(_("Removing the task…"), lambda: core.uninstall_task(info))

    # ---- help
    def draw_help(self):
        lines = [
            _("wsldu {v} — WSL disk space analyzer", v=core.__version__),
            "https://github.com/" + core.REPO,
            "",
            _("1-8 / Tab    switch tab"),
            _("↑↓ PgUp PgDn Home End (or j/k)   move"),
            _("Enter / →    open folder · run cleanup"),
            _("← / Backspace   parent folder"),
            _("d            delete the selected item (asks first)"),
            _("space        mark / unmark (multi-selection) · d deletes all marked · x clears"),
            _("r            rescan / refresh"),
            _("w            open the same tool in your browser"),
            _("q / Esc      quit"),
            "",
            _("Press any key…"),
        ]
        h, w = self.scr.getmaxyx()
        bw = min(w - 4, max(len(s) for s in lines) + 4)
        top = max(1, (h - len(lines)) // 2 - 1)
        left = max(0, (w - bw) // 2)
        for i in range(len(lines) + 2):
            self.put(top + i, left, " " * bw, self.color(1))
        for i, s in enumerate(lines):
            self.put(top + 1 + i, left + 2, s, self.color(1) | (curses.A_BOLD if i == 0 else 0))

    # ---- main loop
    def loop(self):
        curses.curs_set(0)
        self.scr.nodelay(True)
        self.scr.timeout(250)
        if curses.has_colors():
            curses.use_default_colors()
            for i, (fg, bg) in enumerate([(curses.COLOR_BLACK, curses.COLOR_CYAN), (curses.COLOR_GREEN, -1),
                                          (curses.COLOR_YELLOW, -1), (curses.COLOR_CYAN, -1),
                                          (curses.COLOR_BLUE, -1), (curses.COLOR_BLUE, -1)], 1):
                curses.init_pair(i, fg, bg)
        draws = [self.draw_explorer, self.draw_bigfiles, self.draw_regen,
                 self.draw_docker, self.draw_cleanup, self.draw_vhdx, self.draw_growth, self.draw_trash]
        keys = [self.key_explorer, self.key_bigfiles, self.key_regen,
                self.key_docker, self.key_cleanup, self.key_vhdx, self.key_growth, self.key_trash]
        show_help = False
        while True:
            fresh = cache.current(self.scanner)
            if fresh is not self.scanner:              # the new scan replaces the earlier result: stay in the same folder
                here = self.cur.path() if self.cur is not None else None
                self.scanner = fresh
                self.cur = fresh.find(here) if here else None
                if self.cur is not None and not self.cur.is_dir:
                    self.cur = self.cur.parent
            self.scr.erase()
            draws[self.tab]()
            self.draw_frame()
            if show_help:
                self.draw_help()
            self.scr.refresh()
            k = self.scr.getch()
            if k == -1:
                continue
            if show_help:
                show_help = False
                continue
            if k != curses.KEY_RESIZE:
                self.msg = ""
            if k in (ord("q"), 27):
                return
            if k == ord("?"):
                show_help = True
            elif k == ord("x") and self.tab in (0, 1, 2):
                self.marked = {}
            elif k == ord("w"):
                from . import web
                self.suspend(lambda: web.serve(self.scanner.root_path))
            elif ord("1") <= k <= ord("8"):
                self.tab = k - ord("1")
            elif k == 9:
                self.tab = (self.tab + 1) % len(TABS)
            elif k == curses.KEY_BTAB:
                self.tab = (self.tab - 1) % len(TABS)
            elif k == ord("r") and self.tab in (0, 1, 2, 6):
                if self.scanner.done:
                    self.scanner = cache.start(self.scanner.root_path, previous=self.scanner)
                    self.base = None
            else:
                keys[self.tab](k)


def run(root):
    os.environ.setdefault("ESCDELAY", "25")
    curses.wrapper(lambda scr: App(scr, root).loop())
