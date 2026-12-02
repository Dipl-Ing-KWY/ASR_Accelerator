#!/bin/sh
# Direct-exec helper for the single frozen Stage B CPU_ONLY microphone profile.
set -eu
test "$#" -eq 2
bundle=$1
runs=$2
case "$bundle:$runs" in /tmp/*:/tmp/*) ;; *) exit 2 ;; esac
test -d "$runs"
test -r "$bundle/run_navigator_console_capture.sh"
umask 077
slot=$(mktemp -d "$runs/session.XXXXXXXX")
printf 'Navigator finite microphone evidence: %s\n' "$slot/capture" >&2
exec sh "$bundle/run_navigator_console_capture.sh" "$bundle" "$slot/capture" capture-only </dev/null
