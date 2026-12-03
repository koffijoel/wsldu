"""Unit and smoke tests (standard library only): python3 -m unittest discover -s tests"""
import atexit
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
STATE = tempfile.mkdtemp()
atexit.register(shutil.rmtree, STATE, ignore_errors=True)
os.environ["XDG_STATE_HOME"] = STATE               # never touch the real scan history, trash and settings
os.environ["XDG_DATA_HOME"] = os.path.join(STATE, "data")
os.environ["XDG_CONFIG_HOME"] = os.path.join(STATE, "config")
os.environ["XDG_CACHE_HOME"] = os.path.join(STATE, "cache")
os.environ.pop("WSLDU_TRASH_DAYS", None)

from wsldu import core, i18n  # noqa: E402


def make_tree(base):
    def w(rel, size):
        p = os.path.join(base, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(os.urandom(size))
    w("proj/node_modules/a/index.js", 4096)
    w("proj/big.bin", 2 << 20)
    w("proj/src/main.py", 100)
    w("rust/Cargo.toml", 10)
    w("rust/target/debug/app", 1 << 20)
    w("notrust/target/file.txt", 10)          # "target" without Cargo.toml: not regenerable
    w("py/.venv/pyvenv.cfg", 10)


class Helpers(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")

    def test_human(self):
        self.assertEqual(core.human(0), "0 B")
        self.assertEqual(core.human(1536), "1.5 KB")
        self.assertEqual(core.human(None), "?")
        i18n.set_lang("fr")
        self.assertEqual(core.human(3 << 30), "3.0 Go")

    def test_parse_docker_size(self):
        self.assertEqual(core.parse_docker_size("1.5GB"), 1_500_000_000)
        self.assertEqual(core.parse_docker_size("0B"), 0)
        self.assertEqual(core.parse_docker_size("garbage"), 0)

    def test_guess_by_name(self):
        dirs = {"shop": ["/h/project/shop"], "api_v2": ["/h/x/api_v2"]}
        self.assertEqual(core.guess_by_name("shop-local-pg", dirs), "/h/project/shop")
        self.assertEqual(core.guess_by_name("api_v2-db-1", dirs), "/h/x/api_v2")
        self.assertIsNone(core.guess_by_name("other", dirs))

    def test_protected(self):
        for p in ("/", "/usr", "/etc/", "/mnt/c", core.HOME, "/var/lib/docker"):
            self.assertTrue(core.is_protected(p), p)
        self.assertFalse(core.is_protected(os.path.join(core.HOME, "project/x/node_modules")))

    def test_docker_delete_cmd(self):
        self.assertEqual(core.Docker.delete_cmd("image", "abc123"), "docker rmi abc123")
        with self.assertRaises(ValueError):
            core.Docker.delete_cmd("image", "x; rm -rf /")
        with self.assertRaises(ValueError):
            core.Docker.delete_cmd("bogus", "abc")

    def test_lang_detect(self):
        self.assertEqual(i18n.detect("fr_CA.UTF-8"), "fr")
        self.assertEqual(i18n.detect("xx"), "en")
        self.assertEqual(i18n._("Delete"), "Delete")
        i18n.set_lang("fr")
        self.assertEqual(i18n._("Deleted: {path}", path="/x"), "Supprimé : /x")
        self.assertEqual(core.human(3 << 30), "3.0 Go")
        self.assertIn("fr", i18n.available())
        self.assertEqual(i18n.available()["fr"], "Français")

    def test_translations_complete(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import i18n_check
        missing, _unused, broken = i18n_check.check("fr")
        self.assertEqual(missing, [])
        self.assertEqual(broken, [])
        for code in i18n_check.codes():                   # community languages: placeholders must survive
            self.assertEqual(i18n_check.check(code)[2], [], code)

    def test_user_locale_dir(self):
        """Anyone can add a language in ~/.config/wsldu/locales without touching wsldu."""
        tmp = tempfile.mkdtemp()
        old = os.environ.get("XDG_CONFIG_HOME")
        try:
            os.environ["XDG_CONFIG_HOME"] = tmp
            os.makedirs(os.path.join(tmp, "wsldu", "locales"))
            with open(os.path.join(tmp, "wsldu", "locales", "sv.json"), "w", encoding="utf-8") as f:
                json.dump({"_meta": {"name": "Svenska"}, "Delete": "Radera", "Cancel": ""}, f)
            i18n._cache.clear()
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ResourceWarning)
                self.assertEqual(i18n.available()["sv"], "Svenska")
                self.assertEqual(i18n.detect("sv_SE.UTF-8"), "sv")
            self.assertEqual([str(w.message) for w in caught if issubclass(w.category, ResourceWarning)], [])
            self.assertEqual(i18n._("Delete"), "Radera")
            self.assertEqual(i18n._("Cancel"), "Cancel")          # empty = not translated yet
            with open(os.path.join(tmp, "wsldu", "locales", "de.json"), "w", encoding="utf-8") as f:
                json.dump({"Delete": "Weg damit", "Cancel": ""}, f)
            i18n._cache.clear()
            i18n.set_lang("de")                                   # a shipped language: the user's entries win, the others stay
            self.assertEqual((i18n._("Delete"), i18n._("Cancel")), ("Weg damit", "Abbrechen"))
            self.assertEqual(i18n.available()["de"], "Deutsch")
        finally:
            if old is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = old
            i18n._cache.clear()
            i18n.set_lang("en")
            shutil.rmtree(tmp, ignore_errors=True)

    def test_dark_theme_blocks_are_equal(self):
        import re
        for name in ("wsldu/static/index.html", "site/style.css"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                css = f.read()
            auto = re.search(r":root:not\(\[data-theme=light\]\) \{\n(.*?)\n  \}", css, re.S)[1]
            chosen = re.search(r":root\[data-theme=dark\] \{\n(.*?)\n\}", css, re.S)[1]
            self.assertEqual(auto, chosen, name)

    def test_languages_of_the_web_menu(self):
        langs = {x["code"]: x for x in i18n.details()}
        self.assertEqual(len(langs), 12)
        for x in langs.values():
            self.assertTrue(x["flag"].startswith("data:image/svg+xml;base64,"), x["code"])
            self.assertTrue(x["name"] and x["english"], x["code"])

    def test_powershell_messages_translated(self):
        i18n.set_lang("fr")
        script = core._fill(core.COMPACT_PS1)
        self.assertIn("'Cancelled.' = 'Annulé.'", script)
        self.assertNotIn("%%MESSAGES%%", script)
        i18n.set_lang("en")
        self.assertNotIn("'Cancelled.' =", core._fill(core.COMPACT_PS1))

    def test_cleanup_items_have_ids(self):
        d = core.Docker()
        d.available = False
        items = core.cleanup_items(d)
        self.assertEqual(len({i["id"] for i in items}), len(items))

    def test_podman_and_model_caches(self):
        from unittest import mock
        d = core.Docker()
        d.available = False
        df = '[{"Type":"Images","RawReclaimable":2349819164},{"Type":"Containers","RawReclaimable":7}]'
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(core, "HOME", tmp), \
             mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp + "/data"}), mock.patch.object(core, "has", return_value=True), \
             mock.patch.object(core.subprocess, "run", return_value=mock.Mock(stdout=df)) as run:
            self.assertEqual(core.podman_items(), [])
            run.assert_not_called()                              # no storage: podman is not started, it would create one
            for p in ("data/containers/storage", ".cache/torch/hub", ".keras/models", ".keras/datasets", ".lmstudio/models"):
                os.makedirs(os.path.join(tmp, p))
            items = {i["id"]: i for i in core.cleanup_items(d)}
            self.assertEqual(items["podman-all-unused-images"]["size"], 2349819164)
            self.assertTrue(items["podman-unused-volumes"]["warn"])
            self.assertEqual(items["keras-models"]["cmd"], f"rm -rf {tmp}/.keras/models")
            self.assertTrue(items["pytorch-models"]["warn"])
            self.assertIsNone(items["lm-studio-models"]["cmd"])
            run.return_value.stdout = "Error: broken"
            self.assertEqual(core.podman_items(), [])
            run.return_value.stdout = df
            with mock.patch.object(core.os, "geteuid", return_value=os.geteuid() + 1):
                self.assertEqual(core.podman_items(), [])        # sudo: not the same storage


def _fields(s):
    import string
    return [f for _, f, _, _ in string.Formatter().parse(s) if f]


class CompactTest(unittest.TestCase):
    """Nothing is launched here: every call to Windows is mocked."""

    def refused(self, **kw):
        from unittest import mock
        i18n.set_lang("en")
        info = {"disks": [{"name": "A", "win": r"C:\w s\a.vhdx"}, {"name": "B", "win": r"C:\w s\b.vhdx"}]}
        with mock.patch.object(core, "fstrim"), \
             mock.patch.object(core, "_work_dir", return_value=("/nonexistent", r"C:\w")), \
             mock.patch.object(core, "write_script", return_value=("/x", r"C:\w\compact.ps1")), \
             mock.patch.object(core, "_start_elevated", return_value=1):
            ok, msg = core.compact(info, **kw)
        self.assertFalse(ok)
        return msg

    def test_refused_uac_keeps_the_selected_disk(self):
        for paths in (["B"], [r"C:\w s\b.vhdx"]):
            msg = self.refused(paths=paths, silent=True)
            self.assertIn(r"-Paths 'C:\w s\b.vhdx'", msg)
            self.assertNotIn("a.vhdx", msg)
            self.assertNotIn("-Yes", msg)

    def test_refused_uac_without_selection(self):
        self.assertNotIn("-Paths", self.refused())


class EstimateTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")
        core._measured.clear()
        self.calls = []

    def wsl(self, *args, timeout=0):
        self.calls.append(args)
        if args[:2] == ("-l", "--running"):
            return 0, "Ubuntu\nAlpine\n"
        return 0, "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/sdd 1055762868 2097152 1000000000 1% /\n"

    def disks(self):
        return [dict(name=n, win="C:\\\\" + n, kind=k, size=10 << 30, current=n == "Ubuntu", used=None, reclaimable=None)
                for n, k in (("Ubuntu", "distro"), ("Alpine", "distro"), ("Debian", "distro"), ("docker-desktop", "docker"))]

    def started(self):
        return [a[1] for a in self.calls if a[0] == "-d"]

    def test_only_running_distros_are_asked(self):
        from unittest import mock
        disks = self.disks()
        with mock.patch.object(core, "_wsl", self.wsl):
            core.add_estimates(disks)
            self.assertEqual(self.started(), ["Alpine"])
            self.assertEqual([d["state"] for d in disks], ["running", "running", "stopped", None])
            self.assertEqual([d["reclaimable"] for d in disks], [None, 8 << 30, None, None])
            self.assertFalse(core.estimate(dict(disks=disks), "docker-desktop")[0])
            self.assertFalse(core.estimate(dict(disks=disks), "nope")[0])
            self.assertEqual(self.started(), ["Alpine"])
            ok, msg = core.estimate(dict(disks=disks), "Debian")           # asked by the user
            self.assertIn("8.0 GB", msg)
            self.assertEqual(self.started(), ["Alpine", "Debian"])
            again = self.disks()
            core.add_estimates(again)                                       # stopped again: the measure is kept
        self.assertEqual(again[2]["reclaimable"], 8 << 30)
        self.assertEqual(self.started(), ["Alpine", "Debian", "Alpine"])

    def test_compaction_does_not_start_distros(self):
        from unittest import mock
        with mock.patch.object(core, "_wsl", self.wsl), mock.patch.object(core, "fstrim"), \
             mock.patch.object(core, "_work_dir", return_value=("/nonexistent", r"C:\w")), \
             mock.patch.object(core, "write_script", return_value=("/x", r"C:\w\compact.ps1")), \
             mock.patch.object(core, "_start_elevated", return_value=1):
            core.compact(dict(disks=self.disks()))
        self.assertEqual(self.started(), ["Alpine"])

    def test_wsl_messages(self):
        from unittest import mock
        with mock.patch.object(core, "win_exe", return_value="/wsl.exe"), mock.patch.object(core.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="Ubuntu\r\nMa distro\r\n".encode("utf-16-le"))
            self.assertEqual(core.running_distros(), {"Ubuntu", "Ma distro"})
            run.return_value = mock.Mock(returncode=-1, stdout="Aucune distribution\r\n".encode("utf-16-le"))
            self.assertEqual(core.running_distros(), set())


class AlertTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")
        self.tmp = tempfile.mkdtemp()
        self.info = dict(localappdata="C:\\L", localappdata_lin=self.tmp, disks=[dict(win="C:\\a.vhdx", used=5), dict(win="C:\\b.vhdx", used=None)])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_install_refresh_remove(self):
        from unittest import mock
        with mock.patch.object(core, "powershell", return_value=(0, "")) as ps:
            self.assertTrue(core.set_alert(self.info, 20)[0])
            self.assertIn("Register-ScheduledTask -TaskName 'wsldu-alert'", ps.call_args[0][0])
            self.assertIn("RunLevel Limited", ps.call_args[0][0])
            self.assertNotIn("%%", ps.call_args[0][0])
            self.info["disks"] = [dict(win="C:\\a.vhdx", used=None), dict(win="C:\\b.vhdx", used=7)]
            self.assertEqual(core.refresh_alert(self.info), 20)
            with open(core._alert_file(self.info)) as f:
                self.assertEqual([d["used"] for d in json.load(f)["disks"]], [5, 7])           # the last known value is kept
            self.assertTrue(core.set_alert(self.info, 0)[0])
        self.assertEqual(os.listdir(os.path.join(self.tmp, "wsldu")), [])
        self.assertFalse(core.set_alert(self.info, -1)[0])

    def test_script_is_read_only(self):
        script = core._fill(core.ALERT_PS1)
        self.assertNotIn("%%", script)
        for word in ("diskpart", "Optimize-VHD", "wsl", "RunAs"):
            self.assertNotRegex(script.split("param(")[1].replace("wsldu", ""), r"(?i)\b" + word + r"\b")

    def test_settings(self):
        from wsldu import history, settings
        try:
            settings.save(history=False)
            self.assertFalse(history.enabled())
            settings.save(history=True)
            self.assertTrue(history.enabled())
        finally:
            os.unlink(settings.path())


class DryRunTest(unittest.TestCase):
    INFO = dict(disks=[dict(name="A", win=r"C:\a.vhdx", size=10 << 30, reclaimable=4 << 30),
                       dict(name="B", win=r"C:\b.vhdx", size=5 << 30, reclaimable=None)],
                error="", hyperv=False, docker_running=True, task=True, task_outdated=False)

    def test_prompts_and_selection(self):
        self.assertEqual(core.compact_plan(self.INFO)["prompt"], "uac+confirm")
        self.assertEqual(core.compact_plan(self.INFO, silent=True)["prompt"], "none")
        plan = core.compact_plan(self.INFO, paths=["B"], silent=True)      # the task takes every disk
        self.assertEqual(plan["prompt"], "uac")
        self.assertEqual([d["name"] for d in plan["disks"]], ["B"])
        self.assertEqual(core.compact_plan(dict(self.INFO, task_outdated=True), silent=True)["prompt"], "uac")

    def test_dry_run_changes_nothing(self):
        import contextlib
        import io
        from unittest import mock
        from wsldu import cli
        out = io.StringIO()
        with mock.patch.object(core, "is_wsl", return_value=True), \
             mock.patch.object(core, "windows_info", return_value=self.INFO), \
             mock.patch.object(core, "compact") as compact, mock.patch.object(core, "fstrim") as fstrim, \
             mock.patch.object(core, "_work_dir") as work, mock.patch.object(core.subprocess, "run") as run, \
             contextlib.redirect_stdout(out):
            cli.main(["--lang", "en", "--compact", "--yes", "--dry-run", "--disk", "A"])
        for m in (compact, fstrim, work, run):
            m.assert_not_called()
        self.assertIn("4.0 GB", out.getvalue())
        self.assertNotIn("b.vhdx", out.getvalue())

    def test_dry_run_needs_compact(self):
        import contextlib
        import io
        from wsldu import cli
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ex:
            cli.main(["--lang", "en", "--dry-run"])
        self.assertEqual(ex.exception.code, 2)


class DoctorTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")

    def test_mask(self):
        from wsldu import doctor
        info = dict(userprofile=r"C:\Users\Jane Doe", user=r"PC\jane")
        text = doctor.mask(r"C:\Users\Jane Doe\AppData /mnt/c/Users/Jane Doe/x /home/bob/y for jane", info)
        for name in ("Jane", "Doe", "bob", "jane"):
            self.assertNotIn(name, text)
        self.assertIn("AppData", text)

    def test_interop_error(self):
        import contextlib
        import io
        from unittest import mock
        from wsldu import cli, doctor
        out = io.StringIO()
        with mock.patch.object(core, "is_wsl", return_value=True), \
             mock.patch.object(core, "windows_info", return_value=dict(error="Exec format error", disks=[])), \
             mock.patch.object(doctor, "_wsl_version", return_value=None), \
             mock.patch.object(doctor, "_root", return_value=("ok", "", "")), \
             mock.patch.object(doctor, "_docker", return_value=("ok", "", "")), \
             contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ex:
            cli.main(["--lang", "en", "--doctor", "--json"])
        self.assertEqual(ex.exception.code, 1)
        found = {c["id"]: c for c in json.loads(out.getvalue())}
        self.assertEqual(found["interop"]["status"], "error")
        self.assertTrue(found["interop"]["hint"])


class ScannerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make_tree(self.tmp)
        self.sc = core.Scanner(self.tmp)
        self.sc.run()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tree(self):
        self.assertTrue(self.sc.done)
        self.assertEqual(self.sc.files, 7)
        self.assertGreaterEqual(self.sc.root.size, 3 << 20)
        big = [p for _, p in self.sc.top_files]
        self.assertIn(os.path.join(self.tmp, "proj/big.bin"), big)

    def test_regen_markers(self):
        regen = sorted(os.path.relpath(n.path(), self.tmp) for n in self.sc.regen)
        self.assertEqual(regen, ["proj/node_modules", "py/.venv", "rust/target"])

    def test_delete_and_forget(self):
        path = os.path.join(self.tmp, "proj/node_modules")
        before = self.sc.root.size
        ok, _msg = core.delete_path(path)
        self.assertTrue(ok)
        self.sc.forget(path)
        self.assertFalse(os.path.exists(path))
        self.assertLess(self.sc.root.size, before)
        self.assertNotIn(path, [n.path() for n in self.sc.regen])


class HistoryTest(unittest.TestCase):
    """Sizes are set by hand on the tree: no need to write real gigabytes."""
    MB = 1 << 20

    def setUp(self):
        from wsldu import history
        i18n.set_lang("en")
        self.h = history
        history.clear()

    def tree(self, dirs, started):
        """dirs: {relative path: size of the files directly inside, in MB}"""
        sc = core.Scanner("/r")
        sc.root, sc.done, sc.started = core.Node("/r", None, True), True, started
        for rel, size in dirs.items():
            node = sc.root
            node.size += size * self.MB
            for part in rel.split("/") if rel else []:
                nxt = next((c for c in node.children if c.name == part), None)
                if nxt is None:
                    nxt = core.Node(part, node, True)
                    node.children.append(nxt)
                node = nxt
                node.size += size * self.MB
        return sc

    def test_changes_add_up(self):
        now = time.time()
        self.assertTrue(self.h.save(self.tree({"": 50, "a/b": 100, "a/c": 100, "old/x": 70, "same": 30}, now - 100)))
        sc = self.tree({"": 50, "a/b": 900, "a/c": 100, "same": 30, "fresh/x": 40, "fresh/y": 60}, now)
        res = self.h.changes(sc)
        got = [(i["path"], i["delta"] // self.MB, i["kind"]) for i in res["items"]]
        self.assertEqual(got, [("/r/a/b", 800, "changed"), ("/r/fresh", 100, "new"), ("/r/old", -70, "gone")])
        self.assertEqual(sum(i["delta"] for i in res["items"]), res["total"])

    def test_own_scan_is_not_the_baseline(self):
        sc = self.tree({"a": 50}, time.time())
        self.h.save(sc)
        self.assertIsNone(self.h.changes(sc)["since"])

    def test_private_and_disabled(self):
        from unittest import mock
        with mock.patch.dict(os.environ, WSLDU_NO_HISTORY="1"):
            self.assertFalse(self.h.save(self.tree({"a": 50}, 1000)))
            self.assertFalse(self.h.changes(self.tree({"a": 50}, 2000))["enabled"])
        self.assertEqual(self.h.times("/r"), [])
        self.h.save(self.tree({"a": 50}, 1000))
        name = os.path.join(self.h.folder(), os.listdir(self.h.folder())[0])
        self.assertEqual(os.stat(name).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(self.h.folder()).st_mode & 0o777, 0o700)

    def test_limits(self):
        from unittest import mock
        day = 1_700_000_000
        for i in range(12):                                   # 12 scans in one hour, then one a day earlier
            self.h.save(self.tree({"a": 50}, day + i * 60))
        self.h.save(self.tree({"a": 50}, day - 86400))
        self.assertEqual(len(self.h.times("/r")), self.h.KEEP_RECENT + 1)
        with mock.patch.object(self.h, "MAX_BYTES", 1):
            self.h.prune()
        self.assertEqual(self.h.times("/r"), [])
        with mock.patch.object(self.h, "MAX_DIRS", 3):        # the smallest folders are left out, and it is known
            self.h.save(self.tree({"a": 50, "b": 40, "c": 30, "d": 20}, 1000))
            snap = self.h.load("/r", 1000)
        self.assertEqual(sorted(snap["dirs"]), ["", "a", "b"])
        self.assertGreater(snap["floor"], 30 * self.MB)

    def test_since(self):
        self.assertEqual(self.h.pick([300, 200, 100]), 300)
        self.assertEqual(self.h.pick([300, 200, 100], 250), 200)
        self.assertEqual(self.h.pick([300, 200, 100], 50), 100)
        self.assertAlmostEqual(self.h.parse_since("7d"), time.time() - 7 * 86400, delta=5)
        self.assertEqual(self.h.fmt_time(self.h.parse_since("2026-12-01")), "2026-12-01 23:59")
        for bad in ("monday", "2026-13-01", ""):
            with self.assertRaises(ValueError):
                self.h.parse_since(bad)

    def test_disk_points(self):
        now = time.time()
        for t, used in ((now - 86400 * 40, 1), (now - 86400, 2), (now - 1, 3), (now, 4)):
            self.h.record_disk(used, 10, now=t)
        self.assertEqual([p[1] for p in self.h.disk_points()][-1], 4)
        self.assertNotIn(1, [p[1] for p in self.h.disk_points(days=30)])
        self.h.clear()
        self.assertEqual(self.h.disk_points(), [])

    def test_folder_delta(self):
        self.h.save(self.tree({"a": 50, "b": 50}, 1000))
        sc = self.tree({"a": 90, "b": 51, "c": 40}, 2000)
        snap = self.h.last_snapshot(sc)
        got = {c.name: self.h.delta(sc, snap, c.path(), c.size) // self.MB for c in sc.root.children}
        self.assertEqual(got, {"a": 40, "b": 0, "c": 40})

    def test_broken_snapshot(self):
        self.h.save(self.tree({"a": 50}, 1000))
        name = os.path.join(self.h.folder(), os.listdir(self.h.folder())[0])
        with open(name, "wb") as f:
            f.write(b"not gzip")
        self.assertIn("Unreadable", self.h.changes(self.tree({"a": 50}, 2000))["error"])


class RulesTest(unittest.TestCase):
    def setUp(self):
        from wsldu import rules, settings
        i18n.set_lang("en")
        self.r, self.s = rules, settings
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        make_tree(self.tmp)
        self.modules = os.path.join(self.tmp, "proj/node_modules")
        self.age(self.modules, 100)
        self.sc = core.Scanner(self.tmp)
        self.sc.run()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        if os.path.exists(self.s.path()):
            os.unlink(self.s.path())

    def age(self, path, days):
        t = time.time() - days * 86400
        for base, dirs, files in os.walk(path, topdown=False):
            for n in files + dirs:
                os.utime(os.path.join(base, n), (t, t))
        os.utime(path, (t, t))

    def paths(self, **rule):
        return [i["path"] for _r, its in self.r.find(self.sc, [self.r.clean_rule(rule)]) for i in its]

    def test_age_size_and_name(self):
        self.assertEqual(self.paths(match="node_modules", days=60), [self.modules])
        self.assertEqual(self.paths(match="node_modules", days=200), [])
        os.utime(os.path.join(self.modules, "a/index.js"))             # one recent file deep inside is enough
        self.assertEqual(self.paths(match="node_modules", days=60), [])
        self.assertEqual(self.paths(match="*.bin", min_mb=2), [os.path.join(self.tmp, "proj/big.bin")])
        self.assertEqual(self.paths(match="*.bin", min_mb=3), [])
        self.age(os.path.join(self.tmp, "notrust"), 100)               # a "target" that is not a build folder
        self.age(os.path.join(self.tmp, "rust"), 100)
        self.assertEqual(self.paths(match="target", days=60), [os.path.join(self.tmp, "rust/target")])
        self.assertEqual(self.paths(match=self.tmp + "/no*", days=60), [os.path.join(self.tmp, "notrust")])

    def test_too_wide_or_invalid(self):
        for bad in (dict(match="*", days=9), dict(match="~/*", days=9), dict(match="", days=9), dict(match="x"),
                    dict(match="x", days=-1), dict(match="x", days="soon"), "x"):
            with self.assertRaises(ValueError):
                self.r.clean_rule(bad)

    def test_never_list(self):
        from unittest import mock
        from wsldu import plan
        link = os.path.join(self.tmp, "link")
        os.symlink(os.path.join(self.tmp, "proj"), link)
        self.r.set_never([self.tmp + "/proj"])
        self.assertEqual(self.paths(match="node_modules", days=60), [])
        shield = self.r.Never()
        for p in (self.tmp, self.tmp + "/proj", self.modules, link + "/node_modules"):      # parent, itself, inside, through a link
            self.assertTrue(shield.problem(p), p)
        self.assertEqual(shield.problem(self.tmp + "/project2"), "")
        d = core.Docker()
        d.available = False
        items, cleanup = plan.resolve(dict(items=[dict(type="path", path=self.modules), dict(type="path", path=self.tmp + "/rust/target")]), d)
        self.assertEqual([i["ok"] for i in items], [False, True])
        self.r.set_never([self.tmp + "/rust"])                         # excluded after the plan was opened
        self.assertFalse(plan.execute(items[1], cleanup)[0])
        self.assertTrue(os.path.exists(self.tmp + "/rust/target"))
        with mock.patch.object(core, "HOME", self.tmp):
            os.makedirs(self.tmp + "/.cache/pip/http")
            self.assertIn("pip-cache", [c["id"] for c in core.cleanup_items(d)])
            self.r.set_never(["~/.cache/pip/http"])
            self.assertNotIn("pip-cache", [c["id"] for c in core.cleanup_items(d)])

    def test_damaged_settings_fail_closed(self):
        self.r.set_never(["/x"])
        with open(self.s.path(), "w") as f:
            f.write("{oops")
        self.assertIn("cannot be read", self.r.Never().problem("/anything"))
        with self.assertRaises(ValueError):
            self.r.find(self.sc)
        with self.assertRaises(ValueError):                            # and the file is not overwritten
            self.r.set_never(["/y"])
        with open(self.s.path()) as f:
            self.assertEqual(f.read(), "{oops")

    def test_plan_only(self):
        from unittest import mock
        from wsldu import plan
        with mock.patch.object(core, "HOME", self.tmp):
            path = self.r.write_plan(self.r.find(self.sc))
            self.assertEqual([i["path"] for i in plan.load(path)["items"]], [self.modules])
            self.assertIsNone(self.r.write_plan([]))
        self.assertTrue(os.path.exists(self.modules))


class McpTest(unittest.TestCase):
    def setUp(self):
        from wsldu import mcp
        self.m, self.out = mcp, []
        self.srv = mcp.Server(lambda line: self.out.append(json.loads(line)))
        self.tmp = tempfile.mkdtemp()
        make_tree(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, method, **params):
        self.srv.handle(dict(jsonrpc="2.0", id=1, method=method, params=params))
        return self.out.pop()

    def tool(self, name, **args):
        return self.ask("tools/call", name=name, arguments=args)["result"]

    def test_legacy_clients(self):
        r = self.ask("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="x", version="1"))["result"]
        self.assertEqual((r["protocolVersion"], r["serverInfo"]["name"]), ("2025-06-18", "wsldu"))
        self.assertEqual(self.ask("initialize", protocolVersion="1999-01-01")["result"]["protocolVersion"], self.m.LEGACY[0])
        self.srv.handle(dict(jsonrpc="2.0", method="notifications/initialized"))
        self.assertEqual(self.out, [])                                         # no answer to a notification
        self.assertEqual(self.ask("ping")["result"], {})
        self.assertNotIn("resultType", self.ask("tools/list")["result"])

    def test_modern_clients(self):
        meta = {self.m.META + "protocolVersion": self.m.MODERN, self.m.META + "clientCapabilities": {}}
        r = self.ask("server/discover", _meta=meta)["result"]
        self.assertEqual((r["supportedVersions"], r["resultType"]), ([self.m.MODERN], "complete"))
        r = self.ask("tools/list", _meta=meta)["result"]
        self.assertTrue(r["ttlMs"] and r["cacheScope"] and r["resultType"])
        bad = self.ask("tools/list", _meta={self.m.META + "protocolVersion": "2031-01-01"})["error"]
        self.assertEqual((bad["code"], bad["data"]["supported"]), (-32022, [self.m.MODERN]))

    def test_errors(self):
        self.assertEqual(self.ask("nope")["error"]["code"], -32601)
        self.assertEqual(self.ask("tools/call", name="delete_path", arguments={})["error"]["code"], -32602)
        self.srv.handle([1])
        self.assertEqual(self.out.pop()["error"]["code"], -32600)
        self.assertTrue(self.tool("scan_folder", path="/does/not/exist")["isError"])

    def test_read_and_propose_only(self):
        from unittest import mock
        self.assertEqual(sorted(self.m.TOOLS), ["disk_overview", "propose_plan", "scan_folder", "what_grew"])
        target = os.path.join(self.tmp, "proj/node_modules")
        r = self.tool("scan_folder", path=self.tmp, fresh=True)
        self.assertIn(target, [x["path"] for x in r["structuredContent"]["regenerable"]])
        self.assertEqual(json.loads(r["content"][0]["text"]), r["structuredContent"])
        self.assertIn("items", self.tool("what_grew", path=self.tmp)["structuredContent"])
        self.assertTrue(self.tool("what_grew", path=self.tmp, since="monday")["isError"])
        with mock.patch.object(core, "HOME", self.tmp), mock.patch.object(core, "delete_path") as rm, mock.patch.object(core, "compact") as co:
            self.assertTrue(self.tool("propose_plan", items=[])["isError"])
            r = self.tool("propose_plan", summary="s", items=[dict(type="path", path=target, reason="old", evil="x"),
                                                              dict(type="path", path="/usr", reason="?")])["structuredContent"]
            with open(r["plan"]) as f:
                saved = json.load(f)
        rm.assert_not_called()
        co.assert_not_called()
        self.assertEqual([i["ok"] for i in r["items"]], [True, False])
        self.assertEqual(saved["items"][0], dict(type="path", path=target, reason="old"))
        self.assertTrue(os.path.exists(target))

    def test_stdio(self):
        """The real process: one JSON message per line on stdout, nothing else, and it stops when stdin closes."""
        import subprocess
        lines = [dict(id=1, method="initialize", params=dict(protocolVersion="2025-11-25")), dict(method="notifications/initialized"),
                 dict(id=2, method="tools/call", params=dict(name="scan_folder", arguments=dict(path=self.tmp, fresh=True)))]
        data = "\n".join(json.dumps(dict(jsonrpc="2.0", **x)) for x in lines) + "\nnot json\n"
        r = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "wsldu"), "--mcp"], input=data, capture_output=True, text=True, timeout=60)
        got = {m["id"]: m for m in map(json.loads, r.stdout.splitlines())}
        self.assertEqual(set(got), {1, 2, None})
        self.assertFalse(got[2]["result"]["isError"])
        self.assertEqual(r.returncode, 0)


class CacheTest(unittest.TestCase):
    def setUp(self):
        from wsldu import cache
        i18n.set_lang("en")
        self.c = cache
        cache.clear()
        self.tmp = tempfile.mkdtemp()
        make_tree(self.tmp)
        self.sc = core.Scanner(self.tmp)
        self.sc.run()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def wait(self, sc):
        for _i in range(500):
            if self.c.current(sc) is not sc:
                return self.c.current(sc)
            time.sleep(0.01)
        self.fail("the new scan never replaced the cached one")

    def test_round_trip(self):
        self.assertTrue(self.c.save(self.sc))
        old = self.c.load(self.tmp)
        self.assertEqual((old.root.size, old.root.count, old.files), (self.sc.root.size, self.sc.root.count, self.sc.files))
        self.assertEqual(old.top_files, self.sc.top_files)
        self.assertEqual(old.exact(os.path.join(self.tmp, "proj/big.bin")).size, self.sc.exact(os.path.join(self.tmp, "proj/big.bin")).size)
        self.assertEqual(old.cached, int(self.sc.started))
        self.assertEqual([n.path() for n in old.regen], [os.path.join(self.tmp, "rust/target")])      # the others are tiny
        for n in (old.root, old.root.children[0]):                  # nothing is lost: merged into the small files
            self.assertEqual(n.count, n.nsmall + sum(c.count for c in n.children))
        self.assertEqual(os.stat(self.c._file(self.tmp)).st_mode & 0o777, 0o600)

    def test_bad_cache_is_ignored(self):
        import gzip
        from unittest import mock
        self.c.save(self.sc)
        path = self.c._file(self.tmp)
        good = json.loads(gzip.open(path).read())
        bad = [b"junk", gzip.compress(b"[1]"), gzip.compress(b"{}"), gzip.compress(json.dumps(good).encode())[:-20]]
        for change in (dict(v=99), dict(time=1000), dict(root="/"), dict(rows=[]), dict(rows=[[3, "x", 1, 1, 1, 1, 0, 0, 0]]),
                       dict(rows=good["rows"] + [good["rows"][0]]), dict(top=5)):
            bad.append(gzip.compress(json.dumps(dict(good, **change)).encode()))
        for data in bad:
            with open(path, "wb") as f:
                f.write(data)
            self.assertIsNone(self.c.load(self.tmp), data[:40])
        self.c.save(self.sc)
        with mock.patch.dict(os.environ, WSLDU_NO_HISTORY="1"):
            self.assertIsNone(self.c.load(self.tmp))

    def test_new_scan_takes_over(self):
        gone = os.path.join(self.tmp, "proj/big.bin")
        self.c.save(self.sc)
        shown = self.c.start(self.tmp)
        self.assertTrue(shown.done and shown.cached)
        shown.next.run = lambda: None
        fresh = shown.next
        while not fresh.done:
            time.sleep(0.01)
        os.remove(gone)                                             # deleted after the new scan saw it
        shown.forget(gone)
        new = self.wait(shown)
        self.assertIsNone(new.cached)
        self.assertIsNone(new.exact(gone))
        again = self.c.start(self.tmp, previous=new)                # rescan: the result on screen stays
        self.assertIs(again, new)
        self.assertIsNotNone(again.cached)
        self.assertIsNot(self.wait(again), new)

    def test_check_before_deletion(self):
        from unittest import mock
        path = os.path.join(self.tmp, "proj/node_modules")
        self.assertEqual(self.c.check(self.sc, path)[1], "")
        self.sc.cached = 1
        self.assertEqual(self.c.check(self.sc, path)[1], "")
        with mock.patch.object(core, "du", return_value=5 << 30):
            size, problem = self.c.check(self.sc, path)
        self.assertEqual(size, 5 << 30)
        self.assertIn("5.0 GB", problem)


class TrashTest(unittest.TestCase):
    def setUp(self):
        from wsldu import trash
        i18n.set_lang("en")
        self.t = trash
        trash.purge()
        self.tmp = tempfile.mkdtemp()
        make_tree(self.tmp)
        self.target = os.path.join(self.tmp, "proj/node_modules")

    def tearDown(self):
        self.t.purge()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_undo(self):
        self.assertEqual(self.t.remove(self.target, 4096)[0::2], (True, True))
        self.assertFalse(os.path.exists(self.target))
        it = self.t.items()[0]
        self.assertEqual((it["path"], it["size"]), (self.target, 4096))
        self.assertEqual(os.stat(os.path.join(self.t.folder(), it["id"], "meta.json")).st_mode & 0o777, 0o600)
        shutil.rmtree(os.path.join(self.tmp, "proj"))            # the parent folder is created again
        self.assertTrue(self.t.restore(it["id"])[0])
        self.assertTrue(os.path.exists(os.path.join(self.target, "a/index.js")))
        self.assertEqual(os.listdir(self.t.folder()), [])

    def test_restore_never_overwrites(self):
        self.t.put(self.target)
        os.makedirs(self.target)
        ident = self.t.items()[0]["id"]
        self.assertFalse(self.t.restore(ident)[0])
        self.assertEqual(len(self.t.items()), 1)
        self.assertFalse(self.t.restore("../../etc")[0])

    def test_purge(self):
        self.t.put(self.target, 10)
        self.t.put(os.path.join(self.tmp, "proj/big.bin"), 20)
        self.t.purge(expired=True)
        self.assertEqual(len(self.t.items()), 2)                  # too recent
        meta = os.path.join(self.t.folder(), next(i["id"] for i in self.t.items() if i["size"] == 10), "meta.json")
        with open(meta, "w") as f:
            json.dump(dict(path=self.target, time=1000, size=10), f)
        self.assertEqual(self.t.purge(expired=True), (True, 10, ""))
        self.assertEqual([i["size"] for i in self.t.items()], [20])
        self.assertEqual(self.t.purge()[1], 20)

    def test_symlink_target_is_safe(self):
        link = os.path.join(self.tmp, "link")
        os.symlink(self.target, link)
        self.assertTrue(self.t.put(link)[0])
        self.t.purge()
        self.assertTrue(os.path.exists(self.target))

    def test_refusals(self):
        from unittest import mock
        self.assertFalse(self.t.put("/usr")[0])
        self.t.put(self.target)
        self.assertFalse(self.t.put(self.t.folder())[0])
        self.assertFalse(self.t.put(os.path.dirname(self.t.folder()))[0])
        big, real = os.path.join(self.tmp, "proj/big.bin"), os.lstat
        with mock.patch.object(self.t.os, "lstat", side_effect=lambda p: mock.Mock(st_dev=-1) if p == big else real(p)):
            ok, msg = self.t.put(big)
        self.assertFalse(ok)
        self.assertIn("another filesystem", msg)
        self.assertTrue(os.path.exists(big))

    def test_disabled_means_permanent(self):
        from unittest import mock
        self.t.set_days(30)
        self.assertEqual(self.t.days(), 30)
        self.t.set_days(7)
        with self.assertRaises(ValueError):
            self.t.set_days(1)
        with mock.patch.dict(os.environ, WSLDU_TRASH_DAYS="0"):
            self.assertEqual(self.t.remove(self.target)[0::2], (True, False))
        self.assertEqual(self.t.items(), [])
        self.assertEqual(self.t.remove(self.target)[0::2], (True, False))     # already gone: not in the trash


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        from wsldu import web
        i18n.set_lang("en")
        cls.tmp = tempfile.mkdtemp()
        make_tree(cls.tmp)
        cls.state = web.State(cls.tmp)
        while not cls.state.scanner.done:          # State() already started the scan
            time.sleep(0.02)
        cls.state.docker.available = False
        web.Handler.state = cls.state
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        cls.port = cls.httpd.server_address[1]
        web.Handler.allowed_hosts = (f"127.0.0.1:{cls.port}",)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, path, body=None, token=True):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                     data=None if body is None else json.dumps(body).encode())
        if token:
            req.add_header("X-Wsldu-Token", self.state.token)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    def test_open_browser_never_uses_file_explorer(self):
        from unittest import mock
        from wsldu import web
        url = "http://localhost:8765/?t=abc"
        with mock.patch.object(web.core, "has", return_value=False), \
                mock.patch.object(web.core, "is_wsl", return_value=True), \
                mock.patch.object(web.core, "win_exe", side_effect=lambda n: "/win/" + n), \
                mock.patch.object(web.subprocess, "Popen") as popen:
            web.open_browser(url)
        self.assertEqual(popen.call_args[0][0], ["/win/rundll32.exe", "url.dll,FileProtocolHandler", url])

    def test_requires_token(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.call("/api/state", token=False)
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/?t=wrong", timeout=5)

    def test_page(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/?t={self.state.token}", timeout=5) as r:
            html = r.read().decode()
        self.assertIn("window.BOOT", html)
        self.assertIn('"repo": "https://github.com/', html)

    def test_update_check_is_on_demand(self):
        from unittest import mock
        from wsldu import update
        with mock.patch.object(update, "self_update", return_value=(True, "up to date")) as su:
            self.assertEqual(self.call("/api/update/check", {}), {"ok": True, "message": "up to date"})
        su.assert_called_once_with(check_only=True)

    def test_tree_and_delete(self):
        st = self.call("/api/state")
        self.assertTrue(st["scan"]["done"])
        tree = self.call("/api/tree?path=" + self.tmp + "/proj")
        names = {c["name"] for c in tree["children"]}
        self.assertIn("node_modules", names)
        top = self.call("/api/tree?path=" + self.tmp)
        self.assertIn("big.bin", [k["name"] for c in top["children"] if c["name"] == "proj" for k in c["kids"]])
        self.assertIn("points", self.call("/api/diskhistory"))
        res = self.call("/api/delete", {"path": self.tmp + "/proj/node_modules"})
        self.assertTrue(res["ok"], res)
        res = self.call("/api/delete", {"path": "/etc"})
        self.assertFalse(res["ok"])

    def test_batch(self):
        a, b = self.tmp + "/py/.venv", self.tmp + "/rust/target"
        res = self.call("/api/batch", {"items": [
            {"type": "path", "path": a}, {"type": "path", "path": b},
            {"type": "path", "path": "/etc"}, {"type": "docker", "kind": "image", "id": "x; rm -rf /"},
            {"type": "bogus"}]})
        oks = [r["ok"] for r in res["results"]]
        self.assertEqual(oks, [True, True, False, False, False])
        self.assertFalse(os.path.exists(a) or os.path.exists(b))
        self.assertGreater(res["trashed"], 0)
        self.assertEqual(res["freed"], 0)
        self.assertEqual(res["results"][0]["key"], "p:" + a)

    def test_trash(self):
        path = self.tmp + "/notrust/target"
        res = self.call("/api/delete", {"path": path})
        self.assertTrue(res["trashed"])
        it = next(i for i in self.call("/api/trash")["items"] if i["path"] == path)
        self.assertFalse(self.call("/api/trash/purge", {})["ok"])          # an empty body never empties the trash
        self.assertTrue(self.call("/api/trash/restore", {"id": it["id"]})["ok"])
        self.assertTrue(os.path.exists(path))

    def test_rules(self):
        self.assertFalse(self.call("/api/settings/save", {"key": "theme", "value": "pink"})["ok"])
        self.assertEqual(len(self.call("/api/rules")["rules"]), 3)
        self.assertFalse(self.call("/api/rules/save", {"rules": [{"match": "*", "days": 1}]})["ok"])
        self.assertFalse(self.call("/api/rules/never", {"never": ["relative"]})["ok"])
        self.assertIn("found", self.call("/api/rules/matches"))

    def test_growth(self):
        res = self.call("/api/growth")
        self.assertTrue(res["enabled"])
        self.assertIsNone(res["since"])
        self.assertIsNone(self.call("/api/growth?when=../../etc")["since"])

    def test_update_button_only_for_single_file(self):
        from unittest import mock
        from wsldu import update
        with mock.patch.object(update, "self_update") as su:
            self.assertFalse(self.call("/api/state")["one_click"])
            self.assertFalse(self.call("/api/update", {})["ok"])       # tests run from a checkout
            su.assert_not_called()
        with mock.patch.object(update, "one_click", return_value=True), \
                mock.patch.object(update, "self_update", return_value=(False, "Checksum mismatch")):
            self.assertFalse(self.call("/api/update", {})["restart"])  # failed: keep running, lock released
            self.assertEqual(self.call("/api/update", {})["message"], "Checksum mismatch")

    def test_regen_and_big(self):
        self.assertTrue(self.call("/api/bigfiles")["items"])
        self.assertIn("items", self.call("/api/regen"))


class AssistantTest(unittest.TestCase):
    """The model is replaced by scripted answers: nothing is sent anywhere."""

    def setUp(self):
        from unittest import mock

        from wsldu import assistant, trash, web
        self.A, self.trash, self.mock = assistant, trash, mock
        i18n.set_lang("en")
        tmp = tempfile.TemporaryDirectory(dir=os.path.expanduser("~"))
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        env = {f"XDG_{k}_HOME": os.path.join(self.home, ".x", k) for k in ("CONFIG", "DATA", "STATE", "CACHE")}
        env["WSLDU_NO_HISTORY"] = "1"                            # the scan thread must not write while the folder is removed
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(core, "HOME", self.home), mock.patch.object(core.Docker, "refresh_async"),
                  mock.patch.object(core, "windows_info", return_value=dict(disks=[], error="none")),
                  mock.patch.object(core, "podman_items", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("WSLDU_TRASH_DAYS", None)
        self.nm = os.path.join(self.home, "work", "app", "node_modules")
        self.keep = os.path.join(self.home, "work", "keep")
        for d in (self.nm, self.keep):
            os.makedirs(d)
            with open(os.path.join(d, "f"), "wb") as f:
                f.write(b"x" * 200000)
        from wsldu import rules
        rules.set_never([self.keep])
        self.st = web.State(os.path.join(self.home, "work"))
        self.ai = self.st.assistant
        for _i in range(100):
            if self.st.scanner.done:
                break
            time.sleep(.05)
        self.calls, self.script = [], []

    def http(self, base, path, body=None, headers=None, timeout=0):
        self.calls.append((base, path, json.loads(json.dumps(body)), dict(headers or {})))
        if path.startswith("/v1/models"):
            return dict(data=[])
        ans = self.script.pop(0)
        if isinstance(ans, Exception):
            raise ans
        return dict(content=ans, usage=dict(input_tokens=1000, output_tokens=100), stop_reason="end_turn")

    def ask(self, *script, text="hi"):
        self.script = list(script)
        with self.mock.patch.object(self.A, "_http", self.http):
            if not self.A.config():
                self.assertTrue(self.st.act("assistant/connect", dict(provider="claude", key="sk-ant-" + "k" * 30))["ok"])
            self.assertTrue(self.st.act("assistant/send", dict(text=text))["ok"])
            for _i in range(200):
                if not self.ai.data()["working"]:
                    return self.ai.data()["log"]
                time.sleep(.02)
        self.fail("no answer")

    def propose(self, *paths):
        return [dict(type="thinking", thinking="", signature="s"),
                dict(type="tool_use", id="t1", name="propose_cleanup", input=dict(items=[dict(type="path", path=p, reason="r") for p in paths]))]

    def test_proposal_click_and_undo(self):
        log = self.ask(self.propose("~/work/app/node_modules", self.keep, "/etc", os.path.join(self.home, "work")), [dict(type="text", text="Here.")])
        card = log[-1]["cards"][0]
        self.assertEqual([i["ok"] for i in card["items"]], [True, False, False, False])     # excluded, protected, the whole scanned folder
        self.assertTrue(os.path.exists(self.nm))                                            # proposing deletes nothing
        sent = json.dumps(self.calls[-1][2]["messages"][2])
        self.assertIn("~/work/keep", sent)
        self.assertNotIn(self.home, sent)                                                    # the home folder is sent as ~
        self.assertEqual(self.calls[-1][2]["messages"][1]["content"][0]["signature"], "s")    # blocks are given back unchanged
        self.assertFalse(self.st.act("assistant/apply", dict(card=card["id"], items=[1, 2, 3]))["ok"])
        self.assertFalse(self.st.act("assistant/apply", dict(card=card["id"], items=[0], permanent=True))["ok"])
        self.assertTrue(os.path.exists(self.nm))
        self.assertTrue(self.st.act("assistant/apply", dict(card=card["id"], items=[0]))["ok"])
        self.assertFalse(os.path.exists(self.nm))
        self.assertEqual(len(self.trash.items()), 1)
        self.assertFalse(self.st.act("assistant/apply", dict(card=card["id"], items=[0]))["ok"])
        self.assertTrue(self.st.act("assistant/undo", dict(card=card["id"]))["ok"])
        self.assertTrue(os.path.exists(os.path.join(self.nm, "f")))

    def test_never_list_is_checked_again_on_the_click(self):
        from wsldu import rules
        card = self.ask(self.propose(self.nm), [dict(type="text", text="x")])[-1]["cards"][0]
        rules.set_never([self.nm])
        self.assertFalse(self.st.act("assistant/apply", dict(card=card["id"], items=[0]))["ok"])
        self.assertTrue(os.path.exists(self.nm))

    def test_the_model_cannot_reach_an_action(self):
        log = self.ask([dict(type="tool_use", id="a", name=n, input={}) for n in ("delete", "apply", "cleanup/run", "act", "_connect")],
                       [dict(type="text", text="no")])
        self.assertEqual(log[-1]["seen"], [])
        self.assertTrue(all(r["is_error"] for r in self.calls[-1][2]["messages"][2]["content"]))

    def test_key_is_private(self):
        self.ask([dict(type="text", text="x")])
        f = self.A.key_file()
        self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
        key = "k" * 30
        with open(os.path.join(os.path.dirname(f), "config.json"), encoding="utf-8") as c:
            self.assertNotIn(key, c.read())
        self.assertNotIn(key, json.dumps([self.ai.data(), self.ai.options(), self.st.settings_data()]))
        self.assertTrue(self.st.act("assistant/disconnect", {})["ok"])
        self.assertFalse(os.path.exists(f))
        self.assertEqual(self.ai.data()["log"], [])

    def test_failure_then_retry(self):
        log = self.ask(self.A.Failure("refused", "key"))
        self.assertEqual((log[-1]["kind"], self.ai.messages), ("key", []))
        log = self.ask([dict(type="text", text="ok")])
        self.assertEqual([list(e)[0] for e in log], ["me", "text"])
        self.assertEqual(len(self.ai.messages), 2)

    def test_no_redirect_with_the_key(self):
        self.assertIsNone(self.A._NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere.example"))

    def test_ollama_cloud_models_are_left_out(self):
        tags = dict(models=[dict(name="big-cloud", remote_host="https://ollama.com:443"), dict(name="small")])
        with self.mock.patch.object(self.A, "_http", return_value=tags):
            self.assertEqual(self.A.local_models(), ["small"])
        with self.mock.patch.object(self.A, "_http", return_value=dict(models=tags["models"][:1])):
            self.assertFalse(self.st.act("assistant/connect", dict(provider="ollama"))["ok"])

    def talk(self, connect, answers):
        """Connect another provider and play its answers. Returns the last entry of the chat."""
        def http(base, path, body=None, headers=None, timeout=0):
            self.calls.append((base, path, json.loads(json.dumps(body)), dict(headers or {})))
            return dict(data=[dict(id="m1")]) if path.endswith("/models") else answers.pop(0)
        with self.mock.patch.object(self.A, "_http", http):
            self.assertTrue(self.st.act("assistant/connect", connect)["ok"])
            self.assertTrue(self.st.act("assistant/send", dict(text="hi"))["ok"])
            for _i in range(200):
                if not self.ai.data()["working"]:
                    return self.ai.data()["log"][-1]
                time.sleep(.02)
        self.fail("no answer")

    def test_openai(self):
        args = json.dumps(dict(items=[dict(type="path", path="~/work/app/node_modules", reason="r")]))
        out = [dict(type="reasoning", id="r", encrypted_content="e"),
               dict(type="function_call", id="f", call_id="c", name="propose_cleanup", arguments=args),
               dict(type="function_call", id="g", call_id="d", name="read_folder", arguments="{broken")]
        usage = dict(input_tokens=1000, input_tokens_details=dict(cached_tokens=500), output_tokens=100)
        last = self.talk(dict(provider="openai", key="sk-" + "k" * 30), [
            dict(status="completed", output=out, usage=usage),
            dict(status="completed", output=[dict(type="message", content=[dict(type="output_text", text="Here.")])], usage=usage)])
        self.assertEqual((last["text"], last["cards"][0]["items"][0]["ok"]), (["Here."], True))
        _base, path, body, headers = self.calls[-1]
        self.assertEqual((path, body["store"], headers["Authorization"][:10]), ("/v1/responses", False, "Bearer sk-"))
        self.assertEqual(body["include"], ["reasoning.encrypted_content"])
        self.assertEqual(body["input"][1:4], out)
        self.assertEqual([i["call_id"] for i in body["input"][4:]], ["c", "d"])
        self.assertIn("error", body["input"][5]["output"])
        self.assertAlmostEqual(self.ai.data()["cost"], 2 * (500 * 2 + 500 * .1 + 100 * 10) / 1e6)

    def test_compatible_server(self):
        call = dict(id="x", type="function", function=dict(name="what_grew", arguments="{}"))
        last = self.talk(dict(provider="custom", url="http://localhost:1234/v1/"), [
            dict(choices=[dict(finish_reason="tool_calls", message=dict(role="assistant", content=None, tool_calls=[call]))]),
            dict(choices=[dict(finish_reason="stop", message=dict(role="assistant", content="Nothing."))])])
        self.assertEqual(last["text"], ["Nothing."])
        base, path, body, headers = self.calls[-1]
        self.assertEqual((base + path, headers, body["model"]), ("http://localhost:1234/v1/chat/completions", {}, "m1"))
        self.assertEqual((body["messages"][3]["role"], body["messages"][3]["tool_call_id"]), ("tool", "x"))
        self.assertEqual((self.ai.data()["who"], self.ai.data()["cost"]), ("localhost:1234", None))
        self.assertFalse(os.path.exists(self.A.key_file()))

    def test_address_where_a_key_could_leak(self):
        for bad in ("http://example.com/v1", "ftp://x/v1", "https://u:p@example.com", "file:///etc/passwd", "http://8.8.8.8/v1",
                    "https://x.com/v1?k=1", ""):
            with self.assertRaises(ValueError, msg=bad):
                self.A.check_url(bad)
        for good in ("https://openrouter.ai/api/v1", "http://127.0.0.1:1234/v1", "http://192.168.1.4:8000/v1", "http://[::1]:1/v1"):
            self.assertEqual(self.A.check_url(good + "/"), good)

    def test_kept_only_when_asked(self):
        self.ask([dict(type="text", text="x")])
        self.assertFalse(os.path.exists(self.ai._file()))
        self.st.act("assistant/options", dict(keep=True))
        self.assertEqual(os.stat(self.ai._file()).st_mode & 0o777, 0o600)
        self.assertEqual(self.A.Assistant(self.st).log, self.ai.log)
        self.st.act("assistant/options", dict(keep=False))
        self.assertFalse(os.path.exists(self.ai._file()))


if __name__ == "__main__":
    unittest.main()


class PlanTest(unittest.TestCase):
    def test_resolve_and_execute(self):
        from wsldu import plan
        tmp = tempfile.mkdtemp()
        try:
            make_tree(tmp)
            target = os.path.join(tmp, "proj/node_modules")
            p = os.path.join(tmp, "plan.json")
            with open(p, "w") as f:
                json.dump({"wsldu_plan": 1, "author": "test", "items": [
                    {"type": "path", "path": target, "reason": "old"},
                    {"type": "path", "path": "/usr"},
                    {"type": "cleanup", "id": "does-not-exist"},
                    {"type": "docker", "kind": "image", "id": "x; rm -rf /"},
                    {"type": "weird"}]}, f)
            d = core.Docker()
            d.available = False
            items, cleanup = plan.resolve(plan.load(p), d)
            self.assertEqual([i["ok"] for i in items], [True, False, False, False, False])
            ok, _msg = plan.execute(items[0], cleanup)
            self.assertTrue(ok)
            self.assertFalse(os.path.exists(target))
            self.assertFalse(plan.execute(items[1], cleanup)[0])
            with open(p, "w") as f:
                json.dump({"items": []}, f)
            with self.assertRaises(ValueError):
                plan.load(p)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ZipappTest(unittest.TestCase):
    def test_pyz_runs(self):
        import subprocess
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import build_pyz
        out = tempfile.mkdtemp()
        try:
            pyz = build_pyz.build(out)
            r = subprocess.run([sys.executable, pyz, "--version"], capture_output=True, text=True)
            self.assertIn("wsldu", r.stdout)
            import zipfile
            self.assertIn("wsldu/static/index.html", zipfile.ZipFile(pyz).namelist())
            self.assertIn("wsldu/skill/SKILL.md", zipfile.ZipFile(pyz).namelist())
            r = subprocess.run([sys.executable, pyz, "--list-langs"], capture_output=True, text=True,
                               env=dict(os.environ, XDG_CONFIG_HOME=out))
            self.assertIn("Français", r.stdout)                # locales are found inside the zip
        finally:
            shutil.rmtree(out, ignore_errors=True)


class UpdateTest(unittest.TestCase):
    def offer(self, answer, latest="99.0.0", kind="pyz", updated=(True, "ok"), tty=True, env=None):
        """Returns (questions asked, self_update called, command executed)."""
        import contextlib
        import io
        from unittest import mock
        from wsldu import update
        i18n.set_lang("en")
        with mock.patch.object(update, "check_now", return_value=latest), mock.patch.object(update, "install_kind", return_value=(kind, "/x.pyz")), \
             mock.patch.object(update, "self_update", return_value=updated) as su, mock.patch.object(update.os, "execve") as ex, \
             mock.patch("builtins.input", return_value=answer) as ask, mock.patch.object(update.sys.stdin, "isatty", return_value=tty, create=True), \
             mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(io.StringIO()) as out:
            out.isatty = lambda: tty
            update.offer()
        return ask.call_count, su.called, ex.call_args and ex.call_args[0]

    def test_scoop_install_is_never_updated_by_wsldu(self):
        from unittest import mock
        from wsldu import update
        with mock.patch.dict(os.environ, WSLDU_MANAGED="scoop"), mock.patch.object(update, "_get") as get, \
             mock.patch.object(update, "latest_release", return_value=dict(version="99.0.0", url="", pyz="x", sha256="y")), \
             mock.patch.object(update, "_refresh"):
            self.assertFalse(update.one_click())
            ok, msg = update.self_update()
        self.assertFalse(ok)
        self.assertIn("scoop update wsldu", msg)
        get.assert_not_called()
        self.assertEqual(self.offer("y", kind="scoop"), (1, False, None))

    def test_windows_package(self):
        import zipfile
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import build_pyz
        import build_windows
        out = tempfile.mkdtemp()
        try:
            build_pyz.build(out)
            path = build_windows.build(out)
            m = build_windows.manifest(path)
            with zipfile.ZipFile(path) as z:
                self.assertEqual(sorted(z.namelist()), ["LICENSE", "wsldu.cmd", "wsldu.pyz"])
                self.assertIn(b"\r\n", z.read("wsldu.cmd"))              # cmd.exe misreads labels and blocks with LF only
            self.assertIn(m["version"], m["url"])
            self.assertRegex(m["hash"], r"^[0-9a-f]{64}$")
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_offer_at_start(self):
        from wsldu import update
        asked, updated, cmd = self.offer("y")
        self.assertTrue(asked == 1 and updated)
        self.assertEqual(cmd[1][:2], [sys.executable, "/x.pyz"])
        self.assertEqual(cmd[2][update.SKIP], "1")
        self.assertEqual(self.offer("n"), (1, False, None))
        self.assertEqual(self.offer(""), (1, False, None))                              # Enter keeps the current version
        self.assertEqual(self.offer("y", latest=None), (0, False, None))
        self.assertEqual(self.offer("y", tty=False), (0, False, None))
        self.assertEqual(self.offer("y", env={update.SKIP: "1"}), (0, False, None))     # no loop after an update
        self.assertEqual(self.offer("y", updated=(False, "no")), (2, True, None))       # failed: goes on with this version
        self.assertEqual(self.offer("y", kind="pip"), (1, False, None))                 # only shows the command

    def test_slow_network_does_not_block(self):
        from unittest import mock
        from wsldu import update
        gate = threading.Event()
        with mock.patch.object(update, "enabled", return_value=True), mock.patch.object(update, "cached", return_value={}), \
             mock.patch.object(update, "_refresh", gate.wait), mock.patch.object(update, "WAIT", 0.1), mock.patch.object(update, "_check", None):
            t = time.time()
            self.assertIsNone(update.check_now())
            self.assertLess(time.time() - t, 2)
            gate.set()

    def test_parse(self):
        from wsldu import update
        self.assertGreater(update.parse("v1.10.0"), update.parse("1.9.9"))
        self.assertEqual(update.parse("1.0.0"), (1, 0, 0))
