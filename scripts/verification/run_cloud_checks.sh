#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."

profile=${1:-}
case "$profile" in
    ps|rtl|synth|vivado) ;;
    *) echo "Usage: bash $0 {ps|rtl|synth|vivado} [run-id]" >&2; exit 2 ;;
esac
run_id=${2:-cloud-$(date -u +%Y%m%dT%H%M%SZ)-$$}
if [[ ! $run_id =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || (($# > 2)); then
    echo 'Use a run ID containing letters, digits, dots, underscores or hyphens.' >&2
    exit 2
fi

run_name="$run_id-$profile"
report="reports/P0-003/$run_name"
work="build/tests/$run_name"
mkdir -p reports/P0-003 build/tests
mkdir -- "$report"

run() {
    printf '\n+'; printf ' %q' "$@"; printf '\n'
    "$@"
}

check() {
    run git rev-parse HEAD
    run git status --short --untracked-files=no
    run uname -sm
    run python3 --version

    case "$profile" in
        ps)
            run python3 scripts/build/fetch_sherpa_resample.py --check
            run clang++ --version
            run python3 scripts/verification/run_audio_preprocessing_tests.py --run-id "$run_name"
            run python3 scripts/verification/run_p3_004_completion_tests.py --output-dir "$report/dma-completion"
            run python3 scripts/verification/run_p3_005_audio_period_tests.py --output-dir "$report/audio-period"
            run python3 scripts/build/build_mic_finite_replay.py --cxx arm-linux-gnueabihf-g++ \
                --flag=-mcpu=cortex-a9 --flag=-static --output-dir "$work/arm"
            run qemu-arm --version
            # Keep QEMU explicit even on a host that has no binfmt registration.
            cat > "$work/qemu-replay" <<'EOF'
#!/usr/bin/env bash
exec qemu-arm -cpu cortex-a9 "$(dirname -- "$0")/arm/mic_finite_replay" "$@"
EOF
            chmod +x "$work/qemu-replay"
            run sha256sum "$work/arm/mic_finite_replay"
            run python3 tests/audio/test_mic_finite_replay.py --binary "$work/qemu-replay" \
                --run-label 'Ubuntu Linux / QEMU Cortex-A9' --output-dir "$report/arm-replay"
            ;;
        rtl)
            run python3 scripts/verification/run_audio_leaf_tests.py --run-id "$run_name"
            run python3 scripts/verification/run_m6_control_tests.py --output-dir "$report/m6-control"
            run python3 scripts/verification/run_m8_systolic_tests.py --output-dir "$report/m8-systolic"
            ;;
        synth)
            mkdir -- "$work"
            printf 'deployable=false\nfamily=xc7\ntop=i2s_rx\n' > "$report/scope.txt"
            run yosys -V
            # Use the same synthetic audio leaf shape as synth_audio_capture.tcl.
            run yosys -Q -p "read_verilog -sv pl/rtl/audio/i2s_rx.sv;
                hierarchy -check -top i2s_rx -chparam SAMPLE_BITS 8 -chparam SLOT_EDGES 12 -chparam MSB_DELAY 1 -chparam INDEX_BITS 16;
                synth_xilinx -family xc7 -top i2s_rx -noiopad;
                check -assert;
                select -assert-any i2s_rx/t:FD*;
                stat;
                write_json $work/i2s_rx.json"
            run sha256sum "$work/i2s_rx.json"
            ;;
        vivado)
            run python3 scripts/verification/run_m8_systolic_tests.py --synth-only --output-dir "$report/m8-ooc"
            ;;
    esac
    printf '\nPASS %s\n' "$profile"
}

# Preserve the test status when capturing the combined log.
check 2>&1 | tee "$report/console.log"
