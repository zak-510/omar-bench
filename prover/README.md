# The prover, run two ways

**When several agents work through a fixed workflow, what does it cost to let a
model do the coordinating instead of a program?**

A second study in this repository, apart from the Savina benchmarks and their
[pre-registration](../PREREGISTRATION.md). These are its rules, fixed under the
tag `prover-v1` before its first counted run.

## What is compared

The [Agent Management Science](https://agent-sciences.org/blog/ams/) authors
publish a "simplified teaching version" of their prover as a written workflow
([agent-sciences/systems](https://github.com/agent-sciences/systems/tree/79e1c34a69dd0d17d63543fe8b031bc8c91c06d3/prover),
pinned at `79e1c34`): three agents explore a problem apart, a team of four
works two rounds, a fresh agent writes the result up, and an outside judge
accepts it or sends it back once.

Both sides run that workflow on the same problems. They differ in who
coordinates it:

| Side | Who coordinates |
|---|---|
| `prompt` | A model. One Codex session is given the authors' README under the request that README gives for running it, and runs the workflow as it describes: it starts the agents of each step and passes the work between them. |
| `omar` | A program. The same steps and texts, rendered from the authors' `system.json` by `build.py` as an OMAR program. The runtime starts the agents and passes the work on. No model coordinates. |

Their published results (35% to 78% of problems solved) came from a larger
system, not from this workflow. Nothing here repeats or tests them.

## The same on both sides

- **Model:** `gpt-6.1-sol` at medium reasoning effort for every agent (the
  effort of the AMS study), in Codex CLI 0.162.0, set in one Codex
  configuration file that both sides use.
- **Input:** the problem statement as MathArena gives it, and nothing else.
- **Tools:** a shell with Python 3, sympy, numpy, scipy, networkx and mpmath.
  Codex's web search is off, and a firewall leaves the agents no route except
  to the model provider's addresses (`lockdown.sh`). For that reason the
  authors' README is pasted into the `prompt` side's session, not fetched
  from its address.
- **Limits:** the workflow's own single retry, and two hours a run.
- **Machine:** 8 GiB, one run at a time. A problem's two runs follow each
  other on the same machine, and a pass may be split over several machines.
  A run's records, and any file it left elsewhere, are moved out of the next
  run's reach.
- **Versions:** OMAR and the rest as pinned in `versions.env`.

## Problems and order

The 23 ArXivMath problems the AMS authors report: nine from MathArena's
September 2026 set (1, 9, 12, 25, 30, 37, 41, 43, 48) and fourteen from
October's (11, 13, 15, 22, 24, 28, 29, 33, 38, 39, 40, 41, 42, 45). The
statements and the authors' two files are pinned by checksum
(`inputs.sha256`). The papers' answers are never on a machine that runs
agents.

A pass runs every problem once on each side. The order of the problems and
the side that goes first are shuffled with a fixed seed (`build.py`).

Three of the September problems (30, 37, 43) were run in pilots before these
rules. Those runs are not counted, and the program's texts have not changed
since.

## What is recorded

- **Tokens:** every model call of every agent, read from Codex's own session
  records: uncached input, cached input and output. The runner keeps every
  record whole (`run.sh`).
- **Calls with no count:** OMAR ends an agent's turn the moment its work is
  handed in, which is sometimes before Codex has received the token count of
  the call that wrote it. Such a call is still visible in the record. It is
  counted at an estimate fitted on the calls that do have counts
  (`table.py`), and every result is also given without these calls.
- **Solved**, by the AMS authors' rule: the run ended on a proof its judge
  accepted, and its answer is the paper's. The verdict is read by code. The
  answer is graded by hand, with the side hidden and the runs in a shuffled
  order, and every answer is published with its grade. A final message that
  does not carry exactly one of the two verdict words is read by hand on the
  same sheet.
- **Also:** wrong answers accepted, runs with no accepted proof, runs that
  reached the time limit, model calls, time, and how many agents the `prompt`
  side's session started.

## Runs that do not count

A run is set aside only for a cause that is not its side's own doing. This is
decided by code (`scan.py`) from the run's records, never from its result.
Such a run is listed and run again, three times at most:

- the provider was limiting use or failing;
- an agent ran on another model or effort;
- the web setting or the firewall was not in force, or an agent used `sudo`;
- no model call of the run was recorded, or an agent's record was not kept.

A run that stalls, fails inside OMAR or Codex, reaches the time limit or ends
without a verdict counts, with its tokens.

## Analysis

The first pass is the primary result. Later passes are reported the same way.

- **Primary:** for each problem, all the tokens it took on the `prompt` side
  divided by all it took on the `omar` side. Reported as the geometric mean
  over the problems, with a one-sided exact sign test that the `prompt` side
  takes more. The same is given for uncached input, cached input and output
  tokens, which are priced apart, and for the cost at the provider's list
  prices.
- **Secondary:** problems solved on each side, with an exact McNemar test, and
  wrong answers accepted. Twenty-three problems cannot show that two sides
  solve equally often, and no such claim is made.

## Running it

A pass can be paused between runs and goes on later from where it stopped. No
run starts after 2026-12-12 00:00 UTC.

```
python3 prover/build.py       # off the run machine: programs, prompts, the order; answers kept outside
bash prover/lockdown.sh on    # on the run machine: Codex settings, Python libraries, firewall
bash prover/run.sh stub       # every program with stub agents, no model
bash prover/run.sh 1          # the first pass
python3 prover/table.py DIR   # the tables, from the runs' records
```

## Changes since the tag

- 2026-12-08: how a pass is paused (`run.sh`, "Running it"). Nothing that is
  run, recorded, counted or analysed changed.
