#!/usr/bin/env python3
"""Are the two arms the same but for who coordinates? Read from the meter's files (run/tap.py) of one trial of each.

  python3 run/parity.py OMAR_TRIAL PLAIN_TRIAL [PLAIN_TRIAL ...] [-- OMAR_TRIAL PLAIN_TRIAL ...] [--pass FILE]

The folders are the meter's, one for each trial, and -- begins another job's. Exit 1 if anything is unexplained. With
--pass, a pass on every job is written to FILE with the revision it was given for.

It compares what each arm's agents were started with and offered, and accounts for the size of every request: what the
arm itself put in, what the CLI adds on its own, and what each turn adds to the conversation. Whatever differs has to be
in EXPLAINED below, with its reason, or the audit fails and no counted run starts (run/schedule.py, `audited`). Every fault
found in this study's comparisons so far would have failed it: a file mailbox's reads, Codex's list of skills sent
again, tools offered to one arm only, and a model call after the hand-in.
"""
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tap  # noqa: E402

# What may differ, and why. Each is a pattern over the finding's own words.
EXPLAINED = [
    (r"only OMAR's agents are started with (-c mcp_servers\.omar|--mcp-config|--append-system-prompt|--settings .*(claude-hook|crossSession))",
     "how OMAR reaches its agents: its tools, its instructions, its hook"),
    (r"only plain agents are started with (--model|-c model=)", "the plain arm names the model the machine is set to; the model each agent ran on is checked"),
    (r"only plain agents have (CronCreate|Monitor) switched off", "a plain session that sets itself a wake-up holds the run still, as OMAR's do not"),
    (r"offered only to OMAR's agents: ((mcp__omar__\w+|CronCreate|Monitor)(, )?)+$", "OMAR's own tools, and the two switched off above"),
    (r"in their environment CLAUDE_CODE_(SKIP_PROMPT_HISTORY|ENABLE_PROMPT_SUGGESTION)", "where a transcript is kept, and a hint no one reads: neither changes a request"),
    (r"first request holds \d+ more tokens of the CLI's own for OMAR's agents", "OMAR's tools by name; it counts against OMAR"),
]
CLI_PART = 300       # tokens by which the CLI's own part of a first request may differ between the arms
OMAR_PART = 1000     # and by which it may be larger for OMAR's agents, whose tools it names
CALLS_A_TURN = 1.25  # model calls a turn, the tool calls the CLI names apart (a call after each hand-in makes it 2)
UNEXPLAINED = 40     # tokens that may appear from one turn to the next beyond the message sent and the model's own output
CHARS = 3.6          # characters a token, about, for this English; a message's own size may be off by OFF of itself
OFF = 0.4


def facts(agents):
    """One arm's agents, summed up."""
    turns = sum(a["turns"] for a in agents) or 1
    calls = sum(len(a["calls"]) for a in agents)
    size = lambda c: c["input"] + c["read"] + c["write"]  # noqa: E731
    first = [size(a["calls"][0]) for a in agents if a["calls"]]
    own = [(a["instructions"] + (a["messages"][0] if a["messages"] else 0)) / CHARS for a in agents if a["calls"]]
    # From one turn to the next a conversation may grow by the model's own words and the next message: anything more is the
    # CLI's or the harness's doing. Within a turn it grows by what the agent's own tools gave back, which is the agent's.
    beyond = asked = inside = grown = 0.0
    for a in agents:
        # Claude Code gives a call's output whole only in its totals, so there it is the mean over the calls.
        mean = sum(u.get("outputTokens") or 0 for u in a["total"].values()) / len(a["calls"]) if a["total"] and a["calls"] else None
        for before, after in zip(a["calls"], a["calls"][1:]):
            more = size(after) - size(before)
            grown += more
            more -= before["output"] if mean is None else mean
            if before["turn"] == after["turn"]:
                inside += more
            else:
                message = a["messages"][after["turn"]] / CHARS if after["turn"] < len(a["messages"]) else 0
                beyond += more - message
                asked += message
    tools = {}
    for a in agents:
        for name, n in a["tools"].items():
            tools[name] = tools.get(name, 0) + n
    return {"agents": len(agents), "turns": turns, "calls": calls, "first": statistics.median(first) if first else 0,
            "cli": statistics.median([f - o for f, o in zip(first, own)]) if first else 0, "tools": tools,
            "calls_a_turn": calls / turns, "beyond": beyond / turns, "grown": grown / turns, "asked": asked / turns, "inside": inside,
            "started": {o for a in agents for o in a["started"] if not o.startswith(("--session-id", "--resume", "--disallowedTools"))},
            "off": {t for a in agents for o in a["started"] if o.startswith("--disallowedTools ") for t in o.split(" ", 1)[1].split(",")},
            "environment": {f"{k}={v}" for a in agents for k, v in a["environment"].items()},
            "models": {m for a in agents for m in a["models"] if m}, "offered": {t for a in agents for t in a["offered"] or []},
            "told": {f"{k} {a['facts'][k]}" for a in agents for k in ("effort", "permission", "skills") if a["facts"].get(k) is not None},
            "tokens": tap.used(agents)}


def compare(omar, plain):
    """The findings, one line each."""
    out = [f"{name} made no model call the meter saw" for name, a in (("OMAR's agents", omar), ("plain agents", plain)) if not a["calls"]]
    for name, a, b in (("OMAR's agents", omar, plain), ("plain agents", plain, omar)):
        for o in sorted(a["started"] - b["started"]):
            out.append(f"only {name} are started with {o}")
        for o in sorted(a["off"] - b["off"]):
            out.append(f"only {name} have {o} switched off")
        for o in sorted(a["environment"] - b["environment"]):
            out.append(f"only {name} have in their environment {o}")
        for o in sorted(a["told"] - b["told"]):
            out.append(f"only {name} report {o}")
    if omar["models"] != plain["models"]:
        out.append(f"the models differ: {sorted(omar['models'])} against {sorted(plain['models'])}")
    if omar["offered"] or plain["offered"]:
        mcp = lambda s: {t for t in s if t.startswith("mcp__omar__")}  # noqa: E731
        for name, a, b in (("OMAR's agents", omar, plain), ("plain agents", plain, omar)):
            only = a["offered"] - b["offered"]
            for group in (mcp(only), only - mcp(only)):
                if group:
                    out.append(f"offered only to {name}: {', '.join(sorted(group))}")
    more = omar["cli"] - plain["cli"]
    if CLI_PART < more <= OMAR_PART:
        out.append(f"a first request holds {more:.0f} more tokens of the CLI's own for OMAR's agents")
    elif abs(more) > CLI_PART:
        out.append(f"the CLI's own part of a first request differs: about {omar['cli']:,.0f} tokens for OMAR's agents against {plain['cli']:,.0f}")
    for name, a in (("OMAR's agents", omar), ("plain agents", plain)):
        spare = (a["calls"] - sum(a["tools"].values())) / a["turns"]
        if a["calls_a_turn"] > CALLS_A_TURN and spare > 1 - 1e-9 or a["calls_a_turn"] > 1.5:
            out.append(f"{name} take {a['calls_a_turn']:.2f} model calls a turn")
        if a["beyond"] > UNEXPLAINED + OFF * a["asked"]:
            out.append(f"from one turn to the next {a['beyond']:.0f} tokens are added to {name + chr(39)} conversations beyond what was sent and said")
    return out


def main(folders):
    arms = [facts(tap.read(f)) for f in folders]
    omar, bad = arms[0], 0
    label = lambda a: f"{a['agents']} agents, {a['turns']} turns, {a['calls']} model calls ({a['calls_a_turn']:.2f} a turn), first request {a['first']:,.0f} tokens (the CLI's own part about {a['cli']:,.0f}), a turn adds {a['grown']:.0f} ({a['beyond']:.0f} beyond what was sent and said), the agents' own tools added {max(a['inside'], 0):,.0f}, {sum(a['tokens'][k] for k in ('tokens_in', 'tokens_out', 'tokens_cache_read', 'tokens_cache_write')):,} tokens in all, tool calls named {a['tools'] or 'none'}"  # noqa: E731
    print(f"OMAR:  {label(omar)}")
    for folder, plain in zip(folders[1:], arms[1:]):
        print(f"plain: {label(plain)}")
        for finding in compare(omar, plain):
            why = next((reason for pattern, reason in EXPLAINED if re.search(pattern, finding)), None)
            bad += why is None
            print(f"   {'explained  ' if why else 'UNEXPLAINED'} {finding}" + (f": {why}" if why else ""))
    print("parity: the arms differ only in what is explained" if not bad else f"parity: {bad} unexplained difference(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    args, note = sys.argv[1:], ""
    if "--pass" in args:
        i = args.index("--pass")
        note = args[i + 1]
        del args[i:i + 2]
    jobs = [[]]
    for a in args:
        jobs.append([]) if a == "--" else jobs[-1].append(a)
    rc = 0 if all(len(job) > 1 for job in jobs) else 2  # a job with no plain trial compares nothing
    for job in jobs if not rc else []:
        rc = max(rc, main(job))
    if note and rc == 0:
        revision = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "REVISION")
        with open(note, "w") as f:
            f.write(open(revision).read().strip() if os.path.exists(revision) else "")
    sys.exit(rc)
