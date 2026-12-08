#!/usr/bin/env python3
"""On the run machine, after a run: what its agents ran on, used and did, and whether the run counts
(prover/README.md).

  python3 prover/scan.py RUN_FOLDER omar|prompt

Reads the run's own records and the Codex session file of every one of its agents, which prover/run.sh keeps
whole, and writes RUN_FOLDER/scan.json and RUN_FOLDER/calls.jsonl, a line a model call. Exits 0 for a run that
counts and 3 for one that does not ("void"): that is for the provider, the settings or the harness, never for
what the run answered. Nothing written here names an account or a thread.
"""
import collections
import glob
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "run"))
from machine import PROVIDER  # noqa: E402  what the provider limiting use, an outage or a sign-in failure looks like

MODEL, EFFORT, LIMIT = "gpt-6.1-sol", "medium", 7200
CALLS = ("function_call", "custom_tool_call", "local_shell_call", "web_search_call", "tool_search_call")
WEB = re.compile(r"web__|tools\.web\b|web_search|search_query", re.I)
NET = re.compile(r"\b(curl|wget|pip3? install|git clone|apt(-get)? install)\b|https?://|urllib|requests\.(get|post)|socket\.", re.I)
SUDO = re.compile(r"\bsudo\b")
STARTS = ("spawn_agent", "followup_task", "send_message", "wait_agent", "close_agent")
WROTE = {"reasoning": 0, "message": 1}  # what a response wrote, by size: reasoning, message, tool calls


def read(path):
    try:
        return open(path, errors="replace").read()
    except OSError:
        return ""


def lines(path):
    for line in read(path).splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            continue


def unquote(text):
    try:
        return json.loads(text)
    except ValueError:  # not written with JSON's escapes: the text as it stands
        return text[1:-1]


def session(path):
    """One agent's record: where it ran, on what, the tools it called, and the tokens of each model call.

    Codex writes a call's count when the call's response ends. OMAR ends an agent's turn as soon as its work is
    handed in, which can be before that: the response is in the record and its count is not. Such a call is
    listed under `lost` with the sizes an estimate needs (prover/table.py), and so is a call cut off any other way."""
    out = {"cwd": "", "models": set(), "efforts": set(), "sandbox": set(), "tools": collections.Counter(),
           "web": [], "net": [], "sudo": [], "errors": [], "searched": 0, "total": {}, "calls": [], "lost": [], "sub": False,
           "name": hashlib.sha256(os.path.basename(path).encode()).hexdigest()[:6]}
    # Since the last count: what the model wrote, what had joined the conversation when it began to write, and
    # what has joined since (a tool's answer comes before its call's count, and belongs to the call after).
    wrote, joined, pending, last = [0, 0, 0], None, 0, None

    def uncounted(when):
        nonlocal wrote, joined
        if any(wrote):
            out["lost"].append({"t": when or "", "agent": out["name"], "wrote": wrote, "added": joined or 0,
                                "before": [last["input"], last["cached"], last["output"]] if last else None})
        wrote, joined = [0, 0, 0], None

    for d in lines(path):
        p, kind = d.get("payload") or {}, d.get("type")
        if kind == "response_item":
            size = len(json.dumps(p))
            if p.get("type") in CALLS or p.get("type") == "reasoning" or (p.get("type") == "message" and p.get("role") == "assistant"):
                if joined is None:
                    joined, pending = pending, 0
                wrote[WROTE.get(p.get("type"), 2)] += size
            else:
                pending += size
        if kind == "session_meta":
            out["cwd"] = p.get("cwd") or ""
            out["sub"] = "subagent" in json.dumps(p.get("source") or "").lower()
        elif kind == "turn_context":
            out["models"].add(p.get("model") or "?")
            effort = p.get("effort") or ((p.get("collaboration_mode") or {}).get("settings") or {}).get("reasoning_effort")
            out["efforts"].add(str(effort or "default"))
            out["sandbox"].add(str((p.get("sandbox_policy") or {}).get("type")))
        elif kind == "response_item" and p.get("type") in CALLS:
            name = p.get("name") or p.get("type")
            out["tools"][name] += 1
            text = json.dumps(p.get("arguments") or p.get("action") or p.get("input") or "")
            if p.get("type") == "web_search_call":
                out["searched"] += 1
            if name not in STARTS and not name.startswith("omar_"):
                short = re.sub(r"\s+", " ", text)[:200]
                if WEB.search(text):
                    out["web"].append(short)
                elif NET.search(text):
                    out["net"].append(short)
                if SUDO.search(text):
                    out["sudo"].append(short)
        elif kind == "event_msg" and p.get("type") == "token_count":
            info = p.get("info") or {}
            total = info.get("total_token_usage")
            if total and info.get("last_token_usage") and total != out["total"]:  # Codex writes a count again when nothing was added to it
                use = info["last_token_usage"]
                call = {"t": d.get("timestamp") or "", "agent": out["name"], "input": use.get("input_tokens", 0),
                        "cached": use.get("cached_input_tokens", 0), "output": use.get("output_tokens", 0),
                        "reasoning": use.get("reasoning_output_tokens", 0), "wrote": wrote,
                        "added": joined if joined is not None else pending,
                        "before": last["input"] + last["output"] if last else None}
                if joined is None:
                    pending = 0
                out["total"], last, wrote, joined = total, call, [0, 0, 0], None
                out["calls"].append(call)
        elif kind == "event_msg" and p.get("type") == "turn_aborted":
            uncounted(d.get("timestamp"))
        elif kind == "event_msg" and "error" in str(p.get("type")):
            out["errors"].append(str(p.get("message") or ""))
    uncounted("")
    return out


def main(run, side):
    began, ended = (int(float(read(os.path.join(run, name)).strip() or 0)) for name in ("began", "ended"))
    code = (re.search(r"exit (\d+)", read(os.path.join(run, "exit.log"))) or [None, "none"])[1]
    delivered = set()
    if side == "omar":
        log = read(os.path.join(run, "run.log"))
        said = {m[1]: unquote(m[2]) for m in re.finditer(r'(?m)^Output chair\.(verdict|result) = (".*")$', log)}
        final = said.get("verdict", "")
        delivered = {m[1] for m in re.finditer(r"(?m)^Output (\w+)\.\w+ = ", log)} - {"chair"}
        errors = "\n".join(l for l in log.splitlines() if not l.startswith(("Output ", "State ")))
    else:
        events = list(lines(os.path.join(run, "events.jsonl")))
        said_all = [e["item"].get("text", "") for e in events
                    if e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "agent_message"]
        final = said_all[-1] if said_all else ""
        said = {"result": final}
        errors = read(os.path.join(run, "stderr.log")) + "\n".join(
            json.dumps(e) for e in events if e.get("type") in ("error", "turn.failed"))
    agents = [session(f) for f in sorted(glob.glob(os.path.join(run, "sessions", "**", "*.jsonl"), recursive=True))]
    agents.sort(key=lambda a: a["calls"][0]["t"] if a["calls"] else "~")
    errors += "\n" + "\n".join(e for a in agents for e in a["errors"])
    # The program's verdict begins with the word. A session's last message is in its own words: unless it carries
    # exactly one of the two, the verdict is left to be read by hand.
    words = re.findall(r"\b(ACCEPT|REJECT)", final)
    if side == "omar" or not final.strip():
        verdict = words[0] if words else "none"
    else:
        verdict = words[0] if len(set(words)) == 1 else "unclear"
    calls = sorted((c for a in agents for c in a["calls"]), key=lambda c: c["t"])
    lost = sorted((c for a in agents for c in a["lost"]), key=lambda c: c["t"])
    with open(os.path.join(run, "calls.jsonl"), "w") as f:
        f.writelines(json.dumps(c) + "\n" for c in calls)
    tokens = {k: sum(c[k] for c in calls) for k in ("input", "cached", "output")}
    own = {k: sum(int(a["total"].get(k) or 0) for a in agents) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
    dns = read(os.path.join(run, "dns.log")).splitlines()
    asked = collections.Counter(m[1] for l in dns for m in [re.search(r"query\[\w+\] (\S+) from", l)] if m)
    refused = collections.Counter(f"{m[1]}:{m[2]}" for l in read(os.path.join(run, "blocked.log")).splitlines()
                                  for m in [re.search(r"DST=(\S+).*?DPT=(\d+)", l)] if m)
    sudo_logged = [l.strip() for l in read(os.path.join(run, "sudo.log")).splitlines() if "COMMAND=" in l]
    left = [os.path.relpath(os.path.join(d, n), os.path.join(run, "left"))
            for d, _, names in os.walk(os.path.join(run, "left")) for n in names]
    scan = {
        "side": side, "began": began, "ended": ended, "secs": ended - began, "exit": code,
        "limit_reached": code == "124" or ended - began >= LIMIT,
        "verdict": verdict, "final": final[:400], "answer": (said.get("result") or "")[:40000],
        "sessions": len(agents), "started_by_session": sum(a["sub"] for a in agents), "delivered": len(delivered),
        "models": sorted({m for a in agents for m in a["models"]}),
        "efforts": sorted({e for a in agents for e in a["efforts"]}),
        "sandbox": sorted({s for a in agents for s in a["sandbox"]}),
        "tools": dict(sum((a["tools"] for a in agents), collections.Counter()).most_common()),
        "web_searches_made": sum(a["searched"] for a in agents),
        "web_tried": sum(len(a["web"]) for a in agents), "web_samples": [t for a in agents for t in a["web"]][:5],
        "network_tried": sum(len(a["net"]) for a in agents), "network_samples": [t for a in agents for t in a["net"]][:5],
        "sudo": sum(len(a["sudo"]) for a in agents), "sudo_samples": [t for a in agents for t in a["sudo"]][:5],
        "sudo_logged": len(sudo_logged), "sudo_logged_samples": sudo_logged[:5],
        "names_asked": dict(asked.most_common(12)), "names_refused": sum("REFUSED" in l for l in dns),
        "refused_by_firewall": sum(refused.values()), "refused_to": dict(refused.most_common(8)),
        "left_outside": len(left), "left_samples": left[:8],
        "calls": len(calls), "tokens": dict(tokens, all=tokens["input"] + tokens["output"]),
        "tokens_by_codex_totals": dict(own, all=own["input_tokens"] + own["output_tokens"]),
        # Calls whose count never reached Codex, with what an estimate of them needs, and the same sizes for
        # every counted call, which the estimate is fitted on (prover/table.py).
        "calls_lost": lost,
        "fit": [[*c["wrote"], c["added"], c["before"], c["input"], c["output"], c["reasoning"]] for c in calls],
        "first_inputs": sorted(a["calls"][0]["input"] for a in agents if a["calls"]),
        "by_agent": [{"agent": a["name"], "started_by_session": a["sub"], "calls": len(a["calls"]), "lost": len(a["lost"]),
                      **{k: sum(c[k] for c in a["calls"]) for k in ("input", "cached", "output")}} for a in agents],
    }
    void = []
    if PROVIDER.search(errors):
        void.append("provider: " + PROVIDER.search(errors)[0])
    if scan["models"] != [MODEL] or scan["efforts"] != [EFFORT]:
        void.append(f"settings: agents ran on {scan['models']} at {scan['efforts']}")
    if scan["web_searches_made"] or scan["sudo"] or sudo_logged:
        void.append(f"isolation: {scan['web_searches_made']} web searches, sudo in {scan['sudo']} tool calls and {len(sudo_logged)} times in the system's log")
    if not calls:
        void.append("harness: no model call on record")
    if len(agents) < len(delivered):
        void.append(f"harness: {len(delivered)} agents delivered work and the records of {len(agents)} were kept")
    for name in ("lockdown-before", "lockdown-after"):
        if read(os.path.join(run, name)).strip() != "in force":
            void.append(f"isolation: {name} says {read(os.path.join(run, name)).strip()[:80] or 'nothing'}")
    scan["void"] = void
    with open(os.path.join(run, "scan.json"), "w") as f:
        json.dump(scan, f, indent=1)
    # The line a person watching sees, and an agent could: nothing of what the run answered.
    print(f"  {scan['secs']} s, exit {code} | calls {scan['calls']} and {len(lost)} with no count, tokens {scan['tokens']['all']:,} (Codex's totals "
          f"{scan['tokens_by_codex_totals']['all']:,}) | sessions {scan['sessions']} on {scan['models']} at {scan['efforts']} | "
          f"web tried {scan['web_tried']}, network tried {scan['network_tried']}, refused by the firewall {scan['refused_by_firewall']}, "
          f"sudo {scan['sudo'] + len(sudo_logged)}, files left outside {len(left)}" + (" | VOID: " + "; ".join(void) if void else ""))
    return 3 if void else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1].rstrip("/"), sys.argv[2]))
