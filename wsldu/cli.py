"""Command line entry point."""
import argparse
import json
import locale
import os
import re
import sys
import time

from . import __version__, core, i18n
from .i18n import _


def build_parser():
    p = argparse.ArgumentParser(
        prog="wsldu",
        description=_("Find what fills your WSL disk, clean it up, and give the space back to Windows."),
        epilog=_("Examples:\n"
                 "  wsldu                  terminal UI on /\n"
                 "  sudo wsldu ~           terminal UI on your home, seeing every file\n"
                 "  wsldu --web            same tool in your browser\n"
                 "  wsldu --report         text report (add --json for scripts)\n"
                 "  wsldu --diff ~         what grew since the last scan (--since 7d or 2026-12-01)\n"
                 "  wsldu --compact        compact the virtual disks (asks for confirmation)\n"
                 "  wsldu --compact --yes  silent compaction\n"
                 "  wsldu --compact --dry-run  show what compaction would do, change nothing\n"
                 "  wsldu --doctor         check the setup (output safe to paste in an issue)\n"
                 "  wsldu --install-task   one UAC prompt now, no prompt ever after\n"
                 "  wsldu --apply plan.json  review what an AI agent proposes to delete\n"
                 "  wsldu --update         update to the latest release"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("path", nargs="?", default="/", help=_("folder to analyse (default: /)"))
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--web", action="store_true", help=_("start the local web UI"))
    mode.add_argument("--report", action="store_true", help=_("print a report and exit"))
    mode.add_argument("--diff", action="store_true", help=_("scan, then show what grew since an earlier scan"))
    mode.add_argument("--rules", action="store_true", help=_("scan, show what your cleanup rules find and write a plan to review"))
    mode.add_argument("--trash", action="store_true", help=_("list what is in the trash"))
    mode.add_argument("--restore", metavar="ID", help=_("put a trash item back where it was"))
    mode.add_argument("--empty-trash", action="store_true", help=_("delete for good everything in the trash (asks first)"))
    mode.add_argument("--clear-history", action="store_true", help=_("delete the scan history and the cached scans"))
    mode.add_argument("--compact", action="store_true",
                      help=_("fstrim + compact the WSL / Docker Desktop virtual disks on Windows"))
    mode.add_argument("--estimate", metavar="DISTRO",
                      help=_("measure what compaction would give back for another distro (starts it if it is stopped)"))
    mode.add_argument("--alert", metavar="GB|off",
                      help=_("Windows notification when less than GB are free (a scheduled task, never compacts); off removes it"))
    mode.add_argument("--doctor", action="store_true", help=_("check the setup; user names are masked in the output"))
    mode.add_argument("--install-task", action="store_true",
                      help=_("install the Windows scheduled task used for prompt-free silent compaction"))
    mode.add_argument("--uninstall-task", action="store_true", help=_("remove that scheduled task"))
    mode.add_argument("--apply", metavar="PLAN", help=_("review a cleanup plan (e.g. written by an AI agent) item by item"))
    mode.add_argument("--update", action="store_true", help=_("update wsldu to the latest GitHub release"))
    mode.add_argument("--check-update", action="store_true", help=_("only check whether a new version exists"))
    mode.add_argument("--mcp", action="store_true",
                      help=_("MCP server for AI agents on stdin/stdout: it reads and proposes a plan, never deletes"))
    mode.add_argument("--install-skill", action="store_true",
                      help=_("install the AI agent skill (Claude Code: ~/.claude/skills/wsldu)"))
    p.add_argument("-y", "--yes", action="store_true",
                   help=_("with --compact: silent mode, no confirmation and hidden window"))
    p.add_argument("--disk", action="append", metavar="NAME",
                   help=_("with --compact: only this distro name or .vhdx path (repeatable)"))
    p.add_argument("--dry-run", action="store_true",
                   help=_("with --compact: show what would happen and change nothing"))
    p.add_argument("--json", action="store_true", help=_("with --report, --diff or --doctor: JSON output"))
    p.add_argument("--since", metavar="WHEN",
                   help=_("with --diff: compare with the scan of that date (2026-12-01) or age (7d)"))
    p.add_argument("--no-history", action="store_true", help=_("do not record or read the scan history and the cached scans"))
    p.add_argument("--scan", metavar="PATH", help=_("with --report: also scan PATH (folders, big files, regenerable)"))
    p.add_argument("--plan", metavar="PLAN", help=_("with --web: open a cleanup plan for review"))
    p.add_argument("--host", default="127.0.0.1", help=_("with --web: address to bind (default: 127.0.0.1)"))
    p.add_argument("--port", type=int, default=8765, help=_("with --web: port (default: 8765, 0 = random)"))
    p.add_argument("--no-browser", action="store_true", help=_("with --web: do not open the browser"))
    p.add_argument("--lang", metavar="CODE",
                   help=_("interface language: {codes} (default: auto)", codes=", ".join(i18n.available())))
    p.add_argument("--list-langs", action="store_true", help=_("list the available languages and where to add yours"))
    p.add_argument("-V", "--version", action="version", version=f"wsldu {__version__}")
    return p


def _windows_or_exit():
    if not core.is_wsl():
        sys.exit("wsldu: " + _("this command only works inside WSL."))
    info = core.windows_info()
    if info.get("error"):
        sys.exit("wsldu: " + info["error"])
    return info


def print_plan(plan):
    print(_("Dry run: nothing is stopped, written or trimmed."))
    print("\n" + _("Virtual disks:"))
    for d in plan["disks"]:
        gain = _("about {rec} to reclaim", rec=core.human(d["reclaimable"])) if d.get("reclaimable") is not None \
            else _("gain unknown: the distro is stopped (`wsldu --estimate {name}` starts it to measure it)", name=d["name"]) \
            if d.get("state") == "stopped" else _("gain unknown")
        print(f"  {core.human(d['size']):>10}  {d['name']:<30} {d['win']}\n{'':>14}{gain}")
    print("\n" + _("Method: {m}", m=plan["method"]))
    print(_("WSL will be stopped: every distro, terminal, editor session and container."))
    print(_("Docker Desktop will be closed and restarted.") if plan["docker"] else _("Docker Desktop is not running."))
    print({"none": _("Prompt: none (scheduled task)."),
           "uac": _("Prompt: one UAC prompt, then no question."),
           "uac+confirm": _("Prompt: one UAC prompt, then a confirmation in a PowerShell window.")}[plan["prompt"]])
    print(_("Back up important data first: the virtual disk files are modified."))


def cmd_doctor(args):
    from . import doctor
    res = doctor.checks()
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        doctor.print_checks(res)
    sys.exit(1 if any(c["status"] == doctor.ERROR for c in res) else 0)


def cmd_compact(args):
    info = _windows_or_exit()
    disks = core.select_disks(info, args.disk)
    if not disks:
        sys.exit("wsldu: " + _("No virtual disk found."))
    paths = [d["win"] for d in disks] if args.disk else None
    if args.dry_run:
        return print_plan(core.compact_plan(info, paths=paths, silent=args.yes))
    print(_("Virtual disks:"))
    for d in disks:
        print(f"  {core.human(d['size']):>10}  {d['name']:<30} {d['win']}")
    if not args.yes:
        print("\n" + _("WSL (and this terminal) will be stopped during the compaction."))
        print(_("Back up important data first: the virtual disk files are modified."))
    print("\n$ fstrim -av", flush=True)
    ok, msg = core.compact(info, paths=paths, silent=args.yes)
    print(("" if ok else "wsldu: ") + msg)
    sys.exit(0 if ok else 1)


def cmd_diff(args, root, since):
    from . import history
    if not history.enabled():
        sys.exit("wsldu: " + _("The scan history is disabled."))
    sc = core.Scanner(root)
    if not args.json:
        print(_("Scanning {path}…", path=root), file=sys.stderr, flush=True)
    sc.run()
    res = history.changes(sc, since=since)
    history.save(sc)
    if args.json:
        print(json.dumps(dict(root=root, size=sc.root.size, unreadable=sc.errors, **res), indent=2, ensure_ascii=True))
    elif res.get("error"):
        sys.exit("wsldu: " + res["error"])
    elif res["since"] is None:
        print(_("First scan of this folder: run it again later to see what grew."))
    else:
        print(_("{size} since {date}", size=history.signed(res["total"]), date=history.fmt_time(res["since"])) + "\n")
        for it in res["items"][:40]:
            tag = {"new": "  " + _("(new)"), "gone": "  " + _("(gone)")}.get(it["kind"], "")
            path = it["path"].encode("utf-8", "replace").decode()
            print(f"  {history.signed(it['delta']):>11}  {path}{tag}")
        if not res["items"]:
            print("  " + _("No folder changed by {size} or more.", size=core.human(history.MIN_DIR)))
    if res.get("error"):
        sys.exit(1)


def cmd_rules(root):
    from . import rules
    try:
        rules.rules()
        print(_("Scanning {path}…", path=root), file=sys.stderr, flush=True)
        sc = core.Scanner(root)
        sc.run()
        found = rules.find(sc)
    except ValueError as ex:
        sys.exit("wsldu: " + str(ex))
    for rule, its in found:
        print(f"  {core.human(sum(i['size'] for i in its)):>10}  {len(its):>4}  {rules.why(rule)}  [{rule['match']}]")
    path = rules.write_plan(found)
    if path:
        print("\n" + _("Nothing was deleted. Plan to review: wsldu --apply {path}", path=path))
    else:
        print(_("No rule matches anything."))


def cmd_trash(args):
    from . import trash
    if args.restore:
        ok, msg = trash.restore(args.restore, interactive=True)
        print(msg)
        sys.exit(0 if ok else 1)
    its = trash.items()
    for it in its:
        when = _("purged on {date}", date=time.strftime("%Y-%m-%d", time.localtime(it["purge"]))) if it["purge"] else ""
        print(f"  {it['id']}  {core.human(it['size']):>10}  {it['path'].encode('utf-8', 'replace').decode()}  {when}")
    total = core.human(sum(i["size"] for i in its))
    print(_("{n} item(s) in the trash, {size} still used on the disk.", n=len(its), size=total))
    if args.empty_trash and its:
        if not sys.stdin.isatty():
            sys.exit("wsldu: " + _("--empty-trash needs a human at a terminal."))
        if input(_("Delete all of it for good? Type y to confirm: ")).strip().lower() not in _("y|yes").split("|"):
            return
        ok, freed, msg = trash.purge(interactive=True)
        print(_("{size} freed inside Linux.", size=core.human(freed)) + ("" if ok else "\n" + msg))
        sys.exit(0 if ok else 1)


def install_skill():
    import pkgutil
    text = pkgutil.get_data("wsldu", "skill/SKILL.md")
    dest = os.path.join(core.HOME, ".claude", "skills", "wsldu")
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "SKILL.md"), "wb") as f:
        f.write(text)
    print(_("Skill installed: {path}", path=os.path.join(dest, "SKILL.md")))
    print(_("Other agents (Codex, Gemini, Cursor...): point them to that file or paste it in AGENTS.md."))


def _update_notice():
    from . import update
    latest = update.notice()
    if latest:
        print(update.notice_text(latest), file=sys.stderr)


def main(argv=None):
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang")
    known, _rest = pre.parse_known_args(argv)
    i18n.detect(known.lang)
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.dry_run and not args.compact:
        parser.error(_("--dry-run only works with --compact"))
    since = None
    if args.since:
        from . import history
        if not args.diff:
            parser.error(_("--since only works with --diff"))
        try:
            since = history.parse_since(args.since)
        except (ValueError, OverflowError):
            parser.error(_("--since expects a date (2026-12-01) or a number of days (7d)"))
    if args.no_history:
        os.environ["WSLDU_NO_HISTORY"] = "1"

    if args.list_langs:
        for code, name in i18n.available().items():
            print(f"  {code:<8} {name}")
        print("\n" + _("Add or fix a language: copy a file from {src} to {dst}/<code>.json and translate the values.",
                        src="https://github.com/koffijoel/wsldu/tree/main/wsldu/locales", dst=i18n.user_dir()))
        return
    if args.update or args.check_update:
        from . import update
        ok, msg = update.self_update(check_only=args.check_update)
        print(msg)
        sys.exit(0 if ok else 1)
    if args.trash or args.restore or args.empty_trash:
        return cmd_trash(args)
    if args.clear_history:
        from . import cache, history
        cache.clear()
        print(_("{n} snapshot(s) deleted.", n=history.clear()))
        return
    if args.mcp:
        from . import mcp
        return mcp.serve()
    if args.install_skill:
        return install_skill()
    if args.apply:
        from . import plan
        try:
            plan.apply_cli(args.apply)
        except (OSError, ValueError) as ex:
            sys.exit("wsldu: " + str(ex))
        return
    if args.report:
        data = core.report_data(scan=os.path.abspath(os.path.expanduser(args.scan)) if args.scan else None)
        if args.json:
            print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        else:
            core.print_report(data)
            _update_notice()
        return
    if args.doctor:
        return cmd_doctor(args)
    if args.compact:
        return cmd_compact(args)
    if args.alert:
        if args.alert != "off" and not (args.alert.isdigit() and int(args.alert)):
            parser.error(_("The threshold is a number of GB, or off."))
        ok, msg = core.set_alert(_windows_or_exit(), 0 if args.alert == "off" else int(args.alert))
        print(("" if ok else "wsldu: ") + msg)
        sys.exit(0 if ok else 1)
    if args.estimate:
        ok, msg = core.estimate(_windows_or_exit(), args.estimate)
        print(("" if ok else "wsldu: ") + msg)
        sys.exit(0 if ok else 1)
    if args.install_task or args.uninstall_task:
        info = _windows_or_exit()
        ok, msg = (core.install_task if args.install_task else core.uninstall_task)(info)
        print(msg)
        sys.exit(0 if ok else 1)

    if re.match(r"[A-Za-z]:[\\/]", args.path) and core.is_wsl():             # typed in a Windows terminal
        args.path = core.wslpath(args.path) or args.path
    root = os.path.abspath(os.path.expanduser(args.path))
    if not os.path.isdir(root):
        sys.exit("wsldu: " + _("{path} is not a folder", path=root))
    if args.diff:
        return cmd_diff(args, root, since)
    if args.rules:
        return cmd_rules(root)
    if args.web:
        from . import web
        if args.plan:
            from . import plan
            try:
                plan.load(args.plan)
            except (OSError, ValueError) as ex:
                sys.exit("wsldu: " + str(ex))
        web.serve(root, host=args.host, port=args.port, browser=not args.no_browser,
                  plan=os.path.abspath(args.plan) if args.plan else None)
        return
    if not sys.stdout.isatty():
        sys.exit("wsldu: " + _("the terminal UI needs a terminal; try --report or --web."))
    from . import tui, update
    try:
        update.offer()
    except (EOFError, KeyboardInterrupt):
        print()
        return
    tui.run(root)


if __name__ == "__main__":
    main()
