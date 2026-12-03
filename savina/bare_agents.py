#!/usr/bin/env python3
"""Plain Codex sessions for the bare arm: the agent arm's delivery loop with no OMAR and no files.

The runner drives them in place of OMAR's agents:

  omar-mass simulate --spec savina/specs/<bench>.json --max-messages N \\
      --agents "python3 savina/bare_agents.py --model M --dir D --calls F --deadline T"

Each node is one Codex session of its own (`codex exec`, then `codex exec resume`),
started in an empty folder. A node's first message is the runner's full prompt:
its job, the message and the action rules. Every later message is sent alone, as
"New message from node K:" and the message. The session's answer is the reply.

One line per delivery goes to the --calls file: the node, the seconds it took
and the tokens Codex recorded. Codex reports a session's running totals, so a
delivery's tokens are the difference from the one before.
"""
import glob
import json
import os
import sqlite3
import subprocess
import sys
import time

KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def flag(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def sender(node):
    return "the experimenter" if node == 0 else f"node {node}"


def prompt(first, request):
    """The whole prompt the first time, the message alone after that."""
    if first:
        return request["payload"]
    return f"New message from {sender(request['from'])}:\n\n{request['body']}"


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


def main():
    model, base, calls = flag("--model"), flag("--dir"), flag("--calls")
    deadline = float(flag("--deadline", "0"))
    codex = os.environ.get("BARE_CODEX", "codex")
    sessions, before = {}, {}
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
                text = prompt(record["first"], request)
                reply, session, totals, err = call(codex, model, sessions.get(node), folder, text, left)
                if reply is None and totals is None and "time limit" not in err:
                    # The CLI failed before the model answered: once more, like a failed boot.
                    time.sleep(float(os.environ.get("BARE_RETRY_WAIT", "5")))
                    record["retried"] = True
                    reply, session, totals, err = call(codex, model, session or sessions.get(node), folder, text,
                                                       max(1.0, deadline - time.time()) if deadline else 3600.0)
                if session and node not in sessions:
                    sessions[node] = session
                    record["model"] = ran_on(session)
                if totals:
                    record.update({k: totals.get(k, 0) - before.get(node, {}).get(k, 0) for k in KEYS})
                    before[node] = totals
                record.update(secs=round(time.time() - started, 1), answered=reply is not None)
                if reply is None:
                    print(f"bare agent {node} did not answer delivery {request['n']}: {err.strip()[-200:]}",
                          file=sys.stderr, flush=True)
            log.write(json.dumps(record) + "\n")
            log.flush()
            print(json.dumps({"reply": reply}), flush=True)


if __name__ == "__main__":
    main()
