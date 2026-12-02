#!/usr/bin/env bash
# HOST-only pack/DT composition regression with a synthetic interrupt controller.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
tool="$root/scripts/build/prepare_navigator_w0_linux.sh"
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
"$tool" pack "$t/first"
"$tool" pack "$t/second"
cmp "$t/"{first,second}/w0-review.tar.gz
mkdir "$t/work"
cd "$t/work"
tar xzf "$t/first/w0-review.tar.gz"
tool="$PWD/scripts/build/prepare_navigator_w0_linux.sh"
gzip -dc reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz > "$t/archived.config"
echo "486ed2baa718eca6aa3ed18e50c7ec1fbe84956615f3b6592d55ad5429bd9486  $t/archived.config" | sha256sum -c -
cc -std=c11 -Wall -Wextra -Werror tests/dma/mock/w0_driver_retire.c -o "$t/retire"
"$t/retire"
c++ -std=c++17 -Wall -Wextra -Werror -pthread tests/dma/mock/w0_driver_lifetime.cc -o "$t/lifetime"
timeout 10 "$t/lifetime"
for scenario in clear spi overlap; do
    case $scenario in
    clear) extra='status = "disabled"; interrupts = <0 31 4>;' ;;
    spi) extra='interrupts-extended = <&intc 0 31 4>;' ;;
    overlap) extra='reg = <0xfff8 16>;' ;;
    esac
    cat > "$t/base.dts" <<DTS
/dts-v1/;
/ {
    #address-cells = <1>; #size-cells = <1>; interrupt-parent = <&intc>;
    intc: interrupt-controller { compatible = "arm,cortex-a9-gic"; interrupt-controller;
        #interrupt-cells = <3>; #address-cells = <0>; };
    bus@43c30000 { #address-cells = <1>; #size-cells = <1>;
        ranges = <0 0x43c30000 0x20000>; consumer { $extra }; };
};
DTS
    dtc -q -@ -I dts -O dtb -o "$t/base.dtb" "$t/base.dts"
    hash=$(sha256sum "$t/base.dtb" | cut -d' ' -f1)
    if "$tool" dt "$t/base.dtb" "$hash" "$t/$scenario" > "$t/log" 2>&1; then
        [[ $scenario == clear ]]
        cat > "$t/fit.dts" <<DTS
/dts-v1/;
/ { images { navigator { type = "flat_dt"; data = /incbin/("$t/base.dtb"); }; };
    configurations { default = "boot"; boot { fdt = "navigator"; }; }; };
DTS
        dtc -I dts -O dtb -o "$t/fit" "$t/fit.dts"
        "$tool" fit "$t/fit" "$(sha256sum "$t/fit" | cut -d' ' -f1)" "$t/fit-out"
        cmp "$t/base.dtb" "$t/fit-out/base.dtb"
        if "$tool" fit "$t/fit" "$(printf '%064d' 0)" "$t/wrong" 2>/dev/null; then exit 1; fi
        test ! -e "$t/wrong"
    else
        case $scenario in
        spi) grep 'SPI31 already used' "$t/log" ;;
        overlap) grep 'W0 MMIO overlap' "$t/log" ;;
        *) cat "$t/log"; exit 1 ;;
        esac
    fi
done
echo 'HOST verified deterministic pack, extracted entry, disabled overlay, SPI31 and crossing-window rejection'
