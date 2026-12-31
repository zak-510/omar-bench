#!/usr/bin/env python3
"""What happened in one run, read the same way for every setup from the session files Claude Code keeps for each agent:
every model call once with the tokens the model's server reported, the model settings it ran on, the workflows that were
started, and what was done or asked twice. usage: record.py <home folder> <state.db>"""
import collections
import datetime
import glob
import json
import sqlite3
import sys

# US dollars per million tokens, list price of December 22, 2026: input, 5-minute cache write, 1-hour cache write, cache read, output
PRICE = {"claude-opus-5-6": (4, 5, 8, 0.20, 20), "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50)}
KINDS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")


def split(usage):
    wrote = usage.get("cache_creation_input_tokens", 0)
    hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
    return usage["input_tokens"], wrote - hour, hour, usage.get("cache_read_input_tokens", 0), usage["output_tokens"]


def agents(home):
    """One entry for each agent: its calls and the tools it used."""
    out = []
    for path in sorted(glob.glob(f"{home}/.claude/projects/**/*.jsonl", recursive=True)):
        calls, tools, used, folder, refused = {}, collections.Counter(), set(), None, []
        for line in open(path, errors="replace"):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get("message") if isinstance(entry, dict) else None
            folder = folder or (entry.get("cwd") if isinstance(entry, dict) else None)
            if not isinstance(message, dict) or entry.get("type") != "assistant":
                continue
            if entry.get("isApiErrorMessage"):  # the model's server turned the agent away and Claude Code gave up
                refused.append(json.dumps(message.get("content"))[:200])
            elif message.get("usage") and message.get("model") != "<synthetic>":
                calls[message["id"]] = (message["model"], entry.get("effort"), entry.get("version"), message["usage"])  # later lines repeat a call with final numbers
            for block in message["content"] if isinstance(message.get("content"), list) else []:
                if block.get("type") == "tool_use" and block["id"] not in used:
                    used.add(block["id"])
                    tools[block["name"]] += 1
        if calls or refused:
            helper = "/subagents/" in path or "/.omar/" in (folder or "")
            out.append({"agent": "helper" if helper else "first", "calls": calls, "tools": dict(tools), "refused": refused})
    return out


def workflows(home):
    """Claude Code's own record of each workflow it ran. (OMAR's runs come from OMAR, in omar_chat.py.)"""
    out = []
    for path in sorted(glob.glob(f"{home}/.claude/projects/*/*/workflows/wf_*.json")):
        w = json.load(open(path))
        out.append({"name": w.get("workflowName"), "status": w.get("status"), "agents": w.get("agentCount"), "seconds": round((w.get("durationMs") or 0) / 1000), "source": w.get("script")})
    return out


def waited(home):
    """Seconds in which nobody worked, because Claude Code waited for a wake-up its agent had set itself."""
    seen = []
    for path in glob.glob(f"{home}/.claude/projects/**/*.jsonl", recursive=True):
        for line in open(path, errors="replace"):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get("message") and entry.get("timestamp"):
                at = datetime.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
                seen.append((at, entry.get("turnOrigin") == "scheduled"))
    seen.sort()
    return round(sum(now - before for (before, _), (now, woken) in zip(seen, seen[1:]) if woken), 1)


def omar_says(home):
    """OMAR's own count, written when an agent's turn ends."""
    lines = [json.loads(line) for path in glob.glob(f"{home}/.omar/sessions/*/usage/*.jsonl") for line in open(path)]
    return sum(u["input_tokens"] + u["output_tokens"] for u in lines) if lines else None


def repeated(db):
    """Entries in the task's own log that say exactly the same as an earlier one: something done or asked twice. Waiting (tick) may repeat."""
    count = 0
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        for table, skip in (("action_log", {"seq", "step", "before", "after"}), ("ask_log", {"seq"}), ("log", {"at"})):
            names = [row[1] for row in c.execute(f"pragma table_info({table})") if row[1] not in skip]
            if names:
                same = collections.Counter(c.execute(f"select {', '.join(names)} from {table}"))
                count += sum(n - 1 for entry, n in same.items() if "tick" not in entry)
    return count


def read(home, db):
    who = agents(home)
    used, dollars = collections.Counter(), 0.0
    settings = collections.Counter()
    for a in who:
        for model, effort, version, usage in a["calls"].values():
            kinds = split(usage)
            used.update(dict(zip(KINDS, kinds)))
            settings[f"{model} {effort} {version}"] += 1
            price = next((p for m, p in PRICE.items() if model.startswith(m)), None)
            dollars += sum(n * p for n, p in zip(kinds, price)) / 1e6 if price else float("nan")
    return {"used": {**{k: used[k] for k in KINDS}, "tokens": sum(used.values()), "dollars": round(dollars, 4), "calls": sum(settings.values())},
            "settings": dict(settings), "refused": [r for a in who for r in a["refused"]],
            "agents": [{**a, "calls": len(a["calls"])} for a in who], "workflows": workflows(home), "waited": waited(home), "omar_says": omar_says(home), "repeated": repeated(db)}


if __name__ == "__main__":
    print(json.dumps(read(*sys.argv[1:3])))
