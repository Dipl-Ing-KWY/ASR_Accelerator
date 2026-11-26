#!/bin/sh
# Repeat the verified finite real-MIC/HYBRID lifecycle on an unchanged board.
set -eu
[ "$#" -eq 3 ] || { echo 'usage: run_p6_003_restart.sh BUNDLE NEW_EVIDENCE_DIR CYCLES' >&2; exit 2; }
bundle=$1
out=$2
cycles=$3
case "$cycles" in 2|3|4|5|6|7|8|9|1[0-9]|20) ;; *) exit 2 ;; esac
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = armv7l ]
test -f "$bundle/run_p6_002_mic_hybrid.sh"
mkdir -- "$out"
mkdir -- "$out/runs"
boot_id=$(cat /proc/sys/kernel/random/boot_id)

exists_json() {
    if [ -e "$1" ]; then printf true; else printf false; fi
}
lifecycle() {
    printf '{"boot_id":"%s","uptime_ms":%s,"mic_module_loaded":%s,"projection_module_loaded":%s,"mic_device_present":%s,"projection_device_present":%s}\n' \
        "$(cat /proc/sys/kernel/random/boot_id)" "$(awk '{printf "%.0f", $1 * 1000}' /proc/uptime)" \
        "$(exists_json /sys/module/asr_mic_live_probe)" "$(exists_json /sys/module/asr_projection_exec)" \
        "$(exists_json /dev/asr-mic-live)" "$(exists_json /dev/asr-projection-exec)"
}
memory() {
    awk '
        $1=="MemAvailable:" {avail=$2}
        $1=="Slab:" {slab=$2}
        $1=="SUnreclaim:" {unreclaim=$2}
        $1=="CmaFree:" {cma=$2}
        END {
            if (avail=="" || slab=="" || unreclaim=="" || cma=="") exit 1
            printf "{\"mem_available_kib\":%s,\"slab_kib\":%s,\"s_unreclaim_kib\":%s,\"cma_free_kib\":%s}\n",avail,slab,unreclaim,cma
        }
    ' /proc/meminfo
}

coherent_mappings() {
    grep -w 'dma-coherent' /proc/vmallocinfo
}

{
    printf '{"run_ids":['
    i=1
    while [ "$i" -le "$cycles" ]; do
        if [ "$i" -gt 1 ]; then printf ','; fi
        printf '"cycle%02d"' "$i"
        i=$((i + 1))
    done
    printf '],"cma_deficit_limit_kib":64,"unreclaim_increase_limit_kib":1024,"require_coherent_map_restore":true}\n'
} > "$out/manifest.json"

i=1
while [ "$i" -le "$cycles" ]; do
    cycle=$(printf 'cycle%02d' "$i")
    run="$out/runs/$cycle"
    mkdir -- "$run"
    lifecycle > "$run/lifecycle-before.json"
    memory > "$run/memory-before.json"
    coherent_mappings > "$run/coherent-before.txt"
    rc=0
    sh "$bundle/run_p6_002_mic_hybrid.sh" short "$run" > "$run/console.log" 2>&1 || rc=$?
    lifecycle > "$run/lifecycle-after.json"
    memory > "$run/memory-after.json"
    coherent_mappings > "$run/coherent-after.txt"
    printf '{"run_id":"%s","session_id":"%s-%s-%s","ordinal":%s,"mode":"short","exit_code":%s}\n' \
        "$cycle" "$boot_id" "$(basename -- "$out")" "$cycle" "$i" "$rc" > "$run/run.json"
    printf 'ASR_P6003_RESTART cycle=%s exit=%s\n' "$cycle" "$rc"
    if [ "$rc" -ne 0 ]; then
        tail -n 8 "$run/console.log" >&2
        exit "$rc"
    fi
    i=$((i + 1))
done
