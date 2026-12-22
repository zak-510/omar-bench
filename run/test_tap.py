#!/usr/bin/env python3
"""The meter (tap.py) needs no model to be tried: a stand-in CLI speaks each protocol through it."""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tap  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
say = lambda e: print(json.dumps(e), flush=True)
if "--version" in sys.argv:
    print("fake 1.0 " + " ".join(sys.argv[1:])); sys.exit(0)
print("not a line of the protocol", flush=True)
for n, line in enumerate(sys.stdin, 1):
    m = json.loads(line)
    if "stream-json" in sys.argv:
        if n == 1: say({"type": "system", "subtype": "init", "model": "claude-x", "tools": ["Read", "Bash"], "permissionMode": "bypassPermissions", "session_id": "SECRET-ID"})
        for block in ({"type": "text", "text": "SECRET-WORDS"}, {"type": "tool_use", "name": "Bash", "input": {"command": "SECRET-COMMAND"}}):
            say({"type": "assistant", "message": {"id": f"m{n}", "content": [block], "usage": {"input_tokens": 3, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10, "output_tokens": 5}}})
        say({"type": "result", "subtype": "success", "total_cost_usd": 0.5 * n, "modelUsage": {"claude-x": {"inputTokens": 3 * n, "cacheReadInputTokens": 100 * n, "cacheCreationInputTokens": 10 * n, "outputTokens": 6 * n}}})
    elif m["method"] == "thread/start":
        say({"id": m["id"], "result": {"thread": {"id": "SECRET-ID"}, "model": "gpt-x", "reasoningEffort": "medium"}})
    else:
        tell = lambda kind, thread="SECRET-ID", **more: say({"method": kind, "params": dict(more, threadId=thread)})
        usage = lambda total, i, c, o: {"total": {"totalTokens": total}, "last": {"inputTokens": i, "cachedInputTokens": c, "outputTokens": o}}
        tell("item/completed", item={"type": "mcpToolCall", "tool": "omar_complete", "status": "completed"})
        tell("thread/tokenUsage/updated", tokenUsage=usage(1040, 1000, 900, 40))
        tell("thread/tokenUsage/updated", tokenUsage=usage(1040, 1000, 900, 40))   # said again
        tell("item/completed", item={"type": "agentMessage", "text": ""})
        tell("thread/tokenUsage/updated", tokenUsage=usage(2094, 1050, 1000, 4))
        if "helper" in sys.argv:   # a thread the agent started of its own
            tell("thread/tokenUsage/updated", "OTHER", tokenUsage=usage(500, 480, 0, 20))
            tell("turn/completed", "OTHER", turn={"status": "completed"})
        tell("turn/completed", turn={"status": "completed"})
sys.exit(7)
'''


def through(name, args, lines, where="/.omar/x"):
    """What the CLI says with the meter in front and without it, its exit codes, and the trial as the meter has it."""
    with tempfile.TemporaryDirectory() as d:
        real, cwd = os.path.join(d, "real"), d + where
        os.makedirs(real), os.makedirs(cwd)
        for n in ("codex", "claude"):
            open(os.path.join(real, n), "w").write(FAKE), os.chmod(os.path.join(real, n), 0o755)
        path = os.environ["PATH"]
        os.environ["PATH"] = real + os.pathsep + path
        try:
            front = tap.install(os.path.join(d, "trial"))
            again = tap.install(os.path.join(d, "trial"))   # a second time finds the real one, not itself
            assert front == again and open(os.path.join(front, f"real-{name}")).read() == os.path.join(real, name)
        finally:
            os.environ["PATH"] = path
        run = lambda folder: subprocess.run([os.path.join(folder, name), *args], input="".join(json.dumps(x) + "\n" for x in lines),  # noqa: E731
                                            capture_output=True, text=True, cwd=cwd)
        plain, metered = run(real), run(front)
        kept = "".join(open(os.path.join(d, "trial", f)).read() for f in os.listdir(os.path.join(d, "trial")) if f.endswith(".jsonl"))
        return plain, metered, tap.read(os.path.join(d, "trial")), kept


TURN = [{"id": 1, "method": "thread/start", "params": {"developerInstructions": "x" * 30}},
        {"id": 2, "method": "turn/start", "params": {"input": [{"type": "text", "text": "SECRET-TASK"}]}}]


def test_the_cli_is_passed_through_untouched():
    for name, args, lines in (("codex", ["app-server", "-c", 'model="gpt-x"'], TURN),
                              ("claude", ["-p", "--output-format", "stream-json"], [{"type": "user", "message": {"content": "SECRET-TASK"}}] * 2)):
        plain, metered, _, _ = through(name, args, lines)
        assert (plain.stdout, plain.returncode) == (metered.stdout, metered.returncode) and plain.returncode == 7, (name, metered)
    plain, metered, agents, _ = through("claude", ["--version"], [])   # any other use of the CLI is not metered
    assert plain.stdout == metered.stdout and not agents


def test_options_keep_their_values_but_not_a_runs_own():
    assert tap.options(["-p", "--model", "m", "--session-id", "abc", "--mcp-config", "/home/me/x.json", "--disallowedTools", "A,B",
                        "--settings", '{"hooks":"\'/home/me/.omar/bin/omar\' claude-hook"}', "-c", "mcp_servers.omar.command=/home/me/omar"]) == \
        ["-p", "--model m", "--session-id [its own]", "--mcp-config [its own]", "--disallowedTools A,B",
         "--settings {\"hooks\":\"'omar' claude-hook\"}", "-c mcp_servers.omar.command=[its own]"]


def test_codex_calls_tools_and_the_closing_call_are_kept_and_no_text():
    _, _, agents, kept = through("codex", ["app-server", "-c", "mcp_servers.omar.command=/home/me/x", "-c", "x_api_key=1"], TURN)
    a = agents[0]
    assert (a["arm"], a["models"], a["instructions"], a["messages"], a["turns"]) == ("omar", {"gpt-x"}, 30, [11], 1), a
    assert a["tools"] == {"omar_complete": 1} and [c["output"] for c in a["calls"]] == [40, 4], a
    assert tap.used(agents)["tokens_in"] == 150 and tap.used(agents)["tokens_cache_read"] == 1900 and tap.used(agents)["model_calls"] == 2
    assert "SECRET" not in kept and "/home/me" not in kept and "[hidden]" in kept, kept
    _, _, agents, _ = through("codex", ["app-server"], [{"id": 1, "method": "thread/start", "params": {}}, TURN[1]])
    assert agents[0]["messages"] == [11] and not agents[0]["instructions"], agents   # an arm that tells its agents nothing
    _, _, agents, _ = through("codex", ["app-server", "helper"], TURN)   # its tokens count, its turn is not the agent's
    assert agents[0]["turns"] == 1 and tap.used(agents)["model_calls"] == 3 and tap.used(agents)["tokens_in"] == 630, agents


def test_claude_totals_are_its_own_and_a_call_in_two_blocks_is_one():
    _, _, agents, kept = through("claude", ["-p", "--output-format", "stream-json", "--session-id", "SECRET-ID"],
                                 [{"type": "user", "message": {"content": "SECRET-TASK"}}] * 2, where="/agents/bare/node-1")
    a, use = agents[0], tap.used(agents)
    assert a["arm"] == "plain" and a["offered"] == ["Bash", "Read"] and len(a["calls"]) == 2 and a["tools"] == {"Bash": 2}, a
    assert (use["tokens_in"], use["tokens_out"], use["tokens_cache_read"], use["tokens_cache_write"], use["cost_usd"], use["models"], use["metered"]) == \
        (6, 12, 200, 20, 1.0, "claude-x", "1/1"), use
    assert "SECRET" not in kept, kept


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"tap: {len(tests)} tests pass")
