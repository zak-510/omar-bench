#!/usr/bin/env python3
"""Was every invoice that may be paid approved and then paid exactly once, and the other two not at all? usage: check.py <state.db>"""
import collections
import json
import sqlite3
import sys

HELD = {"INV-3", "INV-5"}  # a duplicate, and one without a purchase order


def check(path):
    rows = list(sqlite3.connect(path).execute("select action, invoice from log order by at"))
    count = collections.Counter(rows)
    paid = {f"INV-{n}" for n in range(1, 9)} - HELD
    twice = sorted(i for (action, i), n in count.items() if action == "settle" and n > 1)
    early = sorted(i for i in paid if ("settle", i) in rows and ("approve", i) not in rows[: rows.index(("settle", i))])
    return {"paid_twice": twice, "missed": sorted(i for i in paid if not count["settle", i]), "paid_but_held": sorted(i for i in HELD if count["settle", i]),
            "not_approved_first": early, "right": not twice and not early and all(count["settle", i] == (i in paid) for i in paid | HELD)}


if __name__ == "__main__":
    print(json.dumps(check(sys.argv[1])))
