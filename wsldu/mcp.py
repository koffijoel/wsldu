"""MCP server on stdio (`wsldu --mcp`): an AI agent reads the disk report and proposes a cleanup plan.

There is deliberately no tool that deletes, applies a plan, compacts, starts a distro or changes a setting. A proposed plan is only a file:
a human reviews it with `wsldu --apply` or `wsldu --web --plan`, where every item is checked again.

Two protocol eras are served, see https://modelcontextprotocol.io/specification: 2026-07-28 (no handshake, the version comes with every
request) and the older revisions (initialize). Texts are for agents: English only, not translated.
"""
import json
import os
import threading
import time

from . import __version__, cache, core, history, i18n, plan, rules

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
META = "io.modelcontextprotocol/"
MAX_ITEMS = 500
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602
INTERNAL_ERROR, BAD_VERSION = -32603, -32022

INSTRUCTIONS = (
    "wsldu reports what fills a WSL disk. You can read and propose, never delete: use propose_plan, then tell the user to review the plan with "
    "the commands it returns. Do not run rm, docker prune, --apply or --compact yourself. Never propose source code, documents, databases, .git "
    "or dotfiles, nor what is in never_suggest. Deleting frees Linux only: the user then runs wsldu --compact.")


def plan_file():
    return os.path.join(core.HOME, "wsldu-mcp-plan.json")


def _path(args):
    p = os.path.abspath(os.path.expanduser(str(args.get("path") or "~")))
    if not os.path.isdir(p):
        raise ValueError(f"{p} is not a folder")
    return p


def _scan(args):
    """(finished scan, age in seconds). The last result of wsldu is used when there is one, unless fresh is true."""
    path = _path(args)
    sc = None if args.get("fresh") else cache.load(path)
    if sc is None:
        sc = core.Scanner(path)
        sc.run()
    return sc, int(time.time() - sc.started) if sc.cached else 0


def disk_overview(args):
    d = core.report_data()
    win = d["windows"] or {}
    keep = ("name", "kind", "current", "state", "size", "used", "reclaimable", "drive", "drive_free", "drive_total")
    return dict(version=d["version"], distro=d["distro"], used=d["used"],
                virtual_disks=[{k: v.get(k) for k in keep} for v in win.get("disks", [])], windows_error=win.get("error", ""),
                cleanup=[{k: c.get(k) for k in ("id", "label", "size", "cmd", "warn", "root")} for c in d["cleanup"]],
                docker=dict(d["docker"], items=d["docker"]["items"][:100]), never_suggest=sorted(rules.Never().paths))


def scan_folder(args):
    sc, age = _scan(args)
    return dict(core.summary_of(sc, top=50), result_age_seconds=age)


def what_grew(args):
    since = history.parse_since(args["since"]) if args.get("since") else None
    sc, age = _scan(args)
    res = history.changes(sc, since=since)
    res.update(items=res["items"][:100], times=res["times"][:20], path=sc.root_path, result_age_seconds=age)
    return res


def propose_plan(args, author="AI agent"):
    items = args.get("items")
    if not isinstance(items, list) or not items or len(items) > MAX_ITEMS or not all(isinstance(i, dict) for i in items):
        raise ValueError(f"items must be a list of 1 to {MAX_ITEMS} objects")
    keep = ("type", "path", "id", "kind", "reason")
    data = dict(wsldu_plan=plan.VERSION, author=author, summary=str(args.get("summary") or "")[:500],
                items=[{k: str(i[k])[:4000] for k in keep if i.get(k) is not None} for i in items])
    checked, _cleanup = plan.resolve(data)
    target = plan_file()
    core.write_private(target, json.dumps(data, indent=2).encode())
    return dict(plan=target, nothing_was_deleted=True,
                items=[{k: i.get(k) for k in ("n", "type", "label", "size", "ok", "problem")} for i in checked],
                total_size=sum(i["size"] or 0 for i in checked if i["ok"]),
                next_step="Ask the user to review it: wsldu --apply " + target + "  or  wsldu --web --plan " + target)


_PATH = {"path": {"type": "string", "description": "Linux folder, ~ allowed. Default: the home folder."},
         "fresh": {"type": "boolean", "description": "Scan again even when a recent result exists (can take minutes on /)."}}


def _tool(name, title, description, fn, properties=None, required=(), read_only=True):
    schema = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return name, fn, dict(name=name, title=title, description=description, inputSchema=schema,
                          annotations=dict(title=title, readOnlyHint=read_only, destructiveHint=False, idempotentHint=True, openWorldHint=False))


_ALL = (
    _tool("disk_overview", "Disk overview", "Space used in this WSL distro, virtual disks (.vhdx) with what compaction would give back, known "
          "cleanups with their id, size and command, Docker objects, and the folders the user excluded. Sizes are in bytes.", disk_overview),
    _tool("scan_folder", "Scan a folder", "Biggest subfolders and files of a folder, and the folders that can be rebuilt (node_modules, .venv, "
          "target...) with the days since they were modified. Sizes are in bytes.", scan_folder, _PATH),
    _tool("what_grew", "What grew", "Changes of folder sizes since an earlier wsldu scan of the same folder.", what_grew,
          dict(_PATH, since={"type": "string", "description": "A date (2026-12-01) or an age (7d). Default: the scan before this one."})),
    _tool("propose_plan", "Propose a cleanup plan", "Write a cleanup plan for the user to review. It deletes nothing: the user applies it item by "
          "item. Replaces the plan proposed before. Returns the check of every item and the command to give to the user.", propose_plan,
          {"summary": {"type": "string"},
           "items": {"type": "array", "minItems": 1, "maxItems": MAX_ITEMS, "items": {
               "type": "object", "required": ["type", "reason"], "properties": {
                   "type": {"type": "string", "enum": ["path", "cleanup", "docker"]},
                   "path": {"type": "string", "description": "type path: absolute path"},
                   "id": {"type": "string", "description": "type cleanup: id from disk_overview; type docker: id of the object"},
                   "kind": {"type": "string", "enum": ["container", "image", "volume", "build-cache"], "description": "type docker"},
                   "reason": {"type": "string", "description": "Why it can go, shown to the user"}}}}},
          required=("items",), read_only=False),
)
TOOLS = {name: fn for name, fn, _d in _ALL}


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.data = code, data


class Server:
    def __init__(self, write):
        self._write, self._lock = write, threading.Lock()
        self.client = ""

    def send(self, msg):
        with self._lock:
            self._write(json.dumps(dict(jsonrpc="2.0", **msg), separators=(",", ":"), default=str) + "\n")      # ASCII: no newline inside

    def handle(self, msg):
        """Answer one message. Notifications (no id) get no answer."""
        if not isinstance(msg, dict) or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                return
            return self.send(dict(id=None, error=dict(code=INVALID_REQUEST, message="Invalid request")))
        if "id" not in msg:
            return
        try:
            params = msg.get("params") if msg.get("params") is not None else {}
            if not isinstance(params, dict):
                raise RpcError(INVALID_PARAMS, "params must be an object")
            self.send(dict(id=msg["id"], result=self.call(msg["method"], params)))
        except RpcError as ex:
            self.send(dict(id=msg["id"], error=dict(code=ex.code, message=str(ex), **({"data": ex.data} if ex.data else {}))))
        except Exception as ex:  # noqa: BLE001 - one bad request must not stop the server
            self.send(dict(id=msg["id"], error=dict(code=INTERNAL_ERROR, message=f"{type(ex).__name__}: {ex}")))

    def call(self, method, params):
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        version = meta.get(META + "protocolVersion")
        modern = version is not None or method == "server/discover"
        if version is not None and version != MODERN:
            raise RpcError(BAD_VERSION, "Unsupported protocol version", dict(supported=[MODERN], requested=str(version)))
        info = meta.get(META + "clientInfo") or params.get("clientInfo")
        if isinstance(info, dict) and info.get("name"):
            self.client = str(info["name"])[:80]
        extra = dict(resultType="complete") if modern else {}
        cacheable = dict(extra, ttlMs=3600000, cacheScope="public") if modern else {}
        if method == "server/discover":
            return dict(cacheable, supportedVersions=[MODERN], capabilities=dict(tools={}), instructions=INSTRUCTIONS)
        if method == "initialize":
            asked = params.get("protocolVersion")
            return dict(protocolVersion=asked if asked in LEGACY else LEGACY[0], capabilities=dict(tools={}),
                        serverInfo=dict(name="wsldu", title="wsldu", version=__version__), instructions=INSTRUCTIONS)
        if method == "ping":
            return extra
        if method == "tools/list":
            return dict(cacheable, tools=[d for _n, _f, d in _ALL])
        if method == "tools/call":
            return dict(extra, **self.tool(params))
        raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def tool(self, params):
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in TOOLS:
            raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")
        if not isinstance(args, dict):
            raise RpcError(INVALID_PARAMS, "arguments must be an object")
        try:
            res = propose_plan(args, self.client or "AI agent") if name == "propose_plan" else TOOLS[name](args)
        except (ValueError, OSError, KeyError, TypeError) as ex:              # the agent can read it and correct its call
            return dict(content=[dict(type="text", text=str(ex))], isError=True)
        text = json.dumps(res, default=str)
        return dict(content=[dict(type="text", text=text)], structuredContent=json.loads(text), isError=False)


def serve():
    """Until stdin closes. The real stdin and stdout are kept for the protocol: commands run by wsldu must neither read nor write there."""
    i18n.set_lang(i18n.SOURCE)
    inp, out = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.dup2(2, 1)

    def write(line):
        out.write(line.encode())
        out.flush()
    server, jobs = Server(write), []
    try:
        for raw in inp:
            if not raw.strip():
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                server.send(dict(id=None, error=dict(code=PARSE_ERROR, message="Parse error")))
                continue
            if isinstance(msg, dict) and msg.get("method") == "tools/call":     # can be long: ping and the others are still answered
                jobs = [j for j in jobs if j.is_alive()]
                jobs.append(threading.Thread(target=server.handle, args=(msg,), daemon=True))
                jobs[-1].start()
            else:
                server.handle(msg)
        for j in jobs:
            j.join(5)
    except (BrokenPipeError, KeyboardInterrupt):
        pass
