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
os.environ["BENCH_PROC"] = os.path.join(HERE, "no-processes")  # no sweep of these tests may end a real agent
sys.path.insert(0, HERE)
import check  # noqa: E402
import spec  # noqa: E402

BIN = os.environ.get("OMAR_MASS_BIN", os.path.join(os.path.dirname(HERE), "runner", "target", "release", "omar-mass"))
ADAPTER = os.path.join(HERE, "bare_agents.py")
# Deliveries each protocol takes when it is followed exactly.
EXACT = {"philosophers": 120, "banking": 95, "boundedbuffer": 160, "philosophers-90": 336,
         "philosophers-matched": 70, "boundedbuffer-matched": 130, "banking-matched": 61}
FAKE = r'''#!/usr/bin/env python3
"""A stand-in for `codex app-server` and for `claude -p --input-format stream-json`: a process that stays open and
gives one answer a message, with the usage each CLI reports."""
import json, os, subprocess, sys, uuid
state, args = os.environ["FAKE_STATE"], sys.argv[1:]
claude = args[0] != "app-server"
node = int(os.path.basename(os.getcwd()).split("-")[1])
log = os.path.join(state, "prompts.jsonl")
say = lambda event: print(json.dumps(event), flush=True)
here = 0      # messages this process has answered
session, resumed = "", False
if claude:
    for flag in ("-p", "--verbose", "--model"):
        assert flag in args, args
    assert args[args.index("--input-format") + 1] == args[args.index("--output-format") + 1] == "stream-json", args
    resumed = "--resume" in args
    session = args[args.index("--resume" if resumed else "--session-id") + 1]
    if resumed:   # Claude Code goes on from the session's own totals
        here = int(open(os.path.join(state, "answered-" + session)).read())


def answer(text):
    with open(log, "a") as f:
        f.write(json.dumps({"node": node, "session": session, "resumed": resumed, "pid": os.getpid(), "args": args, "text": text}) + "\n")
    calls = [json.loads(line) for line in open(log)]
    mine = sum(1 for c in calls if c["session"] == session)
    for name in ("fail-once", f"fail-at-{len(calls)}"):
        if os.path.exists(os.path.join(state, name)):
            os.remove(os.path.join(state, name))
            sys.exit(1)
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
    if not claude and os.environ.get("FAKE_SKILLS"):
        # Codex's own file of the session: the list of skills at its start, and the list again at the calls named.
        # A user message that names the tag is not a list.
        folder = os.path.join(os.environ["CODEX_HOME"], "sessions", "2026", "12", "17")
        os.makedirs(folder, exist_ok=True)
        item = lambda role, text: json.dumps({"type": "response_item", "payload": {
            "type": "message", "role": role, "content": [{"type": "input_text", "text": text}]}}) + "\n"
        with open(os.path.join(folder, f"rollout-2026-12-17T00-00-00-{session}.jsonl"), "a") as f:
            if mine == 1 or str(mine) in os.environ["FAKE_SKILLS"].split(","):
                f.write(item("developer", "<skills_instructions>\n## Skills\n</skills_instructions>"))
            f.write(item("user", "what is <skills_instructions>?"))
    return reply


for line in sys.stdin:
    message = json.loads(line)
    if claude:
        reply = answer(message["message"]["content"])
        here += 1
        open(os.path.join(state, "answered-" + session), "w").write(str(here))
        for text in ("thinking aloud", reply):   # two blocks of one model call
            say({"type": "assistant", "message": {"id": f"msg-{here}", "content": [{"type": "text", "text": text}]}})
        say({"type": "result", "subtype": "success" if reply is not None else "error_during_execution",
             "is_error": reply is None, "result": reply, "session_id": session, "total_cost_usd": 0.002 * here,
             "modelUsage": {"m": {"inputTokens": 3 * here, "cacheCreationInputTokens": 100 * here,
                                  "cacheReadInputTokens": 20000 * here, "outputTokens": 10 * here, "costUSD": 0.002 * here}}})
        continue
    method, params = message.get("method"), message.get("params") or {}
    if method == "thread/start":
        session = str(uuid.uuid4())
    elif method == "thread/resume":
        session, resumed = params["threadId"], True
    if method in ("thread/start", "thread/resume"):
        say({"id": message["id"], "result": {"thread": {"id": session}, "model": os.environ.get("FAKE_MODEL", "m")}})
    elif method == "turn/start":
        say({"id": message["id"], "result": {"turn": {"id": "turn"}}})
        assert params["threadId"] == session
        reply = answer(params["input"][0]["text"])
        tell = lambda kind, thread=session, **more: say({"method": kind, "params": dict(more, threadId=thread)})
        here += 1
        usage = lambda n: {"total": {"totalTokens": 1010 * here}, "last": {"inputTokens": 1000 * n, "cachedInputTokens": 800 * n, "outputTokens": 10 * n, "reasoningOutputTokens": 0}}
        # Another thread's words, tokens and end are not this session's; a request for a person is refused.
        tell("item/completed", "another", item={"type": "agentMessage", "text": "not this one"})
        tell("thread/tokenUsage/updated", "another", tokenUsage=usage(7))
        tell("turn/completed", "another", turn={"status": "completed"})
        say({"id": "asks", "method": "item/commandExecution/requestApproval", "params": {"threadId": session}})
        assert json.loads(sys.stdin.readline())["error"]["code"] == -32601
        tell("item/completed", item={"type": "agentMessage", "text": "thinking aloud"})
        if reply is not None:
            tell("item/completed", item={"type": "agentMessage", "text": reply})
        tell("thread/tokenUsage/updated", tokenUsage=usage(1))
        tell("thread/tokenUsage/updated", tokenUsage=usage(1))   # the same said again
        tell("turn/completed", turn={"status": "completed" if reply is not None else "failed", "error": None})
    elif "id" in message:
        say({"id": message["id"], "result": {}})
'''


def stage(folder, fail_once=False, backend="codex", fail_at=0):
    """The stand-in CLI and its state in `folder`; returns the adapter's command and environment."""
    fake, state = os.path.join(folder, "codex"), os.path.join(folder, "state")
    with open(fake, "w") as f:
        f.write(FAKE)
    os.chmod(fake, 0o755)
    os.makedirs(state)
    if fail_once:
        open(os.path.join(state, "fail-once"), "w").close()
    if fail_at:
        open(os.path.join(state, f"fail-at-{fail_at}"), "w").close()
    env = dict(os.environ, BARE_CODEX=fake, BARE_CLAUDE=fake, FAKE_STATE=state, FAKE_HERE=HERE, BARE_RETRY_WAIT="0",
               CODEX_HOME=os.path.join(folder, "no-codex-home"))
    cmd = [sys.executable, ADAPTER, "--backend", backend, "--model", "m", "--dir", os.path.join(folder, "agents"),
           "--calls", os.path.join(folder, "calls.jsonl")]
    return cmd, env


def read(folder):
    """The adapter's record of each delivery, and the prompts the CLI was given."""
    lines = lambda path: [json.loads(line) for line in open(path)] if os.path.exists(path) else []  # noqa: E731
    return lines(os.path.join(folder, "calls.jsonl")), lines(os.path.join(folder, "state", "prompts.jsonl"))


def drive(requests, deadline=None, fail_once=False, backend="codex", remind=False, skills="", fail_at=0):
    with tempfile.TemporaryDirectory() as folder:
        cmd, env = stage(folder, fail_once, backend, fail_at)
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
    assert prompts[0]["text"] == THREE[0]["payload"]
    assert prompts[1]["text"] == "New message from node 2:\n\nhello"
    assert prompts[1]["session"] == prompts[0]["session"] != prompts[2]["session"]
    assert prompts[2]["text"] == THREE[2]["payload"]
    assert [r["first"] for r in records] == [True, False, True] and all(r["answered"] for r in records)


def test_a_delivery_is_charged_the_difference_in_its_sessions_running_totals():
    _, records, _ = drive(THREE)
    assert [(r["input_tokens"], r["cached_input_tokens"], r["output_tokens"]) for r in records] == [(1000, 800, 10)] * 3


def test_claude_code_sessions_get_the_same_messages_and_a_delivery_is_charged_the_difference():
    replies, records, prompts = drive(THREE, backend="claude")
    assert replies == ["answer 1 from node 1", "answer 2 from node 1", "answer 1 from node 2"], replies
    assert [p["text"] for p in prompts] == [THREE[0]["payload"], "New message from node 2:\n\nhello", THREE[2]["payload"]]
    assert prompts[1]["session"] == prompts[0]["session"] != prompts[2]["session"]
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


def test_a_session_is_one_process_that_stays_open_and_its_calls_and_tools_are_counted():
    for backend in ("codex", "claude"):
        _, records, prompts = drive(THREE, backend=backend)
        assert prompts[0]["pid"] == prompts[1]["pid"] != prompts[2]["pid"] and not any(p["resumed"] for p in prompts), backend
        assert [(r["calls"], r["tools"], r["model"]) for r in records] == [(1, {}, "m")] * 3, (backend, records)


def test_a_process_that_ends_mid_run_is_started_again_on_the_same_session():
    for backend in ("codex", "claude"):
        replies, records, prompts = drive(THREE, backend=backend, fail_at=2)
        assert replies[1] == "answer 3 from node 1" and records[1]["retried"], (backend, replies)   # the message sent again
        assert prompts[1]["text"] == prompts[2]["text"] and prompts[2]["resumed"], backend
        assert prompts[0]["session"] == prompts[2]["session"] and prompts[0]["pid"] != prompts[2]["pid"], backend
        assert records[1]["output_tokens"] == 10 and records[1]["calls"] == 1, (backend, records[1])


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
                       OMAR_BENCH_SCHEDULER="1", OMAR_MASS_BIN=BIN, PATH=folder + os.pathsep + os.environ["PATH"])
            env.pop("BARE_CODEX")   # the CLI is found on the path, behind the meter, as in a counted run
            out = subprocess.run([sys.executable, os.path.join(HERE, "sweep.py"), "--bench", "banking-matched", "--arm",
                                  "bare", "--tier", "sol", "--trials", "1"], env=env, capture_output=True, text=True)
            assert out.returncode == 0, out.stderr[-400:]
            row = list(csv.DictReader(open(os.path.join(folder, "results", "savina-banking-matched-gpt-6-1-sol-bare.csv"))))[0]
            if skills == "0":
                assert (row["cause"], row["skills_again"], row["models"]) == ("success", "0", "gpt-6.1-sol"), row
                # Six agents, off the same meter as OMAR's: a call and 1,010 tokens a delivery, and what the thread
                # each says it started used beside it (seven times that).
                assert (row["metered"], row["model_calls"], row["turns"], row["deliveries"]) == ("6/6", "122", "61", "61"), row
                assert (row["tokens_in"], row["tokens_cache_read"], row["tokens_out"]) == ("97600", "390400", "4880"), row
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
