#!/usr/bin/env bash
# Offline ARM32 compilation against the pinned Navigator kernel source.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$repo"
if [[ $# != 1 || ! $1 =~ ^[a-zA-Z0-9._-]+$ || $1 == . || $1 == .. ]]; then
    echo "usage: $0 RUN_ID" >&2
    exit 2
fi
work="$repo/build/btt19-kbuild/$1"
mkdir -p "$(dirname "$work")"
mkdir "$work"
exec > >(tee "$work/run.log") 2>&1

kernel_ref=31626ef92ff11f9d3dee01926720572666fcc65a
src="$work/linux-xlnx"
obj="$work/kernel-output"
inputs="$work/inputs"
profile="$work/profile"
export CROSS_COMPILE=${CROSS_COMPILE:-arm-linux-gnueabihf-}

mkdir "$obj" "$inputs"
gzip -dc reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz > "$obj/.config"
printf '486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486  %s\n' "$obj/.config" | sha256sum -c
tar -xzf reports/P7-002/20261202-v05-02-offline/raw/r3-build-inputs.tar.gz -C "$inputs"
python3 scripts/model_preparation/generate_u3_btt19_group_profile.py --v05-platform \
    --t5-profile "$inputs/t5/control_profile.json" \
    --u3-control-pkg "$inputs/btt17/m6_control_params_pkg.sv" \
    --t5-reference-constants "$inputs/t5/generated/p1006_reference_constants.sv" \
    --out "$profile"

git init -q "$src"
git -C "$src" fetch --no-tags --depth=1 https://github.com/Xilinx/linux-xlnx.git "$kernel_ref"
git -C "$src" -c advice.detachedHead=false checkout -q --detach FETCH_HEAD
[[ $(git -C "$src" rev-parse HEAD) == "$kernel_ref" ]]
git rev-parse HEAD
"${CROSS_COMPILE}gcc" --version | sed -n '1p'
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" olddefconfig
make -C "$src" O="$obj" ARCH=arm CROSS_COMPILE="$CROSS_COMPILE" -j2 modules_prepare
sha256sum "$obj/.config"
cat "$obj/include/config/kernel.release"

ASR_BTT19_GROUP_EXEC=1 ASR_PROJECTION_EXEC_OBJECT_ONLY=1 \
    bash scripts/build/build_p6_002_projection_exec.sh \
    "$src" "$obj" "$profile/control" "$profile" "$inputs/t5" "$work/module"
"${CROSS_COMPILE}readelf" -h -A "$work/module/asr_projection_exec.o"
