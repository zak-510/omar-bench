"""The scheduler's accounting, with the sweeps and the machine faked: which
trials run, which count, which are listed as not counted and run again.

Run: python3 run/test_schedule.py"""
import collections
import contextlib
import csv
import glob
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report as R  # noqa: E402
import schedule as S  # noqa: E402

tmp = tempfile.mkdtemp()
S.ROOT = tmp
os.makedirs(os.path.join(tmp, "infra"))
open(os.path.join(tmp, "infra", "memlog.sh"), "w").write("")
S.manifest = lambda results, tier: None
S.version_drift = lambda: []
os.environ["CODEX_HOME"] = os.path.join(tmp, "codex-home")   # where Codex's model on the machine is set
os.makedirs(os.environ["CODEX_HOME"])


def pin(model, plugins="false"):
    open(os.path.join(os.environ["CODEX_HOME"], "config.toml"), "w").write(
        f'# the model, and the plugins feature off\nmodel = "{model}"\n\n[features]\nplugins = {plugins}\n\n[tui]\nx = true\n')


pin("gpt-6.1-sol")
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(tmp, "claude-home")   # and Claude Code's
os.makedirs(os.environ["CLAUDE_CONFIG_DIR"])


def pin_claude(model):
    json.dump({"theme": "auto", "model": model}, open(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "settings.json"), "w"))


pin_claude("claude-haiku-5-5")


class Quiet:  # stands in for the memory log and the Codex guard
    def __init__(self, *a, **k):
        pass

    def terminate(self):
        pass


S.subprocess.Popen = Quiet
real_run = subprocess.run
ran = []          # (script, arm, trial) of every sweep started
sweep = {}        # (arm, trial) -> what that sweep does: {"rc": 1} or {"void": "provider: ..."}
limits = []       # scripted claude_limited() answers; default False
codex = []        # scripted codex_quota.state() answers; default: 10% used, working
machine = {"clear": [], "stale": []}  # scripted (found, left) and stale counts per trial; default clean


def fake_run(argv, *a, **k):
    if argv[0] != "python3":
        return real_run(argv, *a, **k)
    arm = argv[argv.index("--arm") + 1]
    trial = int(argv[argv.index("--trials") + 1])
    ran.append((argv[1], arm, trial))
    does = sweep.get((arm, trial), {})
    if "void" in does:
        with open(k["env"]["VOID_FILE"], "a") as f:
            f.write(json.dumps({"unit": "banking", "arm": arm, "trial": trial, "reason": does["void"]}) + "\n")
    return subprocess.CompletedProcess(argv, does.get("rc", 0))


S.subprocess.run = fake_run
asked = []       # the model each limit check named
S.claude_limited = lambda model=None: (asked.append(model), limits.pop(0) if limits else False)[1]
S.codex_quota.state = lambda: codex.pop(0) if codex else {"used": 10, "resets_at": 0, "limited": False}
S.machine.clear = lambda: machine["clear"].pop(0) if machine["clear"] else (0, 0)
S.machine.snapshot = lambda: {"mem_available_mib": 6000, "swap_used_mib": 0, "load1": "0.1",
                              "stale_agents": machine["stale"].pop(0) if machine["stale"] else 0}
S.PAUSE = os.path.join(tmp, "no-pause-yet")   # a run paused on this very machine is none of the tests' business
real_lock = S.machine.lock
S.machine.lock = lambda: open(os.devnull)
S.time.sleep = lambda s: None
S.LimitWatch.run = lambda self: None   # no background polling in the test


def go(tier="haiku55", pilot="4", units="banking,philosophers", fresh=True, until="", more=(), shard=""):
    if fresh:
        kept = {f: open(f).read() for f in glob.glob(os.path.join(tmp, "results", "pilot", "*", "parity.pass"))}
        shutil.rmtree(os.path.join(tmp, "results"), ignore_errors=True)
        for f, text in kept.items():
            os.makedirs(os.path.dirname(f), exist_ok=True)
            open(f, "w").write(text)
    del ran[:]
    sys.argv = (["schedule.py", "--tier", tier, "--units", units] + (["--pilot", pilot] if pilot else [])
                + (["--until", until] if until else []) + list(more) + (["--shard", shard] if shard else []))
    code = None
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            S.main()
    except SystemExit as e:
        code = e.code
    folder = os.path.join(tmp, "results", "pilot" if pilot else "prereg-v8", tier,
                          "shard-{}-of-{}".format(*shard.split("/")) if shard else "")
    read = lambda name: (list(csv.DictReader(open(os.path.join(folder, name))))
                         if os.path.exists(os.path.join(folder, name)) else [])
    return read("schedule.csv"), read("exclusions.csv"), code


def cells(rows):
    return collections.Counter((r["unit"], r["arm"]) for r in rows)


# A fresh run gives every cell its trials, and a restart adds nothing.
rows, excl, code = go()
assert cells(rows) == {(u, a): 4 for u in ("banking", "philosophers") for a in ("agent", "dsl")} and not excl
assert go(fresh=False)[0] == rows
assert rows[0].keys() >= {"cleared", "stale_agents", "mem_available_mib", "load1"}
print("fresh run: 4 trials per cell; a restart adds none")

# A usage limit seen during a trial: that trial is not counted and is run again.
limits[:] = [False, True]   # clear before the first trial, limited after it
rows, excl, code = go()
first = (rows[0]["unit"], rows[0]["arm"])
assert len(excl) == 1 and excl[0]["reason"].startswith("provider: Claude usage limit")
assert (excl[0]["unit"], excl[0]["arm"], excl[0]["trial"]) == (*first, "1")
assert cells(rows)[first] == 5 and sum(cells(rows).values()) == 17
assert [r["trial"] for r in rows if (r["unit"], r["arm"]) == first] == ["1", "2", "3", "4", "5"]
print("a provider limit during a trial: listed, and the cell runs one more")

# A trial the sweep names as not the arm's doing is treated the same, with its reason.
sweep.update({("agent", 2): {"void": "provider: API Error: 529 overloaded"},
              ("dsl", 3): {"void": "harness: the scorer failed: ValueError('x')"}})
rows, excl, code = go(units="banking")
assert sorted((e["arm"], e["trial"], e["reason"].split(":")[0]) for e in excl) == \
    [("agent", "2", "provider"), ("dsl", "3", "harness")], excl
assert cells(rows) == {("banking", "agent"): 5, ("banking", "dsl"): 5}
sweep.clear()
print("a trial the sweep voids: listed with its reason, and run again")

# Codex refusing work when a trial ends: not counted. Refusing before one: wait.
working = {"used": 10, "resets_at": 0, "limited": False}
refusing = {"used": 100, "resets_at": 0, "limited": True}
codex[:] = [working, refusing]            # before and after the first trial
rows, excl, code = go(tier="sol", units="banking")
assert len(excl) == 1 and "Codex was refusing work" in excl[0]["reason"] and sum(cells(rows).values()) == 9
codex[:] = [dict(refusing, used=50), working]    # refusing at the start, then working again
rows, excl, code = go(tier="sol", units="banking")
assert not excl and sum(cells(rows).values()) == 8
# At the stopping rule's 98% nothing more starts.
codex[:] = [working, working, dict(working, used=98)]
rows, excl, code = go(tier="sol", units="banking")
assert len(rows) == 1
del codex[:]
print("codex: a refusal at a trial's end voids it; one before a trial is waited out; 98% stops the run")

# A Codex tier runs only where Codex is set to its model: the dsl arm's agents take the machine's.
rows, excl, code = go(tier="terra", units="banking")
assert "set to gpt-6.1-sol, not gpt-6.1-terra" in str(code) and not ran, code
pin("gpt-6.1-terra")
rows, excl, code = go(tier="terra", units="banking")
assert code is None and sum(cells(rows).values()) == 8, code
assert "set to gpt-6.1-terra, not gpt-6.1-sol" in str(go(tier="sol", units="banking")[2]) and not ran
os.remove(os.path.join(os.environ["CODEX_HOME"], "config.toml"))
assert "set to no model" in str(go(tier="sol", units="banking")[2]) and not ran
pin("gpt-6.1-sol")
print("a codex tier: refused where the machine's Codex is set to another model, or to none")

# Nor where Codex's plugins feature is on, as it is unless the machine's setting switches it off (prereg-v16): the
# plain arms' sessions would be sent their list of skills again and again.
pin("gpt-6.1-sol", plugins="true")
assert "plugins feature is on" in str(go(tier="sol", units="banking")[2]) and not ran
open(os.path.join(os.environ["CODEX_HOME"], "config.toml"), "w").write('model = "gpt-6.1-sol"\n[tui]\nplugins = false\n')
assert "plugins feature is on" in str(go(tier="sol", units="banking")[2]) and not ran   # said of another table
pin("gpt-6.1-sol")
assert go(tier="sol", units="banking")[2] is None and S.codex_plugins() is False
assert go(units="banking")[2] is None   # a Claude tier does not ask
print("a codex tier: refused where Codex's plugins feature is on")

# The same for Claude: every dsl-arm agent runs on the model the machine is set to.
pin_claude("claude-sonnet-5-5")
assert "set to claude-sonnet-5-5, not claude-haiku-5-5" in str(go(units="banking")[2]) and not ran
os.remove(os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "settings.json"))
assert "set to no model" in str(go(units="banking")[2]) and not ran
pin_claude("claude-haiku-5-5")
print("a claude tier: refused where the machine's Claude Code is set to another model")

# The Opus tiers (prereg-v17, prereg-v18-opus56) are refused on a machine set to Haiku, run on one set to their own
# model, and every check for a usage limit asks the run's own model.
for tier, model in (("opus55", "claude-opus-5-5"), ("opus56", "claude-opus-5-6")):
    assert f"set to claude-haiku-5-5, not {model}" in str(go(tier=tier, units="banking")[2]) and not ran
    pin_claude(model)
    del asked[:]
    rows, excl, code = go(tier=tier, units="banking")
    assert code is None and len(rows) == 8 and asked and set(asked) == {model}, (code, len(rows), set(asked))
    pin_claude("claude-haiku-5-5")
    del asked[:], ran[:]
assert go(units="banking")[2] is None and set(asked) == {"claude-haiku-5-5"}, set(asked)
print("the opus tiers: refused on a machine set to another model; limit checks ask the run's own model")

# A deadline that comes while a usage limit is being waited out: no trial starts past it.
real_gmtime, clock = time.gmtime, [time.time()]
S.time.gmtime = lambda t=None: real_gmtime(clock[0] if t is None else t)
S.time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)   # a wait moves the clock on
at = lambda secs: time.strftime("%Y-%m-%dT%H:%M", real_gmtime(clock[0] + secs))
limits[:] = [True] * 6
rows, excl, code = go(units="banking", until=at(900))
assert not ran and not rows and not excl, (ran, rows, excl)
# One that comes between trials stops the run as before, and what ran counts.
del limits[:]
S.subprocess.run = lambda argv, *a, **k: (clock.__setitem__(0, clock[0] + 600), fake_run(argv, *a, **k))[1]  # ten-minute trials
rows, excl, code = go(units="banking", until=at(900))
assert len(rows) == 2 and not excl, rows
S.subprocess.run, S.time.gmtime, S.time.sleep = fake_run, real_gmtime, lambda s: None
print("a deadline: nothing starts past it, between trials or after a wait")

# Agents left over from an earlier trial: cleared, and recorded. If they will
# not stop, the trial is not started (and keeps its number); three in a row stop the run.
machine["clear"][:] = [(6, 0), (6, 2)]     # six found and cleared before trial 1; two survive before trial 2
rows, excl, code = go(units="banking")
assert rows[0]["cleared"] == "6" and rows[0]["rc"] == "0" and rows[1]["rc"] == "unclean" and not excl, rows[:2]
assert cells([r for r in rows if r["rc"] == "0"]) == {("banking", "agent"): 4, ("banking", "dsl"): 4}
assert sorted(int(r["trial"]) for r in rows if r["rc"] == "0" and r["arm"] == rows[1]["arm"]) == [1, 2, 3, 4]
machine["stale"][:] = [3, 3, 3, 3]
rows, excl, code = go(units="banking")
assert "keeps agents alive" in str(code) and [r["rc"] for r in rows] == ["unclean"] * 3 and not ran
del machine["stale"][:]
print("an unclean machine: the trial waits its turn again; three in a row stop the run")

# A paused run starts no trial while the pause file is there, and goes on in the same order when it is gone. A
# deadline that comes during the pause still stops the run.
S.PAUSE = os.path.join(tmp, "pause")
unpaused = [(r["unit"], r["arm"], r["trial"]) for r in go(units="banking")[0]]
waits = []


def lift_after_three(secs):
    waits.append(secs)
    if len(waits) == 3 and os.path.exists(S.PAUSE):
        os.remove(S.PAUSE)


open(S.PAUSE, "w").close()
S.time.sleep = lift_after_three
rows, excl, code = go(units="banking")
assert waits[:3] == [60, 60, 60] and [(r["unit"], r["arm"], r["trial"]) for r in rows] == unpaused and not excl
open(S.PAUSE, "w").close()
clock[0] = time.time()
S.time.gmtime = lambda t=None: real_gmtime(clock[0] if t is None else t)
S.time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)   # a wait moves the clock on
rows, excl, code = go(units="banking", until=at(900))
S.time.gmtime, S.time.sleep = real_gmtime, lambda s: None
os.remove(S.PAUSE)
assert not rows and not ran, rows
print("a pause file: no trial starts while it is there; the order is unchanged; a deadline still ends the run")

# A sweep that crashes scores nothing: the trial is tried again, and three crashes stop the run.
sweep.update({(arm, 1): {"rc": 1} for arm in ("agent", "dsl")})
rows, excl, code = go(units="banking")
assert "failed 3 times in a row" in str(code) and len(rows) == 3 and not excl
sweep.clear()
print("a crashing sweep: retried, then the run stops")

# Counted runs need a clean tagged commit, and write under that tag.
open(os.path.join(tmp, "REVISION"), "w").write("abc123 dirty ")
assert "clean, tagged commit" in str(go(pilot="")[2])
open(os.path.join(tmp, "REVISION"), "w").write("abc123 tag:prereg-v8 ")
# A counted run starts only once the parity audit has passed for this tier and this very tree.
def passed(revision, tier="haiku55"):
    path = os.path.join(tmp, "results", "pilot", tier, "parity.pass")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(revision)
assert "no parity audit" in str(go(pilot="", units="philosophers-90")[2]) and not ran
passed("another tree")
assert "no parity audit" in str(go(pilot="", units="philosophers-90", fresh=False)[2]) and not ran
passed("abc123 tag:prereg-v8"), passed("abc123 tag:prereg-v8", "sol")
print("a counted run: refused until the audit has passed for its own tree")
shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "versions.env"), tmp)
rows, excl, code = go(pilot="", units="philosophers-90")
assert code is None and cells(rows) == {("philosophers-90", "agent"): 30, ("philosophers-90", "dsl"): 30}
assert os.path.isdir(os.path.join(tmp, "results", "prereg-v8", "haiku55"))
# A folder whose ledger another version wrote is refused, not appended to.
ledger = os.path.join(tmp, "results", "prereg-v8", "haiku55", "schedule.csv")
open(ledger, "w").write("unit,arm,trial,started_at,secs,rc,used_before,used_after\n")
assert "another version" in str(go(pilot="", units="philosophers-90", fresh=False)[2])
print("counted runs: refused unless clean and tagged; results under results/<tag>/; an older ledger is refused")

# Philosophers at three lengths (prereg-v15): the dsl arm of each job and the plain arms of its matched job, as many
# trials a cell as the run names. A unit named with its arm is kept in that arm only, so the bare arm's earlier
# protocols stay out.
LENGTHS = ("philosophers:dsl,philosophers-90:dsl,philosophers-270:dsl,"
           "philosophers-matched,philosophers-90-matched,philosophers-270-matched")
rows, excl, code = go(pilot="", units=LENGTHS, more=["--arms", "bare,remind,dsl", "--trials", "20"])
assert code is None and not excl
assert cells(rows) == {**{(job, "dsl"): 20 for job, _ in S.plan.LENGTHS.values()},
                       **{(matched, arm): 20 for _, matched in S.plan.LENGTHS.values() for arm in ("bare", "remind")}}, cells(rows)
assert S.plan.LENGTH_TRIALS == 20 and sorted(S.plan.LENGTHS) == [30, 90, 270]
# Two machines share the same order, and between them run every trial once.
both = collections.Counter()
for i in (0, 1):
    rows, excl, code = go(pilot="", units=LENGTHS, more=["--arms", "bare,remind,dsl", "--trials", "20"], shard=f"{i}/2",
                          fresh=not i)
    assert code is None and len(rows) == 90, len(rows)
    both.update(cells(rows))
assert set(both.values()) == {20} and len(both) == 9, both
print("philosophers at three lengths: nine cells of 20 trials, none of the earlier protocols, split over two machines")

# The Codex runs again (prereg-v16): the five jobs in the dsl arm and their matched jobs in the plain arms, with the
# plan's own trials, and none of the earlier protocols.
AGAIN = ("banking:dsl,boundedbuffer:dsl,philosophers:dsl,philosophers-90:dsl,philosophers-270:dsl,"
         "banking-matched,boundedbuffer-matched,philosophers-matched,philosophers-90-matched,philosophers-270-matched")
rows, excl, code = go(tier="sol", pilot="", units=AGAIN, more=["--arms", "bare,remind,dsl"])
want = {"banking": 60, "boundedbuffer": 60, "philosophers": 60, "philosophers-90": 30, "philosophers-270": 20}
assert code is None and not excl
assert cells(rows) == {**{(job, "dsl"): n for job, n in want.items()},
                       **{(job + "-matched", arm): n for job, n in want.items() for arm in ("bare", "remind")}}, cells(rows)
assert len(rows) == 690
print("the codex runs again: fifteen cells and 690 trials a model, none of the earlier protocols")

# OMAR against two message boards (prereg-v19): the same five jobs in three arms, split over two machines.
pin("gpt-6-luna")
passed("abc123 tag:prereg-v8", "luna")
rows, excl, code = go(tier="luna", pilot="", units=AGAIN, more=["--arms", "board-handoff,board-named,dsl"])
pin("gpt-6.1-sol")
assert code is None and not excl and len(rows) == 1230, (code, len(rows))
want.update(banking=120, boundedbuffer=120, philosophers=120)
assert cells(rows) == {**{(job, "dsl"): n for job, n in want.items()},
                       **{(job + "-matched", arm): n for job, n in want.items() for arm in ("board-handoff", "board-named")}}, cells(rows)
both = collections.Counter()
for i in (0, 1):
    rows, excl, code = go(tier="sol", pilot="", units=AGAIN, more=["--arms", "board-handoff,board-named,dsl"], shard=f"{i}/2", fresh=not i)
    assert code is None and not excl and len(rows) == 270, (code, len(rows))
    both.update(cells(rows))
want.update({"banking": 50, "boundedbuffer": 50, "philosophers": 50, "philosophers-90": 20, "philosophers-270": 10})
assert both == {**{(job, "dsl"): n for job, n in want.items()},
                **{(job + "-matched", arm): n for job, n in want.items() for arm in ("board-handoff", "board-named")}}, both
print("omar against two message boards: fifteen cells, 1,230 trials on luna and 540 on sol, split over two machines")

# One scheduler per machine.
S.machine.lock = lambda: None
assert "another scheduler" in str(go()[2]) and not ran
print("a second scheduler on the machine: refused")

# What counts as an agent left over from an earlier trial, and what does not.
proc = os.path.join(tmp, "proc")
def process(pid, name, where, age):
    d = os.path.join(proc, str(pid))
    os.makedirs(d)
    os.symlink(where, os.path.join(d, "cwd"))
    open(os.path.join(d, "comm"), "w").write(name + "\n")
    os.utime(d, (time.time() - age, time.time() - age))
process(40, "claude", "/home/ubuntu/.omar/sessions/calm-otter/workspaces/x/worktree", 9000)   # an old agent of OMAR's
process(41, "omar", "/home/ubuntu/.omar/sessions/calm-otter/workspaces/x/worktree", 9000)     # the runner over it
process(42, "codex", "/home/ubuntu/wd/luna/agents/bare-banking-matched-t3-179/node-2", 7000)  # an old plain agent
process(43, "claude", "/home/ubuntu/wd/haiku55/agents/bare-banking-matched-t4-180/node-1", 12)  # one just started
process(44, "codex", "/home/ubuntu/omar-bench-v8", 7000)       # reads Codex's usage
process(45, "claude", "/home/ubuntu/wd/haiku55", 90)           # the check for a usage limit
process(46, "python3", "/home/ubuntu", 99999)
process(47, "omar", "/gone", 7000)                             # the daemon of a session whose run was killed: it keeps
os.remove(os.path.join(proc, "47", "cwd"))                      # its folder from others
open(os.path.join(proc, "47", "cmdline"), "w").write("/x/omar\0session-daemon\0/x\0")
real_proc, S.machine.PROC = S.machine.PROC, proc
assert set(S.machine.left_behind()) == {40, 41, 42, 43, 47} and S.machine.stale_agents() == 2, S.machine.left_behind()
S.machine.PROC = real_proc
for text, provider in (("You've hit your 5-hour limit · resets 5:10am (UTC)", True), ("Usage limit reached", True),
                       ("API Error: 529 overloaded_error", True), ("full P1-3: the buffer limit is reached", False),
                       ("the buffer is overloaded with items", False), ("", False)):
    assert bool(S.machine.PROVIDER.search(text)) == provider, text
assert S.machine.trouble(end="no-reply", evidence="⚠ Usage limit reached · limit resets 5:10am") == "provider"
assert S.machine.trouble(end="no-reply", evidence="❯ ") == "runtime"
assert S.machine.trouble(end="deadline", silent_secs=30) == "" and S.machine.trouble(end="done") == ""
print("leftover agents and provider phrases: told apart")

# What a trial's agents used, read from the agent CLI's own per-folder record:
# only the records of sessions that started during the trial are the trial's.
os.environ["HOME"] = tmp
began = time.time() - 60
use = lambda out: {"inputTokens": 5, "outputTokens": out, "cacheReadInputTokens": 900, "cacheCreationInputTokens": 40, "costUSD": 0.02}
record = lambda model, out, started: {"lastModelUsage": {model: use(out)}, "lastStartTime": int(started * 1000), "lastSessionId": "id"}
session = tmp + "/.omar/sessions/calm-otter/workspace-history/"
json.dump({"projects": {
    "/wd/agents/mass12ab-actor-1": record("claude-haiku-5-5", 100, began + 5),
    "/wd/agents/mass12ab-actor-2": record("claude-haiku-5-5", 300, began + 6),
    "/wd/agents/mass12ab-actor-3": {"lastGracefulShutdown": False},                # ended before it wrote its record
    "/wd/agents/massffff-actor-1": record("claude-haiku-5-5", 999, began + 7),      # another trial's folder
    session + "new/repository.git": record("claude-haiku-5-5", 7, began + 5),
    session + "old/repository.git": record("claude-sonnet-5-5", 5000, began - 3600),  # an earlier run, same session name
}}, open(os.path.join(tmp, ".claude.json"), "w"))
folders = [f"/wd/agents/mass12ab-actor-{i}" for i in (1, 2, 3)]
used, detail = S.machine.usage(folders, since=began, settle=2)
assert used == {"tokens_in": 10, "tokens_out": 400, "tokens_cache_read": 1800, "tokens_cache_write": 80,
                "cost_usd": 0.04, "models": "claude-haiku-5-5", "metered": "2/3"}, used
assert [a["folder"][-7:] for a in detail["agents"]] == ["actor-1", "actor-2"] and detail["without_record"] == 1, detail
# OMAR used this session name before: the earlier run's agents are not this trial's.
used, detail = S.machine.usage(sessions=["calm-otter"], since=began, expect=1, settle=2)
assert (used["models"], used["tokens_out"], used["metered"]) == ("claude-haiku-5-5", 7, "1/1"), used
assert detail["earlier_records"] == 1 and len(detail["agents"]) == 1, detail
# One agent short of the five a dsl program has.
assert S.machine.usage(sessions=["calm-otter"], since=began, expect=5, settle=1)[0]["metered"] == "1/5"
# A trial that started after every record: none of them is its own.
used, detail = S.machine.usage(folders, since=began + 3600, settle=1)
assert used == {**{k: "" for k in S.machine.USAGE}, "metered": "0/3"} and detail["earlier_records"] == 2, (used, detail)
print("token use: read per agent, per trial, with the model it ran on; earlier runs' records left out")

# Codex keeps its record of an agent only while the agent lives, so it is read
# during the trial and the last reading of each thread is kept.
import sqlite3  # noqa: E402
codex = sqlite3.connect(os.path.join(os.environ["CODEX_HOME"], "state_5.sqlite"))
codex.execute("create table threads (id text primary key, cwd text, model text, reasoning_effort text, "
              "tokens_used integer, rollout_path text, created_at integer)")


def thread(name, folder, tokens, started, model="gpt-6-luna", session_file=True):
    path = os.path.join(os.environ["CODEX_HOME"], name + ".jsonl")
    if session_file:
        totals = {"input_tokens": tokens - 10, "cached_input_tokens": tokens - 110, "cache_write_input_tokens": 0,
                  "output_tokens": 10, "reasoning_output_tokens": 4, "total_tokens": tokens}
        count = lambda info: json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": info}}) + "\n"
        open(path, "w").write(count({"total_token_usage": {**totals, "total_tokens": 1}}) + count({"total_token_usage": totals})
                              + count(None) + json.dumps({"type": "response_item", "payload": {"type": "message"}}) + "\n")
    codex.execute("insert or replace into threads values (?,?,?,?,?,?,?)",
                  (name, folder, model, None, tokens, path, int(started)))
    codex.commit()


thread("earlier", folders[0], 9000, began - 3600)   # an agent of an earlier trial that was left alive
meter = S.machine.CodexMeter(every=3600)            # read by hand here, not on its timer
thread("a1", folders[0], 1000, began + 5)
thread("a2", folders[1], 2000, began + 6)
thread("a3", folders[2], 300, began + 7, session_file=False)   # nothing written for it yet
thread("x1", "/wd/agents/massffff-actor-1", 700, began + 8)    # not one of this trial's folders
meter.read()
thread("a1", folders[0], 1500, began + 5)           # it worked on
meter.read()
codex.execute("delete from threads where id = 'a1'")           # OMAR ends the agent, and its record goes
codex.commit()
os.remove(os.path.join(os.environ["CODEX_HOME"], "a1.jsonl"))
used, detail = meter.stop(folders, since=began)
assert used == {"tokens_in": 200, "tokens_out": 20, "tokens_cache_read": 1390 + 1890, "tokens_cache_write": 0,
                "cost_usd": "", "models": "gpt-6-luna", "metered": "2/3"}, used
assert (detail["without_record"], detail["other_threads"], len(detail["agents"])) == (1, 1, 3), detail
# The dsl arm's agents are found by the session name OMAR printed, and a trial that began later has none of them.
thread("d1", tmp + "/.omar/sessions/calm-otter/workspace/w1", 400, began + 9, model="gpt-6.1-sol")
meter = S.machine.CodexMeter(every=3600)
thread("d2", tmp + "/.omar/sessions/calm-otter/workspace/w2", 500, began + 9, model="gpt-6.1-sol")
used, detail = meter.stop(sessions=["calm-otter"], since=began, expect=5)
assert (used["models"], used["tokens_out"], used["metered"], detail["other_threads"]) == ("gpt-6.1-sol", 10, "1/5", 0), (used, detail)
meter = S.machine.CodexMeter(every=3600)
thread("a4", folders[0], 100, began + 10)
assert meter.stop(folders, since=began + 3600)[0] == {**{k: "" for k in S.machine.USAGE}, "metered": "0/3"}
codex.close()
print("codex token use: read while the agents live, the last reading kept, earlier agents left out")

# The report's test of all a model's benchmarks together, stratified by benchmark.
# With one benchmark it is the Fisher test; with several, what counting every
# way the failures could have fallen gives.
for one in ((3, 32, 0, 30), (4, 20, 2, 25), (0, 9, 0, 9)):
    assert abs(R.stratified([one]) - R.fisher(*one)) < 1e-12, one


def by_counting(strata):
    ways = collections.Counter({0: 1})   # failures in the agent arm -> ways of dealing the trials to the arms
    for fa, na, fd, nd in strata:
        failed = [True] * (fa + fd) + [False] * (na + nd - fa - fd)
        deal = collections.Counter(sum(arm) for arm in itertools.combinations(failed, na))
        both = collections.Counter()
        for a, n in ways.items():
            for x, m in deal.items():
                both[a + x] += n * m
        ways = both
    seen = sum(s[0] for s in strata)
    return sum(n for x, n in ways.items() if x >= seen) / sum(ways.values())


for some in ([(2, 4, 1, 3), (1, 3, 1, 4)], [(1, 5, 0, 4), (0, 3, 2, 3), (2, 2, 0, 5)]):
    assert abs(R.stratified(some) - by_counting(some)) < 1e-12, some
# Three benchmarks with every failure in the agent arm, as the report prints them.
out = os.path.join(tmp, "report")
os.makedirs(out)
with open(os.path.join(out, "savina-test.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["model", "bench", "arm", "trial", "cause", "started_at", "secs"])
    for bench, (failed, agent, dsl) in {"banking": (1, 20, 25), "boundedbuffer": (2, 20, 22), "philosophers": (3, 30, 30)}.items():
        for arm, n in (("agent", agent), ("dsl", dsl)):
            for k in range(n):
                w.writerow(["m", bench, arm, k + 1, "safety" if arm == "agent" and k < failed else "success",
                            f"2026-11-24T00:{k:02d}:00", 60])
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([out])
assert ("all 3 together           failures, agent vs dsl: 6/70 vs 0/77, one-sided exact test stratified by benchmark "
        "(primary from prereg-v11) p = 0.012") \
    in printed.getvalue(), printed.getvalue()
print("the report: one test over a model's benchmarks, stratified by benchmark")
# The same three benchmarks in the plain arms, each job in the protocol the dsl arm's coordinator follows (its
# matched variant where it has one): the same test, primary for the bare arm and secondary for the remind arm.
def plain(text, arm):
    return "".join(line.replace(",agent,", f",{arm},").replace("m,philosophers,", "m,philosophers-matched,")
                   .replace("m,boundedbuffer,", "m,boundedbuffer-matched,").replace("m,banking,", "m,banking-matched,") + "\n"
                   for line in text.splitlines() if ",agent," in line)


bare = os.path.join(tmp, "report-bare")
os.makedirs(bare)
with open(os.path.join(out, "savina-test.csv")) as f, open(os.path.join(bare, "savina-test.csv"), "w") as g:
    rows = f.read()
    dsl = "".join(line + "\n" for line in rows.splitlines() if ",agent," not in line)  # the header and the dsl arm
    # An earlier tag's protocol, in the bare arm alone: tested by itself, in no test together. One of its two
    # failures broke no rule.
    earlier = "".join(f"m,philosophers,bare,{k + 1},{('safety', 'noncompletion')[k] if k < 2 else 'success'},"
                       f"2026-11-24T00:{k:02d}:00,60\n" for k in range(20))
    # The 90-round job, in its matched variant: tested by itself too.
    longer = "".join(f"m,{bench},{arm},{k + 1},{'safety' if arm == 'bare' and k < 1 else 'success'},2026-11-24T00:{k:02d}:00,60\n"
                     for bench, arm in (("philosophers-90-matched", "bare"), ("philosophers-90", "dsl")) for k in range(10))
    g.write(dsl + plain(rows, "bare") + plain(rows, "remind") + earlier + longer)
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([bare])
text = printed.getvalue()
assert ("all 3 together           failures, bare vs dsl: 6/70 vs 0/77, one-sided exact test stratified by benchmark "
        "(primary from prereg-v14) p = 0.012; leaving runtime failures out: 6/70 vs 0/77, p = 0.012; "
        "a rule broken: 6/70 vs 0/77, p = 0.012") in text, text
assert ("all 3 together           failures, remind vs dsl: 6/70 vs 0/77, one-sided exact test stratified by benchmark "
        "(secondary) p = 0.012") in text, text
assert "philosophers-matched     failures, bare vs dsl of philosophers: 3/30 vs 0/30, one-sided Fisher p = 0.119" in text, text
assert ("philosophers             failures, bare vs dsl: 2/20 vs 0/30, one-sided Fisher p = 0.155; leaving runtime "
        "failures out: 2/20 vs 0/30, p = 0.155; a rule broken: 1/20 vs 0/30, p = 0.400") in text, text
# A failed trial that lost a message is filed under protocol; if it also broke a rule, it is counted as having.
assert R.broke_a_rule({"cause": "protocol", "overflows": "2"}) and not R.broke_a_rule({"cause": "protocol", "overflows": "0"})
assert R.broke_a_rule({"cause": "safety"}) and not R.broke_a_rule({"cause": "noncompletion", "safety_violations": ""})
assert "philosophers-90-matched  failures, bare vs dsl of philosophers-90: 1/10 vs 0/10, one-sided Fisher p = 0.500" in text, text
assert "all 4 together" not in text, text
assert not [line for line in text.splitlines() if line.startswith("m ") and "-matched" in line and " dsl " in line], text
assert sorted(u.name for u in S.plan.bare("remind")) == sorted(R.spec.MATCHED)
# The bare arm also runs every job in its earlier protocol, but for the 270-round one (prereg-v15).
assert {u.name for u in S.plan.bare()} - {u.name for u in S.plan.bare("remind")} == \
    set(R.spec.MATCHED.values()) - {"philosophers-270"}
print("the report: the plain arms in the matched jobs, and the earlier protocols apart")

# Tokens per correct trial: every counted trial's tokens, failed ones too, over the trials that succeeded.
cost = os.path.join(tmp, "report-cost")
os.makedirs(cost)
with open(os.path.join(cost, "savina-test.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["model", "bench", "arm", "trial", "cause", "started_at", "secs", "tokens_in", "tokens_out",
                "tokens_cache_read", "tokens_cache_write", "cost_usd", "models", "metered"])
    for bench, arm, causes, used in (("banking", "bare", ["success", "safety"], 300), ("banking", "dsl", ["success"] * 2, 100),
                                     ("banking", "remind", ["success"] * 2, 360), ("philosophers", "dsl", ["success"] * 2, 200),
                                     ("philosophers-matched", "bare", ["success", "noncompletion"], 220)):
        for k, cause in enumerate(causes):
            w.writerow(["m", bench, arm, k + 1, cause, f"2026-12-03T00:0{k}:00", 60, 0, used, 0, 0, "", "m", "6/6"])
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([cost])
for line in ("bare arm over dsl arm: 3.00x the output tokens, 3.00x all tokens; per correct trial 6.00x (600 against 100)",
             "remind arm over dsl arm: 3.60x the output tokens, 3.60x all tokens; per correct trial 3.60x (360 against 100)",
             "remind arm over bare arm: 1.20x the output tokens, 1.20x all tokens; per correct trial 0.60x (360 against 600)",
             "bare arm over dsl arm of philosophers: 1.10x the output tokens, 1.10x all tokens; per correct trial 2.20x "
             "(440 against 200)"):
    assert line in printed.getvalue(), (line, printed.getvalue())
print("the report: tokens per correct trial")

# Philosophers by length (prereg-v15): the share of the bare arm's tokens that the dsl arm saves, at each length, and
# whether it is larger at the longer one. A run that names 20 trials a cell is short of none of them at 20.
by_length = os.path.join(tmp, "report-length")
os.makedirs(by_length)
with open(os.path.join(by_length, "savina-test.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["model", "bench", "arm", "trial", "cause", "started_at", "secs", "tokens_in", "tokens_out",
                "tokens_cache_read", "tokens_cache_write", "cost_usd", "models", "metered"])
    for rounds, bare_used, dsl_used in ((30, 1000, 900), (90, 3000, 2100), (270, 9000, 4500)):
        job, matched = S.plan.LENGTHS[rounds]
        for bench, arm, used in ((matched, "bare", bare_used), (matched, "remind", bare_used * 1.2), (job, "dsl", dsl_used)):
            for k in range(20):
                w.writerow(["m", bench, arm, k + 1, "success", f"2026-12-15T00:{k:02d}:00", 60, 0, used + (k % 5 - 2) * 10,
                            0, 0, "", "m", "6/6"])
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([by_length], 20)
text = printed.getvalue()
assert "UNDERPOWERED" not in text and " bare     20   20    0   20 " in text, text
for line in ("m                  bare    30 rounds: dsl saves  10.0% [", "m                  bare   270 rounds: dsl saves  50.0% [",
             "bare   the saving at 270 rounds over 30: +40.0 points, one-sided bootstrap p = 0.0001 (primary from prereg-v15)",
             "bare   the saving at 90 rounds over 30: +20.0 points, one-sided bootstrap p = 0.0001\n",
             "remind the saving at 270 rounds over 90: +16.7 points, one-sided bootstrap p = 0.0001\n",
             "(20 bare and 20 dsl trials)"):
    assert line in text, (line, text)
# Without the run's own number, the plan's 60 and 30 trials stand and the same cells are short of them.
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([by_length])
assert printed.getvalue().count("UNDERPOWERED") == 6, printed.getvalue()
# No growth: the test says so.
flat = os.path.join(tmp, "report-flat")
os.makedirs(flat)
with open(os.path.join(by_length, "savina-test.csv")) as f, open(os.path.join(flat, "savina-test.csv"), "w") as g:
    g.write("".join(line for line in f if "philosophers-270" not in line and "-90" not in line))
    for k in range(20):
        g.write(f"m,philosophers-270-matched,bare,{k + 1},success,2026-12-15T00:{k:02d}:00,60,0,{9000 + (k % 5 - 2) * 10},0,0,,m,6/6\n")
        g.write(f"m,philosophers-270,dsl,{k + 1},success,2026-12-15T00:{k:02d}:00,60,0,{8100 + (k % 5 - 2) * 10},0,0,,m,6/6\n")
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([flat], 20)
found = [line for line in printed.getvalue().splitlines() if "the saving at 270 rounds over 30" in line]
assert len(found) == 1 and "+0.0 points" in found[0] and 0.2 < float(found[0].split("p = ")[1].split()[0]) < 0.8, found
print("the report: what the dsl arm saves by the job's length, and the test that it grows")

# What the dsl arm saves by job and over a model's jobs (prereg-v18), each job weighing the same: 10%, 30% and 50% are
# 30% over the three. An arm that saves nothing over them is not found to save. Turns and calls come off the meter.
for line in ("m                  bare   philosophers-90   dsl saves  30.0% [", "m                  bare   over the 3 jobs   dsl saves  30.0% ["):
    assert line in text, (line, text)
over = [line for line in text.splitlines() if " over the 3 jobs " in line]
assert len(over) == 2 and over[0].endswith("one-sided bootstrap p = 0.0001 (primary from prereg-v18)") and "(primary" not in over[1], over
same = os.path.join(tmp, "report-same")
os.makedirs(same)
with open(os.path.join(same, "savina-test.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["model", "bench", "arm", "trial", "cause", "started_at", "secs", "tokens_in", "tokens_out", "tokens_cache_read",
                "tokens_cache_write", "cost_usd", "models", "metered", "model_calls", "turns", "tool_calls"])
    for job, more in (("banking", 1.2), ("boundedbuffer", 0.8)):
        for bench, arm, used, turns in ((job + "-matched", "bare", 1000, 60), (job, "dsl", 1000 * more, 30)):
            for k in range(20):
                w.writerow(["m", bench, arm, k + 1, "success", f"2026-12-22T00:{k:02d}:00", 60, 0, used + (k % 5 - 2) * 10, 0, 0, "", "m",
                            "6/6", turns + (k == 3), turns, '{"Bash": 1}' if k == 3 else ""])
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([same], 20)
text = printed.getvalue()
over = [line for line in text.splitlines() if " over the 2 jobs " in line]
assert len(over) == 1 and "dsl saves   0.0%" in over[0] and 0.2 < float(over[0].split("p = ")[1].split()[0]) < 0.8, over
assert "m                  banking                  dsl    turns   30.0 (30 to 30), calls   30.1 (30 to 31), 1.00 a turn; tools Bash 1" in text, text
print("the report: what the dsl arm saves by job and over the jobs; turns and model calls")

# The message board arms go through the same tests as the bare one (prereg-v19).
boards = os.path.join(tmp, "report-board")
os.makedirs(boards)
with open(os.path.join(boards, "savina-test.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["model", "bench", "arm", "trial", "cause", "started_at", "secs", "tokens_in", "tokens_out", "tokens_cache_read",
                "tokens_cache_write", "cost_usd", "models", "metered", "wrong_answers"])
    for job in R.JOBS:
        for bench, arm, cached, wrote, lost in ((job + "-matched", "board-handoff", 500, 200, 4), (job + "-matched", "board-named", 800, 200, 4), (job, "dsl", 600, 100, 0)):
            for k in range(60):  # more than planned: the first 50 count, 20 and 10 of the long jobs
                w.writerow(["gpt-6.1-sol", bench, arm, k + 1, "safety" if k < lost else "success", f"2026-12-29T00:{k:02d}:00", 60, 0, wrote, cached + (k % 5 - 2) * 10, 0,
                            "", "gpt-6.1-sol", "6/6", int(arm == "board-named" and job == "philosophers" and k == 7)])
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([boards])
text = printed.getvalue()
for line in ("banking-matched          board-named   50   60    0   50 ", "philosophers-270-matched board-named   10   60    0   10 ",
             "failures, board-named vs dsl of banking: 4/50 vs 0/50, one-sided Fisher p = 0.059",
             "all 3 together           failures, board-handoff vs dsl: 12/150 vs 0/150, one-sided exact test stratified by benchmark (primary from prereg-v19) p = 0.000",
             "all 3 together           failures, board-named vs dsl: 12/150 vs 0/150, one-sided exact test stratified by benchmark (secondary) p = 0.000",
             "a rule broken: 12/150 vs 0/150, p = 0.000; difference +8.0 points [+3.8, +13.5]",
             "board-handoff over the 5 jobs   dsl saves   0.0% [", "board-named over the 5 jobs   dsl saves  30.0% [", "COST SAVED, by job and over a model's jobs",
             "board-named the same, only over the runs that went right: dsl saves  30.1%",
             "gpt-6.1-sol        board-named 1 of 7,500\n", "gpt-6.1-sol        dsl    0 of 7,500\n"):
    assert line in text, (line, text)
# As many tokens, half of them written: at $0.10 a cached and $10 a written token (a million of each), $2,050 against $1,060.
over = [line for line in text.splitlines() if " over the 5 jobs " in line]
assert [("board-handoff" in line, "primary from prereg-v19" in line) for line in over] == [(False, False), (True, True)] * 2, over  # tokens, then cost
assert "board-handoff over the 5 jobs   dsl saves  48.3% [48.3%, 48.3%]" in over[3], over
print("the report: the message board arms, in the same tests as the bare one")

# A board run that failed before every agent had a turn counts with what it used, but not one whose agent never answered.
# --again puts the runs made again in the place of those that ended on an empty board, and of no others.
early, anew = os.path.join(tmp, "report-early"), os.path.join(tmp, "report-early-again")
def boards_of(folder, runs):  # noqa: E302
    os.makedirs(folder)
    with open(os.path.join(folder, "savina-test.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "bench", "arm", "trial", "cause", "end", "turns", "started_at", "secs", "tokens_in", "tokens_out", "tokens_cache_read",
                    "tokens_cache_write", "cost_usd", "models", "metered"])
        for k, (bench, arm, cause, end, turns, used, metered) in enumerate(runs):
            w.writerow(["gpt-6.1-sol", bench, arm, k + 1, cause, end, turns, f"2026-12-29T{k // 60:02d}:{k % 60:02d}:00", 60, 0, 0, used, 0, "", "gpt-6.1-sol", metered])
empty_run = ("banking-matched", "board-named", "noncompletion", "quiet", 1, 100, "1/6")
right = [(job + "-matched", "board-named", "success", "done", 40, 1000, "6/6") for job in R.JOBS[:3]]
boards_of(early, [empty_run] * 5 + [("banking-matched", "board-named", "safety", "done", 9, 100, "4/6"), ("banking-matched", "board-named", "runtime", "no-reply", 1, 100, "1/6")]
          + right[:1] * 43 + right[1:2] * 50 + right[2:] * 50 + [(job, "dsl", "success", "", 30, 600, "5/5") for job in R.JOBS[:3] for _ in range(50)])
boards_of(anew, right[:1] * 4 + [("banking-matched", "board-named", "safety", "done", 40, 1000, "6/6")])
for again, lines in (((), ("failures, board-named vs dsl: 7/150 vs 0/150", "board-named banking           dsl saves  32.6% [", "(49 board-named and 50 dsl trials)")),
                     ([anew], ("(gpt-6.1-sol banking-matched board-named: 5 of the 5 runs that our board spoiled are given as made again)",
                               "failures, board-named vs dsl: 3/150 vs 0/150", "board-named banking           dsl saves  38.9% ["))):
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        R.savina([early], again=again)
    for line in lines:  # 600 against (43 x 1,000 + 6 x 100) / 49 = 890; then against (48 x 1,000 + 100) / 49 = 982
        assert line in printed.getvalue(), (line, printed.getvalue())
# A run that run/again.py names, here a right one in which the board called an agent for nothing, is replaced as well.
import again as A  # noqa: E402
spoilt = os.path.join(tmp, "report-spoilt")
os.makedirs(os.path.join(spoilt, "board-handoff-calls"))
with open(os.path.join(spoilt, "savina-boundedbuffer-matched-gpt-6-luna-board-handoff.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["model", "bench", "arm", "trial", "cause", "end", "turns"])
    w.writerows([["gpt-6-luna", "boundedbuffer-matched", "board-handoff", k, "success", "done", 60] for k in (1, 2, 3)])
for k, state in ((1, "free: @4, @5; answered: 22"), (2, "free: 4, 5; answered: 22"), (3, "free: @4, @5; answered: 22")):
    with open(os.path.join(spoilt, "board-handoff-calls", f"boundedbuffer-matched-gpt-6-luna-t{k}.jsonl"), "w") as f:
        f.write(json.dumps({"node": 5, "reply": f"<answer>\ndone P1-10: 128\nbuffer: none; {state}\n</answer>"}) + "\n" + json.dumps({"node": 1, "reply": None}) + "\n")
with open(os.path.join(spoilt, "exclusions.csv"), "w") as f:
    f.write("unit,arm,trial,reason\nboundedbuffer-matched,board-handoff,3,provider\n")
assert A.spoiled(spoilt) == [("gpt-6-luna", "boundedbuffer-matched", "board-handoff", "1", "cut state")], A.spoiled(spoilt)
with open(os.path.join(anew, "again.csv"), "w") as f:
    f.write("model,bench,arm,trial,why\ngpt-6.1-sol,banking-matched,board-named,8,cut state\n")
printed = io.StringIO()
with contextlib.redirect_stdout(printed):
    R.savina([early], again=[anew])
assert "(gpt-6.1-sol banking-matched board-named: 5 of the 6 runs that our board spoiled are given as made again)" in printed.getvalue(), printed.getvalue()
print("the report: board runs that failed early, and those made again")

# The real lock: held by one, refused to the next, free again once released.
a = real_lock("test-lock")
assert a and real_lock("test-lock") is None
a.close()
assert real_lock("test-lock")
print("all scheduler tests pass")
