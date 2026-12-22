"""Keep the benchmark machine as the pre-registration describes it: one trial
at a time, and nothing left over from the trial before.

A trial that is killed can leave its agents running. They hold memory, slow
every later trial on the machine, and in the end starve it, so both the
scheduler and the sweeps clear them, and the scheduler records what it found.
Only agents this benchmark started are touched: the runner's (OMAR agents named
`mass<run>-...`) and the dsl arm's (tmux sessions with the `dslprobe-` prefix
that infra/bootstrap.sh configures).
"""
import fcntl
import glob
import json
import os
import re
import signal
import sqlite3
import subprocess
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_SESSION = re.compile(r"omar-agent-\d+-mass[0-9a-f]{4}-|dslprobe-")
# What a usage limit, an outage or a sign-in failure looks like in an agent's
# terminal or in an error message.
# None of these is a phrase an agent would write about its own task: "limit"
# and "overloaded" alone are not here, since a buffer can be both.
PROVIDER = re.compile(
    r"usage limit|rate limit|hit your [\w -]{0,12}limit|too many requests|overloaded_error|api error|"
    r"service unavailable|invalid api key|authentication_error|not logged in|please log in|credit balance",
    re.I)
# How long an agent has to be silent before the time limit is its doing: three
# reminders have gone unanswered by then.
SILENT_SECS = 360


def trouble(*, end="", silent_secs=None, evidence="", rc=0, stderr="", stopped=False):
    """Whether a run was stopped by the machinery around it rather than by
    what its agents did: "provider" (the model provider was limited, down or
    signed out), "runtime" (agents that did not start, an agent that never
    answered a delivered request, the runtime failing or exiting with an
    error), or "" (neither: the run is its arm's to answer for).

    No reply before the reply timeout is silence. At the time limit it is
    silence only if the agent had been quiet a while; otherwise the run was
    still moving and simply ran out of time."""
    silent = end == "no-reply" or (end == "deadline" and (silent_secs is None or silent_secs >= SILENT_SECS))
    if not (silent or stopped or end == "no-result" or rc not in (0, None, "0", "")):
        return ""
    return "provider" if PROVIDER.search(f"{evidence}\n{stderr}") else "runtime"
# An agent process older than this at the start of a trial was not started by it.
STALE_SECS = 300
# Where running processes are looked for. The tests name an empty folder: a stand-in run must not end a real one's agents.
PROC = os.environ.get("BENCH_PROC", "/proc")


def _out(cmd, timeout=60):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def sessions():
    """tmux sessions of agents this benchmark started."""
    names = _out(["tmux", "list-sessions", "-F", "#{session_name}"]).split()
    return [n for n in names if AGENT_SESSION.match(n)]


def left_behind():
    """Processes of either arm's agents still running: a CLI, or what OMAR runs it under, whose folder is one of OMAR's
    workspaces or one a plain trial gave its agents. From OMAR's protocol runner on (prereg-v18) an agent is no
    session of the default tmux server, so its folder is what tells it."""
    found = {}
    for pid in os.listdir(PROC) if os.path.isdir(PROC) else []:
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        def of(what, get=lambda path: open(path).read()):
            try:
                return get(os.path.join(PROC, pid, what))
            except OSError:  # it has ended, or keeps this from others, as a session's daemon keeps its folder
                return ""
        name, where = of("comm").strip(), of("cwd", os.readlink) + "/"
        since = int(time.time() - (of("", lambda path: os.stat(path).st_mtime) or time.time()))
        # A session's own daemon outlives a run that was killed.
        if "session-daemon" in of("cmdline").split("\0") or "/.omar/sessions/" in where or re.search(r"/wd/[a-z0-9]+/agents/", where):
            found[int(pid)] = (name, since)
    return found


def stale_agents():
    """Agents that were running before the coming trial. The CLI that reads Codex's usage is not one: it is in no
    agent's folder."""
    return sum(1 for name, since in left_behind().values() if since > STALE_SECS and name in ("claude", "codex"))


def clear():
    """End every agent an earlier trial left behind, one at a time. Returns
    how many agent sessions were found and how many are left."""
    found = sessions()
    if found:
        runner = os.environ.get("OMAR_MASS_BIN", os.path.join(ROOT, "runner", "target", "release", "omar-mass"))
        if os.path.exists(runner):
            _out([runner, "teardown"], timeout=180)  # through OMAR, so its own records stay right
        for name in sessions():
            _end(name)
        for _ in range(10):
            if not sessions():
                break
            time.sleep(1)
    ours = left_behind()
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in left_behind():
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        for _ in range(20):
            if not left_behind():
                break
            time.sleep(0.25)
    agents = lambda table: sum(1 for name, _ in table.values() if name in ("claude", "codex"))  # noqa: E731
    return len(found) + agents(ours), len(sessions()) + agents(left_behind())


def _end(session, limit=10):
    """End one agent's tmux session and wait for its processes to exit, so
    that agents are ended one at a time. An agent's CLI writes what its
    session used as it exits, into one file that every session on the machine
    shares, and sessions that exit together overwrite each other's records
    (`usage`, below)."""
    table = lambda columns: [line.split() for line in _out(["ps", "-axo", columns]).splitlines()]
    family = set(_out(["tmux", "list-panes", "-s", "-t", session, "-F", "#{pane_pid}"]).split())
    parents = dict(row for row in table("pid=,ppid=") if len(row) == 2)
    while True:  # the session's processes, and all they started
        more = {pid for pid, parent in parents.items() if parent in family} - family
        if not more:
            break
        family |= more
    _out(["tmux", "kill-session", "-t", session])
    until = time.time() + limit
    while time.time() < until:
        # A process that has exited and not yet been collected is gone, for this.
        if not any(row[0] in family and not row[1].startswith("Z") for row in table("pid=,stat=") if len(row) == 2):
            break
        time.sleep(0.1)


def workdir(tier):
    """The empty folder OMAR starts a tier's agents in (infra/bootstrap.sh), so
    that the agent arm's agents start in the same one. None where it is not
    set up, as on a machine that only runs the tests."""
    config = os.path.join(os.environ.get("OMAR_LOCAL", os.path.join(ROOT, "local")), f"config-{tier}.toml")
    if not os.path.exists(config):
        return None
    found = re.search(r'default_workdir\s*=\s*"([^"]+)"', open(config).read())
    return found.group(1) if found and os.path.isdir(found.group(1)) else None


USAGE = ("tokens_in", "tokens_out", "tokens_cache_read", "tokens_cache_write", "cost_usd", "models", "metered")


def usage(folders=(), sessions=(), since=0.0, expect=0, settle=6):
    """What the agents of one trial used, as their CLI recorded it: tokens in
    and out, cached tokens read and written, the cost the CLI worked out for
    them, and the models they ran on.

    Claude Code keeps these per folder, for the last session run there, and
    writes them as that session exits. So they can be read for agents that
    each had a folder of their own: the agent arm's (`folders`, from the
    runner) and the dsl arm's (`sessions`, the names OMAR printed, whose
    agents it starts under ~/.omar/sessions/NAME/). OMAR uses a session name
    again in time, and the records of earlier runs stay in the file: a record
    is this trial's only if its session started at or after `since`, the
    trial's start.

    `metered` is how many agents had such a record, of how many there were
    (`expect`, or the agents' folders, or else as many as were found). Codex
    keeps its record only while an agent lives: `CodexMeter`, below.

    Returns the row's columns, and the records themselves for the raw log."""
    home = os.path.expanduser("~")
    roots = tuple(os.path.join(home, ".omar", "sessions", name) + os.sep for name in sessions)
    want = expect or len(folders)
    mine, earlier, unwritten, last = {}, 0, 0, None
    for _ in range(settle):
        try:
            projects = json.load(open(os.path.join(home, ".claude.json"))).get("projects", {})
        except (OSError, ValueError):  # being rewritten as it is read
            projects = {}
        found = {k: v for k, v in projects.items() if k in folders or (roots and k.startswith(roots))}
        started = lambda record: record.get("lastStartTime", 0) / 1000
        mine = {k: v for k, v in found.items() if started(v) and started(v) >= since}
        earlier = sum(1 for v in found.values() if started(v) and started(v) < since)
        unwritten = sum(1 for v in found.values() if not started(v))
        # Every agent has exited by now. Read again only if a record is missing
        # or, where the number of agents is not known, until two readings agree.
        if mine and (len(mine) >= want if want else sorted(mine) == last):
            break
        last = sorted(mine)
        time.sleep(1)
    total = {"tokens_in": 0, "tokens_out": 0, "tokens_cache_read": 0, "tokens_cache_write": 0, "cost_usd": 0.0}
    models, agents = set(), []
    for folder, record in sorted(mine.items()):
        by_model = record.get("lastModelUsage") or {}
        for model, u in by_model.items():
            models.add(model)
            total["tokens_in"] += u.get("inputTokens", 0)
            total["tokens_out"] += u.get("outputTokens", 0)
            total["tokens_cache_read"] += u.get("cacheReadInputTokens", 0)
            total["tokens_cache_write"] += u.get("cacheCreationInputTokens", 0)
            total["cost_usd"] += u.get("costUSD", 0.0)
        agents.append({"folder": folder, "session": record.get("lastSessionId", ""),
                       "started": record.get("lastStartTime"), "usage": by_model})
    count = want or len(mine) + unwritten
    detail = {"agents": agents, "earlier_records": earlier, "without_record": unwritten}
    if not mine:
        return {**{key: "" for key in USAGE}, "metered": f"0/{count}" if count else ""}, detail
    total["cost_usd"] = round(total["cost_usd"], 6)
    return {**total, "models": " ".join(sorted(models)), "metered": f"{len(mine)}/{count}"}, detail


def _codex_threads():
    """Codex's own record of the threads it holds: id -> (folder, model,
    reasoning effort, tokens used, session file, when it began)."""
    home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    found = sorted(glob.glob(os.path.join(home, "state_*.sqlite")),
                   key=lambda path: int(re.search(r"state_(\d+)", path).group(1)))
    if not found:
        return {}
    try:
        db = sqlite3.connect(f"file:{found[-1]}?mode=ro", uri=True, timeout=2)
        try:
            return {row[0]: row[1:] for row in db.execute(
                "select id, cwd, model, reasoning_effort, tokens_used, rollout_path, created_at from threads")}
        finally:
            db.close()
    except sqlite3.Error:  # being written as it is read
        return {}


def _codex_totals(session_file):
    """The running totals a Codex session file ends on, as Codex wrote them."""
    try:
        with open(session_file, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 262144))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if '"token_count"' in line:
            try:
                totals = json.loads(line)["payload"]["info"]["total_token_usage"]
            except (ValueError, KeyError, TypeError):  # cut off by the window, or a count with no totals
                continue
            if isinstance(totals, dict):
                return totals
    return None


class CodexMeter:
    """What the Codex agents of one trial used, read while they live.

    Codex keeps a record of every thread: its folder, its model and reasoning
    effort, and in the thread's session file the tokens it has used so far.
    OMAR deletes an agent's thread as it ends the agent, and the record goes
    with it, so there is nothing to read afterwards as there is for Claude
    Code (`usage`). The records are read every second while a trial runs, and
    the last reading of each thread is kept. An agent's last response can be
    missing from its last reading, in either arm."""

    def __init__(self, every=1.0):
        self.before, self.seen = set(_codex_threads()), {}
        self._done = threading.Event()
        self._watcher = threading.Thread(target=self._watch, args=(every,), daemon=True)
        self._watcher.start()

    def _watch(self, every):
        while not self._done.wait(every):
            self.read()

    def read(self):
        for thread, (folder, model, effort, tokens, session_file, began) in _codex_threads().items():
            if thread in self.before:
                continue  # it was there before the trial
            was = self.seen.get(thread, {})
            totals = was.get("totals")
            if session_file and (not totals or totals.get("total_tokens") != tokens):
                totals = _codex_totals(session_file) or totals
            self.seen[thread] = {"folder": folder or "", "model": model or "", "effort": effort or "",
                                 "began": began or 0, "totals": totals}

    def stop(self, folders=(), sessions=(), since=0.0, expect=0):
        """The row's columns for the trial that just ran, like `usage`, and the
        readings for the raw log. A thread is the trial's if it began at or
        after `since` in one of the trial's folders (`folders`, the agent
        arm's; `sessions`, the names OMAR printed for the dsl arm's)."""
        self._done.set()
        self._watcher.join(timeout=10)
        self.read()
        roots = tuple(os.path.join(os.path.expanduser("~"), ".omar", "sessions", name) + os.sep for name in sessions)
        mine = [r for r in self.seen.values() if r["began"] >= int(since)
                and (r["folder"] in folders or (roots and r["folder"].startswith(roots)))]
        read = [r for r in mine if r["totals"]]
        count = expect or len(folders) or len(mine)
        agents = [{"folder": r["folder"], "model": r["model"], "effort": r["effort"], "usage": r["totals"]}
                  for r in sorted(mine, key=lambda r: r["folder"])]
        detail = {"agents": agents, "other_threads": len(self.seen) - len(mine), "without_record": len(mine) - len(read)}
        if not read:
            return {**{key: "" for key in USAGE}, "metered": f"0/{count}" if count else ""}, detail
        total = lambda key: sum(r["totals"].get(key, 0) for r in read)
        return {"tokens_in": total("input_tokens") - total("cached_input_tokens"), "tokens_out": total("output_tokens"),
                "tokens_cache_read": total("cached_input_tokens"), "tokens_cache_write": total("cache_write_input_tokens"),
                "cost_usd": "",  # Codex records none
                "models": " ".join(sorted({r["model"] for r in mine})), "metered": f"{len(read)}/{count}"}, detail


def stop_dsl(omar_dsl, printed):
    """End the session of a dsl-arm run that failed or was killed, by the name
    OMAR printed when it started it. A run that ends well ends its own; one
    that fails leaves its session's daemon running, with or without agents."""
    for name in re.findall(r"Started session (\S+?);", printed):
        _out([omar_dsl, "down", "-s", name], timeout=20)
        # `down` can hang on a session that is half gone, and its daemon can
        # ignore a polite signal: end the daemon directly, then for certain.
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for line in _out(["pgrep", "-af", "omar session-daemon"]).splitlines():
                pid, *args = line.split()
                if args and args[-1].rstrip("/").endswith(f"/sessions/{name}"):
                    try:
                        os.kill(int(pid), sig)
                    except (OSError, ValueError):
                        pass
            time.sleep(1)


def snapshot():
    """What the machine looks like before a trial: for the ledger."""
    mem = {}
    try:
        for line in open("/proc/meminfo"):
            key, value = line.split(":", 1)
            mem[key] = int(value.split()[0]) // 1024
        load = open("/proc/loadavg").read().split()[0]
    except OSError:
        load = ""
    return {"mem_available_mib": mem.get("MemAvailable", ""), "swap_used_mib":
            (mem["SwapTotal"] - mem["SwapFree"]) if "SwapTotal" in mem else "", "load1": load,
            "stale_agents": stale_agents()}


def lock(name="omar-bench"):
    """Hold this machine for one scheduler. Returns the open lock file, or None
    if another scheduler has it."""
    f = open(os.path.join(os.path.expanduser("~"), f".{name}.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    f.write(str(os.getpid()))
    f.flush()
    return f
