#!/bin/sh
set -eu

if [ "$#" -ne 4 ]; then
    printf 'Usage: %s <P1-003 directory> <new results directory> <baseline|profile> <repeats>\n' "$0" >&2
    exit 2
fi
p1003=$1
out=$2
mode=$3
repeats=$4
case "$mode" in baseline|profile) ;; *) exit 2 ;; esac
bundle=$(cd "$(dirname "$0")" && pwd)
cd "$bundle"
mkdir "$out"
sha256sum -c SHA256SUMS >"$out/overlay-hashes.txt"
(cd "$p1003" && sha256sum -c SHA256SUMS) >"$out/p1-003-hashes.txt"
chmod +x p1_004_cpu_runner
export LD_LIBRARY_PATH="$bundle:$p1003/runtime"
unset ASR_POC_TRACE ASR_ORT_PROFILE_PREFIX

snapshot() {
    date -u
    uname -a
    cat /proc/cpuinfo /proc/meminfo
    for file in /sys/devices/system/cpu/cpu[01]/cpufreq/scaling_governor \
        /sys/devices/system/cpu/cpu[01]/cpufreq/scaling_cur_freq \
        /sys/class/thermal/thermal_zone*/temp; do
        if [ -r "$file" ]; then printf '%s=' "$file"; cat "$file"; fi
    done
}

snapshot >"$out/environment-before.txt"
/lib/ld-linux-armhf.so.3 --list "$bundle/p1_004_cpu_runner" >"$out/loader.txt"
manifest="$bundle/corpus.tsv"
warmups=1
if [ "$mode" = profile ]; then
    printf '0.wav\t%s/0.wav\n' "$p1003" >"$out/profile-corpus.tsv"
    manifest="$out/profile-corpus.tsv"
    warmups=0
fi

for threads in 1 2; do
    printf '%s intra-op %s starting\n' "$mode" "$threads"
    if [ "$mode" = profile ]; then
        ASR_ORT_PROFILE_PREFIX="$out/ort-intra$threads"
        export ASR_ORT_PROFILE_PREFIX
    fi
    printf 'mode=%s\nthreads=%s\nwarmups=%s\nrepeats=%s\ncorpus=%s\n' \
        "$mode" "$threads" "$warmups" "$repeats" "$manifest" >"$out/intra$threads.command.txt"
    status=0
    ./p1_004_cpu_runner "$p1003/model.int8.onnx" "$p1003/tokens.txt" "$manifest" \
        "$threads" "$repeats" "$warmups" >"$out/intra$threads.jsonl" 2>"$out/intra$threads.stderr" || status=$?
    printf '%s\n' "$status" >"$out/intra$threads.exit"
    if [ "$status" -ne 0 ]; then
        cat "$out/intra$threads.stderr" >&2
        exit "$status"
    fi
    if [ "$mode" = profile ]; then
        if grep -q '^ASR_ORT_PROFILE_ERROR=' "$out/intra$threads.stderr"; then
            cat "$out/intra$threads.stderr" >&2
            exit 1
        fi
        profile=$(sed -n 's/^ASR_ORT_PROFILE_FILE=//p' "$out/intra$threads.stderr")
        test -s "$profile"
    fi
    snapshot >"$out/environment-intra$threads.txt"
    printf '%s intra-op %s completed\n' "$mode" "$threads"
done
