#!/usr/bin/env python3
"""The tables. Written before the first counted run. usage: report.py <folder of scored runs>"""
import collections
import json
import pathlib
import random
import statistics
import sys

SETUPS = ("agent", "workflow", "omar")
SEEN = {"WFA-OPS-001", "WFA-OPS-007", "WFA-OPS-013"}  # used while building the harness; the other 15 were not


def read(folder):
    rows = []
    for path in sorted(pathlib.Path(folder).glob("WFA-*/run.json")):
        row, score = json.loads(path.read_text()), json.loads((path.parent / "score.json").read_text())
        if "scorer_failed" in score:
            row["deviations"] = row.get("deviations", []) + ["the benchmark's scorer failed on it, counted as 0"]
        rows.append({**row, "solved": bool(score.get("full_success")), "score": float(score.get("score", 0))})
    return rows


def whole_rounds(rows):
    """Only rounds in which every task ran once in every setup; the rest is listed, not counted."""
    size = collections.Counter(r["trial"] for r in rows)
    return [r for r in rows if size[r["trial"]] == 18 * len(SETUPS)]


def table(rows):
    out = {}
    for setup in SETUPS:
        mine = [r for r in rows if r["setup"] == setup]
        if not mine:
            continue
        unseen = [r for r in mine if r["task"] not in SEEN]
        mean = lambda f: statistics.mean(f(r) for r in mine)  # noqa: E731
        out[setup] = {"runs": len(mine), "solved": sum(r["solved"] for r in mine), "solved_unseen": (sum(r["solved"] for r in unseen), len(unseen)),
                      "score": mean(lambda r: r["score"]), "minutes": statistics.median(r["seconds"] for r in mine) / 60,
                      "tokens": mean(lambda r: r["used"]["tokens"]), "dollars": mean(lambda r: r["used"]["dollars"])}
    return out


def gap(rows, a, b, value, draws=10000):
    """Mean over the tasks of a minus b, with a 95% interval from drawing the tasks again: a task's runs are not independent."""
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        by[r["task"]][r["setup"]].append(value(r))
    each = [statistics.mean(s[a]) - statistics.mean(s[b]) for s in by.values() if s[a] and s[b]]
    again = random.Random(1)
    means = sorted(statistics.mean(again.choices(each, k=len(each))) for _ in range(draws))
    return statistics.mean(each), means[int(0.025 * draws)], means[int(0.975 * draws)]


if __name__ == "__main__":
    every = read(sys.argv[1])
    rows = whole_rounds(every) if "--all" not in sys.argv else every
    print(f"{len(rows)} runs counted, {len(every) - len(rows)} of an unfinished round left out\n")
    print("| Setup | Solved | Solved on the 15 tasks not used for building | Score, mean | Minutes, median | Tokens, mean | List price, mean |\n|---|---|---|---|---|---|---|")
    for setup, t in table(rows).items():
        print(f"| {setup} | {t['solved']} of {t['runs']} | {t['solved_unseen'][0]} of {t['solved_unseen'][1]} | {t['score']:.1f} | {t['minutes']:.1f} | {t['tokens'] / 1e6:.2f}M | ${t['dollars']:.2f} |")
    if len({r["task"] for r in rows}) > 1:
        print("\nDifferences, mean over the tasks, with 95% intervals:")
        for a, b in (("omar", "workflow"), ("omar", "agent"), ("workflow", "agent")):
            for name, value in (("solved, in points", lambda r: 100 * r["solved"]), ("score", lambda r: r["score"]), ("minutes", lambda r: r["seconds"] / 60),
                                ("million tokens", lambda r: r["used"]["tokens"] / 1e6), ("dollars", lambda r: r["used"]["dollars"])):
                print("- {} minus {}, {}: {:+.2f} ({:+.2f} to {:+.2f})".format(a, b, name, *gap(rows, a, b, value)))
    print("\nNot as planned:")
    for r in every:
        for what in r.get("deviations", []) + ([f"done or asked twice: {r['repeated']}"] if r.get("repeated") else []):
            print(f"- {r['task']} {r['setup']} {r['trial']}: {what}")
    for name in sorted(p.name for p in pathlib.Path(sys.argv[1]).glob("set-aside/*")):
        print(f"- {name}: set aside and repeated")
