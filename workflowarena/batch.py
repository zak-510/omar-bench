#!/usr/bin/env python3
"""Runs one machine's share of all runs, in an order fixed before the first one. Stopped and started again, it goes on
where it was. usage: CLAUDE_CODE_OAUTH_TOKEN=... batch.py <model> <rounds> <share, from 0> <machines> <out folder> [command]
The command, if there is one, runs before each run; the run starts when it has ended."""
import json
import pathlib
import random
import subprocess
import sys

import run

TASKS = [f"WFA-OPS-{n:03}" for n in range(1, 19)]
SETUPS = {"claude-haiku-5-5": ("agent", "workflow", "omar", "omar-before"), "claude-opus-5-6": ("agent", "workflow", "omar")}


def order(tasks, rounds, setups):
    """Round by round: every task once in every setup, mixed, so that no setup gets a better hour of the day."""
    mixed, out = random.Random(20261230), []
    for trial in range(1, rounds + 1):
        block = [(task, setup, trial) for task in tasks for setup in setups]
        mixed.shuffle(block)
        out += block
    return out


def share(runs, i, n):
    return runs[i::n]


def fault(row):
    """Not the setup's doing: our harness broke, or the model's server turned an agent away. Such a run is set aside and
    repeated, whatever it reached. Everything else counts: a crash, a time limit, an empty folder."""
    return row.get("harness_error") or row.get("refused")


if __name__ == "__main__":
    model, rounds, i, n, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), pathlib.Path(sys.argv[5])
    for task, setup, trial in share(order(TASKS, rounds, SETUPS[model]), i, n):
        folder = out / f"{task}-{setup}-{trial}"
        if (folder / "run.json").exists():
            continue
        for attempt in range(1, 4):
            if folder.exists():
                (out / "set-aside").mkdir(parents=True, exist_ok=True)
                folder.rename(out / "set-aside" / f"{folder.name}-{len(list((out / 'set-aside').iterdir()))}")
            if sys.argv[6:]:
                subprocess.run(sys.argv[6:], check=True)
            row = run.run(task, setup, trial, model, out)
            print(json.dumps({k: row.get(k) for k in ("task", "setup", "trial", "seconds", "exit", "deviations")}), "SET ASIDE" if fault(row) else "", flush=True)
            if not fault(row):
                break
        else:
            sys.exit(f"{folder.name}: three faults in a row, stopping here")
