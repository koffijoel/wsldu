"""~/.config/wsldu/config.json: trash_days (trash.py), rules and never (rules.py). Written by the UIs, editable by hand."""
import json
import os

from . import core
from .i18n import _


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(core.HOME, ".config")
    return os.path.join(base, "wsldu", "config.json")


def load():
    """ValueError when the file exists but cannot be used: callers that protect something must not ignore that."""
    try:
        with open(path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as ex:
        raise ValueError(_("{path} cannot be read: {err}", path=path(), err=ex)) from ex
    if not isinstance(data, dict):
        raise ValueError(_("{path} cannot be read: {err}", path=path(), err="not a JSON object"))
    return data


def get(key, default, broken):
    """One value; `broken` when the file is damaged."""
    try:
        return load().get(key, default)
    except ValueError:
        return broken


def save(**changes):
    """A damaged file is never overwritten: load() raises first."""
    core.write_private(path(), json.dumps(dict(load(), **changes), indent=2, ensure_ascii=False).encode("utf-8", "surrogateescape"))
