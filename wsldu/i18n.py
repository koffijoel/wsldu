"""Translations, loaded from JSON files: one file per language, keys are the English source texts.

    wsldu/locales/<code>.json               shipped with wsldu (send a pull request to add yours)
    ~/.config/wsldu/locales/<code>.json      your own language or corrections, no pull request needed

A file looks like {"_meta": {"name": "Deutsch", "english_name": "German"}, "Delete": "Löschen", ...}.
Missing or empty entries fall back to English. Codes are BCP 47 style: "de", "pt-BR", "zh-Hans".

Language resolution: --lang > WSLDU_LANG > LC_ALL > LC_MESSAGES > LANG; when the Linux locale is
C/POSIX (the WSL default), the Windows display language is used. "pt_BR.UTF-8" matches "pt-BR",
then "pt"; anything unknown falls back to English.
"""
import json
import os
import re
import subprocess
from importlib import resources

SOURCE = "en"
LANG = SOURCE
_TABLE = {}
_cache = {}


def user_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "wsldu", "locales")


def _norm(code):
    return (code or "").split(".")[0].split("@")[0].replace("_", "-").strip().lower()


class _ZipEntry:
    """A locale file inside wsldu.pyz, for Pythons whose importlib.resources cannot list zip folders."""

    def __init__(self, name):
        self.name = name.rsplit("/", 1)[-1]
        self._name = name

    def read_text(self, encoding="utf-8"):
        import pkgutil
        return pkgutil.get_data("wsldu", self._name.split("/", 1)[1]).decode(encoding)


def _builtin_files():
    """{code: file} of the locales shipped in the package (works from a folder, a wheel or wsldu.pyz)."""
    try:
        folder = resources.files("wsldu").joinpath("locales")
        found = {f.name[:-5]: f for f in folder.iterdir() if f.name.endswith(".json")}
        if found:
            return found
    except (OSError, ModuleNotFoundError, AttributeError, NotADirectoryError):
        pass
    import zipfile
    from . import __spec__ as spec
    archive = getattr(spec.loader, "archive", None)
    if archive and zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            return {n.rsplit("/", 1)[-1][:-5]: _ZipEntry(n) for n in z.namelist()
                    if n.startswith("wsldu/locales/") and n.endswith(".json")}
    return {}


def _user_files():
    d = user_dir()
    try:
        return {n[:-5]: os.path.join(d, n) for n in os.listdir(d) if n.endswith(".json")}
    except OSError:
        return {}


def _read(src):
    try:
        if hasattr(src, "read_text"):
            text = src.read_text(encoding="utf-8")
        else:
            with open(src, encoding="utf-8") as f:
                text = f.read()
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def available():
    """{code: native name} of every language found (shipped + user), English included."""
    langs = {}
    for files in (_builtin_files(), _user_files()):
        for code, src in files.items():
            meta = _read(src).get("_meta")
            name = meta.get("name") if isinstance(meta, dict) else None
            langs[code] = name if isinstance(name, str) and name else langs.get(code) or code
    langs.setdefault(SOURCE, "English")
    return dict(sorted(langs.items(), key=lambda kv: (kv[0] != SOURCE, kv[1].lower())))


# Country shown next to a language when its file does not say ("flag" in _meta, a name of static/flags).
FLAGS = dict(en="gb", fr="fr", zh="cn", hi="in", es="es", ar="sa", bn="bd", pt="br", ru="ru", ur="pk", id="id", de="de")
RTL = ("ar", "ur", "fa", "he")


def details():
    """For the language menu of the web UI: [{code, name, english, flag}]. The flag is a data: URI, or ""."""
    import base64
    import pkgutil
    metas = {}
    for files in (_builtin_files(), _user_files()):
        for code, src in files.items():
            meta = _read(src).get("_meta")
            metas.setdefault(code, {}).update(meta if isinstance(meta, dict) else {})
    out = []
    for code, name in available().items():
        meta = metas.get(code, {})
        flag = str(meta.get("flag") or FLAGS.get(code.split("-")[0].lower(), ""))
        svg = None
        if re.fullmatch(r"[a-z]{2}", flag):
            try:
                svg = pkgutil.get_data("wsldu", f"static/flags/{flag}.svg")
            except OSError:
                pass
        out.append(dict(code=code, name=name, english=str(meta.get("english_name") or ""),
                        flag="data:image/svg+xml;base64," + base64.b64encode(svg).decode() if svg else ""))
    return out


def load(code):
    """Merged table of a language: shipped file, then the user's file on top."""
    if code in _cache:
        return _cache[code]
    table = {}
    for files in (_builtin_files(), _user_files()):
        src = next((s for c, s in files.items() if c.lower() == code.lower()), None)
        if src is not None:
            table.update({k: v for k, v in _read(src).items() if k != "_meta" and isinstance(v, str) and v})
    _cache[code] = table
    return table


def resolve(value):
    """Best available code for a locale string, or English."""
    wanted = _norm(value)
    if not wanted:
        return SOURCE
    codes = {c.lower(): c for c in available()}
    if wanted in codes:
        return codes[wanted]
    base = wanted.split("-")[0]
    if base in codes:
        return codes[base]
    return next((c for low, c in codes.items() if low.split("-")[0] == base), SOURCE)


def _windows_lang():
    try:
        out = subprocess.run(
            ["reg.exe", "query", r"HKCU\Control Panel\International", "/v", "LocaleName"],
            capture_output=True, timeout=3, stdin=subprocess.DEVNULL).stdout.decode("ascii", "ignore")
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        if "LocaleName" in line:
            return line.split()[-1]
    return None


def detect(explicit=None):
    """Pick the UI language and store it in LANG."""
    value = explicit or os.environ.get("WSLDU_LANG")
    if not value:
        for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
            v = os.environ.get(var)
            if v:
                value = v
                break
    if not value or _norm(value) in ("c", "posix"):
        value = _windows_lang() or value or SOURCE
    set_lang(value)
    return LANG


def set_lang(value):
    global LANG, _TABLE
    LANG = resolve(value)
    _TABLE = {} if LANG == SOURCE else load(LANG)


def _(text, **kw):
    """Translate an English source string, then apply str.format(**kw)."""
    text = _TABLE.get(text, text)
    return text.format(**kw) if kw else text


def table():
    """Translation table of the current language (sent to the web UI)."""
    return _TABLE
