# Notes for AI agents

## Using wsldu to help a user free disk space

Follow [`wsldu/skill/SKILL.md`](wsldu/skill/SKILL.md). In short: run
`wsldu --report --json --scan ~`, write `~/wsldu-plan.json`, and let the user review it with
`wsldu --apply ~/wsldu-plan.json` or `wsldu --web --plan ~/wsldu-plan.json`.
Never delete files, prune Docker, apply a plan or compact disks yourself.

## Working on this repository

- Python standard library only, Python >= 3.9. No dependencies, ever.
- Code and comments in English. Every user-facing string goes through `_()` (Python), `t()` (web
  page) or `(T '...')` (PowerShell script) and needs its French entry in `wsldu/locales/fr.json`:
  `python3 tools/i18n_check.py fr`. Other languages are community files in `wsldu/locales/`.
- Tests: `python3 -m unittest discover -s tests`. Lint: `ruff check .`.
- `wsldu/core.py` holds the logic (scan, Docker, cleanups, Windows side), `tui.py` the curses UI,
  `web.py` + `static/index.html` the web UI, `plan.py` the AI plans, `history.py` the scan snapshots, `mcp.py` the MCP server (read and propose only), `assistant.py` the chat of the web UI (its tools must never delete), `rules.py` the cleanup rules and exclusions (`settings.py`: config.json), `cache.py` the last scan shown at start, `trash.py` the trash, `update.py` self-update.
- Releases: bump `__version__` in `wsldu/__init__.py` + a `CHANGELOG.md` section; CI publishes.
