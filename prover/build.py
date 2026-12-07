#!/usr/bin/env python3
"""Build what the prover study runs (prover/README.md): for every problem, the OMAR program and the prompt that
runs the same workflow from its authors' README.

  python3 prover/build.py            every problem and the order of the runs, into prover/build/
  python3 prover/build.py --sample   their own sample problem only, for a check that counts for nothing

The workflow is the Agent Management Science authors' prover as they publish it (agent-sciences/systems,
prover/, pinned below by commit): explore apart, prove as a team over rounds, and an outside judge with one
retry. Their `system.json` gives the OMAR program its steps and their texts: the wiring decides who sees what,
and each agent's lifetime decides what it remembers. The other side is handed their README, after the sentence
their own "Run this agent system" section uses.

Nothing of theirs and no problem is kept in this repository. Their files and MathArena's problem sets are read
when this runs and cached outside it (PROVER_CACHE, by default ~/.cache/omar-prover), with the papers' answers,
which must never reach a machine that runs agents. What was read is pinned by checksum in inputs.sha256: written
by the first build, and a later build that reads anything else stops.
"""
import hashlib
import json
import os
import random
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("PROVER_CACHE") or os.path.expanduser("~/.cache/omar-prover")
PIN = "79e1c34a69dd0d17d63543fe8b031bc8c91c06d3"  # agent-sciences/systems, 2026-12-02
THEIRS = f"https://raw.githubusercontent.com/agent-sciences/systems/{PIN}/prover/"
# Their README has the session fetch it by URL. The agents here have no internet, so it is pasted in whole.
PASTE_IN = "Please run the agent system defined below, using the inputs provided.\n\n{readme}\n\nProblem: {problem}\n"
SETS = ("https://datasets-server.huggingface.co/rows?dataset=MathArena/arxivmath-{}"
        "&config=default&split=train&offset=0&length=100")
# The 23 problems the AMS authors report: MathArena's set (September and October 2026) and the problem's number.
PROBLEMS = ([("0926", n) for n in (1, 9, 12, 25, 30, 37, 41, 43, 48)]
            + [("1026", n) for n in (11, 13, 15, 22, 24, 28, 29, 33, 38, 39, 40, 41, 42, 45)])
SEED, PASSES = 20261204, 4


def cached(name, url):
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as page, open(path, "wb") as f:
            f.write(page.read())
    return path


def system():
    return json.load(open(cached(f"system-{PIN[:7]}.json", THEIRS + "system.json")))


def indent(text, pad):
    return "\n".join((pad + line) if line else "" for line in text.splitlines())


CHAIR = r"""
        const M: usize = @M@;
        const K: usize = @K@;
        const ROUNDS: i64 = @R@;
        const RETRIES: i64 = @RETRIES@;
        // Each attempt has agents of its own, so a retry starts from new conversations and new workspaces.
        let now = (self.attempt - 1) as usize;
        let candidates = [@C@];
        let notes = [@N@];
        let proofs = [@PROOFS@];
        let accepts = [@ACCEPTS@];
        let rejects = [@REJECTS@];
        let mut to_writer: Option<String> = None;
        let mut to_judge: Option<String> = None;
        let mut cand: Vec<String> = vec![@CAND@];
        let mut note: Vec<String> = vec![@NOTE@];
        let mut to_explorers: Option<String> = None;
        let mut to_members: Vec<Option<String>> = vec![None; K];
        // The run starts: every explorer gets the problem and nothing else.
        if start.is_some() {
            to_explorers = Some(format!("Problem: {}", problem));
        }
        // Candidates come in one explorer at a time. Once all are here the team's first round starts, and each
        // member works it alone.
        for (i, text) in candidates[now].iter().enumerate() {
            if let Some(text) = text {
                cand[i] = text.clone();
                self.got |= 1 << i;
            }
        }
        if self.step == 0 && self.got == (1i64 << M) - 1 {
            self.step = 1;
            self.got = 0;
            self.cands = cand.iter().enumerate().map(|(i, c)| format!("Explorer {}:\n{}", i + 1, c))
                .collect::<Vec<_>>().join("\n\n");
            for brief in to_members.iter_mut() {
                *brief = Some(format!("Round 1 of {}.\n\nProblem: {}\n\n@CANDIDATES@:\n\n{}", ROUNDS, problem, self.cands));
            }
        }
        // A round's notes come in one member at a time. Between rounds each member is shown the others' notes. After
        // the last round one fresh agent writes the result up.
        for (i, text) in notes[now].iter().enumerate() {
            if let Some(text) = text {
                note[i] = text.clone();
                self.got |= 1 << i;
            }
        }
        if self.step >= 1 && self.step <= ROUNDS && self.got == (1i64 << K) - 1 {
            self.got = 0;
            if self.step < ROUNDS {
                self.step += 1;
                for i in 0..K {
                    let peers = (0..K).filter(|&j| j != i).map(|j| format!("Member {}:\n{}", j + 1, note[j]))
                        .collect::<Vec<_>>().join("\n\n");
                    to_members[i] = Some(format!("Round {} of {}. Your teammates' notes from the round before:\n\n{}",
                                                 self.step, ROUNDS, peers));
                }
            } else {
                self.step = ROUNDS + 1;
                let all = note.iter().enumerate().map(|(i, n)| format!("Member {}:\n{}", i + 1, n))
                    .collect::<Vec<_>>().join("\n\n");
                to_writer = Some(format!("Problem: {}\n\n@CANDIDATES@:\n\n{}\n\nThe team's notes from its last round:\n\n{}",
                                         problem, self.cands, all));
            }
        }
        // The judge gets the problem and the write-up, and nothing of how it was made.
        if let Some(text) = &proofs[now] {
            self.last = text.clone();
            to_judge = Some(format!("Problem: {}\n\n@PROOF@:\n\n{}", problem, text));
        }
        if let Some(why) = &accepts[now] {
            verdict = Some(format!("ACCEPT on attempt {}: {}", self.attempt, why));
            result = Some(self.last.clone());
            request_stop();
        }
        if let Some(why) = &rejects[now] {
            if self.attempt <= RETRIES {
                // Back to exploring, with only what the judge ruled out.
                self.attempt += 1;
                self.step = 0;
                self.got = 0;
                to_explorers = Some(format!("Problem: {}\n\nA judge rejected an earlier attempt. What it ruled out, and why. Explore genuinely different directions.\n\n{}", problem, why));
            } else {
                verdict = Some(format!("REJECT after {} attempts: {}", self.attempt, why));
                result = Some(format!("No proof was accepted in {} attempts. The judge's last objections:\n\n{}", self.attempt, why));
                request_stop();
            }
        }
        @KEEP@
        @SEND@
"""


def render(problem, backend="Codex", verdict="(accept | reject)"):
    """`verdict` is the judge's contract. A stub agent cannot choose between two effects, so a dry run fixes
    it to `accept` or to `reject`."""
    explore, prove, judge = system()["steps"]
    assert (explore["kind"], prove["kind"], judge["kind"]) == ("parallel", "team", "check"), "not the prover's shape"
    retry = judge["retry"]
    assert retry["targetStepId"] == explore["id"] and judge.get("evaluators", 1) == 1
    m, k, rounds = explore["members"], prove["members"], prove["rounds"]
    assert len(prove["roles"]) == k and '"""' not in problem
    assert not any(c in "".join(prove["roles"]) for c in '"\\'), "a role is written as a plain string"
    xs, ts, attempts = range(1, m + 1), range(1, k + 1), range(1, retry["maxRetries"] + 2)

    explorer = f'''team Explorer[agent : {backend} per task]
{{
    input brief : string
    output candidates : string

    // @title {explore["name"]}
    // @desc Works alone on the problem, and after a rejection on what was ruled out. Sees no other explorer's work.
    task agent(brief) -> candidates """
        {explore["task"]}

        Set `candidates` to your answer.

        $(brief)
    """
}}'''
    member = f'''team Member(role : string)[agent : {backend} per {rounds} tasks]
{{
    input brief : string
    output note : string

    // @title {prove["name"]}, one round
    // @desc One member of the team. It keeps one conversation across an attempt's rounds, and starts a new one for a retry.
    task agent(brief) -> note """
        You are one of {k} members of a team. {prove["task"]}

        Your role: $(role)

        The team works in {rounds} rounds. In the first you work alone. From the second you are shown your teammates' notes from the round before. Set `note` to your analysis for this round.

        $(brief)
    """
}}'''
    synthesizer = f'''team Synthesizer[agent : {backend} per task]
{{
    input notes : string
    output proof : string

    // @title Write up the team's result
    // @desc A fresh agent each time. Reads the team's last notes and writes one result, keeping what was left unresolved.
    task agent(notes) -> proof """
        You took no part in the team's rounds. Write up its result: the answer it settled on, the full argument, every decisive check, and every objection still open. Where the team left a disagreement unresolved, state it and do not settle it yourself. Set `proof` to the write-up.

        $(notes)
    """
}}'''
    judging = f'''team Judge[agent : {backend} per task]
{{
    input submission : string
    output accept : string
    output reject : string

    // @title {judge["name"]}
    // @desc The outside check. Sees the problem and the write-up, and nothing of how it was made.
    task agent(submission) -> {verdict} """
        You took no part in drafting what follows. {judge["criterion"]}

        Set `accept` to a brief summary of what you verified, or set `reject` to your specific objections and the approaches they rule out.

        $(submission)
    """
}}'''
    code = (CHAIR.replace("@M@", str(m)).replace("@K@", str(k)).replace("@R@", str(rounds))
            .replace("@RETRIES@", str(retry["maxRetries"]))
            .replace("@C@", ", ".join("[" + ", ".join(f"c{a}{i}" for i in xs) + "]" for a in attempts))
            .replace("@N@", ", ".join("[" + ", ".join(f"n{a}{i}" for i in ts) + "]" for a in attempts))
            .replace("@PROOFS@", ", ".join(f"proof{a}" for a in attempts))
            .replace("@ACCEPTS@", ", ".join(f"accepted{a}" for a in attempts))
            .replace("@REJECTS@", ", ".join(f"rejected{a}" for a in attempts))
            .replace("@CAND@", ", ".join(f"self.cand{i}.clone()" for i in xs))
            .replace("@NOTE@", ", ".join(f"self.note{i}.clone()" for i in ts))
            .replace("@CANDIDATES@", explore["outputLabel"]).replace("@PROOF@", prove["outputLabel"])
            .replace("@KEEP@", " ".join([f"self.cand{i} = cand[{i - 1}].clone();" for i in xs]
                                        + [f"self.note{i} = note[{i - 1}].clone();" for i in ts]))
            .replace("@SEND@", "\n        ".join(
                f"if self.attempt == {a} {{ " + " ".join(
                    [f"e{a}{i} = to_explorers.clone();" for i in xs] + [f"m{a}{i} = to_members[{i - 1}].take();" for i in ts]
                    + [f"s{a} = to_writer.take();", f"j{a} = to_judge.take();"]) + " }" for a in attempts)))
    ports = ([f"    input c{a}{i} : string" for a in attempts for i in xs]
             + [f"    input n{a}{i} : string" for a in attempts for i in ts]
             + [f"    input {name}{a} : string" for a in attempts for name in ("proof", "accepted", "rejected")]
             + [f"    output e{a}{i} : string" for a in attempts for i in xs]
             + [f"    output m{a}{i} : string" for a in attempts for i in ts]
             + [f"    output {name}{a} : string" for a in attempts for name in ("s", "j")]
             + ["    output result : string", "    output verdict : string"])
    state = (["    state attempt : int = 1", "    state step : int = 0", "    state got : int = 0"]
             + [f'    state cand{i} : string = ""' for i in xs] + [f'    state note{i} : string = ""' for i in ts]
             + ['    state cands : string = ""', '    state last : string = ""'])
    triggers = ", ".join(["start"] + [f"c{a}{i}" for a in attempts for i in xs] + [f"n{a}{i}" for a in attempts for i in ts]
                         + [f"{name}{a}" for a in attempts for name in ("proof", "accepted", "rejected")])
    effects = ", ".join([f"e{a}{i}?" for a in attempts for i in xs] + [f"m{a}{i}?" for a in attempts for i in ts]
                        + [f"{name}{a}?" for a in attempts for name in ("s", "j")] + ["result?", "verdict?"])
    chair = f'''team Chair(problem : string)
{{
{chr(10).join(ports)}
    timer start(1ms, 0)
{chr(10).join(state)}

    // @title Route the work
    // @desc No model. Hands each step only what it may see: explorers the problem, the team the candidates and
    // each other's notes between rounds, the judge the problem and the write-up. A rejected attempt is followed
    // by one more, with agents of its own, and then the run ends.
    reaction({triggers}) -> {effects} {{={code}    =}}
}}'''
    wiring = ["    chair = Chair(\"\"\"", indent(problem, "        "), "    \"\"\")"]
    for a in attempts:
        wiring += ([f"    x{a}{i} = Explorer()" for i in xs]
                   + [f'    t{a}{i} = Member("{role}")' for i, role in zip(ts, prove["roles"])]
                   + [f"    writer{a} = Synthesizer()", f"    judge{a} = Judge()"])
    for a in attempts:
        for i in xs:
            wiring += [f"    chair.e{a}{i} -> x{a}{i}.brief", f"    x{a}{i}.candidates -> chair.c{a}{i} after 0"]
        for i in ts:
            wiring += [f"    chair.m{a}{i} -> t{a}{i}.brief", f"    t{a}{i}.note -> chair.n{a}{i} after 0"]
        wiring += [f"    chair.s{a} -> writer{a}.notes", f"    writer{a}.proof -> chair.proof{a} after 0",
                   f"    chair.j{a} -> judge{a}.submission", f"    judge{a}.accept -> chair.accepted{a} after 0",
                   f"    judge{a}.reject -> chair.rejected{a} after 0"]
    return (f"// The Agent Management Science prover (agent-sciences/systems at {PIN[:7]}, prover/system.json) as an OMAR\n"
            f"// program, backend={backend}: {m} explorers apart, a team of {k} over {rounds} rounds, one judge, "
            f"{retry['maxRetries']} retry. Generated by build.py.\n"
            + "\n\n".join([explorer, member, synthesizer, judging, chair]) + "\n\nmain Prover {\n" + "\n".join(wiring) + "\n}\n")


def problems():
    """Each problem's statement and its paper's answer, by the name the study gives it (sep-p30, oct-p41)."""
    out = {}
    for edition, n in PROBLEMS:
        rows = json.load(open(cached(f"arxivmath-{edition}.json", SETS.format(edition))))["rows"]
        row = next(r["row"] for r in rows if int(r["row"]["problem_idx"]) == n)
        out[{"0926": "sep", "1026": "oct"}[edition] + f"-p{n}"] = (row["problem"].strip(), row["answer"])
    return out


def plan(names):
    """A pass runs every problem once on each side: the problems in a shuffled order, a problem's two runs one
    after the other, and the side that goes first shuffled so that each leads in half of a pass."""
    rng, rows = random.Random(SEED), []
    for p in range(1, PASSES + 1):
        order = sorted(names)
        rng.shuffle(order)
        first = list((("omar", "prompt") if p % 2 else ("prompt", "omar")) * len(order))[:len(order)]
        rng.shuffle(first)
        rows += [(p, name, side) for name, side in zip(order, first)]
    return rows


def check_inputs(found):
    digest = lambda data: hashlib.sha256(data).hexdigest()
    sums = {"system.json": digest(open(cached(f"system-{PIN[:7]}.json", THEIRS + "system.json"), "rb").read()),
            "README.md": digest(open(cached(f"readme-{PIN[:7]}.md", THEIRS + "README.md"), "rb").read())}
    sums.update({name: digest(problem.encode()) for name, (problem, _) in sorted(found.items())})
    path, text = os.path.join(HERE, "inputs.sha256"), "".join(f"{s}  {name}\n" for name, s in sums.items())
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(text)
    elif open(path).read() != text:
        sys.exit("what was read differs from prover/inputs.sha256: nothing built")


def write(folder, problem):
    os.makedirs(folder, exist_ok=True)
    readme = open(cached(f"readme-{PIN[:7]}.md", THEIRS + "README.md")).read().rstrip("\n")
    for name, text in (("problem.txt", problem + "\n"), ("Prover.omar", render(problem, "Codex")),
                       ("Prover.stub.omar", render(problem, "Stub", "accept")),
                       ("prompt.txt", PASTE_IN.format(readme=readme, problem=problem))):
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)


if __name__ == "__main__":
    out = os.path.join(HERE, "build")
    if "--sample" in sys.argv:
        write(os.path.join(out, "sample"), system()["inputs"][0]["sample"])
        sys.exit(0)
    found = problems()
    check_inputs(found)
    for name, (problem, _) in found.items():
        write(os.path.join(out, name), problem)
    with open(os.path.join(out, "plan.tsv"), "w") as f:
        f.writelines(f"{p}\t{name}\t{side}\n" for p, name, side in plan(found))
    with open(os.path.join(CACHE, "answers.json"), "w") as f:
        json.dump({name: answer for name, (_, answer) in found.items()}, f, indent=1)
    print(f"{len(found)} problems and {PASSES} passes in {out}")
