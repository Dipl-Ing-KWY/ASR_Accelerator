#!/bin/sh
# Read-only check of live Zynq FCLK0 using the bound DT PS oscillator.
set -eu
[ "$#" = 1 ]
expected=$1
case "$expected" in 50000000|100000000) ;; *) exit 2 ;; esac
ps_property=/sys/firmware/devicetree/base/axi/slcr@f8000000/clkc@100/ps-clk-frequency
set -- $(od -b "$ps_property" | awk 'NR==1 {print $2,$3,$4,$5}')
[ "$#" = 4 ]
ps_hz=$(( (0$1 << 24) | (0$2 << 16) | (0$3 << 8) | 0$4 ))
ctrl=$(devmem 0xF8000170 32)
gate=$(devmem 0xF8000178 32)
status=$(devmem 0xF800010C 32)
sel=$(( (ctrl >> 4) & 3 ))
div0=$(( (ctrl >> 8) & 63 ))
div1=$(( (ctrl >> 20) & 63 ))
case "$sel" in
    0|1) pll=IO; address=0xF8000108; lock=4 ;;
    2) pll=ARM; address=0xF8000100; lock=1 ;;
    3) pll=DDR; address=0xF8000104; lock=2 ;;
esac
pll_ctrl=$(devmem "$address" 32)
fbdiv=$(( (pll_ctrl >> 12) & 127 ))
bypassed=$(( (pll_ctrl >> 4) & 1 ))
[ "$div0" -gt 0 ] && [ "$div1" -gt 0 ] && [ "$fbdiv" -gt 0 ]
[ "$ps_hz" -gt 0 ]
[ "$bypassed" = 0 ] && [ $((status & lock)) -ne 0 ] &&
[ $((pll_ctrl & 3)) = 0 ]
hz=$(( ps_hz * fbdiv / div0 / div1 ))
printf 'FCLK0 ctrl=%s gate=%s pll=%s pll_ctrl=%s lock_status=%s ps_hz=%s fbdiv=%s div0=%s div1=%s actual_hz=%s expected_hz=%s\n' \
    "$ctrl" "$gate" "$pll" "$pll_ctrl" "$status" "$ps_hz" "$fbdiv" "$div0" "$div1" "$hz" "$expected"
[ $((gate & 1)) = 0 ] && [ "$hz" -ge $((expected-10)) ] && [ "$hz" -le $((expected+10)) ]
