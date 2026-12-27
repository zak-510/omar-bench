#!/usr/bin/env python3
"""Scores finished runs with the benchmark's own scorer, unchanged. Run it on a machine that never runs an agent: this is
the only place the answers are. usage: sudo python3 score.py <the benchmark's evaluation/tasks> <folder of runs>"""
import json
import pathlib
import shutil
import subprocess
import sys

answers, runs = map(pathlib.Path, sys.argv[1:3])
for run in sorted(p.parent for p in runs.glob("*/run.json")):
    if (run / "score.json").exists():
        continue
    task = json.loads((run / "run.json").read_text())["task"]
    for folder in ("/workspace", "/tests", "/logs"):
        shutil.rmtree(folder, ignore_errors=True)
    pathlib.Path("/logs/verifier").mkdir(parents=True)
    pathlib.Path("/workspace/submission").mkdir(parents=True)
    shutil.copytree(answers / task, "/tests")
    if (run / "state.db").exists():
        shutil.copy(run / "state.db", "/workspace/state.db")
    if (run / "submission").exists():
        shutil.copytree(run / "submission", "/workspace/submission", dirs_exist_ok=True)
    done = subprocess.run(["unshare", "-n", "bash", "/tests/test.sh"], capture_output=True, text=True, timeout=1800)
    reward = pathlib.Path("/logs/verifier/reward.json")
    score = json.loads(reward.read_text()) if reward.exists() else {"scorer_failed": done.stderr[-1500:]}
    (run / "score.json").write_text(json.dumps(score, indent=1))
    print(run.name, {k: v for k, v in score.items() if not isinstance(v, (dict, list))}, flush=True)
