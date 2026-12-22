"""Messages the other agent understood are read; broken rules stay broken.
Run: python3 savina/test_reread.py"""
import reread
import spec


def run_of(eat, done="done meal {k}: {a}"):
    """A correct run of Philosophers, one meal at a time, in the given words."""
    messages = []
    for k in range(1, spec.MEALS + 1):
        for i in range(1, spec.N + 1):
            messages.append({"from": 6, "to": i, "body": eat})
            messages.append({"from": i, "to": 6, "body": done.format(k=k, a=sum(spec.meal(i, k)))})
    return {"end": "done", "messages": messages}


def test_understood_messages_are_read():
    job = "philosophers-matched"
    assert reread.score(job, run_of("eat"))["success"]
    for eat in ("Forks 1 and 2 are free, so node 1 can eat now.\n\neat", "<|answer|>eat</|answer|>", '<invoke name="answer">eat', "**eat**"):
        run = run_of(eat)
        assert reread.score(job, reread.reread(job, run))["success"], eat
    assert not reread.score(job, run_of("Node 1 is next.\n\neat"))["success"]
    assert reread.score(job, reread.reread(job, run_of("eat", "{a}")))["success"]


def test_broken_rules_stay_broken():
    job = "philosophers-matched"
    run = run_of("eat")
    run["messages"].insert(0, {"from": 6, "to": 2, "body": "eat"})  # shares a fork with philosopher 1
    assert reread.score(job, reread.reread(job, run))["safety_violations"]
    run = run_of("Node 2 cannot eat yet: node 1 holds fork 2.")
    assert not reread.score(job, reread.reread(job, run))["success"]
    run = dict(run_of("eat"), end="quiet")
    assert not reread.score(job, reread.reread(job, run))["success"]


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
