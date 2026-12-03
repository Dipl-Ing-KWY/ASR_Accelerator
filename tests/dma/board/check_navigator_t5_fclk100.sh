#!/bin/sh
# Read-only Navigator clock gate after applying the overlay and binding the DMA provider.
set -eu

# --w0-clock-only has no DMA/PL dependency. Returns only the PS clock check.
clock_only=0
expected_btt=17
if [ "$#" -ne 0 ]; then
    test "$#" -eq 1 || exit 2
    case "$1" in
        --w0-clock-only) clock_only=1 ;;
        --btt19) expected_btt=19 ;;
        *) exit 2 ;;
    esac
fi
dma=/sys/bus/platform/devices/40400000.dma
if [ "$clock_only" -eq 0 ] && [ "$(basename "$(readlink "$dma/driver")")" != xilinx-vdma ]; then
    echo "Navigator HP0 DMA provider is not bound" >&2
    exit 1
fi
read_dt_cell() (
    bytes=$(od -An -tu1 -N5 "$1") || exit 1
    set -- $bytes
    test "$#" -eq 4 || exit 1
    printf '%s\n' "$(( ($1 << 24) | ($2 << 16) | ($3 << 8) | $4 ))"
)
read_slcr() (
    value=$(devmem "$1" 32) || exit 1
    digits=${value#0x}
    case "$digits" in ""|*[!0-9A-Fa-f]*) exit 1 ;; esac
    case "$value" in 0x*) ;; *) exit 1 ;; esac
    test "${#digits}" -le 8 || exit 1
    printf '%s\n' "$value"
)

clkc=/sys/firmware/devicetree/base/axi/slcr@f8000000/clkc@100
ps_hz=$(read_dt_cell "$clkc/ps-clk-frequency") || exit 1
ctrl=$(read_slcr 0xF8000170) || exit 1
gate=$(read_slcr 0xF8000178) || exit 1
status=$(read_slcr 0xF800010C) || exit 1
if [ "$clock_only" -eq 1 ]; then
    pll_ctrl=$(read_slcr 0xF8000108) || exit 1
    boot_mode=$(read_slcr 0xF800025C) || exit 1
    fbdiv=$(( (pll_ctrl >> 12) & 127 ))
    bypass=$(( (pll_ctrl & 16) != 0 || ((pll_ctrl & 8) != 0 && (boot_mode & 16) != 0) ))
    printf 'W0 FCLK0 ctrl=%s gate=%s pll_ctrl=%s lock_status=%s boot_mode=%s ps_hz=%s bypass=%s\n' \
        "$ctrl" "$gate" "$pll_ctrl" "$status" "$boot_mode" "$ps_hz" "$bypass"
    if [ "$ps_hz" -ne 33333333 ] || [ "$fbdiv" -ne 54 ] ||
       [ $((ctrl & 0x03f03f30)) -ne $((0x00300600)) ] ||
       [ $((pll_ctrl & 3)) -ne 0 ] || [ "$bypass" -ne 0 ] ||
       [ $((status & 4)) -eq 0 ] || [ $((gate & 1)) -ne 0 ]; then
        echo "W0 FCLK0 register configuration mismatch" >&2
        exit 1
    fi
    printf 'W0 FCLK0 register_derived_hz=%s nominal_hz=100000000\n' "$((ps_hz * fbdiv / 6 / 3))"
    exit 0
fi

parent=$(( (ctrl >> 4) & 3 ))
div0=$(( (ctrl >> 8) & 63 ))
div1=$(( (ctrl >> 20) & 63 ))
case "$parent" in
    0|1) pll=IO; address=0xF8000108; lock=4 ;;
    2) pll=ARM; address=0xF8000100; lock=1 ;;
    3) pll=DDR; address=0xF8000104; lock=2 ;;
esac
pll_ctrl=$(read_slcr "$address") || exit 1
fbdiv=$(( (pll_ctrl >> 12) & 127 ))
printf 'FCLK0 ctrl=%s gate=%s pll=%s pll_ctrl=%s lock_status=%s ps_hz=%s fbdiv=%s div0=%s div1=%s\n' \
    "$ctrl" "$gate" "$pll" "$pll_ctrl" "$status" "$ps_hz" "$fbdiv" "$div0" "$div1"
if [ "$div0" -eq 0 ] || [ "$div1" -eq 0 ] || [ "$fbdiv" -eq 0 ] || [ "$ps_hz" -eq 0 ] ||
   [ $((pll_ctrl & 0x13)) -ne 0 ] || [ $((status & lock)) -eq 0 ] || [ $((gate & 1)) -ne 0 ]; then
    echo "FCLK0 clock source, divider or gate is invalid" >&2
    exit 1
fi

hz=$(( ps_hz * fbdiv / div0 / div1 ))
printf 'FCLK0 actual_hz=%s nominal_hz=100000000\n' "$hz"
case "$hz" in
    99999999|100000000) ;;
    *) echo "FCLK0 rate mismatch" >&2; exit 1 ;;
esac

assigned_hz=$(read_dt_cell "$dma/of_node/assigned-clock-rates") || exit 1
btt_bits=$(read_dt_cell "$dma/of_node/xlnx,sg-length-width") || exit 1
assigned_clock=$(od -An -tu1 -N9 "$dma/of_node/assigned-clocks") || exit 1
dma_clock=$(od -An -tu1 -N8 "$dma/of_node/clocks") || exit 1
clkc_phandle=$(read_dt_cell "$clkc/phandle") || exit 1
set -- $assigned_clock
test "$#" -eq 8 || exit 1
phandle=$(( ($1 << 24) | ($2 << 16) | ($3 << 8) | $4 ))
index=$(( ($5 << 24) | ($6 << 16) | ($7 << 8) | $8 ))
printf 'DMA assigned_fclk0_hz=%s btt_bits=%s\n' "$assigned_hz" "$btt_bits"
test "$assigned_hz" -eq 100000000 && test "$btt_bits" -eq "$expected_btt" &&
    test "$phandle" -eq "$clkc_phandle" && test "$index" -eq 15 &&
    test "$assigned_clock" = "$dma_clock"
