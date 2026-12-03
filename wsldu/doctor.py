"""`wsldu --doctor`: read-only checks of the setup, with user names masked so the output can be shared."""
import glob
import os
import platform
import re
import shutil

from . import __version__, core
from .i18n import _

OK, WARNING, ERROR = "ok", "warning", "error"


def mask(text, info=None):
    """Replace user names, in paths and alone, with <user>."""
    text = re.sub(r"(?i)([\\/]users[\\/])[^\\/\n\"']+", r"\1<user>", str(text))
    text = re.sub(r"(/home/)[^/\s\"':]+", r"\1<user>", text)
    info = info or {}
    names = {core.USER, (info.get("userprofile") or "").rstrip("\\").split("\\")[-1],
             (info.get("user") or "").split("\\")[-1]}
    for name in sorted(names - {"", "root"}, key=len, reverse=True):
        text = re.sub(rf"(?<![\w<]){re.escape(name)}(?![\w>])", "<user>", text)
    return text


def _interop_hint():
    if not glob.glob("/proc/sys/fs/binfmt_misc/WSLInterop*"):
        return _("Windows programs cannot start from this distro (WSLInterop is not registered). Save your work, "
                 "run `wsl --shutdown` from Windows, then open WSL again. Also check [interop] in /etc/wsl.conf.")
    return _("Check [interop] in /etc/wsl.conf and that powershell.exe runs from this distro.")


def _wsl_version():
    wsl = core.win_exe("wsl.exe")
    if not wsl:
        return None
    rc, out = core._capture(core.shlex.join([wsl, "--version"]), 30)
    m = re.search(r"\d+(?:\.\d+){2,}", out) if rc == 0 else None      # the label is localized, the number is not
    return m.group(0) if m else None


def _root():
    if core.IS_ROOT:
        return OK, _("running as root"), ""
    wsl = core.win_exe("wsl.exe")
    if wsl and core.DISTRO:
        rc, _out = core._capture(core.shlex.join([wsl, "-d", core.DISTRO, "-u", "root", "-e", "true"]), 30)
        if rc == 0:
            return OK, _("available through wsl.exe, no password needed"), ""
    if core.has("sudo"):
        if core._capture("sudo -n true", 10)[0] == 0:
            return OK, _("available through sudo, no password needed"), ""
        return WARNING, _("sudo asks for a password"), _("Run `sudo wsldu` for the actions that need root.")
    return ERROR, _("not available"), _("fstrim needs root: without it, compaction gives little space back.")


def _docker():
    if not core.has("docker"):
        return OK, _("not installed in this distro"), ""
    rc, out = core._capture("docker version --format '{{.Server.Version}}'", 20)
    if rc == 0:
        return OK, out, ""
    return WARNING, (out.splitlines() or ["?"])[-1], \
        _("Start Docker, or add your user to the docker group, to see images and volumes.")


def checks():
    """List of dicts: id, label, status, detail, hint. Nothing is changed on the machine."""
    res, info = [], {}

    def add(cid, label, status, detail, hint=""):
        res.append(dict(id=cid, label=label, status=status, detail=detail, hint=hint))

    add("wsldu", "wsldu", OK, f"{__version__} · Python {platform.python_version()}")
    if not core.is_wsl():
        add("wsl", "WSL", ERROR, _("Not running inside WSL."), _("Run wsldu from a WSL 2 distro."))
    else:
        info = core.windows_info()
        kernel = platform.release()
        if "microsoft" in kernel and "Microsoft" not in kernel:
            add("wsl", "WSL", OK, " · ".join(x for x in (_wsl_version(), core.DISTRO, kernel) if x))
        else:
            add("wsl", "WSL", WARNING, kernel, _("WSL 1 has no virtual disk to compact."))
        if info.get("error"):
            add("interop", _("Windows interop"), ERROR, info["error"], _interop_hint())
        else:
            _windows_checks(add, info)
        add("root", _("Root access"), *_root())
    add("docker", "Docker", *_docker())
    for c in res:
        c["detail"], c["hint"] = mask(c["detail"], info), mask(c["hint"], info)
    return res


def _windows_checks(add, info):
    add("interop", _("Windows interop"), OK, _("PowerShell answers"))
    add("windows", "Windows", OK, info.get("windows") or "?")
    add("method", _("Compaction method"), OK, core.compact_method(info))
    disks = info["disks"]
    if not disks:
        add("disks", _("Virtual disks"), ERROR, _("No virtual disk found."),
            _("wsldu looks for the WSL 2 distros and Docker Desktop of the current Windows user."))
    for d in disks:
        add("disk", _("Virtual disk"), OK, f"{d['name']} · {core.human(d['size'])} · {d['win']}")
    for drive, d in sorted({d["drive"]: d for d in disks if d.get("drive_total")}.items()):
        low = d["drive_free"] < d["drive_total"] * 0.1
        add("drive", _("Windows drive"), WARNING if low else OK,
            _("{drive}\\ free: {free} / {total}", drive=drive, free=core.human(d["drive_free"]), total=core.human(d["drive_total"])),
            _("Less than 10 % free.") if low else "")
    if not info.get("task"):
        add("task", _("Silent task"), OK, _("not installed"))
    elif info.get("task_outdated"):
        add("task", _("Silent task"), WARNING, _("installed, version {v}", v=info.get("task_version") or "?"),
            _("Outdated, so it is not used: run `wsldu --install-task` to update it."))
    else:
        add("task", _("Silent task"), OK, _("installed, version {v}", v=info.get("task_version")))
    add("docker-desktop", "Docker Desktop", OK, _("running") if info.get("docker_running") else _("not running"))
    last = info.get("last")
    if last:
        bad = [d for d in last.get("disks") or [] if d.get("status") != "ok"]
        add("last", _("Last compaction"), WARNING if bad else OK,
            f"{str(last.get('date', '?'))[:16].replace('T', ' ')} · {core.human(last.get('reclaimed'))}",
            " ".join(f"{d.get('path')}: {d.get('error') or d.get('status')}" for d in bad))


def print_checks(res):
    width = max(len(c["label"]) for c in res)
    names = {OK: _("ok"), WARNING: _("warning"), ERROR: _("error")}
    sw = max(len(n) for n in names.values())
    cols = shutil.get_terminal_size().columns if os.isatty(1) else 0
    for c in res:
        name = names[c["status"]].ljust(sw)
        if cols and "NO_COLOR" not in os.environ:
            name = {OK: "\033[32m", WARNING: "\033[33m", ERROR: "\033[31m"}[c["status"]] + name + "\033[0m"
        print(f"{name}  {c['label']:<{width}}  {c['detail']}")
        if c["hint"]:
            print(" " * (sw + width + 4) + "→ " + c["hint"])
