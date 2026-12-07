#!/usr/bin/env python3
"""The prover study's tables (prover/README.md), from the runs' records.

  python3 prover/table.py RESULTS [--pass N] [--prices IN,CACHED,OUT]    the tables and tests
  python3 prover/table.py RESULTS --sheet                                the answers to grade, sides hidden

RESULTS holds a folder a pass, with a folder a run (sep-p30-omar) and its scan.json, as prover/run.sh keeps
them. Grading: `--sheet` writes RESULTS/sheet.md, every counted run's answer under a code in a shuffled order
and beside the paper's answer, and RESULTS/sheet-key.json, which says whose each is. The grades go into
RESULTS/grades.tsv, a line an answer: code, `right` or `wrong`, and the words the grade rests on. A final message
whose verdict the code could not read is on the sheet too, and takes `rejected` where it reports a rejection. PRICES
are dollars a million tokens of uncached input, cached input and output.
"""
import glob
import hashlib
import json
import math
import os
import random
import sys

CACHE = os.environ.get("PROVER_CACHE") or os.path.expanduser("~/.cache/omar-prover")
SIDES = ("omar", "prompt")


def runs(root, only=None):
    """(pass, problem, side) -> the run's scan, for the runs that count."""
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "*", "*", "scan.json"))):
        folder = os.path.basename(os.path.dirname(path))
        which = os.path.basename(os.path.dirname(os.path.dirname(path)))
        if ".void" in folder or not which.isdigit() or (only and which != only):
            continue
        name, side = folder.rsplit("-", 1)
        out[(int(which), name, side)] = json.load(open(path))
    return out


def code(key):
    return hashlib.sha256(("%s %s %s" % key).encode()).hexdigest()[:8]


def binom_tail(k, n):
    """P(X >= k) for X ~ Binomial(n, 1/2)."""
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else 1.0


def line_fit(points):
    """Least squares y = a x + b, and its mean absolute error."""
    n = len(points)
    if n < 2 or len({x for x, _ in points}) < 2:
        b = sum(y for _, y in points) / n if n else 0.0
        return 0.0, b, 0.0
    mx, my = sum(x for x, _ in points) / n, sum(y for _, y in points) / n
    a = sum((x - mx) * (y - my) for x, y in points) / sum((x - mx) ** 2 for x, _ in points)
    b = my - a * mx
    return a, b, sum(abs(a * x + b - y) for x, y in points) / n


def lost_calls(found, p):
    """Tokens of the calls whose count never reached Codex (prover/scan.py), estimated from the pass's counted
    calls on both sides: a call's output from the size of what it wrote (reasoning apart from the rest), and its
    input from the call before it and the size of what joined the conversation in between."""
    rows = [r for k, scan in found.items() if k[0] == p for r in scan.get("fit", [])]
    seen = line_fit([(r[1] + r[2], r[6] - r[7]) for r in rows])
    thought = line_fit([(r[0], r[7]) for r in rows if r[0]])
    grew = line_fit([(r[3], r[5] - r[4]) for r in rows if r[4] is not None])
    out = {}
    for k, scan in found.items():
        if k[0] != p:
            continue
        extra = {"input": 0.0, "cached": 0.0, "output": 0.0, "calls": len(scan.get("calls_lost", []))}
        firsts = scan.get("first_inputs") or [0]
        for call in scan.get("calls_lost", []):
            r, m, c = call["wrote"]
            extra["output"] += max(0.0, seen[0] * (m + c) + seen[1]) + (max(0.0, thought[0] * r + thought[1]) if r else 0.0)
            if call["before"]:
                was, cached, wrote = call["before"]
                took = was + wrote + max(0.0, grew[0] * call["added"] + grew[1])
                extra["input"] += took
                extra["cached"] += took * cached / was if was else 0.0
            else:  # the agent's first call: as large as a first call of this run usually is
                extra["input"] += firsts[len(firsts) // 2]
        out[k] = extra
    return out, {"calls fitted on": len(rows), "error of output": round(seen[2] + thought[2]), "error of input": round(grew[2])}


def split(scan, extra=None):
    """A run's tokens by kind, with the estimate of its calls that have no count if one is given."""
    t = scan["tokens"]
    e = extra or {"input": 0, "cached": 0, "output": 0}
    return {"all": t["all"] + e["input"] + e["output"], "uncached": t["input"] - t["cached"] + e["input"] - e["cached"],
            "cached": t["cached"] + e["cached"], "output": t["output"] + e["output"]}


def sheet(root):
    answers, found = json.load(open(os.path.join(CACHE, "answers.json"))), runs(root)
    keys = [k for k in found if found[k]["verdict"] in ("ACCEPT", "unclear")]
    random.Random(len(keys)).shuffle(keys)
    with open(os.path.join(root, "sheet.md"), "w") as f:
        for k in keys:
            f.write(f"## {code(k)}\n\nThe paper's answer: {answers[k[1]]}\n\nThe run's write-up:\n\n{found[k]['answer']}\n\n")
    json.dump({code(k): list(k) for k in keys}, open(os.path.join(root, "sheet-key.json"), "w"), indent=1)
    print(f"{len(keys)} answers to grade in {os.path.join(root, 'sheet.md')}")


def grades(root):
    path, key = os.path.join(root, "grades.tsv"), os.path.join(root, "sheet-key.json")
    if not (os.path.exists(path) and os.path.exists(key)):
        return {}
    whose = {c: tuple(k) for c, k in json.load(open(key)).items()}
    return {whose[c]: g for c, g, *_ in (l.rstrip("\n").split("\t") for l in open(path) if l.strip()) if c in whose}


def outcome(scan, grade):
    if scan["verdict"] == "unclear":  # read by hand, on the sheet
        return {"right": "solved", "wrong": "wrong accepted", "rejected": "not accepted"}.get(grade, "verdict unread")
    if scan["verdict"] != "ACCEPT":
        return "time limit" if scan["limit_reached"] else "not accepted"
    return {"right": "solved", "wrong": "wrong accepted"}.get(grade, "accepted, ungraded")


def table(root, only, prices):
    found, graded = runs(root, only), grades(root)
    for p in sorted({k[0] for k in found}):
        names = sorted({k[1] for k in found if k[0] == p})
        pairs = [n for n in names if all((p, n, s) in found for s in SIDES)]
        print(f"\nPASS {p}: {len(pairs)} problems run on both sides" + ("" if len(pairs) == len(names) else f", {len(names) - len(pairs)} on one so far"))
        print(f"{'problem':10}" + "".join(f"{s + ': outcome':>24}{'tokens M':>10}{'calls':>7}{'min':>6}" for s in SIDES) + f"{'prompt/omar':>13}")
        ratios = {part: [] for part in ("all", "uncached", "cached", "output", "cost")}
        extra, fitted = lost_calls(found, p)
        counted_only = []
        for n in names:
            line, parts = f"{n:10}", {}
            for s in SIDES:
                scan = found.get((p, n, s))
                if not scan:
                    line += f"{'-':>24}{'':>23}"
                    continue
                parts[s] = split(scan, extra[(p, n, s)])
                if prices:
                    parts[s]["cost"] = sum(parts[s][k] * c for k, c in zip(("uncached", "cached", "output"), prices)) / 1e6
                line += f"{outcome(scan, graded.get((p, n, s))):>24}{parts[s]['all'] / 1e6:>10.2f}{scan['calls']:>7}{scan['secs'] / 60:>6.0f}"
            if len(parts) == 2:
                for part in ratios:
                    if parts["omar"].get(part) and parts["prompt"].get(part):
                        ratios[part].append(parts["prompt"][part] / parts["omar"][part])
                counted_only.append(found[(p, n, "prompt")]["tokens"]["all"] / found[(p, n, "omar")]["tokens"]["all"])
                line += f"{ratios['all'][-1]:>12.2f}x"
            print(line)
        for part, rs in ratios.items():
            if rs:
                more = sum(r > 1 for r in rs)
                ties = sum(r == 1 for r in rs)
                print(f"  {part + ' tokens' if part != 'cost' else 'cost at list prices'}: prompt over omar, geometric mean {math.exp(sum(map(math.log, rs)) / len(rs)):.2f}x "
                      f"(least {min(rs):.2f}x, most {max(rs):.2f}x); prompt took more in {more} of {len(rs) - ties} problems, "
                      f"one-sided exact sign test p = {binom_tail(more, len(rs) - ties):.4f}" + (" (primary)" if part == "all" and p == 1 else ""))
        if counted_only:
            share = {s: sum(e["input"] + e["output"] for k, e in extra.items() if k[2] == s and k[1] in pairs) /
                        max(1, sum(split(found[k], extra[k])["all"] for k in extra if k[2] == s and k[1] in pairs)) for s in SIDES}
            print("  calls with no count (the turn ended before Codex received it), estimated and included above: "
                  + ", ".join(f"{s} {sum(e['calls'] for k, e in extra.items() if k[2] == s and k[1] in pairs)} calls, {share[s]:.1%} of its tokens" for s in SIDES)
                  + f"; without them the geometric mean is {math.exp(sum(map(math.log, counted_only)) / len(counted_only)):.2f}x"
                  + f" (estimates fitted on {fitted['calls fitted on']} counted calls; mean error {fitted['error of output']} output and {fitted['error of input']} input tokens a call)")
        count = {s: {} for s in SIDES}
        for s in SIDES:
            for n in pairs:
                o = outcome(found[(p, n, s)], graded.get((p, n, s)))
                count[s][o] = count[s].get(o, 0) + 1
            print(f"  {s}: " + ", ".join(f"{v} {o}" for o, v in sorted(count[s].items())) + f" of {len(pairs)}")
        solved = {s: {n for n in pairs if outcome(found[(p, n, s)], graded.get((p, n, s))) == "solved"} for s in SIDES}
        b, c = len(solved["omar"] - solved["prompt"]), len(solved["prompt"] - solved["omar"])
        print(f"  solved by omar only {b}, by prompt only {c}: exact McNemar test, two-sided p = {min(1.0, 2 * binom_tail(max(b, c), b + c)):.3f}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--sheet" in args:
        sheet(args[0])
    else:
        prices = [float(x) for x in args[args.index("--prices") + 1].split(",")] if "--prices" in args else None
        table(args[0], args[args.index("--pass") + 1] if "--pass" in args else None, prices)
