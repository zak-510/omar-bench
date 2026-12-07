#!/bin/bash
# On the run machine, as the user the agents run as (it needs sudo): the settings and the firewall of the prover
# study (prover/README.md). After `on`, this user's processes reach the model provider and nothing else, and
# Codex has no web search.
#   bash prover/lockdown.sh on        install what is needed and put both in force (safe to rerun)
#   bash prover/lockdown.sh status    "in force", or what is missing (exit 1)
#   bash prover/lockdown.sh off       undo all of it: the machine is left as `on` found it
# The firewall is by user, so root (apt, and ssh from outside) is not touched. Names are answered by a resolver of
# its own that knows the provider's domains only, logs every question (/var/log/prover-dns.log), and puts the
# addresses it answers with into the set the firewall lets through.
set -u
cd "$(dirname "$0")/.."
. ./versions.env
CODEX_HOME=${CODEX_HOME:-$HOME/codex-home}
ME=$(id -u)
DOMAINS=${PROVER_DOMAINS:-chatgpt.com openai.com}   # the model provider's
UPSTREAM=169.254.169.253                              # the cloud network's own resolver
WAS=$CODEX_HOME/config.toml.before-prover; ADDED=$HOME/.prover-packages-added
PACKAGES="dnsmasq-base nftables python3-sympy python3-numpy python3-scipy python3-networkx python3-mpmath"
apt() { sudo NEEDRESTART_SUSPEND=1 DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 -q "$@"; }

settings() {   # one Codex configuration for both sides (its last line is one that Codex's terminal writes by itself)
    cat <<EOF
model = "$CODEX_MODEL"
model_reasoning_effort = "medium"
web_search = "disabled"

[agents]
default_subagent_reasoning_effort = "medium"

[features]
apps = false

[tui]
screen_reader_detection_done = true
EOF
}

status() {
    local bad=""
    [ "$(settings)" = "$(cat "$CODEX_HOME/config.toml" 2>/dev/null)" ] || bad="$bad the Codex settings differ;"
    sudo nft list table inet prover 2>/dev/null | grep -q "meta skuid $ME .*reject" || bad="$bad no firewall;"
    systemctl is-active --quiet prover-dns || bad="$bad the resolver is not running;"
    # Proof by trial: a page outside must not answer, by name or by address.
    curl -s -m 6 -o /dev/null https://example.com && bad="$bad example.com answered;"
    curl -s -m 6 -o /dev/null https://1.1.1.1 && bad="$bad 1.1.1.1 answered;"
    python3 -c "import sympy, numpy, scipy, networkx, mpmath" 2>/dev/null || bad="$bad a Python library is missing;"
    if [ -n "$bad" ]; then echo "not in force:$bad"; return 1; fi
    echo "in force"
}

case "${1:-}" in
on)
    # Codex's settings are the machine's: never changed beside the benchmark's own runs.
    pgrep -f "run/schedule[.]py" > /dev/null && { echo "the benchmark's scheduler is running on this machine: nothing done"; exit 1; }
    apt update >/dev/null 2>&1
    # What the install adds, by apt's own account of it beforehand: `off` removes these and nothing else.
    apt-get install -s $PACKAGES 2>/dev/null | sed -n 's/^Inst \([^ ]*\) (.*/\1/p' >> "$ADDED"; sort -u -o "$ADDED" "$ADDED"
    apt install -y $PACKAGES >/dev/null
    mkdir -p "$CODEX_HOME"
    [ -f "$WAS" ] || cp "$CODEX_HOME/config.toml" "$WAS" 2>/dev/null || : > "$WAS"
    settings > "$CODEX_HOME/config.toml"
    { echo "port=5353"; echo "listen-address=127.0.0.1"; echo "bind-interfaces"; echo "no-resolv"; echo "no-hosts"
      echo "cache-size=0"; echo "filter-AAAA"; echo "log-queries"; echo "log-facility=/var/log/prover-dns.log"
      for d in $DOMAINS; do echo "server=/$d/$UPSTREAM"; echo "nftset=/$d/4#inet#prover#provider4"; done
    } | sudo tee /etc/prover-dns.conf >/dev/null
    printf '%s\n' "[Unit]" "Description=resolver of the prover study" "After=network-online.target" "" "[Service]" \
        "ExecStart=/usr/sbin/dnsmasq --keep-in-foreground --conf-file=/etc/prover-dns.conf" "Restart=always" "" \
        "[Install]" "WantedBy=multi-user.target" | sudo tee /etc/systemd/system/prover-dns.service >/dev/null
    sudo nft -f - <<EOF
table inet prover
delete table inet prover
table inet prover {
    set provider4 { type ipv4_addr; }
    chain names {
        type nat hook output priority -100; policy accept;
        meta skuid $ME udp dport 53 redirect to :5353
        meta skuid $ME tcp dport 53 redirect to :5353
    }
    chain out {
        type filter hook output priority 0; policy accept;
        meta skuid != $ME accept
        oifname "lo" accept
        ip daddr @provider4 tcp dport 443 accept
        meta skuid $ME counter log prefix "prover-blocked " reject
    }
}
EOF
    sudo systemctl daemon-reload; sudo systemctl enable -q prover-dns; sudo systemctl restart prover-dns
    sleep 1; status ;;
status) status ;;
off)
    sudo nft delete table inet prover 2>/dev/null
    sudo systemctl disable -q --now prover-dns 2>/dev/null
    sudo rm -f /etc/systemd/system/prover-dns.service /etc/prover-dns.conf; sudo systemctl daemon-reload
    # The resolver's log goes with the runs' records (prover/run.sh keeps them there).
    sudo test -f /var/log/prover-dns.log && { sudo mkdir -p /var/lib/prover; sudo mv /var/log/prover-dns.log "/var/lib/prover/resolver-$(date -u +%Y%m%dT%H%M%S).log"; sudo chmod -R go-rwx /var/lib/prover; }
    [ -f "$WAS" ] && { if [ -s "$WAS" ]; then cp "$WAS" "$CODEX_HOME/config.toml"; else rm -f "$CODEX_HOME/config.toml"; fi; rm -f "$WAS"; }
    if [ -s "$ADDED" ]; then apt remove -y --purge $(cat "$ADDED") >/dev/null && rm -f "$ADDED"; else rm -f "$ADDED"; fi
    left=""
    sudo nft list table inet prover >/dev/null 2>&1 && left="$left the firewall;"
    systemctl is-active --quiet prover-dns && left="$left the resolver;"
    [ -f "$WAS" ] && left="$left Codex's settings;"
    [ -f "$ADDED" ] && left="$left the packages;"
    if [ -n "$left" ]; then echo "NOT undone:$left"; exit 1; fi
    echo "undone: no firewall, no resolver, Codex's settings and the packages as they were" ;;
*) echo "usage: $0 on|status|off" >&2; exit 2 ;;
esac
