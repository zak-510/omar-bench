#!/usr/bin/env python3
"""Plain sessions for the bare arm: the agent arm's delivery loop with no OMAR and no files.

The runner drives them in place of OMAR's agents:

  omar-mass simulate --spec savina/specs/<bench>.json --max-messages N \\
      --agents "python3 savina/bare_agents.py --backend codex|claude --model M --dir D --calls F --deadline T [--remind]"

Each node is one session of its own, started in an empty folder and kept open
for the whole run: `codex app-server` or `claude -p --input-format
stream-json`, the machine protocols OMAR's own runner speaks to its agents, a
turn for each message (class `Live`). A node's first message is the runner's
full prompt: its job, the message and the action rules. Every later message is
sent alone, as "New message from node K:" and the message. The session's last
words in a turn are the reply. With --remind (the `remind` arm), each later
message is followed by the node's protocol, word for word as its first prompt
gave it.

One line per delivery goes to the --calls file: the node, the seconds it took,
the model calls and tool calls it took, the tokens its CLI recorded, on Claude
Code the cost, and the model it ran on. A Codex delivery's line also says how
many times the session has been sent Codex's list of skills so far (`skills`),
read from the session's own file.
"""
import collections
import glob
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid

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


class Live:
    """One plain session: a process of the CLI that stays open for the whole run and is spoken to over the CLI's own
    machine protocol, a turn for each message. It is what OMAR's runner does with each of its agents (OMAR,
    src/backend_runner/), so both arms' agents are started and fed in the same way and differ in who coordinates.

    `turn` returns the reply (None if there was none), what the session has used so far and the end of any error."""

    def __init__(self, claude, cli, model, folder, session=None):
        self.claude, self.session, self.n = claude, session, 0
        self.used = dict.fromkeys((*CLAUDE_KEYS, "cost_usd") if claude else KEYS, 0)
        self.calls, self.tools, self.model, self.counted = 0, collections.Counter(), "", None
        if claude:
            resumed = ["--resume", session] if session else ["--session-id", str(uuid.uuid4())]
            cmd = [cli, "--dangerously-skip-permissions", "--disallowedTools", CLAUDE_OFF, "--model", model, "-p",
                   "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", *resumed]
            self.session = resumed[1]
        else:
            cmd = [cli, "app-server", "-c", f'model="{model}"', "-c", 'approval_policy="never"',
                   "-c", 'sandbox_mode="danger-full-access"']
        # A session is started again from its saved transcript, so saving has to be on.
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SKIP_PROMPT_HISTORY"}
        self.err = open(os.path.join(folder, "..", f"{os.path.basename(folder)}.stderr"), "a+")
        self.p = subprocess.Popen(cmd, cwd=folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
                                  text=True, bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.p.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                self.lines.put(event)
        self.lines.put(None)

    def send(self, message):
        self.p.stdin.write(json.dumps(message) + "\n")
        self.p.stdin.flush()

    def next(self, deadline):
        try:
            event = self.lines.get(timeout=max(0.1, deadline - time.time()))
        except queue.Empty:
            raise TimeoutError("no answer within the time limit") from None
        if event is None:
            raise OSError("the CLI ended")
        return event

    def ask(self, method, params, deadline):
        """A request of Codex's protocol and its answer."""
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        while True:
            event = self.next(deadline)
            if event.get("id") == self.n and "method" not in event:
                if event.get("error"):
                    raise OSError(f"{method}: {json.dumps(event['error'])[:200]}")
                return event.get("result") or {}

    def open(self, deadline):
        """Codex's opening words: a new thread, or the one this session had."""
        self.ask("initialize", {"clientInfo": {"name": "omar-bench", "title": "omar-bench", "version": "1"}}, deadline)
        self.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        reply = (self.ask("thread/resume", {"threadId": self.session}, deadline) if self.session
                 else self.ask("thread/start", {}, deadline))
        self.session, self.model = reply["thread"]["id"], reply.get("model") or ""

    def turn(self, text, limit):
        deadline = time.time() + limit
        try:
            return (self.turn_claude if self.claude else self.turn_codex)(text, deadline)
        except TimeoutError as e:
            self.close()
            return None, None, str(e)
        except (OSError, ValueError, KeyError) as e:
            self.close()
            self.err.seek(0)
            return None, None, f"{e}: {self.err.read()[-300:]}"

    def turn_codex(self, text, deadline):
        if not self.n:
            self.open(deadline)
        self.n += 1
        self.send({"jsonrpc": "2.0", "id": self.n, "method": "turn/start",
                   "params": {"threadId": self.session, "input": [{"type": "text", "text": text}]}})
        reply = None
        while True:
            event = self.next(deadline)
            kind, params = event.get("method"), event.get("params") or {}
            if kind and "id" in event:  # approvals and questions are for a person: there is none, in either arm
                self.send({"jsonrpc": "2.0", "id": event["id"], "error": {"code": -32601, "message": "no one answers requests"}})
            elif not kind and event.get("id") == self.n and event.get("error"):
                raise OSError(f"turn/start: {json.dumps(event['error'])[:200]}")
            elif params.get("threadId") != self.session:
                continue
            elif kind == "item/completed":
                item = params.get("item") or {}
                if item.get("type") == "agentMessage":
                    reply = item.get("text")
                elif item.get("type") not in ("userMessage", "reasoning"):
                    self.tools[item.get("tool") or item.get("type")] += 1
            elif kind == "thread/tokenUsage/updated":
                last, total = params["tokenUsage"]["last"], (params["tokenUsage"].get("total") or {}).get("totalTokens")
                if total is not None and total == self.counted:
                    continue  # Codex says the same again when something beside the tokens changes
                self.counted = total
                self.calls += 1
                for key, name in zip(KEYS, ("inputTokens", "cachedInputTokens", "outputTokens", "reasoningOutputTokens")):
                    self.used[key] += last.get(name) or 0
            elif kind == "turn/completed":
                turn = params.get("turn") or {}
                if turn.get("status") != "completed":
                    return None, dict(self.used), f"the turn ended {turn.get('status')}: {json.dumps(turn.get('error'))[:200]}"
                return reply, dict(self.used), ""

    def turn_claude(self, text, deadline):
        self.send({"type": "user", "message": {"role": "user", "content": text}})
        seen = set()
        while True:
            event = self.next(deadline)
            if event.get("type") == "assistant":
                message = event.get("message") or {}
                if message.get("id") not in seen:
                    seen.add(message.get("id"))
                    self.calls += 1
                self.tools.update(b.get("name") for b in message.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use")
            elif event.get("type") == "result":
                models = event.get("modelUsage") or {}
                total = lambda key: sum((m or {}).get(key) or 0 for m in models.values())  # noqa: E731
                self.used = {"input_tokens": total("inputTokens"), "cache_creation_input_tokens": total("cacheCreationInputTokens"),
                             "cache_read_input_tokens": total("cacheReadInputTokens"), "output_tokens": total("outputTokens"),
                             "cost_usd": total("costUSD")}
                self.model = " ".join(sorted(models))
                if event.get("is_error") or not isinstance(event.get("result"), str):
                    return None, dict(self.used), str(event.get("result") or event.get("subtype"))[-300:]
                return event["result"], dict(self.used), ""

    def close(self):
        """The CLI ends when its input does; one that does not is killed. A run that is killed takes its sessions with
        it: they are in the runner's own process group."""
        try:
            self.p.stdin.close()
            self.p.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()
            self.p.wait()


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
    cli = os.environ.get("BARE_CLAUDE", "claude") if claude else os.environ.get("BARE_CODEX", "codex")
    keys = (*CLAUDE_KEYS, "cost_usd") if claude else KEYS
    remind = "--remind" in sys.argv
    live, files = {}, {}
    with open(calls, "a") as log:
        for line in sys.stdin:
            request = json.loads(line)
            node = request["to"]
            record = {"n": request["n"], "node": node, "first": node not in live}
            left = deadline - time.time() if deadline else 3600.0
            reply = None
            if left <= 0:
                record["skipped"] = "past the time limit"
            else:
                folder = os.path.join(base, f"node-{node}")
                os.makedirs(folder, exist_ok=True)
                started = time.time()
                text = prompt(record["first"], request, remind)
                if node not in live:
                    live[node] = Live(claude, cli, model, folder)
                agent = live[node]
                before, calls_before, tools_before = dict(agent.used), agent.calls, collections.Counter(agent.tools)
                reply, used, err = agent.turn(text, left)
                if reply is None and used is None and "time limit" not in err:
                    # The CLI ended before the model answered: once more, on the same session, like a failed boot.
                    time.sleep(float(os.environ.get("BARE_RETRY_WAIT", "5")))
                    record["retried"] = True
                    known = agent.session if not record["first"] else None
                    agent = live[node] = Live(claude, cli, model, folder, known)
                    calls_before, tools_before, earlier = 0, collections.Counter(), before
                    reply, used, err = agent.turn(text, max(1.0, deadline - time.time()) if deadline else 3600.0)
                    # The new process counts from nothing, or goes on from the session's own totals.
                    carried = claude and used and any(earlier.values()) and all(used[k] >= earlier[k] for k in keys)
                    before = earlier if carried else dict.fromkeys(keys, 0)
                if used:
                    record.update({k: used[k] - before.get(k, 0) for k in keys})
                    record.update(calls=agent.calls - calls_before, tools=dict(agent.tools - tools_before), model=agent.model)
                    if claude:
                        record["cost_usd"] = round(record["cost_usd"], 8)
                if not claude and agent.session:
                    sent = skills_sent(agent.session, files)
                    if sent is not None:
                        record["skills"] = sent
                record.update(secs=round(time.time() - started, 1), answered=reply is not None)
                if reply is None:
                    print(f"bare agent {node} did not answer delivery {request['n']}: {err.strip()[-200:]}",
                          file=sys.stderr, flush=True)
            log.write(json.dumps(record) + "\n")
            log.flush()
            print(json.dumps({"reply": reply}), flush=True)
    for agent in live.values():
        agent.close()


if __name__ == "__main__":
    main()
