---
name: wsldu
description: Free disk space in WSL with wsldu. Use when the user says their WSL / Linux disk is full, Docker eats space, the ext4.vhdx is huge, or asks what they can delete. Analyses the disk, writes a cleanup PLAN for the user to approve; never deletes anything itself.
---

# wsldu — propose a WSL cleanup, the human decides

`wsldu` analyses a WSL distribution (folders, regenerable dependency folders, caches, Docker) and can
compact the Windows virtual disk. You, the agent, **only propose**: you write a plan file and the user
reviews and applies it. Never run `rm`, `docker rm/prune`, `--compact` or `--apply` yourself.

## 1. Collect facts

```bash
wsldu --report --json --scan ~ > /tmp/wsldu-report.json     # add `sudo` only if the user agrees
```

Useful fields: `scan.folders`, `scan.big_files`, `scan.regenerable` (with `days_since_modified`),
`cleanup[]` (`id`, `label`, `size`, `cmd`, `warn`), `docker.items[]` (`kind`, `id`, `size`, `unused`,
`project`), `windows.disks[]` (`size`, `used`, `reclaimable`).

## 2. Decide what to propose

Good candidates, safest first:
- `cleanup` items for package-manager caches (pip, npm, uv, cargo, go, gradle...): always rebuildable.
- `regenerable` folders (node_modules, .venv, target...) **not modified for 30+ days**.
- Docker: dangling images, stopped containers, build cache. Volumes only if clearly abandoned and
  say explicitly that a volume can hold a database.
- Big files only when obviously disposable (old .iso, core dumps, downloaded archives already
  extracted). Never propose source code, documents, photos, databases, `.git`, dotfiles or anything
  under `~/.ssh`, `~/.gnupg`, `~/.config`.

`scan.never_suggest` lists the folders the user excluded: never propose them, anything inside them or a folder that contains them.
wsldu refuses them in plans anyway. If `scan.never_suggest_error` is not empty, tell the user to repair the file it names.

`wsldu --estimate DISTRO` starts a stopped distro and `wsldu --alert` installs a Windows task: never run them without the user's agreement.

Ask the user when unsure rather than guessing.

## 3. Write the plan

Write `~/wsldu-plan.json`:

```json
{
  "wsldu_plan": 1,
  "author": "<your agent name>",
  "summary": "Free ~12 GB: stale node_modules, pip/npm caches, dangling Docker images",
  "items": [
    {"type": "path", "path": "/home/me/old-app/node_modules", "reason": "not modified for 412 days"},
    {"type": "cleanup", "id": "pip-cache", "reason": "pip cache, re-downloaded on demand"},
    {"type": "docker", "kind": "image", "id": "4f2a9c1e7b3d", "reason": "dangling image, 2.1 GB"}
  ]
}
```

`type` is `path` (absolute path), `cleanup` (an `id` from the report) or `docker`
(`kind`: container | image | volume | build-cache, `id` from the report).

## 4. Hand over to the user

Summarise the plan in a short table (item, size, reason) and tell the user to review it with either:

- `wsldu --apply ~/wsldu-plan.json` — terminal, item by item (y / n / all / quit)
- `wsldu --web --plan ~/wsldu-plan.json` — browser, with checkboxes

Then mention that the freed space stays inside the virtual disk until they run
`wsldu --compact` (stops WSL; Windows UAC prompt), or `wsldu --compact --yes` for the silent mode.
