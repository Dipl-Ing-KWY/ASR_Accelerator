#!/bin/sh
# P9-T02 exploratory Cortex-A9 measurements, using only BusyBox and the CPU runtime.
set -eu

if [ "$#" -ne 4 ]; then
    echo "usage: $0 TTS_BINARY PROFILE_ROOT TEXT_FILE NEW_RESULT_DIR" >&2
    exit 2
fi
binary=$1
profiles=$2
text=$3
results=$4

test -x "$binary"
test -f "$text"
for candidate in aishell3-low huayan-x-low; do
    test -f "$profiles/$candidate/profile.json"
    test -f "$profiles/$candidate/profile.t2.json"
done
mkdir "$results"
uname -a >"$results/uname.txt"
sha256sum "$binary" "$text" >"$results/inputs.sha256"
grep -E '^(MemAvailable|CmaFree):' /proc/meminfo >"$results/before.txt"

exit_status=0
for candidate in aishell3-low huayan-x-low; do
    for profile_name in profile.json profile.t2.json; do
        profile="$profiles/$candidate/$profile_name"
        run="$results/$candidate-$profile_name"
        mkdir "$run"
        sha256sum "$profile" >>"$results/inputs.sha256"
        "$binary" --profile "$profile" --text-file "$text" --output "$run/audio" --repeat 3 \
            >"$run/runtime.jsonl" 2>"$run/runtime.stderr" &
        pid=$!
        while [ -r "/proc/$pid/status" ]; do
            {
                read -r uptime rest < /proc/uptime
                printf 'uptime_s %s\n' "$uptime"
                grep -E '^(VmRSS|VmHWM|Threads):' "/proc/$pid/status" 2>/dev/null || true
                grep '^Pss:' "/proc/$pid/smaps_rollup" 2>/dev/null || true
                cat "/proc/$pid/stat" 2>/dev/null || true
                grep -E '^(MemAvailable|CmaFree):' /proc/meminfo
            } >>"$run/resources.log"
            sleep 0.25
        done
        if wait "$pid"; then
            printf '%s PASS\n' "$run" >>"$results/status.txt"
        else
            printf '%s FAIL %s\n' "$run" "$?" >>"$results/status.txt"
            exit_status=1
        fi
    done
done
grep -E '^(MemAvailable|CmaFree):' /proc/meminfo >"$results/after.txt"
cat "$results/status.txt"
exit "$exit_status"
