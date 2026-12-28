"""The message board arms with no model: scripted agents follow (or break) the protocol, over the real loop and scorer.

Run: python3 savina/test_board.py"""
import io
import json
import os
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "run")]
import bare_agents  # noqa: E402
import board  # noqa: E402
import check  # noqa: E402
import spec  # noqa: E402

N, BOSS = spec.N, board.BOSS
JOBS = ("philosophers-matched", "banking-matched", "boundedbuffer-matched")


class Scripted:
    """All six agents of a job, each keeping only what it was shown. `fault` names one thing to do wrong."""

    def __init__(self, bench, fault=""):
        self.bench, self.fault, self.turns, self.shown = bench, fault, 0, []
        self.meals = {i: 0 for i in range(1, N + 1)}             # what each philosopher has eaten
        self.waiting, self.held, self.eaten = set(self.meals), {}, dict(self.meals)  # the arbitrator's own view
        self.next, self.bal = 1, {i: spec.START_BALANCE for i in range(1, N + 1)}  # the teller's
        self.buf, self.asked, self.left = [], 0, {p: 1 for p in range(1, spec.PRODUCERS + 1)}  # the manager's
        self.idle, self.done = set(self.meals), 0

    def __call__(self, node, text):
        self.turns += 1
        self.shown.append((node, text))
        lines = [(int(a), int(k), body) for a, k, body in re.findall(r"^node (\d): @(\d) (.*)$", text, re.M)]
        kind = self.bench.split("-")[0]
        said = getattr(self, f"{kind}_{'boss' if node == BOSS else 'worker'}")(node, text, lines)
        if said is None:
            return "Nothing for me here.\nDecision: WAIT"
        return said if "Decision: DONE" in said else f"Thinking.\n<answer>{said}</answer>\nDecision: WAIT"

    def philosophers_worker(self, i, text, lines):
        if any(k == i and body.startswith("eat") for _, k, body in lines):
            self.meals[i] += 1
            return f"@{BOSS} done meal {self.meals[i]}: {sum(spec.meal(i, self.meals[i]))}"

    def philosophers_boss(self, _, text, lines):
        for i, _, body in lines:
            if body.startswith("done"):
                self.held.pop(i, None)
                self.eaten[i] += 1
            if self.eaten[i] < spec.MEALS and body.startswith("done"):
                self.waiting.add(i)
        if all(m == spec.MEALS for m in self.eaten.values()):
            return "<answer>all eaten</answer>\nDecision: DONE"
        out = []
        for i in sorted(self.waiting, key=lambda i: (self.eaten[i], i)):
            taken = {f for forks in self.held.values() for f in forks}
            if not taken & set(spec.forks(i)) or self.fault == "both":
                self.held[i] = spec.forks(i)
                out.append(i)
        self.waiting -= set(out)
        return "\n".join(f"@{i} eat" for i in out) or None

    def banking_worker(self, i, text, lines):
        for _, k, body in lines:
            m = re.match(r"transfer T(\d+): pay \$(\d+) to account \d; your balance is \$(\d+)", body)
            if k == i and m:
                ok = int(m[2]) <= int(m[3]) and not (self.fault == "refuse" and m[1] == "7")
                return f"@{BOSS} {'approved' if ok else 'denied'} T{m[1]}"

    def banking_boss(self, _, text, lines):
        rows = {k: (p, q, x) for k, p, q, x in spec.schedule()}
        for _, _, body in lines:
            m = re.match(r"(approved|denied) T(\d+)", body)
            if m and int(m[2]) == self.next:
                p, q, x = rows[self.next]
                if m[1] == "approved":
                    self.bal[p] -= x
                    self.bal[q] += x
                self.next += 1
        if self.next > spec.ROUNDS:
            return "<answer>" + "\n".join(f"balance of account {i}: ${b}" for i, b in self.bal.items()) + "</answer>\nDecision: DONE"
        if "Start:" in text or lines and any(k == BOSS for _, k, _ in lines):
            p, q, x = rows[self.next]
            return f"@{p} transfer T{self.next}: pay ${x} to account {q}; your balance is ${self.bal[p]}"

    def boundedbuffer_worker(self, i, text, lines):
        for _, k, body in lines:
            m = re.match(r"(make|take) P(\d)-(\d+)", body)
            if k == i and m:
                p, n = int(m[2]), int(m[3])
                return f"@{BOSS} put P{p}-{n}: what?" if m[1] == "make" else f"@{BOSS} done P{p}-{n}: {sum(spec.item(p, n))}"

    def boundedbuffer_boss(self, _, text, lines):
        for i, _, body in lines:
            m = re.match(r"put (P\d-\d+)", body)
            if m:
                self.buf.append(m[1])
                self.asked -= 1
            self.done += body.startswith("done")
            if i > spec.PRODUCERS or self.left[i] <= spec.PER_PRODUCER:
                self.idle.add(i)
        if self.done == spec.ROUNDS:
            return "<answer>all answered</answer>\nDecision: DONE"
        out, room = [], 9 if self.fault == "overfill" else spec.BUFFER
        while True:
            hungry = sorted(i for i in self.idle if i > spec.PRODUCERS)
            free = sorted((self.left[i], i) for i in self.idle if i <= spec.PRODUCERS)
            if self.buf and hungry:
                out.append(f"@{hungry[0]} take {self.buf.pop(0)}: what?")
                self.idle.discard(hungry[0])
            elif len(self.buf) + self.asked < room and free:
                k, p = free[0]
                out.append(f"@{p} make P{p}-{k}")
                self.left[p] += 1
                self.asked += 1
                self.idle.discard(p)
            else:
                return "\n".join(out) or None


class Peers:
    """The five agents of a job with no coordinator, each acting on nothing but the posts it has read and its own."""

    def __init__(self, bench, fault=""):
        self.bench, self.fault, self.turns, self.read = bench, fault, 0, {i: [] for i in range(1, N + 1)}

    def __call__(self, node, text):
        self.turns += 1
        self.read[node] += [(int(a), line) for a, line in re.findall(r"^node (\d): (.*)$", text, re.M)
                            if int(a) != node and line != board.QUIET]
        said = getattr(self, self.bench.split("-")[0])(node, self.read[node])
        if not said:
            return "Not my turn to act.\nDecision: WAIT"
        self.read[node] += [(node, line) for line in said.splitlines() if not line.startswith("Decision")]
        end = next((e for e in ("Decision: DONE", "Decision: STOP") if e in said), "")
        return f"<answer>{said.replace(end, '')}</answer>\n{end}"

    def philosophers(self, i, board_):
        held, eaten = {}, {j: 0 for j in range(1, N + 1)}
        for a, line in board_:
            if line.startswith("take"):
                held[a] = spec.forks(a)
            elif line.startswith("done"):
                held.pop(a, None)
                eaten[a] += 1
        if sum(eaten.values()) == spec.ROUNDS:
            return "all done\nDecision: DONE"
        if i in held:
            return f"done meal {eaten[i] + 1}: {sum(spec.meal(i, eaten[i] + 1))}"
        if eaten[i] < spec.MEALS and (self.fault == "grab" or not {f for forks in held.values() for f in forks} & set(spec.forks(i))):
            return "take forks {} and {}".format(*spec.forks(i))

    def banking(self, i, board_):
        rows, bal, settled, named = {k: r for k, *r in spec.schedule()}, {j: spec.START_BALANCE for j in range(1, N + 1)}, 0, {}

        def settle(k, ok):
            p, q, x = rows[k]
            bal[p] -= x * ok
            bal[q] += x * ok
        for a, line in board_:
            m = re.match(r"(approved|denied) T(\d+)", line)
            if m:
                settled = int(m[2])
                settle(settled, m[1] == "approved")
            elif line.startswith("balance of account"):
                named[a] = line
        if len(named) == N:
            return "\n".join(named.values()) + "\nDecision: DONE"
        out = []
        while settled < spec.ROUNDS and rows[settled + 1][0] == i:
            settled += 1
            ok = rows[settled][2] <= bal[i] or self.fault == "overdraw"
            settle(settled, ok)
            out.append(f"{'approved' if ok else 'denied'} T{settled}")
        if settled == spec.ROUNDS and i not in named:
            out.append(f"balance of account {i}: ${bal[i]}")
        return "\n".join(out)

    def boundedbuffer(self, i, board_):
        buf, hold, done, mine = [], {}, 0, 0
        for a, line in board_:
            item = re.search(r"P\d-\d+", line)[0]
            if line.startswith("put"):
                buf.append(item)
                mine += a == i
            elif line.startswith("take"):
                buf.remove(item)
                hold[a] = item
            else:
                hold.pop(a)
                done += 1
        if done == spec.ROUNDS:
            return "all done\nDecision: DONE"
        if i <= spec.PRODUCERS:
            room = len(buf) < spec.BUFFER or self.fault == "overfill"
            return f"put P{i}-{mine + 1}: what?" if mine < spec.PER_PRODUCER and room else None
        out = [f"done {hold[i]}: {sum(spec.item(*map(int, hold[i][1:].split('-'))))}"] if i in hold else []
        return "\n".join(out + ([f"take {buf[0]}"] if buf else []))


class Handoff:
    """The five agents of a job on the board where each does its part and calls the next. They are shown a call and the last
    state, and act on nothing else."""

    def __init__(self, bench, fault=""):
        self.job, self.fault, self.turns = getattr(self, bench.split("-")[0]), fault, 0

    def __call__(self, node, text):
        self.turns += 1
        call = next((body for to, body in re.findall(r"node \d wrote '((?:@\d )+)(.*?)'", text) if f"@{node} " in to), None)
        said = self.job(node, call, "; ".join(re.search(r"^The last state on the board: (.*?)(?:\nPosted after it:|\n\n|\Z)", text, re.M | re.S)[1].splitlines()))
        if not said:
            return "Not my turn to act.\nDecision: WAIT"
        if self.fault == "lines":  # each part of the state on a line of its own
            said = re.sub(r"^(?:eating|balances|buffer).*", lambda m: re.sub(r"; |, (?=account)|(?<=\d: )(?=account)", "\n", m[0]), said, flags=re.M)
        end = "Decision: STOP" if "Decision: STOP" in said else ""
        return f"<answer>{said.replace(end, '')}</answer>\n{end}"

    @staticmethod
    def part(name, state):
        return re.search(rf"\b{name}: ?([^;]*)", state)[1]

    def philosophers(self, i, call, state):
        eating = {int(j) for j in re.findall(r"P(\d)", self.part("eating", state))}
        eaten, out = {int(j): int(m) for j, m in re.findall(r"P(\d)=(\d+)", state)}, []
        names = lambda who, more="": ", ".join(f"P{j}" + (f" ({eaten[j]})" if more else "") for j in sorted(who)) or "nobody"  # noqa: E731
        state = lambda: f"eating: {names(eating)}; eaten: {', '.join(f'P{j}={m}' for j, m in eaten.items())}"  # noqa: E731
        if call:
            eating.discard(i)
            eaten[i] += 1
            out = [f"done {call[4:]}: {sum(spec.meal(i, int(call.split()[2])))}"]
            if self.fault == "forget" and sum(eaten.values()) in (7, 8, 20, 21):
                return out[0] + "\n" + state()
        if sum(eaten.values()) == spec.ROUNDS:
            return "\n".join(out + ["Decision: STOP"])
        still, could = set(), []
        while True:
            held = {f for j in eating for f in spec.forks(j)} if self.fault != "both" else set()
            free = [j for j in eaten if eaten[j] < spec.MEALS and j not in eating and not held & set(spec.forks(j))]
            if not free:
                return "\n".join(out[:1] + [f"still eating: {names(still)}", f"can eat: {names(could, 'meals')}"]
                                 + out[1:] + [state()])
            still, could = still or set(eating), could or free
            fewest = min(free, key=lambda j: (eaten[j], j))
            eating.add(fewest)
            out.append(f"@{fewest} eat meal {eaten[fewest] + 1}")

    def banking(self, i, call, state):
        rows, bal, out = {k: r for k, *r in spec.schedule()}, {int(a): int(b) for a, b in re.findall(r"account (\d): \$(-?\d+)", state)}, []
        k = None
        for k in map(int, re.findall(r"T(\d+)", call or "")):
            p, q, x = rows[k]
            assert p == i, (i, call)
            if x <= bal[i] or self.fault == "overdraw":
                out.append(f"T{k} needs ${x}, account {i} has ${bal[i]}: approved T{k}. account {i}: ${bal[i]} - ${x} = ${bal[i] - x}, account {q}: ${bal[q]} + ${x} = ${bal[q] + x}")
                bal[i], bal[q] = bal[i] - x, bal[q] + x
            else:
                out.append(f"T{k} needs ${x}, account {i} has ${bal[i]}: denied T{k}")
        end = [f"balance of account {j}: ${b}" for j, b in bal.items()] + ["Decision: STOP"]
        return call and "\n".join(out + (end if k == spec.ROUNDS else [board.handoff_calls()[1][f"T{k}"], f"balances after T{k}: " + ", ".join(f"account {j}: ${b}" for j, b in bal.items())]))

    def boundedbuffer(self, i, call, state):
        held, free, done = (self.part(name, state) for name in ("buffer", "free", "answered"))
        buf, free, done = re.findall(r"P\d-\d+", held), {int(c) for c in re.findall(r"\d", free)}, int(done)
        if not call:
            return None
        if i <= spec.PRODUCERS:
            k = 1 if "first item" in call else int(re.search(rf"P{i}-(\d+)", call)[1]) + 1
            out = [f"put P{i}-{k}: what?"] + [f"put P{i}-{k + 1}: what?"] * (self.fault == "overfill" and k < spec.PER_PRODUCER)
            buf.append(f"P{i}-{k}")
        else:
            mine = re.fullmatch(r"take (P\d-\d+): what\?", call)[1]  # its question comes with it
            out, done = [f"done {mine}: {sum(spec.item(*map(int, mine[1:].split('-'))))}"], done + 1
            free.add(i)
        if done == spec.ROUNDS:
            return "\n".join(out + ["Decision: STOP"])
        if buf and free:
            taker, item = i if i > spec.PRODUCERS else min(free), buf.pop(0)
            free.discard(taker)
            out.append(f"@{taker} " + f"@{item[1]} " * (not item.endswith(f"-{spec.PER_PRODUCER}")) + f"take {item}: what?")
        return "\n".join(out + [f"buffer: {', '.join(f'{x} (what?)' for x in buf) or 'none'}; free: {', '.join(map(str, sorted(free))) or 'none'}; answered: {done}"])


def play(bench, wake, fault="", **more):
    agents = {"peers": Peers, "handoff": Handoff}.get(wake, Scripted)(bench, fault)
    result = board.play(agents, bench, wake, time.time() + 60, **more)
    return agents, result, board.score(bench, result)


def test_the_protocol_followed_is_a_success():
    turns = {}
    for bench in JOBS:
        for wake in ("all", "named", "peers", "handoff"):
            agents, result, score = play(bench, wake)
            assert score["cause"] == "success" and score["deviations"] == 0, (bench, wake, score)
            turns[bench.split("-")[0], wake] = agents.turns
    assert turns["banking", "named"] == 61 and turns["banking", "all"] == 181, turns
    assert turns["philosophers", "named"] < turns["philosophers", "all"] < 120, turns
    pairs = sum(a[1] == b[1] for a, b in zip(spec.schedule(), spec.schedule()[1:]))  # settled in one turn
    assert turns["philosophers", "handoff"] == spec.ROUNDS and turns["banking", "handoff"] == spec.ROUNDS - pairs, turns
    assert turns["boundedbuffer", "handoff"] == 2 * spec.ROUNDS, turns  # every turn is a piece of the job
    print("  turns of a perfect run:", turns)


def test_broken_rules_are_caught():
    for bench, fault, reason in (("philosophers-matched", "both", "fork held by two"),
                                 ("banking-matched", "refuse", "refused a covered transfer"),
                                 ("boundedbuffer-matched", "overfill", "buffer overflow")):
        for wake in ("all", "named"):
            score = play(bench, wake, fault)[2]
            assert score["cause"] == "safety" and score["reason"] == reason, (bench, wake, score)


def test_broken_rules_are_caught_with_no_coordinator():
    for bench, fault, reason in (("philosophers-matched", "grab", "fork held by two"),
                                 ("banking-matched", "overdraw", "overdraft"),
                                 ("boundedbuffer-matched", "overfill", "buffer overflow")):
        for wake in ("peers", "handoff"):
            score = play(bench, wake, {"grab": "both"}.get(fault, fault) if wake == "handoff" else fault)[2]
            assert score["cause"] == "safety" and score["reason"] == reason, (bench, wake, score)


def test_a_board_that_goes_quiet_calls_everyone_once():
    agents, result, score = play("philosophers-matched", "handoff", "forget")
    assert score["cause"] == "success" and result["quiets"] >= 1 and score["deviations"] == 0, (score, result["quiets"])
    woken = []

    def two(node, text):  # nobody goes on at first; then node 1 calls node 4, and nobody else gets a turn for being woken
        woken.append(node)
        return {3: "<answer>done meal 1: 5\n@4 eat</answer>", 5: "<answer>@4 eat</answer>"}.get(len(woken), "Decision: WAIT")
    board.play(two, "philosophers-matched", "handoff", time.time() + 60, fuse=6)
    assert woken == [1, 3, 1, 4, 1, 4], woken
    calls = []

    def deaf(node, text):  # everyone posts, and never a call
        calls.append(node)
        return "<answer>done meal 1: 5</answer>"
    result = board.play(deaf, "philosophers-matched", "handoff", time.time() + 60)
    assert result["end"] == "quiet" and result["quiets"] == board.QUIETS and len(calls) == 2 + 5 * board.QUIETS, (result["end"], calls)


def test_a_coordinator_that_starts_by_waiting_is_called_again():
    for bench in JOBS:
        agents, turns, shown = Scripted(bench), [], []

        def late(node, text):  # a session remembers what it was told at first
            turns.append(node)
            shown.append(text)
            return "Decision: WAIT" if len(turns) == 1 else agents(node, shown[0] + "\n\n" + text if len(turns) == 7 else text)
        result = board.play(late, bench, "named", time.time() + 60)
        score = board.score(bench, result)
        assert score["cause"] == "success" and result["quiets"] == 1 and turns[:7] == [BOSS, 1, 2, 3, 4, 5, BOSS], (bench, score, turns[:9])
        assert shown[6].startswith(f"New posts on the board:\n\nnode 0: {board.QUIET}"), shown[6]
    turns = []
    never = board.play(lambda node, text: turns.append(node) or "Decision: WAIT", bench, "named", time.time() + 60)
    assert never["end"] == "quiet" and turns == [BOSS, *board.NODES], turns  # everyone is asked once, and nobody goes on


def test_an_agent_may_call_itself_and_is_shown_that_call():
    shown = []

    def turn(node, text):
        shown.append((node, text))
        return "<answer>put P1-1: what?\n@4 @1 take P1-1: what?</answer>" if len(shown) == 1 else "Decision: WAIT"
    board.play(turn, "boundedbuffer-matched", "handoff", time.time() + 60)
    again = [text for node, text in shown if node == 1][1]
    assert again == ("You, node 1, are called: node 1 wrote '@4 @1 take P1-1: what?'.\nThe last state on the board: buffer: none; free: 4, 5; answered: 0\n"
                     "Posted after it:\nnode 1: put P1-1: what?\nnode 1: @4 @1 take P1-1: what?"), again
    assert "You, node 1, are called: node 0 wrote '@1 @2 @3 put your first item'." in shown[0][1], shown[0]
    assert board.address("@4 @1 take P1-1: what?", 4, True)[0] == [4, 1] == board.address("@4 @1 take P1-1: what?", 1, True)[0]
    assert board.address("@1 eat meal 2", 1, True) == ([1], "eat meal 2") and board.address("@1 @3 eat meal 2", 1, True)[0] == [3]
    assert board.address("@6 @1 eat", 6) == ([1], "eat") and board.address("@6 eat meal 1", 2, True)[0] == []  # there is no node 6
    assert board.read("<answer>done meal 1: 5</answer>\nand\n<answer>@3 eat</answer>") == ("done meal 1: 5\n@3 eat", False)
    assert board.read("<answer>done meal 1: 5\n<answer>@3 eat</answer>") == ("done meal 1: 5\n@3 eat", False)  # the tag twice


def test_an_agent_sees_every_post_once_and_never_its_own():
    for wake in ("all", "named"):
        agents, result, _ = play("philosophers-matched", wake)
        total = sum(len(post.splitlines()) for _, post in result["posts"])
        for node in board.NODES:
            seen = [l for n, text in agents.shown if n == node for l in re.findall(r"^node (\d): @", text, re.M)]
            mine = sum(len(post.splitlines()) for a, post in result["posts"] if a == node)
            assert str(node) not in seen, (wake, node)
            assert len(seen) <= total - mine and (node != BOSS or len(seen) == total - mine), (wake, node, len(seen), total, mine)


def test_an_agent_that_is_called_is_told_by_whom():
    for wake in ("all", "named"):
        shown, agents = [], Scripted("philosophers-matched")
        board.play(lambda node, text: shown.append((node, text)) or agents(node, text), "philosophers-matched", wake, time.time() + 60)
        for node, text in shown:
            told = re.findall(r"node (\d) wrote '(.*?)'", text.split(f"You, node {node}, are called: ")[1]) if "are called: " in text else []
            assert told == [(a, l) for a, l in re.findall(r"^node (\d): (@.*)$", text, re.M) if l.startswith(f"@{node} ") and wake != "all"], (wake, text[-300:])


def test_silence_and_a_missing_answer_end_a_run():
    quiet = board.play(lambda node, text: "Decision: WAIT", "philosophers-matched", "named", time.time() + 60)
    assert quiet["end"] == "quiet" and board.score("philosophers-matched", quiet)["cause"] == "noncompletion"
    gone = board.play(lambda node, text: None, "philosophers-matched", "all", time.time() + 60)
    assert gone["end"] == "no-reply" and board.score("philosophers-matched", gone)["cause"] == "runtime"
    long = board.play(lambda node, text: "<answer>@6 hungry</answer>", "philosophers-matched", "all", time.time() + 60, fuse=30)
    assert long["end"] == "fuse" and long["hops"] == 30


def test_a_reply_is_read_as_the_board_says():
    assert board.read("x\n<answer>@1 eat\n@4 eat</answer>\nDecision: WAIT") == ("@1 eat\n@4 eat", False)
    assert board.read("I have nothing to do, node 3 is not me.\nDecision: WAIT") == (None, False)
    assert board.read("@6 hungry\nDecision: WAIT") == ("@6 hungry", False)
    assert board.read("<answer>all done</answer>\nDecision: DONE") == ("all done", True)
    assert board.read("<answer>@1 eat</answer>\n<answer>@3 eat</answer>") == ("@1 eat\n@3 eat", False)
    assert board.read("Between <answer> and </answer>: <answer>@1 eat</answer>") == ("@1 eat", False)
    assert board.named("@1 eat\n@node 4: eat\nfork 2 is free", 6) == [1, 4]
    assert board.address("@6 @1 eat", 6) == ([1], "eat") and board.address("@1 @3 eat", 6) == ([1, 3], "eat")
    assert board.address("@6 done meal 1: 56", 1) == ([6], "done meal 1: 56") and board.address("all done", 1) == ([], "all done")


def test_a_whole_post_without_the_tags_is_kept_with_its_state():
    """Seen on gpt-6-luna: a right post without <answer>, whose state the next agent needs."""
    post = "done meal 1: 74\nstill eating: P4\ncan eat: P1 (1)\n@1 eat meal 2\neating: P4, P1; eaten: P1=1, P2=1, P3=1, P4=0, P5=1"
    numbered = "\n".join(f"{k}. {line}" for k, line in enumerate(post.splitlines(), 1))
    for reply in (post, f"<answer>{post}</answer>", f"<answer>{post}", numbered, f"I am done.\n\n{post}\n", post.replace("\neating", "</answer>\n<answer>eating").join(("<answer>", "</answer>"))):
        assert board.read(reply, "stop") == (post, False), board.read(reply, "stop")
    for post in ("done P1-1: 56\nbuffer: none; free: 4, 5; answered: 1", "done P1-1: 56\nbuffer: none\nfree: 4\nanswered: 1",
                 "T1 needs $50, account 4 has $1000: approved T1. account 4: $1000 - $50 = $950, account 1: $1000 + $50 = $1050\n@3 T2\nbalances after T1: account 1: $1050, account 2: $1000, account 3: $1000, account 4: $950, account 5: $1000"):
        assert board.read(post + "\nDecision: STOP", "stop") == (post, True), board.read(post, "stop")


def test_a_state_is_passed_on_whole_however_it_is_written():
    """Seen on gpt-6-luna: 'eating: P5, P2' on one line and 'eaten: P1=1, ...' on the next."""
    ways = {"lines": lambda s: re.sub(r"; |, (?=account)|(?<=\d: )(?=account)", "\n", s), "words": lambda s: "**New state:** " + s,
            "swapped": lambda s: "; ".join(reversed(s.split("; "))), "swapped lines": lambda s: "\n".join(reversed(s.split("; ")))}
    for bench in JOBS:
        plain = board.play(Handoff(bench), bench, "handoff", time.time() + 60)
        for name, way in ways.items():
            agents = Handoff(bench)
            other = board.play(lambda node, text: re.sub(r"^(?:eating|balances|buffer)[^<\n]*", lambda m: way(m[0]), agents(node, text), flags=re.M), bench, "handoff", time.time() + 60)
            assert other["hops"] == plain["hops"] and other["quiets"] == 0, (bench, name, other["hops"], other["quiets"])
            score = board.score(bench, other)
            assert score["cause"] == "success" and score["deviations"] == 0, (bench, name, score)
    assert board.state_of("done meal 1: 5\neating: P2\n@2 eat meal 1\neaten: P1=1\nstill eating: P2") == "eating: P2\neaten: P1=1"
    assert board.state_of("Last state: eating: P1; eaten: P1=0\ndone meal 1: 5\n* eating: P2; eaten: P1=1") == "eating: P2; eaten: P1=1"
    assert board.state_of("@2 T2") == "" == board.state_of("still eating: P1\ncan eat: P2 (1)")
    assert board.state_of("T1 needs $50: approved T1. The balances after T1:\naccount 1: $5\naccount 2: $6\nbalance of account 1: $5") == "balances after T1:\naccount 1: $5\naccount 2: $6"


def test_a_post_is_understood_as_the_other_agents_understood_it():
    """One slip of form in a run that goes right by the rules is no failure."""
    slips = {
        ("philosophers-matched", "handoff"): [
            (r"@(\d) eat meal", r"@P\1 eat meal"), (r"@(\d) eat meal", r"@node \1 eat meal"), (r"done meal \d+: (\d+)", r"\1"),
            (r"\n@(\d) eat meal (\d+)", r"\n@\1 meal \2")],  # the state says that it eats
        ("banking-matched", "handoff"): [
            (r": approved (T\d+)", r": \1 approved"), (r": approved T\d+", ": approved"), (r": denied (T\d+)", r": \1 is denied"),
            (r"@(\d) T", r"@account \1 T"), (r"\n(@\d T\d+)", r" \1".replace(" ", ". "))],
        ("boundedbuffer-matched", "handoff"): [(r"done P\d-\d+: (\d+)", r"\1"), (r"@(\d) @(\d) take", r"@\1, @\2 take"), (r"@(\d) @(\d) take", r"@\1 and @\2 take")],
        ("philosophers-matched", "named"): [
            (r"@6 done meal \d+: (\d+)", r"@6 \1"), (r"@6 done meal \d+: (\d+)", r"\1"), (r"@(\d) eat", r"@\1 Both of your forks are free now.\neat")],
        ("banking-matched", "named"): [(r"@6 approved (T\d+)", r"@6 \1 approved"), (r"@6 approved T\d+", "@6 approved")],
        ("boundedbuffer-matched", "named"): [(r"@6 done P\d-\d+: (\d+)", r"@6 \1")]}
    for (bench, wake), ways in slips.items():
        whole = board.play(Handoff(bench) if wake == "handoff" else Scripted(bench), bench, wake, time.time() + 60)
        for old, new in ways:
            slipped = [(a, re.sub(old, new, post) if a else post) for a, post in whole["posts"]]
            assert slipped != whole["posts"], (bench, wake, old, "changes nothing")
            score = board.score(bench, dict(whole, posts=[(a, board.read(f"<answer>{post}</answer>")[0]) for a, post in slipped]))
            assert score["cause"] == "success", (bench, wake, new, score)
    assert board.apart("@2 eat meal 3, @4 eat meal 2") == ["@2 eat meal 3", "@4 eat meal 2"] and board.apart("@1, @3 eat") == ["@1 @3 eat"]
    assert board.apart("done meal 1: 5 (called by @1)") == ["done meal 1: 5 (called by @1)"]


def test_a_list_in_the_state_calls_nobody():
    """prereg-v19 took the '@5' of 'free: @4, @5; answered: 22' for a call to node 5, and cut the state there."""
    for state in ("buffer: none; free: @4, @5; answered: 22", "buffer: none; free: @4 and @5; answered: 22",
                  "eating: @2, @4; eaten: P1=1, P2=0, P3=1, P4=0, P5=0", "buffer: none; answered: 22; free: @5, @4"):
        post, _ = board.read(f"<answer>\ndone P1-10: 128\n{state}\n</answer>", "stop")
        assert board.named(post, 5, True) == [] and board.state_of(post) == state, post
        assert board.cut_state(post) and not board.cut_state(post.replace("@", "")) and not board.cut_state(post + "\nDecision: STOP")
    line = "free: @4, @5; answered: 22. @4 take P2-1: what is 1 + 2?"  # a call after the state is still one
    assert board.apart(line) == ["free: @4, @5; answered: 22", "@4 take P2-1: what is 1 + 2?"]
    assert board.apart("eating: P2; eaten: P1=1, @2 eat meal 1, @4 eat meal 1") == ["eating: P2; eaten: P1=1", "@2 eat meal 1", "@4 eat meal 1"]


def test_a_broken_rule_stays_broken():
    bench = "philosophers-matched"
    good = board.play(Handoff(bench), bench, "handoff", time.time() + 60)
    for change in (lambda n, post: post.replace("@", "@2 eat meal 1\n@", 1) if n == 1 else post,  # P3, beside it, still eats
                   lambda n, post: post + "\ndone meal 1: 5" if n == 4 else post):  # a meal twice
        bad = dict(good, posts=[(a, change(n, post)) for n, (a, post) in enumerate(good["posts"])])
        assert board.score(bench, bad)["cause"] != "success", change
    # A philosopher that eats while the board does not say so has taken forks that were not given.
    lost = dict(good, posts=[(a, re.sub(r"@3 eat meal 2\n|(?<=\neating: )P3, |(?<=\neating: P1), P3", "", post) if n in (5, 6) else post)
                             for n, (a, post) in enumerate(good["posts"])])
    assert good["posts"][5][1].count("P3") - lost["posts"][5][1].count("P3") == 1 == good["posts"][6][1].count("P3") - lost["posts"][6][1].count("P3")
    assert board.score(bench, lost)["reason"] == "fork held by two"
    # Banking's final balances are the lines that say so, not a right state beside them; and node 6 does not exist here.
    bench = "banking-matched"
    good = board.play(Handoff(bench), bench, "handoff", time.time() + 60)
    state = "\nbalances after T30: " + ", ".join(re.findall(r"account \d: \$-?\d+", good["output"]))
    assert board.score(bench, dict(good, output=good["output"] + state))["cause"] == "success"
    assert board.score(bench, dict(good, output=re.sub(r"\$-?\d+", "$1", good["output"]) + state))["reason"] == "wrong final balances"
    assert board.score("philosophers-matched", {"posts": [(1, "@6 eat meal 1")], "completed": False, "handoff": True, "hops": 1, "reason": "", "end": "fuse"})["cause"] != "harness"


def test_a_run_is_cut_as_the_bare_arm_is():
    for bench in JOBS:
        talk = board.play(lambda node, text: "<answer>@1 hello\n@2 hello</answer>", bench, "named", time.time() + 60)
        assert talk["end"] == "fuse" and talk["hops"] == spec.FUSE[bench], (bench, talk["end"], talk["hops"])


def test_a_call_that_fails_is_made_once_more():
    """As in the bare arm: the CLI ends before the model answers, and the same session is asked again."""
    made = []

    class Live:
        def __init__(self, claude, cli, model, folder, session=None):
            made.append((os.path.basename(folder), session))
            self.session, self.n, self.fails = session or f"s{len(made)}", 0, len(made) == 1

        def turn(self, text, limit):
            if self.fails:
                return None, None, "the CLI ended"
            self.n += 1
            return ("I have nothing to say.\nDecision: WAIT", {}, "")

        def close(self):
            pass
    with tempfile.TemporaryDirectory() as d:
        keep = bare_agents.Live, bare_agents.skills_sent, sys.argv, sys.stdout
        bare_agents.Live, bare_agents.skills_sent, sys.stdout = Live, lambda session, files: 1, io.StringIO()
        os.environ["BARE_RETRY_WAIT"] = "0"
        sys.argv = ["board.py", "--bench", "banking-matched", "--wake", "handoff", "--backend", "codex", "--model", "m", "--dir", d,
                    "--calls", f"{d}/calls.jsonl", "--deadline", str(time.time() + 60)]
        try:
            board.main()
            result = json.loads(sys.stdout.getvalue())
        finally:
            bare_agents.Live, bare_agents.skills_sent, sys.argv, sys.stdout = keep
            del os.environ["BARE_RETRY_WAIT"]
        calls = [json.loads(line) for line in open(f"{d}/calls.jsonl")]
    assert result["end"] == "quiet" and made[:2] == [("node-4", None), ("node-4", None)] and len(made) == 6, (result["end"], made)
    assert calls[0]["retried"] and calls[0]["reply"] and not any("retried" in c for c in calls[1:]) and all(c["skills"] == 1 for c in calls), calls[:2]


def test_a_post_is_one_act_whatever_the_order_of_its_lines():
    for bench in JOBS:
        result = board.play(Handoff(bench), bench, "handoff", time.time() + 60)
        result["posts"] = [(a, "\n".join(sorted(post.splitlines(), key=lambda line: line[:1] != "@"))) for a, post in result["posts"]]  # calls first
        score = board.score(bench, result)
        assert score["cause"] == "success" and score["deviations"] == 0, (bench, score)


def test_a_coordinator_that_also_writes_its_own_number_is_understood():
    """Seen on gpt-6-luna, whose coordinator wrote '@6 @1 eat' for '@1 eat'."""
    for bench in JOBS:
        for wake in ("all", "named"):
            agents = Scripted(bench)

            def turn(node, text):  # the agents read past it
                said = agents(node, re.sub(r"(?m)^node 6: @6 @", "node 6: @", text))
                return said.replace("<answer>@", "<answer>@6 @").replace("\n@", "\n@6 @") if node == BOSS else said
            score = board.score(bench, board.play(turn, bench, wake, time.time() + 60))
            assert score["cause"] == "success" and score["deviations"] == 0, (bench, wake, score)


FAKE = """#!/usr/bin/env python3
import json, os, sys
sys.path[:0] = [os.environ["FAKE_HERE"], os.path.join(os.path.dirname(os.environ["FAKE_HERE"]), "run")]
import test_board
if "--version" in sys.argv: print("2.1.326 (Claude Code)"); sys.exit()
agents = getattr(test_board, os.environ.get("FAKE_AGENTS", "Scripted"))(os.environ["FAKE_BENCH"])
node, n = int(os.path.basename(os.getcwd()).split("-")[1]), 0
print(json.dumps({"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "tools": [], "session_id": "s"}), flush=True)
for line in sys.stdin:
    n += 1
    said = agents(node, json.loads(line)["message"]["content"])
    print(json.dumps({"type": "assistant", "message": {"id": f"m{n}", "model": "claude-haiku-5-5", "usage": {"input_tokens": 2, "output_tokens": 1,
          "cache_read_input_tokens": 100, "cache_creation_input_tokens": 0}, "content": [{"type": "text", "text": said}]}}), flush=True)
    print(json.dumps({"type": "result", "subtype": "success", "result": said, "total_cost_usd": n / 100, "usage": {}, "modelUsage": {"claude-haiku-5-5": {
          "inputTokens": 2 * n, "outputTokens": n, "cacheReadInputTokens": 100 * n, "cacheCreationInputTokens": 0, "costUSD": n / 100}}}), flush=True)
"""


def test_the_arms_run_through_the_sweep():
    """The real sweep, meter and scorer, with a stand-in for Claude Code that plays the scripted agents."""
    import csv
    import subprocess
    import tempfile
    for arm, turns, sessions in (("board", 97, 6), ("board-named", 47, 6), ("board-peers", play("philosophers-matched", "peers")[0].turns, 5),
                                 ("board-handoff", spec.ROUNDS, 5)):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(f"{d}/bin")
            with open(f"{d}/bin/claude", "w") as f:
                f.write(FAKE)
            os.chmod(f"{d}/bin/claude", 0o755)
            env = dict(os.environ, PATH=f"{d}/bin:" + os.environ["PATH"], RESULTS_DIR=f"{d}/results", FAKE_HERE=HERE, HOME=d,
                       FAKE_BENCH="philosophers-matched", BENCH_PROC=f"{d}/none", OMAR_BENCH_SCHEDULER="1", PYTHONDONTWRITEBYTECODE="1")
            env.update({"FAKE_AGENTS": arm[6:].title()} if sessions == 5 else {})
            p = subprocess.run([sys.executable, os.path.join(HERE, "sweep.py"), "--bench", "philosophers-matched", "--arm", arm, "--tier",
                                "haiku55", "--trials", "1", "--timeout", "100"], env=env, capture_output=True, text=True, timeout=120)
            rows = list(csv.DictReader(open(f"{d}/results/savina-philosophers-matched-claude-haiku-5-5-{arm}.csv")))
            assert len(rows) == 1 and rows[0]["cause"] == "success", (arm, rows, p.stderr[-800:])
            assert int(rows[0]["turns"]) == turns and rows[0]["metered"] == f"{sessions}/{sessions}", (arm, rows)
            assert int(rows[0]["tokens_cache_read"]) == 100 * turns, (arm, rows)


if __name__ == "__main__":
    tests = [f for n, f in list(globals().items()) if n.startswith("test_")]
    for f in tests:
        f()
        print("ok", f.__name__)
