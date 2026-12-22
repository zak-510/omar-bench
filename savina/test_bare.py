"""The bare arm with no model: bare_agents.py over a stand-in for the Codex and Claude Code CLIs.

The stand-in answers a call by playing the scripted agents (mock_agents.py) over
every message so far, so a whole run goes through the real delivery loop
(`omar-mass simulate`), the real adapter and the real scorer.

Run: python3 savina/test_bare.py   (the whole-run test needs the runner built)"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check  # noqa: E402
import spec  # noqa: E402

BIN = os.environ.get("OMAR_MASS_BIN", os.path.join(os.path.dirname(HERE), "runner", "target", "release", "omar-mass"))
ADAPTER = os.path.join(HERE, "bare_agents.py")
# Deliveries each protocol takes when it is followed exactly.
EXACT = {"philosophers": 120, "banking": 95, "boundedbuffer": 160, "philosophers-90": 336,
         "philosophers-matched": 70, "boundedbuffer-matched": 130, "banking-matched": 61}
FAKE = r'''#!/usr/bin/env python3
"""A stand-in for `codex exec [resume ID] --json ... -` and for `claude -p --output-format json [--resume ID]`:
one answer a call, with the session's running totals as each CLI gives them."""
import json, os, subprocess, sys, uuid
state, args = os.environ["FAKE_STATE"], sys.argv[1:]
claude = args[0] == "-p"
if claude:
    assert args[1:3] == ["--output-format", "json"] and "--model" in args, args
    resumed = "--resume" in args
    session = args[args.index("--resume") + 1] if resumed else str(uuid.uuid4())
else:
    assert args[0] == "exec" and args[-1] == "-" and "--json" in args, args
    resumed = args[1] == "resume"
    session = args[2] if resumed else str(uuid.uuid4())
node = int(os.path.basename(os.getcwd()).split("-")[1])
log = os.path.join(state, "prompts.jsonl")
with open(log, "a") as f:
    f.write(json.dumps({"node": node, "session": session, "resumed": resumed, "args": args, "text": sys.stdin.read()}) + "\n")
if os.path.exists(os.path.join(state, "fail-once")):
    os.remove(os.path.join(state, "fail-once"))
    sys.exit(1)
calls = [json.loads(line) for line in open(log)]
mine = sum(1 for c in calls if c["session"] == session)
reply = f"answer {mine} from node {node}"
if os.environ.get("FAKE_BENCH"):
    # Play the scripted agents over every message so far: the last answer is this call's.
    lines, seen = [], {}
    for n, c in enumerate(calls, 1):
        tail = c["text"][c["text"].rindex("New message from "):].split("\n\nHow to act.")[0]
        who, body = tail[len("New message from "):].split(":\n\n", 1)
        seen[c["node"]] = seen.get(c["node"], 0) + 1
        lines.append(json.dumps({"n": n, "from": 0 if who == "the experimenter" else int(who.split()[1]),
                                 "to": c["node"], "round": seen[c["node"]], "body": body}))
    played = subprocess.run([sys.executable, os.path.join(os.environ["FAKE_HERE"], "mock_agents.py"),
                             os.environ["FAKE_BENCH"], *os.environ.get("FAKE_FAULT", "").split()], input="\n".join(lines) + "\n", capture_output=True, text=True)
    reply = json.loads(played.stdout.strip().splitlines()[-1])["reply"]
if claude:
    print(json.dumps({"type": "result", "subtype": "success" if reply is not None else "error_during_execution",
                      "is_error": reply is None, "result": reply, "session_id": session, "total_cost_usd": 0.002 * mine,
                      "usage": {"input_tokens": 3, "cache_creation_input_tokens": 100,
                                "cache_read_input_tokens": 20000, "output_tokens": 10},
                      "modelUsage": {"m": {"inputTokens": 3 * mine, "cacheCreationInputTokens": 100 * mine,
                                           "cacheReadInputTokens": 20000 * mine, "outputTokens": 10 * mine,
                                           "costUSD": 0.002 * mine}}}))
    sys.exit(0)
if os.environ.get("FAKE_SKILLS"):
    # Codex's own file of the session: its model, the list of skills at its start, and the list again at the
    # calls named. A user message that names the tag is not a list.
    folder = os.path.join(os.environ["CODEX_HOME"], "sessions", "2026", "12", "17")
    os.makedirs(folder, exist_ok=True)
    item = lambda role, text: json.dumps({"type": "response_item", "payload": {
        "type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}) + "\n"
    with open(os.path.join(folder, f"rollout-2026-12-17T00-00-00-{session}.jsonl"), "a") as f:
        if mine == 1:
            f.write(json.dumps({"type": "turn_context", "payload": {"model": os.environ.get("FAKE_MODEL", "m")}}) + "\n")
        if mine == 1 or str(mine) in os.environ["FAKE_SKILLS"].split(","):
            f.write(item("developer", "<skills_instructions>\n## Skills\n</skills_instructions>"))
        f.write(item("user", "what is <skills_instructions>?"))
print(json.dumps({"type": "thread.started", "thread_id": session}))
if reply is not None:
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": reply}}))
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1000 * mine, "cached_input_tokens": 800 * mine,
                                                      "output_tokens": 10 * mine, "reasoning_output_tokens": 0}}))
'''


def stage(folder, fail_once=False, backend="codex"):
    """The stand-in CLI and its state in `folder`; returns the adapter's command and environment."""
    fake, state = os.path.join(folder, "codex"), os.path.join(folder, "state")
    with open(fake, "w") as f:
        f.write(FAKE)
    os.chmod(fake, 0o755)
    os.makedirs(state)
    if fail_once:
        open(os.path.join(state, "fail-once"), "w").close()
    env = dict(os.environ, BARE_CODEX=fake, BARE_CLAUDE=fake, FAKE_STATE=state, FAKE_HERE=HERE, BARE_RETRY_WAIT="0",
               CODEX_HOME=os.path.join(folder, "no-codex-home"))
    cmd = [sys.executable, ADAPTER, "--backend", backend, "--model", "m", "--dir", os.path.join(folder, "agents"),
           "--calls", os.path.join(folder, "calls.jsonl")]
    return cmd, env


def read(folder):
    """The adapter's record of each delivery, and the prompts the CLI was given."""
    lines = lambda path: [json.loads(line) for line in open(path)] if os.path.exists(path) else []  # noqa: E731
    return lines(os.path.join(folder, "calls.jsonl")), lines(os.path.join(folder, "state", "prompts.jsonl"))


def drive(requests, deadline=None, fail_once=False, backend="codex", remind=False, skills=""):
    with tempfile.TemporaryDirectory() as folder:
        cmd, env = stage(folder, fail_once, backend)
        p = subprocess.run(cmd + (["--deadline", str(deadline)] if deadline else []) + ["--remind"] * remind,
                           env=dict(env, FAKE_SKILLS=skills), capture_output=True,
                           text=True, input="".join(json.dumps(r) + "\n" for r in requests))
        records, prompts = read(folder)
        return [json.loads(line)["reply"] for line in p.stdout.splitlines()], records, prompts


def request(n, sender, to, body):
    who = "the experimenter" if sender == 0 else f"node {sender}"
    return {"n": n, "from": sender, "to": to, "round": n, "body": body,
            "payload": f"You are node {to}. Do the job.\n\nNew message from {who}:\n\n{body}\n\nHow to act. The rules."}


THREE = [request(1, 0, 1, "start"), request(2, 2, 1, "hello"), request(3, 1, 2, "over to you")]


def test_the_first_message_is_the_whole_prompt_and_later_ones_the_message_alone():
    replies, records, prompts = drive(THREE)
    assert replies == ["answer 1 from node 1", "answer 2 from node 1", "answer 1 from node 2"], replies
    assert prompts[0]["text"] == THREE[0]["payload"] and not prompts[0]["resumed"]
    assert prompts[1]["text"] == "New message from node 2:\n\nhello" and prompts[1]["resumed"]
    assert prompts[1]["session"] == prompts[0]["session"] != prompts[2]["session"]
    assert prompts[2]["text"] == THREE[2]["payload"] and not prompts[2]["resumed"]
    assert [r["first"] for r in records] == [True, False, True] and all(r["answered"] for r in records)


def test_a_delivery_is_charged_the_difference_in_its_sessions_running_totals():
    _, records, _ = drive(THREE)
    assert [(r["input_tokens"], r["cached_input_tokens"], r["output_tokens"]) for r in records] == [(1000, 800, 10)] * 3


def test_claude_code_sessions_get_the_same_messages_and_a_delivery_is_charged_the_difference():
    replies, records, prompts = drive(THREE, backend="claude")
    assert replies == ["answer 1 from node 1", "answer 2 from node 1", "answer 1 from node 2"], replies
    assert [p["text"] for p in prompts] == [THREE[0]["payload"], "New message from node 2:\n\nhello", THREE[2]["payload"]]
    assert prompts[1]["resumed"] and prompts[1]["session"] == prompts[0]["session"] != prompts[2]["session"]
    assert [(r["input_tokens"], r["cache_creation_input_tokens"], r["cache_read_input_tokens"], r["output_tokens"],
             r["cost_usd"], r["model"]) for r in records] == [(3, 100, 20000, 10, 0.002, "m")] * 3


def test_claude_code_sessions_cannot_wait_or_wake_themselves():
    _, _, prompts = drive(THREE, backend="claude")
    for p in prompts:  # a session's first call and every resumed one
        off = p["args"][p["args"].index("--disallowedTools") + 1].split(",")
        assert {"ScheduleWakeup", "CronCreate", "Monitor"} <= set(off), p["args"]
    assert not any("--disallowedTools" in p["args"] for p in drive(THREE)[2])  # not an option of Codex


def test_claude_code_sessions_start_with_the_switches_omar_gives_its_own_agents():
    _, _, prompts = drive(THREE, backend="claude")
    omar = "ScheduleWakeup,TaskReminder,task_reminder,scheduled_tasks,Task,task,Agent,agent,subagent,dispatch_agent,Workflow"
    for p in prompts:
        off = p["args"][p["args"].index("--disallowedTools") + 1].split(",")
        # OMAR's own list first and word for word (its workers' launch line at the pinned commit), nothing twice.
        assert off[:11] == omar.split(",") and len(off) == len(set(off)), off
        assert "--dangerously-skip-permissions" in p["args"], p["args"]
    assert not any("--dangerously-skip-permissions" in p["args"] for p in drive(THREE)[2])  # Codex is not touched


def test_with_reminders_each_later_message_is_followed_by_the_nodes_protocol():
    ruled = [dict(r, payload=r["payload"].replace("Do the job.", "Do the job.\n\nProtocol. If denied, ask again."))
             for r in THREE]
    for backend in ("codex", "claude"):
        _, _, prompts = drive(ruled, backend=backend, remind=True)
        assert prompts[0]["text"] == ruled[0]["payload"] and prompts[2]["text"] == ruled[2]["payload"], backend
        assert prompts[1]["text"] == ("New message from node 2:\n\nhello\n\nA reminder of your protocol:\n\n"
                                      "Protocol. If denied, ask again."), prompts[1]["text"]
    assert drive(ruled)[2][1]["text"] == "New message from node 2:\n\nhello"  # and not in the bare arm


def test_a_codex_delivery_says_how_many_lists_of_skills_its_session_has_been_sent():
    four = THREE[:2] + [request(3, 2, 1, "again"), request(4, 1, 2, "over to you")]
    _, records, _ = drive(four, skills="2")   # every session is sent the list again at its second call
    assert [r.get("skills") for r in records] == [1, 2, 2, 1], records
    assert [r.get("skills") for r in drive(four, skills="0")[1]] == [1, 1, 1, 1]   # only at each session's start
    assert all("skills" not in r for r in drive(four)[1])   # a session with no file: nothing is said
    assert all("skills" not in r for r in drive(four, backend="claude", skills="2")[1])   # not Claude Code's


def test_nothing_is_sent_past_the_time_limit():
    replies, records, prompts = drive(THREE[:1], deadline=time.time() - 1)
    assert replies == [None] and records[0]["skipped"] and not prompts


def test_a_call_that_fails_before_the_model_answers_is_made_once_more():
    replies, records, prompts = drive(THREE[:1], fail_once=True)
    assert replies == ["answer 1 from node 1"] and records[0]["retried"] and len(prompts) == 2


def test_whole_runs_through_the_runner_are_scored_as_the_agent_arm_is():
    for backend, (bench, deliveries) in ((b, e) for b in ("codex", "claude") for e in EXACT.items()):
        with tempfile.TemporaryDirectory() as folder:
            cmd, env = stage(folder, backend=backend)
            out = subprocess.run([BIN, "simulate", "--spec", os.path.join(HERE, "specs", f"{bench}.json"),
                                  "--max-messages", str(spec.FUSE[bench]), "--agents", " ".join(cmd)],
                                 env=dict(env, FAKE_BENCH=bench), capture_output=True, text=True).stdout
            result = json.loads(out[out.index("{"):])
            score = check.agent(bench, result, 0, "")
            records, prompts = read(folder)
            assert score["cause"] == "success" and result["hops"] == deliveries, (backend, bench, score)
            assert len(records) == deliveries and sum(r["first"] for r in records) == spec.N + 1, (backend, bench)
            # One whole prompt for each agent, and the message alone every time after.
            assert sum("How to act." in p["text"] for p in prompts) == spec.N + 1, (backend, bench)


def test_through_the_runner_a_session_that_gives_no_answer_is_a_runtime_failure():
    for backend in ("codex", "claude"):
        with tempfile.TemporaryDirectory() as folder:
            cmd, env = stage(folder, backend=backend)
            out = subprocess.run([BIN, "simulate", "--spec", os.path.join(HERE, "specs", "boundedbuffer.json"),
                                  "--max-messages", str(spec.FUSE["boundedbuffer"]), "--agents", " ".join(cmd)],
                                 env=dict(env, FAKE_BENCH="boundedbuffer", FAKE_FAULT="silent"), capture_output=True,
                                 text=True).stdout
            score = check.agent("boundedbuffer", json.loads(out[out.index("{"):]), 0, "")
            assert not score["success"] and score["cause"] == "runtime", (backend, score)


def test_through_the_runner_a_codex_trial_whose_session_was_sent_the_list_again_is_voided():
    import csv
    for skills in ("0", "3"):   # the list at each session's start only; then again at every session's third call
        with tempfile.TemporaryDirectory() as folder:
            _, env = stage(folder)
            env = dict(env, FAKE_BENCH="banking-matched", FAKE_MODEL="gpt-6.1-sol", FAKE_SKILLS=skills, HOME=folder,
                       RESULTS_DIR=os.path.join(folder, "results"), VOID_FILE=os.path.join(folder, "void"),
                       OMAR_BENCH_SCHEDULER="1", OMAR_MASS_BIN=BIN)
            out = subprocess.run([sys.executable, os.path.join(HERE, "sweep.py"), "--bench", "banking-matched", "--arm",
                                  "bare", "--tier", "sol", "--trials", "1"], env=env, capture_output=True, text=True)
            assert out.returncode == 0, out.stderr[-400:]
            row = list(csv.DictReader(open(os.path.join(folder, "results", "savina-banking-matched-gpt-6-1-sol-bare.csv"))))[0]
            if skills == "0":
                assert (row["cause"], row["skills_again"], row["models"]) == ("success", "0", "gpt-6.1-sol"), row
                assert not os.path.exists(os.path.join(folder, "void"))
                continue
            # The teller's session, and each account that was called three times, read the list again: the run was
            # played right all the same, and is not the arm's to answer for.
            assert row["cause"] == "harness" and int(row["skills_again"]) >= 1 and row["completed"] == "True", row
            assert "list of skills again" in row["reason"], row["reason"]
            void = [json.loads(line) for line in open(os.path.join(folder, "void"))]
            assert len(void) == 1 and void[0]["trial"] == 1 and void[0]["reason"].startswith("harness: Codex sent"), void


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    skipped = [t for t in tests if "runner" in t.__name__ and not os.path.exists(BIN)]
    for t in tests:
        if t not in skipped:
            t()
    print(f"bare: {len(tests) - len(skipped)} tests pass"
          + (f" ({len(skipped)} skipped: build the runner first, looked for {BIN})" if skipped else ""))
