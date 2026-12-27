"""The trial plan from PREREGISTRATION.md, read by run/schedule.py.

A unit is what one trial of one sweep runs, in one arm. `trials` is how many
the pre-registration asks for; `agents` the most agents a trial keeps alive at
once (what decides the machine it needs); `steps` and `calls` the sequential
agent turns and all agent turns one trial takes, read off its protocol;
`timeout` is the same in both arms.
"""
from collections import namedtuple

Unit = namedtuple("Unit", "name arm trials agents steps calls timeout argv")

PROBE_DSL = "probes/dsl/dsl_sweep.py"
PROBE_DSL41 = "probes/dsl/dsl41_sweep.py"
PROBE_AGENT = "probes/sweep.py"
SAVINA = "savina/sweep.py"

# One scatter-gather trial runs every corruption level: 5 with 5 workers, 9
# with 9, and the 9 levels of the blind control.
SG_RUNS = [(5, 5), (9, 9), (9, 9)]  # (workers, levels)
SG_AGENT = (sum(lv * (n + 1) for n, lv in SG_RUNS), sum(lv * 2 * n for n, lv in SG_RUNS))
SG_DSL = (sum(lv * 2 for n, lv in SG_RUNS), sum(lv * (n + 1) for n, lv in SG_RUNS))
# One missing-workers trial runs all 7 policy and failure settings, 5 workers.
MISSING_AGENT, MISSING_DSL = (7 * 5, 7 * 8), (7 * 2, 7 * 5)
# Fewest deliveries a correct agent-arm Savina run needs (savina/spec.py):
# Philosophers 5 seeds + 30 meals x (hungry, eat, done); Banking 1 seed +
# 24 approved x 3 + 6 refused x 2 + 5 balance reports x 2.
PHIL_AGENT, BANK_AGENT = 5 + 30 * 3, 1 + 24 * 3 + 6 * 2 + 5 * 2
# BoundedBuffer: 5 seeds + 30 items x (put, stored, take, done). DSL: 30 items
# made and 30 answered, two consumers working at once.
BUFFER_AGENT, BUFFER_DSL = 5 + 30 * 4, (30, 60)
# DSL arbitrator: at most 2 of 5 philosophers eat at once, so 30 meals take 15 rounds.
PHIL_DSL_ROUNDS = 15
# Philosophers-90: the same at 18 meals each. Philosophers-270: at 54 (prereg-v15).
PHIL90_AGENT, PHIL90_DSL = 5 + 90 * 3, (45, 90)
PHIL270_DSL = (135, 270)
# The matched jobs (savina/spec.py, `MATCHED`). Philosophers: 5 seeds + 5 'hungry' + each meal's (eat, done).
# BoundedBuffer: 5 seeds + 5 'ready' + each item's (make, put, take, done). Banking: 1 seed + each transfer's
# question and answer.
MATCHED_PHIL, MATCHED_PHIL90, MATCHED_BUFFER, MATCHED_BANK = 10 + 30 * 2, 10 + 90 * 2, 10 + 30 * 4, 1 + 30 * 2
MATCHED_PHIL270 = 10 + 270 * 2
PLAIN = ("bare", "remind", "board-named", "board-handoff")  # the arms whose agents are plain sessions
# prereg-v19: the trials an arm of these jobs in a run with a message board. More of the short jobs on the model whose agents
# fail at times, since a small difference in failures needs them; fewer on the one whose trials hardly vary.
BOARD_TRIALS = {**{("gpt-6-luna", job): 120 for job in ("banking", "boundedbuffer", "philosophers")},
                **{("gpt-6.1-sol", job): 50 for job in ("banking", "boundedbuffer", "philosophers")},
                ("gpt-6.1-sol", "philosophers-90"): 20, ("gpt-6.1-sol", "philosophers-270"): 10}
# prereg-v15: Philosophers at 30, 90 and 270 rounds, this many trials an arm at each length (`--trials`).
LENGTH_TRIALS = 20
LENGTHS = {30: ("philosophers", "philosophers-matched"), 90: ("philosophers-90", "philosophers-90-matched"),
           270: ("philosophers-270", "philosophers-270-matched")}  # rounds: the dsl arm's job, the plain arms'


def units():
    out = []

    def pair(name, trials, agents_dsl, agent_cost, dsl_cost, timeout, agent_argv, dsl_argv,
             agents_agent=None):
        out.append(Unit(name, "agent", trials, agents_agent or agents_dsl, *agent_cost, timeout, agent_argv))
        out.append(Unit(name, "dsl", trials, agents_dsl, *dsl_cost, timeout, dsl_argv))

    pair("scatter-gather", 5, 10, SG_AGENT, SG_DSL, 900,
         [PROBE_AGENT, "--only", "sg"], [PROBE_DSL, "--families", "sg,sg-blind"])
    for n, trials, timeout in ((20, 30, 900), (50, 30, 1800), (100, 40, 2400)):
        pair(f"chain-{n}", trials, min(n, 50), (n, n), (n, n), timeout,
             [PROBE_AGENT, "--only", "chain", "--chain-ns", str(n)],
             [PROBE_DSL, "--families", "chain", "--chain-ns", str(n)], agents_agent=6)
    for n, timeout in ((10, 900), (25, 1800), (40, 3600)):
        pair(f"ring-{n}", 14, n, (2 * n, 2 * n), (2 * n, 2 * n), timeout,
             [PROBE_AGENT, "--only", "ring", "--ring-ns", str(n)],
             [PROBE_DSL41, "--families", "ring-judged", "--ring-ns", str(n)], agents_agent=6)
        out.append(Unit(f"ring-{n}-nostop", "dsl", 10, n, 2 * n, 2 * n, timeout,
                        [PROBE_DSL41, "--families", "ring-bounded", "--ring-ns", str(n)]))
    pair("missing-workers", 15, 6, MISSING_AGENT, MISSING_DSL, 900,
         [PROBE_AGENT, "--only", "sg-missing"], [PROBE_DSL41, "--families", "sg-missing"])
    pair("philosophers", 60, 6, (PHIL_AGENT, PHIL_AGENT), (PHIL_DSL_ROUNDS, 30), 7200,
         [SAVINA, "--bench", "philosophers", "--arm", "agent"],
         [SAVINA, "--bench", "philosophers", "--arm", "dsl"])
    pair("banking", 60, 6, (BANK_AGENT, BANK_AGENT), (30, 30), 7200,
         [SAVINA, "--bench", "banking", "--arm", "agent"],
         [SAVINA, "--bench", "banking", "--arm", "dsl"])
    pair("philosophers-90", 30, 6, (PHIL90_AGENT, PHIL90_AGENT), PHIL90_DSL, 14400,
         [SAVINA, "--bench", "philosophers-90", "--arm", "agent"],
         [SAVINA, "--bench", "philosophers-90", "--arm", "dsl"])
    pair("boundedbuffer", 60, 6, (BUFFER_AGENT, BUFFER_AGENT), BUFFER_DSL, 7200,
         [SAVINA, "--bench", "boundedbuffer", "--arm", "agent"],
         [SAVINA, "--bench", "boundedbuffer", "--arm", "dsl"])
    # No arm whose agents coordinate runs this job in its earlier protocol: only the matched job is run at 270 rounds.
    out.append(Unit("philosophers-270", "dsl", LENGTH_TRIALS, 6, *PHIL270_DSL, 28800,
                    [SAVINA, "--bench", "philosophers-270", "--arm", "dsl"]))
    return out


def bare(arm="bare"):
    """The plain arms, where each agent is a plain session: `bare`, and `remind`,
    which is the bare arm with a node's protocol repeated after every later
    message. Run by `--arms bare,remind,dsl`, beside the dsl arm. In
    `board-handoff` and `board-named` the sessions share one message board
    (savina/board.py, prereg-v19).

    Each runs the jobs in the protocol the dsl arm's coordinator follows: the
    matched jobs, each set against the dsl arm of the job it is a variant of
    (savina/spec.py, `MATCHED`). The bare arm also runs the earlier tags' protocols,
    in fewer trials."""
    jobs = [("banking-matched", 60, MATCHED_BANK, 7200), ("philosophers-matched", 60, MATCHED_PHIL, 7200),
            ("boundedbuffer-matched", 60, MATCHED_BUFFER, 7200), ("philosophers-90-matched", 30, MATCHED_PHIL90, 14400),
            ("philosophers-270-matched", LENGTH_TRIALS, MATCHED_PHIL270, 28800)]
    if arm == "bare":
        jobs += [("banking", 20, BANK_AGENT, 7200), ("philosophers", 20, PHIL_AGENT, 7200),
                 ("boundedbuffer", 20, BUFFER_AGENT, 7200), ("philosophers-90", 10, PHIL90_AGENT, 14400)]
    return [Unit(name, arm, trials, 6, cost, cost, timeout, [SAVINA, "--bench", name, "--arm", arm])
            for name, trials, cost, timeout in jobs]


def totals(selected=None):
    out = {}
    for u in selected or units():
        t = out.setdefault(u.arm, [0, 0, 0])
        t[0] += u.trials
        t[1] += u.trials * u.steps
        t[2] += u.trials * u.calls
    return out
