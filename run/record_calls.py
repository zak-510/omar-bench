#!/usr/bin/env python3
"""Keep a line for every model call the agents on this machine make, beside a run.

  python3 run/record_calls.py codex OUT     # follows every Codex session file while it exists
  python3 run/record_calls.py claude OUT    # receives Claude Code's own telemetry on 127.0.0.1:4318

It is a recorder beside the run, not part of it: it reads what each CLI writes
about itself and changes nothing. A line holds the time, the agent (its folder
for Codex, a hash of its session for Claude Code) and the tokens of that one
call. No thread ids and no account fields are kept. A trial's calls are its
agents' lines between its start and its end.

From prereg-v17 the Claude Code recorder also keeps, in tools.jsonl beside OUT,
a line for every tool call an agent's model made (Claude Code's `tool_result`
and `tool_decision` events): the time, the agent, the tool's name and whether
it was let through and worked. Nothing a tool was given or gave back is kept.
OMAR's Claude Code agents leave no transcript, so this is the only record of
which tools they call.

Claude Code sends its telemetry only when the run's environment asks for it:

  CLAUDE_CODE_ENABLE_TELEMETRY=1 OTEL_LOGS_EXPORTER=otlp OTEL_EXPORTER_OTLP_PROTOCOL=http/json
  OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 OTEL_LOGS_EXPORT_INTERVAL=1000 OTEL_METRICS_EXPORTER=none
"""
import glob
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


def codex(out):
    """Every `token_count` event of every Codex session that starts after this does."""
    def rows():
        db = sorted(glob.glob(os.path.join(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "state_*.sqlite")))[-1]
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        try:
            return con.execute("select id, cwd, rollout_path from threads").fetchall()
        finally:
            con.close()
    try:
        before = {r[0] for r in rows()}
    except (sqlite3.Error, IndexError):
        before = set()
    read = {}
    with open(out, "a") as f:
        while True:
            try:
                live = rows()
            except (sqlite3.Error, IndexError):
                time.sleep(1)
                continue
            for thread, cwd, path in live:
                if thread in before or not path:
                    continue
                try:
                    if os.path.getsize(path) <= read.get(thread, 0):
                        continue
                    with open(path, "rb") as session:
                        session.seek(read.get(thread, 0))
                        chunk = session.read()
                except OSError:
                    continue
                end = chunk.rfind(b"\n")
                if end < 0:
                    continue
                read[thread] = read.get(thread, 0) + end + 1
                for line in chunk[:end].decode("utf-8", "replace").splitlines():
                    if '"token_count"' not in line:
                        continue
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    info = (event.get("payload") or {}).get("info") or {}
                    last = info.get("last_token_usage")
                    if not last:
                        continue
                    # An OMAR agent's folder is named by a long id: a short hash of it tells agents apart.
                    agent = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                                   lambda m: hashlib.sha256(m.group(0).encode()).hexdigest()[:6], cwd or "")[-90:]
                    f.write(json.dumps({"t": event.get("timestamp"), "agent": agent,
                                        "input": last.get("input_tokens", 0), "cached": last.get("cached_input_tokens", 0),
                                        "output": last.get("output_tokens", 0)}) + "\n")
            f.flush()
            time.sleep(1)


def claude(out):
    """Every model request Claude Code reports (its `api_request` events) and the name and outcome of every
    tool call (`tool_result`, `tool_decision`), over OTLP as JSON."""
    tools = os.path.join(os.path.dirname(os.path.abspath(out)), "tools.jsonl")

    def value(v):
        for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
            if key in v:
                return int(v[key]) if key == "intValue" else v[key]
        return None

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")
            try:
                records = [r for a in json.loads(body).get("resourceLogs", []) for b in a.get("scopeLogs", [])
                           for r in b.get("logRecords", [])]
            except ValueError:
                return
            with open(out, "a") as f, open(tools, "a") as g:
                for record in records:
                    a = {x["key"]: value(x.get("value", {})) for x in record.get("attributes", [])}
                    name = str(a.get("event.name") or value(record.get("body", {})) or "")
                    when = record.get("timeUnixNano") or record.get("observedTimeUnixNano")
                    agent = hashlib.sha256(str(a.get("session.id", "")).encode()).hexdigest()[:8]
                    if "tool_result" in name or "tool_decision" in name:
                        g.write(json.dumps({
                            "t": when, "agent": agent, "event": "result" if "tool_result" in name else "decision",
                            "tool": a.get("tool_name"), "success": a.get("success"), "decision": a.get("decision"),
                            "source": a.get("source")}) + "\n")
                    if "api_request" not in name:
                        continue
                    f.write(json.dumps({
                        "t": when,
                        "agent": agent,
                        "model": a.get("model"), "source": a.get("query_source"), "input": a.get("input_tokens", 0),
                        "cache_read": a.get("cache_read_tokens", 0), "cache_creation": a.get("cache_creation_tokens", 0),
                        "output": a.get("output_tokens", 0), "cost_usd": a.get("cost_usd", 0)}) + "\n")

        def log_message(self, *args):
            pass

    HTTPServer(("127.0.0.1", 4318), Receiver).serve_forever()


if __name__ == "__main__":
    {"codex": codex, "claude": claude}[sys.argv[1]](sys.argv[2])
