#!/usr/bin/env python3
"""The runs that a fault of our own message board spoiled, and which are therefore made once more. A run is listed for the
fault, however it came out. Needs the agents' replies (raw.tar.gz unpacked).

  python3 run/again.py results/prereg-v19/luna > again.csv

empty board: the run ended after one turn, in which the agent that starts posted nothing (prereg-v19-again).
cut state: the board took a list in the state for a call, as in 'free: @4, @5; answered: 22' (prereg-v19-again-2).
"""
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "savina")]
import board  # noqa: E402
import report  # noqa: E402

FIELDS = ("model", "bench", "arm", "trial", "why")


def spoiled(folder):
    found, gone = [], report.excluded(folder)
    for path in sorted(glob.glob(os.path.join(folder, "savina-*-board-*.csv"))):
        if path.endswith("-attempts.csv"):
            continue
        for r in csv.DictReader(open(path)):
            job = os.path.basename(path)[len("savina-"):-len(f"-{r['arm']}.csv")]
            calls = os.path.join(folder, f"{r['arm']}-calls", f"{job}-t{r['trial']}.jsonl")
            why = ("empty board" if report.empty_board(r) else
                   "cut state" if r["arm"] == "board-handoff" and any(board.cut_state(json.loads(line)["reply"]) for line in open(calls)) else "")
            if why and (r["bench"], r["arm"], r["trial"]) not in gone:
                found.append((r["model"], r["bench"], r["arm"], r["trial"], why))
    return found


if __name__ == "__main__":
    csv.writer(sys.stdout, lineterminator="\n").writerows([FIELDS, *spoiled(sys.argv[1])])
