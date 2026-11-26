#!/bin/sh
# Pause only this run's userspace capture reader while its HP1 DMA keeps running.
set -eu
[ "$#" -eq 2 ] && [ "$1" = live ] && [ "$(id -u)" = 0 ] ||
    { echo 'usage: run_p6_003_reader_pause.sh live NEW_EVIDENCE_DIR' >&2; exit 2; }
out=$2
bundle=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
mkdir -- "$out"
paused=
resume_reader() {
    if [ -n "$paused" ]; then
        kill -CONT "$paused" 2>/dev/null || :
        paused=
    fi
}
trap resume_reader EXIT
trap 'resume_reader; exit 1' HUP INT TERM

snapshot() {
    name=$1
    cat /proc/meminfo > "$out/mem-$name.txt"
    if [ -r /proc/vmallocinfo ]; then
        cat /proc/vmallocinfo > "$out/vmalloc-$name.txt"
    fi
}

snapshot before
sh "$bundle/run_p6_002_mic_hybrid.sh" live "$out" &
runner_pid=$!
sent=false
for attempt in $(seq 1 850); do
    if grep -q '^ASR_STIMULUS_START ' "$out/live/stimulus-cues.log" 2>/dev/null &&
       grep -q '^MIC_INGEST ' "$out/live/ingest.log" 2>/dev/null &&
       grep -q '^ASR_HYBRID_HAL job_id=' "$out/live/recognizer.log" 2>/dev/null; then
        grep -q '^ASR_STIMULUS_STOP ' "$out/live/stimulus-cues.log" && break
        files=$(awk -v pp="$runner_pid" '$1=="PPid:" && $2==pp {print FILENAME}' \
            /proc/[0-9]*/status 2>/dev/null || :)
        for status in $files; do
            pid=${status%/status}
            [ "$(readlink "$pid/exe" 2>/dev/null || :)" = "$bundle/mic-live-stream" ] || continue
            paused=${pid#/proc/}
            break
        done
        if [ -n "$paused" ]; then
            kill -STOP "$paused"
            for j in 1 2 3 4 5; do
                if grep -Eq '^State:[[:space:]]+T' "/proc/$paused/status"; then break; fi
                sleep 0.02
            done
            grep -Eq '^State:[[:space:]]+T' "/proc/$paused/status"
            grep '^State:' "/proc/$paused/status" > "$out/reader-state-during.txt"
            printf '<6>ASR_P6003_READER_PAUSE out=%s pid=%s\n' "$out" "$paused" > /dev/kmsg
            snapshot paused
            sleep 2
            grep -Eq '^State:[[:space:]]+T' "/proc/$paused/status"
            printf '<6>ASR_P6003_READER_RESUME out=%s pid=%s\n' "$out" "$paused" > /dev/kmsg
            resume_reader
            sent=true
            break
        fi
    fi
    kill -0 "$runner_pid" 2>/dev/null || break
    sleep 0.1
done
rc=0
wait "$runner_pid" || rc=$?
snapshot after
[ "$sent" = true ] && [ "$rc" -eq 0 ] || exit 1
test ! -e /dev/asr-projection-exec && test ! -e /dev/asr-mic-live
echo 'ASR_P6003_READER_PAUSE_COMPLETED'
