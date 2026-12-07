#!/bin/bash
# On the run machine: the prover study's runs, one at a time (prover/README.md).
#   bash prover/run.sh 1 [--shard I/N]   the plan's first pass, from where it left off (every Nth problem from the Ith)
#   bash prover/run.sh check sample      the named problems of prover/build on both sides, counting for nothing
#   bash prover/run.sh stub              every problem's program with stub agents: no model, a check of the programs
# Needs `bash prover/lockdown.sh on` first. A run's folder is ~/prover-run while it goes; it is then moved under
# /var/lib/prover, out of the agents' reach, where ledger.tsv has a line for every run.
# PROVER_ENV is the machine's environment file, OMAR_LOCAL where OMAR is installed (infra/bootstrap.sh).
# PROVER_LEAVE, if set, is a time (UTC, written as UNTIL below) after which this machine starts no run.
set -u
cd "$(dirname "$0")/.."
ROOT=$(pwd); . ./versions.env; . "${PROVER_ENV:-$HOME/omar-rerun.env}"
L=${OMAR_LOCAL:-$ROOT/local}; B=$ROOT/prover/build; KEEP=/var/lib/prover; W=$HOME/prover-run; PASS=${1:?pass, check or stub}; shift
LIMIT=7200                    # seconds a run may take
CAP=85                        # no run starts at or above this much of the week's Codex use (percent)
UNTIL=2026-12-12T00:00        # no run starts after this (UTC)
SHARED_UNTIL=2026-12-06T10:00 # the Savina run's Codex trials are over by then (UTC)
[ -n "${PROVER_LEAVE:-}" ] && [ "$PROVER_LEAVE" \< "$UNTIL" ] && UNTIL=$PROVER_LEAVE
exec 9> "$HOME/.prover.lock"; flock -n 9 || { echo "a prover run is already going on this machine"; exit 1; }
# Between runs every agent on the machine is ended: never beside the benchmark's own runs.
pgrep -f "run/schedule[.]py" > /dev/null && { echo "the benchmark's scheduler is running on this machine: not starting"; exit 1; }

py() { ( cd "$ROOT" && python3 -c "import sys; sys.path.insert(0, 'run'); $1" ); }
past() { [ "$(date -u +%Y-%m-%dT%H:%M)" \> "$1" ]; }
clear_agents() { py "import machine; machine.clear()" > /dev/null 2>&1; pkill -u "$(id -u)" -f "[c]odex exec" 2>/dev/null; }

if [ "$PASS" = stub ]; then
    for dir in "$B"/*/; do
        name=$(basename "$dir"); rm -rf "$W"; mkdir -p "$W"; cp "$dir/Prover.stub.omar" "$W/Prover.omar"
        ( cd "$W" && OMARC_BIN=$L/bin/omarc timeout 600 "$L/bin/omar-dsl" -c "$L/config-stub.toml" run "$W/Prover.omar" --replace --fg < /dev/null > run.log 2>&1 )
        echo "$name: exit $? | $(grep -c '^Output chair\.[emsj]' "$W/run.log") messages routed | $(grep -o '^Output chair.verdict = "[A-Z]* on attempt [0-9]' "$W/run.log" || echo 'no verdict')"
        clear_agents
    done
    rm -rf "$W"; exit 0
fi

# The week's Codex allowance is shared with the Savina run under prereg-v14. While that run's Codex trials are
# going, the prover stays under a ceiling that rises as fast as that run uses the week, so it keeps its share.
# The prover never starts a run at or above CAP.
USED=-1 REFUSING=0 CEILING=$CAP
may_start() {
    read -r USED REFUSING < <(py "import codex_quota; s = codex_quota.state() or {}; print(s.get('used', -1), int(bool(s.get('limited'))))")
    [ "${USED%.*}" -ge 0 ] 2>/dev/null || return 1   # Codex did not say
    [ -f "$HOME/.prover-start" ] || echo "$(date +%s) $USED" > "$HOME/.prover-start"
    CEILING=$(python3 - "$(cat "$HOME/.prover-start")" "$SHARED_UNTIL" "$CAP" <<'PY'
import calendar, sys, time
(began, used_then), shared_until, cap = map(float, sys.argv[1].split()), calendar.timegm(time.strptime(sys.argv[2], "%Y-%m-%dT%H:%M")), int(sys.argv[3])
print(cap if time.time() >= shared_until else int(min(cap, used_then + 12 + 1.2 * (time.time() - began) / 3600)))
PY
)
    [ "$REFUSING" = 0 ] && [ "${USED%.*}" -lt "$CEILING" ]
}

# OMAR has Codex delete an agent's session record as it ends the agent, an instant after the agent's last answer.
# Here it is told not to (OMAR_PERSIST_WORKER_SESSIONS), and a second name for every record (a hard link), made
# while the agent works, keeps the record whole either way.
keep_sessions() {
    ( cd "$CODEX_HOME/sessions" 2>/dev/null && find . -type f -newer "$W/began" | while read -r f; do
          [ -e "$W/sessions/$f" ] || { mkdir -p "$W/sessions/${f%/*}"; ln "$f" "$W/sessions/$f"; }
      done ) 2>/dev/null
}
logged() { sudo journalctl -q -o cat --since "@$(cat "$W/began")" --until "@$(( $(cat "$W/ended") + 1 ))" "$@" 2>/dev/null; }

one() {   # name side: one run that counts, run again while it does not
    local name=$1 side=$2 try=1 void dest session
    while :; do
        until may_start; do
            past "$UNTIL" && { echo "past $UNTIL: stopping"; exit 0; }
            [ "${USED%.*}" -ge "$CAP" ] 2>/dev/null && { echo "Codex use ${USED}%: no run starts at or above ${CAP}%, stopping"; exit 0; }
            echo "  $(date -u +%H:%M) waiting: Codex use ${USED}% against a ceiling of ${CEILING}%$([ "$REFUSING" = 0 ] || echo ', and Codex is refusing work')"; sleep 600
        done
        past "$UNTIL" && { echo "past $UNTIL: stopping"; exit 0; }
        echo "=== $(date -u +%H:%M:%S) $name $side$([ $try = 1 ] || echo ", run $try") | Codex use ${USED}%"
        clear_agents; rm -rf "$W"; mkdir -p "$W/work" "$W/sessions" "$CODEX_HOME/sessions"
        bash prover/lockdown.sh status > "$W/lockdown-before" 2>&1
        sudo stat -c %s /var/log/prover-dns.log > "$W/dns.from" 2>/dev/null
        sleep 2; date +%s > "$W/began"   # what this script did itself falls before the run in the system's logs
        ( while [ ! -f "$W/ended" ]; do keep_sessions; sleep 0.2; done ) &
        if [ "$side" = omar ]; then
            cp "$B/$name/Prover.omar" "$W/Prover.omar"
            ( cd "$W" && OMAR_PERSIST_WORKER_SESSIONS=1 OMARC_BIN=$L/bin/omarc timeout $LIMIT "$L/bin/omar-dsl" -c "$L/config-sol.toml" run "$W/Prover.omar" --replace --fg < /dev/null > run.log 2>&1; echo "exit $?" > exit.log )
            session=$(sed -n 's/^Started session \([^;]*\);.*/\1/p' "$W/run.log" | head -1)
            [ -z "$session" ] || timeout 300 "$L/bin/omar-dsl" -c "$L/config-sol.toml" down -s "$session" > /dev/null 2>&1
        else
            ( cd "$W/work" && timeout $LIMIT codex exec --dangerously-bypass-approvals-and-sandbox --json --skip-git-repo-check -m "$CODEX_MODEL" - \
                < "$B/$name/prompt.txt" > "$W/events.jsonl" 2> "$W/stderr.log"; echo "exit $?" > "$W/exit.log" )
        fi
        keep_sessions; date +%s > "$W/ended"; wait
        sleep 3; clear_agents
        # What the system logged during the run: the names asked of the resolver, the connections the firewall
        # refused, and every use of sudo (so nobody uses it on the machine while a run goes).
        sudo tail -c "+$(( $(cat "$W/dns.from" 2>/dev/null || echo 0) + 1 ))" /var/log/prover-dns.log > "$W/dns.log" 2>/dev/null
        logged -k | grep "prover-blocked" > "$W/blocked.log"
        logged -t sudo | grep "COMMAND=" > "$W/sudo.log"
        # Files the agents left outside the run's folder go with it, so that no later run can read them.
        [ -z "${session:-}" ] || [ ! -d "$HOME/.omar/sessions/$session" ] || mv "$HOME/.omar/sessions/$session" "$W/omar-session"
        find /tmp /var/tmp /dev/shm -xdev -user "$(id -u)" -type f -newer "$W/began" 2>/dev/null | while read -r f; do
            mkdir -p "$W/left${f%/*}"; mv "$f" "$W/left$f"; done 2>/dev/null
        bash prover/lockdown.sh status > "$W/lockdown-after" 2>&1
        python3 prover/scan.py "$W" "$side"; void=$?
        dest=$KEEP/$PASS/$name-$side
        case $void in 0) ;; 3) dest=$dest.void$try ;; *) dest=$dest.unscanned ;; esac   # 3: the run does not count
        python3 - "$W/scan.json" "$PASS" "$name" "$side" "$try" "${PROVER_MACHINE:-$(hostname -s)}" <<'PY' | sudo tee -a "$KEEP/ledger.tsv" > /dev/null
import json, sys, time
s = json.load(open(sys.argv[1])); t = s["tokens"]
print("\t".join(map(str, [time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(s["began"])), *sys.argv[2:6],
                          "; ".join(s["void"]) or "counts", s["verdict"], s["secs"], s["exit"], s["calls"], t["all"],
                          t["input"] - t["cached"], t["cached"], t["output"], s["sessions"], sys.argv[6]])))
PY
        # Out of the agents' reach: the run's folder, and the records Codex still holds of it (never an older one).
        find "$CODEX_HOME/sessions" -type f -newer "$W/began" -delete 2>/dev/null
        sudo rm -rf "$dest"; sudo mv "$W" "$dest"; sudo chown -R root:root "$dest"; sudo chmod -R go-rwx "$KEEP"
        [ $void = 0 ] && return 0
        [ $void = 3 ] || { echo "$name $side: the scan failed, its records are in $dest: stopping"; exit 1; }
        try=$((try + 1)); [ $try -le 3 ] || { echo "$name $side: three runs did not count: stopping"; exit 1; }
    done
}

sudo mkdir -p "$KEEP/$PASS"; sudo touch "$KEEP/ledger.tsv"
done_already() { sudo awk -F'\t' -v p="$PASS" -v n="$1" -v s="$2" '$2 == p && $3 == n && $4 == s && $6 == "counts" {f = 1} END {exit !f}' "$KEEP/ledger.tsv"; }
if [ "$PASS" = check ]; then
    for name in "$@"; do one "$name" omar; one "$name" prompt; done
    exit 0
fi
SHARD=0 SHARDS=1; [ "${1:-}" = --shard ] && { SHARD=${2%/*}; SHARDS=${2#*/}; }
i=-1
while IFS=$'\t' read -r pass name first <&3; do
    [ "$pass" = "$PASS" ] || continue
    i=$((i + 1)); [ $((i % SHARDS)) = "$SHARD" ] || continue
    for side in "$first" $([ "$first" = omar ] && echo prompt || echo omar); do
        done_already "$name" "$side" || one "$name" "$side"
    done
done 3< "$B/plan.tsv"
echo "=== pass $PASS$([ "$SHARDS" = 1 ] || echo ", share $SHARD of $SHARDS,") is done at $(date -u '+%Y-%m-%d %H:%M') UTC"
