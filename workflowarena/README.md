# Three ways to run the same model on office work

This is our second run. The first one's plan is at tag `prereg-wfa`. Since then OMAR changed, so we test it again, next to
the OMAR of the first run.

18 tasks from a public benchmark we did not write, and these setups, always on the same model:

| Setup | What it is |
|---|---|
| `agent` | Claude Code working alone. Its two tools for starting other agents are off. |
| `workflow` | Claude Code, told to use a workflow. It writes a script and Claude Code runs the agents. |
| `omar` | OMAR, told to use a workflow. Its assistant writes an OMAR program and OMAR runs the agents. |
| `omar-before` | The same with the OMAR of the first run. Only with Haiku. |

Nobody wrote a plan for `workflow` or OMAR. The model plans each task itself, in every run, and decides whether to split
the work at all. One agent is a valid workflow.

`omar` is OMAR's main branch of December 30, 2026 (`e58aea1`) with 12 changes of ours, most of them to use fewer tokens.
They are in `omar.patch`. Three are in OMAR by now (pull requests 747, 749 and 751), and we are proposing the others.
`omar-before` is the main branch of December 27 (`c48f879`) with pull requests 712 and 714. The Dockerfile builds both from
public code.

We work on OMAR. This plan was public, at tag `prereg-wfa-2`, before this run's first counted run.

**What we had seen before.** We made the changes after the first run's results with Haiku. With Opus we had only looked at
what the runs cost, not at how good they were. While we worked on the changes, we tested them on tasks 001, 007 and 013
and on 14 small jobs of our own. We never ran them on the other 15 tasks.

## The tasks

All 18 operations tasks of [WorkflowArena](https://arxiv.org/abs/2611.12856) (version `1232e95`): a weekly payment run,
new starters, a complaint inbox, an audit request, and so on. Each comes with about 80 policy files, some of them out of
date, and an auditor who checks the result and how it was reached.

We took this part of the benchmark, and all of it, because code scores every task (no model does), the tasks were
written for the benchmark, and they are small enough to repeat.

## The same for all

- The model, medium effort (its default) and Claude Code 2.1.355, for every agent. A settings file that agents cannot
  change holds them to it.
- The benchmark's own container and instruction, 2 CPUs, 4 GB of memory, and 4 hours.
- One message, then no help, except for OMAR's own error messages (below). No web: the answers are public, so a container
  reaches the model's server and nothing else.
- The benchmark's own scorer, run on a machine that never runs an agent.

After the benchmark's instruction, the message ends with:

- All: "I cannot answer questions, and nobody is at this computer to do a step by hand."
- `workflow`, `omar` and `omar-before`: "Use a workflow for this task. You decide whether to split the work and into how
  many agents; one is fine."
- `omar` and `omar-before`: "I will deploy the workflow you propose as it is." OMAR waits for a person to press deploy. A
  script presses it, again if a run failed, but never after one has finished.

If OMAR refuses to start a plan, only the person sees why. The script then sends OMAR's error back to it, word for word.
Claude Code gives its model such errors by itself.

We changed three things. Claude Code stops a background workflow after 10 idle minutes when nobody is at the keyboard; we
turned that off. OMAR starts its workers without session files; we turned them on, to count their tokens. OMAR's prompt
links to its language reference on GitHub, which the closed network blocks; the link now leads to a copy in the container.

## What we report

1. **Is OMAR still as good as before?** With Haiku, on the 15 tasks we never used, `omar` minus `omar-before` in the
   benchmark's score from 0 to 100. The test is passed if the 95% interval leaves out a loss of 5 points or more. If it
   isn't passed, we say so.
2. **What does OMAR cost next to Claude Code's workflow and next to one agent?** Tokens and dollars at list price, for the
   same tasks.
3. Tasks solved, by the benchmark's own rule, and the score. A task nobody touched already scores 7 on average.
4. Tokens, dollars at list price, and minutes. Planning counts too. OMAR's time leaves out the last minute, in which our
   script makes sure that OMAR is done. Claude Code's leaves out waiting for a wake-up call that its agent set itself.
5. Every failure, and every run that did not go as planned: no workflow started, a plan that was refused or failed, other
   model settings, the same thing done or asked twice. In our test runs with Haiku, OMAR's assistant sometimes did steps
   of the task while it was still planning, and the workflow then did them again.

Each run logs its workflows, the plan the model wrote, and what every agent used. We count tokens from the agents' session
files and compare them with the product's own count.

## How we run it

Two models, each reported on its own: Claude Haiku 5.5 and Claude Opus 5.6.

A round is every task once in every setup, in a mixed order fixed by `batch.py`. Haiku gets 12 rounds of 72 runs, because the
same task's score swings by about 14 points from run to run. Opus gets 3 rounds of 54. We stop on January 4, 2027 at 00:00
UTC, and only whole rounds count.

Every run in them counts, also one that crashes or runs out of time. We repeat a run only when our own code broke or the
model's server turned an agent away, whatever the run had reached. After the first counted run, nothing changes about
OMAR, the setups or the instructions.

`report.py` makes the tables and the test. We say that two setups differ only if the 95% interval of their difference
leaves out zero.

`smoke/` is a small payment job of our own. It shows whether both products really start their workflows, and whether
anything is paid twice.

## Run it

```sh
git clone --filter=blob:none --no-checkout https://github.com/Einsia/WorkflowArena bench && cd bench
git sparse-checkout set --no-cone '/benchmark/tasks/WFA-OPS-*/' && git checkout 1232e957728e45adb3d2e7d2c45768950cd68333 && cd ..
export CLAUDE_CODE_OAUTH_TOKEN=...                          # from `claude setup-token`
python3 batch.py claude-haiku-5-5 12 0 1 runs/haiku         # model, rounds, this machine's share, machines, folder
sudo python3 score.py <evaluation/tasks of the benchmark> runs/haiku   # on a machine that never runs an agent
python3 report.py runs/haiku
```
