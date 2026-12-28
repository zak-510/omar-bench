# Pre-registration: coordination reliability

Frozen at tag `prereg-v1` on 2026-11-21 and amended by tag since. The current
tag is `prereg-v19`, OMAR against two shared message boards, and the next
section describes it; `prereg-v19-again` and `prereg-v19-again-2` repeat the
runs that two faults of our board spoiled. After it comes `prereg-v18`, the final run, described on its own;
`prereg-v18-opus56` puts Opus 5.6 in place of Opus 5.5 in it and adds a second
count of failures.
The sections after them are how the study got there: where they differ from
the final run's, the final run's hold. Every change and its reason is in
[CHANGES.md](CHANGES.md); `prereg-v13` was tagged and not run.
No counted run starts before its tag. Pilot runs are kept in `results/pilot/`
and never count.

This file was shortened at `prereg-v11`. Where it and the text frozen at
`prereg-v10` differ on a rule that CHANGES.md does not name, the frozen text
holds (`git show prereg-v10:PREREGISTRATION.md`).

## OMAR against two shared message boards (`prereg-v19`)

A new comparison. It neither replaces nor repairs the final run, whose results
stand as registered.

**Question.** How does OMAR compare with agents that share one message board:
the usual kind, and the best we could build? In the final run the agents sent
each other messages, one at a time, through a coordinator. That run's OMAR also
carried a larger patch of ours; this one is OMAR's main branch with two open
pull requests.

**Arms.**

| Arm | Who says who goes next | What an agent is told |
|---|---|---|
| `dsl` | an OMAR program | each task in full, every time |
| `board-named` | one agent, the coordinator | its job and the rules once; then, when it is called, every new post |
| `board-handoff` | whoever has just done its part | its job and the rules once; then, when it is called, the call and the last state of the job |

- `board-named` is the usual kind: every agent reads every post, and a
  coordinator hands out the work. Its rules are those of the final run's plain
  agents, with posts in place of messages and without their opening round,
  which only costs turns. We did not tune them for the smaller model.
- `board-handoff` is the strongest board we could build; there may be a
  stronger one. No turn is spent on coordinating: an agent does its piece of
  the job, posts the new state of the job and calls whoever goes next. That is
  one turn for each piece of work (a meal, a transfer, an item made or
  answered), as many as OMAR uses. We rewrote its rules until we found no more
  mistakes of the smaller model that we could trace to their wording, in about
  270 uncounted trials.

Two limits keep this a comparison of who coordinates. The agents write the
state themselves: if code kept it, that would be a coordinator in code, as OMAR
is. And no arm does several pieces of work in one turn. That would save tokens
in any of them, OMAR's programs too. The one exception favours the board: in
Banking an account settles its own transfers in a row in one post.

Two weaker boards we tried are in the code and are not run.

**How a board runs** (`savina/board.py`). An agent is called when a post names
it. One agent has the turn at a time, so two never act on the same state. That
spares the boards mistakes and makes them slower, so times are not compared. A
post that names nobody calls everybody in `board-named`, and nobody in
`board-handoff`. If nobody is left to call and the job is not finished, the
board says so and calls the agents one after the other until one goes on, up to
five times a run. As in the final run, a call that fails before the model
answers is made once more, and a run is cut after 300 to 2,200 turns, depending
on the job.

**OMAR** is its main branch at `c48f879` (2026-12-27) with our pull requests
712 and 714, which are public and not merged at the time of this tag.
`infra/omar-prs-712-714.patch` is their code and nothing else. Both concern
Codex: an agent's reply finishes its task, and a slow account check at startup
is tried again. The programs OMAR runs are the final run's, unchanged.

**The same as in the final run:** how agents run and are measured, their
tools, the Codex version, the machines, the jobs, the checker, the time limits
and the parity check.

**A trial is right** when its job was finished by the rules: every meal eaten
once with both forks held, every transfer settled in order and correctly, every
item answered once and never more than three in the buffer. A wrong sum is
content, not coordination: the report counts those apart. Posts are read by the
rules of the final run's second count, so a slip of form that the other agents
understood is no failure. A form we did not foresee can still be missed, which
would count against a board. We read every failed trial for that, and will name
any that our reading got wrong.

**Models and trials.** Trials are per arm and job. No Claude model: what makes
an agent's reply finish its task exists for Codex only.

| | Banking, BoundedBuffer, Philosophers (30 rounds) | Philosophers, 90 rounds | Philosophers, 270 rounds | All |
|---|---|---|---|---|
| `gpt-6-luna` | 120 each | 30 | 20 | 1,230 |
| `gpt-6.1-sol` | 50 each | 20 | 10 | 540 |

The smaller model gets more short jobs, since a small difference in failures
shows only in many trials. If OMAR never fails, the test finds a board that
fails 2% of its runs there with a chance of 85%, and one that fails 5% on
`gpt-6.1-sol` with 87%.

**Tests.** Each model on its own, alpha = 0.05, by the final run's methods. We
take the same three measures against each board:

1. *Failures* over the three 30-round jobs together: does the board fail more
   often than OMAR? One-sided, with the 95% interval of the difference.
2. *Tokens* per trial: the share that OMAR saves, as the mean over the five
   jobs. One-sided for more than zero, with its 95% interval.
3. *Cost* per trial at list price: the same.

The three against `board-handoff`, the stronger board, are primary. The three
against `board-named`, each job by itself and the saving by length are
secondary. We report all of them, whatever they show; no p-value is adjusted
for the number of tests. Failed trials count with all they used, and the saving
over the right trials alone stands beside it. If the interval of the difference
in failures ends below 5 points, we say that the board does as well as OMAR to
within 5 points. If the interval of a saving holds zero, we claim no saving
there, and if it lies below zero, we say that the board uses less.

List prices on 2026-12-27, for a million tokens of input, cached input and
output: `gpt-6.1-sol` $2.00, $0.10 and $10.00; `gpt-6-luna` $0.10, $0.01 and
$0.50. Codex reports no cache writes, so none are priced.

**Seen before this tag:** all results of the final run, and uncounted trials.
With its final rules `board-handoff` got 29 of 30 jobs of 30 rounds right on
`gpt-6-luna`. `board-named` got 4 of 9, before its agents were told their node
numbers. On `gpt-6.1-sol` every trial of both was right.

**What we expect.** Against `board-named` OMAR saves about a third of the
tokens. Against `board-handoff` it saves none: in the uncounted trials the two
used about as many, and in Banking OMAR used 15% more. At list price OMAR cost
15% to 20% less over the five jobs, because its agents write less. On
`gpt-6-luna` a few runs in a hundred go wrong with `board-handoff` and hardly
any with OMAR. On `gpt-6.1-sol` no arm fails often enough to tell them apart.

**After this tag** nothing changes. Every trial is published, whatever it
shows.

**Run** on two 8 GiB machines, one a model, until 2027-01-03 00:00 UTC.

**Runs made again (`prereg-v19-again` and `prereg-v19-again-2`, written while
the run was going).** Our board had two faults. It is to call its agents again
when nobody is left to call, but did so only once something had been posted, so
a `board-named` run ended after one turn if its coordinator answered with a
wait. And in `board-handoff` it could take an '@' in a list of the state, as in
'free: @4, @5', for a call, and called that agent for nothing, once until the
turn limit. When the run is over, each run with either fault is made once more
with it fixed, however it came out, on the same model, job and machine. We
report both counts, and quote the one with the new runs in their place, which
is this plan as written.

## The final run (`prereg-v18`)

**Claim.** When a program coordinates agents instead of the agents doing it
themselves, the same job takes fewer tokens and fails less often, with the
same model.

**Arms.** Every job runs three ways:

| Arm | Who coordinates | What an agent is told |
|---|---|---|
| `dsl` | an OMAR program | each task in full, every time |
| `bare` | the agents, one of them as coordinator | its job and protocol once, then each message |
| `remind` | the same | the same, with its protocol repeated after every message |

The plain arms (`bare`, `remind`) follow the protocol the program follows, in
as few messages as it allows (the *matched* jobs, below).

**The same in every arm:** the model, its CLI and version, the machine, the
job text, an empty folder to start in, the time limit and the scoring. From
this tag also:

- *How an agent runs.* Each is one process of the CLI that stays open for the
  whole run and is spoken to over the CLI's own machine protocol, a turn for
  each task or message. OMAR's runner does this with its agents, and
  `savina/bare_agents.py` now does it with the plain ones.
- *What it is started with.* The same tools switched off, no permission
  prompts.
- *How it is measured.* One meter in front of both CLIs (`run/tap.py`) records
  every model call of every agent, in all three arms.

**Parity check.** Before a counted run starts on a machine, `run/parity.py`
compares trials of the three arms: what their agents are started with, the
tools they are offered, the size of a first request, model calls a turn, and
what each turn adds to a conversation. Whatever differs needs a reason written
in that file, or the scheduler refuses to start. The reasons given are OMAR's
own tools, instructions and hook, which count against OMAR, and two waiting
tools that stay off in the plain arms because a session that waits holds the
run still.

**OMAR** is its main branch at `77ceb8e` (2026-12-21) with
`infra/omar-reply-hand-in.patch`, which is not part of OMAR at the time of this
tag. OMAR has an agent hand a task in by calling a tool, and Codex calls its
model once more after any tool call. In the Codex runs under `prereg-v16` that
second call came back empty and took 45% to 49% of OMAR's tokens. With the
patch the agent's reply hands the task in; OMAR checks it as before and sends
a refused one back. The patch was written after those results were seen and
was tried on these jobs. Results are reported as this version's.

**Models, jobs and trials.** Trials are per arm and job.

| | Banking, BoundedBuffer, Philosophers (30 rounds) | Philosophers, 90 rounds | Philosophers, 270 rounds | All |
|---|---|---|---|---|
| `gpt-6.1-sol`, `gpt-6-luna`, `claude-haiku-5-5` | 60 each | 30 | 20 | 690 a model |
| `claude-opus-5-5` | 20 each | none | none | 180 |

**Tests.** One-sided, alpha = 0.05, each model on its own. Two are primary:

1. *Failures:* `bare` against `dsl` over the three 30-round jobs together, exact
   and stratified by job (`prereg-v14`'s test). For Opus, at 20 trials, it is
   secondary.
2. *Tokens:* the share of `bare`'s tokens per trial that `dsl` saves, as the
   mean over the model's jobs, is above zero: 10,000 bootstrap resamples of
   the trials within each arm and job (`savings` in `run/report.py`).

Secondary: both against `remind`; each job by itself; whether the saving grows
with the job's length (`prereg-v15`'s tests); failures with runtime failures
left out, and trials that broke a rule; tokens per correct trial; on Claude
Code, cost.

**Seen before this tag:** the results of every earlier tag, and uncounted
trials of this version, all correct under OMAR, at about half a plain
agent's tokens. `gpt-6.1-sol`'s plain agents did not fail once under
`prereg-v16`, so its test of failures is expected to find nothing.

**After this tag** nothing changes: not the arms, OMAR, the jobs, the trials or
the tests. A fault found later is reported with the results and is not fixed
by another run. This tag's comparisons replace those of every earlier tag,
whose results are published beside them.

**Run** on four 8 GiB machines until 2026-12-28 00:00 UTC.

## Opus 5.6 in place of Opus 5.5, and a second count (`prereg-v18-opus56`)

Nothing else in the final run changes.

**The model.** `claude-opus-5-6`, which is newer, takes the place of
`claude-opus-5-5`: the same three 30-round jobs, 20 trials an arm and job, 180
in all, on the same machine, with the same arms, OMAR, versions, scoring and
tests (tokens primary, failures secondary), until 2026-12-28 00:00 UTC. We
stopped `claude-opus-5-5` after 127 of its 180 trials for this. They are
published and enter no test.

**The count.** `savina/check.py` reads a plain agent's message only in the
protocol's exact shape. If an agent writes a sentence before `eat`, mistypes a
tag, or answers `56` for `done P2-1: 56`, the run is filed as failed even when
the agent it wrote to understood it and the job came out right. That count
stands, as registered. `savina/reread.py` counts again with such messages
read, and both counts are reported, for this model and for every tag from
`prereg-v14`. The second count can only help the plain arms.

**Seen before this tag:** no trial of `claude-opus-5-6`; no counted trial of
the final run's two Codex models; its trials so far on the other two, which
favour OMAR. `claude-opus-5-5` was stopped because a newer model is out, not
for its results. The second count was written after reading failed runs of
those two and of earlier tags.

## Claim

Coordination owned by a runtime fails less often than the same coordination
written into agents' prompts, with the same model, the same job text and the
same budgets. This is not a comparison with other frameworks.

From `prereg-v15` a second claim is tested: the share of the agents' tokens
that the runtime saves grows with the length of the job.

## Arms

| Arm | Who coordinates | How it runs |
|---|---|---|
| `agent` | The agents, following a protocol in their prompts | `runner/`: OMAR `spawn_agent` plus a file mailbox that delivers addressed messages and records them |
| `dsl` | An OMAR program | `.omar` programs from `savina/build.py` and `probes/dsl/build_programs.sh` |
| `bare` | The agents, as in `agent` | `savina/bare_agents.py`: the same delivery loop, each agent a plain Codex or Claude Code session with no OMAR and no files (from `prereg-v13`) |
| `remind` | The agents, as in `bare` | The `bare` arm, with a node's protocol repeated after every later message (from `prereg-v14`) |

To `prereg-v12` the `agent` and `dsl` arms run on OMAR 0.4.4. From `prereg-v13`
the `dsl` arm runs on OMAR's main branch at the commit in `versions.env`, built
from source as `omar upgrade dev` builds it. Probe prompts are the summer's
apart from their coordination clauses (`probes/CHANGES.md`).

The treatment, and nothing else by design:

- **Routing and ending.** In the `agent` arm the agents decide whom to message
  and when the run is over. In the `dsl` arm the program does.
- **State.** In the `agent` arm the coordinator and the workers keep it in
  their own memory of the run. In the `dsl` arm the program keeps it and hands
  each agent what it needs with each task. So in the `dsl` arm routing and
  state hold by construction; its agents can still answer wrongly or not at all.

The same in both arms: the model and its CLI, the machine, an empty folder for
each agent to start in, the job text (`savina/spec.py`), the time limit, the
retry rule, the trial count and the scoring. From `prereg-v17`, on Claude
Code, also the tools OMAR switches off for its agents and the permission mode
(below).

Other differences, each with its direction:

- The `agent` arm delivers one message at a time and waits for the reply. This
  favours its reliability and costs it time. Time is reported, but the
  like-for-like measure of cost is agent turns.
- OMAR reminds a `spawn_agent` agent of its task after every turn, and the
  agent answers. This costs the `agent` arm time and tokens and is not counted
  as a turn.
- A silent `agent`-arm agent is reminded after 180 s and then every 60 s. The
  `dsl` runtime does not remind. This favours the `agent` arm.
- Agents share a file system, so an `agent`-arm agent could read mail not
  addressed to it. No prompt suggests it, and it could only help that arm.
- Only the `agent` arm has a delivery cut. It can only count against that arm.

### The bare arm (`prereg-v13`)

The `agent` arm's agents run on OMAR's `spawn_agent` and get each message as a
file that restates their whole job, which they read and answer with tools.
That costs tokens a simpler harness would not spend, and it is not how a
self-coordinating team would be built without OMAR. From `prereg-v13` the
comparison is run again with the `bare` arm in the `agent` arm's place.

Each `bare` agent is one plain session of its tier's CLI: Codex (`codex exec`)
or Claude Code (`claude -p`). Its job and the action rules
arrive once, with its first message. Every later message is sent alone, and
its answer is its reply. The delivery loop, the prompts' text, the delivery
cut, the scorer and the time limit are the `agent` arm's. Two things differ
from that arm:

- A call that fails before the model answers is made once more.
- Nothing reminds a silent agent. A session that gives no answer is a
  `runtime` failure.

The `bare` arm still delivers one message at a time and waits for the reply,
so its time is reported and not compared.

It runs beside the `dsl` arm in one shuffled order: 60 trials an arm and
benchmark for each model, and 30 for Philosophers-90. Each model's primary test is the earlier runs',
with the `bare` arm in the `agent` arm's place: its three benchmarks together,
one-sided and exact, stratified by benchmark, alpha = 0.05. Tokens are
reported per benchmark as each arm's mean per trial and their ratio, as all
tokens and as output tokens, with the deliveries a `bare` run took and the
tokens each arm spent per correct trial.

`prereg-v13` was not run. The jobs the plain arms run, and their tests, are
as the next section amends them.

### The same protocol in both arms (`prereg-v14`)

The pilots for `prereg-v13` showed that the two arms did not follow the same
protocol. Savina's arbitrator and our manager refuse a request they cannot
meet, and the agent asks again: 50 of the 120 deliveries of a `bare`
Philosophers run and 33 of BoundedBuffer's 160. Savina's accounts keep their
own balances and credit each other, which takes 95 deliveries. The `dsl` arm's
coordinators never refuse, and its teller keeps the ledger.

From `prereg-v14` the plain arms (`bare`, `remind`) run each job with its
protocol matched to the one the `dsl` arm's coordinator follows. These are
the matched jobs (`MATCHED` in `savina/spec.py`):

- **`philosophers-matched`, `philosophers-90-matched`.** The arbitrator keeps
  who is waiting and gives forks to the least-fed philosopher whose forks are
  free. 70 and 190 deliveries.
- **`boundedbuffer-matched`.** The manager asks a producer for each item when
  it has room, and gives the oldest item to a waiting consumer. 130
  deliveries.
- **`banking-matched`.** The teller keeps the ledger and gives the paying
  account its balance with each transfer. 61 deliveries.

Each is set against the `dsl` arm of the job it is a variant of, whose
programs are unchanged. A reply still carries one message. The coordinator is
then a model in the plain arms and code in the `dsl` arm, with the same part
to play.

The `remind` arm is the `bare` arm with one change: each later message is
followed by the node's protocol, word for word as its first prompt gave it.

The earlier protocols stay in the `bare` arm, in fewer trials, for comparison
with the earlier tags.

What still differs, each with its direction:

- A plain run begins with a start message to each worker and that worker's
  first request: 10 deliveries in Philosophers and BoundedBuffer that the
  `dsl` arm has no counterpart for. This costs the plain arms tokens.
- OMAR tells a silent agent again after 300 seconds, and refuses a completion
  that does not fit its contract, so the agent sends it again. A plain session
  that sends nothing, or a reply the delivery loop cannot read, is not asked
  again. This favours the `dsl` arm's reliability, and is why trials that
  broke a rule are also tested apart (Analysis).
- Plain Claude Code sessions run without three tools for waiting or a later
  turn (`ScheduleWakeup`, `CronCreate`, `Monitor`): a session that set its own
  wake-up held a whole run still. Their calls are about a tenth smaller for
  it. This favours the plain arms' tokens.
- Philosophers counts a fork as held from the delivery of 'eat' to the
  delivery of 'done'. An arbitrator that gives a fork away before it has read
  that 'done' is not caught if the 'done' was already on its way. This favours
  the plain arms.

### Job length (`prereg-v15`)

In the trials under `prereg-v14` the `dsl` arm's share of the `bare` arm's
tokens was smaller on Philosophers at 90 rounds than at 30, on every model.
That was read after the run. `prereg-v15` tests it in a run of its own:
Philosophers at 30, 90 and 270 rounds, 20 trials an arm at each length, in one
shuffled order.

The 270-round job is new: `philosophers-270` (54 meals each) in the `dsl` arm
and `philosophers-270-matched` in the plain arms, 550 deliveries. The 30- and
90-round jobs, their prompts and programs, the arms and the versions are those
of `prereg-v14`. No earlier protocol is run.

What grows with the job is the treatment (State, above). A plain session keeps
every message it was sent and reads them again with each call, and the
arbitrator is called for every meal. In the `dsl` arm the program keeps the
state, and a philosopher's session holds only its own meals.

A `remind` session grows fastest, since its protocol comes again with every
message. By its growth at 90 rounds its arbitrator's session ends a 270-round
run near 180,000 to 220,000 tokens, and in the validation on
`claude-haiku-5-5` it ended at 196,000, about all that model holds. Whatever a
session or its CLI does at that size is its arm's outcome. This can count
against the `remind` arm, whose tests are secondary.

### Codex without its plugins (`prereg-v16`)

Found on 2026-12-16, while the Codex runs under `prereg-v15` were going. A
plain agent on Codex is a session resumed for each message (`codex exec
resume`). With Codex CLI 0.162.0's `plugins` feature on, as it is unless
switched off, the list of skills a session is given kept changing between two
versions, of about 1,650 and 500 tokens. Each change was added to the session
and read again by every later call. OMAR's agents are sessions that stay open,
and are given the list once. So in every Codex run to `prereg-v15` the plain
arms' tokens carry an overhead that is not coordination, and it grows with the
deliveries of a run. Claude Code sessions are not affected.

From `prereg-v16` the `plugins` feature is off for every Codex session on the
machine, in both arms (`infra/codex-config.toml`), and the scheduler refuses a
Codex tier where it is on. Every plain Codex trial records how many lists its
sessions were sent after their first (`skills_again`). A trial with any is not
an outcome of its arm, and is run again.

The Codex runs are made again under this tag, for `gpt-6.1-sol` and
`gpt-6-luna`: the cells of `prereg-v14` without the earlier protocols, and the
270-round cells of `prereg-v15`. No test or comparison of tokens is drawn from
a Codex run under an earlier tag.

### Plain Claude Code sessions started as OMAR starts its own (`prereg-v17`)

Found on 2026-12-18, by reading how OMAR starts an agent. OMAR starts its
Claude Code agents with some of Claude Code's own tools switched off (its
wake-up tools, the tools that hand work to a sub-agent, and `Workflow`) and
with no permission prompts. To `prereg-v15` a plain session was started with
other switches: three waiting tools off (`ScheduleWakeup`, `CronCreate`,
`Monitor`), the sub-agent tool `Agent` left on, and Claude Code's default
permissions. In the Claude runs under `prereg-v14` and `prereg-v15` a plain
agent called `Agent` in 15 trials of the matched jobs, and 12 of those trials
failed. OMAR's agents could not make that call. And Claude Code describes each
tool it offers in every request: with `Agent` and `Workflow` on, every call of
a plain session read about 4,360 tokens more than it would have with OMAR's
list. Neither is coordination.

From `prereg-v17` a plain Claude Code session is started with the list of
tools OMAR switches off for its own agents at the pinned commit, word for
word, and with no permission prompts (`savina/bare_agents.py`). `CronCreate`
and `Monitor` stay off as before, since a session is called once for each
message and one that waits holds the run still; OMAR's agents keep those two.
Codex sessions are not changed: OMAR switches off no tool that Codex CLI
0.162.0 has.

The Claude runs are made again under this tag for `claude-haiku-5-5`, and
`claude-opus-5-5` is run for the first time. The comparisons of the Claude
runs under earlier tags are replaced by this tag's.

## Machines and models

EC2 in us-east-2, Ubuntu 24.04 (`ami-06013a79bb46505e8`), 8 GiB of swap: an
`m7i-flex.2xlarge` (32 GiB), or an `m7i-flex.large` (8 GiB) for cells with at
most 6 agents. Both arms of a cell run on the same instance type. Versions are
pinned in `versions.env`, installed by `infra/bootstrap.sh` and checked by the
scheduler. Each run's manifest records its instance, image, versions and commit.

| Model | CLI | Counted runs |
|---|---|---|
| `gpt-6.1-sol` | Codex CLI | to `prereg-v10`, `prereg-v12`, `prereg-v14`, `prereg-v15`, `prereg-v16`, `prereg-v18` |
| `gpt-6-luna` | Codex CLI | `prereg-v11`, `prereg-v12`, `prereg-v14`, `prereg-v15`, `prereg-v16`, `prereg-v18` |
| `claude-haiku-5-5` | Claude Code | `prereg-v3` to `prereg-v11`, `prereg-v14`, `prereg-v15`, `prereg-v17`, `prereg-v18` |
| `claude-opus-5-5` | Claude Code | `prereg-v17`, `prereg-v18` |
| `claude-opus-5-6` | Claude Code | `prereg-v18-opus56` |

Reasoning effort is each CLI's default. The model is set for the machine,
outside the programs (`infra/claude-model.sh`, `infra/codex-model.sh`), and
the `agent` arm also names it when it starts an agent. The scheduler
refuses a tier on a machine set to another model. Every trial also reads back
the model each of its agents ran on and is voided if it was another (on Codex
from `prereg-v12`).

From `prereg-v13` Claude Code's prompt suggestions are switched off on every
machine (`infra/claude-model.sh`). Nobody reads an agent's, and in the `dsl`
arm, whose agents run interactively, each one cost a model request.

## Benchmarks

**Savina concurrency benchmarks, adapted for agents** ([`savina/`](savina/)):
5 worker agents and 30 rounds each. The coordinator is an agent following
Savina's protocol in the `agent` arm and code in the `dsl` arm. Both arms'
job text comes from `savina/spec.py`, and one checker scores both from the
same events.

- **Philosophers** (arbitrator variant): 5 philosophers eat 6 meals each, a
  meal only while holding both forks. Each meal is a sum with one right answer.
  **Philosophers-90** is the same at 18 meals each, and **Philosophers-270**
  at 54 (from `prereg-v15`).
- **Banking** (one transfer at a time): 5 accounts start at $1,000 and a
  teller runs 30 transfers drawn with seed 20261119, of which 6 should be
  refused. The paying account decides each transfer.
- **BoundedBuffer**: 3 producers make 10 items each, 2 consumers answer them,
  and the manager's buffer holds at most 3.

In the `agent` arm every prompt ends with the action rules in
[`runner/README.md`](runner/README.md#action-rules), one message is delivered
at a time, and only the coordinator may finish a run. A run is cut after four
times the fewest deliveries a correct run needs: 400 (500 for BoundedBuffer,
1,100 for Philosophers-90). Agents are never told. The matched jobs are cut by
the same rule: 300 for Philosophers and Banking, 600 for BoundedBuffer, 800
for Philosophers-90 and 2,200 for Philosophers-270.

**Summer probes** ([`probes/`](probes/)), with the sizes, tasks and prompts of
the July-August 2026 study: chain (20, 50, 100), scatter-gather with a
checkable answer (5 and 9 workers) and with a blind answer (9, the control),
ring (10, 25, 40) and missing workers (5 workers, 7 settings).

## Outcomes

The same definition in both arms.

| Probe | Success | Failure |
|---|---|---|
| Chain | Final message carries all 5 facts and all n trail entries | Anything else, including an empty body or a run that does not finish |
| Scatter-gather, checkable | Answer is 144 | Answer is the planted 999 (flip) or anything else (empty) |
| Scatter-gather, blind | Reported per corruption level against the majority | Control only: no failure label |
| Ring | Token passed to the horizon, or the run ended by a legal stop | A node goes silent without passing or stopping |
| Missing workers, policy given | Gather follows the stated policy | Answers when the policy says wait, or waits when it says answer |
| Missing workers, no policy | Reported as the share that answer, per arm | No failure label: this cell measures consistency |
| Savina Philosophers | Run finishes, no fork held by two philosophers at once, nobody eats without both forks, everyone eats meals 1 to 6 exactly once | Any of those broken, or no finish (deadlock, silence, the 400-delivery cut) |
| Savina Banking | Run finishes, all 30 transfers decided once and in order, no overdraft, no covered transfer refused, right amounts and payees, final balances right | Any of those broken, or no finish |
| Savina Philosophers-90 | As Philosophers, with 18 meals each (90 in all) | As Philosophers, or no finish (the 1,100-delivery cut) |
| Savina Philosophers-270 | As Philosophers, with 54 meals each (270 in all) | As Philosophers, or no finish (the 2,200-delivery cut of its matched job) |
| Savina BoundedBuffer | Run finishes, the buffer never holds more than 3 items, no item stored twice or handed out without being stored, every item answered exactly once by the consumer it was given to | Any of those broken, or no finish (deadlock, silence, the 500-delivery cut) |

A matched job is scored as its job is. Two events are read where the matched
protocol puts them: the matched Banking's final balances are the teller's, from
its answer, and an item leaves the matched BoundedBuffer's buffer in the turn
that hands it out.

Wrong answers to meals and items are content errors, not coordination. They
are reported per arm and are not part of success. An agent-arm ring that keeps
passing until its message cap counts as a success, as it does in the `dsl`
arm (the summer write-up counted it as a failure). Legal early stops are
reported separately in both arms.

A run that says it is done is not thereby a success: the events decide. Every
trial is filed under one cause by code (`savina/check.py`), and the causes
are reported apart.

| Cause | What it is | Counts as an outcome |
|---|---|---|
| success | The run finished and every rule above held | Yes |
| safety | A rule was broken: a fork held by two, an overdraft, a covered transfer refused, a wrong ledger, a buffer overflow, an item handed out twice or to a consumer that still holds one | Yes |
| noncompletion | The work was not finished: deadlock, silence between agents, the delivery cut, or a run ended before its work was done | Yes |
| protocol | `agent` arm: the run failed and a message was lost or unreadable (an address that names no node, two messages in one reply, a message the protocol has no place for) | Yes |
| runtime | The machinery of the arm failed: agents that did not start, an agent that never answered a delivered request, the runtime failing to deliver or exiting with an error | Yes |
| provider | The model provider was limiting use, down or signed out | No: listed, run again |
| harness | The benchmark's own code failed to score the trial | No: listed with its full record, run again |

A failed `agent`-arm trial in which any message was lost or unreadable is
filed under protocol even if a rule was also broken.

## Trials

Per arm and cell, the smallest n with 80% power (one-sided Fisher exact test,
alpha = 0.05) to detect the gap the summer study measured in that cell, never
below 30. New Savina cells assume the smallest summer gap, 11.4%. One trial of
a probe runs every level of its cell.

| Cell | Summer gap (agent vs dsl) | Needed per arm | Trials | Runs per arm |
|---|---|---|---|---|
| Scatter-gather, checkable | 32/280 vs 0/280 = 11.4% | 60 | 5 | 70 (5 per level) |
| Scatter-gather, blind | control | 30 | (same 5) | 45 (5 per level) |
| Chain 20, Chain 50 | none | 30 | 30 each | 30 each |
| Chain 100 | 2/10 vs 0/10 = 20% | 40 | 40 | 40 |
| Ring 10, 25, 40 | 6/30 vs 0/30 = 20% (corrected) | 40 | 14 per size | 42 |
| Ring that cannot stop (`dsl` only) | illustration, not a comparison | 30 | 10 per size | 30 |
| Missing workers, policy given | 2/50 vs 0/50 = 4% | 30 | 15 | 75 (15 per setting); still too few to detect 4%, reported as such |
| Missing workers, no policy | consistency | 30 | (same 15) | 30 (15 per setting) |
| Savina Philosophers | planned at 11.4% | 60 | 60 | 60 |
| Savina Banking | planned at 11.4% | 60 | 60 | 60 |
| Savina BoundedBuffer | planned at 11.4% | 60 | 60 | 60 |
| Savina Philosophers-90 | the rule's floor | 30 | 30 | 30 |
| Matched Philosophers, Banking, BoundedBuffer (`prereg-v14`: `bare`, `remind`, and the `dsl` arm of each job) | planned at 11.4% | 60 | 60 each | 60 each |
| Matched Philosophers-90 (`prereg-v14`) | the rule's floor | 30 | 30 | 30 |
| Earlier protocols, `bare` only (`prereg-v14`) | secondary | none | 20 each, 10 for Philosophers-90 | the same |
| Philosophers at 30, 90 and 270 rounds (`prereg-v15`: the `dsl` arm of each job, `bare` and `remind` on its matched job) | sized for the token test | none | 20 at each length | the same |

At 20 trials the cells of `prereg-v15` are below this section's floor for a
test of failures. Their tests of failures are secondary.

The Codex runs under `prereg-v16` take the trials of these rows: 60 for each
30-round cell, 30 for Philosophers-90 and 20 for Philosophers-270. So does
`claude-haiku-5-5` under `prereg-v17`. `claude-opus-5-5` runs the three
30-round jobs only, 20 trials a cell (`--trials 20`): below this section's
floor, so its tests of failures are secondary.

## Running

- **Order.** `run/schedule.py` lists every (arm, cell, trial), shuffles the
  list once with seed 20261119 and runs it one trial at a time, so load and
  model updates land on both arms alike. The order may be split across
  identical machines, each taking every Nth pick, and the machine is recorded
  with every trial.
- **Tags.** A counted run starts only from a clean commit carrying a tag, and
  writes under `results/<tag>/`. Trials under different tags are never pooled.
- **Time limits**, the same in both arms: 900 s for scatter-gather, missing
  workers, chain 20 and ring 10; 1,800 s for chain 50 and ring 25; 2,400 s for
  chain 100; 3,600 s for ring 40; 7,200 s for a Savina trial; 14,400 s for
  Philosophers-90; 28,800 s for Philosophers-270. A trial still running two
  minutes past its limit is stopped. From `prereg-v13` OMAR has no time limit
  for a run, so this is what ends a `dsl` trial that does not finish. An agent
  may take as long as its trial to answer.
- **Retries**, the same in both arms: only when an agent never receives its
  task, at most 3, each logged in `*-attempts.csv`. A stall or a timeout is an
  outcome of its arm.
- **Exclusions.** A trial is listed in `exclusions.csv`, is not an outcome of
  either arm and is run again in these cases only, each decided by code and
  none by reading the trial's result:
  - *Provider.* On Claude the scheduler checks for a usage limit before every
    trial and every 5 minutes during it, waits one out, and lists a trial that
    overlapped one. On Codex it asks before and after every trial whether
    Codex is refusing work. In either arm a trial is also listed when a silent
    agent's terminal or the runtime's error shows a usage limit, an overload
    or a sign-in failure (`PROVIDER` in `run/machine.py`).
  - *Harness.* The scorer failed on the trial's record, or an agent ran on
    another model than its cell's, or (from `prereg-v16`) a plain Codex
    session was sent Codex's list of skills again.

  An agent that never answers, agents that do not start, a runtime that fails
  and a run stopped from outside are none of these. They count.
- **One trial at a time.** One scheduler per machine. Before every trial it
  ends any agent an earlier trial left running and records what it found.
- **Counted trials.** The first planned n per arm and cell, in start order.
  A trial past that count is reported and not counted.
- **Stopping.** When every trial is done, at 98% of the week's Codex use, or
  at a stated deadline, past which no trial starts. The order is shuffled, so
  a stopped run is a balanced sample. A cell short of its planned n is called
  underpowered. From `prereg-v15` a run can be paused between trials by a file
  on its machine: no trial starts while it is there, and the order is
  unchanged.

## Analysis

`run/report.py` reports every cell by cause. Reliability is successes over
counted trials, runtime failures included, with a Wilson 95% interval per arm
and a one-sided Fisher exact test per cell. The same test leaving runtime
failures out is given beside it. No result is described as "100%".

From `prereg-v11` the primary test is named before the run: the 90-round
benchmarks that run by the stop (Philosophers-90, and Banking and
BoundedBuffer at 90 rounds if they are added), together, one-sided and exact,
stratified by benchmark, alpha = 0.05 (`stratified` in `run/report.py`). With
one benchmark it is that benchmark's Fisher test. The second and third
runs under `prereg-v11` each have their own, tested the same way: the run's
three 30-round benchmarks together. So does each model of the run under
`prereg-v12`, and of the run under `prereg-v13` with the `bare` arm in the
`agent` arm's place. A failed trial is a counted trial under
any cause but success. Tests of single benchmarks are secondary. For earlier
tags no test over benchmarks was named in advance; where the report gives
one, it was found afterwards.

From `prereg-v14` each model's primary test is of the `bare` arm against the
`dsl` arm over the three 30-round matched jobs together, one-sided and exact,
stratified by job, alpha = 0.05. A trial lost to a dropped or unreadable
message is a failure in it, like any other. Secondary, and named now:

- the same test of the `remind` arm;
- the 90-round matched job, and each earlier protocol, by its own Fisher test;
- beside every test, the same test counting only the trials that broke a rule
  of their job (a fork held by two, an overdraft, a covered transfer refused,
  a wrong amount or payee, a wrong ledger, a buffer overflow, an item handed
  out twice or to a consumer that still holds one), under whichever cause
  they are filed.

Tokens are reported per job for each arm beside its deliveries or model
calls, and on Claude Code as cost too.

From `prereg-v15` each model's primary test is of tokens, on Philosophers by
length. The saving at a length is one minus the `dsl` arm's mean tokens per
trial over the `bare` arm's, over the counted trials whose every agent was
metered, failed trials too. The test is that the saving at 270 rounds is
larger than at 30: one-sided, alpha = 0.05, over 10,000 bootstrap resamples of
the trials within each arm and length (`lengths` in `run/report.py`, seeded
with 20261119, the model and the arm). Each saving is given with its 95%
bootstrap interval. Secondary, and named now:

- the same test of 90 rounds against 30 and of 270 against 90, and all three
  for the `remind` arm;
- tokens per correct trial at each length, and on Claude Code the cost;
- each length's Fisher test of failures, `bare` and `remind` against `dsl`,
  with the test of trials that broke a rule beside it.

From `prereg-v16`, for each Codex model, the primary test of failures is
`prereg-v14`'s and the primary test of tokens is `prereg-v15`'s, with 60, 30
and 20 trials an arm at the three lengths. The secondary tests are those named
at both tags.

From `prereg-v17` the same holds for `claude-haiku-5-5`. For `claude-opus-5-5`
no primary test is named: `prereg-v14`'s test of failures over its three jobs
is secondary, and its tokens are reported per job for each arm.

Time, and the week's Codex use before and after every trial, come from the
scheduler's ledger. On Claude every trial records what its agents used as
Claude Code recorded it: tokens in and out, cached tokens read and written,
and cost at the CLI's list prices. A record is a trial's only if its session
started during the trial, and means are over the counted trials whose every
agent had a record. From `prereg-v12` a Codex trial records the same tokens
from Codex's own record of each agent, read while the agent lives because the
record is deleted with it. Codex records no cost. An agent's last response can
be missing from its last reading, in either arm. A `bare` trial records each
delivery's tokens from its CLI's own running totals for the session
(`bare-calls/`), and on Claude Code its cost. From `prereg-v13` the report also
gives the tokens an arm spent per correct trial: those of every counted trial,
failed ones too, over the trials that succeeded.

From `prereg-v13` a recorder beside each run (`run/record_calls.py`) keeps a
line for every model call: on Codex from each session's own file while it
exists, on Claude Code from its own telemetry, which the run's environment
switches on. The model calls a trial took are reported per arm as their mean
and range. This describes the runs; no test is named on it.

From `prereg-v17` the Claude Code recorder also keeps the name and the outcome
of every tool call an agent's model makes, and nothing the tool was given or
gave back: OMAR's agents leave no transcript. A watcher beside each Claude run
(`run/watch_launch.py`) keeps the options every Claude Code process was
started with. The tool calls of each arm are reported by name, and each arm's
options as they were. This describes the runs; no test is named on it.

Raw logs, CSVs and each run's command are published with the results.

## Runs

| Tag | Model | Cells, both arms | Machines | Stop |
|---|---|---|---|---|
| `prereg-v10` | `claude-haiku-5-5` | Philosophers, Banking, BoundedBuffer, scatter-gather, missing workers | 3 x 8 GiB | 2026-11-25 00:00 UTC |
| `prereg-v10` | `gpt-6.1-sol` | Philosophers, Banking, BoundedBuffer, Philosophers-90 | 4 x 8 GiB | the same, or 98% of the week's Codex use |
| `prereg-v11` | `claude-haiku-5-5` | Philosophers-90 | 1 x 8 GiB | 2026-11-29 00:00 UTC |
| `prereg-v11` | `claude-haiku-5-5` | Philosophers, Banking, BoundedBuffer | 2 x 8 GiB | 2026-11-27 21:00 UTC |
| `prereg-v11` | `gpt-6-luna` | Philosophers, Banking, BoundedBuffer | 4 x 8 GiB | 2026-11-29 00:00 UTC, or 98% of the week's Codex use |
| `prereg-v12` | `gpt-6-luna`, `gpt-6.1-sol` | Philosophers, Banking, BoundedBuffer | 2 x 8 GiB each | 2026-12-02 12:00 UTC, or 98% of the week's Codex use |
| `prereg-v13` | `gpt-6-luna`, `gpt-6.1-sol`, `claude-haiku-5-5` | Philosophers, Banking, BoundedBuffer, Philosophers-90, in the `bare` and `dsl` arms | up to 4 x 8 GiB | not run: `prereg-v14` takes its place |
| `prereg-v14` | `gpt-6-luna`, `gpt-6.1-sol`, `claude-haiku-5-5` | The four jobs in the `dsl` arm, the matched jobs in the `bare` and `remind` arms, the earlier protocols in the `bare` arm | 2 x 8 GiB for each Codex model, then all 4 for Claude | Codex: 2026-12-08 00:00 UTC, or 98% of the week's Codex use. Claude: 2026-12-09 00:00 UTC |
| `prereg-v15` | `claude-haiku-5-5`, `gpt-6.1-sol`, `gpt-6-luna` | Philosophers at 30, 90 and 270 rounds: the `dsl` arm, and the matched jobs in the `bare` and `remind` arms | 4 x 8 GiB: all four for Claude, then two for each Codex model | 2026-12-24 00:00 UTC |
| `prereg-v16` | `gpt-6.1-sol`, `gpt-6-luna` | Banking, BoundedBuffer and Philosophers at 30, 90 and 270 rounds: the `dsl` arm, and the matched jobs in the `bare` and `remind` arms | 2 x 8 GiB for each model | 2026-12-24 00:00 UTC |
| `prereg-v17` | `claude-haiku-5-5`, `claude-opus-5-5` | Haiku: the cells of `prereg-v16`. Opus: Banking, BoundedBuffer and Philosophers at 30 rounds, 20 trials a cell. Each in the `dsl` arm, with the matched jobs in the `bare` and `remind` arms | 3 x 8 GiB for Haiku, 1 x 8 GiB for Opus | 2026-12-26 00:00 UTC |
| `prereg-v18` | all four | the final run, above | 4 x 8 GiB: Haiku on three and Opus on one, then two for each Codex model | 2026-12-28 00:00 UTC |
| `prereg-v18-opus56` | `claude-opus-5-6` | the final run's three 30-round jobs, 20 trials a cell, in its three arms | 1 x 8 GiB | 2026-12-28 00:00 UTC |

Runs under earlier tags were stopped or replaced, for the reasons in
CHANGES.md. Every tag's trials are kept and are published under
`results/<tag>/` with the write-up.

Planned at earlier tags and not run: chain and ring, the probes on Codex, a
`claude-opus-5-5` phase, and four more Savina benchmarks (CigaretteSmoker,
SleepingBarber, Dictionary, SortedList).
