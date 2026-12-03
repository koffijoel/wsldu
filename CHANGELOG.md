# Changelog

All notable changes to wsldu. Versions follow [semver](https://semver.org); every version bump
merged into `main` is released automatically (see `.github/workflows/release.yml`).

## [1.17.0] - 2026-12-03

- The assistant also connects to OpenAI with your own API key, and to any server compatible with OpenAI (LM Studio, vLLM, Mistral, OpenRouter...).
  Plain http is accepted only for this machine or a private network, so that a key never travels in clear on the internet.

## [1.16.0] - 2026-12-03

- New: an AI assistant in the web UI, off by default. Connect Claude with your own API key, or a local model with Ollama, and ask what fills the
  disk. It reads sizes and names, never the content of files. It proposes, you click: folders go to the trash with an undo, commands ask
  for a confirmation, and compaction stays on its own page. What was sent is shown under each answer.

## [1.15.0] - 2026-12-03

- New cleanups: Podman (stopped containers, images, volumes) when it is used without root, PyTorch and Keras models. The models of
  LM Studio are measured, not deleted: explore the folder ([#12](https://github.com/koffijoel/wsldu/issues/12)).

## [1.14.0] - 2026-12-03

- New: MCP server for AI agents, `wsldu --mcp`. Four tools: disk overview, scan a folder, what grew, propose a plan. None can delete, apply a
  plan or compact: the user reviews the plan ([#11](https://github.com/koffijoel/wsldu/issues/11)).
- `wsldu C:\folder` works from a Windows terminal.

## [1.13.0] - 2026-12-03

- New: installation from Windows with Scoop. A small launcher runs wsldu inside the default WSL distribution, nothing is installed in Linux.
  The manifest is updated by the release workflow ([#13](https://github.com/koffijoel/wsldu/issues/13)).

## [1.12.0] - 2026-12-03

- New: light, dark or system theme in the web UI, in the header and the Settings page. Same choice on the website.
- The website has three step-by-step guides and a FAQ, in English and French.

## [1.11.0] - 2026-12-03

- New: wsldu looks for an update when it starts and offers to install it, before anything else: a question in the terminal, a dialog in
  the web UI. It waits 3 seconds at most, and starts again with the new version if you accept. `WSLDU_NO_UPDATE_CHECK=1` disables it.

- New: low disk space alert, off by default. `wsldu --alert 20` or the Settings page install a Windows scheduled task, without
  administrator rights: a notification once a day at most, with the estimated gain, even when WSL is stopped. It never compacts
  anything. `wsldu --alert off` removes it ([#10](https://github.com/koffijoel/wsldu/issues/10)).
- New languages: Arabic, Bengali, Chinese, German, Hindi, Indonesian, Portuguese, Russian, Spanish and Urdu. They are machine translations,
  not reviewed by native speakers yet: corrections are welcome ([#14](https://github.com/koffijoel/wsldu/issues/14)).
- New: the language menu of the web UI can be searched, and shows the flag and the ISO code. Right-to-left languages mirror the layout.
- New: a Settings page in the web UI: alert, trash, scan history, update check.

## [1.10.0] - 2026-12-03

- New: the gain of a compaction is estimated for every running distro, not only the current one. A stopped distro is never started on
  its own: "Start it to measure" in the web UI, `e` in the terminal UI or `wsldu --estimate NAME` do it when you ask. The disk of
  Docker Desktop is marked as unknown ([#9](https://github.com/koffijoel/wsldu/issues/9)).
- `fstrim` also runs in the other selected distros before a compaction, when they are running.

## [1.9.0] - 2026-12-03

- New: cleanup rules (name or path, age, size), in the "Rules" page of the web UI or `config.json`. A rule never deletes anything: it
  prepares a plan that you review. `wsldu --rules ~` does the same in the terminal. The age is read from the real disk: one recent
  file inside is enough to leave a folder alone ([#8](https://github.com/koffijoel/wsldu/issues/8)).
- New: a never-suggest list. Its folders are hidden from the suggestions and refused in every plan, also those of AI agents. If the
  settings file is damaged, nothing is suggested until it is repaired.
- Fixed: a confirmation opened right after another dialog could be taken as cancelled.
- "AI plan" is now called "Plan to review" in the web UI.

## [1.8.0] - 2026-12-03

- New: the last scan is shown at once when wsldu starts, with its age, and is replaced when the new scan ends. A rescan also keeps the
  previous result on screen. Before a deletion from an outdated result, the real size is measured, and a folder that grew a lot
  since is refused until the scan ends ([#6](https://github.com/koffijoel/wsldu/issues/6)).
- The cached scans are private, kept 30 days at most, and off with `--no-history`; `--clear-history` deletes them too.

## [1.7.0] - 2026-12-03

- New: a trash with undo. Deleting a file or a folder now offers "Move to the trash" or "Delete permanently". Items can be restored to
  their original path, and are purged by hand or after 7 days (30, or disabled) when wsldu runs. The space is freed only at that moment.
  Docker objects and cleanups never go to the trash ([#7](https://github.com/koffijoel/wsldu/issues/7)).
- New: `wsldu --trash`, `--restore ID`, `--empty-trash`, and the `WSLDU_TRASH_DAYS` variable.
- Fixed: the title of the About page was hidden on small windows.
- Files and folders of an AI plan go to the trash too, unless it is disabled.

## [1.6.0] - 2026-12-03

- New web UI: an overview page, a sidebar that folds to icons (`Ctrl+B`), a bottom bar on phones, and a search for pages and
  folders (`Ctrl+K`).
- New: the explorer has a map view (two levels of folders, with what grew since the last scan). "Big files" is now one of its views.
- New: the overview draws 30 days of space used inside Linux against the size of the virtual disk. One point a day, kept locally
  with the scan history.
- New: an About page in the web UI: version, kind of installation, links, privacy, and a button to check for updates.
- New in the web UI: run several cleanups at once, and choose which virtual disks to compact. Only the current distro is ticked at first
  (it used to be every disk).
- The scroll bars of the web UI are hidden; scrolling works as before.

## [1.5.0] - 2026-12-03

- New: scan history. `wsldu --diff` and the "What grew" tab of both interfaces compare a scan with the last one or an
  older one (`--since 2026-12-01`, `--since 7d`). Snapshots of the folder sizes stay on this machine, 20 MB at most;
  `WSLDU_NO_HISTORY=1` or `--no-history` disables them, `--clear-history` deletes them
  ([#5](https://github.com/koffijoel/wsldu/issues/5)).
- New: when a release is available, the web UI has an "Update and restart" button: it updates wsldu (sha256 checked),
  restarts the server and reloads the page. For the single-file install; the others still show the command to run.

## [1.4.0] - 2026-12-03

- New: `wsldu --doctor` checks the setup (interop, versions, root, disks, task, Docker), one line per check with a
  hint, exit code 1 on error, `--json` for scripts. User names are masked
  ([#2](https://github.com/koffijoel/wsldu/issues/2)).
- New: `wsldu --compact --dry-run` shows the disks, the estimated gain, the method and what will stop, and changes
  nothing ([#3](https://github.com/koffijoel/wsldu/issues/3)).
- The backup advice is now shown in the command line, the terminal and web UIs and the PowerShell window.
- Fixed: Docker Desktop, closed during compaction, was not restarted when `--disk` left its disk out.

## [1.3.3] - 2026-12-03

- Fixed: when the UAC prompt is refused, the command shown to run by hand now targets only the disks
  that were selected (`--disk`). It used to select every disk. It always asks for confirmation
  ([#17](https://github.com/koffijoel/wsldu/issues/17)).

## [1.3.2] - 2026-12-03

First release made of outside contributions, thank you both!

- Fixed: user locale files are now closed after reading
  ([#15](https://github.com/koffijoel/wsldu/pull/15) by @Terru03, fixes #4).
- Fixed: a malformed `_meta` in a user locale file no longer breaks language selection; the shipped
  name or the language code is used instead ([#16](https://github.com/koffijoel/wsldu/pull/16) by @arin30).

## [1.3.1] - 2026-12-02

- Fixed: `wsldu --web` (and the `w` key) opened a Windows File Explorer window instead of the browser.
  The URL now goes to the default browser; `--no-browser` still opens nothing.

## [1.3.0] - 2026-12-02

- **Translations are JSON files**: `wsldu/locales/<code>.json`, keys are the English texts. Anyone
  can add a language: drop a file in `~/.config/wsldu/locales/` to use it right away, or open a pull
  request (`python3 tools/i18n_check.py --new de Deutsch German` creates the template). Missing
  entries fall back to English; `pt_BR` matches `pt-BR` then `pt`. `--list-langs` lists them, the web
  UI selector shows them all. The PowerShell compaction script and the size units are translated
  from the same files. Python 3.9 or newer is now required.
- **Website redesign** after PyUI's site: ink on white, hairlines instead of cards, centered hero
  with the product shown in a window, the hatched "air" block as the headline's full stop, the
  ext4.vhdx block map as a dark instrument, real figures only, a closing install band and a
  multi-column footer.

## [1.2.0] - 2026-12-02

Design pass with the kewos-ui-craft method (unslop + Emil Kowalski's design-engineering bar).
Direction: exact, reassuring, candid; world: storage instruments; signature: the hatched "air",
the space Windows still pays for although Linux no longer uses it.

- **Web UI**: the four equal counters become one "disk anatomy" bar (used by Linux / hatched air /
  file size / free on C:), also shown on the current distro's disk card. No more red button on every
  row (red only in confirmations and the selection bar), a line icon instead of ⚠, visible keyboard
  focus, explorer rows reachable with Tab / arrows / Enter / Backspace, press feedback (scale 0.97),
  hover only on devices that can hover, 44px touch targets on phones, cool graphite neutrals,
  spacing on a 4px grid, short dialog entrance (none with reduced motion).
- **Website**: the hero now draws ext4.vhdx as a block map, before and after compaction, with the
  hatched air; quiet version line instead of a pill badge; headline weight 500; features as one list
  next to a tabbed screenshot viewer instead of six equal cards and unreadable thumbnails; a real
  menu button on phones; focus, press and hover rules; light and dark theme-color; skip link.

## [1.1.0] - 2026-12-02

- **Multi-selection and batch deletion.** Web UI: checkboxes in Explorer, Big files, Regenerable and
  Docker, shift+click for a range, "Select all", a floating bar with the total size and one
  confirmation for the whole batch; the selection is kept across folders and tabs. Terminal UI:
  `space` marks, `d` deletes everything marked, `x` clears the marks.
- Terminal UI: the `w` key (open the web UI) announced in 1.0.1 now really works.
- Web UI: fixed the double `/ /` at the start of the breadcrumb when browsing from `/`.
- Published on PyPI (`pipx install wsldu`), released by CI through Trusted Publishing.
- Support the project on Patreon (GitHub "Sponsor" button, README, website).

## [1.0.1] - 2026-12-02

- Terminal UI: `w` opens the web UI on the same folder; quit it (button or Ctrl+C) to come back.

## [1.0.0] - 2026-12-02

First public release.

- **Terminal UI** (curses): explorer, biggest files, regenerable folders (node_modules, .venv,
  target... with marker checks), Docker per project, cleanup catalogue (~30 caches), virtual disks.
- **Web UI** (`wsldu --web`): the same features in the browser, served locally (127.0.0.1, random
  access token, Host check), standard library only.
- **Compaction of the WSL / Docker Desktop VHDX** from WSL: interactive (UAC + confirmation),
  silent (`--compact --yes`: UAC only, hidden window, Windows notification), or prompt-free after a
  one-time `--install-task` (elevated scheduled task, script stored in an admin-only folder).
  Docker Desktop is closed during the operation and restarted afterwards.
- **AI mode**: `--report --json --scan ~` for agents, cleanup plans reviewed by a human with
  `--apply plan.json` or `--web --plan plan.json`, `--install-skill` for Claude Code.
- **Self-update**: `--update` / `--check-update` from GitHub releases (sha256 checked), passive
  daily check (disable with `WSLDU_NO_UPDATE_CHECK=1`).
- **English and French**, auto-detected (Linux locale, then Windows display language).
- **Adaptive parallel scan**: one thread on a warm cache, up to 8 when the disk is the bottleneck.
  Measured on 1.53 M files: warm 10.8-16.6 s (single thread: 12.3 s), cold cache 116 s
  (single thread: 262 s, ×2.25).
- Safety: system paths and the home folder itself can never be deleted; Docker ids validated;
  plans cannot be applied without a human at the terminal or in the browser.
