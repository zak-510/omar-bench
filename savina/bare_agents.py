#!/usr/bin/env python3
"""Plain sessions for the bare arm: the agent arm's delivery loop with no OMAR and no files.

The runner drives them in place of OMAR's agents:

  omar-mass simulate --spec savina/specs/<bench>.json --max-messages N \\
      --agents "python3 savina/bare_agents.py --backend codex|claude --model M --dir D --calls F --deadline T [--remind]"

Each node is one session of its own, started in an empty folder: Codex
(`codex exec`, then `codex exec resume`) or Claude Code (`claude -p`, then
`claude -p --resume`). A node's first message is the runner's full prompt: its
job, the message and the action rules. Every later message is sent alone, as
"New message from node K:" and the message. The session's answer is the reply.
With --remind (the `remind` arm), each later message is followed by the node's
protocol, word for word as its first prompt gave it.

One line per delivery goes to the --calls file: the node, the seconds it took
and the tokens its CLI recorded. Codex reports a session's running totals, so
a delivery's tokens are the difference from the one before. So does Claude
Code (`modelUsage`), with the session's cost and the models it ran on: the
same record the other arms' Claude agents are read from. A Codex delivery's
line also says how many times the session has been sent Codex's list of skills
so far (`skills`), read from the session's own file.
"""
import glob
import json
import os
import sqlite3
import subprocess
import sys
import time

KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
CLAUDE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
# Claude Code's tools for waiting or for a later turn. A session is called once for each message and its answer is
# taken when the call returns, so one that set its own wake-up held the whole run still.
CLAUDE_WAIT = ("ScheduleWakeup", "CronCreate", "Monitor")
# From prereg-v17 a plain session is started with the switches OMAR starts its own Claude Code agents with: the tools
# OMAR turns off for them (its `--disallowedTools` at the pinned commit: src/manager/mod.rs, src/backend/claude.rs) and
# no permission prompts. Before that a plain session kept Claude Code's sub-agent tool, which OMAR's agents had not.
OMAR_OFF = ("ScheduleWakeup", "TaskReminder", "task_reminder", "scheduled_tasks", "Task", "task", "Agent", "agent",
            "subagent", "dispatch_agent", "Workflow")
CLAUDE_OFF = ",".join(dict.fromkeys(OMAR_OFF + CLAUDE_WAIT))


def flag(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def sender(node):
    return "the experimenter" if node == 0 else f"node {node}"


def prompt(first, request, remind=False):
    """The whole prompt the first time, the message alone after that. With `remind`,
    each later message is followed by the node's protocol, word for word as its
    first prompt gave it."""
    if first:
        return request["payload"]
    text = f"New message from {sender(request['from'])}:\n\n{request['body']}"
    protocol = next((p for p in request["payload"].split("\n\n") if p.startswith("Protocol.")), "") if remind else ""
    return f"{text}\n\nA reminder of your protocol:\n\n{protocol}" if protocol else text


def call(codex, model, session, folder, text, limit):
    """One delivery. Returns the reply (None if there was none), the session's id,
    its running token totals and the end of what the CLI wrote on stderr."""
    cmd = [codex, "exec", *(["resume", session] if session else []),
           "--json", "--skip-git-repo-check", "-m", model, "-"]
    try:
        p = subprocess.run(cmd, cwd=folder, input=text, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return None, session, None, "no answer within the time limit"
    reply = totals = None
    for line in p.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "thread.started":
            session = event.get("thread_id") or session
        elif kind == "item.completed" and (event.get("item") or {}).get("type") == "agent_message":
            reply = event["item"].get("text")
        elif kind == "turn.completed":
            totals = event.get("usage")
    return reply, session, totals, p.stderr[-300:]


def call_claude(claude, model, session, folder, text, limit):
    """One delivery to a Claude Code session. Returns the reply (None if there was
    none), the session's id, its running totals (tokens and cost over every
    model it used) and the end of any error."""
    cmd = [claude, "-p", "--output-format", "json", "--model", model, "--dangerously-skip-permissions",
           "--disallowedTools", CLAUDE_OFF, *(["--resume", session] if session else [])]
    # A session is resumed from its saved transcript, so saving has to be on.
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SKIP_PROMPT_HISTORY"}
    try:
        p = subprocess.run(cmd, cwd=folder, input=text, capture_output=True, text=True, timeout=limit, env=env)
    except subprocess.TimeoutExpired:
        return None, session, None, "no answer within the time limit"
    try:
        out = json.loads(p.stdout)
    except ValueError:
        return None, session, None, (p.stderr or p.stdout)[-300:]
    if isinstance(out, list):  # every event of the call: its result is the last
        out = next((e for e in reversed(out) if isinstance(e, dict) and e.get("type") == "result"), {})
    session = out.get("session_id") or session
    used = None
    models = out.get("modelUsage") if isinstance(out.get("modelUsage"), dict) else {}
    if models:
        total = lambda key: sum((m or {}).get(key) or 0 for m in models.values())  # noqa: E731
        used = {"input_tokens": total("inputTokens"), "cache_creation_input_tokens": total("cacheCreationInputTokens"),
                "cache_read_input_tokens": total("cacheReadInputTokens"), "output_tokens": total("outputTokens"),
                "cost_usd": total("costUSD"), "model": " ".join(sorted(models))}
    if out.get("is_error") or not isinstance(out.get("result"), str):
        return None, session, used, str(out.get("result") or out.get("subtype") or p.stderr)[-300:]
    return out["result"], session, used, p.stderr[-300:]


def ran_on(session):
    """The model Codex has on record for a session, or "" if it has none."""
    home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    for db in sorted(glob.glob(os.path.join(home, "state_*.sqlite")), reverse=True):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
            try:
                row = con.execute("select model from threads where id = ?", (session,)).fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            continue
        if row and row[0]:
            return row[0]
    for path in glob.glob(os.path.join(home, "sessions", "**", f"*{session}*.jsonl"), recursive=True):
        for line in open(path, errors="replace"):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "turn_context" and (event.get("payload") or {}).get("model"):
                return event["payload"]["model"]
    return ""


def skills_sent(session, files):
    """How many times Codex has sent a session its list of skills so far: developer messages in the session's own
    file that begin `<skills_instructions>`. Once is every session's start. With the CLI's plugins feature on, a
    session resumed for each message was sent the list again whenever it changed, and read every copy with each
    later call (CHANGES.md, prereg-v16). `files` keeps each session's file, how far it has been read and the
    count. None if the session has no file."""
    path, offset, count = files.get(session) or (None, 0, 0)
    if path is None:
        home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
        found = glob.glob(os.path.join(home, "sessions", "**", f"*{session}*.jsonl"), recursive=True)
        if not found:
            return None
        path = found[0]
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            new = f.read()
    except OSError:
        return None
    whole = new.rfind(b"\n") + 1  # a line still being written is read next time
    for line in new[:whole].splitlines():
        if b"<skills_instructions>" not in line:
            continue
        try:
            payload = json.loads(line).get("payload") or {}
        except ValueError:
            continue
        text = "".join(str(c.get("text") or "") for c in payload.get("content") or [] if isinstance(c, dict))
        count += payload.get("role") == "developer" and text.lstrip().startswith("<skills_instructions>")
    files[session] = (path, offset + whole, count)
    return count


def main():
    model, base, calls = flag("--model"), flag("--dir"), flag("--calls")
    deadline = float(flag("--deadline", "0"))
    claude = flag("--backend", "codex") == "claude"
    codex = os.environ.get("BARE_CLAUDE", "claude") if claude else os.environ.get("BARE_CODEX", "codex")
    one = call_claude if claude else call
    remind = "--remind" in sys.argv
    sessions, before, files = {}, {}, {}
    with open(calls, "a") as log:
        for line in sys.stdin:
            request = json.loads(line)
            node = request["to"]
            record = {"n": request["n"], "node": node, "first": node not in sessions}
            left = deadline - time.time() if deadline else 3600.0
            reply = None
            if left <= 0:
                record["skipped"] = "past the time limit"
            else:
                folder = os.path.join(base, f"node-{node}")
                os.makedirs(folder, exist_ok=True)
                started = time.time()
                text = prompt(record["first"], request, remind)
                reply, session, totals, err = one(codex, model, sessions.get(node), folder, text, left)
                if reply is None and totals is None and "time limit" not in err:
                    # The CLI failed before the model answered: once more, like a failed boot.
                    time.sleep(float(os.environ.get("BARE_RETRY_WAIT", "5")))
                    record["retried"] = True
                    reply, session, totals, err = one(codex, model, session or sessions.get(node), folder, text,
                                                      max(1.0, deadline - time.time()) if deadline else 3600.0)
                if claude:
                    # Claude Code names the session to resume, and what each call used, call by call.
                    if session:
                        sessions[node] = session
                    if totals:
                        last = before.get(node, {})
                        if any(totals[k] < last.get(k, 0) for k in CLAUDE_KEYS):
                            last = {}  # a session started again: its totals did too
                        record.update({k: totals[k] - last.get(k, 0) for k in CLAUDE_KEYS})
                        record.update(cost_usd=round(totals["cost_usd"] - last.get("cost_usd", 0), 8), model=totals["model"])
                        before[node] = totals
                else:
                    if session and node not in sessions:
                        sessions[node] = session
                        record["model"] = ran_on(session)
                    if totals:
                        record.update({k: totals.get(k, 0) - before.get(node, {}).get(k, 0) for k in KEYS})
                        before[node] = totals
                    sent = skills_sent(sessions[node], files) if node in sessions else None
                    if sent is not None:
                        record["skills"] = sent
                record.update(secs=round(time.time() - started, 1), answered=reply is not None)
                if reply is None:
                    print(f"bare agent {node} did not answer delivery {request['n']}: {err.strip()[-200:]}",
                          file=sys.stderr, flush=True)
            log.write(json.dumps(record) + "\n")
            log.flush()
            print(json.dumps({"reply": reply}), flush=True)


if __name__ == "__main__":
    main()
