#!/usr/bin/env python3
"""The message board arms: the plain agents again, talking on one shared board.

  python3 savina/board.py --bench philosophers-matched --wake all|named|peers|handoff \\
      --backend codex|claude --model M --dir D --calls F --deadline T

The same six agents do the same jobs by the same rules as in the bare arm, in
the same plain sessions (bare_agents.py, `Live`). Only the channel differs, and
nobody has to ask for its first turn: the coordinator starts.
There are no direct messages: every post goes on one board that every agent
reads, and each line of a post starts with @K, the node it is for. An agent is
shown, at its turn, every post made since its last one, so it can answer
several at once (board-handoff is leaner, see below). Agents take one turn at
a time, and may post nothing.

A board leaves open who gets a turn and who is in charge, so there are four
arms:

  board        node 6 coordinates, as in the bare arm. Everyone reads
               everything: agents take turns in order, and one with new posts
               to read is called
  board-named  the same, but only an agent named in a post is called, in the
               order named; it still sees all it missed
  board-peers  nobody coordinates: there is no node 6, and each agent decides
               from the board what it may do (which forks are free, what its
               balance is, whether the buffer has room). Turns go in order, so
               two agents never act at once
  board-handoff  nobody coordinates, and only an agent named in a post is
               called: whoever has done its part names who goes next, by the
               rules the coordinator has in board-named. The board holds the
               state of the job (who holds forks, the balances, the buffer):
               every post ends with the new one, and an agent is shown its
               call, the last state and anything posted after it, not the
               older posts. Node 0, the
               experimenter, opens the board with the first names. Every turn
               is then a piece of the job

A post that names no one is for everyone; in board-handoff it calls nobody. If
nobody is left to call and the run is not finished, node 0 says so and the
agents are called in order until one of them calls somebody (board-named,
board-handoff). The result is printed as the runner prints the bare arm's: how
the run ended, the coordinator's answer, the posts.
"""
import collections
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bare_agents  # noqa: E402
import check  # noqa: E402
import reread  # noqa: E402
import spec  # noqa: E402

BOSS, NODES = spec.FINISHER, range(1, spec.FINISHER + 1)
TAKES = re.compile(r"^\W*(?:i\s+)?takes?\s+(?:my\s+|both\s+|the\s+)*forks?\b", re.I)
NODE = r"@\s*(?:node\s*|account\s*|P)?"  # '@3', '@node 3', '@P3': P3 is philosopher or producer 3, which is node 3
AT = re.compile(rf"^\W*{NODE}(\d+)\b[\s:,]*(?:and\s+(?=@))?(.*)$", re.I)
CALLS = re.compile(rf"\s*(?:[,;.]|\band\b)\s+(?={NODE}\d)", re.I)  # where a line goes on to call another node
WORK = re.compile(r"\b(?:eat|take|make|put|done|approved|denied|transfer|T\d+)\b", re.I)  # what a call asks for
STEP = re.compile(r"^\W*(?:done\s+(?:meal|P\d)|put\s+P\d|(?:approved\s+|denied\s+)?T\d|balance\s+of|account\s+\d)", re.I)
# The state of the job, which ends a post in board-handoff: what begins it, all its parts, the lists it is made from, and
# a line that gives one account's balance and no more.
HEAD = re.compile(r"(?<!still )\b(?:eating|balances\b[^:;]*|buffer)\s*:", re.I)
PART = re.compile(r"(?<!still )\b(?:eating|eaten|balances\b[^:;]*|buffer|free|answered)\s*:", re.I)
LISTS = re.compile(r"^\W*(?:still eating|can eat)\s*:", re.I)
HAS = re.compile(r"^\W*account\s+\d\s*:?\s*\$\s*-?[\d,]+\W*$", re.I)
QUIET = ("Nobody is called any more, and the run is not finished. Whoever was called and has not done its part: do it now. Else "
         "whoever sees what comes next: go on. Everybody else: 'Decision: WAIT'.")
MISSING = ("Nobody is called any more, and the run is not finished: a step or a call is missing. Look up what comes after the last "
           "state. If that is yours to do, do it now. If it is another node's, only call that node. If you cannot tell, end with "
           "'Decision: WAIT'.")  # how board-handoff says it
QUIETS = 5  # times a run is woken like this at most

RULES = """How to act. You are node {i}. All {n} agents talk on one shared message board. Every agent reads every post, and \
there are no private messages. Nobody routes or schedules for you. Each reply does exactly one of these.
1. Post: put the post between <answer> and </answer>. Start each line of it with @K, where K is the number of the \
node that line is for. One post can have lines for several nodes.
2. Post nothing: end with the line 'Decision: WAIT'. {again}
{finish}
Lines that start with 'Decision:' are read by the board and are not part of your post."""
AGAIN = {"all": "You are called again when there are new posts.",
         "named": "You are called again when a post has a line for you, and you are then shown every post since your last turn."}
FINISH = {True: "3. Finish the whole run: put the final result between <answer> and </answer> and end with the line "
                "'Decision: DONE'. The run stops at once for every agent, and the final result goes to the experimenter.",
          False: f"You cannot finish the run: only node {BOSS} can. 'Decision: DONE' in your reply ends nothing and is ignored."}
OTHERS = "Lines for other nodes are not for you to act on. "
PEER_RULES = """How to act. All {n} agents talk on one shared message board. Every agent reads every post, and there \
are no private messages. Nobody routes or schedules for you. Each reply does exactly one of these.
1. Post: put the post between <answer> and </answer>.
2. Post nothing: end with the line 'Decision: WAIT'. You are called again when there are new posts, and always after a \
turn in which you posted.
3. Finish the whole run: put the final result between <answer> and </answer> and end with the line 'Decision: DONE'. \
The run stops at once for every agent, and the final result goes to the experimenter.
Lines that start with 'Decision:' are read by the board and are not part of your post."""
HANDOFF_RULES = """How to act. You are node {i}. All {n} agents share one board. It holds the state of the job, and every post gives the new one. \
Nobody coordinates: whoever has done its part calls the next. Only an agent that is called gets a turn, and it is then shown \
the call and the last state on the board, which may be newer than the call. Node 0 is the experimenter, who opened the board.
Put your post between <answer> and </answer>. A line that starts with @K calls node K, and you may call yourself.
{stop}
Lines that start with 'Decision:' are read by the board and are not part of your post."""
STOP = {True: "The line 'Decision: STOP' at the end of your reply stops the whole run at once, for every agent. Use it only "
              "when the whole job is done.",
        False: "You cannot stop the run: the agent that does the last part of the job does."}
ALL_DONE = "finish the run: put 'all done' between <answer> and </answer>, and end with 'Decision: DONE'."


def philosopher(i, count):
    left, right = spec.forks(i)
    meals = "\n".join(spec.meal_text(i, k) for k in range(1, count + 1))
    job = spec.PHILOSOPHER_JOB.format(i=i, n=spec.N, left=left, right=right, lnb=(i - 2) % spec.N + 1,
                                      rnb=i % spec.N + 1, meals=count)
    return f"""{job}

Your meals, in order:
{meals}

Protocol. Forks are handed out by the arbitrator, node {BOSS}, who knows that you are waiting for yours. When node {BOSS} \
posts '@{i} eat', you hold both forks: do your next uneaten meal, then post '@{BOSS} done meal K: ANSWER' (K is the meal \
number). That post gives both forks back and, if you have meals left, also asks for them again. Node {BOSS} calls you when \
both of your forks are free, which may be after other philosophers have eaten. {OTHERS}Once you have posted 'done' for meal {count}, you \
are finished: post nothing more and end every later turn with 'Decision: WAIT'. Only the arbitrator finishes the run."""


def arbitrator(count):
    n = spec.N
    table = "\n".join(f"Philosopher {i} uses forks {spec.forks(i)[0]} and {spec.forks(i)[1]}." for i in range(1, n + 1))
    return f"""You are the arbitrator for {n} philosophers (nodes 1 to {n}) at a round table with {n} forks. Each \
philosopher must eat {count} meals.
{table}
All forks start free, and every philosopher starts out waiting for its forks.

Protocol. A philosopher waits until you give it its forks, and never asks for them in words. When philosopher i posts \
'done meal K: ANSWER', both of its forks are free again and its meal K is eaten. If it has meals left, it is waiting \
again. Take in all the new posts first. Then look at the \
waiting philosophers whose forks are both free. If there are any, choose the one that has eaten the fewest meals (the \
lowest-numbered of them if several have): both of its forks are now held by it and it is no longer waiting; write the \
line '@i eat' for it. Look again, and go on until no waiting philosopher has both of its forks free. Put all those \
lines in one post. If there are none, post nothing (Decision: WAIT). A waiting philosopher does not ask again, so do \
not forget one. Never let a fork be held by two philosophers at once. When all {n} philosophers have eaten {count} \
meals each ({n * count} in all), finish the run: put every philosopher's meal answers, in order, between <answer> and \
</answer>, and end with 'Decision: DONE'."""


def account(i):
    return f"""{spec.ACCOUNT_JOB.format(i=i)} The teller, node {BOSS}, keeps your balance and gives it to you with \
each transfer.

Protocol. Node {BOSS} posts '@{i} transfer Tk: pay $X to account j; your balance is $B'. If X is not more than B, \
post '@{BOSS} approved Tk'. Otherwise post '@{BOSS} denied Tk'. {OTHERS}Only the teller finishes the run."""


def teller():
    rows = "\n".join(f"T{k}: account {p} pays ${x} to account {q}" for k, p, q, x in spec.schedule())
    return f"""You are the teller for {spec.N} accounts (nodes 1 to {spec.N}). Run these {spec.ROUNDS} transfers in \
order, one at a time:
{rows}
Every account starts with ${spec.START_BALANCE}. You keep all {spec.N} balances, across every post you read: the \
accounts do not.

Protocol. For each transfer, post '@p transfer Tk: pay $X to account j; your balance is $B', where p is the paying \
account and B is that account's balance now. The account posts 'approved Tk' or 'denied Tk'. If it approves, subtract \
X from its balance and add X to account j's balance. If it denies, leave both as they are. Only then post the next \
transfer. After the last transfer is answered, finish the run: between <answer> and </answer> put each transfer's \
outcome (approved or denied), then one line for each account, 'balance of account i: $B', and end with \
'Decision: DONE'."""


def producer(p):
    per = spec.PER_PRODUCER
    items = "\n".join(spec.item_text(p, k) for k in range(1, per + 1))
    return f"""{spec.PRODUCER_JOB.format(p=p, np=spec.PRODUCERS, per=per)}

Your items, in order:
{items}

Protocol. Your items go to the manager, node {BOSS}, who keeps them in a buffer that holds at most {spec.BUFFER} \
items. You make an item only when the manager asks for it. When node {BOSS} posts '@{p} make ITEM', post '@{BOSS} put ITEM: QUESTION', with the item's name and question exactly as listed above. Node \
{BOSS} asks for your next item when it has room for it, which may be later, so post nothing more until then. \
{OTHERS}Once you have posted item P{p}-{per}, you are finished: post nothing more and end every later turn with \
'Decision: WAIT'. Only the manager finishes the run."""


def consumer(c):
    return f"""{spec.CONSUMER_JOB.format(c=c, nc=spec.CONSUMERS)}

Protocol. Items come from the manager, node {BOSS}, who knows that you are waiting for one. When node {BOSS} posts \
'@{spec.PRODUCERS + c} take ITEM: QUESTION', answer the question and post '@{BOSS} done ITEM: ANSWER', with the \
number only as ANSWER. That post also asks for your next item, which node {BOSS} gives you when it has one for you. \
{OTHERS}Only the manager finishes the run."""


def manager():
    first, last, per = spec.PRODUCERS + 1, spec.N, spec.PER_PRODUCER
    return f"""You are the manager of a buffer between {spec.PRODUCERS} producers (nodes 1 to {spec.PRODUCERS}) and \
{spec.CONSUMERS} consumers (nodes {first} and {last}). The buffer holds at most {spec.BUFFER} items and starts empty. \
There are {spec.ROUNDS} items in all, {per} from each producer, named P1-1 to P{spec.PRODUCERS}-{per}.

Protocol. A producer makes an item only when you ask for it, and a consumer waits until you give it one. At the start all \
of them are waiting. Keep track of the items in the buffer, the items you have asked for that have not arrived yet, each \
producer's next item, and which producers and consumers are waiting.
- 'put ITEM: QUESTION' from a producer: add the item and its question to the buffer. That producer is waiting again if \
it has items left to make.
- 'done ITEM: ANSWER' from a consumer: that item is finished, and that consumer is waiting again. If all \
{spec.ROUNDS} items are now finished, finish the run: put every item's answer, by item name, between <answer> and \
</answer>, and end with 'Decision: DONE'.
Take in all the new posts first. Then, unless you are finishing the run, write a line for the first of these that you \
can do, look again, and go on until neither can be done. Put all those lines in one post.
1. If the buffer holds an item and a consumer is waiting: take the item that has been there longest out of the buffer \
and write '@c take ITEM: QUESTION' for the lowest-numbered waiting consumer, node c, which is then no longer waiting.
2. Otherwise, if the items in the buffer and the items asked for that have not arrived are fewer than {spec.BUFFER} \
together, and a waiting producer has items left: write '@p make ITEM' for the waiting producer whose next item has the \
lowest number (the lowest-numbered of them on a tie), node p, which is then no longer waiting.
If there is nothing to write, post nothing (Decision: WAIT). Never hold more than {spec.BUFFER} items, never hand out \
an item twice, and never lose one."""


def peer_philosopher(i, count):
    job, n = philosopher(i, count).split("\n\nProtocol.")[0], spec.N
    left, right = spec.forks(i)
    return f"""{job}

Protocol. There is no arbitrator: the philosophers share the forks by what they post. All forks start free, and a fork \
is held from the post that takes it to the post that puts it down. If you have a meal left and the board shows that \
both of your forks are free, post 'take forks {left} and {right}': you now hold both. At your next turn, do your next \
uneaten meal and post 'done meal K: ANSWER' (K is the meal number). That post puts both forks down; do not take them \
again in the same post, so that your neighbours can eat. If one of your forks is held, post nothing and look again at \
your next turn. Never take a fork that is held by another philosopher. When the board shows that all {n} philosophers \
have eaten {count} meals each ({n * count} in all), {ALL_DONE}"""


def peer_account(i):
    rows = "\n".join(f"T{k}: account {p} pays ${x} to account {q}" for k, p, q, x in spec.schedule())
    return f"""{spec.ACCOUNT_JOB.format(i=i)} There are {spec.N} accounts, and each starts with ${spec.START_BALANCE}. \
These {spec.ROUNDS} transfers are made in order, one at a time:
{rows}

Protocol. There is no teller: the paying account decides each transfer, and you keep your own balance, across every \
post you read. A transfer is settled when its paying account has posted on it. When every transfer before Tk is \
settled and you are its paying account: if its amount is not more than your balance now, post 'approved Tk' and \
subtract the amount from your balance; otherwise post 'denied Tk'. When another account approves a transfer to you, \
add its amount to your balance. If you pay several transfers in a row, post a line for each. If the next transfer is \
not yours to pay, post nothing. When T{spec.ROUNDS} is settled, post 'balance of account {i}: $B' once, with your own \
balance. When the board shows the balances of all {spec.N} accounts, finish the run: put those {spec.N} lines between \
<answer> and </answer>, and end with 'Decision: DONE'."""


BUFFER_RULE = f"""There is no manager: producers and consumers share the buffer by what they post. It starts empty and \
holds at most {spec.BUFFER} items, and an item is in it from the post that puts it in to the post that takes it out."""
LAST_ITEM = f"""When the board shows that all {spec.ROUNDS} items are done ({spec.PER_PRODUCER} from each producer, \
named P1-1 to P{spec.PRODUCERS}-{spec.PER_PRODUCER}), {ALL_DONE}"""


def peer_producer(p):
    return producer(p).split("\n\nProtocol.")[0] + f"""

Protocol. {BUFFER_RULE} If you have items left and the board shows fewer than {spec.BUFFER} items in the buffer, post \
'put ITEM: QUESTION' for your next item, with its name and question exactly as listed above, one item a turn. If the \
buffer is full, post nothing and look again at your next turn. Never put an item into a full buffer. {LAST_ITEM}"""


def peer_consumer(c):
    return f"""{spec.CONSUMER_JOB.format(c=c, nc=spec.CONSUMERS)}

Protocol. {BUFFER_RULE} If you hold no item and the board shows items in the buffer, take the one that has been there \
longest: post 'take ITEM'. At your next turn, answer its question and post 'done ITEM: ANSWER', with the number only \
as ANSWER; you may take your next item in the same post, on a line of its own. If the buffer is empty and you hold no \
item, post nothing and look again at your next turn. Never take an item that another consumer has taken. {LAST_ITEM}"""


def peer_roles(bench):
    everyone = range(1, spec.N + 1)
    if bench in spec.PHILOSOPHER_MEALS:
        return {i: peer_philosopher(i, spec.PHILOSOPHER_MEALS[bench]) for i in everyone}, {i: "Start: all forks are free." for i in everyone}
    if "banking" in bench:
        return {i: peer_account(i) for i in everyone}, {spec.schedule()[0][1]: "Start: the first transfer is yours to pay."}
    made = range(1, spec.PRODUCERS + 1)
    return ({i: peer_producer(i) if i in made else peer_consumer(i - spec.PRODUCERS) for i in everyone},
            {i: "Start: the buffer is empty." for i in made})


def handoff_philosopher(i, count):
    job, n = philosopher(i, count).split("\n\nProtocol.")[0], spec.N
    beside = lambda j: {(j - 2) % n + 1, j % n + 1}  # noqa: E731
    names = lambda who, word: f" {word} ".join(f"P{k}" for k in sorted(who))  # noqa: E731
    table = "\n".join(f"P{j} sits beside {names(beside(j), 'and')}: while P{j} eats, only {names(set(range(1, n + 1)) - beside(j) - {j}, 'or')} can eat too."
                      for j in range(1, n + 1))
    return f"""{job}

Protocol. There is no arbitrator: the philosophers hand out the forks themselves, and the state stands on the board. Every \
post ends with it, on one line: 'eating: LIST; eaten: {', '.join(f'P{j}=M' for j in range(1, n + 1))}' (P1 is philosopher 1; who is eating now, and how many meals \
each has eaten). Philosophers who sit beside each other share a fork, so they never eat at the same time.
{table}
When you are called with '@{i} eat meal K', you, P{i}, hold both of your forks. Start from the last state on the board and \
write one post, line by line:
1. Do your meal K: 'done meal K: ANSWER'. K is one more than the meals the last state gives P{i}; if the call has another \
number, go by the state. Your forks are free again.
2. 'still eating: LIST', which is the last state's list without P{i}.
3. 'can eat: LIST', each with the meals it has eaten, yours counted with the one you have just done: 'P2 (3)'. If somebody is \
still eating, look up in the table who can eat too; if nobody is, everybody can. You may be on the list yourself. Nobody with \
({count}) goes on it: who has eaten {count} meals is finished.
4. If somebody can eat, call the one of them with the fewest meals (the lowest-numbered on a tie): '@j eat meal K' for Pj, \
where K is one more than the meals Pj has eaten. Only if nobody was still eating, call a second one, who can eat while Pj does.
5. The new state. 'eating' is your list from step 2 and whoever you called in step 4, and nobody else. 'eaten' is as in the \
last state, with one more meal for P{i}.
Stop the run only when your new state is 'eating: nobody; eaten: {', '.join(f'P{j}={count}' for j in range(1, n + 1))}': then end with \
'Decision: STOP'. While somebody is still eating or has a meal left, the run goes on without that line."""


def handoff_calls():
    """The transfers of Banking by turn: each account settles in one turn all that are its own in a row, and its call names
    them. -> (the first call, {a turn's last transfer: the call that follows it})."""
    turns = []
    for k, p, *_ in spec.schedule():
        if turns and turns[-1][0] == p:
            turns[-1][1].append(f"T{k}")
        else:
            turns.append((p, [f"T{k}"]))
    calls = [f"@{p} {' and '.join(ks)}" for p, ks in turns]
    return calls[0], {ks[-1]: call for (_, ks), call in zip(turns, calls[1:])}


def handoff_account(i):
    plan, after = spec.schedule(), handoff_calls()[1]
    rows = "\n".join(f"T{k}: account {p} pays ${x} to account {q}" + (f"; then '{after[f'T{k}']}'" if f"T{k}" in after else "")
                     for k, p, q, x in plan)
    end = f"""
After T{spec.ROUNDS}, stop the run: write one line for each account, 'balance of account a: $B', and end with \
'Decision: STOP'.""" if i == plan[-1][1] else ""
    return f"""{spec.ACCOUNT_JOB.format(i=i)} There are {spec.N} accounts, and each starts with ${spec.START_BALANCE}. \
These {spec.ROUNDS} transfers are made in order, one at a time:
{rows}

Protocol. There is no teller: the accounts keep the books themselves, and the state stands on the board. Every post ends \
with it, on one line: 'balances after Tk: {', '.join(f'account {a}: $B' for a in range(1, spec.N + 1))}', where Tk is the last transfer \
settled, approved or denied. When you are called with '@{i} Tk', every transfer before Tk is settled and Tk is yours to pay; \
'@{i} Tk and Tm' calls you for both. Start from the last state on the board and write one post:
1. For each transfer you are called for, in order, one line. Compare first: 'Tk needs $X, account {i} has $A: '. Then, on the \
same line, if $X is not more than $A, 'approved Tk. account {i}: $A - $X = $B, account j: $C + $X = $D', where j is the account you \
pay. If $X is more than $A, 'denied Tk', and no balance changes.
2. The call that the list gives after the last of them, approved or denied. What it names is for that account to settle.
3. The new state.{end}"""


def handoff_buffer(i):
    first, last, per, made = spec.PRODUCERS + 1, spec.N, spec.PER_PRODUCER, i <= spec.PRODUCERS
    job = (producer(i) if made else consumer(i - spec.PRODUCERS)).split("\n\nProtocol.")[0]
    other = i % spec.PRODUCERS + 1
    hand = lambda c, who: f"""'@{c} @p take ITEM: QUESTION', where p is the producer in the item's name (@{other} for P{other}-2\
{f', and @{i}, which is you, for P{i}-2' * made}). This one line calls {who} for the item and its producer for the next one. For a producer's \
last item, Pp-{per}, leave out @p."""  # noqa: E731
    steps = f"""When a post calls you, your last item has been taken out of the buffer, and there is a place for your next one. The same \
holds when nobody is called any more and the last state's buffer has no item of yours. Start from the last state on the board and write one post:
1. 'put ITEM: QUESTION', with the name and question of your next item exactly as listed above. It is now the newest in the \
buffer.
2. If a consumer is free in the last state, hand on the oldest item in the buffer, to the lowest-numbered free consumer: \
{hand('c', 'the consumer')} If no consumer is free, call nobody.
3. The new state. 'buffer' is the last state's list with your new item at its end, and without the item you handed on. 'free' is \
the last state's list without the consumer you called. 'answered' stays as it is.
Once your item P{i}-{per} is put, you are finished: if you are called again, end with 'Decision: WAIT'.""" if made else f"""When \
you are called with '@{i} @p take ITEM: QUESTION', the item is yours. Start from the last state on the board and write one post:
1. Answer the item in your call, not one from the buffer: 'done ITEM: ANSWER', with the number only as ANSWER.
2. Then look at the buffer in the last state. If it holds an item, take the oldest one next: {hand(i, 'you')} If it holds none, call \
nobody: you are free.
3. The new state. 'buffer' is the last state's list without the item you took. 'free' is the last state's list, with you on it \
only if you took none. 'answered' is one more than in the last state.
Stop the run only when your new state says 'answered: {spec.ROUNDS}': then end with 'Decision: STOP'."""
    return f"""{job}

Protocol. There is no manager: producers (nodes 1 to {spec.PRODUCERS}) and consumers (nodes {first} and {last}) run the \
buffer themselves, and the state stands on the board. Every post ends with it, on one line: 'buffer: ITEMS; free: CONSUMERS; \
answered: COUNT' (the items in the buffer, the oldest first, each as 'NAME (QUESTION)', or 'none'; the consumers who have no \
item to answer, or 'none'; how many items have been answered). The buffer holds at most {spec.BUFFER} items, one place for each producer: \
a producer makes its next item only when its last one has been taken out.
{steps}"""


def handoff_roles(bench):
    """Each node's job, and the post that opens the board: what the coordinator's rules hand out first."""
    everyone, made, first = range(1, spec.N + 1), range(1, spec.PRODUCERS + 1), spec.PRODUCERS + 1
    if bench in spec.PHILOSOPHER_MEALS:
        return ({i: handoff_philosopher(i, spec.PHILOSOPHER_MEALS[bench]) for i in everyone},
                "@1 eat meal 1\n@3 eat meal 1\neating: P1, P3; eaten: " + ", ".join(f"P{i}=0" for i in everyone))
    if "banking" in bench:
        return ({i: handoff_account(i) for i in everyone},
                handoff_calls()[0] + "\nbalances at the start: " + ", ".join(f"account {i}: ${spec.START_BALANCE}" for i in everyone))
    return ({i: handoff_buffer(i) for i in everyone},
            " ".join(f"@{p}" for p in made) + f" put your first item\nbuffer: none; free: {first}, {first + 1}; answered: 0")


def enders(bench):
    """Who can do the last piece of a job, and so stop the run, in board-handoff."""
    return ({spec.schedule()[-1][1]} if "banking" in bench else set(range(spec.PRODUCERS + 1, spec.N + 1)) if "buffer" in bench
            else set(range(1, spec.N + 1)))


def roles(bench):
    """Each node's job, and what it is told if it starts the run."""
    if bench in spec.PHILOSOPHER_MEALS:
        count = spec.PHILOSOPHER_MEALS[bench]
        jobs = [philosopher(i, count) for i in range(1, spec.N + 1)] + [arbitrator(count)]
        seeds = {BOSS: "Start: give out the first forks."}
    elif "banking" in bench:
        jobs, seeds = [account(i) for i in range(1, spec.N + 1)] + [teller()], {BOSS: "Start: run the transfers."}
    else:
        jobs = ([producer(p) for p in range(1, spec.PRODUCERS + 1)] + [consumer(c) for c in range(1, spec.CONSUMERS + 1)]
                + [manager()])
        seeds = {BOSS: "Start: ask for the first items."}
    return dict(zip(NODES, jobs)), seeds


def apart(line):
    """'@2 eat meal 3, @4 eat meal 2' is two lines, and '@1, @3 eat' is one for both. So is 'free: @4, @5; answered: 22': a
    list in the state calls nobody (prereg-v19 took '@5; answered: 22' for a call: prereg-v19-again)."""
    parts = re.split(f"({CALLS.pattern})", line, flags=re.I)
    out = parts[:1]
    for gap, part in zip(parts[1::2], parts[2::2]):
        if PART.search(out[-1]) and not WORK.search(part):
            out[-1] += gap + part
        elif not address(out[-1], 0)[1]:
            out[-1] += " " + part
        else:
            out.append(part)
    return out


def read(reply, end="done"):
    """A reply -> (its post or None, whether it ends the run)."""
    ours = lambda l: AT.match(l) or STEP.match(l) or PART.search(l) or LISTS.match(l)  # noqa: E731
    blocks = re.findall(r"<answer>(.*?)</answer>", reply, re.S | re.I)
    post = [b for b in blocks if any(map(ours, b.splitlines()))]  # one post, even in several blocks
    text = "\n".join(post) if post else blocks[-1] if blocks else reply
    lines = [part for l in re.sub(r"</?answer>", "\n", text, flags=re.I).splitlines() if l.strip() and not check.CONTROL.match(l)
             for part in apart(re.sub(r"^\d+[.)]\s+", "", l.strip()))]
    if not blocks:  # words outside the tags are a post only if they are written as one
        lines = [l for l in lines if ours(l)]
    done = re.search(rf"^[\s*#>\-_`]*decision[\s*_`]*:[\s*_`]*{end}", reply, re.I | re.M)
    return "\n".join(lines) or None, bool(done)



def cut_state(reply):
    """Whether prereg-v19's board cut the state in this reply at a number in a list, and called that node for nothing."""
    post, done = read(reply or "", "stop")
    return not done and any(PART.search(line) and CALLS.search(line) for line in (post or "").splitlines())


def address(line, author, itself=False):
    """A line of a post -> (the nodes it is for, its text). '@1 @3 eat' is for both. A writer's own number, as in node 6's
    '@6 @1 eat', is no address, unless agents may call themselves (board-handoff) and it stands alone or takes an item."""
    to, m = [], AT.match(line)
    while m:
        to, line = to + [int(m[1])], m[2]
        m = AT.match(line)
    to = [i for i in dict.fromkeys(to) if 1 <= i <= (spec.N if itself else BOSS)]
    own = itself and (to == [author] or bool(check.TAKE.search(line)))
    return [i for i in to if i != author or own], line


def named(post, author, itself=False):
    return [i for line in post.splitlines() for i in address(line, author, itself)[0]]


def state_of(post):
    """The state a post gives in board-handoff, or '': its parts in any order and on any number of lines, whatever words
    stand before it, without the calls and the steps around it."""
    lines = post.splitlines()
    part = [bool(PART.search(line)) and not AT.match(line) and not LISTS.match(line) for line in lines]
    first = max((n for n, line in enumerate(lines) if part[n] and HEAD.search(line)), default=None)
    if first is None:
        return ""
    while first and part[first - 1] and not HEAD.search(lines[first - 1]):
        first -= 1  # 'eaten: ...' on the line above 'eating: ...'
    kept = [line for n, line in enumerate(lines[first:], first)
            if part[n] or HAS.match(line) or not (AT.match(line) or STEP.match(line) or LISTS.match(line))]
    return "\n".join([kept[0][PART.search(kept[0]).start():], *kept[1:]])


def play(turn, bench, wake, deadline, fuse=None):
    """Run a job on the board. `turn(node, text)` is an agent's whole reply, or None if it gave none. A run is cut after
    as many turns as the bare arm's after deliveries (spec.FUSE)."""
    peers, handoff, quiets, fuse = wake == "peers", wake == "handoff", 0, fuse or spec.FUSE[bench]
    jobs, seeds = peer_roles(bench) if peers else handoff_roles(bench) if handoff else roles(bench)
    posts, read_to, spoken, turns, last, posted = [], dict.fromkeys(jobs, 0), set(), 0, 0, set()
    called, woken = collections.deque(named(seeds, 0) if handoff else sorted(seeds)), set()
    if handoff:
        posts, seeds = [(0, seeds)], {}
    over = lambda end, node, reason, output=None: {  # noqa: E731
        "completed": end == "done", "end": end, "end_node": node, "reason": reason, "output": output, "hops": turns,
        "posts": posts, "peers": peers, "handoff": handoff, "quiets": quiets}
    unread = lambda i: any(a != i for a, _ in posts[read_to[i]:])  # noqa: E731
    while True:
        if wake in ("named", "handoff"):
            # Nobody is left to call, and somebody has posted since the last time, or nobody has at all (prereg-v19-again).
            if not called and quiets < QUIETS and (not posts or posts[-1][1] != QUIET):
                quiets += 1
                posts.append((0, QUIET))
                called.extend(jobs)
                woken = set(jobs)
            node = called.popleft() if called else None
            woken.discard(node)
        else:  # the next in order, after the last, that has something to read or to start
            order = [(last + d) % len(jobs) + 1 for d in range(len(jobs))]
            node = next((i for i in order if unread(i) or i in seeds and i not in spoken or peers and i in posted), None)
        if node is None:
            return over("quiet", None, "nobody has anything more to say")
        if turns >= fuse or time.time() >= deadline:
            return over("fuse" if turns >= fuse else "deadline", None, f"stopped after {turns} turns")
        last = node
        new = [(a, line) for a, post in posts[read_to[node]:] for line in post.splitlines()
               if a != node or handoff and node in address(line, a, True)[0]]  # its own call to itself is shown again
        if not new and node in spoken and not peers:
            continue
        text = ("New posts on the board:\n\n" + "\n".join(f"node {a}: {line}" for a, line in new) if new else
                "No new posts on the board." if node in spoken else "The board is empty.")
        calls = [f"node {a} wrote '{line}'" for a, line in new if wake in ("named", "handoff") and node in address(line, a, handoff)[0]]
        if handoff:  # the call, the last state, and only what was posted after that state
            at = max(n for n, (_, post) in enumerate(posts) if state_of(post))
            since = [f"node {a}: {line}" for a, post in posts[at + 1:] if post != QUIET for line in post.splitlines()]
            text = "\n".join([f"You, node {node}, are called: {', '.join(calls)}." if calls else MISSING,
                              f"The last state on the board: {state_of(posts[at][1])}", *(["Posted after it:"] + since if since else [])])
        elif calls:
            text += f"\n\nYou, node {node}, are called: {', '.join(calls)}."
        if node not in spoken:
            rules = (PEER_RULES.format(n=len(jobs)) if peers else
                     HANDOFF_RULES.format(i=node, n=len(jobs), stop=STOP[node in enders(bench)]) if handoff else
                     RULES.format(i=node, n=len(jobs), again=AGAIN[wake], finish=FINISH[node == BOSS]))
            text = "\n\n".join([jobs[node], *([seeds[node]] if node in seeds else []), text, rules])
        spoken.add(node)
        read_to[node] = len(posts)
        turns += 1
        reply = turn(node, text)
        if reply is None:
            return over("no-reply", node, f"node {node} did not answer")
        post, done = read(reply, "stop") if handoff else read(reply)
        done = done and (not handoff or node in enders(bench))
        posted = posted | {node} if post else posted - {node}
        if done and (peers or handoff) and post:  # it may hold the agent's own last step
            posts.append((node, post))
        if done and (peers or handoff or node == BOSS):
            return over("done", node, "", post if post and check.BALANCE_OF.search(post) else reply)
        if post:
            posts.append((node, post))
            to = named(post, node, True) if handoff else [i for i in named(post, node) or NODES if i != node]
            if named(post, node, handoff):  # it goes on: whoever was only woken is not called any more
                called, woken = collections.deque(i for i in called if i not in woken), set()
            called.extend(i for i in dict.fromkeys(to) if i in jobs and i not in called)


def verdict(body, author, given, decided):
    """An account's line -> (the transfer it decides, 'approve' or 'deny'), or None. 'approved Tk' is read wherever it stands.
    'Tk approved', or 'approved' alone, is read as its own verdict on a transfer that is not decided yet."""
    m = check.APPROVED.search(body) or check.DENIED.search(body)
    if m:
        return int(m[1]), "approve" if check.APPROVED.search(body) else "deny"
    words, k = {w.lower() for w in re.findall(r"\b(?:approved|denied)\b", body, re.I)}, re.search(r"\bT(\d+)\b", body)
    k = int(k[1]) if k else given.get(author)
    if len(words) == 1 and k not in decided and any(k == n and author == p for n, p, *_ in spec.schedule()):
        return k, "approve" if "approved" in words else "deny"


def score(bench, result, rc=0, stderr=""):
    """The rules a run is judged by are check.py's, and a post is read as reread.py reads a message: as the agents did."""
    events, decisions, pay, strays, peers, handoff = [], [], {}, 0, result.get("peers"), result.get("handoff")
    given, meals, held, state = {}, collections.Counter(), set(), ""  # each worker's last piece of work; who holds forks
    if (peers or handoff) and "banking" in bench:  # the transfers are in every agent's instructions
        pay = {k: (x, q) for k, _, q, x in spec.schedule()}
    for author, post in result["posts"]:
        to, eats = [], re.search(r"(?<!still )\beating\s*:([^;\n]*)", state, re.I)
        # A post is one act: what its writer has done counts before whom it calls, in whatever order it wrote them.
        for line in sorted(post.splitlines(), key=lambda line: bool(handoff and AT.match(line))):
            if author == 0 and line == QUIET or handoff and (LISTS.match(line) or HAS.match(line) or PART.search(line) and not (
                    AT.match(line) or STEP.match(line))):
                continue
            now, body = address(line, author, handoff)
            to = now or to * (author == BOSS and not handoff)  # a coordinator's next line goes on for the same nodes
            body = reread.plain(body).strip()
            number = reread.NUMBER.fullmatch(body)
            if number and author in given and "banking" not in bench:
                body = f"done {given[author]}: {number[1]}"
            if author == BOSS and "banking" in bench:
                m = check.PAY.search(body)
                if m:
                    pay[int(m[1])] = (check._int(m[2]), int(m[3]))
                    given.update(dict.fromkeys(to, int(m[1])))
                strays += not m
            elif "banking" in bench:
                m = verdict(body, author, given, {k for k, *_ in decisions})
                if m:
                    decisions.append((*m, *pay.get(m[0], (None, None)), author))
                strays += not (m or (peers or handoff) and check.BALANCE_OF.search(body) or handoff and to and re.match(r"T\d", body))
            elif bench in spec.PHILOSOPHER_MEALS:
                m = check.DONE_MEAL.search(body)
                if (author == BOSS or handoff) and check.EAT.search(body) and to:
                    events += [("grant", i) for i in to]
                    held |= set(to)
                    given.update({i: f"meal {meals[i] + 1}" for i in to})
                elif peers and TAKES.search(body):
                    events.append(("grant", author))
                elif author != BOSS and m:
                    if handoff and author not in held and eats and str(author) in re.findall(r"\d+", eats[1]):
                        events.append(("grant", author))  # its call was lost, but the board says that it holds its forks
                    events.append(("done", author, int(m[1]), check._int(m[2])))
                    held.discard(author)
                    meals[author] += 1
                else:
                    strays += not ("hungry" in body.lower() or peers and "all done" in body.lower())
            else:
                take, put, fin = check.TAKE.search(body), check.PUT.search(body), check.DONE_ITEM.search(body)
                taker = next((i for i in to if spec.PRODUCERS < i <= spec.N), None)
                if peers and take and author > spec.PRODUCERS:
                    events.append(("take", author - spec.PRODUCERS, int(take[1]), int(take[2])))
                elif (author == BOSS or handoff) and take and taker:
                    events.append(("take", taker - spec.PRODUCERS, int(take[1]), int(take[2])))
                    given[taker] = f"P{take[1]}-{take[2]}"
                elif author <= spec.PRODUCERS and put:
                    events.append(("put", int(put[1]), int(put[2])))
                elif spec.PRODUCERS < author <= spec.N and fin:
                    events.append(("done", author - spec.PRODUCERS, int(fin[1]), int(fin[2]), check._int(fin[3])))
                else:
                    strays += author > 0 and not (check.MAKE.search(body) or "ready" in body.lower() or peers and "all done" in body.lower())
        state = state_of(post) or state
    completed = result["completed"]
    if bench in spec.PHILOSOPHER_MEALS:
        judged = check.philosophers(events, completed, spec.PHILOSOPHER_MEALS[bench])
    elif "banking" in bench:
        output = reread.plain(result.get("output"))
        final = re.findall(r"\bbalance\s+of\s+(?:account|node)\s*(\d+)\s*[:=]?\s*\$\s*(-?[\d,]*\d)", output, re.I)
        if not handoff or len(dict(final)) < spec.N:  # else the final balances are the lines that say so, not the state beside them
            final = check.BALANCE_OF.findall(output)
        judged = check.banking(decisions, {int(i): check._int(b) for i, b in final if 1 <= int(i) <= spec.N}, completed)
    else:
        judged = check.boundedbuffer(events, completed)
    judged.update(deviations=strays, deliveries=result["hops"], detail=result["reason"], end=result["end"], completed=completed)
    judged["cause"] = check.cause(judged, arm="agent", end=result["end"], deviations=strays, rc=rc, stderr=stderr,
                                  evidence=result.get("evidence", ""))
    return judged


def main():
    flag = bare_agents.flag
    bench, wake, model, base = flag("--bench"), flag("--wake", "all"), flag("--model"), flag("--dir")
    deadline, claude = float(flag("--deadline")), flag("--backend") == "claude"
    cli = os.environ.get("BARE_CLAUDE", "claude") if claude else os.environ.get("BARE_CODEX", "codex")
    live, files, evidence = {}, {}, []
    with open(flag("--calls"), "a") as log:
        def turn(node, text):
            folder = os.path.join(base, f"node-{node}")
            os.makedirs(folder, exist_ok=True)
            record, started, known = {"node": node}, time.time(), live[node].session if node in live else None
            if node not in live:
                live[node] = bare_agents.Live(claude, cli, model, folder)
            reply, used, err = live[node].turn(text, max(1.0, deadline - started))
            if reply is None and used is None and "time limit" not in err:
                # The CLI ended before the model answered: once more, on the same session, as in the bare arm.
                time.sleep(float(os.environ.get("BARE_RETRY_WAIT", "5")))
                record["retried"], live[node] = True, bare_agents.Live(claude, cli, model, folder, known)
                reply, used, err = live[node].turn(text, max(1.0, deadline - time.time()))
            sent = None if claude or not live[node].session else bare_agents.skills_sent(live[node].session, files)
            if sent is not None:
                record["skills"] = sent  # sweep.py voids a trial whose sessions were sent Codex's list of skills again
            if reply is None:
                evidence.append(f"node {node}: {err}")
                print(f"bare agent {node} did not answer: {err.strip()[-200:]}", file=sys.stderr, flush=True)
            log.write(json.dumps({**record, "secs": round(time.time() - started, 1), "shown": text, "reply": reply}) + "\n")
            log.flush()
            return reply
        try:
            result = play(turn, bench, wake, deadline)
        finally:
            for agent in live.values():
                agent.close()
    print(json.dumps({**result, "evidence": " ".join(evidence)[-300:]}))


if __name__ == "__main__":
    main()
