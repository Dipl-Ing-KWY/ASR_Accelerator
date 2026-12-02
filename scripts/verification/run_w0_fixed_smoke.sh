#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
python3 scripts/benchmark/matrix_job_baseline.py --out "$t"
a=reports/P7-001/20261201-u2-t5-byte-02/p2.a.bin
printf '%s  %s\n' 0bf74a4774196a8363057e8e89e73da4f7582cf82a2aa1ebf35b906b993c8a0c "$a" \
  3d1f25e2af9b596f2fffe3b0272086eeaff7c3cd30457852204a64754dbf6f36 "$t/p2.bpanel.i8" \
  7a43e98330d44143f1725f88043c0c5b6a7670f2d8865105b8aefef1bf81ddcb "$t/p2.c.i32le" | sha256sum -c -
cc -std=c11 -O2 -Wall -Wextra -Werror tests/dma/board/w0_fixed_smoke/replay.c -o "$t/replay"
"$t/replay" "$a" "$t/p2.bpanel.i8" "$t/p2.c.i32le"
