#!/usr/bin/env python3
"""Does what a person does on OMAR's web page, over the same local calls: send the task in the open chat, press "Confirm
deploy" on what the assistant proposes until one run has finished, and wait until the assistant is done too. When OMAR
refuses to start a proposal, only the person sees why, so the error goes back to the assistant, word for word. What it
proposes after a finished run is counted and not deployed, so that no task is done twice.

usage: omar_chat.py <port> <seconds> < message        prints one JSON object about what happened"""
import json
import sys
import time
import urllib.error
import urllib.request

LIVE = {"starting", "running", "stopping", "pausing"}
QUIET = 60  # seconds without any work before the job counts as over: the assistant hears of a finished run a moment later


def call(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + path, data, {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def drive(out, root, message, seconds, sleep=time.sleep, clock=time.time):
    end, began = clock() + seconds, clock()
    out.update(approved=0, sent_back=[], not_deployed=0, workflows=[], programs=[], ended="time limit")
    chat = call(root, "/v1/chats")[1]["active_id"]  # the empty chat a new session opens with
    base = f"{root}/chats/{chat}"
    status, answer = call(base, "/v1/chat", {"text": message})
    if status >= 300:
        out["ended"] = f"message refused: {answer}"
        return
    seen, quiet_since = 0, None
    while clock() < end:
        sleep(5)
        listed = call(root, "/v1/chats")[1]["conversations"]
        state = next(c for c in listed if c["id"] == chat)
        messages = call(base, "/v1/chat")[1]["messages"]
        runs = call(base, "/v1/runs")[1]["runs"]
        out["workflows"] = [{"name": r["team"], "status": r["status"], "error": r.get("error"), "seconds": (r.get("finished_at") or r["started_at"]) - r["started_at"]} for r in runs]
        out["programs"] = [m["design"]["program"] for m in messages if m.get("design")]
        designs = [m["sequence"] for m in messages if m.get("design")]
        done = any(r["status"] == "completed" for r in runs)
        out["not_deployed"] = sum(d > seen for d in designs) if done else 0
        if state["busy"] or any(r["status"] in LIVE for r in runs):
            quiet_since = None
            continue
        if designs and designs[-1] > seen and not done:
            status, answer = call(base, "/v1/chat/approve", {"sequence": designs[-1]})
            if status < 300:
                seen = designs[-1]
                out["approved"] += 1
                out.setdefault("first_deploy", round(clock() - began))
            elif designs[-1] in call(base, "/v1/chat")[1].get("consumed_proposals", []):  # refused for good, not just too early
                seen = designs[-1]
                if "run_id" not in answer:  # OMAR itself tells the assistant of a run that started and failed
                    out["sent_back"].append(answer["error"])
                    call(base, "/v1/chat", {"text": f"Deploying it failed: {answer['error']}"})
            else:
                out["refused"] = answer
            continue
        quiet_since = quiet_since or clock()
        if clock() - quiet_since >= QUIET:
            out.update(ended="completed" if done else "no finished run", idle=round(clock() - quiet_since))  # our wait, not OMAR's work
            return


if __name__ == "__main__":
    happened = {}
    try:
        drive(happened, f"http://127.0.0.1:{sys.argv[1]}", sys.stdin.read(), float(sys.argv[2]))
    except OSError as error:
        happened["ended"] = f"OMAR stopped answering: {error}"
    print(json.dumps(happened))
