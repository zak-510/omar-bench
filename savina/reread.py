#!/usr/bin/env python3
"""Score the plain agents' runs a second time, reading each message as the
agent that got it did.

  python3 savina/reread.py RESULTS_DIR [RESULTS_DIR...]     e.g. results/prereg-v18

check.py reads a message only in the protocol's exact shape, and a failed run
with an unreadable message counts as a failure, as registered. Some of those
runs went right: an agent wrote a sentence before 'eat', mistyped a tag, or
answered '56' where the protocol says 'done P2-1: 56', and the agent it wrote
to understood it. Here such messages are read:

1. Tags and markdown marks are taken off.
2. A message may have text before its keyword, if the keyword starts a line.
3. A worker's bare number is its 'done' for the piece of work it was given.
4. Banking's final balances are read from the teller's whole last reply when
   its answer block does not give them.

Nothing else changes: the rules a run is judged by are check.py's. This can
only help the plain agents. It is reported beside the registered count.
"""
import collections
import csv
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "run")]
import check  # noqa: E402
import report  # noqa: E402
import spec  # noqa: E402

TAG = re.compile(r"<[\s|/]*[A-Za-z][^<>\n]{0,40}>")
MARKS = re.compile(r"[*_`|]")
KEYWORD = re.compile(r"^\W*(?:eat\b|(?:make|take|put|stored)\s+P\d+\s*-\s*\d+)", re.I | re.M)
NUMBER = re.compile(r"\W*?(-?\d+)\W*")
BOSS = spec.ARBITRATOR_NODE  # node 6 coordinates in every job


def plain(text):
    return MARKS.sub(" ", TAG.sub(" ", text or ""))


def reread(bench, run):
    """The run's record with its messages in the shape check.py reads."""
    meals, item, messages = collections.Counter(), {}, []
    for m in run.get("messages") or []:
        body = plain(check._body(m)).strip()
        keywords, number = list(KEYWORD.finditer(body)), NUMBER.fullmatch(body)
        if keywords:
            body = body[keywords[-1].start():].strip()
        if m["from"] == BOSS and check.TAKE.search(body):
            item[m["to"]] = "P%s-%s" % check.TAKE.search(body).groups()
        elif m["to"] == BOSS and number and bench in spec.PHILOSOPHER_MEALS:
            body = f"done meal {meals[m['from']] + 1}: {number[1]}"
        elif m["to"] == BOSS and number and m["from"] in item:
            body = f"done {item[m['from']]}: {number[1]}"
        meals[m["from"]] += bool(check.DONE_MEAL.search(body))
        messages.append(dict(m, body=body))
    output = run.get("output")
    if "banking" in bench and run.get("end") == "done" and len(check.BALANCE_OF.findall(output or "")) < spec.N:
        said = [m.get("reply") for m in messages if m["to"] == BOSS]
        output = plain(said[-1]) if said else output
    return dict(run, messages=messages, output=output)


def score(bench, run):
    return check.agent(bench, dict(run, completed=run.get("end") == "done"))


def main(roots):
    cells = collections.defaultdict(lambda: [0, 0, 0])  # (model, job, arm) -> runs, failed as registered, failed when reread
    for path in sorted(p for r in roots for p in glob.glob(os.path.join(r, "**", "savina-*.csv"), recursive=True)):
        gone, records = report.excluded(os.path.dirname(path)), {}
        for r in csv.DictReader(open(path)):
            if r.get("cause") in (None, "", "provider", "harness") or (r["bench"], r["arm"], r["trial"]) in gone:
                continue
            if r["arm"] in ("bare", "remind") and not records:
                records = {x["trial"]: x for x in map(json.loads, open(path[:-3] + "jsonl"))}
            failed = still = r["cause"] != "success"
            if failed and records.get(int(r["trial"]), {}).get("messages"):
                still = not score(r["bench"], reread(r["bench"], records[int(r["trial"])]))["success"]
            for i, x in enumerate((1, failed, still)):
                cells[r["model"], r["bench"], r["arm"]][i] += x
    print(f"{'model':18} {'job':25} {'arm':6} {'runs':>5} {'failed':>7} {'failed, reread':>15}")
    for (model, job, arm), (n, failed, still) in sorted(cells.items()):
        print(f"{model:18} {job:25} {arm:6} {n:5} {failed:7} {still:15}")
    for model in sorted({k[0] for k in cells}):
        for arm in ("bare", "remind"):
            jobs = [j for j in ("banking-matched", "boundedbuffer-matched", "philosophers-matched") if (model, j, arm) in cells]
            for i, name in ((1, "as registered"), (2, "reread")):
                rows = [(cells[model, j, arm][i], cells[model, j, arm][0], *cells[model, spec.MATCHED[j], "dsl"][1::-1]) for j in jobs]
                if rows and all(r[1] and r[3] for r in rows):
                    print(f"{model} {arm} vs dsl, the 30-round jobs, {name}: {sum(r[0] for r in rows)}/{sum(r[1] for r in rows)} vs "
                          f"{sum(r[2] for r in rows)}/{sum(r[3] for r in rows)}, one-sided exact p = {report.stratified(rows):.2g}")


if __name__ == "__main__":
    main(sys.argv[1:])
