#!/bin/sh
# Claude Code as every setup starts it: signed in from a file, as on a person's machine (Claude Code keeps a sign-in it gets
# as a variable from the programs it starts, and OMAR then takes it for signed out), and with its session files always on
# (OMAR starts its workers without them, and every call has to be counted).
[ -r /opt/bench/sign-in ] && export CLAUDE_CODE_OAUTH_TOKEN="$(cat /opt/bench/sign-in)"
unset CLAUDE_CODE_SKIP_PROMPT_HISTORY
exec /opt/claude "$@"
