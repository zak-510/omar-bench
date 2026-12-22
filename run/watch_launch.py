#!/usr/bin/env python3
"""Keep how each Claude Code process on this machine is started, beside a run.

  python3 run/watch_launch.py OUT [hours at most]

It is a watcher beside the run, not part of it: every second it looks at the
`claude` processes alive and changes nothing. For each kind of process (a plain
session: started with -p and a list of tools switched off; the scheduler's own
check for a usage limit: started with -p and no such list; an OMAR agent: any
other) it keeps the options on the command line and a few named settings of the
environment. Kept: the names of the options, and the values of
--disallowedTools, --model, --output-format, --permission-mode and --settings.
Nothing a prompt holds is kept, and no session id, path or token.

OUT is JSON: each distinct way a process was started and how many were started
that way. It is written every 20 seconds, when the file OUT.stop appears and
when the watcher is told to end.
"""
import collections
import json
import os
import signal
import sys
import time

OUT = sys.argv[1]
LIMIT = time.time() + 3600 * float(sys.argv[2] if len(sys.argv) > 2 else 12)
VALUES = {"--disallowedTools", "--model", "--output-format", "--permission-mode", "--settings"}
ENV = ("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CODE_DISABLE_ORG_MEMORY", "CLAUDE_CODE_SKIP_PROMPT_HISTORY",
       "CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION", "CLAUDE_CODE_ENABLE_TELEMETRY", "DISABLE_AUTOUPDATER", "ENABLE_TOOL_SEARCH")
seen, ways = set(), collections.Counter()


def look():
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            argv = open(f"/proc/{pid}/cmdline", "rb").read().decode("utf-8", "replace").split("\0")
            start = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[19]
        except (OSError, IndexError):
            continue
        if not argv or os.path.basename(argv[0]) != "claude" or (pid, start) in seen:
            continue
        seen.add((pid, start))
        opts = []
        for i, a in enumerate(argv[1:], 1):
            if a == "-p" or a.startswith("--"):
                name = a.split("=", 1)[0]
                if name in VALUES:
                    value = a.split("=", 1)[1] if "=" in a else argv[i + 1] if i + 1 < len(argv) else ""
                    opts.append(f"{name} {value[:400]}")
                else:
                    opts.append(name)
        try:
            pairs = open(f"/proc/{pid}/environ", "rb").read().decode("utf-8", "replace").split("\0")
            env = dict(x.split("=", 1) for x in pairs if "=" in x)
        except OSError:
            env = {}
        plain = "-p" in argv[1:]
        kind = ("plain session" if any(o.startswith("--disallowedTools") for o in opts) else "limit check") if plain else "OMAR agent"
        ways[json.dumps({"kind": kind, "options": sorted(opts), "environment": {k: env[k] for k in ENV if k in env}},
                        sort_keys=True)] += 1


def write():
    with open(OUT + ".tmp", "w") as f:
        json.dump([dict(json.loads(k), processes=v) for k, v in ways.most_common()], f, indent=1)
    os.replace(OUT + ".tmp", OUT)


def main():
    signal.signal(signal.SIGTERM, lambda *a: (write(), sys.exit(0)))
    last = 0
    while time.time() < LIMIT and not os.path.exists(OUT + ".stop"):
        look()
        if time.time() - last > 20:
            write()
            last = time.time()
        time.sleep(1)
    write()


if __name__ == "__main__":
    main()
