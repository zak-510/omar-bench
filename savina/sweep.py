#!/usr/bin/env python3
"""Run Savina trials in one arm and score each with check.py.

Usage:
  python3 savina/sweep.py --bench philosophers|philosophers-90|philosophers-270|banking|boundedbuffer
                                  |philosophers-matched|philosophers-90-matched|philosophers-270-matched
                                  |boundedbuffer-matched|banking-matched
                          --arm agent|dsl|bare|remind|board|board-named|board-peers|board-handoff --tier sol|terra|luna|haiku55|stub|mock
                          [--trials N] [--timeout SECS]

Two tiers use no model, to try the harness itself: `stub` runs the dsl arm on
OMAR's stub backend, and `mock` runs the agent arm against scripted agents
(mock_agents.py, with $MOCK_FAULT naming a fault to play).

The `bare` arm is the agent arm's delivery loop over plain sessions of the
tier's CLI, with no OMAR and no files (bare_agents.py). The `remind` arm is the
bare arm with a node's protocol repeated after every later message.

A `-matched` job is its job with the protocol matched to the one the dsl arm's
coordinator follows (spec.py, `MATCHED`). It has no dsl arm of its own, and is
set against the dsl arm of its job.

One CSV row per trial in $RESULTS_DIR/savina-<bench>-<model>-<arm>.csv, the
full delivery log or trace in the matching .jsonl, and every failed boot
attempt in -attempts.csv. Completed trials are skipped on a rerun.

Each row carries a `cause` (check.py): what the trial was, kept apart from
what merely went wrong around it. A trial that the provider spoiled, or that
the scorer failed on, is named in $VOID_FILE, for the scheduler to list and
run again.

Each row also carries what the trial's agents used, as their CLI recorded it
(run/machine.py, `usage` and `CodexMeter`): tokens, on Claude the cost the CLI
worked out for them, and the models they ran on. A trial any of whose agents ran on another model than the tier's
is voided the same way: it is not a trial of this study. So is a plain Codex trial in which a session was sent
Codex's list of skills again (`skills_again`; bare_agents.py, `skills_sent`).

Run by hand, a sweep takes the machine's lock like a scheduler, since it
clears agent sessions before each trial: it refuses to start where a
scheduler is already running.
"""
import csv
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "run"))
import board  # noqa: E402
import tap  # noqa: E402
import check  # noqa: E402
import machine  # noqa: E402
import spec  # noqa: E402
import spec  # noqa: E402


def flag(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


BENCH = flag("--bench", "philosophers")
ARM = flag("--arm", "dsl")
TIER = flag("--tier", "sol")
TRIALS = int(flag("--trials", "3"))
TIMEOUT = int(flag("--timeout", "3600"))
assert BENCH in spec.FUSE and ARM in ("agent", "dsl", "bare", "remind", "board", "board-named", "board-peers", "board-handoff"), (BENCH, ARM)
assert not (ARM == "dsl" and BENCH in spec.MATCHED), f"the dsl arm of {BENCH} is the dsl arm of {spec.MATCHED.get(BENCH)}"
BOARD = ARM.startswith("board")  # the plain sessions talk on one shared board (board.py)
PLAIN = ARM in ("bare", "remind") or BOARD  # each agent a plain session
assert not BOARD or BENCH in spec.MATCHED, "the board arms play the matched jobs"
TIERS = {"sol": ("gpt-6.1-sol", "Codex"), "terra": ("gpt-6.1-terra", "Codex"), "luna": ("gpt-6-luna", "Codex"),
         "haiku55": ("claude-haiku-5-5", "Claude"),
         "opus55": ("claude-opus-5-5", "Claude"), "opus56": ("claude-opus-5-6", "Claude"),
         "stub": ("stub", "Stub"), "mock": ("mock", "Mock")}
MODEL, BACKEND = TIERS[TIER]
FUSE = spec.FUSE[BENCH]  # agent arm only; see spec.py
RETRIES = 3
# Both arms stop a trial this long after its time limit. The agent arm's
# runner stops itself then and keeps its record; killing it is the last resort.
GRACE = 120
KILL_AFTER = 300

RESULTS = os.environ.get("RESULTS_DIR", os.path.join(ROOT, "results"))
os.makedirs(RESULTS, exist_ok=True)
SLUG = re.sub(r"[^A-Za-z0-9_-]", "-", MODEL)
OUT = os.path.join(RESULTS, f"savina-{BENCH}-{SLUG}-{ARM}.csv")
RAW = OUT[:-4] + ".jsonl"
ATTEMPTS = OUT[:-4] + "-attempts.csv"
FIELDS = ["model", "arm", "bench", "trial", "completed", "success", "reason", "safety_violations",
          "meal_counts", "wrong_answers", "overdrafts", "wrongful_denials", "wrong_transfers",
          "decided", "balances_ok", "deviations", "deliveries", "detail", "rc", "stderr",
          "started_at", "secs", "overflows", "items_done",
          "cause", "end", "lost", "undelivered", "silent_secs", "evidence", "attempts", *machine.USAGE, "skills_again",
          "model_calls", "turns", "tool_calls"]


def done_trials():
    if not os.path.exists(OUT):
        return set()
    with open(OUT, newline="") as f:
        return {int(r["trial"]) for r in csv.DictReader(f)}


def run(cmd, limit, env=None):
    """Run to the end or to `limit` seconds, then kill. Returns what it printed either way."""
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         start_new_session=True, env=env)
    killed = False
    try:
        out, err = p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        killed = True
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(p.pid, sig)
                p.wait(timeout=15)
                break
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
        try:
            out, err = p.communicate(timeout=15)
        except (subprocess.TimeoutExpired, ValueError):
            out, err = "", ""
    return p.returncode, out or "", err or "", t0, killed


def log_attempt(attempt, rc, err):
    new = not os.path.exists(ATTEMPTS)
    with open(ATTEMPTS, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "bench", "attempt", "rc", "stderr"])
        w.writerow([time.strftime("%Y-%m-%dT%H:%M:%S"), BENCH, attempt, rc, err[-300:]])


def journal(err):
    """The deliveries a killed runner had recorded, from the journal it named when it started."""
    m = re.search(r"journal (\S+)", err)
    if not m or not os.path.exists(m.group(1)):
        return None
    messages = []
    for line in open(m.group(1)):
        try:
            messages.append(json.loads(line))
        except ValueError:
            break  # a torn last line
    return messages


def agent_trial():
    """Retry only a boot failure (the runner gave no result and was not killed);
    every failed attempt is logged."""
    spec_file = os.path.join(HERE, "specs", f"{BENCH}.json")
    runner = os.environ.get("OMAR_MASS_BIN", os.path.join(ROOT, "runner", "target", "release", "omar-mass"))
    cmd = [runner, "graph", "--kind", "custom", "--spec", spec_file, "--coordination", "agent",
           "--max-messages", str(FUSE), "--backend", BACKEND.lower(), "--model", MODEL,
           # A reply may take as long as the trial, as a dsl-arm agent's reaction may.
           "--timeout-secs", str(TIMEOUT), "--deadline-secs", str(TIMEOUT + GRACE)]
    if machine.workdir(TIER):
        # Each agent in a folder of its own under the workdir the dsl arm's
        # tier uses, as OMAR starts the dsl arm's agents each in its own.
        cmd += ["--agent-dirs", os.path.join(machine.workdir(TIER), "agents")]
    if BACKEND == "Mock":
        script = f"{sys.executable} {os.path.join(HERE, 'mock_agents.py')} {BENCH} {os.environ.get('MOCK_FAULT', '')}"
        cmd = [runner, "simulate", "--spec", spec_file, "--max-messages", str(FUSE), "--agents", script]
    for attempt in range(1, RETRIES + 1):
        rc, out, err, t0, killed = run(cmd, TIMEOUT + GRACE + KILL_AFTER)
        machine.clear()  # a runner that was killed, or failed half-started, leaves agents
        try:
            result = json.loads(out[out.index("{"):])
        except ValueError:
            result = None
        if killed and result is None:
            log = journal(err)
            result = {"completed": False, "end": "killed", "hops": sum(1 for m in log or [] if m.get("reply")),
                      "reason": "killed: the runner did not stop at the time limit", "messages": log or []}
        if result is not None:
            if not result.get("folders"):  # a killed runner printed no result: its agents' folders, by its run id
                run_id = re.search(r"graph run (\w+) ready", err)
                base = os.path.join(machine.workdir(TIER) or "", "agents")
                result["folders"] = sorted(
                    os.path.join(base, d) for d in (os.listdir(base) if run_id and os.path.isdir(base) else [])
                    if d.startswith(f"mass{run_id.group(1)}-"))
            return result, rc, err, t0, attempt
        log_attempt(attempt, rc, err)
        time.sleep(30)
    return None, rc, err, t0, RETRIES


def meter(trial):
    """The meter's folder for one trial (run/tap.py) and the environment that puts it in front of both CLIs. What the
    agents of either arm use is read from there, by the same code."""
    folder = os.path.join(RESULTS, "meter", f"{BENCH}-{SLUG}-{ARM}-t{trial}")
    shutil.rmtree(folder, ignore_errors=True)  # left by a sweep that crashed before it wrote this trial's row
    front = tap.install(folder)
    return folder, dict(os.environ, PATH=front + os.pathsep + os.environ["PATH"])


def metered(folder, expect):
    """What a trial's agents used, from the meter: the row's columns, and each agent's own for the raw log."""
    agents = tap.read(folder)
    total = tap.used(agents)
    have = sum(1 for a in agents if a["calls"])
    tools = {}
    for a in agents:
        for name, n in a["tools"].items():
            tools[name] = tools.get(name, 0) + n
    each = [{"cli": a["cli"], "turns": a["turns"], "calls": len(a["calls"]), "tools": a["tools"], **{
        k: v for k, v in tap.used([a]).items() if k.startswith("tokens_")}} for a in agents]
    if not have:
        return {**{key: "" for key in machine.USAGE}, "metered": f"0/{expect}"}, {"agents": each}
    return {**total, "models": total["models"] or "unknown", "metered": f"{have}/{max(expect, have)}",
            "cost_usd": total["cost_usd"] if BACKEND == "Claude" else "", "turns": sum(a["turns"] for a in agents),
            "tool_calls": json.dumps(tools, sort_keys=True) if tools else ""}, {"agents": each}


def bare_trial(trial, env):
    """The agent arm's delivery loop, with each agent a plain session of the tier's CLI (bare_agents.py)."""
    assert BACKEND in ("Codex", "Claude"), "the bare arm runs plain Codex or Claude Code sessions"
    spec_file = os.path.join(HERE, "specs", f"{BENCH}.json")
    runner = os.environ.get("OMAR_MASS_BIN", os.path.join(ROOT, "runner", "target", "release", "omar-mass"))
    calls = os.path.join(RESULTS, f"{ARM}-calls", f"{BENCH}-{SLUG}-t{trial}.jsonl")
    os.makedirs(os.path.dirname(calls), exist_ok=True)
    if os.path.exists(calls):
        os.remove(calls)  # left by a sweep that crashed before it wrote this trial's row
    # An empty folder for each agent, under the workdir the other arms' agents start in.
    base = os.path.join(machine.workdir(TIER) or RESULTS, "agents", f"{ARM}-{BENCH}-t{trial}-{int(time.time())}")
    agents = " ".join(shlex.quote(x) for x in (
        sys.executable, os.path.join(HERE, "bare_agents.py"), "--backend", BACKEND.lower(), "--model", MODEL,
        "--dir", base, "--calls", calls,
        "--deadline", str(time.time() + TIMEOUT), *(["--remind"] if ARM == "remind" else [])))
    cmd = [runner, "simulate", "--spec", spec_file, "--max-messages", str(FUSE), "--agents", agents]
    if BOARD:  # its own loop: there are no messages to deliver
        cmd = [sys.executable, os.path.join(HERE, "board.py"), "--bench", BENCH, "--wake", ARM[6:] or "all",
               *shlex.split(agents)[2:]]
    rc, out, err, t0, _ = run(cmd, TIMEOUT + GRACE + KILL_AFTER, env)
    try:
        result = json.loads(out[out.index("{"):])
    except ValueError:
        result = None
    return result, rc, err, t0, 1, calls


def skills_again(path):
    """How many lists of skills a plain Codex trial's sessions were sent after their first: each line of the driver's
    record carries its session's count so far. Blank if a session's could not be read."""
    nodes, sent = set(), {}
    for line in open(path) if os.path.exists(path) else []:
        try:
            call = json.loads(line)
        except ValueError:
            break  # a torn last line
        nodes.add(call["node"])
        if "skills" in call:
            sent[call["node"]] = max(sent.get(call["node"], 0), call["skills"])
    return sum(max(0, n - 1) for n in sent.values()) if nodes and len(sent) == len(nodes) else ""


def dsl_trial(env):
    assert BACKEND != "Mock", "the mock tier plays the agent arm; use --tier stub for the dsl arm"
    suffix = {"Codex": ".codex.omar", "Claude": ".omar", "Stub": ".stub.omar"}[BACKEND]
    name = {"philosophers": "Philosophers", "philosophers-90": "Philosophers90", "philosophers-270": "Philosophers270",
            "banking": "Banking", "boundedbuffer": "BoundedBuffer"}[BENCH]
    program = os.path.join(HERE, "programs", name + suffix)
    local = os.environ.get("OMAR_LOCAL", os.path.join(ROOT, "local"))  # installed by infra/bootstrap.sh
    cmd = [os.path.join(local, "bin", "omar-dsl"), "-c", os.path.join(local, f"config-{TIER}.toml"), "run",
           program, "--replace", "--fg"]  # OMAR has no time limit for a run: `run` below ends it
    env = dict(env, OMARC_BIN=os.path.join(local, "bin", "omarc"))
    for attempt in range(1, RETRIES + 1):
        rc, out, err, t0, killed = run(cmd, TIMEOUT + GRACE, env)
        if killed or rc != 0:
            machine.stop_dsl(cmd[0], out + err)
        if killed:
            err = (err + "\nhard timeout").strip()
        outputs = dict(re.findall(r'Output (\S+) = "(.*)"', out))
        # Retry only a run whose agent never received its task, like a failed boot.
        if rc == 0 or "failed to deliver" not in err or outputs:
            break
        log_attempt(attempt, rc, err)
    return outputs, "completed" in out, rc, err, t0, attempt, re.findall(r"Started session (\S+?);", out + err)[-1:]


def void(trial, cause, why):
    """Name a trial the arm is not answerable for, so the scheduler lists it and runs it again."""
    path = os.environ.get("VOID_FILE")
    if path:
        with open(path, "a") as f:
            f.write(json.dumps({"unit": BENCH, "arm": ARM, "trial": trial, "reason": f"{cause}: {why}"}) + "\n")


def main():
    held = None
    if not os.environ.get("OMAR_BENCH_SCHEDULER") and BACKEND != "Mock":
        held = machine.lock()
        if not held:
            sys.exit("a scheduler is running on this machine; trials run one at a time")
    done = done_trials()
    for trial in range(1, TRIALS + 1):
        if trial in done:
            continue
        machine.clear()
        old = machine.CodexMeter() if BACKEND == "Codex" and ARM == "agent" else None
        folder, env = meter(trial) if ARM != "agent" and BACKEND in ("Codex", "Claude") else (None, dict(os.environ))
        calls = None
        try:
            if PLAIN:
                result, rc, err, t0, attempts, calls = bare_trial(trial, env)
                raw = {k: result[k] for k in ("messages", "posts", "peers", "handoff", "quiets", "output", "end", "end_node", "evidence")
                       if result and k in result}
                folders, sessions = [], []
            elif ARM == "agent":
                result, rc, err, t0, attempts = agent_trial()
                raw = {k: result[k] for k in ("messages", "output", "end", "end_node", "evidence")
                       if result and k in result}
                folders, sessions = (result or {}).get("folders") or [], []
            else:
                outputs, completed, rc, err, t0, attempts, sessions = dsl_trial(env)
                raw, folders = {"outputs": outputs}, []
        finally:
            machine.clear()
        # The dsl arm's programs have one agent for each of spec.N workers: the coordinator is the runtime. In the plain
        # arms it is one more agent.
        if folder:
            used, raw["usage"] = metered(folder, spec.N + (PLAIN and ARM not in ("board-peers", "board-handoff")))
            if PLAIN and BACKEND == "Codex":
                used["skills_again"] = skills_again(calls)
        else:  # the agent arm, to prereg-v12
            read = old.stop(folders, sessions, since=t0) if old else None
            if BACKEND == "Claude" and folders:
                used, raw["usage"] = machine.usage(folders, sessions, since=t0)
            else:
                used, raw["usage"] = read if read and folders else ({}, {})
        # The record is kept before it is scored, so that a trial the scorer
        # cannot read is still there to be read.
        with open(RAW, "a") as f:
            f.write(json.dumps({"trial": trial, **raw}) + "\n")
        try:
            score = (board.score(BENCH, result, rc, err) if BOARD and result else
                     check.agent(BENCH, result, rc, err) if ARM == "agent" or PLAIN
                     else check.dsl(BENCH, outputs, completed, rc, err))
        except Exception as e:  # noqa: BLE001: whatever it is, the trial must not vanish
            score = {"success": False, "cause": "harness", "reason": f"the scorer failed: {e!r}"[:200]}
        if used.get("models") and used["models"] != MODEL:
            # Whatever it scored, it was not this model's trial.
            score = {**score, "success": False, "cause": "harness",
                     "reason": f"agents ran on {used['models']}, not {MODEL}"}
        if used.get("skills_again"):
            # Its sessions read Codex's list of skills again with every later call: not the arm's doing.
            score = {**score, "success": False, "cause": "harness",
                     "reason": f"Codex sent a session its list of skills again ({used['skills_again']} more)"}
        row = {"model": MODEL, "arm": ARM, "bench": BENCH, "trial": trial, "rc": rc,
               "stderr": err[-300:], "started_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0)),
               "secs": round(time.time() - t0), "attempts": attempts, **score, **used}
        new = not os.path.exists(OUT)
        with open(OUT, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", restval="")
            if new:
                w.writeheader()
            w.writerow(row)
        if score["cause"] in ("provider", "harness"):
            void(trial, score["cause"], score.get("evidence") or (score["reason"] if score["cause"] == "harness"
                                                                   else err[-200:].replace("\n", " | ")))
        print(f"  {BENCH} {ARM} t{trial}: {score['cause']} {score.get('reason', '')} "
              f"({row['secs']}s)", flush=True)


if __name__ == "__main__":
    main()
