"""python3 -m pytest workflowarena/test_workflowarena.py      no model, no docker"""
import http.server
import json
import socket
import sqlite3
import threading

import batch
import gate
import omar_chat
import record
import report
import run


class Omar:
    """Plays OMAR's local server from a script: what the chat looks like at each look, and which deploys it refuses the first time."""

    def __init__(self, looks, refuse):
        self.looks, self.refuse, self.at, self.approved, self.sent = looks, refuse, -1, [], []

    def call(self, base, path, body=None):
        if path == "/v1/chats":  # each look at the list of chats is the next step of the script; the first one opens it
            self.at += 1
        busy, designs, runs = self.looks[min(max(self.at - 1, 0), len(self.looks) - 1)]
        if path == "/v1/chats":
            return 200, {"active_id": "c1", "conversations": [{"id": "other", "busy": True}, {"id": "c1", "busy": busy}]}
        assert base == "http://x/chats/c1"
        if path == "/v1/chat" and body is None:
            used_up = {"consumed_proposals": self.approved} if self.approved else {}  # OMAR leaves the empty list out
            return 200, {"messages": [{"sequence": s, "design": {"program": "p"}} for s in designs], **used_up}
        if path == "/v1/runs":
            return 200, {"runs": [{"team": "T", "status": s, "started_at": 5} for s in runs]}
        if path == "/v1/chat/approve":
            status, answer, used_up = self.refuse.pop(body["sequence"], (201, {}, True))
            self.approved += [body["sequence"]] * used_up
            return status, answer
        if path == "/v1/chat":
            self.sent.append(body["text"])
        return 202, {}


def drive(monkeypatch, looks, seconds=3600, refuse=()):
    omar, now, out = Omar(looks, dict(refuse)), [0.0], {}
    monkeypatch.setattr(omar_chat, "call", omar.call)
    omar_chat.drive(out, "http://x", "the task", seconds, sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0])
    return out, omar


def test_a_proposal_is_deployed_once_and_only_when_the_assistant_has_stopped(monkeypatch):
    out, omar = drive(monkeypatch, [(True, [], []), (True, [2], []), (False, [2], []), (False, [2], ["running"]), (True, [2], ["completed"]), (False, [2], ["completed"])])
    assert omar.approved == [2] and omar.sent == ["the task"]
    assert out["ended"] == "completed" and out["approved"] == 1 and out["idle"] == omar_chat.QUIET


def test_nothing_is_deployed_after_a_finished_run(monkeypatch):
    out, omar = drive(monkeypatch, [(False, [2], []), (False, [2], ["running"]), (True, [2], ["completed"]), (False, [2, 7], ["completed"])])
    assert omar.approved == [2] and out["ended"] == "completed" and out["not_deployed"] == 1


def test_a_repaired_workflow_is_deployed_after_a_failed_run(monkeypatch):
    out, omar = drive(monkeypatch, [(False, [2], []), (False, [2], ["failed"]), (True, [2, 5], ["failed"]), (False, [2, 5], ["failed"]), (False, [2, 5], ["failed", "running"]), (False, [2, 5], ["failed", "completed"])])
    assert omar.approved == [2, 5] and out["ended"] == "completed"


def test_the_error_of_a_refused_deploy_goes_back_once_and_word_for_word(monkeypatch):
    out, omar = drive(monkeypatch, [(False, [2], []), (True, [2], []), (False, [2, 6], []), (False, [2, 6], ["running"]), (False, [2, 6], ["completed"])],
                      refuse={2: (400, {"error": "unknown input port 'brief'"}, True)})
    assert omar.sent == ["the task", "Deploying it failed: unknown input port 'brief'"] and out["sent_back"] == ["unknown input port 'brief'"]
    assert omar.approved == [2, 6] and out["approved"] == 1 and out["ended"] == "completed"


def test_nothing_is_sent_back_when_omar_tells_its_assistant_or_the_deploy_came_too_early(monkeypatch):
    _, omar = drive(monkeypatch, [(False, [2], []), (True, [2], ["failed"]), (False, [2, 6], ["failed"]), (False, [2, 6], ["failed", "completed"])], refuse={2: (500, {"error": "died", "run_id": "r"}, True)})
    assert omar.sent == ["the task"] and omar.approved == [2, 6]
    out, omar = drive(monkeypatch, [(False, [2], []), (False, [2], []), (False, [2], ["completed"])], refuse={2: (409, {"error": "The assistant is still replying"}, False)})
    assert omar.sent == ["the task"] and omar.approved == [2] and out["ended"] == "completed"


def test_an_assistant_that_never_proposes_is_not_reminded(monkeypatch):
    out, omar = drive(monkeypatch, [(False, [], [])])
    assert omar.sent == ["the task"] and out["ended"] == "no finished run" and omar.approved == []


def test_the_time_limit_ends_it(monkeypatch):
    out, _ = drive(monkeypatch, [(False, [2], []), (False, [2], ["running"])], seconds=600)
    assert out["ended"] == "time limit"


def test_the_gate_lets_only_the_model_through():
    server = gate.Server(("127.0.0.1", 0), gate.Gate)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for ask in ("CONNECT raw.githubusercontent.com:443", "CONNECT api.anthropic.com.evil.org:443", "CONNECT api.anthropic.com:80", "GET http://github.com/"):
        with socket.create_connection(server.server_address, timeout=5) as s:
            s.sendall(f"{ask} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            assert b" 403 " in s.recv(200), ask
    server.shutdown()


def test_the_gate_passes_an_allowed_host_through(monkeypatch):
    web = http.server.HTTPServer(("127.0.0.1", 0), type("H", (http.server.BaseHTTPRequestHandler,), {
        "do_GET": lambda self: (self.send_response(200), self.send_header("Content-Length", "2"), self.end_headers(), self.wfile.write(b"ok")), "log_message": lambda *a: None}))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    real = socket.create_connection
    monkeypatch.setattr(gate.socket, "create_connection", lambda to, **kw: real(web.server_address if to[0] == "api.anthropic.com" else to, **kw))
    server = gate.Server(("127.0.0.1", 0), gate.Gate)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with real(server.server_address, timeout=5) as s:
        s.sendall(b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n\r\n")
        assert b" 200 " in s.recv(200)
        s.sendall(b"GET / HTTP/1.0\r\n\r\n")
        got = b""
        while data := s.recv(500):
            got += data
    assert got.endswith(b"ok")
    server.shutdown(), web.shutdown()


def line(id_, model="claude-haiku-5-5", out=10, effort="medium", cwd="/workspace", command=None, **more):
    tool = [{"type": "tool_use", "id": f"t-{id_}", "name": "Bash", "input": {"command": command}}] if command else []
    return json.dumps({"type": "assistant", "effort": effort, "version": run.VERSION, "cwd": cwd, "message": {"id": id_, "model": model, "content": tool, "usage": {
        "input_tokens": 1, "cache_creation_input_tokens": 100, "cache_creation": {"ephemeral_1h_input_tokens": 40}, "cache_read_input_tokens": 1000, "output_tokens": out}}, **more})


def home(tmp_path, files, log=()):
    for name, lines in files.items():
        path = tmp_path / ".claude/projects" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines))
    db = tmp_path / "state.db"
    with sqlite3.connect(db) as c:
        c.execute("create table action_log (seq integer primary key, step integer, actor text, action text, target text, args text)")
        c.executemany("insert into action_log (step, actor, action, target, args) values (?, 'u', ?, ?, '')", log)
    return record.read(str(tmp_path), str(db))


def test_waiting_for_a_wake_up_the_agent_set_itself_is_not_its_time(tmp_path):
    def at(when, **more):
        return json.dumps({"type": "user", "timestamp": f"2026-12-31T02:{when}Z", "message": {"content": "x"}, **more})
    got = home(tmp_path, {"-workspace/s.jsonl": [at("45:00.000"), at("45:34.000"), json.dumps({"type": "queue-operation", "timestamp": "2026-12-31T02:59:00.000Z"}),
                                                 at("59:00.500", turnOrigin="scheduled"), at("59:04.000")],
                          "-workspace/s/subagents/workflows/wf_1/agent-1.jsonl": [at("45:40.500")]})
    assert got["waited"] == 800


def test_each_call_is_counted_once_with_its_final_numbers_for_every_agent(tmp_path):
    got = home(tmp_path, {"-workspace/s.jsonl": [line("a", out=1), line("a", out=10), "not json", json.dumps({"type": "user", "message": {}}), line("x", model="<synthetic>", isApiErrorMessage=True)],
                          "-workspace/s/subagents/workflows/wf_1/agent-1.jsonl": [line("b", model="claude-opus-5-6")]})
    assert (got["used"]["calls"], got["used"]["tokens"], got["used"]["output"]) == (2, 2 * 1111, 20)
    assert [a["agent"] for a in got["agents"]] == ["first", "helper"] and len(got["refused"]) == 1
    haiku, opus = (1 * i + 60 * five + 40 * hour + 1000 * read + 10 * o for i, five, hour, read, o in (record.PRICE["claude-haiku-5-5"], record.PRICE["claude-opus-5-6"]))
    assert abs(got["used"]["dollars"] - round((haiku + opus) / 1e6, 4)) < 1e-9


def test_it_tells_helpers_from_the_first_agent_and_sees_what_was_done_twice(tmp_path):
    got = home(tmp_path, {"-workspace/s.jsonl": [line("a", command="erp show invoices; erp grant-approval --help")],
                          "-home-agent--omar-x/w.jsonl": [line("b", cwd="/home/agent/.omar/w", command="erp --actor u_1 grant-approval INV-1\nerp post-payment INV-1")]},
               log=[(1, "pay", "INV-1"), (2, "pay", "INV-1"), (2, "pay", "INV-2"), (2, "tick", "meta"), (3, "tick", "meta")])
    assert [a["agent"] for a in got["agents"]] == ["helper", "first"] and got["repeated"] == 1


def row(**more):
    good = {"model": "m", "setup": "omar", "settings": {f"m medium {run.VERSION}": 3}, "workflows": [{"status": "completed"}], "agents": [{"agent": "first"}, {"agent": "helper"}],
            "exit": 0, "reported": 10, "used": {"tokens": 10}, "sent_back": []}
    return run.deviations({**good, **more})


def test_every_way_a_run_can_differ_from_the_plan_is_named():
    assert row() == [] and row(setup="agent", workflows=[], agents=[{"agent": "first"}]) == []
    assert row(setup="agent", workflows=[], agents=[{"agent": "first"}, {"agent": "first"}]) == ["the agent started other agents"]
    assert "low" in row(settings={f"m low {run.VERSION}": 1})[0]
    assert row(workflows=[]) == ["no workflow was started"] and row(workflows=[{"status": "failed"}]) == ["no workflow finished", "a workflow failed: no reason given"]
    assert row(workflows=[{"status": "failed", "error": "no codex"}, {"status": "completed"}]) == ["a workflow failed: no codex"]
    assert "unknown input" in row(sent_back=["unknown input port 'x'"])[0]
    assert "we count 10 tokens" in row(reported=9)[0] and row(exit="time limit", reported=9) == ["ran into the time limit"] and row(exit=1, reported=None) == ["ended with 1"]


def test_the_setups_are_told_the_same_up_to_the_workflow():
    agent, workflow, omar, before = (run.SETUPS[s][0] for s in ("agent", "workflow", "omar", "omar-before"))
    assert workflow.startswith(agent) and omar.startswith(workflow) and "workflow" not in agent
    assert omar == before and run.SETUPS["omar-before"] == run.SETUPS["omar"]


def test_the_order_holds_every_run_once_and_shares_do_not_overlap():
    order = batch.order(["A", "B"], 3, ("agent", "omar"))
    assert len(order) == len(set(order)) == 2 * 3 * 2 and order == batch.order(["A", "B"], 3, ("agent", "omar"))
    assert set(sum(batch.SETUPS.values(), ())) == set(run.SETUPS)
    shares = [batch.share(order, i, 4) for i in range(4)]
    assert sorted(sum(shares, [])) == sorted(order)


def test_a_run_is_repeated_only_for_a_fault_that_is_not_the_setups():
    assert batch.fault({"harness_error": "docker"}) and batch.fault({"refused": ["API Error: 529"]})
    assert not batch.fault({"exit": 1, "refused": []}) and not batch.fault({"exit": 124, "refused": []})


def test_the_report_counts_by_task(tmp_path):
    for task, setup, solved, dollars in (("WFA-OPS-001", "agent", True, 1), ("WFA-OPS-001", "omar", True, 2), ("WFA-OPS-002", "agent", False, 1), ("WFA-OPS-002", "omar", True, 4)):
        d = tmp_path / f"{task}-{setup}-1"
        d.mkdir()
        (d / "run.json").write_text(json.dumps({"task": task, "setup": setup, "trial": 1, "seconds": 60, "used": {"tokens": 10, "dollars": dollars}}))
        (d / "score.json").write_text(json.dumps({"full_success": solved, "score": 100 * solved}))
    got = report.table(report.read(tmp_path))
    assert (got["agent"]["solved"], got["omar"]["solved"], got["omar"]["runs"], got["omar"]["dollars"]) == (1, 2, 2, 3)
    assert got["omar"]["solved_unseen"] == (1, 1)  # task 001 was used for building


def test_only_whole_rounds_count():
    for setups in batch.SETUPS.values():
        rows = [{"task": t, "setup": s, "trial": n} for n in (1, 2) for t in batch.TASKS for s in setups]
        assert len(report.whole_rounds(rows)) == len(rows) and len(report.whole_rounds(rows[:-1])) == len(rows) / 2


def test_quality_holds_only_if_a_loss_of_the_margin_is_ruled_out():
    def rows(loss, noise):
        return [{"task": t, "setup": s, "score": 40 - (loss + (noise if n % 2 else -noise)) * (s == "omar")} for n, t in enumerate(batch.TASKS) for s in ("omar", "omar-before")]
    assert report.holds(rows(0, 1))[0] and report.holds(rows(-9, 1))[0]
    assert not report.holds(rows(6, 1))[0] and not report.holds(rows(0, 30))[0]  # worse, or too uneven to tell
    seen = [{"task": t, "setup": s, "score": 90 * (s == "omar-before")} for t in report.SEEN for s in ("omar", "omar-before")]
    assert report.holds([r for r in rows(0, 1) if r["task"] not in report.SEEN] + seen)[0]  # the three tasks used for building do not count
