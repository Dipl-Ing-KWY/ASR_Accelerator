#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
python3 - "$t" <<'PY'
import struct, sys, zipfile
from pathlib import Path
p=Path(sys.argv[1])
for name,value in [('correct',0x00300600),('old',0x00600600)]:
    w=struct.pack('<IIII',0x33,0xf8000170,0x03f03f30,value)
    body=w*3
    header=bytearray(0x100)
    header[0x24:0x28]=b'XNLX'
    struct.pack_into('<II',header,0x30,len(header),len(body))
    (p/(name+'.boot')).write_bytes(header+body+w.replace(struct.pack('<I',value),struct.pack('<I',0x00300600))*3)
    elf=bytearray(64); elf[:6]=b'\x7fELF\x01\x01'; elf[18]=40
    (p/(name+'.elf')).write_bytes(elf+body)
    with zipfile.ZipFile(p/(name+'.xsa'),'w') as z:
        z.writestr('ps7_init.c', f'EMIT_MASKWRITE(0XF8000170, 0x03F03F30U, 0x{value:08X}U),\n'*3)
PY
for kind in xsa elf boot; do
    python3 scripts/verification/check_w0_fsbl_clock.py "$kind" "$t/correct.$kind"
    if python3 scripts/verification/check_w0_fsbl_clock.py "$kind" "$t/old.$kind"; then exit 1; fi
done
cat > "$t/od" <<'MOCK'
#!/bin/sh
case "$*" in
    *ps-clk-frequency) printf '1 252 160 85\n' ;;
    *assigned-clock-rates) printf '5 245 225 0\n' ;;
    *xlnx,sg-length-width) printf '0 0 0 %s\n' "${SG_BITS:-17}" ;;
    *assigned-clocks) printf '0 0 0 2 0 0 0 15\n' ;;
    */clocks) printf '0 0 0 2 0 0 0 15\n' ;;
    */phandle) printf '0 0 0 2\n' ;;
    *) exit 1 ;;
esac
MOCK
cat > "$t/readlink" <<'MOCK'
#!/bin/sh
[ "$#" = 1 ] && [ "$1" = /sys/bus/platform/devices/40400000.dma/driver ] || exit 1
printf '/sys/bus/platform/drivers/xilinx-vdma\n'
MOCK
cat > "$t/devmem" <<'MOCK'
#!/bin/sh
[ "$#" = 2 ] && [ "$2" = 32 ] || exit 1
case "$1" in
0xF8000170) echo "$CTRL";;
0xF8000178) echo "$GATE";;
0xF800010C) echo "$STATUS";;
0xF8000108) test "$PLL_CTRL" != missing && echo "$PLL_CTRL";;
0xF800025C) test "$BOOT_MODE" != missing && echo "$BOOT_MODE";;
*) exit 1;; esac
MOCK
chmod +x "$t/od" "$t/readlink" "$t/devmem"
export PATH="$t:$PATH" GATE=0x00000000 STATUS=0x0000003f
check=tests/dma/board/check_navigator_t5_fclk100.sh
clock_case() {
    name=$1 expected=$2 CTRL=$3 GATE=$4 PLL_CTRL=$5 BOOT_MODE=$6 STATUS=$7
    export CTRL GATE PLL_CTRL BOOT_MODE STATUS
    if output=$(sh "$check" --w0-clock-only 2>&1); then actual=0; else actual=$?; fi
    if [ "$actual" -ne "$expected" ]; then
        printf '%s exit=%s expected=%s\n%s\n' "$name" "$actual" "$expected" "$output" >&2
        return 1
    fi
    if [ "$expected" -eq 0 ]; then
        case "$output" in
            *'register_derived_hz=99999999 nominal_hz=100000000'*) ;;
            *) printf '%s missing nominal rate record\n%s\n' "$name" "$output" >&2; return 1 ;;
        esac
    fi
    printf 'PASS %s exit=%s\n' "$name" "$actual"
}
clock_case fsbl_qual_mode 0 0x00300600 0x00000000 0x00036008 0x00000000 0x0000003f
clock_case linux_late_init_witness 0 0x00300600 0x00000000 0x00036000 0x00000000 0x0000003f
clock_case wrong_source 1 0x00300620 0x00000000 0x00036000 0x00000000 0x0000003f
clock_case wrong_dividers_same_rate 1 0x00101200 0x00000000 0x00036000 0x00000000 0x0000003f
clock_case restored_sd_50mhz 1 0x00600600 0x00000000 0x00036000 0x00000000 0x0000003f
clock_case forced_bypass 1 0x00300600 0x00000000 0x00036018 0x00000000 0x0000003f
clock_case effective_strap_bypass 1 0x00300600 0x00000000 0x00036008 0x00000010 0x0000003f
clock_case force_control_strap_clear 0 0x00300600 0x00000000 0x00036000 0x00000010 0x0000003f
clock_case wrong_feedback_divider 1 0x00300600 0x00000000 0x00035008 0x00000000 0x0000003f
clock_case unlocked_pll 1 0x00300600 0x00000000 0x00036000 0x00000000 0x00000000
clock_case closed_gate 1 0x00300600 0x00000001 0x00036000 0x00000000 0x0000003f
clock_case pll_reset 1 0x00300600 0x00000000 0x00036001 0x00000000 0x0000003f
clock_case pll_powerdown 1 0x00300600 0x00000000 0x00036002 0x00000000 0x0000003f
clock_case missing_boot_mode 1 0x00300600 0x00000000 0x00036000 missing 0x0000003f
export CTRL=0x00101200 GATE=0x00000000 PLL_CTRL=0x00036000 BOOT_MODE=0x00000000 STATUS=0x0000003f SG_BITS=17
legacy_output=$(sh "$check")
case "$legacy_output" in *'DMA assigned_fclk0_hz=100000000 btt_bits=17'*) ;; *) exit 1 ;; esac
echo 'PASS legacy default T5 check'
export SG_BITS=19
legacy_output=$(sh "$check" --btt19)
case "$legacy_output" in *'DMA assigned_fclk0_hz=100000000 btt_bits=19'*) ;; *) exit 1 ;; esac
echo 'PASS legacy BTT19 check'
echo 'HOST: source/ELF/BOOT and fail-closed live clock checks passed'
bash tests/dma/board/run_w0_clock_predicate_test.sh
