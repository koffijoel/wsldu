"""Check the translation files in wsldu/locales/, or start a new one.

    python3 tools/i18n_check.py                 # report every language (missing / unused / broken entries)
    python3 tools/i18n_check.py fr              # one language; exit code 1 if anything is missing or broken
    python3 tools/i18n_check.py --new de Deutsch German
                                                # create wsldu/locales/de.json with every string to translate
    python3 tools/i18n_check.py --update de     # add the strings that are missing in de.json (empty values)

Keys are the English texts used in the code. Values must keep the {placeholders} of the key.
An empty value means "not translated yet": wsldu shows the English text instead.
"""
import ast
import json
import os
import re
import string
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALES = os.path.join(ROOT, "wsldu", "locales")
sys.path.insert(0, ROOT)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def py_strings():
    """Every _("...") in the package, plus the tables translated at display time."""
    found = set()
    pkg = os.path.join(ROOT, "wsldu")
    for name in os.listdir(pkg):
        if not name.endswith(".py"):
            continue
        tree = ast.parse(read(os.path.join(pkg, name)))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_" and node.args \
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                found.add(node.args[0].value)
    from wsldu import core, tui
    found.update(tui.TABS)
    found.update(tui.HELP.values())
    found.update(core.DOCKER_KINDS.values())
    found.update(("Images", "Containers", "Local Volumes", "Build Cache"))
    for it in cleanup_labels():
        found.add(it["label"])
        if it.get("warn"):
            found.add(it["warn"])
    return found


def cleanup_labels():
    """cleanup_items and podman_items only list what exists on this machine: read every label from the source."""
    src = read(os.path.join(ROOT, "wsldu", "core.py"))
    start, end = src.index("def podman_items"), src.index("def measure_cleanup")
    out = []
    for node in ast.walk(ast.parse(src[start:end])):
        if isinstance(node, ast.Tuple) and node.elts and isinstance(node.elts[0], ast.Constant) \
                and isinstance(node.elts[0].value, str):
            vals = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            out.append(dict(label=vals[0], warn=vals[-1] if len(node.elts) >= 4 else ""))
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "dict":
            kw = {k.arg: k.value.value for k in node.keywords if isinstance(k.value, ast.Constant)}
            if "label" in kw:
                out.append(dict(label=kw["label"], warn=kw.get("warn", "")))
    keep = ("/tmp (files not accessed for 7 days)", "/var/tmp (files older than 7 days)", "~/.cache (total)")
    return [o for o in out if not o["label"].startswith(("~/", "/", "rm ", "find ")) or o["label"] in keep]


def ps_strings():
    """Messages of the PowerShell compaction script: (T '...')."""
    src = read(os.path.join(ROOT, "wsldu", "core.py"))
    return {m.replace("''", "'") for m in re.findall(r"\(T '((?:[^']|'')*)'\)", src)}


def js_strings():
    page = read(os.path.join(ROOT, "wsldu", "static", "index.html"))
    found = set(re.findall(r'\bt\("((?:[^"\\]|\\.)*)"', page))
    found.update(re.findall(r'\["\w+", "([^"]+)"\]', page))          # TABS
    found.update(re.findall(r'"build-cache": "([^"]+)"', page))
    return {s.encode().decode("unicode_escape").encode("latin-1").decode("utf-8") for s in found}


def all_strings():
    return {s for s in py_strings() | js_strings() | ps_strings() if s.strip()}


def fields(s):
    try:
        return sorted(f for _, f, _, _ in string.Formatter().parse(s) if f is not None and f != "")
    except ValueError:
        return None


def load(code):
    path = os.path.join(LOCALES, code + ".json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(code, data):
    meta = data.pop("_meta", {})
    ordered = {"_meta": meta}
    ordered.update(data)
    with open(os.path.join(LOCALES, code + ".json"), "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=2)
        f.write("\n")


def check(code, strings=None):
    """(missing, unused, broken) for one language. English needs no strings."""
    strings = strings or all_strings()
    data = load(code)
    if code == "en":
        return [], [], []
    table = {k: v for k, v in data.items() if k != "_meta"}
    missing = sorted(s for s in strings if not table.get(s))
    unused = sorted(set(table) - strings)
    broken = sorted(k for k, v in table.items() if v and fields(k) != fields(v))
    return missing, unused, broken


def codes():
    return sorted(n[:-5] for n in os.listdir(LOCALES) if n.endswith(".json"))


def main(argv):
    strings = all_strings()
    if argv[:1] == ["--new"] and len(argv) >= 3:
        code, name = argv[1], argv[2]
        if os.path.exists(os.path.join(LOCALES, code + ".json")):
            sys.exit(f"{code}.json already exists: use --update {code}")
        save(code, {"_meta": {"name": name, "english_name": argv[3] if len(argv) > 3 else name, "authors": []},
                    **{s: "" for s in sorted(strings)}})
        print(f"Created wsldu/locales/{code}.json with {len(strings)} strings to translate.")
        return 0
    if argv[:1] == ["--update"] and len(argv) == 2:
        data = load(argv[1])
        added = [s for s in sorted(strings) if s not in data]
        data.update({s: "" for s in added})
        save(argv[1], data)
        print(f"Added {len(added)} empty entries to {argv[1]}.json.")
        return 0
    failed = False
    for code in (argv or codes()):
        missing, unused, broken = check(code, strings)
        total = len(strings)
        done = total - len(missing) if code != "en" else total
        print(f"{code:<8} {done}/{total} translated" + (f", {len(broken)} broken" if broken else "")
              + (f", {len(unused)} unused" if unused else ""))
        for s in broken:
            print(f"   broken placeholders: {s!r}")
        if argv:
            for s in missing:
                print(f"   missing: {s!r}")
            for s in unused:
                print(f"   unused: {s!r}")
        failed |= bool(broken) or (bool(argv) and bool(missing))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
