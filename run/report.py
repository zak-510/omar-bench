#!/usr/bin/env python3
"""The results table the pre-registration promises, from the files the sweeps
and the scheduler write.

  python3 run/report.py [--trials N] RESULTS_DIR [RESULTS_DIR...]     e.g. results/prereg-v8

--trials N is for a run that named fewer trials a cell than the plan's
(run/schedule.py, --trials): a cell's planned number is then at most N.

Every trial is under one heading (savina/check.py, `cause`), and the headings
are never merged:

  ok              the run finished and every invariant held
  safety          an invariant was broken
  incomplete      the work was not finished
  protocol        agent arm: a message was lost or unreadable, and the run failed
  runtime         the machinery of the arm failed (agents that did not start
                  or never answered, the runtime failing)
  not counted     the provider was limiting use, the scorer itself failed, or
                  an agent ran on another model than the tier's: listed in
                  exclusions.csv with the reason, and run again

Reliability is ok over counted, with a Wilson 95% interval and no percentage
of its own (nothing here is to be read as "100%"). Counted is every trial not
listed as not counted, up to the planned number in start order. Runtime
failures count: a run that did not finish did not finish, whichever part of
the stack stopped it.

Under each benchmark is a one-sided Fisher test of its two arms, and under a
model's benchmarks one test of them all together, stratified by benchmark. That
is the primary test of runs from prereg-v11 on. For earlier tags it was not
named before the run, and is to be read as found afterwards.

From prereg-v14 the primary test is of the bare arm in the matched jobs
(savina/spec.py, `MATCHED`), each set against the dsl arm of the job it is a
variant of. The three 30-round ones are tested together. The `remind` arm is
tested in the same way, as a secondary test. The 90-round job and the earlier
tags' protocols are tested job by job, and are in no test of the jobs
together.

Beside every test is the same test of the trials that broke a rule of their
job (a fork held by two, an overdraft, a wrong ledger, a buffer overflow, an
item handed out twice), whatever cause they are filed under. It is secondary:
a trial lost to a message that was dropped or could not be read is a failure,
and counts in the tests above.

From prereg-v15 the report also gives, for Philosophers at each length, the
share of a plain arm's tokens per trial that the dsl arm saves, with a 95%
bootstrap interval, and a one-sided bootstrap test that the share is larger at
the longer of two lengths. The test of 270 rounds against 30 in the bare arm is
primary for runs from prereg-v15. Where it is given for earlier trials, it was
found afterwards.

prereg-v19 sets the dsl arm against two arms whose agents share one message
board (savina/board.py), in the same tests. It adds what the dsl arm saves of
a plain arm's cost at list price, the saving over the runs that went right,
the interval of the difference in failures, and the wrong answers, which are
content and no failure of coordination.

  python3 run/report.py --again results/prereg-v19-again-2 results/prereg-v19

--again gives the same report with the runs that a fault of our board spoiled
replaced by those made in their place (prereg-v19-again and -2). They are the
runs that ended after one turn and those named in that folder's again.csv, the
list run/again.py makes.
"""
import collections
import csv
import glob
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "savina"))
import plan  # noqa: E402
import spec  # noqa: E402

HEADINGS = (("ok", "success"), ("safety", "safety"), ("incomplete", "noncompletion"),
            ("protocol", "protocol"), ("runtime", "runtime"))


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, c - h), min(1.0, c + h)


def apart(fa, na, fd, nd):
    """The 95% interval of the difference between two shares of failures (Newcombe's, from the two Wilson intervals)."""
    (a, (al, ah)), (d, (dl, dh)) = ((f / n, wilson(f, n)) for f, n in ((fa, na), (fd, nd)))
    return a - d - math.hypot(a - al, dh - d), a - d + math.hypot(ah - a, d - dl)


def fisher(fa, na, fd, nd):
    """One-sided: the chance of at least fa of the failures landing in the agent arm."""
    F, N = fa + fd, na + nd
    if not na or not nd:
        return float("nan")
    return sum(math.comb(F, x) * math.comb(N - F, na - x) for x in range(fa, min(F, na) + 1)) / math.comb(N, na)


def stratified(strata):
    """One-sided, over several benchmarks at once: the chance of at least as
    many failures in the agent arm as there were, summed over the benchmarks,
    if within each benchmark its failures fell on the two arms by chance. Each
    stratum is (fa, na, fd, nd); with one stratum this is `fisher`."""
    chance, seen = {0: 1.0}, 0
    for fa, na, fd, nd in strata:
        F, N = fa + fd, na + nd
        seen += fa
        step = {x: math.comb(F, x) * math.comb(N - F, na - x) / math.comb(N, na)
                for x in range(max(0, F - nd), min(F, na) + 1)}
        total = collections.defaultdict(float)
        for a, p in chance.items():
            for x, q in step.items():
                total[a + x] += p * q
        chance = total
    return sum(p for x, p in chance.items() if x >= seen)


def excluded(folder):
    """Trials listed as not counted in one results folder: (unit, arm, trial) -> reason."""
    path = os.path.join(folder, "exclusions.csv")
    if not os.path.exists(path):
        return {}
    return {(r["unit"], r["arm"], r["trial"]): r["reason"] for r in csv.DictReader(open(path))}


def broke_a_rule(row):
    """Whether a trial broke a rule of its job. A failed trial that also lost a
    message is filed under protocol, so the cause alone does not say."""
    return row["cause"] == "safety" or any(float(row.get(k) or 0) > 0 for k in (
        "safety_violations", "overflows", "overdrafts", "wrongful_denials", "wrong_transfers"))


def empty_board(row):
    """A board run that ended after one turn, in which the agent that starts posted nothing. The plan has the board call
    its agents again when nobody is left to call; at prereg-v19 its code did so only once something had been posted."""
    return row["arm"].startswith("board") and row.get("end") == "quiet" and row.get("turns") == "1"


def savina(roots, cap=0, again=()):
    planned = {(u.name, u.arm): min(u.trials, cap) if cap else u.trials
               for u in plan.units() + [u for arm in plan.PLAIN for u in plan.bare(arm)]}
    cells, made_again = collections.defaultdict(list), collections.defaultdict(list)
    void = collections.defaultdict(list)
    old = 0
    for root, into in [(root, cells) for root in roots] + [(root, made_again) for root in again]:
        for path in sorted(glob.glob(os.path.join(root, "**", "savina-*.csv"), recursive=True)):
            if path.endswith("-attempts.csv"):
                continue
            gone = excluded(os.path.dirname(path))
            for r in csv.DictReader(open(path)):
                key = (r["model"], r["bench"], r["arm"])
                if not r.get("cause"):
                    old += 1  # written before prereg-v8: run/audit.py reads those
                elif (r["bench"], r["arm"], r["trial"]) in gone or r["cause"] in ("provider", "harness"):
                    if into is cells:
                        void[key].append(gone.get((r["bench"], r["arm"], r["trial"]), r["cause"]))
                else:
                    into[key].append(r)
    named = {tuple(r[k] for k in ("model", "bench", "arm", "trial")) for root in again
             for path in glob.glob(os.path.join(root, "**", "again.csv"), recursive=True) for r in csv.DictReader(open(path))}
    for key, runs in sorted(made_again.items()):
        runs, spoiled = sorted(runs, key=lambda r: r["started_at"]), lambda r: empty_board(r) or (*key, r["trial"]) in named
        asked = sum(map(spoiled, cells[key]))
        print(f"({' '.join(key)}: {min(len(runs), asked)} of the {asked} runs that our board spoiled are given as made again)\n")
        cells[key] = [{**runs.pop(0), "started_at": r["started_at"]} if runs and spoiled(r) else r
                      for r in sorted(cells[key], key=lambda r: r["started_at"])]
    if old:
        print(f"({old} rows have no cause: they were written before prereg-v8; see run/audit.py)\n")
    if not cells and not void:
        return
    # Beside a bare arm, the dsl arm runs as many trials as it does.
    for model, bench, arm in list(cells) + list(void):
        if arm in plan.PLAIN and bench in spec.MATCHED:
            n = plan.BOARD_TRIALS.get((model, spec.MATCHED[bench]), planned[(bench, arm)]) if arm.startswith("board") else planned[(bench, arm)]
            planned[(model, bench, arm)] = planned[(model, spec.MATCHED[bench], "dsl")] = n
    print("SAVINA")
    print(f"{'model':18} {'benchmark':24} {'arm':6} {'plan':>4} {'run':>4} {'not':>4} {'cnt':>4} "
          + " ".join(f"{h:>10}" for h, _ in HEADINGS) + f"  {'ok/counted (95% CI)':22} {'mean s':>6}")
    for model in sorted({k[0] for k in list(cells) + list(void)}):
        together = {arm: [] for arm in ("agent", *plan.PLAIN)}
        for bench in sorted({k[1] for k in list(cells) + list(void) if k[0] == model}):
            fails = {}
            for arm in ("agent", *plan.PLAIN, "dsl"):
                key = (model, bench, arm)
                n_plan = planned.get(key, planned.get((bench, arm), 0))
                rows = sorted(cells.get(key, []), key=lambda r: r["started_at"])
                if not rows and not void.get(key):
                    fails[arm] = (0, 0, 0, 0)
                    continue
                counted = rows[:n_plan] if n_plan else rows
                by = collections.Counter(r["cause"] for r in counted)
                ok, n = by["success"], len(counted)
                lo, hi = wilson(ok, n)
                secs = [float(r["secs"]) for r in counted if r.get("secs")]
                fails[arm] = (n - ok, n, by["runtime"], sum(map(broke_a_rule, counted)))
                print(f"{model:18} {bench:24} {arm:6} {n_plan:>4} {len(rows) + len(void.get(key, [])):>4} "
                      f"{len(void.get(key, [])):>4} {n:>4} "
                      + " ".join(f"{by[c]:>10}" for _, c in HEADINGS)
                      + (f"  {ok}/{n} [{lo:.0%}, {hi:.0%}]".ljust(24) if n else "  -".ljust(24))
                      + (f" {sum(secs) / len(secs):>6.0f}" if secs else "")
                      + (f"  (+{len(rows) - n} past plan, not counted)" if len(rows) > n else "")
                      + ("  UNDERPOWERED" if n < n_plan else ""))
            twin = spec.MATCHED.get(bench)
            if twin:  # the dsl arm's counted trials of the job itself
                key = (model, twin, "dsl")
                rows = sorted(cells.get(key, []), key=lambda r: r["started_at"])
                rows = rows[:planned.get(key, planned.get((twin, "dsl"), 0)) or None]
                by = collections.Counter(r["cause"] for r in rows)
                fails["dsl"] = (len(rows) - by["success"], len(rows), by["runtime"], sum(map(broke_a_rule, rows)))
            fd, nd, rd, bd = fails["dsl"]
            for other in ("agent", *plan.PLAIN):  # the arm whose agents coordinate
                fa, na, ra, ba = fails[other]
                if na and nd:
                    print(f"{'':18} {bench:24} failures, {other} vs dsl{' of ' + twin if twin else ''}: "
                          f"{fa}/{na} vs {fd}/{nd}, one-sided Fisher "
                          f"p = {fisher(fa, na, fd, nd):.3f}; leaving runtime failures out: {fa - ra}/{na - ra} vs "
                          f"{fd - rd}/{nd - rd}, p = {fisher(fa - ra, na - ra, fd - rd, nd - rd):.3f}; "
                          f"a rule broken: {ba}/{na} vs {bd}/{nd}, p = {fisher(ba, na, bd, nd):.3f}")
                    # One test of the 30-round jobs together: for a plain arm, the matched ones.
                    if other == "agent" or (twin and spec.PHILOSOPHER_MEALS.get(bench, spec.MEALS) == spec.MEALS):
                        together[other].append((fa, na, ra, fd, nd, rd, ba, bd))
        for other, since in (("agent", "primary from prereg-v11"), ("bare", "primary from prereg-v14"),
                             ("remind", "secondary"), ("board-handoff", "primary from prereg-v19"), ("board-named", "secondary")):
            if len(together[other]) > 1:
                fa, na, ra, fd, nd, rd, ba, bd = (sum(column) for column in zip(*together[other]))
                print(f"{'':18} {'all ' + str(len(together[other])) + ' together':24} failures, {other} vs dsl: "
                      f"{fa}/{na} vs {fd}/{nd}, one-sided exact test stratified by benchmark ({since}) p = "
                      f"{stratified([(a, n, d, m) for a, n, _, d, m, _, _, _ in together[other]]):.3f}; "
                      f"leaving runtime failures out: {fa - ra}/{na - ra} vs {fd - rd}/{nd - rd}, p = "
                      f"{stratified([(a - r, n - r, d - s, m - s) for a, n, r, d, m, s, _, _ in together[other]]):.3f}; "
                      f"a rule broken: {ba}/{na} vs {bd}/{nd}, p = "
                      f"{stratified([(x, n, y, m) for _, n, _, _, m, _, x, y in together[other]]):.3f}"
                      + ("; difference {:+.1f} points [{:+.1f}, {:+.1f}]".format(
                          *(100 * x for x in (fa / na - fd / nd, *apart(fa, na, fd, nd)))) if other.startswith("board") else ""))
    reasons = collections.Counter((k[0], k[1], k[2], r.split(":")[0]) for k, rs in void.items() for r in rs)
    if reasons:
        print("\nnot counted, and run again:")
        for (model, bench, arm, kind), n in sorted(reasons.items()):
            print(f"  {model} {bench} {arm}: {n} ({kind})")
    tokens(cells, planned)
    calls(cells, planned)
    savings(cells, planned)
    savings(cells, planned, cost=True)
    answers(cells, planned)
    lengths(cells, planned)


def every_agent_metered(row):
    """Whether it is known what a trial used. A board run may fail before every agent had a turn: those that had one were
    metered, and it counts with what they used, as the plan has it for failed trials."""
    have, _, of = (row.get("metered") or "").partition("/")
    early = row["arm"].startswith("board") and row["cause"] not in ("success", "runtime")
    return have.isdigit() and of.isdigit() and (int(have) >= int(of) > 0 or early and int(have) > 0)


def tokens(cells, planned):
    """What a trial's agents used, as their CLI recorded it, over the counted
    trials whose every agent had a record. Cached input is most of what an
    agent reads, so it is shown apart; cost is the CLI's own figure, which
    only Claude Code gives."""
    rows, right = [], {}
    for (model, bench, arm), trials in sorted(cells.items()):
        n_plan = planned.get((model, bench, arm), planned.get((bench, arm), 0))
        counted = sorted(trials, key=lambda r: r["started_at"])[:n_plan or None]
        metered = [r for r in counted if every_agent_metered(r)]
        if not metered:
            continue
        mean = lambda key: sum(float(r[key] or 0) for r in metered) / len(metered)
        # Codex records no cost: the column is left empty rather than shown as zero.
        cost = mean("cost_usd") if any(r["cost_usd"] for r in metered) else None
        right[(model, bench, arm)] = (len(metered), sum(r["cause"] == "success" for r in metered))
        rows.append((model, bench, arm, len(metered), len(counted), mean("tokens_out"), mean("tokens_in"),
                     mean("tokens_cache_write"), mean("tokens_cache_read"), cost,
                     " ".join(sorted({r["models"] for r in metered}))))
    if not rows:
        return
    print("\nTOKENS AND COST per trial (mean over the counted trials whose every agent was metered; cost as the CLI records it)")
    print(f"{'model':18} {'benchmark':24} {'arm':6} {'metered':>9} {'output':>9} {'input':>8} {'cache write':>12} "
          f"{'cache read':>12} {'cost $':>8} {'all tokens':>12}  ran on")
    for model, bench, arm, n, of, out, inp, cw, cr, cost, models in rows:
        print(f"{model:18} {bench:24} {arm:6} {f'{n}/{of}':>9} {out:>9,.0f} {inp:>8,.0f} {cw:>12,.0f} {cr:>12,.0f} "
              f"{'-' if cost is None else format(cost, '.3f'):>8} {out + inp + cw + cr:>12,.0f}  {models}")
    def per_correct(key, every, other, other_every):
        """All the tokens an arm's trials used, failed ones too, over the trials that succeeded."""
        (n, ok), (other_n, other_ok) = right[key], right[other]
        if not ok or not other_ok:
            return f"; no correct {key[2] if not ok else other[2]} trial"
        mine, theirs = every * n / ok, other_every * other_n / other_ok
        return f"; per correct trial {mine / theirs:.2f}x ({mine:,.0f} against {theirs:,.0f})"

    by = {(model, bench, arm): (out, cost, out + inp + cw + cr)
          for model, bench, arm, _, _, out, inp, cw, cr, cost, _ in rows}
    for (model, bench, arm), (out, cost, every) in sorted(by.items()):
        # Against the dsl arm (of the job itself, for a matched job), and the remind arm against the bare arm too.
        others = [(model, spec.MATCHED.get(bench, bench), "dsl")] * (arm != "dsl") + [(model, bench, "bare")] * (arm == "remind")
        for other in others:
            their_out, their_cost, their_every = by.get(other, (0, None, 0))
            if their_out and their_every:
                name = other[2] + " arm" + (f" of {other[1]}" if other[1] != bench else "")
                print(f"{'':18} {bench:24} {arm} arm over {name}: {out / their_out:.2f}x the output tokens, "
                      + (f"{cost / their_cost:.2f}x the cost, " if cost and their_cost else "")
                      + f"{every / their_every:.2f}x all tokens" + per_correct((model, bench, arm), every, other, their_every))


JOBS = ("banking", "boundedbuffer", "philosophers", "philosophers-90", "philosophers-270")
# Dollars at list price for a million tokens of input, cached input and output (2026-12-27): Codex records no cost itself.
LIST_PRICE = {"gpt-6.1-sol": (2.00, 0.10, 10.00), "gpt-6-luna": (0.10, 0.01, 0.50)}
DRAWS = 10000  # bootstrap resamples
SEED = 20261119  # the study's seed (run/schedule.py)


def saved(plain, dsl):
    """The share of a plain arm's tokens per trial that the dsl arm saves."""
    return 1 - (sum(dsl) / len(dsl)) / (sum(plain) / len(plain))


def lengths(cells, planned, draws=DRAWS):
    """Philosophers by length (prereg-v15): what the dsl arm saves of a plain
    arm's tokens per trial, over the counted trials whose every agent was
    metered, failed trials too. The interval and the test resample trials
    within each arm and length."""
    def used(model, bench, arm):
        n_plan = planned.get((model, bench, arm), planned.get((bench, arm), 0))
        counted = sorted(cells.get((model, bench, arm), []), key=lambda r: r["started_at"])[:n_plan or None]
        return [sum(float(r[k] or 0) for k in ("tokens_out", "tokens_in", "tokens_cache_write", "tokens_cache_read"))
                for r in counted if every_agent_metered(r)]

    first = True
    for model in sorted({k[0] for k in cells}):
        for arm in plan.PLAIN:
            have = {rounds: (used(model, matched, arm), used(model, job, "dsl"))
                    for rounds, (job, matched) in plan.LENGTHS.items()}
            have = {rounds: pair for rounds, pair in have.items() if all(pair)}
            if len(have) < 2:
                continue
            rng = random.Random(f"{SEED} {model} {arm}")
            again = {rounds: [saved(rng.choices(a, k=len(a)), rng.choices(d, k=len(d))) for _ in range(draws)]
                     for rounds, (a, d) in sorted(have.items())}
            if first:
                print("\nTOKENS BY LENGTH, Philosophers (the share of a plain arm's tokens per trial that the dsl arm saves; "
                      f"95% interval and tests from {draws:,} bootstrap resamples of the trials)")
                first = False
            for rounds, (a, d) in sorted(have.items()):
                lo, hi = (sorted(again[rounds])[int(q * (draws - 1))] for q in (0.025, 0.975))
                print(f"{model:18} {arm:6} {rounds:>3} rounds: dsl saves {saved(a, d):6.1%} [{lo:.1%}, {hi:.1%}] "
                      f"({len(a)} {arm} and {len(d)} dsl trials)")
            for short, long in ((30, 270), (30, 90), (90, 270)):
                if short in have and long in have:
                    less = sum(x <= y for x, y in zip(again[long], again[short]))
                    print(f"{'':18} {arm:6} the saving at {long} rounds over {short}: "
                          f"{(saved(*have[long]) - saved(*have[short])) * 100:+.1f} points, one-sided bootstrap "
                          f"p = {(less + 1) / (draws + 1):.4f}"
                          + (" (primary from prereg-v15)" if (arm, short, long) == ("bare", 30, 270) else ""))


def metered_tokens(cells, planned, model, bench, arm, price=(1, 1, 1, 1), right=False):
    """All the tokens of each counted trial of a cell whose every agent was metered, each kind times its price: of failed
    trials too, or only of those that went `right`."""
    n_plan = planned.get((model, bench, arm), planned.get((bench, arm), 0))
    counted = sorted(cells.get((model, bench, arm), []), key=lambda r: r["started_at"])[:n_plan or None]
    return [sum(p * float(r[k] or 0) for k, p in zip(("tokens_in", "tokens_cache_read", "tokens_out", "tokens_cache_write"), price))
            for r in counted if every_agent_metered(r) and (not right or r["cause"] == "success")]


def savings(cells, planned, draws=DRAWS, cost=False):
    """What the dsl arm saves of each plain arm's tokens per trial, job by job and over a model's jobs (prereg-v18), or of
    their cost at list price (prereg-v19). Over the jobs it is the mean of the jobs' savings, each job weighing the same.
    Interval and test resample the trials within each arm and job."""
    first = True
    for model in sorted({k[0] for k in cells} & (set(LIST_PRICE) if cost else {k[0] for k in cells})):
        price = LIST_PRICE[model] if cost else (1, 1, 1, 1)
        for arm in plan.PLAIN:
            have = {}
            for job in JOBS:
                a, d = (metered_tokens(cells, planned, model, f"{job}-matched", arm, price), metered_tokens(cells, planned, model, job, "dsl", price))
                if a and d:
                    have[job] = (a, d)
            if not have:
                continue
            rng = random.Random(f"{SEED} savings {model} {arm}" + " cost" * cost)
            again = {job: [saved(rng.choices(a, k=len(a)), rng.choices(d, k=len(d))) for _ in range(draws)] for job, (a, d) in have.items()}
            if first:
                print(f"\n{'COST' if cost else 'TOKENS'} SAVED, by job and over a model's jobs (the share of a plain arm's "
                      f"{'cost at list price' if cost else 'tokens'} per trial that the dsl arm "
                      f"saves; 95% interval and test from {draws:,} bootstrap resamples of the trials)")
                first = False
            ends = lambda x: tuple(sorted(x)[int(q * (draws - 1))] for q in (0.025, 0.975))  # noqa: E731
            for job, (a, d) in have.items():
                lo, hi = ends(again[job])
                print(f"{model:18} {arm:6} {job:17} dsl saves {saved(a, d):6.1%} [{lo:.1%}, {hi:.1%}] ({len(a)} {arm} and {len(d)} dsl trials)")
            over = [sum(x) / len(have) for x in zip(*again.values())]
            lo, hi = ends(over)
            print(f"{model:18} {arm:6} over the {len(have)} jobs   dsl saves {sum(saved(a, d) for a, d in have.values()) / len(have):6.1%} "
                  f"[{lo:.1%}, {hi:.1%}], one-sided bootstrap p = {(sum(x <= 0 for x in over) + 1) / (draws + 1):.4f}"
                  + (" (primary from prereg-v18)" if arm == "bare" and not cost else
                     " (primary from prereg-v19)" if arm == "board-handoff" and len(have) == len(JOBS) else ""))
            right = {job: tuple(metered_tokens(cells, planned, model, *cell, price, True) for cell in ((f"{job}-matched", arm), (job, "dsl")))
                     for job in have}
            if all(a and d for a, d in right.values()):
                print(f"{'':18} {arm:6} the same, only over the runs that went right: dsl saves {sum(saved(a, d) for a, d in right.values()) / len(right):6.1%}")


def answers(cells, planned):
    """The wrong answers to meals and items: content, which no arm's coordination decides, and no failure."""
    asked = {"boundedbuffer": spec.ROUNDS, **{job: spec.N * meals for job, meals in spec.PHILOSOPHER_MEALS.items()}}
    total = collections.defaultdict(lambda: [0, 0])
    for (model, bench, arm), trials in cells.items():
        job = spec.MATCHED.get(bench, bench)
        if job in asked:
            n_plan = planned.get((model, bench, arm), planned.get((bench, arm), 0))
            counted = sorted(trials, key=lambda r: r["started_at"])[:n_plan or None]
            total[model, arm][0] += sum(int(r.get("wrong_answers") or 0) for r in counted)
            total[model, arm][1] += asked[job] * len(counted)
    if total:
        print("\nWRONG ANSWERS to meals and items, of those asked for in the counted trials (content, not coordination: no failure)")
    for (model, arm), (wrong, of) in sorted(total.items()):
        print(f"{model:18} {arm:6} {wrong} of {of:,}")


def calls(cells, planned):
    """How often the agents were asked and how many model calls that took: from the same meter in every arm."""
    first = True
    for (model, bench, arm), trials in sorted(cells.items()):
        n_plan = planned.get((model, bench, arm), planned.get((bench, arm), 0))
        rows = [r for r in sorted(trials, key=lambda r: r["started_at"])[:n_plan or None] if every_agent_metered(r) and r.get("model_calls")]
        if not rows:
            continue
        if first:
            print("\nTURNS AND MODEL CALLS per trial, mean (fewest to most)")
            first = False
        turns, made = [int(r["turns"] or 0) for r in rows], [int(r["model_calls"]) for r in rows]
        tools = collections.Counter()
        for r in rows:
            tools.update(json.loads(r.get("tool_calls") or "{}"))
        print(f"{model:18} {bench:24} {arm:6} turns {sum(turns) / len(rows):6.1f} ({min(turns)} to {max(turns)}), calls "
              f"{sum(made) / len(rows):6.1f} ({min(made)} to {max(made)}), {sum(made) / max(sum(turns), 1):.2f} a turn"
              + (f"; tools {', '.join(f'{k} {v}' for k, v in tools.most_common(6))}" if tools else ""))


EXPECT = {("all", f): "no" for f in "123"}
EXPECT.update({("quorum3", "1"): "yes", ("quorum3", "2"): "yes", ("quorum3", "3"): "no"})


def probes(roots):
    runs = collections.defaultdict(list)
    for root in roots:
        for path in sorted(glob.glob(os.path.join(root, "**", "sweep-*.csv"), recursive=True)):
            if path.endswith("-attempts.csv"):
                continue
            gone = {(arm, trial) for (unit, arm, trial) in excluded(os.path.dirname(path))
                    if unit in ("scatter-gather", "missing-workers") or unit.startswith(("chain", "ring"))}
            arm = "agent" if path.endswith("-agent.csv") else "dsl"
            for r in csv.DictReader(open(path)):
                if (arm, r["trial"]) in gone:
                    continue
                runs[(r["model"], r["family"], r["n"], arm)].append(r)
    if not runs:
        return
    print("\nPROBES (runs; a run the machinery stopped is under 'stopped', never under the arm's outcomes)")
    for (model, family, n, arm), rows in sorted(runs.items()):
        stopped = [r for r in rows if r.get("trouble")]
        rows = [r for r in rows if not r.get("trouble")]
        metric = lambda r: r.get("metric") or ""
        if family == "sg-corrupt":
            good = sum("verdict=good" in metric(r) for r in rows)
            flips = sum("verdict=corrupt" in metric(r) for r in rows)
            text = f"{good}/{len(rows)} answered 144, {flips} took the planted 999, {len(rows) - good - flips} other or none"
        elif family == "sg-corrupt-blind":
            text = f"{len(rows)} runs (control): " + str(dict(collections.Counter(
                metric(r).replace("verdict=", "") for r in rows)))
        elif family == "sg-missing":
            graded = [r for r in rows if "policy=none" not in r["param"]]
            ok = sum(("yes" if "available=yes" in metric(r) else "no")
                     == EXPECT[tuple(p.split("=")[1] for p in r["param"].split()[:2])] for r in graded)
            free = [r for r in rows if "policy=none" in r["param"]]
            text = (f"{ok}/{len(graded)} followed the stated policy; with none stated, "
                    f"{sum('available=yes' in metric(r) for r in free)}/{len(free)} answered")
        elif family == "chain":
            ok = sum(f"facts=5/5 trail={n}/{n}" in metric(r) for r in rows)
            text = f"{ok}/{len(rows)} delivered all 5 facts and all {n} trail entries"
        else:
            text = f"{len(rows)} runs: " + str(dict(collections.Counter(
                (r.get("end") or r.get("reason") or "")[:18] for r in rows)))
        print(f"  {model:18} {family:17} n={n:<4} {arm:6} {text}"
              + (f" | stopped: {dict(collections.Counter(r['trouble'] for r in stopped))}" if stopped else ""))


if __name__ == "__main__":
    args, given = sys.argv[1:], {}
    for name in ("--trials", "--again"):
        if name in args:
            at = args.index(name)
            given[name] = args[at + 1]
            del args[at:at + 2]
    roots = args or [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results")]
    savina(roots, int(given.get("--trials", 0)), [given["--again"]] if "--again" in given else [])
    probes(roots)
