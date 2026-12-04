# Roadmap

What is planned for wsldu, by milestone. Order shows priority, not a promise of dates. Each item links to
an issue: comment there to discuss it or to take it. Newcomers can start with the
[good first issues](https://github.com/koffijoel/wsldu/issues?q=is%3Aopen+label%3A%22good+first+issue%22).

## 1.4 - Reliability

More feedback before and after compaction, results across Windows setups, and easier diagnostics.

- [ ] [#1](https://github.com/koffijoel/wsldu/issues/1) **Compaction compatibility matrix**: results by Windows edition, with and without Docker Desktop
- [x] [#2](https://github.com/koffijoel/wsldu/issues/2) **Add `wsldu --doctor`**: checks the setup, output to paste in an issue
- [x] [#3](https://github.com/koffijoel/wsldu/issues/3) **Add `--compact --dry-run`**: shows disks, estimated gain and what will stop
- [x] [#4](https://github.com/koffijoel/wsldu/issues/4) **Close user locale files after reading them**: small resource leak

## 1.5 - Everyday use

Answer "what grew?", scan faster, undo mistakes.

- [x] [#5](https://github.com/koffijoel/wsldu/issues/5) **Scan history: show what grew**: "+12 GB since Monday, 9 GB in one folder"
- [x] [#6](https://github.com/koffijoel/wsldu/issues/6) **Cache the last scan and refresh in the background**: instant start, even on a cold disk
- [x] [#7](https://github.com/koffijoel/wsldu/issues/7) **Trash with undo**: move instead of delete, purge later
- [x] [#8](https://github.com/koffijoel/wsldu/issues/8) **Cleanup rules and exclusions**: "node_modules untouched for 60 days"

## 2.0 - Wider reach

Every distro, alerts, MCP, more tools, installation from Windows.

- [x] [#9](https://github.com/koffijoel/wsldu/issues/9) **Estimate and clean every distro, not only the current one**: gain estimate for each distro
- [x] [#10](https://github.com/koffijoel/wsldu/issues/10) **Low disk space alert**: Windows notification under a threshold
- [x] [#11](https://github.com/koffijoel/wsldu/issues/11) **MCP server for AI agents**: read the report, submit a plan
- [x] [#12](https://github.com/koffijoel/wsldu/issues/12) **Support Podman and more AI model caches**: Podman, LM Studio, PyTorch...
- [x] [#13](https://github.com/koffijoel/wsldu/issues/13) **Install from Windows with Scoop**: no Linux command needed
- [ ] [#14](https://github.com/koffijoel/wsldu/issues/14) **Translate wsldu into your language**: one JSON file per language

## Not planned

- **Scheduled automatic compaction**: it stops WSL, so it could interrupt work in progress.
- **Deletion by an AI without review**: a human always approves.
- **winget**: its repository does not accept scripts as installers, and the Windows launcher is a `.cmd` file. A native launcher would be an
  unsigned `.exe`.
- **A full Rust rewrite**: only the scanner would benefit. It may be reconsidered for that part alone.
- **Runtime dependencies**: wsldu stays a single file that only needs python3.
