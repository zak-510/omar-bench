<div align="center">

# omar-bench

**Does coordination owned by a runtime make agent teams fail less than coordination written into their prompts?**

**Pre-registered multi-agent benchmarks on [OMAR](https://omar.rs): same model, same agents, same machines.**

<p align="center">
  <a href="PREREGISTRATION.md">Pre-registration</a>&nbsp; • &nbsp;
  <a href="#benchmarks">Benchmarks</a>&nbsp; • &nbsp;
  <a href="#quick-start">Quick Start</a>&nbsp; • &nbsp;
  <a href="https://omar.rs">omar.rs</a>
</p>

</div>

## Design

Every benchmark runs with OMAR in one arm and with agents that coordinate
themselves in the others; jobs, models and machines are the same. Up to
`prereg-v12` the agents' side is the `agent` arm, built on OMAR's own agent
API. From `prereg-v13` it is the `bare` arm, which needs no OMAR. From
`prereg-v14` the plain arms follow the protocol the OMAR program's coordinator
does, so the coordinator is a model on one side and code on the other.

| Arm | Who coordinates | How |
|-----|-----------------|-----|
| `agent` | The agents | A protocol in their prompts; agents address each other by message |
| `dsl` | OMAR | An OMAR program; agents only do the work they are handed |
| `bare` | The agents | The `agent` arm's protocol and delivery loop, each agent a plain Codex or Claude Code session with no OMAR and no files |
| `remind` | The agents | The `bare` arm, with a node's protocol repeated after every later message |
| `board-handoff` | The agents | Plain sessions on one shared board that holds the state of the job; whoever has done its part posts the new state and calls the next (from `prereg-v19`) |
| `board-named` | The agents | Plain sessions on one shared message board that all of them read, with a coordinator who calls the others (from `prereg-v19`) |

What runs, how many times and how it is scored is fixed in the
[pre-registration](PREREGISTRATION.md) before any counted trial, and every
later change is a new tag with its reason in [CHANGES.md](CHANGES.md).

Every trial is filed under one cause, and the causes are reported apart: a
broken invariant, unfinished work, a lost message, a failure of the machinery
around the agents. A trial the model provider spoiled, one the scorer itself
failed on, or one whose agents ran on the wrong model is listed with its
evidence and run again. Each trial also records the tokens its agents used,
the cost Claude Code works out for them and the model they ran on. The
headings are in [`savina/`](savina/#scoring), and how an agent's reply is read
is in [`runner/`](runner/#action-rules).

## Benchmarks

- **Savina Philosophers**: Five agents share five forks through an arbitrator. Tests mutual exclusion and starvation. Philosophers-90 and Philosophers-270 are the same job three and nine times as long.
- **Savina Banking**: Five accounts and a teller run 30 transfers. Tests consistent shared state.
- **Savina BoundedBuffer**: Three producers and two consumers share a three-item buffer. Tests backpressure.
- **Coordination probes**: Chain, ring, scatter-gather and missing workers, from the original study of July–August 2026.

## Supported Models

| Tier | Model | Agent CLI |
|------|-------|-----------|
| `sol` | `gpt-6.1-sol` | Codex CLI 0.162.0 |
| `luna` | `gpt-6-luna` | Codex CLI 0.162.0 |
| `haiku55` | `claude-haiku-5-5` | Claude Code 2.1.326 |

## Installation

### Prerequisites

- An AWS account and the AWS CLI (runs use EC2 in us-east-2)
- A Codex login, and for Claude a token from `claude setup-token`
- Python 3 on your own machine

Everything else (OMAR, Node.js, Rust and both agent CLIs) is installed on the
benchmark machine at the versions pinned in [`versions.env`](versions.env):
OMAR is built from source at one commit, and Node.js is checked against its
checksum.

## Quick Start

#### Step 1: Launch a machine

```bash
infra/launch.sh <aws-profile>
infra/sync.sh push
```

#### Step 2: Install the toolchain and sign in

```bash
infra/sync.sh ssh
cd omar-bench && sh infra/bootstrap.sh
. ~/omar-rerun.env && codex login --device-auth
```

For Claude, copy the token from `claude setup-token` and run
`infra/claude-token.sh` from your own machine, then `sh infra/claude-onboard.sh`
on the benchmark machine.

#### Step 3: Run

```bash
python3 run/schedule.py --tier sol --units banking --pilot 1     # one pilot trial in each arm
python3 run/schedule.py --tier sol --units philosophers,banking,boundedbuffer --max-agents 6   # a counted run
```

A counted run starts only from a clean, tagged commit with every tool at its
pinned version, and writes under `results/<tag>/`. Without `--units` it runs
every planned cell, some of which need the 32 GiB machine. `--shard 0/2` and
`--shard 1/2` split a run across two machines, `--until` sets its deadline and
`--dry-run` prints what it would take. For a Codex model other than
`gpt-6.1-sol`, run `sh infra/codex-model.sh <model>` first. The command of
every published run is in its manifest under `results/<tag>/`.
`infra/sync.sh pull` brings `results/` back to your machine.

#### Step 4: Read the results

```bash
python3 run/report.py results/<tag>     # reliability by cause, then tokens and cost per trial
```

## Known Issues

- **OMAR 0.4.4 and Codex** (runs to `prereg-v12`): OMAR gives up on a Codex agent's app server that takes more than 3 seconds to answer, so the `dsl` arm can fail to hand tasks to several Codex agents starting at once. Savina trials recover on the pre-registered retry; the probes run on Codex once the fix is released ([omar-os/omar#456](https://github.com/omar-os/omar/issues/456)).
- **Trials before `prereg-v8`**: An audit of the harness found faults in how the agent arm's replies were read and how machines were left between trials. They are fixed at `prereg-v8`. Earlier trials are published under their own tags with the audit's row beside each (`run/audit.py`), and are never pooled with later ones. See [CHANGES.md](CHANGES.md).
- **Codex's `plugins` feature** (runs to `prereg-v15`): A Codex session resumed for each message was sent its list of skills again and again, so the plain arms' tokens on Codex are too high in those runs. The feature is off from `prereg-v16`, where the Codex runs are made again. See [CHANGES.md](CHANGES.md).
- **The `agent` arm's tokens**: They include its harness, which runs agents on OMAR's `spawn_agent` and passes each message as a file. From `prereg-v13` the `bare` arm runs the same protocols without it.

## Repository Layout

| Path | Contents |
|------|----------|
| [`PREREGISTRATION.md`](PREREGISTRATION.md) | Claim, arms, outcomes, trial counts, stopping rule and runs |
| [`CHANGES.md`](CHANGES.md) | Every change to the pre-registration, by tag, with its reason |
| [`savina/`](savina/) | Savina benchmarks: specs, both arms and the checker |
| [`probes/`](probes/) | The original study's coordination probes |
| [`prover/`](prover/) | A second study with rules of its own: one multi-agent workflow coordinated by a prompt and by an OMAR program |
| [`runner/`](runner/) | The agent-arm runner (Rust) |
| `run/` | Trial plan, scheduler, results table, the meter both arms run through, the parity check between them, and the audit of earlier runs |
| `infra/` | Machine launch, setup and sync |
| `results/` | Counted results, by model and machine |

## Tests

None of these uses a model.

```bash
(cd runner && cargo test --release --locked && cargo build --release --locked)
python3 savina/test_check.py      # the scorer
python3 savina/test_harness.py    # runner and scorer together: scripted agents, and a recorded trial replayed
python3 savina/test_bare.py       # the bare and remind arms, over a stand-in for each CLI
python3 savina/test_board.py      # the message board arms
python3 probes/test_sweep.py      # what the probe sweep records, keeps and voids
python3 run/test_schedule.py      # which trials run, count, and are run again
```
