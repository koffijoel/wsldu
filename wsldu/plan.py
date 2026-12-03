"""Cleanup plans: an AI agent (or a script) proposes, a human validates.

An agent reads `wsldu --report --json --scan ~`, writes a plan file, and the user reviews it with
`wsldu --apply plan.json` (terminal, item by item) or `wsldu --web --plan plan.json` (checkboxes).
There is deliberately no non-interactive way to apply a plan.

Plan format (JSON):
{
  "wsldu_plan": 1,
  "author": "Claude Code",                       # who proposed it
  "summary": "Free ~14 GB: old node_modules and Docker leftovers",
  "items": [
    {"type": "path", "path": "/home/me/old-app/node_modules", "reason": "untouched for 400 days"},
    {"type": "cleanup", "id": "pip-cache", "reason": "pip cache, rebuilt on demand"},
    {"type": "docker", "kind": "image", "id": "4f2a9c1e7b3d", "reason": "dangling image"}
  ]
}
"""
import json
import os
import sys

from . import core, rules, trash
from .core import human
from .i18n import _

VERSION = 1


def load(path):
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if not isinstance(plan, dict) or plan.get("wsldu_plan") != VERSION or not isinstance(plan.get("items"), list):
        raise ValueError(_("{path} is not a wsldu plan (expected \"wsldu_plan\": 1 and an \"items\" list).",
                           path=path))
    return plan


def resolve(plan, docker=None, cleanup=None):
    """Validate every item against the current machine. Adds: n, label, size, cmd, ok, problem."""
    docker = docker or core.Docker()
    if docker.available and not docker.loaded and any(not isinstance(r, dict) or r.get("type") != "path" for r in plan["items"]):
        docker.load()
    cleanup = cleanup if cleanup is not None else core.cleanup_items(docker)
    by_id = {c["id"]: c for c in cleanup}
    shield = rules.Never()
    out = []
    for n, raw in enumerate(plan["items"]):
        it = dict(n=n, type=raw.get("type"), reason=str(raw.get("reason") or ""), ok=True, problem="",
                  size=None, cmd="", label="")
        kind = it["type"]
        if kind == "path":
            p = os.path.abspath(os.path.expanduser(str(raw.get("path") or "")))
            it.update(path=p, label=p)
            if core.is_protected(p):
                it.update(ok=False, problem=_("protected system path"))
            elif not os.path.lexists(p):
                it.update(ok=False, problem=_("does not exist anymore"))
            elif shield.problem(p):
                it.update(ok=False, problem=shield.problem(p))
            else:
                it["size"] = core.du([p])
        elif kind == "cleanup":
            c = by_id.get(raw.get("id"))
            if not c or not c.get("cmd") or c.get("info_only"):
                it.update(ok=False, problem=_("unknown cleanup id, or nothing to clean on this machine"), label=str(raw.get("id")))
            else:
                if c.get("measure") and c.get("size") is None:
                    c["size"] = core.du(c["paths"])
                it.update(id=c["id"], label=_(c["label"]), cmd=c["cmd"], size=c.get("size"), root=c.get("root"))
        elif kind == "docker":
            try:
                cmd = core.Docker.delete_cmd(raw.get("kind"), raw.get("id"))
            except ValueError:
                it.update(ok=False, problem=_("invalid Docker object"), label=str(raw.get("id")))
            else:
                match = next((d for d in docker.items if d["kind"] == raw.get("kind")
                              and (raw.get("kind") == "build-cache" or d["id"].startswith(str(raw.get("id"))))), None)
                it.update(kind=raw.get("kind"), id=raw.get("id"), cmd=cmd,
                          label=match["label"] if match else str(raw.get("id")),
                          size=match["size"] if match else None)
                if docker.available and not docker.error and not match:
                    it.update(ok=False, problem=_("not found in Docker"))
        else:
            it.update(ok=False, problem=_("unknown item type"), label=str(kind))
        out.append(it)
    return out, cleanup


def execute(item, cleanup, interactive=False):
    """Run one resolved, validated item. Returns (ok, message)."""
    if not item["ok"]:
        return False, item["problem"]
    paths = [item["path"]] if item["type"] == "path" else []
    if item["type"] == "cleanup":
        paths = next(c["paths"] for c in cleanup if c["id"] == item["id"])
    shield = rules.Never()                                    # the list may have changed since the plan was opened
    for p in paths:
        if shield.problem(p):
            return False, shield.problem(p)
    if item["type"] == "path":
        ok, msg, item["trashed"] = trash.remove(item["path"], item["size"], interactive=interactive)
        return ok, msg
    if item["type"] == "cleanup":
        c = next(c for c in cleanup if c["id"] == item["id"])
        rc, out = core.run_cleanup(c, interactive=interactive)
        return rc == 0, out
    rc, out = core.run(item["cmd"], interactive=interactive)
    return rc == 0, out


def apply_cli(path):
    """Interactive review in the terminal: y = do it, n = skip, a = all remaining, q = quit."""
    if not sys.stdin.isatty():
        sys.exit("wsldu: " + _("--apply needs a human at a terminal: a plan is never applied automatically."))
    plan = load(path)
    print(_("Plan: {summary}", summary=plan.get("summary") or os.path.basename(path)))
    if plan.get("author"):
        print(_("Proposed by: {author}", author=plan["author"]))
    print(_("Checking {n} item(s)…", n=len(plan["items"])), flush=True)
    items, cleanup = resolve(plan)
    total = sum(i["size"] or 0 for i in items if i["ok"])
    print(_("Up to {size} could be freed.", size=human(total)) + "\n")
    if trash.days():
        print(_("Files and folders go to the trash; cleanups and Docker objects are deleted for good.") + "\n")
    freed, kept, all_yes = 0, 0, False
    for it in items:
        head = f"[{it['n'] + 1}/{len(items)}] {human(it['size']) if it['size'] is not None else '—':>10}  {it['label']}"
        print(head)
        if it["reason"]:
            print("      " + _("why: {reason}", reason=it["reason"]))
        if it["cmd"]:
            print("      $ " + it["cmd"])
        if not it["ok"]:
            print("      " + _("skipped: {problem}", problem=it["problem"]) + "\n")
            continue
        if not all_yes:
            ans = input("      " + _("Apply? [y]es / [n]o / [a]ll remaining / [q]uit: ")).strip().lower()
            if ans in ("q", "quit"):
                break
            if ans in ("a", "all", "t", "tout"):
                all_yes = True
            elif ans not in ("y", "yes", "o", "oui"):
                print()
                continue
        ok, msg = execute(it, cleanup, interactive=True)
        if ok:
            if it.get("trashed"):
                kept += it["size"] or 0
            else:
                freed += it["size"] or 0
        print("      " + ("✓ " if ok else "✗ ") + (msg.splitlines()[-1] if msg else "") + "\n")
    if kept:
        print(_("{size} moved to the trash: the space is freed when it is emptied (`wsldu --empty-trash`).", size=human(kept)))
    print(_("Done: about {size} freed. Run `wsldu --compact` to give it back to Windows.", size=human(freed)))
