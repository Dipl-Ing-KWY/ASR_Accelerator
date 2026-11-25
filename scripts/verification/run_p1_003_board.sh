#!/bin/sh
set -eu

bundle=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d /tmp/p1-003.XXXXXX)
printf 'Logs and test files: %s\n' "$work"
cp -R "$bundle/." "$work/"
cd "$work"
sha256sum -c SHA256SUMS
chmod +x sherpa_probe_arm
export LD_LIBRARY_PATH="$PWD/runtime${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export ASR_POC_TRACE=1

./sherpa_probe_arm model.int8.onnx tokens.txt 0.wav >original.stdout 2>original.stderr || {
    status=$?
    cat original.stdout original.stderr
    exit "$status"
}
./sherpa_probe_arm sherpa_probe.onnx tokens.txt 0.wav >probe.stdout 2>probe.stderr || {
    status=$?
    cat probe.stdout probe.stderr
    exit "$status"
}

cat original.stdout original.stderr probe.stdout probe.stderr
cmp expected.stdout original.stdout
cmp expected.stdout probe.stdout
if grep -q '^ASR_POC AddOne compute=' original.stderr; then
    printf 'Unexpected Custom Op execution in the original graph\n' >&2
    exit 1
fi
grep '^ASR_POC AddOne compute=' probe.stderr >probe.trace
cmp expected.trace probe.trace
printf 'PASS: P1-003 ARM32 original and Custom Op probe\n'
