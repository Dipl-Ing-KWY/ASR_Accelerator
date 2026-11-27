#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 ]]; then
    printf 'usage: %s <new-output-directory>\n' "$0" >&2
    exit 2
fi
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
mkdir -- "$1"
flags=(-std=c++17 -Wall -Wextra -Werror -pedantic)
if [[ -n "${SERIAL_JSON_INCLUDE:-}" ]]; then
    flags+=(-isystem "$SERIAL_JSON_INCLUDE")
fi
"${CXX:-g++}" "${flags[@]}" "$root/ps/app/serial/serial_app.cc" \
    "$root/ps/app/serial/serial_transport.cc" "$root/ps/app/serial/serial_runtime.cc" \
    -o "$1/serial_app"
