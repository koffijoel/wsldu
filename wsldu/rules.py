"""Cleanup rules and the never-suggest list, in config.json (see settings.py).

{"rules": [{"name": "Forgotten node_modules", "match": "node_modules", "days": 60, "min_mb": 0, "on": true}],
 "never": ["~/projects/shop"]}

match: a name (node_modules, *.iso) or, with a "/", a full path (~/Downloads/*). days: nothing inside was modified for that long.
A rule never deletes anything: it writes a plan (plan.py) that a human reviews. The never list hides paths from every suggestion
and refuses them in every plan, also those written by AI agents. It does not stop the user from deleting by hand in the explorer.
"""
import fnmatch
import json
import os
import time

from . import core, settings
from .i18n import _

MAX_ITEMS = 500
MAX_RULES = 50


def defaults():
    return [dict(name=_("Forgotten node_modules"), match="node_modules", days=60, min_mb=0, on=True),
            dict(name=_("Old build folders"), match="target", days=30, min_mb=500, on=True),
            dict(name=_("Old downloads"), match="~/Downloads/*", days=90, min_mb=0, on=False)]


def clean_rule(raw):
    """Validated copy of a rule, or ValueError."""
    if not isinstance(raw, dict):
        raise ValueError(_("Invalid rule."))
    match = str(raw.get("match") or "").strip()
    try:
        days, min_mb = int(raw.get("days") or 0), int(raw.get("min_mb") or 0)
    except (TypeError, ValueError) as ex:
        raise ValueError(_("Invalid rule.")) from ex
    if not match.strip("*?./~ ") or len(match) > 500:
        raise ValueError(_("This pattern matches too much: {match}", match=match or '""'))
    if not (0 <= days <= 3650 and 0 <= min_mb <= 10 ** 7) or not (days or min_mb):
        raise ValueError(_("A rule needs an age or a size."))
    return dict(name=str(raw.get("name") or match).strip()[:80], match=match, days=days, min_mb=min_mb, on=raw.get("on") is not False)


def rules():
    raw = settings.load().get("rules")
    if raw is None:
        return defaults()
    if not isinstance(raw, list):
        raise ValueError(_("Invalid rule."))
    return [clean_rule(r) for r in raw[:MAX_RULES]]


def set_rules(raw):
    if not isinstance(raw, list) or len(raw) > MAX_RULES:
        raise ValueError(_("Invalid rule."))
    settings.save(rules=[clean_rule(r) for r in raw])


# ---------------------------------------------------------------- never suggest


def never():
    raw = settings.load().get("never", [])
    if not isinstance(raw, list) or not all(isinstance(p, str) and p.strip() for p in raw):
        raise ValueError(_("{path} cannot be read: {err}", path=settings.path(), err="never"))
    return raw


def set_never(paths):
    out = []
    for p in paths if isinstance(paths, list) else [None]:
        p = str(p or "").strip().rstrip("/")
        if not p.startswith(("/", "~/")):
            raise ValueError(_("Give a full path, starting with / or ~/."))
        if p not in out:
            out.append(p)
    settings.save(never=out)


def _forms(path):
    """With and without symbolic links followed."""
    p = os.path.abspath(core.expand(path))
    return {p, os.path.realpath(p)}


class Never:
    """The list, read once, to test many paths."""

    def __init__(self):
        self.error = ""
        try:
            self.paths = {f for p in never() for f in _forms(p)}
        except ValueError as ex:
            self.paths, self.error = set(), str(ex)

    def problem(self, path):
        """Why path must not be suggested, or "". It is excluded, inside an excluded folder, or contains one."""
        if self.error:
            return self.error                                # unknown list: nothing is suggested
        if self.paths:
            for mine in _forms(path):
                for p in self.paths:
                    if (mine + "/").startswith(p.rstrip("/") + "/") or (p + "/").startswith(mine.rstrip("/") + "/"):
                        return _("in your never-suggest list")
        return ""


# ---------------------------------------------------------------- match


def untouched(path, cutoff):
    """True when nothing in path was modified after cutoff. Reads the real disk, stops at the first recent file."""
    try:
        if os.lstat(path).st_mtime > cutoff:
            return False
        stack = [path] if os.path.isdir(path) and not os.path.islink(path) else []
        while stack:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    if e.stat(follow_symlinks=False).st_mtime > cutoff:
                        return False
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
    except OSError:
        return False                                         # cannot tell: do not suggest
    return True


def _matches(rule, node, path):
    pattern = rule["match"]
    if "/" in pattern:
        return fnmatch.fnmatchcase(path, core.expand(pattern).rstrip("/"))
    # target, venv...: only when the scan proved what they are (Cargo.toml next to it, pyvenv.cfg inside)
    return fnmatch.fnmatchcase(node.name, pattern) and (not node.is_dir or node.name not in core.REGEN_NAMES or node.regen)


def find(sc, only=None):
    """[(rule, [dict(path, size)])] of the enabled rules, on a finished scan. A path belongs to the first rule that takes it."""
    wanted = [r for r in (rules() if only is None else only) if r["on"]]
    found = [(r, []) for r in wanted]
    shield, now, total = Never(), time.time(), 0
    if shield.error:
        raise ValueError(shield.error)
    stack = [(c, os.path.join(sc.root_path, c.name)) for c in sc.root.children] if wanted else []
    while stack and total < MAX_ITEMS:
        node, path = stack.pop()
        hit = None
        for rule, items in found:
            if node.size >= rule["min_mb"] << 20 and _matches(rule, node, path) and not core.is_protected(path) \
                    and not shield.problem(path) and (not rule["days"] or untouched(path, now - rule["days"] * 86400)):
                hit = items
                break
        if hit is not None:
            hit.append(dict(path=path, size=node.size))
            total += 1
        elif node.is_dir:
            stack += [(c, os.path.join(path, c.name)) for c in node.children]
    for _rule, items in found:
        items.sort(key=lambda i: -i["size"])
    return found


def why(rule):
    parts = [rule["name"]]
    if rule["days"]:
        parts.append(_("untouched for {n} days", n=rule["days"]))
    if rule["min_mb"]:
        parts.append(_("{size} or more", size=core.human(rule["min_mb"] << 20)))
    return ", ".join(parts)


def plan_file():
    return os.path.join(core.HOME, "wsldu-rules-plan.json")


def write_plan(found):
    """Write the plan to review. Returns its path, or None when nothing matches."""
    items = [dict(type="path", path=i["path"], reason=why(rule)) for rule, its in found for i in its]
    if not items:
        return None
    data = dict(wsldu_plan=1, author="wsldu", summary=_("Found by your cleanup rules"), items=items)
    core.write_private(plan_file(), json.dumps(data, indent=2).encode())
    return plan_file()
