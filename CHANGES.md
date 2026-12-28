# Changes to the pre-registration

One entry per tag, oldest first. Entries up to `prereg-v10` are as they were
written at the time, moved here from PREREGISTRATION.md at `prereg-v11`.

**`prereg-v2`, 2026-11-21: the Philosophers protocol in the `agent` arm.**
Found while reading the transcripts of the first counted Philosophers trials:
all 6 finished `agent`-arm trials had hit the 400-delivery cut, and all 6 `dsl`-arm
trials had succeeded. The philosopher prompt left out a step of Savina's
protocol: after handing its forks back, a philosopher asks for them again. The
agents made that step up. Some put 'done' and 'hungry' in one message, which
worked; others wrote two messages in one reply, and the runner, which delivers
one message per reply and said so nowhere, delivered only the second. The
arbitrator then never learned those forks were free, and it correctly denied
their neighbours until the cut. That is a fault in our harness, not a
coordination failure of the agents.

In v2 both prompts say that each turn sends one message, and that a
philosopher's 'done meal K' also asks for its forks again when it has meals
left; the arbitrator answers it as it would 'hungry'. Followed exactly, this
protocol finishes in 120 deliveries, under the 400 cut
(`test_agent_protocol_fits_the_fuse` in `savina/test_check.py`). Every change
is to the `agent` arm's prompts and can only help it: the `dsl` programs and
everything in Banking are byte-for-byte unchanged.

Philosophers is rerun in both arms under v2, on the same machines and schedule.
The v1 Philosophers trials (6 `agent`, 6 `dsl`, and one `agent` trial stopped
mid-run for this change) are published separately as v1 and not counted.
Banking was not affected and its v1 trials count.

**`prereg-v3`, 2026-11-22: BoundedBuffer, the second model, and two fixes.**
BoundedBuffer is the third Savina benchmark because it is the
producer-consumer pattern behind agent work queues, its rules can be checked
from the events alone, and it fits 6 agents. It was chosen after the interim
Philosophers (v1) and Banking results had been seen, for those reasons only,
and before any BoundedBuffer trial ran. Its fuse is 500 deliveries by the same
rule as the others (four times the fewest, 125).

Phase 2 starts on the cells that fit an `m7i-flex.large`: `claude-haiku-5-5`
runs Philosophers, Banking, BoundedBuffer, scatter-gather and missing workers
in both arms, with Claude Code signed in by a token from `claude setup-token`
and the model pinned in the workdir's settings (`infra/bootstrap.sh`). OMAR's
Codex delivery bug does not reach Claude agents: the pilots on 0.4.4 showed no
failed delivery on Claude, 9-worker scatter-gather included. Nothing in
Philosophers or Banking changes: their specs and programs are byte-for-byte
the same as at `prereg-v2`.

Two fixes, both found in the first run. The scheduler, restarted for
`prereg-v2`, ran every pick of its share again on top of the Banking trials
already done, so Banking ran 64 `agent` and 63 `dsl` trials before it was
stopped; by the rule above, the first 60 per arm count, and the extras are
reported. The scheduler now caps each unit at its share of the machine's
picks. And on Claude, a usage limit stopped agents from answering in a pilot
(eight scatter-gather runs timed out while it lasted), so the scheduler now
detects one and the trial it touched is excluded and run again, as the
exclusion rule says.

The repository layout also changed at this tag, with no code changed: the
original study's runner is now `runner/`, its probes `probes/` (results in
`probes/original-results/`), and the OMAR tools each machine installs `local/`.

The repository's history was also rebuilt at this tag, before it was first
published, to drop unrelated earlier work; every commit kept its files. Counted
runs before this tag recorded the original commit IDs in their manifests:

| Tag | Commit recorded by its runs | File tree, the same in both |
|---|---|---|
| `prereg-v1` | `3789a5cdf9e795195ecd03b30a83e0ea80b8b533` | `33342cf6879f5a041b090b590f16b2d8db56017e` |
| `prereg-v2` | `bc90f91fb52d2319f304aca68d4ad98d326b5a69` | `03c21c44e0255487eae4fb0ebfb200628a885743` |

`git rev-parse prereg-v1^{tree}` prints a tag's file tree.

**`prereg-v4`, 2026-11-22: the Codex guard.** The run now stops at 98% of
weekly Codex use instead of 85%. The 85% kept room for other use of the
account, which the study does not need. A resource rule: no cell, trial count
or outcome changes.

**`prereg-v5`, 2026-11-22: the Savina charter on Claude.** Found while reading
the transcripts of the first counted Claude Philosophers trials: all three
`agent`-arm failures were the arbitrator refusing to act, each time citing "no
record of rounds 1-5". The runner numbers requests across the whole run, and
its charter for Savina agents says the earlier requests are their memory, so
Claude read the rounds that went to the philosophers as memory it had lost.
Codex never did this: no reply in any of its 142 `agent`-arm transcripts cites
missing rounds. The charter now says requests are numbered across the whole
run and a gap is not missing memory. A change to the `agent` arm only, which
can only help it. Claude's Philosophers, Banking and BoundedBuffer rerun in both
arms under this tag; their trials so far are published as v3 and not counted.
The Codex runs and Claude's summer cells, whose charter is the original
study's, are unaffected and continue.

**`prereg-v6`, 2026-11-22: request numbers in the `agent` arm.** The v5
sentence was not enough: in 2 of 22 Claude Philosophers `agent`-arm trials the
arbitrator still refused every request ("This is round 7. The only requests I
have received are rounds 5, 6, 7"), and 2 more stalled after replies citing
missing rounds. The cause is the number itself: the runner gave each request
the run-wide delivery count. A Savina agent's requests are now numbered from 1
in the order they reach it, so there is no gap to read, and the v5 sentence is
replaced by one saying so. Again an `agent`-arm change that can only help it.
Claude's Philosophers, Banking and BoundedBuffer `agent` arms rerun under this
tag; their v5 trials are published and not counted. Claude's `dsl`-arm trials
do not go through the runner and keep counting, as do Claude's summer cells and
every Codex run (no Codex reply in 142 transcripts cites missing rounds).

**`prereg-v7`, 2026-11-22: Philosophers at three times the length.** A first
point on a scaling curve, on `gpt-6.1-sol`: Philosophers with the same 5
philosophers, prompts and protocol, but 18 meals each (90 in all) instead of 6.
It asks whether a gap opens as the coordinator has to keep track of more,
which the 30-round cells cannot show. Prediction, written before any of its
trials: the `agent` arm's failure rate is higher at 90 meals than at 30, and
the `dsl` arm stays at or near 0%. Whatever it shows is reported. 30 trials per
arm (the rule's floor), on two new `m7i-flex.large` machines of the same image,
in its own results folder (`results/sol/philosophers-90/`), stopping at
2026-11-25 00:00 UTC. The fuse follows the same rule (four times the fewest,
4 x 275 = 1,100); followed exactly, the protocol finishes in 336 deliveries
(`savina/test_check.py`). The 30-round Philosophers specs and programs are
byte-for-byte unchanged. The runs already going keep the code they started
with, since adding a cell to the plan reorders the shuffled schedule of any
run started after it.


**`prereg-v8`, 2026-11-23: the harness, audited.** A counted Claude
BoundedBuffer trial was scored a failure at the 500-delivery cut although
every item had been finished, with no rule broken, by delivery 160. The manager
had said `Decision: DONE` in a reply that also had a `To:` line. Its prompt
told it to "always reply to the node whose message you are answering" and to
finish with `Decision: DONE`; nothing said which won, and the runner read the
reply as a message and delivered the final report to a consumer. That is a
fault in our harness, not a coordination failure. We then audited everything
between a prompt and a score, and this tag fixes what the audit confirmed.

1. *How a reply is read.* The summer's addressing rules did not say what a
   reply with both a `To:` line and `Decision: DONE` does, who may finish a
   run, or what becomes of mail still waiting; the runner sent such a reply on
   as a message, let any agent's `DONE` end the run, and took any decision
   line containing "done" for one. Every `agent`-arm prompt now ends with
   action rules that say all of it (`runner/README.md`), the runner reads
   replies by exactly those rules, and a test holds the two together. The
   Savina prompts lose the one-message sentence the rules now carry, and the
   manager's "always reply" becomes "unless you are finishing the run". No
   `dsl` program changes: all are byte-for-byte the same.
2. *Twelve agents, not six.* For every Savina `agent`-arm run the runner
   started a second, idle agent beside each real one. They took no part in
   any run, but they doubled the arm's memory and added about two minutes of
   start-up to each trial. Fixed.
3. *Runs stopped from outside.* A run still going at its time limit was killed
   by the sweep: its delivery log was lost, so its cause could not be told,
   and its agents were left running, on that machine, under every later trial
   of either arm. The runner now stops itself at the limit, keeps its record
   and ends its agents; it journals every delivery as it happens; and the
   scheduler clears and records leftovers before every trial.
4. *Where agents start.* `agent`-arm agents started in a checkout of this
   repository, `dsl`-arm agents in an empty folder. Both now start in the
   same empty folder.
5. *Causes.* A trial was a success or a failure, so a machine out of memory,
   an agent that never answered and a broken rule were all "not finished".
   Every trial is now filed under one of seven causes (Outcomes), in both
   arms, by code.
6. *The checker* now reads a message without its control lines, and counts a
   'done' whose answer it cannot read as a 'done' with a wrong answer, as the
   `dsl` arm's trace always has. Neither changes the score of any trial so far.
7. *The scheduler* now also asks Codex whether it is refusing work, runs one
   at a time per machine by a lock, and writes each tag's results in a folder
   of its own.

*What this did to the trials already run* (`run/audit.py`, over all 703
Savina trials pulled at 2026-11-23 05:21 UTC; its table is published with the
results). Each `agent`-arm trial's own delivery log was played back through
the runner under the rules it ran with and under these. Seven killed trials
had lost their logs; theirs were rebuilt from the mail the runner and the
agents had left on the machines. Under its own rules every one of the 330
logs retraced its trial exactly, which is what makes the replay evidence.
Under these rules 328 are read identically from first reply to last; none
takes a different course; and two end early, at a `DONE` the old rules read
as a send: the trial above, and a Claude BoundedBuffer trial of `prereg-v5`
that was already listed as not counted for a usage limit. Both had finished
all 30 items with no rule broken. Of the seven killed trials, six were
already listed as not counted for a usage limit; the seventh, a Codex
BoundedBuffer trial, is an agent that never answered its second request. The
checker's changes alter no score.

The two machine faults cannot be undone from a record. All 330 `agent`-arm
trials ran with the six idle agents. 215 trials, of either arm, started on a
machine still running agents from an earlier killed run (53 on one Codex
machine; 49, 64 and 49 on the three Claude machines, the first of which ran
out of memory and failed `dsl`-arm trials in under 90 seconds). Neither
fault touches what agents wrote to each other; both bear on how long trials
took and on which failed for want of an answer.

*What becomes of them.* Trials run before this tag are published as scored,
under their tags, with the audit's row beside each, and are never pooled with
trials run from this tag on. The trial above is reported both as recorded and
as replayed. Because of the two machine faults, the durations of `agent`-arm
trials before this tag, and runtime failures of either arm before it, are
reported with that caveat and are not compared with later ones.

*Validated* at commit `e8be16d`, which this tag differs from in this file
only; some of the live trials below ran at the two commits before it
(`3ff9e3d`, `61a7424`), which differ from it in the results table, in how
Codex's usage is read and in which processes count as leftover agents. With
no model, on a benchmark machine: the runner's 118 tests; the
scorer, harness, probe-sweep and scheduler tests (scripted agents playing
each protocol exactly, five harmless ways of writing a reply that must pass
and nine mistakes that must each fail under its own cause, the trial above
replayed under both rule sets, and what is retried, counted and run again);
and the `dsl` arm of all four programs on OMAR's stub backend. With
`claude-haiku-5-5`, as pilot trials kept in `results/pilot/`: Philosophers,
Banking, BoundedBuffer and missing workers in both arms through the
scheduler, every Savina trial that ran to its end a success and every stated
missing-workers policy followed, the BoundedBuffer manager finishing with no
`To:` line; a run stopped by its own time limit,
which kept its whole record and left no agent behind; a runner killed from
outside, whose six leftover agents the clearing removed; and, unplanned, two
trials that a usage limit interrupted, which stopped at their time limit with
the limit on the silent agent's screen in their record, were listed as not
counted, and were run again once the limit lifted. With `gpt-6.1-sol`: a
Banking pilot in both arms, both successes.

*First run under this tag:* `claude-haiku-5-5` on the three `m7i-flex.large`
machines of the second run, cleared of every earlier agent: Philosophers,
Banking, BoundedBuffer, scatter-gather and missing workers, both arms, each
machine taking every third pick of one shuffled schedule, stopping at
2026-11-25 00:00 UTC.

**`prereg-v9`, 2026-11-23: the same model in both arms on Claude, and what
each trial used.** Found while looking for token counts: Claude Code keeps,
for each folder, the model its last session there ran on, and every record of
a `dsl`-arm agent named `claude-sonnet-5-5`. The model had been pinned by a
setting in one working folder. The `agent` arm did not depend on it, because
the runner names the model when it starts an agent; but OMAR starts each
`dsl`-arm agent in a folder of its own, where that setting is not read, so
those agents ran on Claude Code's default model. Since `prereg-v3`, then,
every Claude trial of the `dsl` arm ran on a larger model than the `agent`
arm's: no comparison of the two arms on Claude made before this tag is a
comparison at one model, and none is reported as one. The `agent`-arm trials
are what they say, trials of `claude-haiku-5-5`; the `dsl`-arm trials are
published as trials of `claude-sonnet-5-5`. Codex is not affected: its model
is set once for the machine, and both arms' sessions name it.

What changes:

1. *The model.* It is pinned in Claude Code's user settings on the machine,
   which every session reads wherever it starts (`infra/claude-model.sh`).
2. *Read back, every trial.* Each trial's row records the model each of its
   agents ran on, from Claude Code's own record, and a trial with an agent on
   any other model than its cell's is voided and run again. The pin is no
   longer taken on trust.
3. *Tokens and cost.* The same record holds what a session used. So that it
   exists for every agent, each `agent`-arm agent now starts in an empty
   folder of its own, as OMAR already starts each `dsl`-arm agent. Each
   trial's row then carries its agents' tokens (in, out, cached read and
   written) and their cost at list price, in both arms (Analysis).
4. *One trial at a time, by hand as well.* A sweep run by hand now takes the
   machine's lock as a scheduler does. On 2026-11-23 at 20:28 UTC a test of
   change 1, run by hand on a machine wrongly believed idle, cleared the
   agents of a Codex `agent`-arm Banking trial of the `prereg-v8` rerun in
   progress there (shard 1 of 4, trial 5). That trial's runner was stopped
   and the sweep ran the trial again; the stopped attempt is in its attempts
   file, with a note beside it, and is not an outcome of either arm.

Nothing else changes: the action rules, prompts, programs, checker and causes
are those of `prereg-v8`.

*What becomes of the `prereg-v8` Claude run.* It was stopped at 20:37 UTC on
2026-11-23 with about half its trials done, and is published under its tag:
its `agent` arm as `claude-haiku-5-5` trials under the audited harness, its
`dsl` arm as `claude-sonnet-5-5` trials. Neither is pooled with this tag's.
The Codex rerun under `prereg-v8` is unaffected and continues.

*Validated* at commit `e147d3b`, which this tag differs from in documentation
only (this file, two READMEs and `probes/CHANGES.md`). With no model, on a benchmark machine: the runner's
118 tests; the scorer, harness, probe-sweep and scheduler tests, which now
also check that a trial's tokens, cost and model are read back for each
agent and that a trial run on another model is voided; and the `dsl` arm of
all four programs on OMAR's stub backend. With `claude-haiku-5-5`, as pilot
trials through the scheduler on a machine carrying the pin: BoundedBuffer in
the `dsl` arm and Banking in both arms, all successes, with every agent of
both arms recorded on `claude-haiku-5-5` and every agent metered (the
Banking pair: about 89,000 output tokens and $1.00 at list price in the
`agent` arm, about 10,000 and $0.04 in the `dsl` arm).

*First run under this tag:* `claude-haiku-5-5` on the same three machines,
cleared: Philosophers, Banking, BoundedBuffer, scatter-gather and missing
workers, both arms, each machine taking every third pick of one shuffled
schedule, stopping at 2026-11-25 00:00 UTC.

**`prereg-v10`, 2026-11-23: a trial's own usage records, and all of them.**
The first run under `prereg-v9` was stopped after 26 minutes, at 21:23 UTC, on
what its first trials recorded. It showed two faults in how v9 read what a
trial's agents used. Neither is in how a trial is run or scored.

1. *Records of earlier runs.* Claude Code keeps a folder's record for good,
   and OMAR names its sessions from some 1,600 names, so a name comes round
   again: on a machine where 280 had been used, for about one new session in
   six. v9 took every record under a session's name to be the trial's. A
   `dsl`-arm trial whose session name the `prereg-v8` run had used earlier in
   the day was therefore read as having ten or more agents, some of them on
   `claude-sonnet-5-5`, and voided as run on the wrong model: 3 of the 11
   `dsl`-arm trials and runs v9 recorded. In each of the three, the sessions
   that started during the trial were all on `claude-haiku-5-5`, and the
   others had started four hours or more before it (the records carry their
   sessions' start times). No record of a session started during the v9 run
   names a model other than its cell's. Now a record is a trial's only if its
   session started at or after the trial did. Each record counted is kept in the trial's raw log with its
   session's id and start time, beside the number of earlier records left
   out (the `dsl`-arm probes keep no raw log: their rows hold the totals, the
   models and the count).
2. *Records lost as a run ended.* Claude Code writes a session's record as
   the session exits, into one file that every session on the machine shares,
   and sessions that exit together overwrite each other's. Of six sessions
   ended at once on a benchmark machine, one record was left, in each of two
   tries; ended one after another, each gone before the next, all six were, in
   each of two tries. The runner ended a run's agents together. Under v9, 4 of
   the 22 `agent`-arm trials and runs kept every agent's record, and neither
   of the two Savina trials did; all 11 in the `dsl` arm did, whose agents
   OMAR ends itself. A comparison of what the two arms use would have stood on
   almost no `agent`-arm trials. Now the runner ends its agents one at a time,
   waiting for each to exit before it ends the next, and so does the clearing
   of a machine between trials. Agents are ended after a trial's result is
   recorded, and how they are ended changes nothing in it.

With these, `metered` counts a trial's records against the agents it had: six
in the `agent` arm of a Savina benchmark, five in the `dsl` arm, where the
coordinator is the runtime. The report takes a trial as fully metered when it
has a record for each of them, and its line setting the two arms' use side by
side, which failed on the first table it was given, is fixed.

What the recorded cost is, said more exactly than in v9: Claude Code's own
figure, each request priced from the price list built into the CLI (2.1.326).
For `claude-haiku-5-5` that is, per million tokens, $0.10 in, $0.50 out,
$0.20 for a cached write kept an hour and $0.01 for a cached read, and five
times each for a request whose prompt is over 100,000 tokens. The higher rate is not a
detail here: an agent that carries a whole run in its context, as the
`agent` arm's coordinator does, is charged it on most of its requests. Cost
is reported as recorded, beside the tokens it was worked out from.

Nothing else changes: the model pin and its check, the action rules, prompts,
programs, checker and causes are those of `prereg-v9`.

*What becomes of the `prereg-v9` run.* Its 6 Savina trials and 27 probe runs
are published under its tag, the three voided ones with the records that show
why. None is pooled with this tag's.

*Validated* at commit `681e31c`, which this tag differs from in documentation
only. With no model, on a benchmark machine: the runner's 119 tests, one of
them new (an ended agent is waited for until nothing runs in its folder); the
scorer, harness, probe-sweep and scheduler tests, which now also check that
the records of an earlier run under the same session name are left out and
that a trial is not voided for them; and the `dsl` arm of all four programs
on OMAR's stub backend. With `claude-haiku-5-5`, as pilot trials through the
scheduler on the three machines: Banking and Philosophers in both arms, all
four successes, and the missing-workers probe in both arms, seven runs each.
Every agent of every one of them was metered, six of six in the `agent` arm
and five of five or six of six in the `dsl` arm, all on `claude-haiku-5-5`
(Banking: about 85,000 output tokens and $1.00 in the `agent` arm, about
10,000 and $0.04 in the `dsl` arm; Philosophers: about 118,000 and $2.36,
about 8,500 and $0.04). A run whose sweep and runner were killed mid-trial
left six agents: clearing the machine ended them one at a time, and all six
records were written. Read again with this tag's reader, the three v9 trials
voided for their model each show their own five or six agents, all on
`claude-haiku-5-5`, and 5, 10 and 16 earlier records left out.

*First run under this tag:* `claude-haiku-5-5` on the same three machines,
cleared: Philosophers, Banking, BoundedBuffer, scatter-gather and missing
workers, both arms, each machine taking every third pick of one shuffled
schedule, stopping at 2026-11-25 00:00 UTC.

*Second run under this tag* (added 2026-11-23, before it started):
`gpt-6.1-sol` on the four machines that had been running it under
`prereg-v8`. That run was stopped by hand at 22:12 UTC on 2026-11-23, six
hours in, so that Codex is measured under the same tag as Claude. Its 122
trials, all of them successes in both arms, are published under `prereg-v8`
and are not pooled with this tag's.

For Codex this tag differs from `prereg-v8` in two things: each `agent`-arm
agent starts in an empty folder of its own, as each `dsl`-arm agent always
did, and a run's agents are ended one at a time. Codex keeps no record of
use that the harness reads, so the token and cost columns of its trials are
empty (Analysis says what is reported for Codex).

Before the run, at the tagged commit: the no-model tests on one of the four
machines (the runner's 119 tests, the scorer, harness, probe-sweep and
scheduler tests, and the `dsl` arm on OMAR's stub backend); pilot trials of
Banking, Philosophers and BoundedBuffer in both arms through the scheduler,
all six successes; and a run whose sweep and runner were killed mid-trial,
whose six agents, each found running in its own folder, the clearing of the
machine ended one at a time.

The run: Philosophers, Banking, BoundedBuffer and Philosophers-90, both
arms, each machine taking every fourth pick of one shuffled schedule,
stopping at 2026-11-25 00:00 UTC or at 98% of the week's Codex use,
whichever comes first. That use stood at 7% when the run started, at 22:40
UTC. By what the `prereg-v8` trials used, the rest of the week does not
cover every planned trial: each cell is reported at the n it reaches, and
one short of its planned n is called underpowered.

**`prereg-v11`, 2026-11-26: a longer job, and its test named first.** The
`prereg-v10` runs stopped at their deadline with every cell short of its
planned n. On `claude-haiku-5-5` some `agent`-arm trials failed and no
`dsl`-arm trial did. On `gpt-6.1-sol` nothing failed in either arm,
Philosophers-90 included. This tag was written after those results were read,
and because of them: the 30-round jobs are too short to tell the arms apart.

1. *A longer job on Haiku.* Philosophers-90 on `claude-haiku-5-5`, both arms,
   30 trials each, on one of the three machines, stopping at 2026-11-29 00:00
   UTC. It is reported beside the `prereg-v10` runs and never pooled with
   them. Longer versions of Banking and BoundedBuffer may follow under a later
   tag, entered here before they start.
2. *The primary test, named now:* the 90-round benchmarks that run by the
   stop, together, stratified by benchmark (Analysis).
3. *No trial starts past the deadline.* Under `prereg-v10` three did, with a
   usage limit still on, and were excluded by the limit rule.
4. *The machine's model is checked.* The scheduler refuses a tier on a machine
   whose Claude Code or Codex is set to another model. There are tiers for
   `gpt-6.1-terra` and `gpt-6-luna`; neither is run at this tag.
5. *A shorter pre-registration.* Its history moved to this file. No rule
   changes but the ones in this entry.

Noted late, about earlier runs: Haiku scatter-gather ran on the 8 GiB machines
although its `dsl` arm keeps 10 agents alive, against the 6-agent rule (free
memory never fell below 4.4 GiB). The reasoning effort agents used was to be
read back from session logs and is not reported, because Codex kept almost
none.

*Validated* at commit `eebc78d`, which this tag differs from in this paragraph
only. With no model, on the machine: the runner's 119 tests, the scorer,
harness, probe-sweep and scheduler tests, and both arms of Philosophers-90
with scripted agents and OMAR's stub backend. With `claude-haiku-5-5`, as
pilots: Banking in both arms through the scheduler at that commit, and at an
earlier commit (it differs in documentation, a test's numbers and the model
check) the three 30-round benchmarks in both arms and Philosophers-90 once in
the `dsl` arm and twice in the `agent` arm. All eleven were successes, with
every agent metered on `claude-haiku-5-5`. A Philosophers-90 pilot took about
30 minutes and $17 at list price in the `agent` arm, and 2 minutes and $0.14
in the `dsl` arm.

*Second run under this tag* (added 2026-11-27, before it started):
`claude-haiku-5-5` on the other two machines, Philosophers, Banking and
BoundedBuffer at 30 rounds, both arms, 60 trials planned per arm and
benchmark, each machine taking every second pick of one shuffled schedule,
stopping at 2026-11-27 21:00 UTC. Its primary test, named now: the three
benchmarks together, stratified by benchmark. It is the test `prereg-v10`
could give only after the fact, on new trials. With it there are two tests
at this tag, and each is reported with its own p.

This was decided after the first twelve Philosophers-90 trials, all of them
successes. Philosophers-90 is paused between trials so that this run has the
usage first, and resumes after it under the same stop.

*Third run under this tag* (added 2026-11-27, before it started):
`gpt-6-luna`, Codex's small model, on the four Codex machines:
Philosophers, Banking and BoundedBuffer at 30 rounds, both arms, 60 trials
planned per arm and benchmark, each machine taking every fourth pick of one
shuffled schedule, stopping at 2026-11-29 00:00 UTC or at 98% of the week's
Codex use, whichever comes first. Its primary test, named now: the three
benchmarks together, stratified by benchmark. With it there are three tests
at this tag, and each is reported with its own p. Item 4 above said this
tier would not be run at this tag; this entry changes that.

`gpt-6.1-sol` failed in neither arm under `prereg-v10`. This run asks the
same of a smaller model, as Haiku is on Claude. It was decided while the
second run was under way, with its trials to that point read, and after the
pilot below. As in every Codex run, the token and cost columns are empty.

Before the run, at the tagged commit: the no-model tests on each of the
four machines (the runner's 119 tests, the scorer, harness, probe-sweep and
scheduler tests, and both arms with scripted agents and OMAR's stub
backend), and on one of them a Codex thread started with no model named,
which was given `gpt-6-luna`. As a pilot on `gpt-6-luna`, through the
scheduler: one trial of each benchmark in each arm. The three `dsl`-arm
trials were successes, one after a delivery that failed and was sent again.
Of the three `agent`-arm trials, Philosophers was a success, Banking ended
with wrong final balances, and BoundedBuffer overflowed its buffer and hit
the message cap.

**`prereg-v12`, 2026-12-01: what Codex agents use.** Codex trials had empty
token columns. OMAR deletes an agent's Codex thread as it ends the agent, and
Codex's record of the thread goes with it. While the thread lives Codex does
keep that record, so the harness now reads it every second during a trial and
keeps the last reading of each agent (`CodexMeter` in `run/machine.py`).

1. *Tokens.* A Codex trial's row carries its agents' tokens as Codex counted
   them: input, cached input and output. Codex records no cost, so none is
   given. An agent's last response can be missing from its last reading, in
   either arm.
2. *The model, read back.* The same record names the model each agent ran
   on. As on Claude, a trial with an agent on another model than its cell's
   is voided and run again.
3. *The report* also gives all tokens per trial, and their ratio between the
   arms.

Nothing else changes: the prompts, programs, checker, causes, retries and
exclusions are those of `prereg-v11`.

*Run under this tag* (entered before it starts): `gpt-6-luna` and
`gpt-6.1-sol` on two of the four Codex machines each: Philosophers, Banking
and BoundedBuffer at 30 rounds, both arms, 60 trials planned per arm and
benchmark, each machine taking every second pick of one shuffled schedule,
stopping at 2026-12-02 01:00 UTC or at 98% of the week's Codex use. It is run
to meter Codex and is expected to stop well short of its planned trials. Each
model's test is the one named for the earlier runs: its three benchmarks
together, stratified by benchmark. Its trials are not pooled with those of
earlier tags.

*Validated* on this tag's code before it was committed. With no model, on a
benchmark machine: the runner's 119 tests and the scorer, harness, probe-sweep
and scheduler tests, which now also check that Codex's records are read while
agents live, that the last reading is kept when a record is deleted, and that
an earlier trial's agents are left out. As pilots through the scheduler,
Banking in both arms on each model: every agent was metered (six of six in the
`agent` arm, five of five in the `dsl` arm) and read back on its model. On
`gpt-6-luna` the `agent` arm used 8.9 million tokens and ended with wrong
final balances, and the `dsl` arm used 1.3 million and succeeded. On
`gpt-6.1-sol` both succeeded, on 8.9 million and 1.1 million.

*Before the run started* (added 2026-12-01): its stop is moved to 2026-12-02
12:00 UTC, and it runs on four new machines of the same type and image, two
for each model. No trial had run: the machines first prepared for it powered
themselves off, on a safety timer, before the tag reached GitHub.

**`prereg-v13`, 2026-12-03: the comparison run again, with a `bare` arm in the `agent` arm's place and the `dsl` arm on OMAR's newest code.**
The `agent` arm's results include its harness. Its agents run on OMAR's
`spawn_agent`, get each message as a file that restates their whole job, and
answer by writing a file. A call-by-call record of one Banking run on
`gpt-6.1-sol` shows what that costs: 306 model calls for 95 deliveries, three
a delivery, on a conversation that grew from 17,000 to 36,000 tokens, where a
message and its reply are about 25. A `dsl` run of Philosophers made 65 calls
for its 30 tasks. A plain Codex session answers a short message with one call
of about 14,000 tokens. On Claude Code, OMAR 0.4.4 also holds a `spawn_agent`
agent at the end of each turn until it answers a note about its task. The
record shows no such note on Codex. So the `agent` arm's tokens are not the
cost of self-coordination itself, and the arm is not how a self-coordinating
team would be built without OMAR.

What v13 changes:

1. *The `bare` arm* (PREREGISTRATION.md, "The bare arm") takes the `agent`
   arm's place: the same protocols and delivery loop over plain Codex or
   Claude Code sessions. The `agent` arm is not run.
2. *OMAR.* The `dsl` arm moves from OMAR 0.4.4 to OMAR's main branch at commit
   `1954f56` (2026-12-03), built from source as `omar upgrade dev` builds it.
   It waits 30 seconds for Codex where 0.4.4 waited three, and tells a silent
   agent again after 300 seconds: the two faults the earlier runs found in the
   `dsl` arm. It has no time limit for a run, so the harness ends a `dsl`
   trial two minutes past its limit, as it already did when OMAR did not. The
   programs are unchanged.
3. *Claude Code's prompt suggestions are off* on every machine. OMAR runs
   Claude Code interactively, and Claude Code then makes one more model
   request after each turn to suggest the next prompt. In a recorded Banking
   run on `claude-haiku-5-5` they were 29 of 102 requests, and with them off
   the run used 2.0 million tokens where it had used 3.3 million. The `bare`
   arm's sessions never make them.
4. *Philosophers-90* is run in both arms, 30 trials each.
5. *The report* gives `bare` against `dsl` the tests it gave `agent` against
   `dsl`, and the tokens each arm spent per correct trial.
6. *Model calls are recorded.* `run/record_calls.py` runs beside each run and
   keeps a line for every model call (PREREGISTRATION.md, Analysis). On Claude
   Code that needs its telemetry switched on in the run's environment and sent
   to the recorder on the same machine.

`run/schedule.py` gains `--arms` and `--trials`, and without them runs what it
ran before. The runner gains one field in the line it sends an agent process:
`payload`, the full prompt. The probes' sweeps are untouched, still expect
OMAR 0.4.4's options, and are not run.

*Run under this tag* (entered before it starts): `gpt-6.1-sol` and
`gpt-6-luna` on two machines each, then `claude-haiku-5-5` on the same four
machines as they come free. Philosophers, Banking and BoundedBuffer at 30
rounds, 60 trials planned per arm, and Philosophers-90, 30 per arm, in the
`bare` and `dsl` arms. Each machine takes every second pick of a Codex model's
shuffled schedule and every fourth of Claude's. The Codex runs stop at
2026-12-05 00:00 UTC or at 98% of the week's Codex use, the Claude run at
2026-12-06 00:00 UTC. Each model's test is the one named for the earlier
runs, over its three 30-round benchmarks, with the `bare` arm in the `agent`
arm's place. Its trials are not pooled with those of earlier tags.

*Validated* on this tag's code before it was committed. With no model, on a
benchmark machine: the runner's 119 tests, the scorer, harness, probe-sweep
and scheduler tests, and the new `savina/test_bare.py`. It plays each protocol
through the real delivery loop over a stand-in for each CLI, and checks that
an agent gets its whole prompt once and each later message alone, that a
delivery is charged the difference in its session's running totals, that a
run is scored as the `agent` arm's are, and that a session that gives no
answer is a `runtime` failure.

As pilots through the scheduler, one uncounted trial a benchmark and arm:

- `gpt-6.1-sol`: every run correct. The `bare` runs took 95, 160 and 120
  deliveries, as the `agent` arm's do, and 1.5, 2.6 and 1.9 million tokens
  (Banking, BoundedBuffer, Philosophers), against the `dsl` arm's 1.1, 2.2 and
  1.1 million on either OMAR. Philosophers-90: 336 deliveries and 5.9 million
  tokens, against 3.4 million.
- `gpt-6-luna`: the `dsl` arm on the new OMAR, every run correct, on 1.2, 2.4
  and 1.3 million tokens. The `bare` arm's Banking run was correct, on 1.5
  million.
- `claude-haiku-5-5`, prompt suggestions off: Banking and Philosophers correct
  in both arms; BoundedBuffer correct in the `dsl` arm and not finished in the
  `bare` arm after 157 deliveries (an earlier pilot of it finished correctly).
  The `bare` runs used 2.0, 3.6 and 2.8 million tokens, the `dsl` runs 2.2,
  6.2 and 2.2 million.

Counts were checked against each CLI's own records. On Codex the `dsl` arm's
count equalled the call-by-call record in both runs recorded, and the `bare`
arm's equalled Codex's record of each session in all three pilot runs. On
Claude Code both arms' counts agreed with Claude Code's own telemetry of each
request, once the scheduler's usage-limit checks, which belong to neither arm,
are set aside. The recorder was tried beside one `dsl` Banking run on each
CLI: 64 calls on `gpt-6.1-sol` and 75 on `claude-haiku-5-5`, for 30 tasks.

**`prereg-v14`, 2026-12-04: the same protocol in both arms, a `remind` arm, and rule-breaking tested apart.**
The v13 pilots put plain sessions beside the `dsl` arm for the first time, and
the two arms were not following the same protocol. A `bare` arbitrator or
manager that cannot meet a request refuses it, and the agent asks again: 50 of
a Philosophers run's 120 deliveries, 146 of Philosophers-90's 336 and 33 of
BoundedBuffer's 160. Banking's accounts keep their own balances and credit
each other, which takes 95 deliveries. The `dsl` arm's coordinators have never
refused, and its teller keeps the ledger. Much of the gap those pilots showed
was the protocol, not who coordinates. v13 was tagged and never run.

What v14 changes:

1. *The matched jobs* (PREREGISTRATION.md, "The same protocol in both arms").
   `philosophers-matched`, `philosophers-90-matched`, `boundedbuffer-matched` and
   `banking-matched` give the plain arms' coordinator the protocol the `dsl`
   arm's follows: 70, 190, 130 and 61 deliveries. Each is set against the
   `dsl` arm of its job. The programs and the earlier jobs' prompts are
   byte-for-byte unchanged.
2. *The `remind` arm*: the `bare` arm with a node's protocol repeated after
   every later message. The `agent` arm restated the whole job with every
   message; a plain session is told once.
3. *The earlier protocols* stay in the `bare` arm: 20 trials each, 10 for
   Philosophers-90.
4. *Tests.* Primary: `bare` against `dsl` over the three 30-round matched jobs.
   Secondary: the `remind` arm the same way, the 90-round job and the earlier
   protocols job by job, and every test again over the trials that broke a
   rule. OMAR tells a silent agent again and a plain session is not asked
   twice, so a trial lost to a dropped message says less than one that broke
   a rule. Both count in the primary test.
5. *Plain Claude Code sessions run without `ScheduleWakeup`, `CronCreate` and
   `Monitor`.* In a pilot a session set itself a 20-minute wake-up, its call
   stayed open, and the run stood still until its two-hour limit.
6. *Scoring the matched jobs.* The matched Banking's balances are read from the
   teller's answer. An item leaves the matched BoundedBuffer's buffer in the turn
   that hands it out: read at delivery, a correct manager could be shown
   holding four. The scorer has always counted an item given to a consumer
   that still holds one as a broken rule; PREREGISTRATION.md now names it.
7. *OMAR.* The `dsl` arm moves to OMAR's main branch at commit `b14a075`
   (2026-12-04). It has two changes we proposed from the v13 pilots' call
   records, both merged by OMAR's maintainers: omar-os/omar#489 ends a Claude
   Code agent's turn when its completion is accepted, and omar-os/omar#491
   lets an agent give its results in the call that completes its task. The
   programs are unchanged.

`savina/sweep.py` gains `--arm remind` and the matched jobs, and
`run/schedule.py` runs `--arms bare,remind,dsl`. The report gives ratios to
two decimals.

*Pilots*, uncounted, three runs a job in the `bare` arm unless said. On the
matched jobs `claude-haiku-5-5` was correct in 1 of 3 Philosophers runs (two
were lost to a philosopher's empty or unaddressed first reply), 3 of 3 of
BoundedBuffer and of Banking, and its one 90-round run. `gpt-6-luna` was
correct in 1 of 3, 1 of 3 and 2 of 3, and not at 90 rounds; three of its six
failures broke a rule, and in the others the run went quiet. With reminders,
on the earlier protocols, Haiku was correct in 7 of 10 runs against 5 of 10,
and luna in 5 of 10 either way. The matched arbitrator's rule was reworded
once, after Haiku's arbitrator misread it in two of three runs.
`gpt-6.1-sol`'s provider did not answer during the pilots.

*Run under this tag* (entered before it starts): `gpt-6.1-sol` and
`gpt-6-luna` on two machines each, then `claude-haiku-5-5` on all four. A
model runs 700 trials: 60 of each job in the `dsl` arm and of each matched
job in the `bare` and `remind` arms (30 at 90 rounds), and 20 of each earlier
protocol in the `bare` arm (10 at 90 rounds). The Codex runs stop at
2026-12-08 00:00 UTC or at 98% of the week's Codex use, the Claude run at
2026-12-09 00:00 UTC.

*Validated* before the tag: the tests that need no model on each machine,
then one uncounted trial of every cell through the scheduler, 16 a model.
The `dsl` arm was correct in all 12 runs. In the plain arms `gpt-6.1-sol` was
correct in 12 of 12, `claude-haiku-5-5` in 10 and `gpt-6-luna` in 8; three of
the six failures broke a rule and three went quiet. Every correct matched run
took its 61, 70, 130 or 190 deliveries. Where both were correct, a matched
`bare` run used 0.91 to 1.05 times the `dsl` run's tokens on Codex and 1.28
to 1.78 times on Claude Code. The recorder's token count was within 2% of the
harness's in every trial.

**`prereg-v15`, 2026-12-15: Philosophers at three lengths.**
In the trials under `prereg-v14` the `dsl` arm's share of the `bare` arm's
tokens was smaller on Philosophers at 90 rounds than at 30, on every model.
That was read after the run, in trials sized for another test. v15 asks it
before the run and adds a longer job.

What v15 changes:

1. *A 270-round job.* `philosophers-270` (54 meals each) in the `dsl` arm and
   `philosophers-270-matched` in the plain arms: 550 deliveries, cut at 2,200,
   with a time limit of 28,800 s. The prompts and programs of the 30- and
   90-round jobs are byte-for-byte unchanged, and so is `versions.env`.
2. *One run at three lengths.* Philosophers at 30, 90 and 270 rounds, 20
   trials an arm at each length, in one shuffled order, so the lengths are
   compared inside one run. No earlier protocol is run.
3. *Tests.* Primary, for each model: the share of the `bare` arm's tokens that
   the `dsl` arm saves is larger at 270 rounds than at 30, by a one-sided
   bootstrap test. Secondary: each step between lengths, the `remind` arm,
   tokens per correct trial, cost on Claude Code, and each length's tests of
   failures. Twenty trials a cell is below the floor of 30 for a test of
   failures, which is why those are secondary here.
4. *The `remind` arm at 270 rounds* is expected to fill its arbitrator's
   session to about what `claude-haiku-5-5` holds. Whatever the session or
   its CLI then does is the arm's outcome.
5. *A pause.* A run waits between trials while the file `~/.omar-bench-pause`
   is on its machine. The order of trials does not change.

`run/schedule.py` keeps a unit in one arm when it is named `name:arm`.
`run/report.py` takes the run's `--trials` and prints the savings by length.

*Run under this tag* (entered before it starts): `claude-haiku-5-5` on four
machines, then `gpt-6.1-sol` and `gpt-6-luna` on two of them each: 180 trials
a model. Every run stops at 2026-12-24 00:00 UTC.

*Validated* before the tag: the tests that need no model on each machine, and
the 270-round program on OMAR's stub backend, where all 270 meals were eaten
and no rule was broken. Then one uncounted trial of each new cell on
`claude-haiku-5-5`. The `dsl` and `bare` runs were correct, in 166 s and
1,227 s, and the `bare` run took its 550 deliveries. In the `remind` run every
meal was eaten and no rule was broken, but its arbitrator, at 196,000 tokens,
would not write out the answers, and the run did not finish. The `dsl` run
used 11.5M tokens, the `bare` run 22.7M and the `remind` run 36.3M. The
recorder's token count equalled the harness's in all three. Claude Code priced
a call about five times higher once its prompt passed about 100,000 tokens,
which only the plain arms' arbitrators reach; cost is reported as the CLI
gives it.
The Codex models' new cells are tried the same way, uncounted, before their
runs start.

**`prereg-v16`, 2026-12-17: the Codex runs again, with Codex's plugins feature off.**
Found on 2026-12-16, in the first hours of the Codex runs under `prereg-v15`.
Those runs repeat cells of `prereg-v14`, and the plain arms were taking far
fewer tokens than the same cells had, while the `dsl` arm took the same. The
cause is in Codex CLI 0.162.0, not in either arm's coordination.

A plain agent on Codex is a session resumed for each message (`codex exec
resume`). With the CLI's `plugins` feature on, the list of skills a session is
given changes back and forth between two versions, of about 1,650 and 500
tokens, and each change is added to the session, where every later call reads
it again. In one 270-round run under `prereg-v15` the arbitrator's session was
sent the list 72 more times. How often it happens varies from run to run, and
our scheduler's readings of Codex's usage make it more frequent. OMAR's agents
are sessions that stay open, and are given the list once. Claude Code sessions
are not affected.

So the plain arms' tokens in every Codex run to `prereg-v15` are too high, by
an amount that grows with a run's deliveries. How much is reported with those
runs' results. Their counts of correct runs are as measured.

What v16 changes:

1. *Codex's `plugins` feature is off* for every Codex session on the machine,
   in both arms (`infra/codex-config.toml`). The scheduler refuses a Codex
   tier where it is on.
2. *Every plain Codex trial records* how many lists its sessions were sent
   after their first (`skills_again`, read from each session's own file). A
   trial with any is listed as not counted, under harness, and run again.
3. *The Codex runs are made again*, for `gpt-6.1-sol` and `gpt-6-luna`: the
   `dsl` arm of Banking, BoundedBuffer, Philosophers, Philosophers-90 and
   Philosophers-270, and the `bare` and `remind` arms of their matched jobs,
   with the trials of `prereg-v14` and `prereg-v15` (60, 30 and 20). The tests
   are those tags'. Nothing else changes.

The Codex runs under `prereg-v15` were stopped by us on 2026-12-16, between
trials, at 88 of 360 trials. They are published and enter no test. That tag's
Claude run was complete and stands.

*Run under this tag* (entered before it starts): `gpt-6.1-sol` and
`gpt-6-luna` on two machines each, 690 trials a model, until 2026-12-24 00:00
UTC.

*Validated* before the tag: the tests that need no model on each machine.
With the feature on, a plain session resumed 40 times was sent the list again
2 to 14 times; with it off, two sessions resumed 100 times each, beside a
reader of Codex's usage, were sent none. One uncounted 30-round Philosophers
trial in the `dsl` and `bare` arms on each model was correct, and the `bare`
trials recorded no list sent again. One uncounted trial of every cell is run
on each machine before its counted run starts, which begins only if every
plain trial among them recorded none.

**`prereg-v17`, 2026-12-22: the Claude runs again, with plain sessions started as OMAR starts its own agents; Opus.**
Found on 2026-12-18, by reading how OMAR starts a Claude Code agent
(`src/manager/mod.rs` and `src/backend/claude.rs` at the pinned commit), and
checked on 2026-12-22 against the command lines of live agents. OMAR starts
its agents with eleven tool names switched off (`ScheduleWakeup`,
`TaskReminder`, `task_reminder`, `scheduled_tasks`, `Task`, `task`, `Agent`,
`agent`, `subagent`, `dispatch_agent`, `Workflow`) and with no permission
prompts. To `prereg-v15` a plain session was started with `ScheduleWakeup`,
`CronCreate` and `Monitor` off and Claude Code's default permissions. Two
things follow for the Claude runs to `prereg-v15`, and neither is
coordination:

- *Failures.* A plain agent could call Claude Code's sub-agent tool, `Agent`,
  and OMAR's agents could not. Plain agents called it in 15 trials of the
  matched jobs under `prereg-v14` and `prereg-v15`, and 12 of those failed.
- *Tokens.* Claude Code describes each tool it offers in every request. With
  Claude Code 2.1.326, `Agent` and `Workflow` take about 4,360 tokens
  together, so every call of a plain session read that much more than it
  would have with OMAR's list. That is about a fifth of a plain arm's tokens
  on the 30-round jobs and about a tenth at 270 rounds.

Permissions made no difference that we can find: on one machine 1 of 695
shell commands run by plain agents was refused, and the permission switch
does not change the size of a request. Claude Code's memory was on in both
arms and nothing was saved in either.

How much each of these changed the earlier results is reported with them.

What v17 changes:

1. *A plain Claude Code session is started with OMAR's own list* of tools
   switched off, word for word, and with no permission prompts
   (`savina/bare_agents.py`). `CronCreate` and `Monitor` stay off as before.
   Codex sessions are not changed.
2. *Tool calls are recorded.* The Claude Code recorder keeps the name and the
   outcome of every tool call in both arms (`tools.jsonl`), and a watcher
   keeps the options each Claude Code process was started with
   (`run/watch_launch.py`, `launch.json`).
3. *The Claude runs are made again* for `claude-haiku-5-5`, with the cells and
   trials of `prereg-v16` and its tests. This tag's comparisons replace those
   of the Claude runs under `prereg-v14` and `prereg-v15`.
4. *`claude-opus-5-5` is run for the first time* (tier `opus55`): Banking,
   BoundedBuffer and Philosophers at 30 rounds, 20 trials a cell, three arms.
   No primary test is named for it. The check for a usage limit asks the
   run's own model.

*Run under this tag* (entered before it starts): `claude-haiku-5-5` on three
machines, 690 trials; `claude-opus-5-5` on one, 180 trials; until 2026-12-26
00:00 UTC.

*Validated* before the tag: the tests that need no model on each machine. One
uncounted trial of each arm of Banking, BoundedBuffer and Philosophers on
Haiku and of Philosophers on Opus: all twelve correct, every agent metered
and on its model. The watcher saw every OMAR agent started with the list
above and every plain session with the same list followed by `CronCreate`
and `Monitor`, both with no permission prompts. A plain session's first
request was about 12,600 tokens on Haiku, against about 17,200 under
`prereg-v14`. One uncounted trial of every cell is run on each machine before
its counted run starts, which begins only if they are fit.

**`prereg-v18`, 2026-12-22: the final run: OMAR's current main with one fix, and both arms run and measured alike.**
The runs so far measured OMAR at a commit of 2026-12-04. Since then OMAR
changed how it runs an agent: it no longer starts the CLI's terminal
interface but speaks the CLI's machine protocol to a process it keeps open.
And more than once a plain arm's tokens turned out to hold something that was
not coordination, found after the run. This tag settles both, and is the last.

What v18 changes:

1. *OMAR* is pinned at `77ceb8e` with `infra/omar-reply-hand-in.patch`. The
   patch has an agent's reply hand its task in, in place of a tool call: Codex
   calls its model once more after any tool call, and those calls came back
   empty and took 45% to 49% of OMAR's tokens in the Codex runs under
   `prereg-v16`. OMAR checks a reply as it checks a completion, and sends a
   refused one back. The patch also stops sending a task's inputs twice.
2. *A plain agent is run as OMAR runs its own* (`savina/bare_agents.py`): one
   process of the CLI for the whole run and a turn for each message, in place
   of a process for each message. Its tokens on Codex did not change with
   this.
3. *One meter for every arm* (`run/tap.py`), in place of three ways of reading
   usage. It passes the CLI's protocol through and notes every model call. It
   replaces the recorder of `prereg-v13`.
4. *A parity check before every counted run* (`run/parity.py`, and
   `audited` in `run/schedule.py`). Each fault this study has had in its
   comparisons is a test the check has to fail (`run/test_parity.py`).
5. *The primary test of tokens* is of the claim itself: the share of a plain
   agent team's tokens that OMAR saves, over a model's jobs (`savings` in
   `run/report.py`). Whether it grows with length is now secondary.
6. *All four models under one tag.* The Claude runs under `prereg-v17` were
   stopped by us after 38 Haiku and 5 Opus trials, since they measured the
   older OMAR. They are published and enter no test.

*Run under this tag* (entered before it starts): Haiku on three machines and
Opus on one, then `gpt-6-luna` on two and `gpt-6.1-sol` on two, until
2026-12-28 00:00 UTC. Each model's counted trials start on a machine only
after one uncounted trial of each arm of the three 30-round jobs is scored,
metered and at parity there.

*Validated* before the tag:

- *The patch.* OMAR's nine integration tests that hand tasks in pass with it.
  Of its unit tests 1,052 pass; two in other parts of OMAR fail when the
  machine is loaded and pass by themselves. Four machines built the same
  binary. An earlier draft hung one uncounted trial: a reply that set both of
  two outputs of which a task may set one was refused, and what it had set
  stayed and refused every later reply. A refused reply now leaves nothing
  behind, and a test holds that case.
- *The harness.* Its tests pass on a machine. The plain arms ran the 270-round
  job through the new driver on Haiku and `gpt-6-luna`, 550 deliveries each,
  every agent metered.
- *The four models.* One uncounted trial of each arm: of the three 30-round
  jobs on Haiku and both Codex models, and of Philosophers on Opus. The
  parity check passes on all four.

**`prereg-v18-opus56`, 2026-12-22: Opus 5.6 in place of Opus 5.5 in the final run, and a second count of failures.**
Nothing else in the final run changes.

1. *`claude-opus-5-6`* (tier `opus56`) takes the place of `claude-opus-5-5`,
   with its jobs, trials and tests, because it is newer. `claude-opus-5-5` was
   stopped by us after 127 of 180 trials. They are published and enter no test.
2. *A second count of failures* (`savina/reread.py`), beside the registered
   one. Reading failed runs showed that some had gone right: the checker did
   not take a message the other agent had understood. This has been so since
   `prereg-v14` and can only have counted against the plain arms.

*Run under this tag* (entered before it starts): 180 trials on one machine,
until 2026-12-28 00:00 UTC. They start only after one uncounted trial of each
arm of the three jobs is scored, metered and at parity there.

*Validated* before the tag: the scheduler's tests and the checkers' tests. The
pinned Claude Code answers as `claude-opus-5-6`.

**`prereg-v19`, 2026-12-27: OMAR against two shared message boards, on a public OMAR.**
A new comparison beside the final run, which stands as registered.

1. *`board-named` and `board-handoff`* (`savina/board.py`) are the arms OMAR is
   set against: plain agents on one shared board, with and without a
   coordinator. The first has the rules of the final run's plain agents; the
   second is the strongest board we could build.
2. *OMAR* is main at `c48f879` with pull requests 712 and 714 as one patch.
   Applied, it gives the tree `44747f6`, the same as merging the two.
3. *Two Codex models* and the final run's five jobs. Trials per arm: 120 of each
   30-round job on `gpt-6-luna`, where a small difference in failures has to
   show, and 50, 20 and 10 (30, 90 and 270 rounds) on `gpt-6.1-sol`, whose
   trials hardly vary.
4. *The report* also tests what OMAR saves of an arm's cost at list price, and
   prints the saving over the right trials alone, the interval of the
   difference in failures (boards) and the wrong answers to meals and items,
   which the plan for the final run promised and the report left out. There were
   none in any arm. The final run's two report files are made again with these
   lines; no other line in them changes.

*Run under this tag* (entered before it starts): `gpt-6-luna` on one machine
and `gpt-6.1-sol` on another, until 2027-01-03 00:00 UTC. A model's counted
trials start only after one uncounted trial of each arm of the three 30-round
jobs is scored, metered and at parity there.

*Validated* before the tag: both machines built OMAR from public code with the
tree named above. The tests of the scheduler, the report and the boards pass.
Uncounted trials of all three arms were scored and metered on both models. The
rules of `board-handoff` were written in them, and none of them counts.

**`prereg-v19-again`, 2026-12-28: the usual board's runs that our code cut short, and what failed runs used.**
Written while `prereg-v19` was running. Nothing in that run changes. We found
both faults while checking the meter, before looking at any result but the runs
that showed them.

1. *A board that stays empty.* The plan has the board call its agents again
   when nobody is left to call. The code did so only once something had been
   posted. A `board-named` run whose coordinator answers its first turn with a
   wait therefore ended there: 5 of the first 25 Banking runs on `gpt-6-luna`,
   and no run of another job. `board-handoff` starts with a post, so it cannot
   happen there. These runs stay, as failures. After the run each is made once
   more with the board fixed (one condition in `savina/board.py`), and
   `run/report.py --again` puts the new ones in their place.
2. *What failed runs used.* The plan counts failed runs with all they used. The
   report left a board run out if it ended before every agent had a turn. It
   now takes these in.

*Run under this tag* (entered before it starts): as many `board-named` runs as
`prereg-v19` ended on an empty board, each on the same model, job and machine,
until 2027-01-03 00:00 UTC. They start only after uncounted trials are scored,
metered and at parity there, as before.

**`prereg-v19-again-2`, 2026-12-28: the strongest board's runs in which our code called an agent for nothing.**
Written while `prereg-v19` was running. Nothing in that run changes. We had
seen early results by then, so the rule below goes by the fault alone, never by
how a run came out.

Every post in `board-handoff` ends with the state of the job, such as 'buffer:
none; free: @4, @5; answered: 22'. Agents are told that a line that starts with
@K calls node K. Our code also cut this line at the second '@', took the rest
for a call to node 5, and showed the next agents the state without it. It
happened in 4 of the first 57 BoundedBuffer runs on `gpt-6-luna` and in no
other job, board or model. In three it cost one or two calls. In the fourth the
agents had miscounted and could not stop, and the board then called one of them
541 times for nothing, until the turn limit. That run used 21 million tokens,
where others use 0.9 million, which would make OMAR look better than it is.

These runs stay as they are. After the run each is made once more, right or
wrong, with such a list left whole (`apart` in `savina/board.py`), and
`run/report.py --again` puts the new ones in their place. `run/again.py` lists
the runs with either fault. We report both counts and quote the one with the
new runs.

*Run under this tag* (entered before it starts), in place of the runs
`prereg-v19-again` names: the runs with either fault, each on the same model,
job and machine, until 2027-01-03 00:00 UTC. They start only after uncounted
trials are scored, metered and at parity there, as before.
