"""Build dist/wsldu-windows.zip (launcher + wsldu.pyz), or the Scoop manifest bucket/wsldu.json of a published zip.

    python3 tools/build_pyz.py && python3 tools/build_windows.py
    python3 tools/build_windows.py --manifest dist/wsldu-windows.zip

Both are run by the release workflow, which commits the manifest: never commit it by hand, its hash is the one of the published zip.
"""
import hashlib
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "https://github.com/koffijoel/wsldu"


def version():
    with open(os.path.join(ROOT, "wsldu", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__ = "(.+?)"', f.read()).group(1)


def build(dist=None):
    dist = dist or os.path.join(ROOT, "dist")
    target = os.path.join(dist, "wsldu-windows.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(ROOT, "windows", "wsldu.cmd"), "wsldu.cmd")
        z.write(os.path.join(dist, "wsldu.pyz"), "wsldu.pyz")
        z.write(os.path.join(ROOT, "LICENSE"), "LICENSE")
    return target


def manifest(archive):
    with open(archive, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    return {
        "version": version(),
        "description": "Find what fills your WSL disk, clean it up, and give the space back to Windows (compact ext4.vhdx).",
        "homepage": "https://koffijoel.github.io/wsldu/",
        "license": "MIT",
        "notes": ["wsldu runs inside your default WSL 2 distribution, which needs python3.",
                  "Another distribution: set WSLDU_DISTRO to its name."],
        "url": f"{REPO}/releases/download/v{version()}/wsldu-windows.zip",
        "hash": digest,
        "bin": "wsldu.cmd",
        "checkver": {"github": REPO},
        "autoupdate": {"url": REPO + "/releases/download/v$version/wsldu-windows.zip"},
    }


if __name__ == "__main__":
    if sys.argv[1:2] != ["--manifest"]:
        sys.exit(print(build()))
    path = sys.argv[2]
    out = os.path.join(ROOT, "bucket", "wsldu.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(json.dumps(manifest(path), indent=4) + "\n")
    print(out)
