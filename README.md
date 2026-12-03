<div align="center">

# wsldu

**Find what fills your WSL disk, clean it up, and actually give the space back to Windows.**

Terminal UI · local web UI · Docker aware · one-click VHDX compaction · AI-agent ready · zero dependencies

[![PyPI](https://img.shields.io/pypi/v/wsldu?color=0f7b6c)](https://pypi.org/project/wsldu/)
[![PyPI downloads](https://img.shields.io/pypi/dm/wsldu?label=pypi%20downloads)](https://pypistats.org/packages/wsldu)
[![Total PyPI downloads](https://img.shields.io/pepy/dt/wsldu?label=total%20pypi)](https://pepy.tech/projects/wsldu)
[![Release downloads](https://img.shields.io/github/downloads/koffijoel/wsldu/total?label=release%20downloads)](https://github.com/koffijoel/wsldu/releases)
[![Python](https://img.shields.io/pypi/pyversions/wsldu)](https://pypi.org/project/wsldu/)
[![Tests](https://github.com/koffijoel/wsldu/actions/workflows/release.yml/badge.svg)](https://github.com/koffijoel/wsldu/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/github/license/koffijoel/wsldu)](LICENSE)

[Website](https://koffijoel.github.io/wsldu/) · [Install](#install) · [Usage](#usage) · [Compaction](#giving-the-space-back-to-windows) · [AI mode](#ai-mode-the-agent-proposes-you-decide) · [Support](https://www.patreon.com/koffijoel) · [Français](README.fr.md)

<img src="docs/img/en-home.png" alt="wsldu web UI: overview" width="860">

</div>

---

## The story

My Windows `C:` drive was down to a few gigabytes. I opened WSL, found a pile of old
`node_modules`, Docker images and caches, deleted **tens of gigabytes** of them, and went back to Windows
expecting relief.

**Free space on C: had not moved. Not one byte.**

That is how WSL 2 works: every distribution lives in a virtual disk file,
`ext4.vhdx`, which **grows automatically but never shrinks**. Deleting files frees space *inside*
Linux; the file on Windows keeps its biggest size forever. Getting the space back means running
`fstrim`, shutting WSL down, and compacting the file from an **administrator** PowerShell with
`Optimize-VHD` (Windows Pro) or `diskpart` (Windows Home), after finding where the `.vhdx`
actually lives, including Docker Desktop's.

I did that by hand a few times, then wrote **wsldu** so that nobody has to again.

## What it does

| | |
|---|---|
| **Explorer** | WinDirStat-style size tree of any folder (does not cross into `/mnt/c`, handles hard links and bind mounts). |
| **Big files** | The 300 biggest files, one key or click to open or delete. |
| **Multi-select** | Tick (or shift+click) as many files, folders or Docker objects as you want, across folders, and delete them in one go. In the terminal: `space` to mark, `d` to delete. |
| **Regenerable** | `node_modules`, `.venv`, `target`, `__pycache__`, `.next`, `.gradle`... with their age. Ambiguous names are verified (`target` needs a `Cargo.toml`/`pom.xml`, `.venv` a `pyvenv.cfg`). |
| **Docker** | Images, containers, volumes and build cache, **mapped to the project folder** they belong to (compose labels, bind mounts, name guessing). |
| **Cleanup** | ~30 one-click cleanups with their size: apt, journald, pip, npm, yarn, pnpm, uv, cargo, go, maven, gradle, Playwright, HuggingFace, PyTorch, Keras, VS Code Server, Docker and Podman prune... Each shows the exact command and a warning when it matters. |
| **Virtual disks** | Every WSL and Docker Desktop `.vhdx`, its size on Windows, space used inside Linux, and **how much compaction will give back**. Compact in one click, interactively or silently. |
| **AI plan** | An AI agent proposes what to delete, **you approve item by item**. |

Everything runs locally. Twelve languages, auto-detected: English, French, Arabic, Bengali, Chinese, German, Hindi, Indonesian,
Portuguese, Russian, Spanish and Urdu. The ten after French are machine translations that no native speaker has reviewed yet: corrections
are welcome, and [any language can be added](#translations) with a single JSON file.

<table><tr>
<td><img src="docs/img/en-explorer.png" alt="Explorer"></td>
<td><img src="docs/img/en-clean.png" alt="Cleanup catalogue"></td>
</tr></table>

## Install

wsldu is a single file of about 340 KB. It only needs `python3`, which Ubuntu and Debian on WSL already have.

```sh
curl -fsSL https://raw.githubusercontent.com/koffijoel/wsldu/main/install.sh | sh
```

This downloads the latest release (`wsldu.pyz`, sha256-checked) to `~/.local/bin/wsldu`.

<details><summary>Other ways</summary>

```sh
# from Windows, with Scoop: runs inside your default WSL distribution
scoop bucket add wsldu https://github.com/koffijoel/wsldu
scoop install wsldu

# PyPI (pipx recommended)
pipx install wsldu

# from a clone (updates with git pull)
git clone https://github.com/koffijoel/wsldu && ln -s "$PWD/wsldu/bin/wsldu" ~/.local/bin/wsldu

# manual
curl -fLo ~/.local/bin/wsldu https://github.com/koffijoel/wsldu/releases/latest/download/wsldu.pyz
chmod +x ~/.local/bin/wsldu
```
</details>

### Updates

```sh
wsldu --update          # download and install the latest release (sha256 checked)
wsldu --check-update    # just tell me
```

When the terminal or web UI starts, wsldu first asks GitHub whether a new version exists (3 seconds at most) and offers to install it: a
question in the terminal, a dialog in the browser. If you accept, wsldu updates itself and starts again. This works for the single-file install, and
for a git checkout in the terminal; otherwise it shows the command to run. Set `WSLDU_NO_UPDATE_CHECK=1` to disable it. Releases are produced
automatically by CI for every version merged into `main`.

## Usage

```sh
wsldu                 # terminal UI on /
sudo wsldu            # recommended: also sees /var/lib/docker, /root, other users' files
wsldu ~/projects      # any folder
wsldu --web           # the same tool in your browser
wsldu --report        # text report;  --json for scripts;  --scan ~ to include folders
wsldu --diff ~        # what grew since the last scan;  --since 7d or --since 2026-12-01
wsldu --compact       # give the space back to Windows (see below)
wsldu --doctor        # check the setup (--json for scripts); user names are masked, so you can paste it in an issue
```

### Terminal UI

`1`-`8` or `Tab` switch tabs, arrows / `j` `k` move, `Enter` opens, `space` marks (multi-select),
`d` deletes the current or marked items (always asks first), `r` rescans, `w` opens the web UI,
`?` shows help, `q` quits.

### What grew?

Each scan of the terminal and web UIs, and each `wsldu --diff`, leaves a small snapshot of the folder sizes
(10 MB and more) in `~/.local/state/wsldu/history`. The "What grew" tab compares the current scan with any of them. Snapshots never
leave your machine, only you can read them, and the history is limited to 20 MB. `wsldu --clear-history`
deletes it. Scans made with and without `sudo` are kept apart, because they do not see the same files.

### Web UI

`wsldu --web` starts a small local server and opens your Windows browser on it.

- It listens on `127.0.0.1` only; WSL forwards it to Windows.
- Each run creates a random access token that is part of the URL.
- The `Host` header is checked, which blocks DNS-rebinding attacks.
- It uses only the Python standard library: no framework, no CDN.

The overview shows what can be given back to Windows, 30 days of history and what grew. The explorer has a map, a list and the
biggest files. `Ctrl+K` searches pages and folders, `Ctrl+B` folds the menu. It also works on a phone-sized window.

Options: `--port`, `--no-browser`, `--lang CODE`. Stop it with the **Quit** button or `Ctrl+C`.

## Giving the space back to Windows

```sh
wsldu --compact             # asks for confirmation in an admin PowerShell window
wsldu --compact --yes       # silent: no question, hidden window, Windows notification at the end
wsldu --compact --disk Ubuntu   # only some disks (name or .vhdx path, repeatable)
wsldu --compact --dry-run   # show the disks, the estimated gain and what will stop; change nothing
wsldu --estimate Debian     # gain for another distro; starts it if it is stopped
wsldu --alert 20            # Windows notification when less than 20 GB are free; --alert off removes it
```

The gain is estimated for the running distros. A stopped distro is started only when you ask for it. The gain of the Docker Desktop
disk is unknown.

What happens:

1. `fstrim` marks the freed blocks. wsldu runs it as root through `wsl.exe -u root`, so no sudo password is needed.
2. Windows shows a **UAC prompt**: compaction needs administrator rights.
3. A PowerShell script stops WSL (`wsl --shutdown`) and waits for the disks to be released.
4. If Docker Desktop is running, the script closes it and restarts it at the end.
5. Each disk is compacted with `Optimize-VHD`, or `diskpart` when Hyper-V tools are missing.
6. The result is written to `%LOCALAPPDATA%\wsldu\last-compact.json`, and wsldu shows it the next time it runs.

> **WSL is stopped during compaction**: every terminal, editor session and container. Save your
> work first, and back up important data: the virtual disk files are modified.

### Low disk space alert

Off by default. `wsldu --alert 20`, or the Settings page, installs a Windows scheduled task (`wsldu-alert`, no administrator rights) that
checks the drives of your virtual disks every 2 hours. Under the threshold, it shows a notification with the estimated gain, once a day at
most, even when WSL is stopped. It only reads sizes and never compacts anything. `wsldu --alert off` removes the task and its files.

### Fully silent mode (no prompt at all)

The UAC prompt is a Windows security boundary and cannot be skipped by a script. The standard,
explicit way around it is a scheduled task that you approve **once**:

```sh
wsldu --install-task     # one UAC prompt now
wsldu --compact --yes    # from now on: no prompt, no window, just a notification
wsldu --uninstall-task   # remove it
```

The task (`wsldu-compact`) runs `C:\ProgramData\wsldu\compact.ps1` with highest privileges.

- **Admin-only script.** That folder is restricted so only administrators can modify the
  script. A user-level process cannot swap the script for something else.
- **Version check.** The script carries its version; wsldu tells you when the installed task is
  outdated.
- **No Linux code runs elevated.** The elevated script never runs code from inside your distros:
  it only calls `wsl --shutdown`.

Run it from Windows directly if you prefer: `schtasks /run /tn wsldu-compact`.

## AI mode: the agent proposes, you decide

Let any AI coding agent on your machine (Claude Code, Codex, Gemini CLI, Cursor...) look at your
disk and **suggest** what to delete. The agent never deletes anything itself:

1. It reads `wsldu --report --json --scan ~`, which lists folders, big files, regenerable folders
   with their age, caches, Docker objects and virtual disks.
2. It writes a plan, `~/wsldu-plan.json`, with a reason for every item.
3. **You** review it, item by item, in the terminal or in the browser with checkboxes:

```sh
wsldu --apply ~/wsldu-plan.json        # y / n / all / quit for each item
wsldu --web --plan ~/wsldu-plan.json   # checkboxes, "Apply selected"
```

Every item is re-checked against the machine before it is shown. Protected system paths,
missing files, unknown cleanups and invalid Docker ids are refused. **There is intentionally no
non-interactive way to apply a plan.**

<img src="docs/img/en-plan.png" alt="AI plan review in the web UI" width="860">

Install the skill for Claude Code:

```sh
wsldu --install-skill        # -> ~/.claude/skills/wsldu/SKILL.md
```

Then ask: *"my WSL disk is full, what can I delete?"*. For other agents, point them to
[`wsldu/skill/SKILL.md`](wsldu/skill/SKILL.md) or [`AGENTS.md`](AGENTS.md).

### Assistant in the web UI

Settings > AI assistant connects Claude or OpenAI with your own API key (billed to you by the provider), a server
compatible with OpenAI (LM Studio, vLLM, Mistral, OpenRouter...), or a model that runs on this machine with Ollama.
It is off by default. Except with Ollama, your messages and the names and sizes of folders, disks and Docker objects are sent to the provider, never the
content of files. The key is stored in `~/.config/wsldu/ai-key`, readable by you only. **The model has no tool that deletes**: it shows cards, wsldu
checks every item and you click. Answers can be wrong, above all with small local models.

### MCP server

Agents that speak the [Model Context Protocol](https://modelcontextprotocol.io) can use wsldu directly. For Claude Code:

```sh
claude mcp add wsldu -- wsldu --mcp
```

Other clients: command `wsldu`, argument `--mcp`, transport stdio. The tools are `disk_overview`, `scan_folder`, `what_grew` and
`propose_plan`. They read, and write one plan file (`~/wsldu-mcp-plan.json`). **No tool can delete, apply a plan or compact**: you review the
plan as above. The agent sees folder and file names of what it scans, and sends them to its model.

<details><summary>Plan format</summary>

```json
{
  "wsldu_plan": 1,
  "author": "Claude Code",
  "summary": "Free ~12 GB: stale node_modules, pip/npm caches, dangling Docker images",
  "items": [
    {"type": "path", "path": "/home/me/old-app/node_modules", "reason": "not modified for 412 days"},
    {"type": "cleanup", "id": "pip-cache", "reason": "pip cache, re-downloaded on demand"},
    {"type": "docker", "kind": "image", "id": "4f2a9c1e7b3d", "reason": "dangling image"}
  ]
}
```
</details>

## Cleanup rules and exclusions

The "Rules" page of the web UI, or `~/.config/wsldu/config.json`, holds your own rules and the folders that must never be suggested:

```json
{
  "rules": [
    {"name": "Forgotten node_modules", "match": "node_modules", "days": 60, "min_mb": 0, "on": true},
    {"name": "Old downloads", "match": "~/Downloads/*", "days": 90, "min_mb": 100, "on": true}
  ],
  "never": ["~/projects/shop"]
}
```

- `match` is a name (`node_modules`, `*.iso`) or a full path with a `/`. Files under 1 MB are not considered one by one.
- `days`: nothing inside was modified for that long, checked on the real disk. `min_mb`: the smallest size.
- **A rule never deletes anything.** It writes a plan, reviewed in the web UI or with `wsldu --apply`. From a terminal: `wsldu --rules ~`.
- `never` hides a folder, what it holds and the folders that contain it from every suggestion, and refuses them in every plan, also
  those written by AI agents. It covers files and folders, not Docker objects. You can still delete by hand in the explorer.
- If this file is damaged, nothing is suggested until it is repaired.

## Safety

- **Every deletion asks first**, and shows the path or the exact command before running it.
- **Trash with undo.** Files and folders can go to a trash (`~/.local/share/wsldu/trash`) and be restored to their original path.
  It works on the filesystem of your home folder. The space is freed only when an item is purged: by hand, or after 7 days when
  wsldu runs. `wsldu --trash` lists it, `--restore ID` puts an item back, `--empty-trash` empties it. Docker objects and
  cleanups never go to the trash: they are deleted for good.
- **Protected paths.** System directories (`/`, `/usr`, `/etc`, `/var/lib/docker`...), your home
  folder itself, `~/.ssh`, `~/.gnupg`, `~/.config` and Windows drives are always refused.
- **Validated Docker ids.** Docker object ids are checked before use, and commands are built
  without shell injection.
- **Local web UI only.** It listens on localhost, requires a per-run random token, and checks the
  `Host` header.
- **Root when needed.** Commands that need root use `sudo`. Without a terminal (web UI), they fall
  back to `wsl.exe -u root`: you own the distro, so no password is needed.

## Performance

wsldu walks the disk with `os.scandir`. It starts with a single thread and adds threads (up to 8)
only while the disk is the bottleneck. On a warm cache, Python threads only add contention.

| 1.53 M files, 280 k folders | warm cache | cold cache |
|---|---|---|
| single thread | 12.3 s | 262 s |
| **wsldu (adaptive)** | **10.8 to 16.6 s** | **116 s (×2.25)** |
| `du -sx` (C, reference) | 3.9 s | n/a |

The last result is kept (`~/.cache/wsldu/scan`, private, 30 days at most) and shown at once at the next start, with its age, until
the new scan replaces it. Before a deletion, the real size is measured again; a folder that grew a lot since is refused until the scan
ends. The very first scan has nothing to show: the other tabs work meanwhile.

## FAQ

**Why not `wsl --manage <distro> --set-sparse true`?** Sparse VHDs shrink automatically, but
Microsoft documents corruption risks and the setting is not the default. Manual compaction
uses Microsoft's own tools (`Optimize-VHD` or `diskpart`), and you choose when it runs. Back up
important data first.

**Windows Home?** Supported: wsldu uses `diskpart` when `Optimize-VHD` (Hyper-V) is not available.

**Docker Desktop?** Its disks (`docker_data.vhdx`, older `ext4.vhdx`) are detected and compacted
too. Its images are listed in the Docker tab when Docker Desktop integration is enabled for your
distro.

**WSL 1?** WSL 1 distros have no virtual disk: the analysis and cleanup tabs work, compaction is
not needed.

**Configuration?**

| Variable | Effect |
|---|---|
| `WSLDU_LANG` | Force the language (`en`, `fr`, `es`, `zh`...; `wsldu --list-langs` lists them). |
| `WSLDU_PROJECTS` | Project roots used to map Docker objects to folders, separated by `:`. Default: `project:projects:src:code:dev:work:repos:git:workspace`. |
| `WSLDU_THREADS` | Maximum number of scan threads. |
| `WSLDU_NO_UPDATE_CHECK=1` | Do not look for updates. |
| `WSLDU_TRASH_DAYS=30` | How long the trash keeps items (default 7; `0` disables the trash). |
| `WSLDU_NO_HISTORY=1` | Do not record or read the scan history and the cached scans (same as `--no-history`). |

## Guides

Step by step, with or without wsldu:

- [How to shrink ext4.vhdx and get WSL 2 disk space back on Windows](https://koffijoel.github.io/wsldu/guides/shrink-wsl-ext4-vhdx/)
- [docker_data.vhdx is huge: free Docker disk space on Windows with WSL 2](https://koffijoel.github.io/wsldu/guides/docker-desktop-vhdx-too-big/)
- [WSL disk full? Find what takes the space in Ubuntu on Windows](https://koffijoel.github.io/wsldu/guides/find-what-fills-wsl-disk/)

## Contributing

Issues and pull requests are welcome: see the [roadmap](ROADMAP.md) and the
[good first issues](https://github.com/koffijoel/wsldu/issues?q=is%3Aopen+label%3A%22good+first+issue%22). wsldu has no dependencies and must stay that way.

```sh
python3 -m unittest discover -s tests   # tests
python3 tools/i18n_check.py             # state of every language in wsldu/locales/
python3 tools/build_pyz.py              # build dist/wsldu.pyz
```

## Translations

Every text of wsldu (terminal UI, web UI, CLI and the PowerShell compaction script) comes from
`wsldu/locales/<code>.json`. Keys are the English texts, values are their translation:

```json
{
  "_meta": { "name": "Deutsch", "english_name": "German", "authors": ["Your Name"] },
  "Delete": "Löschen",
  "{n} biggest files": "Die {n} größten Dateien"
}
```

- **Use your language right away**, without waiting for a release: put the file in
  `~/.config/wsldu/locales/<code>.json`. It also overrides single entries of a shipped language.
- **Share it with everyone**: generate a template, translate it, open a pull request.

  ```sh
  python3 tools/i18n_check.py --new de Deutsch German   # wsldu/locales/de.json, every string to translate
  python3 tools/i18n_check.py de                         # what is missing or broken
  ```

- **Rules**: keep the `{placeholders}` exactly as in the key. An empty value means "not translated
  yet" and shows the English text. `"B KB MB GB TB"` holds the size units (French: `o Ko Mo Go To`).
- **Language codes**: `de`, `pt-BR`, `zh-Hans`... wsldu matches `pt_BR.UTF-8` to `pt-BR`, then
  `pt`. Pick one with `--lang`, list them with `--list-langs`; the web UI has a selector.

To release, bump `__version__` in `wsldu/__init__.py` and add a `CHANGELOG.md` section. CI tags
and publishes the release when the change lands on `main`.

## Support

wsldu is free and will stay free. If it saved your disk (or your afternoon), you can support my work on
**[Patreon](https://www.patreon.com/koffijoel)**. Stars, issues and pull requests help a lot too.

## License

[MIT](LICENSE)
