#!/usr/bin/env python3
"""The audit (parity.py) has to pass two arms that match and to fail each fault this study has had."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import parity  # noqa: E402

START = ["-p", "--dangerously-skip-permissions", "--disallowedTools Agent,Task,Workflow,ScheduleWakeup,TaskReminder"]
TOOLS = ["Bash", "Edit", "Read"]


def trial(folder, arm, turns=10, start=START, tools=TOOLS, base=12000, message=360, output=20, closing=False, again=0, instructions=0, reads=0, search=0):
    """The meter's file of one agent: `closing` a second call a turn, `again` tokens the CLI adds each turn on its own,
    `reads` tool calls a turn, `search` tokens one tool call in the first turn gives back."""
    os.makedirs(folder)
    lines = [{"started": start, "environment": {}, "arm": arm}, {"model": "m", "tools": tools, "permission": "bypassPermissions", "skills": 0}]
    if instructions:
        lines.append({"instructions": instructions})
    size = base + instructions / parity.CHARS
    for n in range(turns):
        lines.append({"message": message})
        size += message / parity.CHARS + (again if n else 0)
        if search and not n:
            lines.append({"call": "search", "input": 0, "read": round(size), "write": 0, "output": 4})
            size += 4 + search
        for k in range(1 + closing + reads):
            lines.append({"call": f"{n}.{k}", "input": 0, "read": round(size), "write": 0, "output": output if k == 0 else 4})
            size += output if k == 0 else 4
            if k < reads:
                lines.append({"item": "tool_use", "tool": "Read"})
                size += 300
        lines.append({"turn": "success"})
    with open(os.path.join(folder, "claude-1-1.jsonl"), "w") as f:
        f.writelines(json.dumps(x) + "\n" for x in lines)
    return folder


def verdict(omar, plain):
    with tempfile.TemporaryDirectory() as d:
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            rc = parity.main([trial(os.path.join(d, "omar"), "omar", **omar), trial(os.path.join(d, "plain"), "plain", **plain)])
        return rc, said.getvalue()


def test_arms_that_differ_in_who_coordinates_pass():
    rc, said = verdict(dict(turns=10, instructions=900, start=[*START, "--mcp-config [its own]"], tools=[*TOOLS, "mcp__omar__omar_complete"]), dict(turns=20, message=90))
    assert rc == 0 and "UNEXPLAINED" not in said and "OMAR's own tools" in said, said


def test_a_pass_is_written_only_when_every_job_passes():
    run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "parity.py"), *a], capture_output=True, text=True)  # noqa: E731
    with tempfile.TemporaryDirectory() as d:
        note = os.path.join(d, "note")
        good = [trial(os.path.join(d, "o1"), "omar"), trial(os.path.join(d, "p1"), "plain", turns=20)]
        bad = [trial(os.path.join(d, "o2"), "omar", closing=True), trial(os.path.join(d, "p2"), "plain")]
        assert run(*good, "--", *bad, "--pass", note).returncode == 1 and not os.path.exists(note)
        assert run(*good, "--", *good[:1], "--pass", note).returncode == 2 and not os.path.exists(note)   # nothing to compare with
        os.makedirs(os.path.join(d, "empty"))
        assert run(os.path.join(d, "empty"), good[1], "--pass", note).returncode == 1 and not os.path.exists(note)
        assert run(*good, "--", *good, "--pass", note).returncode == 0 and os.path.exists(note)


def test_a_tool_only_one_arm_is_offered_fails():
    rc, said = verdict({}, dict(tools=[*TOOLS, "Agent"], start=[x.replace("Agent,", "") for x in START], base=14300))
    assert rc == 1 and "offered only to plain agents: Agent" in said and "CLI's own part of a first request differs" in said, said
    assert "only OMAR's agents have Agent switched off" in said, said


def test_a_list_the_cli_sends_again_fails():
    rc, said = verdict({}, dict(turns=20, again=400))
    assert rc == 1 and "beyond what was sent and said" in said, said


def test_a_model_call_after_the_hand_in_fails():
    rc, said = verdict(dict(closing=True), {})
    assert rc == 1 and "OMAR's agents take 2.00 model calls a turn" in said, said


def test_a_mailbox_the_agents_read_fails():
    rc, said = verdict({}, dict(reads=2))
    assert rc == 1 and "plain agents take 3.00 model calls a turn" in said, said


def test_a_tool_an_agent_uses_of_its_own_is_reported_and_passes():
    """gpt-6-luna now and then searches its tools once, and the 40,000 characters stay in its prompt: its own doing."""
    rc, said = verdict({}, dict(turns=20, search=9600))
    assert rc == 0 and "the agents' own tools added 9,6" in said and "UNEXPLAINED" not in said, said


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"parity: {len(tests)} tests pass")
