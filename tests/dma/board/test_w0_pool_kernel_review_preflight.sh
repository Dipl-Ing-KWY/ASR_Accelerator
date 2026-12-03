#!/usr/bin/env bash
# Host-only validation for the review runner. The positive path is --preflight;
# fake Git/toolchain commands make the test independent of a kernel checkout or SDK.
set -euo pipefail

repo=$(cd "$(dirname "$0")/../../.." && pwd -P)
runner="$repo/scripts/build/build_w0_pool_kernel_review.sh"
test_root=$(mktemp -d "$repo/build/w0-pool-preflight.XXXXXX")
cleanup() {
    local resolved
    resolved=$(realpath -e -- "$test_root") || return
    [[ $resolved == "$(realpath -e -- "$repo/build")/w0-pool-preflight."* ]] || return
    rm -rf -- "$resolved"
}
trap cleanup EXIT
fakebin="$test_root/fakebin"
source_root="$test_root/linux"
mkdir -p "$fakebin" "$source_root"

cat > "$fakebin/git" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ ${1:-} == -C && $# == 4 && $3 == rev-parse ]] || exit 91
case "$4" in
    HEAD) printf '%s\n' "${FAKE_GIT_HEAD:-31626ef92ff11f9d3dee01926720572666fcc65a}" ;;
    --show-prefix) printf '%s\n' "${FAKE_GIT_PREFIX:-}" ;;
    *) exit 92 ;;
esac
EOF
cat > "$fakebin/arm-review-gcc" <<'EOF'
#!/usr/bin/env bash
case "${1:-}" in
    -dumpfullversion) printf '%s\n' "${FAKE_GCC_VERSION:-13.4.0}" ;;
    -dumpmachine) printf '%s\n' "${FAKE_GCC_TARGET:-arm-amd-linux-gnueabi}" ;;
    *) exit 93 ;;
esac
EOF
for tool in ld readelf nm objdump; do
    cat > "$fakebin/arm-review-$tool" <<'EOF'
#!/usr/bin/env bash
exit 94
EOF
done
cat > "$fakebin/make" <<'EOF'
#!/usr/bin/env bash
printf 'make invoked unexpectedly\n' >> "$PREFLIGHT_MAKE_LOG"
exit 95
EOF
chmod +x "$fakebin"/*

export PATH="$fakebin:$PATH"
export CROSS_COMPILE="$fakebin/arm-review-"
export PREFLIGHT_MAKE_LOG="$test_root/make.log"

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
expect_failure() {
    local name=$1 expected=$2
    shift 2
    local output="$test_root/$name.output"
    if "$@" >"$output" 2>&1; then
        fail "$name unexpectedly succeeded"
    fi
    if ! grep -Fq -- "$expected" "$output"; then
        cat "$output" >&2
        fail "$name did not report expected diagnostic: $expected"
    fi
    printf 'PASS %s\n' "$name"
}

bash -n "$runner"
printf 'PASS runner bash syntax\n'

expect_failure usage 'Usage:' bash "$runner"
expect_failure wrong_revision 'Linux source HEAD must be 31626ef92ff11f9d3dee01926720572666fcc65a' \
    env FAKE_GIT_HEAD=deadbeef bash "$runner" --preflight "$source_root" "$test_root/out-wrong-rev"
expect_failure nested_checkout 'Linux source must be a checkout root' \
    env FAKE_GIT_PREFIX=subdir/ bash "$runner" --preflight "$source_root" "$test_root/out-nested"
expect_failure wrong_gcc_version 'expected ARM GCC 13.4.0' \
    env FAKE_GCC_VERSION=12.3.0 bash "$runner" --preflight "$source_root" "$test_root/out-version"
expect_failure wrong_gcc_target 'expected GCC target arm-amd-linux-gnueabi' \
    env FAKE_GCC_TARGET=arm-linux-gnueabihf bash "$runner" --preflight "$source_root" "$test_root/out-target"
expect_failure output_inside_source 'output must be outside the Linux input tree' \
    bash "$runner" --preflight "$source_root" "$source_root/out"
mkdir "$test_root/existing"
expect_failure existing_output 'output must be new' \
    bash "$runner" --preflight "$source_root" "$test_root/existing"
expect_failure output_in_tmp 'use a persistent output path outside temporary directories' \
    bash "$runner" --preflight "$source_root" /tmp/asr-w0-preflight-forbidden
expect_failure invalid_jobs 'JOBS must be a positive integer' \
    env JOBS=zero bash "$runner" --preflight "$source_root" "$test_root/out-jobs"

positive_out="$test_root/out-success"
bash "$runner" --preflight "$source_root" "$positive_out"
[[ ! -e $positive_out ]] || fail 'preflight created its output path'
[[ ! -e $PREFLIGHT_MAKE_LOG ]] || fail 'preflight invoked make'
printf 'PASS valid preflight is read-only and build-free\n'
