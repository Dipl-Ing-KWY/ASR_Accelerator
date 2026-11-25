#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo "Usage: $0 --output <new-dir> [--run | --kernel <source> --kernel-output <prepared-dir> --arch <arch> --cross-compile <prefix>]" >&2
    exit 2
}

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
kernel="/lib/modules/$(uname -r)/build"
output=
kernel_output=
arch=
cross_compile=
run=0
while (($#)); do
    case $1 in
        --run) run=1; shift ;;
        --output|--kernel|--kernel-output|--arch|--cross-compile)
            (($# >= 2)) || usage
            case $1 in
                --output) output=$2 ;;
                --kernel) kernel=$2 ;;
                --kernel-output) kernel_output=$2 ;;
                --arch) arch=$2 ;;
                --cross-compile) cross_compile=$2 ;;
            esac
            shift 2
            ;;
        *) usage ;;
    esac
done
[[ -n $output && -f $kernel/Makefile ]] || usage
if ((run)); then
    [[ -z $arch && -z $cross_compile && -z $kernel_output ]] || usage
fi

driver=ps/driver
fixture=tests/dma/mock
files=(
    "$driver/asr_mic_archive.c" "$driver/asr_mic_archive.h"
    "$driver/asr_mic_finite_session.h" "$driver/asr_audio_period.h"
    "$fixture/asr_mic_archive_fixture.c" "$fixture/test_mic_archive.py"
)
(cd "$root" && sha256sum "${files[@]}")

mkdir -- "$output"
output=$(cd -- "$output" && pwd)
cp -- "$root/$driver"/asr_mic_archive.{c,h} \
    "$root/$driver/asr_mic_finite_session.h" "$root/$driver/asr_audio_period.h" "$output/"
cp -- "$root/$fixture/asr_mic_archive_fixture.c" "$output/fixture_main.c"
cat > "$output/Makefile" <<'EOF'
obj-m := asr_mic_archive_fixture.o
asr_mic_archive_fixture-y := fixture_main.o asr_mic_archive.o
EOF

build_args=(-C "$kernel" "M=$output" W=1)
[[ -z $kernel_output ]] || build_args+=("O=$kernel_output")
[[ -z $arch ]] || build_args+=("ARCH=$arch")
[[ -z $cross_compile ]] || build_args+=("CROSS_COMPILE=$cross_compile")
uname -a
"${cross_compile}gcc" --version | sed -n '1p'
set -x
make "${build_args[@]}" modules
module="$output/asr_mic_archive_fixture.ko"
file "$module"
sha256sum "$module"
vermagic=$(modinfo -F vermagic "$module")
printf 'vermagic=%s\n' "$vermagic"
if ((run)); then
    [[ ${vermagic%% *} == "$(uname -r)" ]]
    sudo -n python3 "$root/$fixture/test_mic_archive.py" --module "$module"
fi
