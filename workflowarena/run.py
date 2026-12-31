#!/usr/bin/env python3
"""Runs one task once in one setup, in the benchmark's own container, and keeps the two things the benchmark scores
(state.db and submission/) with the time and tokens it took. Nothing is scored here: the answers are never on this machine.

usage: CLAUDE_CODE_OAUTH_TOKEN=... run.py <WFA-OPS-001> <agent|workflow|omar|omar-before> <trial> <model> <out folder> [seconds]
needs docker and, in bench/, the public folders of the benchmark (see README.md)"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import time

HERE = pathlib.Path(__file__).resolve().parent
BENCH = HERE / "bench/benchmark/tasks"
SMOKE = HERE / "smoke"
BASE = "python:3.12-slim"  # what the benchmark's Dockerfiles start from
TOOLS = ["Dockerfile", "build_omar.sh", "omar.patch", "claude.json", "claude.sh", "omar_chat.py", "record.py"]  # what every setup's image is made of
LIMIT = 14400  # the benchmark's own limit for a task, in seconds

EFFORT, VERSION = "medium", "2.1.355"  # the models' own default effort; Claude Code's version in the Dockerfile

CLAUDE = "claude -p --dangerously-skip-permissions --output-format json"
ALONE = "\n\nI cannot answer questions, and nobody is at this computer to do a step by hand."
WORKFLOW = ALONE + " Use a workflow for this task. You decide whether to split the work and into how many agents; one is fine."
OMAR = WORKFLOW + " I will deploy the workflow you propose as it is."
CHAT = "omar up -s bench --port 4300 --workdir /workspace >/tmp/up.txt 2>&1 && python3 /opt/bench/omar_chat.py 4300 {limit}"
SETUPS = {
    # setup: (what is added to the benchmark's instruction, how it is started)
    "agent": (ALONE, f"{CLAUDE} --disallowedTools Agent,Workflow"),
    "workflow": (WORKFLOW, CLAUDE),
    "omar": (OMAR, CHAT),
    "omar-before": (OMAR, CHAT),  # the OMAR of the first run
}


def sh(*cmd, check=True, **kw):
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if check and done.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))[:300]}\n{done.stderr[-2000:]}")
    return done.stdout.strip()


def folder(task):
    return (SMOKE if task.startswith("SMOKE") else BENCH) / task


def build(task):
    """The tools' image and the task's, both named after the files of the first: it is built once a machine, and the
    first run's images are never taken for these."""
    made = hashlib.sha256(b"".join((HERE / f).read_bytes() for f in TOOLS)).hexdigest()[:12]
    tools, image = f"wfa-tools:{made}", f"{task.lower()}:{made}"
    if not sh("docker", "images", "-q", tools):
        sh("docker", "build", "-q", "--provenance=false", "-t", tools, HERE)  # without it every build has another id
    sh("docker", "build", "-q", "--provenance=false", "--build-context", f"{BASE}=docker-image://{tools}", "-t", image, folder(task) / "environment")
    return image


def gate():
    """The proxy that is the containers' only way out."""
    if "wfa-gate" in sh("docker", "ps", "--format", "{{.Names}}").split():
        return
    sh("docker", "rm", "-f", "wfa-gate", check=False)
    sh("docker", "network", "create", "--internal", "wfa-in", check=False)
    sh("docker", "run", "-d", "--name", "wfa-gate", "-v", f"{HERE}/gate.py:/gate.py:ro", BASE, "python3", "-u", "/gate.py")
    sh("docker", "network", "connect", "wfa-in", "wfa-gate")


def managed(model):
    """One file, the same in every setup, that no agent can change: one model and one effort for every agent, and no web."""
    return json.dumps({"model": model, "availableModels": [model], "enforceAvailableModels": True, "skipDangerousModePermissionPrompt": True,
                       "permissions": {"deny": ["WebSearch", "WebFetch"]},
                       "env": {"CLAUDE_CODE_EFFORT_LEVEL": EFFORT, "CLAUDE_CODE_SUBAGENT_MODEL": model, "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"}})


def claude_says(said):
    """Claude Code's own count, in its closing report."""
    used = said.get("modelUsage")
    return sum(m["inputTokens"] + m["outputTokens"] + m["cacheReadInputTokens"] + m["cacheCreationInputTokens"] for m in used.values()) if used else None


def deviations(row):
    """What did not go as planned. The run still counts; the report lists every one of these."""
    out = []
    if set(row["settings"]) - {f"{row['model']} {EFFORT} {VERSION}"}:
        out.append(f"other model settings: {row['settings']}")
    if row["setup"] != "agent" and not any(w["status"] == "completed" for w in row["workflows"]):
        out.append("no workflow finished" if row["workflows"] else "no workflow was started")
    if row["setup"] == "agent" and len(row["agents"]) > 1:
        out.append("the agent started other agents")
    out += [f"a workflow {w['status']}: {(w.get('error') or 'no reason given')[:150]}" for w in row["workflows"] if w["status"] != "completed"]
    out += [f"OMAR refused to start a plan and got its own error back: {error}" for error in row["sent_back"]]
    if row["exit"] != 0:
        out.append(f"ended with {row['exit']}" if row["exit"] != "time limit" else "ran into the time limit")
    if row["reported"] is not None and row["exit"] == 0 and row["reported"] != row["used"]["tokens"]:
        out.append(f"we count {row['used']['tokens']} tokens, the product {row['reported']}")
    return out


def run(task, setup, trial, model, out, limit=LIMIT):
    out = pathlib.Path(out) / f"{task}-{setup}-{trial}"
    out.mkdir(parents=True)
    token = os.environ["CLAUDE_CODE_OAUTH_TOKEN"]
    added, command = SETUPS[setup]
    text = (folder(task) / "instruction.md").read_text() + added
    image, name = build(task), f"{task}-{setup}-{trial}".lower()
    gate()
    sh("docker", "run", "-d", "--init", "--name", name, "--network", "wfa-in", "--cpus", "2", "--memory", "4g",
       "-e", "HTTPS_PROXY=http://wfa-gate:8888", "-e", "NO_PROXY=127.0.0.1,localhost", image, "sleep", "infinity")
    # The image holds both versions of OMAR. The container keeps one, in the same place either way.
    swap = "cp -a /opt/omar-before/. /usr/local/ && " if setup == "omar-before" else ""
    sh("docker", "exec", "-u", "root", name, "sh", "-c", swap + "rm -r /opt/omar-before")
    row = {"task": task, "setup": setup, "trial": trial, "model": model, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "code": sh("git", "-C", HERE, "describe", "--always", "--dirty", "--exclude", "*", check=False), "image": sh("docker", "image", "inspect", "-f", "{{.Id}}", image),
           "omar_tree": sh("docker", "exec", name, "cat", "/usr/local/omar.tree"),
           "instruction": hashlib.sha256((folder(task) / "instruction.md").read_bytes()).hexdigest()[:16], "added": added.strip(), "limit": limit}
    try:
        sh("docker", "exec", "-i", "-u", "root", name, "sh", "-c", "mkdir -p /etc/claude-code && cat > /etc/claude-code/managed-settings.json && chown -R agent /workspace",
           input=managed(model))
        sh("docker", "exec", "-i", "-u", "root", name, "sh", "-c", "cat > /opt/bench/sign-in && chown agent /opt/bench/sign-in && chmod 400 /opt/bench/sign-in", input=token)
        began = time.time()
        try:
            done = subprocess.run(["docker", "exec", "-i", "-u", "agent", "-w", "/workspace", name, "timeout", str(limit), "sh", "-c", command.format(limit=limit - 60)],
                                  input=text, capture_output=True, text=True, timeout=limit + 120)
            row.update(exit=done.returncode, said=done.stdout.replace(token, "TOKEN"), stderr=done.stderr[-3000:].replace(token, "TOKEN"))
        except subprocess.TimeoutExpired:
            row.update(exit="time limit", said="")
        row["seconds"] = round(time.time() - began, 1)
        sh("docker", "exec", "-u", "root", name, "pkill", "-KILL", "-u", "agent", check=False)
        row["memory_peak_mb"] = int(sh("docker", "exec", name, "cat", "/sys/fs/cgroup/memory.peak", check=False) or 0) >> 20
        seen = json.loads(sh("docker", "exec", name, "python3", "/opt/bench/record.py", "/home/agent", "/workspace/state.db"))
        said = json.loads(row["said"]) if row["said"].startswith("{") else {}
        row.update(seen, workflows=seen["workflows"] + said.get("workflows", []), sent_back=said.get("sent_back", []),
                   reported=seen["omar_says"] if setup.startswith("omar") else claude_says(said))
        row["seconds"] = round(row["seconds"] - said.get("idle", 0) - seen["waited"], 1)
        if row["exit"] == 124 or said.get("ended") == "time limit":
            row["exit"] = "time limit"
        elif said.get("ended", "completed") not in ("completed", "no finished run"):
            row["exit"] = said["ended"]
        elif setup.startswith("omar") and "Traceback" in row.get("stderr", ""):
            raise RuntimeError(f"omar_chat.py broke: {row['stderr']}")
        row["deviations"] = deviations(row)
        for path in ("/workspace/state.db", "/workspace/submission"):
            sh("docker", "cp", f"{name}:{path}", out)
        keep(name, out / "sessions.tar.gz", token)
    except Exception as error:  # noqa: BLE001  a fault of this harness, never a result: it is reported and the run repeated
        row["harness_error"] = f"{type(error).__name__}: {error}".replace(token, "TOKEN")
    finally:
        (out / "run.json").write_text(json.dumps(row, indent=1))
        sh("docker", "rm", "-f", name, check=False)
    return row


def keep(name, target, token):
    """The agents' own session files and OMAR's records, for reading later, without the sign-in token."""
    folder = target.parent / "home"
    folder.mkdir()
    for path in (".claude/projects", ".omar"):
        sh("docker", "cp", f"{name}:/home/agent/{path}", folder, check=False)
    with tarfile.open(target, "w:gz") as tar:
        for file in sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
            if {"bin", "lib"} & set(file.relative_to(folder).parts):  # OMAR's own program, not a record of the run
                continue
            data = file.read_bytes()
            if token.encode() in data:
                file.write_bytes(data.replace(token.encode(), b"TOKEN"))
            tar.add(file, file.relative_to(folder))
    sh("rm", "-rf", folder)


if __name__ == "__main__":
    task, setup, trial, model, out, *rest = sys.argv[1:]
    row = run(task, setup, int(trial), model, out, *map(int, rest))
    print({k: row.get(k) for k in ("task", "setup", "trial", "seconds", "exit", "harness_error")}, row.get("used"), row.get("deviations"))
