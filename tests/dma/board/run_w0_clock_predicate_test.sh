#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"${CC:-cc}" -std=c11 -Wall -Wextra -Werror \
	-I "$root/ps/driver" \
	"$root/tests/dma/board/w0_clock_predicate_test.c" \
	-o "$tmp/w0_clock_predicate_test"
"$tmp/w0_clock_predicate_test"
