# Three ways to run the same model on office work

18 tasks from a public benchmark we did not write, three setups, always on the same model:

| Setup | What it is |
|---|---|
| `agent` | Claude Code working alone. Its two tools for starting other agents are off. |
| `workflow` | Claude Code, told to use a workflow. It writes a script and Claude Code runs the agents. |
| `omar` | OMAR, told to use a workflow. Its assistant writes an OMAR program and OMAR runs the agents. |

Nobody wrote a plan for `workflow` or `omar`. The model plans each task itself, in every run, and decides whether to split
the work at all. One agent is a valid workflow.

OMAR is its main branch of December 27, 2026 (`c48f879`) with our two open pull requests, 712 and 714. Both only change
how OMAR works with Codex, so here it behaves like its main branch. The Dockerfile builds it from public code.

We work on OMAR. This plan was public, at tag `prereg-wfa`, before the first counted run.

## The tasks

All 18 operations tasks of [WorkflowArena](https://arxiv.org/abs/2611.12856) (version `1232e95`): a weekly payment run,
new starters, a complaint inbox, an audit request, and so on. Each comes with about 80 policy files, some of them out of
date, and an auditor who checks the result and how it was reached.

We took this part of the benchmark, and all of it, because code scores every task (no model does), the tasks were
written for the benchmark, and they are small enough to repeat.

## The same for all three

- The model, medium effort (its default) and Claude Code 2.1.355, for every agent. A settings file that agents cannot
  change holds them to it.
- The benchmark's own container and instruction, 2 CPUs, 4 GB of memory, and 4 hours.
- One message, then no help, except for OMAR's own error messages (below). No web: the answers are public, so a container reaches the model's server and nothing else.
- The benchmark's own scorer, run on a machine that never runs an agent.

After the benchmark's instruction, the message ends with:

- All three: "I cannot answer questions, and nobody is at this computer to do a step by hand."
- `workflow` and `omar`: "Use a workflow for this task. You decide whether to split the work and into how many agents; one
  is fine."
- `omar`: "I will deploy the workflow you propose as it is." OMAR waits for a person to press deploy. A script presses it,
  again if a run failed, but never after one has finished.

If OMAR refuses to start a plan, only the person sees why. The script then sends OMAR's error back to it, word for word.
Claude Code gives its model such errors by itself.

We changed three things. Claude Code stops a background workflow after 10 idle minutes when nobody is at the keyboard; we
turned that off. OMAR starts its workers without session files; we turned them on, to count their tokens. OMAR's prompt
links to its language reference on GitHub, which the closed network blocks; the link now leads to a copy in the container.

## What we report

1. **Tasks solved**, by the benchmark's own rule. This is the main result.
2. The benchmark's score from 0 to 100. A task nobody touched already scores 7 on average.
3. Tokens, dollars at list price, and minutes. Planning counts too. OMAR's time leaves out the last minute, in which our
   script makes sure that OMAR is done.
4. Every failure, and every run that did not go as planned: no workflow started, a plan that was refused or failed, other
   model settings, the same thing done or asked twice. In our test runs with Haiku, OMAR's assistant sometimes did steps
   of the task while it was still planning, and the workflow then did them again.

Each run logs its workflows, the plan the model wrote, and what every agent used. We count tokens from the agents' session
files and compare them with the product's own count.

## How we run it

Two models, each reported on its own: Claude Haiku 5.5 and Claude Opus 5.6.

A round is every task once in every setup: 54 runs, in a mixed order fixed by `batch.py`. Each model gets three rounds. We
stop on January 3, 2027 at 00:00 UTC, and only whole rounds count.

Every run in them counts, also one that crashes or runs out of time. We repeat a run only when our own code broke or the
model's server turned an agent away, whatever the run had reached. After the first counted run, nothing changes about
OMAR, the setups or the instructions.

`report.py` makes the tables. We say that two setups differ only if the 95% interval of their difference leaves out zero.

First came a pilot that does not count: tasks 001, 007 and 013, once in every setup, on December 27, 2026. We used the same
three for all other test runs, so the other 15 tasks are also reported on their own. The tests led to three changes in
how the setups run, all made before the first counted run:

- The message now says that nobody can do a step by hand. OMAR had planned a step for a person, and waited.
- Claude Code reads its sign-in from a file. Before, OMAR could not see it and told its assistant that Claude was signed out.
- Our script broke when it pressed deploy before OMAR was ready. It now waits and presses it again.

`smoke/` is a small payment job of our own. It shows whether both products really start their workflows, and whether
anything is paid twice.

## Run it

```sh
git clone --filter=blob:none --no-checkout https://github.com/Einsia/WorkflowArena bench && cd bench
git sparse-checkout set --no-cone '/benchmark/tasks/WFA-OPS-*/' && git checkout 1232e957728e45adb3d2e7d2c45768950cd68333 && cd ..
export CLAUDE_CODE_OAUTH_TOKEN=...                          # from `claude setup-token`
python3 batch.py claude-haiku-5-5 3 0 1 runs/haiku          # model, rounds, this machine's share, machines, folder
sudo python3 score.py <evaluation/tasks of the benchmark> runs/haiku   # on a machine that never runs an agent
python3 report.py runs/haiku
```
