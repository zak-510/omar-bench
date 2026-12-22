#!/usr/bin/env python3
"""One meter for every agent in both arms. It stands in for `codex` or `claude` on the path (by the name it is called
under), runs the real CLI and passes everything through untouched, both ways. Beside that it writes down what the CLI
reports of each model call on its own machine protocol (`codex app-server`, `claude -p --output-format stream-json`),
which OMAR's runner and the plain arms' driver (savina/bare_agents.py) both speak.

  python3 run/tap.py --install DIR      # a trial's own: DIR/bin/codex and DIR/bin/claude, to be put first on the path
  PATH=DIR/bin:$PATH ...                # each process then writes a file of its own in DIR

A file's first line says how the process was started: its options, the switches of its environment and which arm it
belongs to. Then one line for each message sent in (its length), each model call (its tokens), each item the model
made (its kind, a tool's name, a text's length) and each turn's end. No text is kept, no id of a thread, session or
account, and no value of an option that names a key or a token.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(sys.argv[0]))
ENV = ("CLAUDE_CODE_SKIP_PROMPT_HISTORY", "CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION", "CLAUDE_CODE_DISABLE_AUTO_MEMORY",
       "CLAUDE_CODE_DISABLE_ORG_MEMORY", "ENABLE_TOOL_SEARCH", "DISABLE_AUTOUPDATER", "MAX_THINKING_TOKENS")


def install(folder):
    """The two stand-ins for one trial; returns the folder to put first on the path."""
    folder = os.path.join(os.path.abspath(folder), "bin")
    os.makedirs(folder, exist_ok=True)
    others = [p for p in os.environ["PATH"].split(os.pathsep) if not os.path.exists(os.path.join(p, "real-codex")) and not os.path.exists(os.path.join(p, "real-claude"))]
    for name in ("codex", "claude"):
        real = shutil.which(name, path=os.pathsep.join(others))
        path = os.path.join(folder, name)
        if os.path.lexists(path):
            os.remove(path)
        if real:
            shutil.copy(os.path.abspath(__file__), path)
            os.chmod(path, 0o755)
            with open(os.path.join(folder, f"real-{name}"), "w") as f:
                f.write(real)
    return folder


def options(args):
    """The command line, an option with its value, without what is a run's own: no paths, no ids, no keys."""
    out, i = [], 0
    while i < len(args):
        a, value = args[i], args[i + 1] if i + 1 < len(args) and not args[i + 1].startswith("-") else None
        i += 1
        if any(w in a.lower() for w in ("token=", "api_key", "secret", "password")):
            a = "[hidden]"
        elif value is not None and a.startswith("-"):
            i += 1
            low = value.lower()
            if a in ("--session-id", "--resume", "--mcp-config", "--append-system-prompt-file", "--append-system-prompt"):
                value = "[its own]"
            elif any(w in low for w in ("token=", "api_key", "secret", "password")):
                value = "[hidden]"
            elif value.startswith("mcp_servers.") and "tool_timeout" not in value:
                value = value.split("=", 1)[0] + "=[its own]"
            elif value.startswith("{"):
                value = re.sub(r"/[^ '\"]*/", "", value)  # a hook's command, without its folder
            a = f"{a} {value}"
        out.append(a)
    return out


def sent(name, line):
    """The length of the message in a line sent to the CLI, if it is one."""
    if name == "claude" and line.get("type") == "user":
        return len(str((line.get("message") or {}).get("content") or ""))
    if name == "codex" and line.get("method") == "turn/start":
        return sum(len(i.get("text") or "") for i in (line.get("params") or {}).get("input") or [])
    if name == "codex" and line.get("method") == "thread/start":
        return -len((line.get("params") or {}).get("developerInstructions") or "") or None  # none given, nothing to say
    return None


def got(name, e, keep, so_far):
    """What one line from the CLI says, in the meter's words. `so_far` remembers each Codex thread's running total: the
    CLI says the same usage again when something beside the tokens changes. A thread the agent started of its own is
    used up like any other, but its turns are not turns of the agent."""
    if name == "codex":
        kind, q = e.get("method"), e.get("params") or {}
        thread = q.get("threadId")
        if kind == "thread/tokenUsage/updated":
            total = (q["tokenUsage"].get("total") or {}).get("totalTokens")
            if total is not None and so_far.get(thread) == total:
                return
            so_far[thread] = total
            u = q["tokenUsage"]["last"]
            keep(call=1, input=u.get("inputTokens", 0) - u.get("cachedInputTokens", 0), read=u.get("cachedInputTokens", 0),
                 write=0, output=u.get("outputTokens", 0))
        elif kind == "item/completed":
            i = q.get("item") or {}
            keep(item=i.get("type"), tool=i.get("tool"), chars=len(i.get("text") or ""), status=i.get("status"))
        elif kind == "turn/completed" and so_far.setdefault("own", thread) == thread:
            keep(turn=(q.get("turn") or {}).get("status"))
        elif not kind and isinstance(e.get("result"), dict) and e["result"].get("thread"):
            so_far.setdefault("own", e["result"]["thread"].get("id"))
            keep(model=e["result"].get("model"), effort=e["result"].get("reasoningEffort"))
    elif e.get("type") == "system" and e.get("subtype") == "init":
        keep(model=e.get("model"), tools=sorted(e.get("tools") or []), permission=e.get("permissionMode"),
             skills=len(e.get("skills") or []), agents=sorted(e.get("agents") or []),
             servers=[s.get("name") for s in e.get("mcp_servers") or [] if isinstance(s, dict)])
    elif e.get("type") == "assistant":
        m = e.get("message") or {}
        u = m.get("usage") or {}
        keep(call=m.get("id"), input=u.get("input_tokens", 0), read=u.get("cache_read_input_tokens", 0),
             write=u.get("cache_creation_input_tokens", 0), output=u.get("output_tokens", 0))
        for b in m.get("content") or []:
            if isinstance(b, dict):
                keep(item=b.get("type"), tool=b.get("name"), chars=len(b.get("text") or ""))
    elif e.get("type") == "result":
        keep(turn=e.get("subtype"), total=e.get("modelUsage") or {}, cost=e.get("total_cost_usd"))


def read(folder):
    """What each process of a trial did, from its file: how it was started, its messages, calls, tools and tokens."""
    out = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".jsonl"):
            continue
        a = {"cli": name.split("-")[0], "started": [], "environment": {}, "arm": "", "models": set(), "offered": None, "messages": [],
             "calls": [], "tools": {}, "turns": 0, "ended": {}, "instructions": 0, "cost": 0.0, "total": None, "facts": {}}
        at = {}
        for line in open(os.path.join(folder, name)):
            try:
                e = json.loads(line)
            except ValueError:
                break  # a torn last line
            if "started" in e:
                a.update(started=e["started"], environment=e["environment"], arm=e["arm"])
            elif "message" in e:
                if e["message"]:
                    a["messages"].append(e["message"])
            elif "instructions" in e:
                a["instructions"] = e["instructions"]
            elif "model" in e:
                a["models"].add(e["model"])
                if "tools" in e:
                    a["offered"] = e["tools"]
                a["facts"].update({k: e[k] for k in ("effort", "permission", "skills", "agents", "servers") if k in e})
            elif "call" in e:
                use = {k: e[k] for k in ("input", "read", "write", "output")}
                if isinstance(e["call"], str) and e["call"] in at:  # Claude Code reports a call once for each block
                    a["calls"][at[e["call"]]].update(output=max(use["output"], a["calls"][at[e["call"]]]["output"]))
                else:
                    at[e["call"]] = len(a["calls"])
                    a["calls"].append({**use, "turn": a["turns"]})
            elif "turn" in e:
                a["turns"] += 1
                a["ended"][str(e["turn"])] = a["ended"].get(str(e["turn"]), 0) + 1
                if e.get("total"):  # the process's own running totals, over every model it used
                    a["total"], a["cost"] = e["total"], e.get("cost") or 0.0
                    a["models"].update(e["total"])
            elif e.get("tool") or e.get("item") in ("commandExecution", "fileChange", "webSearch", "collabAgentToolCall"):
                tool = e.get("tool") or e["item"]
                a["tools"][tool] = a["tools"].get(tool, 0) + 1
        out.append(a)
    return out


def used(agents):
    """The tokens of a trial's agents: uncached input, output, cached input read and written, cost, the models."""
    total = {"tokens_in": 0, "tokens_out": 0, "tokens_cache_read": 0, "tokens_cache_write": 0, "cost_usd": 0.0}
    for a in agents:
        if a["total"]:
            for u in a["total"].values():
                for key, name in (("tokens_in", "inputTokens"), ("tokens_out", "outputTokens"),
                                  ("tokens_cache_read", "cacheReadInputTokens"), ("tokens_cache_write", "cacheCreationInputTokens")):
                    total[key] += u.get(name) or 0
            total["cost_usd"] += a["cost"]
        else:
            for c in a["calls"]:
                for key, name in (("tokens_in", "input"), ("tokens_out", "output"), ("tokens_cache_read", "read"), ("tokens_cache_write", "write")):
                    total[key] += c[name]
    return {**total, "cost_usd": round(total["cost_usd"], 6), "models": " ".join(sorted({m for a in agents for m in a["models"] if m})),
            "metered": f"{sum(1 for a in agents if a['calls'])}/{len(agents)}", "model_calls": sum(len(a["calls"]) for a in agents)}


def main():
    name = os.path.basename(sys.argv[0])
    args = sys.argv[1:]
    real = open(os.path.join(HERE, f"real-{name}")).read().strip()
    folder = os.path.dirname(HERE)
    if not ("app-server" in args or "stream-json" in args):
        os.execv(real, [real, *args])
    log, lock = open(os.path.join(folder, f"{name}-{time.time_ns()}-{os.getpid()}.jsonl"), "a", buffering=1), threading.Lock()

    def keep(**what):
        with lock:
            log.write(json.dumps({"t": round(time.time(), 3), **what}) + "\n")

    here = os.getcwd()
    keep(started=options(args), environment={k: os.environ[k] for k in ENV if k in os.environ},
         arm="omar" if "/.omar/" in here else "plain" if "/agents/" in here else "other")
    for a, value in zip(args, args[1:]):  # what the arm itself tells its agents, by length: Codex is told on the protocol
        if a == "--append-system-prompt-file" and os.path.exists(value):
            keep(instructions=len(open(value).read()))
    p = subprocess.Popen([real, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def feed():
        for raw in sys.stdin.buffer:
            try:
                p.stdin.write(raw)
                p.stdin.flush()
            except OSError:
                return
            try:
                n = sent(name, json.loads(raw))
            except (ValueError, AttributeError):
                continue
            if n is not None:
                keep(**({"message": n} if n >= 0 else {"instructions": -n}))
        try:
            p.stdin.close()
        except OSError:
            pass

    threading.Thread(target=feed, daemon=True).start()
    so_far = {}
    for raw in p.stdout:
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()
        try:
            e = json.loads(raw)
            if isinstance(e, dict):
                got(name, e, keep, so_far)
        except (ValueError, KeyError, TypeError, AttributeError) as x:
            if not isinstance(x, ValueError):  # a line that is no JSON is the CLI's own business
                keep(unread=type(x).__name__)
    sys.exit(p.wait())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--install"]:
        print(install(sys.argv[2]))
    else:
        main()
