#!/usr/bin/env bash
# Candidate DT for the separate clock qualification image; leave W0 disabled.
set -euo pipefail
[[ $# == 2 ]]
root=$(cd "$(dirname "$0")/../.." && pwd)
base=$(realpath -e "$1")
echo "464e60a0a169f22c28b32b4929050de2456044b10d018c0f030da4d889e92707  $base" | sha256sum -c -
out=$(realpath -m "$2")
mkdir "$out"
python3 "$root/scripts/verification/check_navigator_fclk0_users.py" --gate-only "$base"
clk=$(fdtget "$base" /__symbols__ clkc)
[[ $(fdtget "$base" "$clk" compatible) == xlnx,ps7-clkc ]]
[[ $(fdtget -tu "$base" "$clk" fclk-enable) == 0 ]]
f="$out/w0-clock100.dtb"
cp "$base" "$f"
# Target clkc adopts the FSBL's already running gate; it does not set a rate.
fdtput -tu "$f" "$clk" fclk-enable 1
[[ $(fdtget -tu "$f" "$clk" fclk-enable) == 1 ]]
[[ $(fdtget "$f" /matrix@43c40000 status) == disabled ]]
(cd "$out" && sha256sum w0-clock100.dtb > SHA256SUMS)
